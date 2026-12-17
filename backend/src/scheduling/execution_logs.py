"""Job-scoped, read-only log navigation. Never expose payloads or credentials."""
from . import case_retry, score_updates
from .contracts import decode
from .live_logs import OUTPUT_LIMIT, TRACE_LIMIT, READ_LIMIT


def _target(db, scope, key, job_id):
    db.execute('SELECT job,aggregate_id FROM bench_scheduler_runs WHERE scope=%s AND run_id=%s', (scope, key))
    row = db.fetchone()
    job = decode(row['job']) if row else {}
    if job.get('id') == job_id:
        return key, None, job, row['aggregate_id']
    slot = score_updates.slot(key)
    case = '__score_' + job_id
    db.execute("SELECT JSON_EXTRACT(payload,'$.score_job') AS job FROM bench_scheduler_tasks "
               "WHERE scope=%s AND run_id=%s AND case_id=%s", (scope, slot, case))
    row = db.fetchone()
    job = (decode(row['job']) if row else None) or {}
    if job.get('id') != job_id or job.get('key') != key:
        raise ValueError('任务不存在或已更新，请刷新批次')
    return slot, case, job, None


def _stamp(value):
    return value.isoformat() + '+00:00' if value else None


def _tasks(db, scope, key, job_id):
    run, case, job, aggregate = _target(db, scope, key, job_id)
    query = ("SELECT t.task_id,t.case_id,t.status,t.generation,JSON_EXTRACT(t.payload,'$.stage') AS stage,"
             "JSON_CONTAINS_PATH(t.payload,'one','$.manual_retry') AS manual_retry,"
             "a.generation AS attempt,a.status AS state,a.started_at,a.ended_at "
             "FROM bench_scheduler_tasks t LEFT JOIN bench_scheduler_attempts a "
             "ON a.scope=t.scope AND a.task_id=t.task_id WHERE t.scope=%s AND t.run_id=%s ")
    db.execute(query + ('AND t.case_id=%s ' if case else '') + 'ORDER BY t.created_at,t.task_id,a.generation DESC',
               (scope, run, case) if case else (scope, run))
    tasks = {}
    for row in db.fetchall():
        item = tasks.setdefault(row['task_id'], dict(task_id=row['task_id'], case_id=row['case_id'],
            status=row['status'], generation=row['generation'], stage=decode(row['stage']),
            manual_retry=bool(row['manual_retry']), attempts=[]))
        if row['attempt']:
            item['attempts'].append(dict(generation=row['attempt'], status=row['state'],
                                         start=_stamp(row['started_at']), end=_stamp(row['ended_at'])))
    if job.get('action') == case_retry.ACTION:
        from .dashboard import _retry_log_tasks
        return _retry_log_tasks(tasks.values(), job, aggregate)
    return list(tasks.values())


def _selection(tasks, task_id, attempt):
    if not task_id and not attempt:
        return tasks
    task = next((t for t in tasks if t['task_id'] == task_id), None)
    if not task:
        raise ValueError('所选任务不属于当前批次')
    if not attempt:
        return [task]
    match = next((a for a in task['attempts'] if str(a['generation']) == attempt), None)
    if not match:
        raise ValueError('该次执行记录不存在')
    return [dict(task, generation=match['generation'], status=match['status'], historical=True)]


def _records(db, scope, selected, trace):
    keys = [(t['task_id'], t['generation']) for t in selected
            if t['generation'] and (t['status'] != 'queued' or t.get('historical'))]
    if not keys:
        return {}
    # Read bounded log fields only. In particular, never transfer answer summaries.
    fields = ('log_updated', 'log') + (('trace_tail', 'trace_truncated', 'model_trace') if trace
                                     else ('log_tail', 'log_truncated'))
    columns = ','.join(f"JSON_EXTRACT(src,'$.{field}') AS {field}" for field in fields)
    slots = ','.join(['(%s,%s)'] * len(keys))
    db.execute(f"SELECT task_id,generation,{columns} FROM (SELECT task_id,generation,"
               "COALESCE(result,JSON_EXTRACT(checkpoint,'$.live_log'),checkpoint) AS src "
               "FROM bench_scheduler_attempts WHERE scope=%s AND (task_id,generation) IN (" + slots + ")) logs",
               (scope, *(v for pair in keys for v in pair)))
    return {(r['task_id'], r['generation']): {k:decode(r[k]) for k in fields if r[k] is not None}
            for r in db.fetchall()}


def _content(app, record, trace):
    flag = 'trace_truncated' if trace else 'log_truncated'
    if 'log_tail' in record or 'trace_tail' in record:
        value = record.get('trace_tail' if trace else 'log_tail', '')
        return value, record.get(flag, len(value) >= (TRACE_LIMIT if trace else OUTPUT_LIMIT))
    pointer = record.get('model_trace') if trace else record.get('log')
    if not pointer and not (trace and record.get('log') and 'model_trace' not in record):
        return '', False
    text = app._task_log(dict(result=record, checkpoint=None), trace)
    return text, len(text) >= (READ_LIMIT if trace else 10000)


def read_logs(app, params):
    queue = app.queue
    trace = params.get('view') == 'model-trace'
    with queue.database.transaction() as db:
        tasks = _tasks(db, queue.scope, params['run'], params['job'])
        selected = _selection(tasks, params.get('task'), params.get('attempt'))
        records = _records(db, queue.scope, selected, trace)
    redact = app.evidence_redactor()
    blocks, size, clipped = [], 0, False
    for t in reversed(selected):
        record = records.get((t['task_id'], t['generation']), {})
        content, cut = _content(app, record, trace)
        if trace and not content and not cut:
            continue
        content = redact(content)
        title = f"{t['case_id']} · 第 {t['generation']} 次领取 · {t['status']}"
        if t['status'] == 'queued':
            title = t['case_id'] + ' · 等待领取'
        size += len(title) + len(content) + 2
        if size > READ_LIMIT and blocks:
            clipped = True
            break
        generation = 0 if t['status'] == 'queued' else t['generation']
        blocks.append(dict(task=t['task_id'], generation=generation, status=t['status'], title=title, text=content,
                           updated=record.get('log_updated'), truncated=cut))
        clipped |= cut
    blocks.reverse()
    text = '\n'.join(b['title'] + '\n' + b['text'] for b in blocks)
    return dict(tasks=tasks, blocks=blocks, text=text, truncated=clipped,
                updated=max((r.get('log_updated') or '' for r in records.values()), default=''))
