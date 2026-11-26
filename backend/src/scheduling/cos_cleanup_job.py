"""Run cleanup operations outside the HTTP request while holding the shared barrier."""
import time
import uuid
from threading import Thread

from .artifacts import Artifacts
from .contracts import encode
from .cos_cleanup import delete_preview, save_preview
from .cos_maintenance import CLEANUP_JOB, OPERATION, acquire_operation
from .web_state import WebState


def latest(queue):
    row = WebState(queue).get(CLEANUP_JOB)
    return row['value'] if row else None


def _write(db, scope, job):
    db.execute('INSERT INTO bench_web_state(scope,name,value,revision) VALUES(%s,%s,%s,1) '
               'ON DUPLICATE KEY UPDATE value=VALUES(value),revision=revision+1',
               (scope, CLEANUP_JOB, encode(job)))


def _finish(queue, job):
    with queue._locked() as (db, _):
        _write(db, queue.scope, dict(job, updated_at=time.time()))
        db.execute('DELETE FROM bench_web_state WHERE scope=%s AND name=%s', (queue.scope, OPERATION))


def _run(queue, job, preview_id, logger, redact):
    def report(stage, count):
        now = time.time()
        if stage != job['stage'] or now - job['updated_at'] >= 1:
            job.update(stage=stage, count=count, updated_at=now)
            with queue._locked() as (db, _):
                _write(db, queue.scope, job)

    try:
        store = Artifacts(queue.scope)
        if job['kind'] == 'scan':
            result = save_preview(queue, store, progress=report)
        else:
            result = delete_preview(queue, store, preview_id, progress=report)
        job.update(status='done', result=result)
    except ValueError as error:
        job.update(status='failed', error=redact(str(error)))
    except Exception as error:
        logger.error('COS 清理任务 %s 失败（%s）：%s', job['id'], type(error).__name__, redact(str(error)))
        job.update(status='failed', error='COS 操作失败，请查看 Web 日志后重试')
    _finish(queue, job)


def start(queue, kind, preview_id, logger, redact):
    job = dict(id=uuid.uuid4().hex, kind=kind, status='running', stage='starting', count=0, updated_at=time.time())
    with queue._locked() as (db, _):
        acquire_operation(db, queue.scope)
        _write(db, queue.scope, job)
    thread = Thread(target=_run, args=(queue, dict(job), preview_id, logger, redact), daemon=True,
                    name='cos-cleanup-' + job['id'][:8])
    try:
        thread.start()
    except RuntimeError:
        _finish(queue, dict(job, status='failed', error='无法启动 COS 清理任务，请重试'))
        raise ValueError('无法启动 COS 清理任务，请重试') from None
    return job
