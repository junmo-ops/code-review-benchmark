"""Estimate run-data retention and apply explicitly confirmed legacy cleanup."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
import time
from types import SimpleNamespace

from botocore.exceptions import BotoCoreError, ClientError

from deployment.run_storage import RunDataStorage
from scheduling import cos_cleanup
from scheduling.artifacts import Artifacts, safe_path
from scheduling.config import load_local_cluster
from scheduling.contracts import decode
from scheduling.cos_cleanup import DIGEST, TABLES
from scheduling.database import Database
from scheduling.history import STATE_PREFIX, _backup_digest
from scheduling.queue import CaseQueue
from scheduling.settings import settings

KEEP, REVIEW, ARCHIVE = 'keep', 'review', 'archive'
PRIORITY = {ARCHIVE: 0, REVIEW: 1, KEEP: 2}
SNAPSHOT_FIELDS = {'snapshot', 'input', 'observations'}
JSON_FIELDS = {'job', 'plan', 'payload', 'prepared', 'checkpoint', 'result', 'value'}
HISTORICAL_COMPLETE = {'scored', 'complete', 'complete_no_findings'}
MAX_MANIFEST_BYTES = 32 * 1024**2
LABELS = {
    KEEP: '按保留方案必留', REVIEW: '用途待核对', ARCHIVE: '可转存或按需生成',
    'cluster_candidate': '集群未发现引用且超过 24 小时',
    'legacy_candidate': '旧快照未被当前清单引用且超过 24 小时',
    'recent': '未发现引用且仍在 24 小时内', 'outside': '其他 scope 或前缀内容',
}


def _inventory(store, prefixes):
    rows = {}
    for prefix in sorted(prefixes):
        paginator = store.client.get_paginator('list_objects_v2')
        for page in paginator.paginate(Bucket=store.bucket, Prefix=prefix + '/'):
            for row in page.get('Contents', []):
                if not row['Key'].startswith(prefix + '/'):
                    raise ValueError('COS 返回了范围外的对象')
                rows[row['Key']] = row
    return rows


def _database_rows(queue):
    with queue.database.transaction() as db:
        result = {}
        for table in TABLES:
            db.execute('SELECT * FROM ' + table + ' WHERE scope=%s', (queue.scope,))
            result[table] = db.fetchall()
    return result


def _mark(marks, key, tier):
    if key not in marks or PRIORITY[tier] > PRIORITY[marks[key]]:
        marks[key] = tier


def _file_tier(path, tier):
    parts = safe_path(path).parts
    diagnostic = (parts[0] in {'raw', 'diagnostics'} or path == 'cluster-execution.log'
                  or (parts[0] == 'execution-attempts' and 'raw' in parts[1:]))
    return tier if tier != ARCHIVE or diagnostic else KEEP


def _file_kind(path):
    directory, _, _ = path.partition('/')
    name = path.rsplit('/', 1)[-1]
    if directory in {'case-datasets', 'case-assets', 'case-repositories', 'skill-assets', 'skills', 'repos'}:
        return '案例、仓库与 Skill'
    if directory in {'raw', 'diagnostics', 'execution-attempts'} or name.endswith('.log'):
        return '原始输出与尝试记录'
    if directory == 'results' or name.startswith(('report', 'metrics_')):
        return '答卷、评分与报告'
    if name.startswith(('evaluation-', 'judge-')):
        return '评分进度与裁判记录'
    if name in {'dataset.jsonl', 'run-config.json'}:
        return '冻结的案例清单与批次配置'
    if name.startswith('@'):
        return {'@manifest': '快照清单', '@archive': '下载包', '@model_trace': '模型排障记录'}.get(name, '数据库直接引用')
    return '其他运行文件'


def _pointers(value, field=''):
    if isinstance(value, dict):
        if value.keys() == {'sha256', 'size'} and type(value['size']) is int:
            yield field, value
        else:
            for key, child in value.items():
                yield from _pointers(child, key)
    elif isinstance(value, list):
        for child in value:
            yield from _pointers(child, field)


def _record_key(row, state, finished, task_runs):
    if state:
        return KEEP if row['name'] == 'resources' else REVIEW
    run_id = row.get('run_id') or task_runs.get(row.get('task_id'))
    return ARCHIVE if run_id in finished else KEEP


def _cluster_roots(store, rows, inventory, marks, paths):
    runs = rows['bench_scheduler_runs']
    finished = {row['run_id'] for row in runs if row['status'] == 'succeeded'}
    task_runs = {row['task_id']: row['run_id'] for row in rows['bench_scheduler_tasks']}
    snapshots, declared = {}, set()
    for table, entries in rows.items():
        state = table == 'bench_web_state'
        for row in entries:
            if state and (row['name'].startswith(('cos-', STATE_PREFIX)) or row['name'] == 'models'):
                continue
            tier = _record_key(row, state, finished, task_runs)
            for field_name in JSON_FIELDS.intersection(row):
                value = decode(row[field_name])
                for field, pointer in _pointers(value, field_name):
                    _record_pointer(store, pointer, field, tier, inventory, marks, snapshots, paths)
            declared.update(match.decode() for match in DIGEST.findall(json.dumps(row, default=str).encode()))
    return snapshots, declared


def _record_pointer(store, pointer, field, tier, inventory, marks, snapshots, paths):
    key = store._key(pointer['sha256'])
    if field in SNAPSHOT_FIELDS:
        _check_size(inventory, key, pointer['size'])
        _mark(snapshots, key, tier)
        _mark(marks, key, KEEP if tier == ARCHIVE else tier)
        paths[key].add('@manifest')
    elif key in inventory:
        _check_size(inventory, key, pointer['size'])
        archiveable = field in {'archive', 'log'}
        category = KEEP if tier == ARCHIVE and not archiveable else tier
        _mark(marks, key, category)
        paths[key].add('@' + field)


def _check_size(inventory, key, expected):
    row = inventory.get(key)
    if row is None or type(expected) is not int or row['Size'] != expected:
        raise ValueError('引用对象缺失或大小已变化，容量盘点未完成，请在写入较少时重试')


def _cluster_manifests(store, inventory, marks, snapshots, paths):
    with TemporaryDirectory() as temporary:
        target = Path(temporary) / 'snapshot.json'
        for key, tier in snapshots.items():
            digest, size = key.rsplit('/', 1)[-1], inventory[key]['Size']
            if size > MAX_MANIFEST_BYTES:
                raise ValueError('集群快照清单超出盘点大小限制')
            store.get({'sha256': digest, 'size': size}, target)
            contents = json.loads(target.read_bytes())
            if not isinstance(contents, dict) or len(contents) > 20000:
                raise ValueError('集群快照清单格式无效')
            _mark_manifest_files(store, contents, tier, inventory, marks, paths)


def _mark_manifest_files(store, contents, tier, inventory, marks, paths):
    for path, item in contents.items():
        category = _file_tier(path, tier)
        if not isinstance(item, dict) or type(item.get('size')) is not int:
            raise ValueError('快照文件记录格式无效')
        parts = item.get('chunks', [item])
        if not isinstance(parts, list) or not parts:
            raise ValueError('快照分块记录格式无效')
        total = 0
        for part in parts:
            if not isinstance(part, dict):
                raise ValueError('快照分块记录格式无效')
            child = store._key(part.get('sha256'))
            _check_size(inventory, child, part.get('size'))
            total += part['size']
            _mark(marks, child, category)
            paths[child].add(path)
        if total != item['size']:
            raise ValueError('快照文件大小与清单不一致')


def _legacy_files(store, row, group):
    if row['Size'] > MAX_MANIFEST_BYTES:
        raise ValueError('旧运行清单超出盘点大小限制')
    try:
        response = store.client.get_object(Bucket=store.bucket, Key=row['Key'])
    except ClientError as error:
        raise ValueError(f'旧清单 {group} 读取失败（{_cos_problem(error)}）') from None
    body = response['Body']
    try:
        if response.get('ETag', '').strip('"') != row['ETag'].strip('"'):
            raise ValueError(f'旧清单 {group} 的 ETag 与列表不一致')
        contents = body.read(row['Size'] + 1)
    finally:
        body.close()
    if len(contents) != row['Size']:
        raise ValueError(f'旧清单 {group} 的大小与列表不一致')
    value = json.loads(contents)
    if not isinstance(value, dict) or value.get('version') != 1 or value.get('group') != group:
        raise ValueError('旧运行清单格式无效')
    if not isinstance(value.get('files'), dict):
        raise ValueError('旧运行清单缺少文件列表')
    return value['files']


def _historical_tier(record, storage, group, files):
    if not record:
        return REVIEW
    if _backup_digest(storage, group.removeprefix('runs/'), files) != record['digest']:
        raise ValueError('已导入历史批次的旧清单已变化，请先核对源备份')
    view = record['view']
    if view.get('status') in HISTORICAL_COMPLETE and view.get('completed') == view.get('total'):
        return ARCHIVE
    return KEEP


def _legacy_manifests(store, prefix, inventory, marks, states, paths):
    start = prefix + '/manifests/'
    storage = SimpleNamespace(bucket=store.bucket, prefix=prefix)
    records = {}
    for row in states:
        if not row['name'].startswith(STATE_PREFIX):
            continue
        value = decode(row['value'])
        if 'view' in value and (value.get('bucket'), value.get('prefix')) == (store.bucket, prefix):
            records['runs/' + value['name']] = value
    for key, row in inventory.items():
        if not key.startswith(start) or not key.endswith('.json'):
            continue
        group = key[len(start):-5]
        if not RunDataStorage._safe_group(group):
            raise ValueError('旧运行清单的路径无效，无法安全估算未引用对象')
        files = _legacy_files(store, row, group)
        tier = _historical_tier(records.pop(group, None), storage, group, files)
        _mark(marks, key, REVIEW if tier == REVIEW else KEEP)
        paths[key].add('@manifest')
        for path, item in files.items():
            digest = item['sha256']
            if not DIGEST.fullmatch(digest.encode()):
                raise ValueError('旧运行清单包含无效对象摘要')
            child = f'{prefix}/objects/{digest[:2]}/{digest}'
            _check_size(inventory, child, item['size'])
            _mark(marks, child, _file_tier(path, tier))
            paths[child].add(path)
    if records:
        raise ValueError('已导入历史批次缺少旧清单，无法完成容量盘点')


def _legacy_assessment(store, prefix, inventory, states):
    marks, paths = {}, defaultdict(set)
    try:
        _legacy_manifests(store, prefix, inventory, marks, states, paths)
    except (BotoCoreError, KeyError, TypeError, ValueError) as error:
        directories = (prefix + '/objects/', prefix + '/manifests/')
        protected = {key: REVIEW for key in inventory if key.startswith(directories)}
        reason = str(error) if isinstance(error, ValueError) else type(error).__name__
        return protected, {}, reason
    return marks, paths, None


def _bucket_tier(store, legacy_prefix, key, row, cutoff):
    digest = key.rsplit('/', 1)[-1]
    if not DIGEST.fullmatch(digest.encode()):
        return 'outside'
    cluster = key == store._key(digest)
    legacy = key == f'{legacy_prefix}/objects/{digest[:2]}/{digest}'
    if not cluster and not legacy:
        return 'outside'
    if row['LastModified'].timestamp() >= cutoff:
        return 'recent'
    return 'cluster_candidate' if cluster else 'legacy_candidate'


def _summarize(store, legacy_prefix, inventory, marks, cutoff):
    totals = {tier: {'objects': 0, 'bytes': 0} for tier in LABELS}
    breakdown = {group: dict.fromkeys(LABELS, 0) for group in ('cluster', 'legacy', 'other')}
    legacy_dirs = (legacy_prefix + '/objects/', legacy_prefix + '/manifests/')
    for key, row in inventory.items():
        tier = marks.get(key) or _bucket_tier(store, legacy_prefix, key, row, cutoff)
        group = 'cluster' if key.startswith(store.prefix) else 'legacy' if key.startswith(legacy_dirs) else 'other'
        totals[tier]['objects'] += 1
        totals[tier]['bytes'] += row['Size']
        breakdown[group][tier] += row['Size']
    return totals, breakdown


def _retention_detail(inventory, marks, paths):
    by_kind = {tier: defaultdict(int) for tier in (KEEP, REVIEW, ARCHIVE)}
    biggest = {KEEP: [], REVIEW: []}
    for key, tier in marks.items():
        names = paths.get(key, ())
        kinds = {_file_kind(name) for name in names}
        kind = next(iter(kinds), '仅收到对象引用') if len(kinds) <= 1 else '跨文件类型共享'
        size = inventory[key]['Size']
        by_kind[tier][kind] += size
        if tier in biggest:
            biggest[tier].append({'kind': kind, 'bytes': size, 'example': min(names, default='仅收到对象引用')})
    top = {tier: sorted(rows, key=lambda row: (-row['bytes'], row['example']))[:8] for tier, rows in biggest.items()}
    groups = {tier: dict(sorted(sizes.items(), key=lambda item: (-item[1], item[0]))) for tier, sizes in by_kind.items()}
    return groups, top


def _legacy_plan(store, prefix, inventory, marks, scanned_at, cutoff):
    items = []
    for key, row in inventory.items():
        if key not in marks and _bucket_tier(store, prefix, key, row, cutoff) == 'legacy_candidate':
            items.append({'key': key, 'size': row['Size'], 'etag': row['ETag'],
                          'last_modified': row['LastModified'].isoformat()})
    items.sort(key=lambda row: (-row['size'], row['key']))
    return dict(preview_only=True, bucket=store.bucket, prefix=prefix + '/objects/', scanned_at=scanned_at,
                count=len(items), bytes=sum(row['size'] for row in items), items=items)


def _read_legacy_plan(path, store, prefix, *, require_verified=False):
    try:
        with path.open(encoding='utf-8') as handle:
            plan = json.load(handle)
    except OSError as error:
        raise ValueError(f'读取原候选预览失败（{type(error).__name__}），请确认在生成预览的 Web 容器中执行') from None
    if not isinstance(plan, dict) or plan.get('preview_only') is not True:
        raise ValueError('文件不是旧单实例候选预览')
    if (plan.get('bucket'), plan.get('prefix')) != (store.bucket, prefix + '/objects/'):
        raise ValueError('候选预览的 COS 桶或旧单实例前缀与当前配置不符')
    if require_verified and (not plan.get('verified_at') or plan.get('versioning') != '未开启'):
        raise ValueError('请传入已复核且确认桶版本控制未开启的旧对象清单')
    items = plan.get('items')
    if not isinstance(items, list) or len(items) != plan.get('count'):
        raise ValueError('候选预览对象数不一致')
    keys = {_validate_legacy_item(item, prefix) for item in items}
    if len(keys) != len(items) or sum(item['size'] for item in items) != plan.get('bytes'):
        raise ValueError('候选预览包含重复对象或大小不一致')
    return items


def _validate_legacy_item(item, prefix):
    if not isinstance(item, dict) or not isinstance(item.get('key'), str):
        raise ValueError('候选预览包含无效对象')
    key = item['key']
    digest = key.rsplit('/', 1)[-1]
    if not DIGEST.fullmatch(digest.encode()) or key != f'{prefix}/objects/{digest[:2]}/{digest}':
        raise ValueError('候选预览包含旧单实例对象目录之外的键')
    if type(item.get('size')) is not int or item['size'] < 0 or not isinstance(item.get('etag'), str) or not item['etag']:
        raise ValueError('候选预览对象大小或 ETag 无效')
    if not isinstance(item.get('last_modified'), str):
        raise ValueError('候选预览缺少对象更新时间')
    return key


def _object_state(row):
    return row['Size'], row.get('ETag'), row['LastModified'].isoformat()


def _manifest_state(inventory, prefix):
    return {key: _object_state(row) for key, row in inventory.items() if key.startswith(prefix + '/')}


def _manifest_identity(state):
    return sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


def _verification_reason(item, row, marks, cutoff):
    if row is None:
        return '已不存在'
    if item['key'] in marks:
        return '已有清单引用'
    if _object_state(row) != (item['size'], item['etag'], item['last_modified']):
        return '对象已变化'
    if row['LastModified'].timestamp() >= cutoff:
        return '仍在保护期'
    return '通过'


def verify_legacy_plan(queue, store, prefix, items, report):
    started = time.time()
    report('正在重新读取旧对象和清单列表', len(items))
    manifests_path = prefix + '/manifests'
    prefixes = {prefix + '/objects', manifests_path}
    inventory = _inventory(store, prefixes)
    with queue.database.transaction() as db:
        db.execute('SELECT * FROM bench_web_state WHERE scope=%s', (queue.scope,))
        states = db.fetchall()
    report('正在重新核对旧运行清单引用', 0)
    marks, _, error = _legacy_assessment(store, prefix, inventory, states)
    if error is not None:
        raise ValueError(f'旧单实例引用复核未完成（{error}）')
    manifests = _manifest_state(inventory, manifests_path)
    latest = _inventory(store, prefixes)
    if manifests != _manifest_state(latest, manifests_path):
        raise ValueError('复核期间旧运行清单发生变化，请确认旧写入已停止后重试')

    checked, stats = [], defaultdict(lambda: {'count': 0, 'bytes': 0})
    cutoff = started - 86400
    for item in items:
        reason = _verification_reason(item, latest.get(item['key']), marks, cutoff)
        stats[reason]['count'] += 1
        stats[reason]['bytes'] += item['size']
        if reason == '通过':
            checked.append(item)
    return dict(preview_only=True, bucket=store.bucket, prefix=prefix + '/objects/', items=checked,
                verified_at=datetime.now(timezone.utc).isoformat(), stats=dict(stats), versioning=_versioning(store),
                manifest_identity=_manifest_identity(manifests),
                count=len(checked), bytes=sum(item['size'] for item in checked))


def _versioning(store):
    try:
        return store.client.get_bucket_versioning(Bucket=store.bucket).get('Status') or '未开启'
    except ClientError as error:
        return f'无法读取（{_cos_problem(error)}）'
    except BotoCoreError as error:
        return f'无法读取（{type(error).__name__}）'


def _print_verification(plan, *, as_json, applying=False):
    if as_json:
        print(json.dumps({key: value for key, value in plan.items() if key != 'items'}, ensure_ascii=False, indent=2))
        return
    for reason, value in plan['stats'].items():
        print(f"{reason:10} {value['count']:>7,} 个  {value['bytes'] / 1024**2:>11,.2f} MiB")
    print(f"复核通过 {plan['count']:,} 个，合计 {plan['bytes'] / 1024**2:,.2f} MiB。")
    print(f"COS 桶版本控制 {plan['versioning']}")
    if not applying:
        print('这是只读结果。实际删除前须确认旧前缀已停止写入，并再次校验对象。')


def _assert_cleanup_state(store, manifest_path, plan):
    if _versioning(store) != '未开启':
        raise ValueError('COS 桶版本控制状态无法确认或已启用，停止删除')
    state = _manifest_state(_inventory(store, {manifest_path}), manifest_path)
    if _manifest_identity(state) != plan['manifest_identity']:
        raise ValueError('旧运行清单出现变化，停止删除')


def _delete_one(store, item):
    try:
        head = store.client.head_object(Bucket=store.bucket, Key=item['key'])
        modified = head.get('LastModified')
        if ((head.get('ETag') or '').strip('"') != item['etag'].strip('"') or head.get('ContentLength') != item['size']
                or modified is None or modified.isoformat() != item['last_modified']):
            return '对象标识已变化'
        store.client.delete_object(Bucket=store.bucket, Key=item['key'], IfMatch=item['etag'])
        return None
    except ClientError as error:
        return _cos_problem(error)
    except BotoCoreError as error:
        return type(error).__name__


def _delete_legacy_plan(store, prefix, plan):
    model = store.client.meta.service_model.operation_model('DeleteObject')
    if 'IfMatch' not in model.input_shape.members:
        raise ValueError('当前 COS SDK 无法发送 ETag 条件删除')
    manifest_path = prefix + '/manifests'
    processed, deleted_bytes = 0, 0
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', prefix='cos-legacy-deleted-', suffix='.jsonl',
                                delete=False) as log, ThreadPoolExecutor(max_workers=6) as executor:
            print(f'本次删除记录保存在 {log.name}', flush=True)
            items = plan['items']
            for offset in range(0, len(items), 6):
                if offset % 600 == 0:
                    _assert_cleanup_state(store, manifest_path, plan)
                    print(f'COS 已确认删除 {processed:,}/{plan["count"]:,} 个', flush=True)
                batch = items[offset:offset + 6]
                results = list(executor.map(lambda item: _delete_one(store, item), batch))
                removed, size = _record_deleted(log, batch, results)
                processed += removed
                deleted_bytes += size
                errors = [error for error in results if error is not None]
                if errors:
                    raise ValueError(f'条件删除返回 {errors[0]}，停止后续批次')
    finally:
        print(f'本次 COS 已确认删除 {processed:,} 个，合计 {deleted_bytes / 1024**2:,.2f} MiB。', flush=True)


def _record_deleted(log, batch, results):
    count, size = 0, 0
    for item, error in zip(batch, results):
        log.write(json.dumps({'key': item['key'], 'bytes': item['size'], 'error': error}, ensure_ascii=False) + '\n')
        if error is None:
            count += 1
            size += item['size']
    log.flush()
    return count, size


def _confirm_legacy_apply(store, prefix, items):
    print(f'目标桶 {store.bucket} · {prefix}/objects/ · 最多 {len(items):,} 个对象。', flush=True)
    phrase = '旧写入已停止，确认删除'
    try:
        with open('/dev/tty', encoding='utf-8') as terminal:
            print(f'确认该旧前缀所有写入进程已停止后，请原样输入「{phrase}」。', flush=True)
            reply = terminal.readline().strip()
    except OSError:
        raise ValueError('请在可交互的 ST Web 容器终端执行删除确认') from None
    if reply != phrase:
        raise ValueError('确认文字不匹配，已取消删除')


def _full_reference_check(queue, store, inventory, report):
    scan = getattr(cos_cleanup, 'reachable', None)
    if scan:
        return scan(queue, store, inventory, report)
    # Older deployed images already have the same read-only reference primitives.
    cos_cleanup.require_snapshots(queue, inventory)
    remaining, marked, count = list(cos_cleanup.roots(queue)), set(), 0
    while remaining:
        digest = remaining.pop()
        if digest in marked:
            continue
        marked.add(digest)
        if digest in inventory:
            remaining.extend(cos_cleanup.references(store, inventory[digest]) - marked)
            count += 1
            report('references', count)
    return marked


def audit(queue, store, run_prefix, legacy_prefix, *, full=False, include_legacy_plan=False, report=lambda *_: None):
    started = time.time()
    report('正在读取 COS 对象清单', 0)
    inventory = _inventory(store, {run_prefix, legacy_prefix})
    rows = _database_rows(queue)
    marks, paths = {}, defaultdict(set)
    snapshots, declared = _cluster_roots(store, rows, inventory, marks, paths)
    report('正在读取集群快照清单', len(snapshots))
    _cluster_manifests(store, inventory, marks, snapshots, paths)
    report('正在读取旧运行清单', 0)
    legacy_marks, legacy_paths, legacy_error = _legacy_assessment(store, legacy_prefix, inventory, rows['bench_web_state'])
    marks.update(legacy_marks)
    paths.update(legacy_paths)
    if full:
        cluster = {key.rsplit('/', 1)[-1]: row for key, row in inventory.items() if key.startswith(store.prefix)}
        declared |= _full_reference_check(queue, store, cluster, report)
    for digest in declared:
        key = store._key(digest)
        if key in inventory and key not in marks:
            _mark(marks, key, REVIEW)
    cutoff = started - 86400
    scanned_at = datetime.fromtimestamp(started, timezone.utc).isoformat()
    totals, breakdown = _summarize(store, legacy_prefix, inventory, marks, cutoff)
    groups, examples = _retention_detail(inventory, marks, paths)
    result = dict(scope=queue.scope, run_prefix=run_prefix, legacy_prefix=legacy_prefix, scanned_at=scanned_at,
                  cluster_full_reference_check=full, total_bytes=sum(row['Size'] for row in inventory.values()),
                  legacy_error=legacy_error, target_bytes=1_000_000_000, totals=totals, breakdown_bytes=breakdown,
                  retained_bytes_by_kind=groups, largest_retained_examples=examples)
    if include_legacy_plan and legacy_error is None:
        result['legacy_plan'] = _legacy_plan(store, legacy_prefix, inventory, marks, scanned_at, cutoff)
    return result


def print_audit(result, *, as_json=False):
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    print(f"范围 {result['scope']} · COS 当前对象合计 {result['total_bytes'] / 1024**2:,.2f} MiB")
    for tier, name in LABELS.items():
        value = result['totals'][tier]
        print(f"{name:21} {value['objects']:>7,} 个  {value['bytes'] / 1024**2:>11,.2f} MiB")
    for group, name in (('cluster', '本集群'), ('legacy', '旧单实例'), ('other', '其他')):
        print(f"{name}小计  {sum(result['breakdown_bytes'][group].values()) / 1024**2:,.2f} MiB")
    if result['legacy_error']:
        print(f"旧单实例盘点未完成（{result['legacy_error']}）。旧对象全部计入「用途待核对」。")
    excess = max(0, result['total_bytes'] - result['target_bytes'] + 1)
    print(f'降到 1 GB 以内还需减少 {excess / 1024**2:,.2f} MiB')
    print('各项按对象去重。估算仅包含所列前缀的当前对象，迁移和删除前须复核。')
    if not result['cluster_full_reference_check']:
        print('集群使用清单快速估算。要递归校验文件内的引用，请加 --full-reference-check。')
    _print_retained(result)


def _print_retained(result):
    for tier in (KEEP, REVIEW):
        print(f"\n{LABELS[tier]}的文件构成")
        for kind, size in result['retained_bytes_by_kind'][tier].items():
            print(f'  {kind:18} {size / 1024**2:>11,.2f} MiB')
        print('  最大对象示例')
        for row in result['largest_retained_examples'][tier]:
            print(f"    {row['bytes'] / 1024**2:>10,.2f} MiB  {row['example']}")


def progress(stage, count):
    if stage == 'references':
        if count % 500 == 0:
            print(f'正在递归校验集群引用，已读取 {count:,} 个对象', file=sys.stderr, flush=True)
    else:
        suffix = f'（{count:,} 个）' if count else ''
        print(stage + suffix, file=sys.stderr, flush=True)


def add_arguments(parser):
    parser.add_argument('--legacy-prefix', help='旧单实例运行前缀；默认与当前运行前缀相同')
    parser.add_argument('--full-reference-check', action='store_true', help='额外读取对象内容，递归核对集群引用')
    parser.add_argument('--json', action='store_true', help='输出可保存和比较的 JSON')
    parser.add_argument('--legacy-plan', type=Path, help='将旧单实例的只读候选预览另存为 JSON')
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--verify-legacy-plan', type=Path, help='复核已有旧单实例候选预览')
    action.add_argument('--apply-legacy-plan', type=Path, help='互动确认后清理复核通过的旧单实例对象')
    parser.add_argument('--verified-plan', type=Path, help='另存复核通过的候选预览')


def _cos_problem(error):
    code = str(error.response.get('Error', {}).get('Code', 'Unknown'))
    operation = error.operation_name
    status = error.response.get('ResponseMetadata', {}).get('HTTPStatusCode')
    safe_code = code if re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', code) else 'Unknown'
    return f'{operation} {safe_code} HTTP {status}' if type(status) is int else f'{operation} {safe_code}'


def run(args):
    from pymysql import MySQLError
    from webui.case_storage import CaseArchiveStorage

    load_local_cluster()
    options = settings()
    scope = options.get('scope')
    if options['mode'] != 'mysql' or args.scope is not None and args.scope != scope:
        raise ValueError('请在对应 scope 的多实例 Web 容器执行容量盘点')
    try:
        storage = CaseArchiveStorage()
        queue = CaseQueue(Database.from_config(), scope)
        store = Artifacts(scope, storage, max_file=2 * 1024**3)
        if args.verify_legacy_plan is not None:
            return _run_legacy_verification(args, queue, store, storage.run_prefix)
        if args.apply_legacy_plan is not None:
            return _run_legacy_cleanup(args, queue, store, storage.run_prefix)
        result = audit(queue, store, storage.run_prefix,
                       args.legacy_prefix or storage.run_prefix, full=args.full_reference_check,
                       include_legacy_plan=args.legacy_plan is not None, report=progress)
    except ClientError as error:
        raise ValueError(f'读取 COS 失败（{_cos_problem(error)}）') from None
    except (BotoCoreError, MySQLError) as error:
        raise ValueError(f'读取 COS 或 MySQL 失败（{type(error).__name__}），请检查连接和只读权限') from None
    plan = result.pop('legacy_plan', None)
    if args.legacy_plan is not None and plan is not None:
        _save_legacy_plan(args.legacy_plan, plan)
    print_audit(result, as_json=args.json)


def _run_legacy_verification(args, queue, store, run_prefix):
    prefix = args.legacy_prefix or run_prefix
    items = _read_legacy_plan(args.verify_legacy_plan, store, prefix)
    plan = verify_legacy_plan(queue, store, prefix, items, progress)
    if args.verified_plan is not None:
        _save_legacy_plan(args.verified_plan, plan)
    _print_verification(plan, as_json=args.json)


def _run_legacy_cleanup(args, queue, store, run_prefix):
    prefix = args.legacy_prefix or run_prefix
    items = _read_legacy_plan(args.apply_legacy_plan, store, prefix, require_verified=True)
    _confirm_legacy_apply(store, prefix, items)
    plan = verify_legacy_plan(queue, store, prefix, items, progress)
    _print_verification(plan, as_json=False, applying=True)
    if plan['versioning'] != '未开启':
        raise ValueError('COS 桶版本控制状态未通过复核，停止删除')
    if plan['items']:
        _delete_legacy_plan(store, prefix, plan)


def _save_legacy_plan(path, plan):
    created = False
    try:
        with path.open('x', encoding='utf-8') as handle:
            created = True
            json.dump(plan, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
    except OSError as error:
        if created:
            path.unlink(missing_ok=True)
        print(f'候选预览保存在容器失败（{type(error).__name__}）', file=sys.stderr, flush=True)
        return
    print(f'旧单实例候选预览已保存到 {path}（{plan["count"]:,} 个）', file=sys.stderr, flush=True)


def main():
    parser = argparse.ArgumentParser(description='运行数据容量盘点及旧单实例对象清理')
    parser.add_argument('--scope', help='核对当前容器的 scope')
    add_arguments(parser)
    try:
        run(parser.parse_args())
    except (RuntimeError, ValueError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
