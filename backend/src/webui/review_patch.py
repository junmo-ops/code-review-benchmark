"""Read a frozen case's diff without fetching or checking out a repository."""
import gzip
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from threading import Timer

LIMIT = 256000


def _git_preview(directory, base, head, direct):
    cmd = ['git', '--no-replace-objects', '--git-dir', str(directory), '-c', 'core.quotePath=false',
           'diff', '--no-ext-diff', '--no-textconv', '--no-color', '--src-prefix=a/', '--dst-prefix=b/',
           '--unified=3', *([base, head] if direct else [f'{base}...{head}']), '--']
    env = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='', GIT_TERMINAL_PROMPT='0')
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env) as process:
        timeout = Timer(10, process.kill)
        timeout.start()
        try:
            data = process.stdout.read(LIMIT + 1)
            if len(data) > LIMIT:
                process.kill()
                prefix = data[:LIMIT].rpartition(b'\n')[0]
                return dict(patch=prefix.decode('utf-8', 'replace'), patch_truncated=True)
            if process.wait() == 0:
                return dict(patch=data.decode('utf-8', 'replace'), patch_truncated=False,
                            patch_notice='' if data else '这两个提交之间没有代码差异。')
        finally:
            timeout.cancel()
    return None


def _repository_preview(row, repos, direct=False):
    repo, base, head = (row.get(k) for k in ('repo', 'base_commit', 'head_commit'))
    if not all(isinstance(ref, str) and re.fullmatch('[0-9a-fA-F]{40}', ref) for ref in (base, head)):
        return None
    if not isinstance(repo, str) or not re.fullmatch(r'[\w.-]+/[\w.-]+', repo, re.ASCII):
        return None
    directory = repos.resolve() / repo.replace('/', '__') / '.git'
    try:
        if directory.is_dir() and directory.resolve() == directory:
            return _git_preview(directory, base, head, direct)
    except OSError:
        pass  # Preserve the opinions when the repository or Git is unavailable.
    return None


def preview_name(case_id):
    safe = case_id.replace('/', '__')
    if safe in {'.', '..'} or not re.fullmatch(r'[\w.@-]+', safe, re.ASCII):
        raise ValueError('差异预览的案例标识无效')
    return 'review-diffs/' + safe + '.json.gz'


def save_preview(run, repos, item, direct=False):
    identity = dict(repo=item.repo, base_commit=item.base_commit, head_commit=item.head_commit)
    preview = _repository_preview(identity, repos, direct)
    if preview is None:
        return None
    path = run / preview_name(item.instance_id)
    path.parent.mkdir(exist_ok=True)
    content = json.dumps(dict(**identity, **preview), ensure_ascii=False).encode('utf-8')
    temp = tempfile.NamedTemporaryFile(dir=path.parent, suffix='.tmp', delete=False)
    try:
        with temp:
            temp.write(gzip.compress(content, mtime=0))
        os.replace(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)
    return path


def _published_preview(files, case_id, row):
    path = files.file(preview_name(case_id))
    if path is None:
        return None
    try:
        with gzip.open(path, 'rb') as stream:
            data = json.loads(stream.read(LIMIT * 6 + 4096))
        if (not isinstance(data.get('patch'), str) or type(data.get('patch_truncated')) is not bool
                or any(data.get(k) != row.get(k) for k in ('repo', 'base_commit', 'head_commit'))):
            raise ValueError('preview identity')
        return {k: data[k] for k in ('patch', 'patch_truncated', 'patch_notice') if k in data}
    except (OSError, EOFError, ValueError, AttributeError):
        return dict(patch='', patch_truncated=False, patch_notice='已发布的差异预览无法校验，请核对批次证据。')


def review_patch(row, repos, files, case_id, cluster):
    saved = row.get('diff_patch') or (row.get('commit_to_review') or {}).get('patch_to_review')
    if isinstance(saved, str) and saved:
        return dict(patch=saved[:LIMIT], patch_truncated=len(saved) > LIMIT)
    # Historical suites can have identifiers outside the Git runner's filename protocol.
    if row.get('instance_id') == case_id and re.fullmatch(r'[\w.@/-]+', case_id, re.ASCII):
        published = _published_preview(files, case_id, row)
        if published:
            return published
    cfg = files.json('run-config.json') if row.get('repo') else {}
    notice = ('此批次没有已发布的代码差异，请在 Worker 中补取本批次的差异预览。' if cluster else
              '案例未附差异正文，当前服务也没有可读取的冻结仓库版本。')
    return _repository_preview(row, repos, cfg.get('diff_mode') == 'direct') or dict(
        patch='', patch_truncated=False, patch_notice=notice)
