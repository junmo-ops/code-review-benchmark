"""Existing HTTP contract backed by shared run records instead of local job files."""
import json
from pathlib import Path
import tempfile
import uuid
from application.files import now, read
from runner import model_trace
from runner.evidence import classify_report_artifacts
from webui.service import Dashboard, ROOT
from . import case_retry, retention, score_updates
from .settings import concurrency_limit, services
from .contracts import identifier
from .history import RunHistory, is_history
from .workflow import DELETABLE_RUN_STATES


class ClusterQueries:
    def __init__(self, app):
        self.app = app

    def all(self, details=False):
        runs = [self.app.describe(row['run_id'], row=row) for row in self.app.records.values()]
        views = score_updates.apply_all(runs + self.app.history.views(), score_updates.records(self.app.queue))
        return sorted(views, key=lambda row: row['created'], reverse=True)

    def detail(self, key):
        view = self._base_detail(key)
        if not view:
            return None
        from .rescore import resume_snapshot, saved_reason
        updates = score_updates.records(self.app.queue, key)
        view = score_updates.apply(view, updates)
        if view.get('metrics') and view['suite'] == 'aacr' and view['evaluator'] == 'original' and not view.get('score_protocol'):
            view['score_protocol'] = '历史版本未记录'
        if view.get('can_resume_score'):
            snapshot = score_updates.resumable(updates[0]) if updates else resume_snapshot(self.app.records.get(key))
            if snapshot:
                reason = saved_reason(self.app.store, snapshot)
                view.update(can_resume_score=not reason, resume_blocked_reason=reason)
        return view

    def _base_detail(self, key):
        if is_history(key):
            return self.app.history.detail(key)
        row = self.app.records.get(key)
        if row is None:
            return None
        from .rescore import blocked_reason, resume_snapshot
        tasks = () if row['plan'].get('history_source') else self.app.queue.tasks(key)
        view = self.app.describe(key, tasks=tasks, row=row)
        count = len(case_retry.candidates(row, tasks))
        return dict(view, rescore_blocked_reason=blocked_reason(view),
                    can_resume_score=bool(resume_snapshot(row)),
                    delete_revision=row['job']['id'] if row['status'] in DELETABLE_RUN_STATES else None,
                    retry_failed=dict(count=count, job_id=row['job']['id']) if count else None)

    def page(self, page=1, page_size=10, suite='', search=''):
        if type(page) is not int or page < 1 or not 1 <= page_size <= 100:
            raise ValueError('分页参数无效')
        rows = self.all()
        rows = [row for row in rows if (not suite or row['suite'] == suite)
                and search.casefold() in (row['name'] + (row['model'] or '')).casefold()]
        total = len(rows)
        page = min(page, max(1, (total + page_size - 1) // page_size))
        return dict(items=rows[(page-1)*page_size:page*page_size], total=total, page=page, page_size=page_size)


class ClusterDashboard(Dashboard):
    queue_mode = True
    cluster_mode = True

    def __init__(self, root=ROOT):
        super().__init__(root, load_jobs=False)
        self.queue, self.store, self.cluster = services(root)
        limit = self.queue.bootstrap(concurrency_limit())
        print(f'集群就绪：{self.cluster["scope"]}；全局并发上限 {limit}', flush=True)
        self.records = {}
        self.history = RunHistory(self.queue, root)
        self.queries = ClusterQueries(self)
        self.sync()
        from .web_catalog import WebCatalog
        from .web_uploads import SharedUploads
        self.shared_catalog = True
        self.web_catalog = WebCatalog(self)
        self.shared_uploads = SharedUploads(self.web_catalog)

    def sync(self):
        self.records = {row['run_id']: row for row in self.queue.runs()}
        self.jobs = {}
        for row in self.records.values():
            job = dict(row['job'])
            status = row['status']
            job.update(status={'preparing':'queued', 'reviewing':'running', 'scoring':'running',
                               'ready':'succeeded'}.get(status, status),
                       step={'preparing':'创建批次','reviewing':'分布式检视','scoring':'评分与报告'}.get(status, ''),
                       message=_status_message(status))
            if status != 'preparing':
                job['started_at'] = row['created_at'].isoformat() + '+00:00'
            if status in {'ready', 'succeeded', 'partial', 'failed', 'cancelled'}:
                job['ended_at'] = row['updated_at'].isoformat() + '+00:00'
            self.jobs[job['id']] = job
        self.jobs.update({j['id']: j for j in score_updates.jobs(score_updates.records(self.queue, compact=True))})
        self.active = next((job['id'] for job in self.jobs.values() if job['status'] == 'running'), None)

    def enqueue(self, job, request, spec):
        job['display_name'] = request.get('display_name') or job.get('display_name') or job['key']
        if spec is None:
            if request['action'] == 'recover':
                self._recover(job, request.get('task'))
            elif request['action'] == case_retry.ACTION:
                self.queue.retry_failed(job['key'], job, request.get('expected_job'))
            else:
                self.queue.operate(job['key'], job, request['action'])
        else:
            self._create(job, spec)
        self.sync()
        return dict(job_id=job['id'], key=job['key'])

    def _recover(self, job, case_id):
        from .recovery import available, inspect
        row = self.records[job['key']]
        case = next((case for case in row['plan']['cases'] if case['id'] == case_id), None)
        task = next((task for task in self.queue.tasks(job['key']) if task['case_id'] == case_id), None)
        if not case or not task or not available(task, row['plan']['spec']['reviewer']):
            raise ValueError('请选择一个有保存证据的未完成服务端 Agent 案例，继续查询原任务')
        expected = inspect(self.store, task, case['safe_id'])
        self.queue.recover_agent(job['key'], job, case_id, expected)

    def catalog(self):
        from webui.case_assets import _registry
        hidden = set(_registry(self.data).get('hidden_builtins', []))
        catalog = super().catalog()
        for suite in catalog:
            suite['datasets'] = [item for item in suite['datasets'] if item['id'] not in hidden]
        return catalog

    def _create(self, job, spec):
        from runner.cloud import checked_instances
        from webui.profiles import save_run_profile
        from local import ALLOWED
        if spec['suite'] in {'mcr', 'ccrab'} or spec['reviewer'] == 'cline_skill':
            raise ValueError('集群当前支持单轮 LCR、服务端 Agent 和 DSH；多轮/修复任务使用单实例部署')
        from .settings import runtime_key
        spec = dict(spec, case_jobs=1, cluster_runtime=retention.PREFIX + runtime_key(spec['reviewer']))
        resource_revision = self.web_catalog.versions['resources']
        dataset = self.dataset_path(spec['dataset'])
        items = checked_instances(dataset, spec['suite'])
        if any(item.instance_id.startswith('__') for item in items):
            raise ValueError('案例标识不能使用集群内部任务前缀 __')
        cases = [dict(id=item.instance_id, repo=item.repo, safe_id=item.safe_id) for item in items]
        env = self.environment(job['profile'])
        profile = save_run_profile(self, {key: value for key, value in env.items() if key in ALLOWED})
        job['profile'] = profile
        job['resource_dataset'] = spec['dataset']
        # No model secrets are in the input manifest or SQL payload.
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)
            (target / 'dataset.jsonl').write_bytes(dataset.read_bytes())
            _copy_skills(self, spec, target)
            record = self.store.capture(target)
        pool = self.cluster['pool']
        self.queue.create(job, spec, record, cases, pool, profile, resource_revision=resource_revision)

    def submit(self, request):
        if request.get('action') == 'rescore':
            from .rescore import submit
            return submit(self, request)
        if request.get('action') == 'resume_score':
            from .rescore import resume
            return resume(self, request)
        if is_history(request.get('key')):
            raise ValueError('请从批次详情选择裁判并提交评分')
        self.sync()
        if request.get('action') == 'create' and request.get('name') in self.records:
            raise ValueError('批次名已存在')
        if request.get('action') != 'create':
            key = request.get('key')
            if key not in self.records:
                raise ValueError('集群只操作共享数据库中登记的批次')
            if request.get('retry') or (request.get('task') and request.get('action') != 'recover'):
                raise ValueError('集群仅支持服务端 Agent 的原任务查询恢复，不支持在原批次重新提交检视')
            row = self.records[key]
            job = dict(row['job'], id=uuid.uuid4().hex, action=request.get('action'),
                       status='queued', created_at=now())
            return self.enqueue(job, request, None)
        return super().submit(request)

    def describe(self, key, *, tasks=None, row=None):
        identifier(key)
        row = row if row is not None else self.records[key]
        spec, job = row['plan']['spec'], row['job']
        result = row['result'] or row['prepared'] or {}
        value = dict(result.get('summary') or {})
        history_source = row['plan'].get('history_source')
        if history_source:
            value = dict(row['prepared']['summary'], **value)
            value['history_source'] = history_source
            cases = value['cases']
        else:
            case_views = _case_views(row, self.queue.tasks(key) if tasks is None else tasks)
            _scored_cases(row, case_views)
            cases = list(case_views.values())
        value.update(key=key, name=key, display_name=job.get('display_name', key), suite=spec['suite'], reviewer=spec['reviewer'],
                     model=value.get('model', '—'), judge_model=value.get('judge_model', '—'),
                     evaluator=spec['evaluator'], created=job['created_at'], profile=job['profile'],
                     cases=cases, total=len(cases), completed=sum(c['status']=='complete' for c in cases),
                     cluster_status=row['status'], distributed=True)
        from application.inference import describe as inference_description
        value.setdefault('review_parameters', inference_description(spec))
        value.setdefault('status', 'pending')
        value.setdefault('metrics', {})
        value['artifacts'] = classify_report_artifacts(value.get('artifacts', []))
        if row['status'] in {'partial', 'failed', 'cancelled'}:
            value['status'] = 'partial_scored' if value['metrics'] else row['status']
        if row['status'] in {'reviewing', 'scoring'}:
            value['status'] = row['status']
        return value

    def snapshot(self, compact=False):
        self.sync()
        value = super().snapshot(compact=compact)
        value.update(queue_mode=True, cluster_mode=True, worker_ready=self.queue.meta('heartbeat') is not None,
                     recovery_required=False, storage_mode='persistent',
                     run_storage={'enabled':True, 'status':'ready', 'message':'MySQL 调度 / COS 逐次证据持久化'})
        return value

    def _published(self, key):
        identifier(key)
        self.sync()
        row = self.records.get(key)
        if not row:
            raise ValueError('批次不存在')
        record = row['result'] or row['prepared']
        if not record or not record.get('snapshot'):
            raise ValueError('批次尚未生成可下载文件')
        return record

    def export_file(self, key):
        from . import score_files
        if update := score_files.current(self, key):
            return score_files.export(self, key, update)
        from .history import package_run
        if is_history(key):
            folder = self.history.materialize_export(key)
            return folder.with_name(folder.name + '-results.tar.gz')
        record = self._published(key)
        digest = record['snapshot']['sha256']
        identifier(digest, 64)
        if not record.get('archive') and not record.get('retained_export'):
            raise ValueError('批次尚未生成可下载的结果')
        directory = self.data / 'cluster-exports' / digest
        archive = directory / (key + '-results.tar.gz')
        directory.mkdir(parents=True, exist_ok=True)
        with self.lock:
            if archive.is_file():
                return archive
            if record.get('archive'):
                self.store.get(record['archive'], archive)
            else:
                with tempfile.TemporaryDirectory(dir=directory) as temporary:
                    stage = Path(temporary) / key
                    self.store.restore(record['snapshot'], stage)
                    package_run(stage)
                    stage.with_name(archive.name).replace(archive)
        return archive

    def artifact(self, key, relative):
        original_history = is_history(key)
        from .artifacts import safe_path
        name = safe_path(relative)
        if name.suffix not in {'.md', '.json', '.jsonl', '.txt', '.patch', '.log'} or name.name in {'dataset.jsonl', 'run-config.json'}:
            raise ValueError('文件不在此批次可查看的证据清单中')
        if score_updates.score_file(relative):
            from .score_files import current
            if update := current(self, key):
                return self._read_snapshot(update['snapshot'], relative, as_text=True)
        if original_history:
            return self.history.artifact(key, relative)
        return self._read_published(key, relative, as_text=True)

    def _read_published(self, key, name, *, as_text=False):
        return self._read_snapshot(self._published(key)['snapshot'], name, as_text=as_text)

    def _read_snapshot(self, snapshot, name, *, as_text=False):
        files = self.store.manifest(snapshot)
        if name not in files:
            raise ValueError('文件不在此批次可查看的证据清单中')
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'artifact'
            self.store.get(files[name], path)
            if not as_text:
                return read(path)
            with path.open('rb') as stream:
                raw = stream.read(1024 * 1024)
            return dict(text=self.redact(raw.decode('utf-8', 'replace')), truncated=path.stat().st_size > len(raw))

    def config(self, key):
        if is_history(key):
            return self.history.config(key)
        return self._read_published(key, 'run-config.json')

    def run_dir(self, key):
        if is_history(key):
            return self.history.run_dir(key)
        return super().run_dir(key)

    def logs(self, job_id, *, trace_only=False):
        self.sync()
        if job_id not in self.jobs:
            raise ValueError('任务不存在')
        job = self.jobs[job_id]
        key = job['key']
        if job.get('score_update'):
            tasks = self.queue.tasks(score_updates.slot(key))
            task = next((t for t in tasks if t['case_id'] == '__score_' + job_id), None)
            return dict(text=self.redact(self._task_log(task, trace_only)) if task else '', truncated=False)
        tasks = self.queue.tasks(key)
        retry = job['action'] == case_retry.ACTION
        if retry:
            tasks = _retry_log_tasks(tasks, job, self.records[key]['aggregate_id'])
        output = []
        length = 0
        for task in reversed(tasks):
            content = self._task_log(task, trace_only)
            if trace_only and not content:
                continue
            block = _retry_log_title(task) if retry else task['case_id'] + '：' + task['status']
            if content:
                block += '\n' + content
            length += len(block) + bool(output)
            output.append(block)
            if length > 200000:
                break
        text = '\n'.join(reversed(output))
        return dict(text=self.redact(text[-200000:]), truncated=len(text)>200000)

    def _task_log(self, task, trace_only):
        checkpoint = task['checkpoint'] or {}
        record = task['result'] or checkpoint
        if 'log_tail' in record:
            return record.get('trace_tail' if trace_only else 'log_tail', '')
        pointer = record.get('log')
        if trace_only:
            pointer = record.get('model_trace', checkpoint.get('model_trace', pointer))
        if not pointer:
            return ''
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'log'
            self.store.get(pointer, path)
            text = model_trace.select_log(path.read_text(encoding='utf-8', errors='replace'), trace_only)
        return text if trace_only else text[-10000:]

    def stop(self, job_id, actor=None):
        self.sync()
        if job_id not in self.jobs:
            raise ValueError('任务不存在')
        job = self.jobs[job_id]
        if job.get('score_update'):
            return score_updates.stop(self.queue, job)
        self.queue.cancel_run(job['key'])

    def delete_run(self, key, revision, actor):
        if is_history(key):
            return self.history.delete_run(key, revision, actor)
        return self.queue.delete_run(key, revision, actor)

    def acknowledge_recovery(self, actor):
        raise ValueError('集群按租约自动接手，无需恢复本地队列')

    def shutdown(self):
        from webui.case_import import stop
        stop(self)


def _retry_log_tasks(tasks, job, aggregate):
    ids = job.get('retry_cases')
    if ids is None:
        # Older jobs did not bind individual retries to a job ID.
        return [t for t in tasks if t['manual_retry'] or t['task_id'] == aggregate]
    selected = set(ids)
    return [t for t in tasks if t['case_id'] in selected or t['task_id'] == aggregate]


def _retry_log_title(task):
    name = '评分与报告' if task['case_id'].startswith('__aggregate_') else task['case_id']
    if task['status'] == 'queued':
        return name + ' · 已排队，等待 Worker 领取'
    return f"{name} · 第 {task['generation']} 次领取 · {task['status']}"


def _copy_skills(app, spec, target):
    import shutil
    from webui.skill_assets import version_folder
    for version in spec.get('skill_versions', []):
        folder = version_folder(app, version)
        shutil.copytree(folder, target / 'skills' / version)


def _scored_cases(row, cases):
    if not row['result'] or not row['result'].get('summary'):
        return
    for case in row['result']['summary'].get('cases', []):
        if case['id'] in cases:
            # Old aggregate coverage remains frozen; it must not overwrite a new query's status.
            cases[case['id']].update({key: case[key] for key in ('scored', 'metrics') if key in case})


def _case_views(row, tasks):
    from .recovery import available, FINISHED
    # A published score with no per-case record cannot establish whether this case was included.
    default_score = None if (row.get('result') or {}).get('summary', {}).get('metrics') else False
    cases = {case['id']: dict(case, status='pending', scored=default_score) for case in row['plan']['cases']}
    for task in tasks:
        if task['case_id'] not in cases:
            continue
        current = cases[task['case_id']]
        result_case = next((case for case in (task['result'] or {}).get('summary', {}).get('cases', [])
                            if case['id'] == task['case_id']), {})
        current.update(result_case)
        status = result_case.get('status', 'complete') if task['status'] == 'succeeded' else task['status']
        current.update(status=status, scored=default_score, worker=task['owner'], attempts=task['generation'],
                       can_query_remote=row['status'] in FINISHED and available(task, row['plan']['spec']['reviewer']))
    return cases


def _status_message(status):
    return {'preparing':'等待兼容版本 Worker 创建批次', 'reviewing':'多个 Worker 正在检视案例',
            'scoring':'案例已结束，正在统一评分并生成报告', 'ready':'批次已创建，可开始检视',
            'succeeded':'任务完成，结果已保存到 COS', 'failed':'任务失败，已保存的证据保留',
            'partial':'部分完成；报告或评分仅覆盖已完成答卷，未完成案例可查看日志',
            'cancelling':'正在停止各实例任务', 'cancelled':'任务已停止'}.get(status, status)
