"""Deployment-specific reviewers and admission settings for new evaluations."""
import os
import platform
from application.files import read, save

LABELS = {
    'lcr': 'LCR CLI', 'ocr': '阿里 OpenCodeReview CLI', 'server_agent': '服务端 Agent',
    'cline_skill': 'Cline + Skill（Mac 单例试跑）', 'dsh_skill': 'DSH + Skill',
    'llm_direct': '直接模型（Defect Card）',
}


def _choices(suite):
    if suite == 'mcr':
        return ['llm_direct', 'lcr']
    if suite == 'ccrab':
        return ['lcr']
    choices = ['lcr', 'ocr', 'server_agent']
    if suite == 'aacr':
        choices.extend(['cline_skill', 'dsh_skill'])
    return choices


def _offered(app):
    cluster = getattr(app, 'cluster_mode', False)
    choices = ['lcr', 'server_agent', 'dsh_skill'] if cluster else list(LABELS)
    if not cluster:
        if os.environ.get('BENCH_SERVER_MODE') or os.environ.get('BENCH_CONTAINER_ROLE'):
            choices.remove('ocr')
        if platform.system() != 'Darwin':
            choices.remove('cline_skill')
    if os.getenv('BENCH_DSH_ENABLED') == '0' or (not cluster and platform.system() != 'Linux'):
        choices.remove('dsh_skill')
    return choices



PREFIX = 'reviewer-availability-'


def catalog(app, suites):
    offered = _offered(app)
    if getattr(app, 'cluster_mode', False):
        settings = {row['name']: row['value'] for row in app.web_catalog.state.listing(PREFIX)}
    else:
        settings = {p.stem: read(p) for p in app.state.glob(PREFIX + '*.json')}
    return [dict(id=key, label=LABELS[key], enabled=settings.get(PREFIX + key, {}).get('enabled', True),
                 suites=[suite['id'] for suite in suites if key in _choices(suite['id'])
                         and not (getattr(app, 'cluster_mode', False) and suite['id'] in {'mcr', 'ccrab'})])
            for key in offered]


def require_enabled(app, suite, reviewer):
    rows = catalog(app, [{'id': suite}])
    if not any(row['id'] == reviewer and suite in row['suites'] and row['enabled'] for row in rows):
        raise ValueError('所选测评工具未启用或不适用于当前案例集，请刷新后重新选择')


def update(app, key, payload):
    if key not in _offered(app) or not isinstance(payload, dict) or type(payload.get('enabled')) is not bool:
        raise ValueError('测评工具或启用状态无效')
    name, value = PREFIX + key, {'enabled': payload['enabled']}
    if getattr(app, 'cluster_mode', False):
        state = app.web_catalog.state
        row = state.get(name)
        state.put(name, value, row['revision'] if row else 0)
    else:
        save(app.state / (name + '.json'), value)
    return value
