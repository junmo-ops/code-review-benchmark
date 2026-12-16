"""Read dashboard cards from scoped MySQL metadata, without restoring COS snapshots."""
from collections import defaultdict
from datetime import timezone
from application.batch_identity import case_set_digest
from webui.scoring_scope import published_count
from . import case_retry, score_updates
from .contracts import decode
from .recovery import finished_status
from .rescore import resume_snapshot

SUMMARY_PATHS = "'$.cases','$.artifacts','$.evaluation','$.errors'"
JOB_STATES = {'preparing': 'queued', 'reviewing': 'running', 'scoring': 'running', 'ready': 'succeeded'}
JOB_STEPS = {'preparing': '创建批次', 'reviewing': '分布式检视', 'scoring': '评分与报告'}


def _read(queue):
    with queue.database.transaction() as db:
        db.execute(
            "SELECT run_id,status,created_at,job,JSON_EXTRACT(plan,'$.spec') AS spec,"
            "JSON_EXTRACT(plan,'$.history_source') AS history_source,"
            "JSON_EXTRACT(plan,'$.cases[*].id') AS planned_ids,prepared IS NOT NULL AS prepared,"
            "JSON_EXTRACT(prepared,'$.summary.cases[*].id') AS initial_ids,"
            "JSON_EXTRACT(result,'$.snapshot') AS snapshot,JSON_EXTRACT(result,'$.resume_ready') AS resume_ready,"
            "JSON_EXTRACT(result,'$.summary.cases[*].scored') AS scored_flags,"
            f"JSON_REMOVE(JSON_EXTRACT(prepared,'$.summary'),{SUMMARY_PATHS}) AS initial,"
            f"JSON_REMOVE(JSON_EXTRACT(result,'$.summary'),{SUMMARY_PATHS}) AS summary "
            "FROM bench_scheduler_runs WHERE scope=%s", (queue.scope,))
        runs = db.fetchall()
        db.execute("SELECT run_id,status,COUNT(*) AS n FROM bench_scheduler_tasks "
                   "WHERE scope=%s AND JSON_UNQUOTE(JSON_EXTRACT(payload,'$.stage'))='case' "
                   "GROUP BY run_id,status", (queue.scope,))
        counts = defaultdict(dict)
        for row in db.fetchall():
            counts[row['run_id']][row['status']] = int(row['n'])
    return runs, counts


def _batch_status(status, view):
    if status in {'preparing', 'cancelling'}:
        return JOB_STATES.get(status, status)
    if status in {'reviewing', 'scoring'}:
        return status
    if status in {'partial', 'failed', 'cancelled'}:
        return 'partial_scored' if view.get('metrics') else status
    return view.get('status', 'pending')


def _card(row, counts):
    initial, aggregate = decode(row['initial']) or {}, decode(row['summary']) or {}
    view = dict(initial, **aggregate)
    job, spec = decode(row['job']), decode(row['spec'])
    plan = dict(spec=spec, history_source=decode(row['history_source']))
    status = row['status']
    if status == 'succeeded':
        status = finished_status(status, [dict(status=name) for name in counts], aggregate)
    record = dict(plan=plan, status=status, prepared=row['prepared'], result=dict(snapshot=decode(row['snapshot'])))
    retry = sum(counts.get(name, 0) for name in case_retry.FAILED) if case_retry.eligible(record) else 0
    ids = decode(row['planned_ids']) or decode(row['initial_ids']) or []
    view.update(case_set_digest=case_set_digest(ids), key=row['run_id'], name=row['run_id'], display_name=job.get('display_name', row['run_id']),
                created=row['created_at'].replace(tzinfo=timezone.utc).isoformat(),
                reviewer=spec['reviewer'], suite=spec['suite'], evaluator=spec['evaluator'],
                status=_batch_status(status, view), total=len(ids),
                can_resume_score=bool(resume_snapshot(record)) and decode(row['resume_ready']) is True,
                retry_failed=dict(count=retry, job_id=job['id']) if retry else None)
    if view.get('metrics') and aggregate.get('scored_cases') is None:
        view['scored_cases'] = published_count(decode(row['scored_flags']) or [], len(ids))
    if not plan['history_source']:
        view['completed'] = counts.get('succeeded', 0)
    return view


def listing(app):
    rows, counts = _read(app.queue)
    views = [_card(row, counts[row['run_id']]) for row in rows] + app.history.views()
    return score_updates.apply_all(views, score_updates.records(app.queue, compact=True))


def jobs(app):
    from .dashboard import _status_message
    with app.queue.database.transaction() as db:
        db.execute('SELECT job,status FROM bench_scheduler_runs WHERE scope=%s', (app.queue.scope,))
        rows = db.fetchall()
    return [dict(decode(row['job']), status=JOB_STATES.get(row['status'], row['status']),
                 step=JOB_STEPS.get(row['status'], ''), message=_status_message(row['status'])) for row in rows] + score_updates.jobs(score_updates.records(app.queue, compact=True))
