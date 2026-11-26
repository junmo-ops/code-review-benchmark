"""Public, compact read models for cross-batch navigation."""
from .batch_identity import case_set_digest
from webui.scoring_scope import published_score_count


RUN_FIELDS = ('case_set_digest', 'dataset_sha256', 'key', 'name', 'display_name', 'created', 'suite', 'model', 'reviewer', 'judge_model',
              'evaluator', 'status', 'total', 'completed', 'skill_mode', 'skill_name', 'skill_version',
              'skill_versions', 'simulation', 'metrics', 'can_resume_score', 'retry_failed')
JOB_FIELDS = ('id', 'key', 'display_name', 'action', 'step', 'status', 'message', 'created_at')


def _compact(row, fields):
    return {key: row[key] for key in fields if key in row}


def _local_jobs(app):
    if getattr(app, 'queue_mode', False):
        app.sync()
    with app.lock:
        return [dict(job) for job in app.jobs.values()]


def _public_card(row):
    view = _compact(row, RUN_FIELDS)
    if not view.get('case_set_digest'):
        view['case_set_digest'] = case_set_digest([case.get('id') for case in row.get('cases', [])])
    return dict(view, scored_cases=published_score_count(row))


def runs(app):
    if getattr(app, 'cluster_mode', False):
        from scheduling.workbench import listing
        rows = listing(app)
    else:
        jobs = _local_jobs(app)
        live = {job['key']: job['status'] for job in jobs if job['status'] in {'queued', 'running', 'cancelling'}}
        rows = [dict(row, status=live.get(row['key'], row['status'])) for row in app.queries.workbench()]
    items = [_public_card(row) for row in rows]
    return sorted(items, key=lambda r: (r.get('created') or '', r['key']), reverse=True)


def jobs(app):
    if getattr(app, 'cluster_mode', False):
        from scheduling.workbench import jobs as current
        rows = current(app)
    else:
        rows = _local_jobs(app)
    return sorted((_compact(row, JOB_FIELDS) for row in rows),
                  key=lambda row: row.get('created_at') or '', reverse=True)
