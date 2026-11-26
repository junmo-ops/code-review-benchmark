"""Explicit DSH case retry using the original batch and a fresh execution directory."""
import hashlib
import shutil

from runner.case_attempts import directory, evidence_files
from .contracts import decode, encode
from .recovery import FINISHED, evidence

ACTION = 'retry_failed'
FAILED = {'failed', 'interrupted'}


def runtime_key(base):
    return 'case_retry_v1:' + base


def eligible(run):
    plan = decode(run['plan'])
    return (run['status'] in FINISHED and not plan.get('history_source')
            and plan['spec']['reviewer'] == 'dsh_skill' and bool(decode(run['prepared'])))


def candidates(run, tasks):
    if not eligible(run):
        return []
    plan = decode(run['plan'])
    case_ids = {case['id'] for case in plan['cases']}
    return [task for task in tasks if task['case_id'] in case_ids and task['status'] in FAILED]


def requeue(db, scope, task, lease_attempts):
    payload = decode(task['payload'])
    previous = (evidence(task) or {}).get('snapshot')
    if not previous:
        previous = (payload.get('manual_retry') or {}).get('observations')
    payload = dict(payload, manual_retry={'observations': previous},
                   runtime_key=runtime_key(payload['prepared']['runtime_key']))
    encoded = encode(payload)
    db.execute("UPDATE bench_scheduler_tasks SET status='queued',payload=%s,payload_hash=%s,"
               'checkpoint=NULL,result=NULL,owner=NULL,token=NULL,lease_until=NULL,'
               'max_attempts=%s,updated_at=UTC_TIMESTAMP(6) WHERE scope=%s AND task_id=%s',
               (encoded, hashlib.sha256(encoded.encode()).hexdigest(), task['generation'] + lease_attempts,
                scope, task['task_id']))


def restore_observations(store, run, case, retry):
    snapshot = retry.get('observations')
    if snapshot:
        prefix = 'evaluation-attempts/' + case['safe_id'] + '/'
        names = {name for name in store.manifest(snapshot) if name.startswith(prefix)}
        if names:
            store.restore(snapshot, run, only=names)


def clear_previous_case(run, safe_id):
    # Only the aggregate scratch copy is cleared. Earlier generations retain their COS snapshots.
    attempts = directory(run, safe_id)
    (run / 'results' / (safe_id + '.json')).unlink(missing_ok=True)
    for path in evidence_files(run, safe_id):
        path.unlink()
    if attempts.exists():
        shutil.rmtree(attempts)
