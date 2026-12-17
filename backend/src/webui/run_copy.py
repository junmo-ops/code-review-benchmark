"""Resolve a new draft from frozen evidence. Never return secrets or private profiles."""
import hashlib
from application.inference import validate
from .review_sources import open_sources


def _profile(app, cfg, role):
    name, digest = cfg.get(role + '_model'), cfg.get(role + '_endpoint_sha256')
    if not name or not digest:
        return None
    matches = []
    for row in app.profiles():
        if row.get('internal') or not row.get('review_ready') or row.get('review_model') != name:
            continue
        endpoint = app.environment(row['id']).get('LCR_LLM_BASE_URL', '')
        if hashlib.sha256(endpoint.encode()).hexdigest() == digest:
            matches.append(row['id'])
    return matches[0] if len(matches) == 1 else None


def _dataset(app, suite, digest):
    if not digest:
        return None
    entries = next((s['datasets'] for s in app.catalog() if s['id'] == suite), [])
    matches = []
    for row in entries:
        try:
            path = app.dataset_path(row['id'])
            if hashlib.sha256(path.read_bytes()).hexdigest() == digest:
                matches.append(row['id'])
        except (OSError, ValueError):
            continue
    return matches[0] if len(matches) == 1 else None


def draft(app, key):
    if not isinstance(key, str) or not key:
        raise ValueError('请选择来源批次')
    if getattr(app, 'queue_mode', False):
        app.sync()
    view = app.queries.detail(key)
    if not view or view['suite'] == 'ccrab':
        raise ValueError('此批次没有可复制的配置')
    with open_sources(app, key) as files:
        cfg = files.json('run-config.json')
        scoring = files.json('score-config.json') or cfg
    if not cfg:
        raise ValueError('原批次尚未保存配置')
    suite, reviewer = view['suite'], view['reviewer']
    values = dict(suite=suite, reviewer=reviewer, evaluator='original' if suite == 'mcr' else view['evaluator'],
                  dataset=_dataset(app, suite, cfg.get('dataset_sha256')),
                  review_profile=_profile(app, cfg, 'review'), judge_profile=_profile(app, scoring, 'judge'),
                  evaluation_mode=cfg.get('evaluation_mode', 'quality'),
                  review_parameters=validate(cfg.get('review_parameters', {}), reviewer, cfg.get('review_model', '')))
    return dict(values=_options(values, cfg, reviewer, suite), source=view.get('display_name') or view['name'])


def _options(values, cfg, reviewer, suite):
    for field in ('timeout_minutes', 'max_case_retries', 'skill_mode'):
        if field in cfg:
            values[field] = cfg[field]
    if reviewer == 'dsh_skill':
        values['skill_versions'] = cfg.get('skill_versions') or ([cfg['skill_version']] if cfg.get('skill_version') else [])
    if suite == 'mcr':
        values['max_tokens'] = cfg['parameters']['max_tokens']
    return values
