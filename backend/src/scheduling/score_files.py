"""Read and export the latest score alongside the original batch evidence."""
import hashlib
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory

from runner.evidence import evidence_files
from . import score_updates
from .artifacts import safe_path
from .history import is_history


def current(app, key):
    return score_updates.published(score_updates.records(app.queue, key, compact=True))


class ScoreFiles:
    def __init__(self, original, score):
        self.original, self.score = original, score

    def metric_names(self):
        return self.score.metric_names()

    def file(self, name):
        if name == 'score-config.json':
            return self.score.file('run-config.json')
        if score_updates.score_file(name):
            return self.score.file(name)
        source = self.original.file(name)
        if source is None and name.startswith(('results/', 'review-diffs/')):
            return self.score.file(name)
        return source

    def json(self, name):
        from application.files import read
        path = self.file(name)
        return read(path) if path else {}

    def dataset_row(self, case_id):
        return self.original.dataset_row(case_id)


def _original_files(app, key, directory):
    if is_history(key):
        return app.history.run_dir(key)
    original = app._published(key)
    app.store.restore(original['snapshot'], directory)
    return directory


def export(app, key, publication):
    revision = publication['snapshot']['sha256']
    # Rebuild from the current review evidence (failed cases may have been retried).
    with TemporaryDirectory(dir=app.data) as temporary:
        work = Path(temporary)
        original = _original_files(app, key, work / 'original')
        fresh = work / 'score'
        snapshot = publication['snapshot']
        names = app.store.manifest(snapshot)
        selected = {p for p in names if score_updates.score_file(p)}
        missing = {p for p in names if p.startswith(('results/', 'review-diffs/')) and not (original / p).exists()}
        app.store.restore(snapshot, fresh, only=selected | missing | {'run-config.json'})
        archive = work / 'result.tar.gz'
        name = safe_path(key).name
        with tarfile.open(archive, 'w:gz') as out:
            for path in evidence_files(original):
                relative = path.relative_to(original).as_posix()
                if not score_updates.score_file(relative) and relative != 'score-config.json':
                    out.add(path, arcname=name + '/' + relative, recursive=False)
            for relative in sorted(selected | missing):
                out.add(fresh / relative, arcname=name + '/' + relative, recursive=False)
            out.add(fresh / 'run-config.json', arcname=name + '/score-config.json', recursive=False)
        digest = hashlib.sha256(key.encode()).hexdigest()
        destination = app.data / 'cluster-exports' / digest / revision / (name + '-results.tar.gz')
        destination.parent.mkdir(parents=True, exist_ok=True)
        archive.replace(destination)
        return destination
