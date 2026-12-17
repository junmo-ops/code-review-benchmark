"""Read existing batch results without executing reviewers or changing scores."""
import hashlib
import json
import math
from .files import read
from .inference import describe
from .score_protocol import protocol, protocol_label
from runner.review_timing import with_review_duration
from webui.review_sources import open_sources
from webui.scoring_scope import published_score_count


def _number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _usage(files, cases):
    rows = []
    for case in cases:
        path = files.file('results/' + case['id'].replace('/', '__') + '.json')
        if path is None:
            continue
        answer = with_review_duration(read(path))
        summary = answer.get('review', {}).get('summary', {})
        rows.append(dict(seconds=answer.get('duration_seconds'), tokens=summary.get('total_tokens')))
    result = {}
    for field in ('seconds', 'tokens'):
        values = [row[field] for row in rows if _number(row[field])]
        result[field] = sum(values) if values else None
        result[field + '_coverage'] = len(values)
    return result


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _conditions(files, cfg, cases):
    dataset_hash = cfg.get('dataset_sha256')
    if not dataset_hash:
        dataset = files.file('dataset.jsonl')
        dataset_hash = hashlib.sha256(dataset.read_bytes()).hexdigest() if dataset else None
    path = files.file('evaluation-scope.json')
    record = read(path) if path else None
    scope = record.get('included') if isinstance(record, dict) else None
    if scope is None and any(case.get('scored') is True for case in cases) and all(
            isinstance(case.get('scored'), bool) for case in cases):
        scope = [case['id'] for case in cases if case['scored']]
    return dict(dataset=dataset_hash, inference=_digest(describe(cfg)),
                scope=_digest(sorted(scope)) if scope is not None else None,
                judge=_digest([cfg.get('judge_model'), cfg.get('judge_endpoint_sha256'), cfg.get('evaluator'), cfg.get('judge_parameters')]),
                execution=_digest({name: cfg.get(name) for name in (
                    'evaluation_mode', 'evaluation_protocol', 'timeout_minutes', 'case_jobs', 'max_case_retries', 'lcr_options',
                    'dsh_policy', 'case_execution_policy', 'skill_mode', 'skill_version', 'tool_hashes')}))


def build(context, keys):
    keys = list(dict.fromkeys(keys))
    if not 2 <= len(keys) <= 6:
        raise ValueError('请选择 2–6 个不同测评批次')
    rows, conditions = [], []
    for key in keys:
        detail = context.queries.detail(key)
        if detail is None:
            raise ValueError('所选批次不存在，请返回列表重新选择')
        with open_sources(context, key) as files:
            cfg = files.json('run-config.json') or files.json('config.json')
            score_cfg = files.json('score-config.json')
            cfg.update({k:v for k,v in score_cfg.items() if k in ('judge_model','judge_endpoint_sha256','evaluator','judge_parameters')})
            scoring = score_cfg or cfg
            decision = protocol(scoring, files.json('evaluation-config.json')) if detail['suite'] == 'aacr' else None
            conditions.append(dict(_conditions(files, cfg, detail['cases']), decision=decision))
            detail = dict(detail, review_parameters=describe(cfg), score_protocol=protocol_label(decision))
            evaluation = detail.get('evaluation') or {}
            usage = (_evaluation_usage(evaluation) if cfg.get('evaluation_protocol')
                     else _usage(files, detail['cases']))
        rows.append(dict(run=dict(detail, scored_cases=published_score_count(detail)), usage=usage))
    warnings = _warnings(rows, conditions)
    return dict(items=rows, warnings=warnings)


def _warnings(rows, conditions):
    warnings = ['仅核对已冻结的配置记录；记录缺失的历史批次不能据此确认同等测评条件。']
    for field, label in [('dataset', '案例集内容'), ('scope', '纳入评分的案例范围'),
                         ('inference', '检视推理参数或记录情况'), ('judge', '裁判或评分配置'), ('execution', '工具版本、Skill 或执行预算')]:
        values = [condition[field] for condition in conditions]
        if None in values:
            warnings.append(label + '有缺失记录，无法确认一致。')
        elif len(set(values)) > 1:
            warnings.append(label + '不同，请结合差异解读结果。')
    _protocol_warnings(conditions, warnings)
    if len({row['run']['suite'] for row in rows}) > 1:
        warnings.append('案例集协议不同，分数不能直接排名。')
    if any(row['run'].get('simulation') for row in rows):
        warnings.append('包含模拟批次，不代表真实模型效果。')
    if any(not row['run'].get('metrics') for row in rows):
        warnings.append('部分批次尚无评分，未完成项不计零分。')
    return warnings


def _protocol_warnings(conditions, warnings):
    decisions = [c['decision'] for c in conditions if c['decision']]
    if len(set(decisions)) > 1:
        warnings.append('AACR 原始评分协议或参数不同，分差可能来自判定规则变化。请使用相同协议重新评分后再比较。')
    if any(None in values for values in decisions):
        warnings.append('部分 AACR 批次未完整记录判定版本或参数，无法确认评分条件一致。')


def _evaluation_usage(data):
    cases = data.get('cases', [])
    return dict(seconds=data.get('elapsed_seconds'), tokens=data.get('known_tokens'),
                seconds_coverage=sum(any('elapsed_seconds' in r for r in c['attempts']) for c in cases),
                tokens_coverage=sum(any(r.get('known_tokens') is not None for r in c['attempts']) for c in cases))
