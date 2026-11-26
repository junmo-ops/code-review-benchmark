"""Alibaba OpenCodeReview local Git-range reviewer, using the official native CLI."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from runner.evaluation import observe
from runner.process import capture_process
from runner.storage import save, validate_answer
from reviewers.lcr.adapter import _check_case_source, _create_case_workspace, convert, require_model
from reviewers.lcr.coverage import coverage_issues, normalize_manifest
from reviewers.lcr.logs import redact

CAPABILITIES = frozenset({'git_range', 'findings'})
VERSION = '1.12.9'
CFG = {}
REPO = None


def _binary():
    if os.getenv('BENCH_SERVER_MODE') or os.getenv('BENCH_CONTAINER_ROLE') or os.getenv('BENCH_CLUSTER_TASK'):
        raise ValueError('OpenCodeReview 仅用于本地测评')
    path = os.getenv('BENCH_OCR_BINARY') or shutil.which('opencodereview')
    if path:
        return Path(path).expanduser().resolve(strict=True)
    launcher = shutil.which('ocr')
    if launcher:
        entry = Path(launcher).resolve()
        if entry.name != 'ocr.js' and os.name != 'nt':
            return entry
        package = entry.parent.parent if entry.name == 'ocr.js' else entry.parent / 'node_modules/@alibaba-group/open-code-review'
        resolver = package / 'scripts/platform.js'
        if resolver.is_file():
            script = 'process.stdout.write(require(process.argv[1]).resolveNativeBinary()?.path || "")'
            found = subprocess.run(['node', '-e', script, str(resolver)], capture_output=True, text=True, timeout=10)
            if found.returncode == 0 and Path(found.stdout).is_file():
                return Path(found.stdout).resolve()
    raise ValueError('未找到 OpenCodeReview。请安装 @alibaba-group/open-code-review@1.12.9，或设置 BENCH_OCR_BINARY 指向原生程序')


def tool_identity():
    try:
        path = _binary()
        version = subprocess.run([str(path), 'version'], capture_output=True, text=True, timeout=10, check=True)
        if not re.search(r'^open-code-review v' + re.escape(VERSION) + r'\s', version.stdout, re.MULTILINE):
            raise ValueError('本适配需要 OpenCodeReview v' + VERSION)
        return dict(version=VERSION, binary_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    adapter_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError('无法启动本地 OpenCodeReview，请检查安装和执行权限') from error


def freeze(args, cfg, run):
    cfg['ocr_stream'] = os.getenv('LCR_LLM_STREAM', 'false').lower() in {'true', '1', 'yes', 'on'}
    cfg.update(process_timeout_policy='whole_case_timeout', ocr_options=dict(effort='low', max_tools=50,
               max_tokens_budget=0, concurrency=1), repository_mode='per_case_git_worktrees')
    cfg.pop('lcr_options', None)


def configure(cfg, run):
    global CFG
    CFG = cfg


def process_timeout(item):
    return CFG['timeout_minutes'] * 60


def check_repos(items):
    for item in items:
        _check_case_source(REPO, item)


def _environment(home, preview):
    env = {key: os.environ[key] for key in ('PATH', 'LANG', 'LC_ALL', 'SYSTEMROOT', 'WINDIR',
           'TMPDIR', 'TMP', 'TEMP', 'SSL_CERT_FILE', 'SSL_CERT_DIR') if key in os.environ}
    env.update(HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home / 'config'))
    if not preview:
        require_model(CFG)
        # OCR resolves an endpoint from one complete source. Mixing credentials from
        # the environment with file-based extra_body silently drops the stream setting.
        config = dict(url=os.environ['LCR_LLM_BASE_URL'].rstrip('/') + '/chat/completions',
                      protocol='openai', model=CFG['review_model'], auth_token=os.environ['LCR_LLM_TOKEN'],
                      timeout_sec=CFG['timeout_minutes'] * 60, extra_body={'stream': CFG['ocr_stream']})
        directory = home / '.opencodereview'
        directory.mkdir(mode=0o700)
        fd = os.open(directory / 'config.json', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump({'llm': config}, handle)
    return env


def _invoke(item, run, preview):
    with tempfile.TemporaryDirectory(prefix='bench-ocr-') as temp:
        home = Path(temp)
        workspace = home / 'repo'
        _create_case_workspace(REPO, workspace, item)
        try:
            options = CFG['ocr_options']
            binary = str(_binary())
            env = _environment(home, preview)
            command = [binary, 'review', '--repo', str(workspace), '--from', item.base_commit,
                       '--to', item.head_commit, '--format', 'json', '--model', CFG['review_model'],
                       '--timeout', str(CFG['timeout_minutes'])]
            for key, value in options.items():
                command.extend(['--' + key.replace('_', '-'), str(value)])
            if preview:
                command.append('--preview')
            result = capture_process(command, run / ('preview' if preview else 'raw'), item.safe_id,
                                     cwd=home, env=env, timeout=process_timeout(item),
                                     redact=redact)
            if result.returncode:
                raise ValueError(f'OpenCodeReview 退出码 {result.returncode}，详见案例执行日志')
        finally:
            subprocess.run(['git', '-C', str(REPO), 'worktree', 'remove', '--force', str(workspace)],
                           capture_output=True, check=True, timeout=60)
    if not preview:
        return recover_answer(item, run)


def _stage_review(items, run, preview=False):
    for item in items:
        if preview:
            _invoke(item, run, True)
        else:
            observe(CFG, run, item.safe_id, lambda: _invoke(item, run, False), redact=redact)


def _convert_answer(item, result):
    # The native CLI already supplies the reviewer's prose in content. The code
    # snippets and thinking are separate evidence, not additional findings.
    comments = result.get('comments')
    if not isinstance(comments, list):
        raise ValueError('OpenCodeReview 缺少 comments 数组')
    normalized = []
    for index, comment in enumerate(comments, 1):
        if not isinstance(comment, dict):
            raise ValueError(f'OpenCodeReview 第 {index} 条意见不是对象')
        normalized.append(dict(filePath=comment.get('path'), startLine=comment.get('start_line'),
                               endLine=comment.get('end_line', comment.get('start_line')),
                               description=comment.get('content')))
    answer = convert(item, dict(result, comments=normalized), reviewer='ocr',
                     model=CFG['review_model'], complete_states=('complete',))
    answer['conversion'] = 'OpenCodeReview path/start_line/end_line/content -> official reviewer fields; raw JSON retained'
    return answer


def recover_answer(item, run):
    dest = run / 'results' / (item.safe_id + '.json')
    if dest.exists():
        return validate_answer(item, dest)
    prefix = run / 'raw' / item.safe_id
    execution = json.loads(Path(str(prefix) + '.execution.json').read_text())
    if execution['status'] != 'exited' or execution['exit_code'] != 0:
        raise ValueError('OpenCodeReview 未正常结束，无法恢复答卷')
    result = json.loads(Path(str(prefix) + '.stdout.json').read_text())
    raw_manifest = result.get('manifest') or {}
    inputs = raw_manifest.get('input', {})
    identity = raw_manifest.get('execution', {})
    if (raw_manifest.get('terminal_state') != 'complete'
            or (inputs.get('requested_from'), inputs.get('requested_head')) != (item.base_commit, item.head_commit)
            or identity.get('ocr_version') != 'v' + CFG['tool_hashes']['version']
            or identity.get('model') != CFG['review_model']):
        raise ValueError('OpenCodeReview 完成清单的状态、提交范围、版本或模型与批次不一致')
    manifest = normalize_manifest(raw_manifest, redact)
    if not manifest or coverage_issues(manifest) or (result.get('summary') or {}).get('budget_exceeded'):
        raise ValueError('OpenCodeReview 有未完成文件或已耗尽预算，无法评分')
    if (result.get('llm') or {}).get('model', CFG['review_model']) != CFG['review_model']:
        raise ValueError('OpenCodeReview 实际模型与批次配置不一致')
    answer = _convert_answer(item, result)
    answer.update(runtime=CFG['tool_hashes'], duration_seconds=execution['elapsed_seconds'], trace_id=result.get('trace_id'))
    save(dest, answer)
    return answer


def write_summary(items, run):
    completed = sum((run / 'results' / (item.safe_id + '.json')).is_file() for item in items)
    text = f"# OpenCodeReview 执行记录\n\n工具版本 {CFG['tool_hashes']['version']}，完整答卷 {completed}/{len(items)}。\n"
    (run / 'run-summary.zh-CN.md').write_text(text, encoding='utf-8')
