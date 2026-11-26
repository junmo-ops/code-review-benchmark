"""Case-scoped, read-only presentation of evidence already published by a run."""

from .review_decisions import aacr_decisions, item, martian_decisions, note, references, swe_decisions
from .review_sources import ROUND, SINGLE, open_sources


def _scores(files):
    result = []
    for name in files.metric_names():
        match = ROUND.fullmatch(name)
        if match:
            result.append((int(match[1]), name, 'aacr', f'第 {match[1]} 轮'))
        elif SINGLE.fullmatch(name):
            result.append((0, name, 'aacr', '原始评分'))
        elif name == 'metrics/martian.json':
            result.append((0, name, 'martian', 'Martian 语义评分'))
        elif name in {'metrics/swe_prbench.json', 'metrics/swe_prbench_llm.json'}:
            result.append((0, name, 'swe', '案例集评分'))
    return sorted(result)


def _decisions(files, score, case_id, refs, answers):
    if score:
        _, name, protocol, _ = score
        data = files.json(name)
        rows = data.get('eval_res' if protocol == 'aacr' else 'results', [])
        for row in rows:
            if case_id in (row.get('instance_id'), row.get('task_id')):
                if protocol == 'aacr':
                    return aacr_decisions(row, answers), True
                if protocol == 'martian':
                    return martian_decisions(row, refs, answers), True
                return swe_decisions(row), True
    return [item('reference', ref) for ref in refs] + [item('answer', answer=a) for a in answers], False


def _redacted(value, redact):
    if isinstance(value, dict):
        return {k: _redacted(v, redact) for k, v in value.items()}
    if isinstance(value, list):
        return [_redacted(v, redact) for v in value]
    return redact(value) if isinstance(value, str) else value


def _select_score(scores, score_name):
    if not score_name:
        return scores[-1] if scores else None
    for score in scores:
        if score[1] == score_name:
            return score
    raise ValueError('该评分记录不属于此批次')


def _model_opinions(files, case_id):
    safe = case_id.replace('/', '__')
    if not safe or safe in {'.', '..'} or any(c in safe for c in ('\\', ':', '\x00')):
        raise ValueError('案例标识无效')
    answer = files.json('results/' + safe + '.json')
    return [note(c['content'], c.get('path'), c.get('start_line'))
            for c in answer.get('review', {}).get('comments', []) if c.get('content')]


def case_review(app, key, case_id, score_name):
    with open_sources(app, key, case_id) as files:
        dataset = files.dataset_row(case_id)
        answers = _model_opinions(files, case_id)
        refs = [c for c in references(dataset) if c]
        scores = _scores(files)
        score = _select_score(scores, score_name)
        decisions, judged = _decisions(files, score, case_id, refs, answers)
        patch = dataset.get('diff_patch') or dataset.get('commit_to_review', {}).get('patch_to_review') or ''
        value = dict(case_id=case_id, scores=[dict(id=s[1], title=s[3]) for s in scores],
                     score=score[1] if score else None, judged=judged, opinions=decisions,
                     patch=patch[:256000], patch_truncated=len(patch) > 256000)
        return _redacted(value, app.evidence_redactor())
