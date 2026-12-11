"""Read just the evidence files used by a case review from its published run."""
import json
import re
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

MAX_BYTES = 96 * 1024 * 1024
ROUND = re.compile(r'metrics/metrics_ocr_[0-9_]+_round_([1-9][0-9]*)\.json')
SINGLE = re.compile(r'metrics/metrics_ocr_[0-9_]+\.json')


class EvidenceFiles:
    def __init__(self, root, manifest=None, restore=None):
        self.root = root.resolve()
        self.manifest = manifest
        self.restore = restore

    def metric_names(self):
        if self.manifest is not None:
            return self.manifest.keys()
        folder = self.root / 'metrics'
        if folder.is_symlink():
            raise ValueError('评分目录包含符号链接')
        return [p.relative_to(self.root).as_posix() for p in folder.glob('*.json')]

    def file(self, name):
        path = self.root / name
        if path.resolve() != path or not path.is_relative_to(self.root):
            raise ValueError('证据路径无效')
        if self.manifest is not None:
            if name not in self.manifest:
                return None
            record = self.manifest[name]
            if type(record.get('size')) is not int or not 0 <= record['size'] <= MAX_BYTES:
                raise ValueError('该证据文件超出在线复核大小限制')
            self.restore(name, record, path)
        if not path.is_file():
            return None
        if path.stat().st_size > MAX_BYTES:
            raise ValueError('该证据文件超出在线复核大小限制')
        return path

    def json(self, name):
        path = self.file(name)
        if path:
            with path.open(encoding='utf-8') as stream:
                return json.load(stream)
        return {}

    def dataset_row(self, case_id):
        path = self.file('dataset.jsonl')
        if path:
            with path.open(encoding='utf-8') as stream:
                for line in stream:
                    if line.strip():
                        row = json.loads(line)
                        if case_id in (row.get('instance_id'), row.get('task_id')):
                            return row
        return {}


@contextmanager
def open_sources(app, key, case_id=None):
    with _original_sources(app, key, case_id) as original:
        if getattr(app, 'cluster_mode', False):
            from scheduling.score_files import ScoreFiles, current
            update = current(app, key)
            if update:
                with TemporaryDirectory() as temp:
                    files = app.store.manifest(update['snapshot'])
                    score = EvidenceFiles(Path(temp), files, lambda _name, ptr, path: app.store.get(ptr, path))
                    yield ScoreFiles(original, score)
                return
        yield original


@contextmanager
def _original_sources(app, key, case_id=None):
    if not getattr(app, 'cluster_mode', False):
        if case_id is not None:
            view = app.queries.detail(key)
            if not view or not any(c['id'] == case_id for c in view.get('cases', [])):
                raise ValueError('该批次没有此案例')
        yield EvidenceFiles(app.run_dir(key))
        return
    from scheduling.history import is_history
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        if is_history(key):
            history = app.history
            record = history.source_record(key)
            if case_id is not None and not any(c['id'] == case_id for c in record['view'].get('cases', [])):
                raise ValueError('该历史批次没有此案例')
            cache = history.cache / record['digest']
            if cache.is_dir():
                yield EvidenceFiles(cache / 'runs' / record['name'])
                return
            storage, files = history.source_files(record)
            def restore(name, pointer, path):
                storage.restore_file(folder, name, pointer)
        else:
            snapshot = app.queue.review_snapshot(key, case_id)
            files = app.store.manifest(snapshot) if snapshot else {}
            def restore(name, pointer, path):
                app.store.get(pointer, path)
        yield EvidenceFiles(folder, files, restore)
