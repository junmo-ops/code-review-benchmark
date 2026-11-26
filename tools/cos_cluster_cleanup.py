"""Clean unreferenced ST cluster objects under one maintenance operation."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
import json
import re
from tempfile import NamedTemporaryFile
import time

from botocore.exceptions import BotoCoreError, ClientError

from scheduling.artifacts import Artifacts
from scheduling.config import load_local_cluster
from scheduling.cos_cleanup import DIGEST, references, require_snapshots, roots
from scheduling.cos_maintenance import operation, status
from scheduling.database import Database
from scheduling.queue import CaseQueue
from scheduling.settings import settings

WORKERS = 6
PROTECTION_SECONDS = 86400


def _cos_error(error):
    code = str(error.response.get('Error', {}).get('Code', 'Unknown'))
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', code):
        code = 'Unknown'
    return f'{error.operation_name} {code}'


def _check_versioning(store):
    value = store.client.get_bucket_versioning(Bucket=store.bucket)
    if value.get('Status'):
        raise ValueError('桶版本控制已启用或暂停，停止本次清理')


def _inventory(store):
    result = {}
    paginator = store.client.get_paginator('list_objects_v2')
    for page in paginator.paginate(Bucket=store.bucket, Prefix=store.prefix):
        for row in page.get('Contents', []):
            digest = row['Key'].rsplit('/', 1)[-1]
            if DIGEST.fullmatch(digest.encode()) and row['Key'] == store._key(digest):
                result[digest] = row
            if len(result) > 100000:
                raise ValueError('集群对象超过 10 万，本次停止扫描')
    return result


def _reachable(store, inventory, start):
    pending, checked = start.intersection(inventory), set()
    last_report = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as executor:
        while pending:
            batch = set(islice(pending, WORKERS))
            pending.difference_update(batch)
            checked.update(batch)
            rows = [inventory[digest] for digest in batch]
            for children in executor.map(lambda row: references(store, row), rows):
                pending.update(children.intersection(inventory) - checked)
            if len(checked) - last_report >= 500:
                last_report = len(checked)
                print(f'已递归校验 {last_report:,} 个引用对象', flush=True)
    return checked


def _scan(queue, store):
    _check_versioning(store)
    cutoff = time.time() - PROTECTION_SECONDS
    inventory = _inventory(store)
    require_snapshots(queue, inventory)
    start = roots(queue)
    print(f'已列举 {len(inventory):,} 个 ST 对象，正在完整核对引用。', flush=True)
    checked = _reachable(store, inventory, start)
    if roots(queue) != start:
        raise ValueError('扫描期间数据库引用发生变化，请复核集群维护状态')
    rows = [row for digest, row in inventory.items()
            if digest not in checked and row['LastModified'].timestamp() < cutoff]
    return sorted(rows, key=lambda row: (-row['Size'], row['Key'])), start


def _confirm(rows):
    phrase = f'确认清理 ST {len(rows)} 个对象'
    try:
        with open('/dev/tty', encoding='utf-8') as terminal:
            print(f'核对预计释放容量后，请原样输入「{phrase}」', flush=True)
            reply = terminal.readline().strip()
    except OSError:
        raise ValueError('请在可交互的 ST Web 容器终端确认') from None
    if reply != phrase:
        raise ValueError('确认文字不匹配，清理已取消')


def _assert_frozen(queue, store, initial_roots):
    if not status(queue)['ready']:
        raise ValueError('ST 维护状态发生变化，停止后续批次')
    if roots(queue) != initial_roots:
        raise ValueError('数据库引用发生变化，停止后续批次')
    _check_versioning(store)


def _delete_one(store, row):
    try:
        head = store.client.head_object(Bucket=store.bucket, Key=row['Key'])
        if ((head.get('ETag') or '').strip('"') != row['ETag'].strip('"')
                or head.get('ContentLength') != row['Size'] or head.get('LastModified') != row['LastModified']):
            return '对象标识发生变化'
        store.client.delete_object(Bucket=store.bucket, Key=row['Key'], IfMatch=row['ETag'])
        return None
    except ClientError as error:
        return _cos_error(error)
    except BotoCoreError as error:
        return type(error).__name__


def _record_batch(log, rows, results):
    count, size = 0, 0
    for row, error in zip(rows, results):
        log.write(json.dumps({'key': row['Key'], 'bytes': row['Size'], 'error': error}, ensure_ascii=False) + '\n')
        if error is None:
            count += 1
            size += row['Size']
    log.flush()
    return count, size


def _delete(queue, store, rows, initial_roots):
    count, size = 0, 0
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', prefix='cos-st-deleted-', suffix='.jsonl',
                                delete=False) as log, ThreadPoolExecutor(max_workers=WORKERS) as executor:
            print(f'删除记录 {log.name}', flush=True)
            for offset in range(0, len(rows), WORKERS):
                if offset % 600 == 0:
                    _assert_frozen(queue, store, initial_roots)
                    print(f'COS 已确认删除 {count:,}/{len(rows):,} 个', flush=True)
                part = rows[offset:offset + WORKERS]
                results = list(executor.map(lambda row: _delete_one(store, row), part))
                removed, freed = _record_batch(log, part, results)
                count += removed
                size += freed
                errors = [error for error in results if error is not None]
                if errors:
                    raise ValueError(f'条件删除返回 {errors[0]}，停止后续批次')
    finally:
        print(f'本次 COS 已确认删除 {count:,} 个，合计 {size / 1024**2:,.2f} MiB。', flush=True)


def cleanup(queue, store, *, scan_only=False):
    with operation(queue):
        print(f'目标桶 {store.bucket} · {store.prefix}', flush=True)
        rows, initial_roots = _scan(queue, store)
        capacity = sum(row['Size'] for row in rows)
        print(f'集群未引用且超过 24 小时 {len(rows):,} 个，预计释放 {capacity / 1024**2:,.2f} MiB。', flush=True)
        if scan_only or not rows:
            return
        model = store.client.meta.service_model.operation_model('DeleteObject')
        if 'IfMatch' not in model.input_shape.members:
            raise ValueError('当前 COS SDK 无法发送 ETag 条件删除')
        _confirm(rows)
        _delete(queue, store, rows, initial_roots)


def main():
    parser = argparse.ArgumentParser(description='在维护状态下批量清理 ST 集群未引用对象')
    parser.add_argument('--scan-only', action='store_true', help='只扫描并显示候选')
    args = parser.parse_args()
    from pymysql import MySQLError
    from webui.case_storage import CaseArchiveStorage

    try:
        load_local_cluster()
        options = settings()
        if options['mode'] != 'mysql' or options.get('scope') != 'st':
            raise ValueError('请在 ST 多实例 Web 容器终端执行')
        storage = CaseArchiveStorage()
        store = Artifacts('st', storage)
        queue = CaseQueue(Database.from_config(), 'st')
        cleanup(queue, store, scan_only=args.scan_only)
    except ClientError as error:
        parser.error(f'COS 操作失败（{_cos_error(error)}）')
    except (BotoCoreError, MySQLError, OSError) as error:
        parser.error(f'清理中断（{type(error).__name__}）')
    except (RuntimeError, ValueError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
