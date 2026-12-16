"""Separate the saved scoring protocol from the reviewer's frozen conditions."""
from collections import Counter
from .files import read
from suites.aacr.decision import MAX_INVALID, VERSION

LEGACY = '旧版 AACR 评分进度与当前协议不兼容，请重新评分。'
EXHAUSTED = f'同一轮的同一项比较已累计收到 {MAX_INVALID} 次无效回答，无法续评。请检查裁判模型后重新评分。'
MISSING = '续评记录不完整，请重新评分。'
REQUIRED = {'evaluation-config.json', 'evaluation-scope.json', 'evaluation-resume.json',
            'judge-requests.json', 'run-config.json'}


def original(cfg):
    suite = cfg.get('suite') or {}
    evaluator = cfg.get('evaluator') or {}
    method = evaluator if isinstance(evaluator, str) else evaluator.get('id', 'original')
    return isinstance(suite, dict) and suite.get('id', 'aacr') == 'aacr' and method == 'original'


def legacy_original(cfg):
    return original(cfg) and cfg.get('suite', {}).get('parameters', {}).get('original_decision') != VERSION


def protocol(cfg, evaluation):
    if not original(cfg):
        return None
    params = cfg.get('suite', {}).get('parameters', {})
    version = evaluation.get('decision_version') or params.get('original_decision')
    return (version, evaluation.get('max_invalid_responses', params.get('max_invalid_responses')),
            evaluation.get('eval_rounds', params.get('eval_rounds')), evaluation.get('line_k', params.get('line_k')))


def protocol_label(values):
    if not values:
        return None
    version, limit, rounds, line = values
    label = 'v2 · 严格 yes/no' if version == VERSION else version or '历史版本未记录'
    return f'{label} · {rounds or "?"} 轮 · k={line if line is not None else "?"} · 无效上限 {limit or "未记录"}'


def progress_reason(run):
    if not all((run / name).is_file() for name in REQUIRED):
        return MISSING
    try:
        from suites.registry import resolve_run_suite
        cfg = read(run / 'run-config.json')
        if legacy_original(cfg):
            return LEGACY
        resolve_run_suite(cfg)
        frozen = read(run / 'evaluation-config.json')
        if frozen.get('decision_version') != VERSION or frozen.get('max_invalid_responses') != MAX_INVALID:
            return LEGACY
        if read(run / 'evaluation-resume.json')['config'] != frozen:
            return MISSING
        rows = read(run / 'judge-requests.json')
        invalid = Counter((r['round'], r['request_no']) for r in rows if r.get('error_type') == 'IncompleteResponse')
        if any(n >= MAX_INVALID for n in invalid.values()):
            return EXHAUSTED
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        return MISSING
    return None


def local_block(run, cfg):
    if not original(cfg):
        return None
    if legacy_original(cfg):
        return '此批次使用旧版 AACR 协议，可继续检视。使用新版评分请新建测评。'
    if (run / 'judge-requests.json').exists() and not (run / 'metrics/metrics_ocr_average.json').exists():
        reason = progress_reason(run)
        if reason:
            return reason.replace('重新评分', '新建测评')
    return None
