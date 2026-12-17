"""Concurrent case workers using isolated subprocesses and immutable COS checkpoints."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from application.files import read, save
from runner import model_trace
from runner.evaluation import MANUAL_CASE_RETRY_ENV
from runner.paths import PROJECT_ROOT
from runner.runtime import data_root, config_root
from . import case_retry, live_logs, retention
from .contracts import LeaseLost
from .execution import LeaseGuard
from .settings import services


def _restore(store, payload, checkpoint, data):
    run = data / 'runs' / payload['run_id']
    if payload['stage'] == 'prepare':
        store.restore(payload['input'], data / 'input')
    else:
        store.restore(payload['prepared']['snapshot'], run)
    if 'manual_retry' in payload:
        case_retry.restore_observations(store, run, payload['case'], payload['manual_retry'])
    if payload['stage'] == 'aggregate':
        _restore_aggregate(store, payload, run)
    if checkpoint and checkpoint.get('snapshot'):
        store.restore(checkpoint['snapshot'], run)
    run.mkdir(parents=True, exist_ok=True)
    return run


def _restore_aggregate(store, payload, run):
    previous = (payload.get('previous') or {}).get('snapshot')
    if previous:
        store.restore(previous, run)
    for case in payload['cases']:
        if safe_id := case.get('retry_safe_id'):
            case_retry.clear_previous_case(run, safe_id)
        record = case['result'] or case['checkpoint']
        if record and record.get('snapshot'):
            store.restore(record['snapshot'], run)
    save(run / 'cluster-attempts.json', payload['cases'])


def _environment(payload, data):
    from deployment.model_storage import ModelProfileStorage
    from local import ALLOWED
    profile = payload['profile']
    storage = ModelProfileStorage(PROJECT_ROOT)
    storage.restore(storage._key(profile))
    config = read(config_root(PROJECT_ROOT) / profile)
    if set(config) - ALLOWED:
        raise ValueError('固定模型配置字段无效')
    env = dict(os.environ, **config)
    env.update(BENCH_DATA_ROOT=str(data), BENCH_CONFIG_ROOT=str(config_root(PROJECT_ROOT)),
               BENCH_CLUSTER_TASK='1', BENCH_CLUSTER_BARRIER=str(data / 'checkpoint.request'),
               PYTHONUNBUFFERED='1', PYTHONUTF8='1')
    env['BENCH_SCORE_UPDATE'] = '1' if 'score_job' in payload else '0'
    env[MANUAL_CASE_RETRY_ENV] = '1' if 'manual_retry' in payload else '0'
    return env


def _tail(path):
    if not path.exists():
        return ''
    with path.open('rb') as stream:
        stream.seek(max(0, path.stat().st_size - 200000))
        return stream.read(200000).decode('utf-8', 'replace')


def _snapshot(store, run, log, app, payload, *, final=False):
    if retention.enabled(payload):
        from application.score_protocol import progress_reason
        scoring = payload['stage'] == 'rescore'
        reason = progress_reason(run) if scoring else None
        return dict(retention=retention.FORMAT, resume_ready=scoring and not reason, resume_reason=reason,
                    snapshot=retention.capture(store, run, payload, final=final),
                    **live_logs.snapshot(log, app.redact))
    # The task log exposed to users is always redacted; credentials live outside the run.
    target = run / 'cluster-execution.log'
    text = _tail(log)
    target.write_text(app.redact(text[-200000:]), encoding='utf-8')
    # The attempt's maintenance ticket protects already published chunks during capture.
    record = {'snapshot': store.capture(run, chunk_large=True), 'log': store.put(target)}
    record.update(_trace_checkpoint(store, log, app))
    return record


def _trace_checkpoint(store, log, app):
    try:
        text = model_trace.select_log(_tail(model_trace.log_path(log)), True)
        if not text:
            return {'model_trace': None}
        target = log.parent / 'model-trace-checkpoint.log'
        target.write_text(app.redact(text), encoding='utf-8')
        return {'model_trace': store.put(target)}
    except Exception as error:
        print('模型追踪日志暂未保存：' + type(error).__name__, flush=True)
        return {}


def _restore_trace(store, log, checkpoint):
    if checkpoint and checkpoint.get('trace_tail'):
        model_trace.log_path(log).write_text(checkpoint['trace_tail'], encoding='utf-8')
    elif checkpoint and checkpoint.get('model_trace'):
        try:
            store.get(checkpoint['model_trace'], model_trace.log_path(log))
        except Exception as error:
            print('模型追踪日志暂未恢复：' + type(error).__name__, flush=True)


def _monitor(process, store, run, data, log, guard, stop, app, payload):
    resource = payload['stage'] == 'resource'
    checkpoint_at, acknowledged = 0, ''
    publisher = live_logs.Publisher(log, app) if not resource and retention.enabled(payload) else None
    request = data / 'checkpoint.request'
    deadline = time.monotonic() + 172800
    while process.poll() is None:
        guard.check()
        if stop.is_set() or time.monotonic() > deadline:
            raise LeaseLost('Worker 停止或任务超过两天上限；不发布本次结果')
        token = request.read_text(encoding='ascii') if request.exists() else ''
        barrier = token and token != acknowledged
        interval = 5 if resource else 30
        if barrier or time.monotonic() - checkpoint_at > interval:
            record = _resource_checkpoint(store, data, log, app) if resource else _snapshot(store, run, log, app, payload)
            guard.checkpoint(record)
            checkpoint_at = time.monotonic()
            if barrier:
                request.with_suffix('.ack').write_text(token, encoding='ascii')
                acknowledged = token
        elif publisher:
            publisher.tick(guard)
        time.sleep(.3)


def _resource_checkpoint(store, data, log, app):
    target = data / 'resource-execution.log'
    target.write_text(app.redact(_tail(log)), encoding='utf-8')
    progress = data / 'resource-progress.json'
    return dict(log=store.put(target), progress=json.loads(app.redact(progress.read_text(encoding='utf-8'))) if progress.exists() else {})


def _task_environment(payload, data):
    if payload['stage'] != 'resource':
        return _environment(payload, data)
    return dict(os.environ, BENCH_DATA_ROOT=str(data), PYTHONUNBUFFERED='1', PYTHONUTF8='1')


def _process(payload, data, run, log, store, guard, stop, app):
    from local import terminate
    resource = payload['stage'] == 'resource'
    request = data / 'task.json'
    save(request, payload)
    env = _task_environment(payload, data)
    if not resource:
        env[model_trace.LOG_ENV] = str(model_trace.log_path(log))
        env['BENCH_LOG_GENERATION'] = str(guard.lease.generation)
        env['BENCH_LOG_STAGE'] = payload['stage']
    options = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt' else {'start_new_session': True}
    module = 'scheduling.resource_task' if resource else 'scheduling.task'
    with log.open('w', encoding='utf-8') as output:
        guard.check()
        if stop.is_set():
            raise LeaseLost('Worker 正在停止')
        process = subprocess.Popen([sys.executable, '-m', module, str(request)], cwd=PROJECT_ROOT,
                                   env=env, stdout=output, stderr=subprocess.STDOUT, **options)
        try:
            _monitor(process, store, run, data, log, guard, stop, app, payload)
        finally:
            if process.poll() is None:
                terminate(process)
    return process.returncode


def _result(payload, store, run, data, log, app):
    if payload['stage'] == 'resource':
        path = data / 'resource-result.json'
        record = read(path) if path.exists() else {'error': '资源子进程未返回结果，请查看 Worker 日志'}
        return dict(record, **_resource_checkpoint(store, data, log, app))
    record = _snapshot(store, run, log, app, payload, final=True)
    if retention.enabled(payload) and payload['stage'] in {'aggregate', 'rescore'}:
        record['retained_export'] = True
    summary = data / 'task-summary.json'
    if summary.exists():
        view = read(summary)
        if retention.enabled(payload):
            _retained_summary(view, payload, store.manifest(record['snapshot']))
        record['summary'] = view
    archive = run.parent / (run.name + '-results.tar.gz')
    if not retention.enabled(payload) and archive.exists():
        record['archive'] = store.put(archive)
    return record


def _retained_summary(view, payload, files):
    if payload['stage'] == 'case':
        view['cases'] = [row for row in view['cases'] if row['id'] == payload['case']['id']]
        view.pop('evaluation', None)
        view['artifacts'] = []
    else:
        from runner.evidence import REPORT_FILES, classify_report_artifacts
        names = [name for name in files if Path(name).suffix in {'.md', '.json', '.jsonl', '.txt', '.log', '.patch'}
                 and Path(name).name not in {'dataset.jsonl', 'run-config.json'}]
        names.sort(key=lambda name: (name not in REPORT_FILES, name))
        view['artifacts'] = classify_report_artifacts([dict(path=name, size=files[name]['size']) for name in names[:1500]])


def _score_exit(payload, record, code):
    if code or 'score_job' not in payload:
        return code
    summary = record.get('summary') or {}
    if summary.get('metrics') and any(a['path'] == 'report.zh-CN.md' and a['size'] > 0
                                      for a in summary.get('artifacts', [])):
        return 0
    message = record.get('log_tail', '') + '\n评分或中文报告未完整保存，原结果未更新。'
    record['log_tail'] = message[-live_logs.OUTPUT_LIMIT:]
    record['log_truncated'] = record.get('log_truncated', False) or len(message) > live_logs.OUTPUT_LIMIT
    return 1


def _execute(queue, store, lease, settings, stop):
    from webui.service import Dashboard
    payload = dict(lease.payload, takeover=lease.generation > 1)
    if payload['runtime_key'] not in _runtimes():
        raise LeaseLost('执行工具版本不匹配；等待兼容 Worker')
    base = data_root(PROJECT_ROOT) / 'cluster-work'
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=lease.task_id[:12] + '-', dir=base) as temporary:
        data = Path(temporary)
        with LeaseGuard(queue, lease, settings['lease_seconds']) as guard:
            run = data if payload['stage'] == 'resource' else _restore(store, payload, lease.checkpoint, data)
            app = Dashboard(load_jobs=False)
            log = data / 'process.log'
            if not retention.enabled(payload):
                _restore_trace(store, log, lease.checkpoint)
            code = _process(payload, data, run, log, store, guard, stop, app)
            record = _result(payload, store, run, data, log, app)
            code = _score_exit(payload, record, code)
            record.update(exit_code=code, runtime_key=payload['runtime_key'])
            guard.check()
            queue.finish(lease, record, succeeded=code == 0)


def _attempt(queue, store, lease, settings, stop):
    try:
        from .cos_maintenance import writer
        with writer(queue, 'worker'):
            _execute(queue, store, lease, settings, stop)
    except Exception as error:
        # No uncertain attempt can publish. Expiration records loss and bounds takeovers.
        print(f'集群尝试未发布：{lease.task_id}/{lease.generation} {type(error).__name__}', flush=True)


def main():
    queue, store, settings = services()
    queue.runs()
    owner = 'worker_' + uuid.uuid4().hex
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    runtimes = _runtimes()
    print('集群 Worker：' + owner, flush=True)
    from .health import WorkerHealth
    health = WorkerHealth(owner)
    health.tick()
    try:
        with ThreadPoolExecutor(max_workers=settings['worker_slots']) as executor:
            _dispatch(queue, store, settings, owner, stop, runtimes, executor, health)
    finally:
        health.close()


def _dispatch(queue, store, settings, owner, stop, runtimes, executor, health):
    from .web_state import WebState
    state = WebState(queue)
    futures = set()
    try:
        while not stop.is_set():
            futures = {future for future in futures if not future.done()}
            health.tick()
            try:
                queue.worker_heartbeat(owner)
                queue.reconcile()
                if len(futures) < settings['worker_slots']:
                    lease = queue.claim(owner, settings['lease_seconds'], runtimes)
                    if lease:
                        futures.add(executor.submit(_attempt, queue, store, lease, settings, stop))
                health.tick(ready=bool(state.get('resources') and state.get('models')))
            except Exception as error:
                health.tick(ready=False)
                print('集群调度暂不可用：' + type(error).__name__, flush=True)
            stop.wait(.5)
    finally:
        # Report draining before waiting for child processes and executor shutdown.
        stop.set()
        health.close()


def _dsh_runtimes():
    from application.inference_compat import previous_tools
    from reviewers.dsh_skill.adapter import tool_identity
    from .contracts import encode
    import hashlib
    current = tool_identity()
    key = hashlib.sha256(encode(current).encode()).hexdigest()
    versions = [key, retention.PREFIX + key]
    for previous in previous_tools(current):
        legacy = hashlib.sha256(encode(previous).encode()).hexdigest()
        versions.extend([legacy, retention.PREFIX + legacy])
    return versions + [case_retry.runtime_key(v) for v in versions]


def _runtimes():
    from .rescore import RUNTIME as RESCORE_RUNTIME
    from .settings import runtime_key
    from .resources import RUNTIME
    from . import score_updates
    keys = [score_updates.RUNTIME, RUNTIME, RESCORE_RUNTIME, retention.PREFIX + RESCORE_RUNTIME]
    for reviewer in ('lcr', 'server_agent', 'dsh_skill'):
        try:
            if reviewer == 'dsh_skill':
                keys.extend(_dsh_runtimes())
            else:
                key = runtime_key(reviewer)
                keys.extend([key, retention.PREFIX + key])
        except (OSError, ValueError, RuntimeError):
            print('本实例未提供被测工具：' + reviewer, flush=True)
    return keys


if __name__ == '__main__':
    from .config import load_local_cluster
    load_local_cluster()
    main()
