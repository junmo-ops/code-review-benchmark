"""Durable files for newly created distributed evaluations."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from application.files import read

FORMAT = 'retained_v1'
PREFIX = FORMAT + ':'
ROOT_FILES = {
    'dataset.jsonl', 'repository-sources.json', 'run-config.json', 'dsh-frozen-config.json',
    'cloud-status.json', 'metrics.json', 'dsh-system-error.json', 'evaluation-config.json', 'evaluation-scope.json',
    'evaluation-resume.json', 'evaluation-summary.json', 'judge-requests.json', 'judge-checkpoints.json',
    'judge-audit.json', 'translation-audit.json', 'answer-reuse.json', 'cluster-attempts.json',
    'report.zh-CN.md', 'run-summary.zh-CN.md', 'run-summary.json', 'cluster-execution.md',
}
PROGRESS_FILES = {'judge-requests.json', 'judge-checkpoints.json'}
RAW_SUFFIXES = ('.execution.json', '.outcome.json', '.remote.json', '.simulation.json',
                '.requests.json', '.skill-integrity.json', '.skill-load.json', '.skill-support.json')


def enabled(payload):
    key = payload.get('prepared', {}).get('runtime_key') or payload.get('runtime_key', '')
    return key.startswith(PREFIX)


def _case_file(relative, case):
    parts = relative.parts
    if parts[0] == 'review-diffs':
        return parts == ('review-diffs', case + '.json.gz')
    if parts[0] in {'results', 'diagnostics'}:
        return parts == (parts[0], case + '.json')
    if parts[0] == 'attempts':
        return len(parts) == 3 and parts[1].startswith(case + '-')
    if parts[0] in {'evaluation-attempts', 'execution-attempts'}:
        return parts[1:2] == (case,)
    return (parts[0] == 'raw' and relative.name.startswith(case + '.')) or parts == ('dsh-system-error.json',)


def _keep(relative):
    parts = relative.parts
    if len(parts) == 1:
        return relative.name in ROOT_FILES
    group = parts[0]
    if group == 'review-diffs':
        return len(parts) == 2 and relative.name.endswith('.json.gz')
    if group in {'results', 'metrics', 'evaluation-attempts', 'skill', 'skills'}:
        return True
    if group == 'judge':
        return not relative.name.endswith('.request.json')
    if group == 'diagnostics':
        return len(parts) == 2 and relative.suffix == '.json'
    if group == 'attempts':
        return relative.name == 'attempt.json'
    if group == 'execution-attempts':
        return relative.name == 'attempt.json' or relative.name.endswith('.requests.json')
    if group != 'raw' or len(parts) != 2:
        return False
    return relative.name.endswith(RAW_SUFFIXES)


def _usage_file(source, target):
    def fields(row):
        return {k: row[k] for k in ('usage', 'status', 'http_status', 'retries') if k in row}
    rows = []
    for record in read(source):
        item = fields(record)
        if 'transmissions' in record:
            item['transmissions'] = [fields(tx) for tx in record['transmissions']]
        rows.append(item)
    target.write_text(json.dumps(rows, separators=(',', ':')), encoding='utf-8')
    return target


def _skill_events(source, target, roots):
    # Keep genuine calls involving a bound Skill, consumed by the frozen report renderer.
    # Tool results, prompts and the rest of the transcript never enter the snapshot.
    from reviewers.dsh_skill.loading import _call_data
    with source.open(encoding='utf-8') as events, target.open('w', encoding='utf-8') as output:
        for line in events:
            call = _call_data(line)
            if call and (call.get('name') == 'skill' or
                         any(root in json.dumps(call.get('arguments', {}), ensure_ascii=False) for root in roots)):
                output.write(line)
    return target if target.stat().st_size else None


def _combination_roots(run, cfg, case):
    from reviewers.dsh_skill.loading import _content_roots
    path = run / 'results' / (case + '.json')
    if not read(path).get('skill', {}).get('members'):
        return ()
    return _content_roots(cfg, run / 'raw' / case)[1]


class RunFiles:
    def __init__(self, run, payload, target):
        self.stage = payload['stage']
        self.case = payload.get('case', {}).get('safe_id')
        cfg = read(run / 'run-config.json') if (run / 'run-config.json').is_file() else {}
        self.reviewer = cfg.get('reviewer')
        self.dsh_case = self.case if self.reviewer == 'dsh_skill' else None
        self.has_answer = bool(self.dsh_case and (run / 'results' / (self.case + '.json')).is_file())
        self.roots = _combination_roots(run, cfg, self.case) if self.has_answer else ()
        self.target = target

    def select(self, relative, source):
        if self.case and not _case_file(relative, self.case):
            return None
        # An answer published halfway through this traversal belongs to the next checkpoint.
        if self.dsh_case and relative.parts[0] == 'results' and not self.has_answer:
            return None
        if relative.parts[0] == 'raw' and self.reviewer == 'dsh_skill':
            return self.skill_file(relative, source)
        return self.durable_file(relative, source)

    def skill_file(self, relative, source):
        if relative.name.endswith('.manifest.json'):
            return source if self.roots or self.stage == 'aggregate' else None
        if '.session-' in relative.name and relative.suffix == '.jsonl':
            if self.stage == 'aggregate':
                return source
            return _skill_events(source, self.target, self.roots) if self.roots else None
        return self.durable_file(relative, source)

    def durable_file(self, relative, source):
        if not _keep(relative):
            return None
        if relative.name.endswith('.requests.json') and relative.parts[0] in {'raw', 'execution-attempts'}:
            return _usage_file(source, self.target)
        if relative.parts[0] == 'judge' and relative.name.endswith('.response.json'):
            value = read(source)
            data = {key: value[key] for key in ('id', 'model', 'usage') if key in value}
        elif relative.as_posix() in PROGRESS_FILES:
            data = read(source)
        else:
            return source
        self.target.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        return self.target


def capture(store, run, payload, *, final):
    with TemporaryDirectory() as folder:
        selection = RunFiles(run, payload, Path(folder) / 'projection')
        files = store.capture_files(run, chunk_large=True, select=selection.select,
                                    progress_files=PROGRESS_FILES, reuse=True)
        if selection.case and selection.reviewer == 'lcr' and not final:
            from reviewers.lcr.adapter import _resume_id_from_saved_logs
            session = _resume_id_from_saved_logs(run, selection.case)
            if session:
                selection.target.write_text(json.dumps(session), encoding='utf-8')
                files['raw/' + selection.case + '.resume-session.json'] = store.put(selection.target, reuse=True)
        return store.put_manifest(files, reuse=True)
