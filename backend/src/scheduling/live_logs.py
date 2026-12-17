"""Bounded, redacted attempt logs. Never advance the task's recovery checkpoint."""
from datetime import datetime, timezone
import time

from runner import model_trace
from .contracts import LeaseLost, encode

OUTPUT_LIMIT = 8000
TRACE_LIMIT = 16000
READ_LIMIT = 200000


def _output_tail(text, limit):
    if len(text) <= limit:
        return text
    # Reserve a small part for context when a long traceback or progress bar
    # would otherwise push the last failure and stage marker out of view.
    boundary = len(text) - limit
    important = [line[:240] for line in text[:boundary].splitlines()[:-1]
                 if line.startswith(('[20', '停止：', 'ERROR:', '--- 第 ')) or '限流（HTTP' in line]
    if not important:
        return text[-limit:]
    context = '\n'.join(important[-3:]) + '\n… 部分日志已截断 …\n'
    return context + text[-(limit - len(context)):]


def _part(path, trace, limit, redact):
    if not path.exists():
        return '', False, 0
    with path.open('rb') as stream:
        size = stream.seek(0, 2)
        stream.seek(max(0, size - READ_LIMIT))
        raw = stream.read(READ_LIMIT)
    text = redact(model_trace.select_log(raw.decode('utf-8', 'replace'), trace))
    clipped = size > READ_LIMIT or len(text) > limit
    tail = text[-limit:] if trace else _output_tail(text, limit)
    if trace and clipped and not tail.startswith('[model-trace] '):
        tail = tail.partition('\n')[2]
    return tail, clipped, path.stat().st_mtime


def snapshot(log, redact):
    text, clipped, written = _part(log, False, OUTPUT_LIMIT, redact)
    trace, cut, traced = _part(model_trace.log_path(log), True, TRACE_LIMIT, redact)
    stamp = max(written, traced)
    updated = datetime.fromtimestamp(stamp, timezone.utc).isoformat() if stamp else None
    return dict(log_tail=text, trace_tail=trace, log_truncated=clipped,
                trace_truncated=cut, log_updated=updated)


def _publish(guard, value):
    lease, queue = guard.lease, guard.queue
    with queue._locked() as (db, _):
        queue._require_lease(db, lease)
        db.execute("UPDATE bench_scheduler_attempts SET checkpoint=JSON_SET("
                   "COALESCE(checkpoint,JSON_OBJECT()),'$.live_log',JSON_EXTRACT(%s,'$')) "
                   "WHERE scope=%s AND task_id=%s AND generation=%s AND token=%s AND status='running'",
                   (encode(value), lease.scope, lease.task_id, lease.generation, lease.token))


class Publisher:
    def __init__(self, log, app):
        self.log, self.app = log, app
        self.next_at, self.previous = 0, None

    def tick(self, guard):
        now = time.monotonic()
        if now < self.next_at:
            return
        self.next_at = now + 4
        try:
            paths = (self.log, model_trace.log_path(self.log))
            signature = tuple(p.stat().st_mtime_ns if p.exists() else None for p in paths)
            if signature == self.previous:
                return
            value = snapshot(self.log, self.app.redact)
            if value['log_tail'] or value['trace_tail']:
                _publish(guard, value)
            self.previous = signature
        except LeaseLost:
            raise
        except Exception as error:
            # A diagnostic failure cannot trigger another paid attempt.
            self.next_at = now + 30
            print('日志更新失败，等待下次检查点：' + type(error).__name__, flush=True)
