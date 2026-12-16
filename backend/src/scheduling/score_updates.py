"""A scoring task belongs to a public batch; only a successful task publishes its score."""
import hashlib
import uuid

from application.files import now
from .contracts import decode, identifier
from .history import is_history

RUNTIME = 'retained_v1:score_update_v1'
ACTIVE = {'queued', 'running', 'cancelling'}
FILTER = "run_id LIKE 'score-%%' AND JSON_CONTAINS_PATH(payload,'one','$.score_job')"


def slot(key):
    return 'score-' + hashlib.sha256(key.encode()).hexdigest()


def _rows(db, scope, key=None, *, compact=False):
    summary = "JSON_EXTRACT(result,'$.summary')"
    if compact:
        summary = f"JSON_REMOVE({summary},'$.cases','$.artifacts','$.errors','$.evaluation')"
    query = ("SELECT task_id,status,JSON_EXTRACT(payload,'$.score_job') AS job,"
             "JSON_EXTRACT(result,'$.snapshot') AS snapshot,JSON_EXTRACT(checkpoint,'$.snapshot') AS checkpoint,"
             "JSON_EXTRACT(COALESCE(result,checkpoint),'$.resume_ready') AS resume_ready,"
             "JSON_EXTRACT(COALESCE(result,checkpoint),'$.resume_reason') AS resume_reason,"
             + summary + ' AS summary FROM bench_scheduler_tasks WHERE scope=%s AND ' + FILTER)
    args = (scope,)
    if key is not None:
        query += ' AND run_id=%s'
        args += (slot(key),)
    db.execute(query + " ORDER BY (status='succeeded'),created_at DESC,task_id DESC", args)
    fields = ('job', 'summary', 'snapshot', 'checkpoint', 'resume_ready', 'resume_reason')
    return [{**row, **{k: decode(row[k]) for k in fields}} for row in db.fetchall()]


def records(queue, key=None, *, compact=False):
    with queue.database.transaction() as db:
        return _rows(db, queue.scope, key, compact=compact)


def published(rows):
    return next((r for r in rows if r['status'] == 'succeeded'), None)


def resumable(row):
    return (row and row['status'] in {'failed', 'cancelled', 'interrupted'} and row['job'].get('rounds') and row['resume_ready']
            and not row.get('resume_reason')
            and (row['snapshot'] or row['checkpoint']))


def check_idle(db, scope, key):
    db.execute("SELECT task_id FROM bench_scheduler_tasks WHERE scope=%s AND run_id=%s "
               "AND status IN ('queued','running','cancelling') AND " + FILTER, (scope, slot(key)))
    if db.fetchone():
        raise ValueError('该批次正在评分，请等待任务结束')


def _discard(db, scope, rows):
    for row in rows:
        for table in ('bench_scheduler_attempts', 'bench_scheduler_tasks'):
            db.execute('DELETE FROM ' + table + ' WHERE scope=%s AND task_id=%s', (scope, row['task_id']))


def on_delete(db, scope, key):
    check_idle(db, scope, key)
    _discard(db, scope, _rows(db, scope, key, compact=True))


def after_success(db, scope, task_id, key):
    _discard(db, scope, [r for r in _rows(db, scope, key, compact=True) if r['task_id'] != task_id])


def _check_source(queue, db, key, expected):
    if is_history(key):
        queue._require_rescore_source(db, key)
        return
    db.execute('SELECT job,status FROM bench_scheduler_runs WHERE scope=%s AND run_id=%s', (queue.scope, key))
    row = db.fetchone()
    if not row or row['status'] not in {'ready', 'succeeded', 'partial', 'failed', 'cancelled'}:
        raise ValueError('请等待原批次执行结束后再评分')
    if expected and decode(row['job'])['id'] != expected:
        raise ValueError('准备评分期间批次已更新，请刷新后重试')


def enqueue(queue, key, job, prepared, pool, expected=None, resume_id=None):
    with queue._locked() as (db, _):
        _check_source(queue, db, key, expected)
        check_idle(db, queue.scope, key)
        rows = _rows(db, queue.scope, key, compact=True)
        if resume_id and (not rows or rows[0]['task_id'] != resume_id or not resumable(rows[0])):
            raise ValueError('续评进度已变更，请刷新后重试')
        previous = published(rows)
        _discard(db, queue.scope, [r for r in rows if r != previous])
        # The slot keys queue records. Each Worker already has an isolated workspace.
        run_name = identifier(key.rsplit('/', 1)[-1])
        payload = dict(stage='rescore', run_id=run_name, runtime_key=RUNTIME, prepared=prepared,
                       profile=job['profile'], score_job=job)
        queue._insert_task(db, slot(key), '__score_' + job['id'], payload, pool, 3)
    return dict(key=key, job_id=job['id'])


def resume(app, key, latest):
    from .rescore import require_progress
    snapshot = resumable(latest)
    if not snapshot:
        raise ValueError(latest.get('resume_reason') or '本次评分没有完整的续评记录')
    require_progress(app.store, snapshot)
    job = dict(latest['job'], id=uuid.uuid4().hex, action='resume_score', created_at=now())
    return enqueue(app.queue, key, job, dict(snapshot=snapshot, runtime_key=RUNTIME), app.cluster['pool'],
                   expected=job.get('source_job'), resume_id=latest['task_id'])


def jobs(rows):
    return [dict(r['job'], score_update=True, status=r['status'], step='评分与报告',
                 message={'running':'正在评分','queued':'等待 Worker','succeeded':'新评分已发布',
                          'failed':'评分失败，已发布结果保持不变','cancelled':'评分已取消'}.get(r['status'], '评分已中断或正在停止'))
            for r in rows]


def stop(queue, job):
    with queue._locked() as (db, _):
        db.execute("UPDATE bench_scheduler_tasks SET status=CASE WHEN status='queued' THEN 'cancelled' "
                   "ELSE 'cancelling' END WHERE scope=%s AND run_id=%s AND case_id=%s AND status IN ('queued','running') "
                   'AND ' + FILTER, (queue.scope, slot(job['key']), '__score_' + job['id']))


def score_file(name):
    return (name.startswith(('metrics/', 'judge/', 'judge-')) or name in {
        'metrics.json', 'evaluation-config.json', 'evaluation-scope.json', 'evaluation-resume.json',
        'translation-audit.json', 'report.zh-CN.md'})


def _blocked_reason(row):
    if row['status'] in {'failed', 'cancelled', 'interrupted'} and row['job'].get('rounds'):
        return row.get('resume_reason')
    return None


def apply(view, rows):
    if view and view.get('score_locked_reason') and view.get('completed') and not view.get('rescore_blocked_reason'):
        view = dict(view, score_locked_reason=None)
    if not view or not rows:
        return view
    view = dict(view, can_resume_score=bool(resumable(rows[0])), score_attempt_status=rows[0]['status'])
    view['resume_blocked_reason'] = _blocked_reason(rows[0])
    row = published(rows)
    if row:
        summary = row['summary']
        view.update({k: summary[k] for k in ('metrics', 'judge_model', 'scored_cases')})
        view['score_revision'] = row['job']['id']
        view['score_protocol'] = summary.get('score_protocol')
        if view.get('status') not in {'reviewing', 'scoring', 'cancelling'}:
            view['status'] = 'scored' if view['total'] == view['scored_cases'] else 'partial_scored'
        view.pop('score_locked_reason', None)
        _details(view, summary)
    if rows[0]['status'] in ACTIVE:
        view.update(status='scoring', rescore_blocked_reason='正在评分，已发布的报告仍可查看。', delete_revision=None)
    return view


def _details(view, summary):
    if 'cases' in summary:
        scores = {c['id']: c for c in summary['cases']}
        view['cases'] = [dict({k:v for k,v in c.items() if k != 'metrics'}, scored=False)
                         for c in view.get('cases', [])]
        for case in view['cases']:
            case.update({k:v for k,v in scores.get(case['id'], {}).items() if k in {'metrics','scored'}})
    if 'artifacts' in summary:
        view['artifacts'] = ([a for a in summary['artifacts'] if score_file(a['path'])]
                             + [a for a in view.get('artifacts', []) if not score_file(a['path'])])


def apply_all(views, rows):
    grouped = {}
    for row in rows:
        grouped.setdefault(row['job']['key'], []).append(row)
    return [apply(view, grouped.get(view['key'])) for view in views]
