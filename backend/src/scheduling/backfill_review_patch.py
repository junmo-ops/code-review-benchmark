"""Publish missing AACR diff previews for a finished distributed batch."""
import argparse
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

from application.files import read
from runner.cloud import checked_instances
from webui.automatic_repositories import prepare_cases, sources
from webui.repository_sources import valid_records
from webui.review_patch import preview_name, save_preview
from .contracts import decode, encode, identifier
from .cos_maintenance import writer
from .recovery import FINISHED
from .settings import services


def _published(db, scope, key):
    db.execute('SELECT status,aggregate_id,result FROM bench_scheduler_runs WHERE scope=%s AND run_id=%s',
               (scope, key))
    row = db.fetchone()
    if not row or row['status'] not in FINISHED:
        raise ValueError('当前 scope 下没有这个已结束的集群批次')
    result = decode(row['result']) or {}
    if not result.get('snapshot'):
        raise ValueError('批次没有已发布的汇总快照')
    return row['aggregate_id'], result


def _repositories(run, dataset, items, cfg):
    digest = hashlib.sha256(dataset.read_bytes()).hexdigest()
    if cfg.get('dataset_sha256') != digest:
        raise ValueError('冻结案例清单校验失败')
    binding = run / 'repository-sources.json'
    if not binding.exists():
        return sources(items)  # Same default as the case worker.
    pinned = read(binding)
    refs = pinned['repositories']
    if (pinned.get('dataset_sha256') != digest or not valid_records(refs)
            or any(item.repo.replace('/', '__') not in refs for item in items)):
        raise ValueError('冻结仓库来源与案例清单不一致')
    return refs


def _generate(store, files, run, refs, items, direct):
    by_repo = {}
    for item in items:
        if preview_name(item.instance_id) not in files:
            by_repo.setdefault(item.repo, []).append(item)
    added = {}
    for repo, cases in by_repo.items():
        print(f'读取冻结仓库 {repo}，共 {len(cases)} 个案例', flush=True)
        with TemporaryDirectory() as work:
            data = Path(work)
            prepare_cases(data, cases, refs)
            for item in cases:
                path = save_preview(run, data / 'repos', item, direct)
                if path is None:
                    raise ValueError('无法从冻结提交生成差异：' + item.instance_id)
                added[preview_name(item.instance_id)] = store.put(path, reuse=True)
    return added


def backfill(queue, store, key, case_id=None):
    identifier(key)
    with writer(queue, 'backfill_review_patch'), TemporaryDirectory() as folder:
        with queue.database.transaction() as db:
            original = _published(db, queue.scope, key)
        result = original[1]
        run = Path(folder)
        snapshot = result['snapshot']
        files = store.manifest(snapshot)
        store.restore(snapshot, run, only={'dataset.jsonl', 'repository-sources.json', 'run-config.json'})
        cfg = read(run / 'run-config.json')
        if cfg['suite']['id'] != 'aacr':
            raise ValueError('此命令用于缺少差异正文的 AACR 集群批次')
        dataset = run / 'dataset.jsonl'
        items = checked_instances(dataset, 'aacr')
        refs = _repositories(run, dataset, items, cfg)
        selected = [i for i in items if case_id is None or i.instance_id == case_id]
        if not selected:
            raise ValueError('案例不在此批次的冻结清单中')
        added = _generate(store, files, run, refs, selected, cfg.get('diff_mode') == 'direct')
        if not added:
            return 0
        if len(files) + len(added) > 20000:
            raise ValueError('补取后的快照超过文件数量上限')
        new_snapshot = store.put_manifest(dict(files, **added), reuse=True)
        with queue._locked() as (db, _):
            if _published(db, queue.scope, key) != original:
                raise ValueError('补取期间批次已有更新，请重新执行')
            db.execute('UPDATE bench_scheduler_runs SET result=%s WHERE scope=%s AND run_id=%s',
                       (encode(dict(result, snapshot=new_snapshot)), queue.scope, key))
        return len(added)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True, help='已结束的集群批次编号')
    parser.add_argument('--case', help='只补取该案例，可省略')
    args = parser.parse_args()
    queue, store, _ = services()
    print(f'范围 {queue.scope} · 批次 {args.run}', flush=True)
    count = backfill(queue, store, args.run, args.case)
    print(f'已补充 {count} 个差异预览，可刷新案例复核室。')


if __name__ == '__main__':
    main()
