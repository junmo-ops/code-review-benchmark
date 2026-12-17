"""Allowlisted review parameters for Chat Completions. Never apply to the judge."""
import json

FIELDS = {'temperature', 'top_p', 'top_k', 'enable_thinking', 'reasoning_effort', 'max_tokens'}


def validate(values, reviewer, model):
    if not isinstance(values, dict) or values.keys() - FIELDS:
        raise ValueError('检视推理参数格式错误或包含未支持字段')
    if not values:
        return {}
    if reviewer not in ('dsh_skill', 'llm_direct'):
        raise ValueError('当前工具不支持自定义检视推理参数')
    if 'temperature' in values and 'top_p' in values:
        raise ValueError('Temperature 和 Top P 请选择一项调整')
    _sampling(values, model)
    if 'max_tokens' in values:
        limit = values['max_tokens']
        if reviewer != 'llm_direct' or type(limit) is not int or not 1 <= limit <= 131072:
            raise ValueError('直接模型输出上限须为 1–131072 的整数')
    return _thinking(values)


def _thinking(values):
    if 'enable_thinking' in values and type(values['enable_thinking']) is not bool:
        raise ValueError('思考模式必须为布尔值')
    if 'reasoning_effort' in values and (values['reasoning_effort'] not in ('low', 'high', 'max')
                                        or values.get('enable_thinking') is not True):
        raise ValueError('推理强度需开启思考，可选 low、high、max')
    return dict(values)


def _sampling(values, model):
    if 'temperature' in values:
        value = values['temperature']
        if type(value) not in (float, int) or not 0 <= value < 2:
            raise ValueError('Temperature 须大于等于 0 且小于 2')
        if 'glm-130b' in (model or '').lower() and value > 1:
            raise ValueError('GLM-130B 的 Temperature 上限为 1')
    if 'top_p' in values:
        value = values['top_p']
        if type(value) not in (float, int) or not 0 < value < 1:
            raise ValueError('Top P 须大于 0 且小于 1')
    if 'top_k' in values:
        value = values['top_k']
        if type(value) is not int or (value != -1 and value < 1):
            raise ValueError('Top K 须为正整数或 -1')


def arguments(init):
    values = init.get('review_parameters')
    return ['--review-parameters', json.dumps(values, separators=(',', ':'))] if values else []


def freeze(args, cfg):
    raw = getattr(args, 'review_parameters', None)
    cfg['review_parameters'] = validate(json.loads(raw) if raw is not None else {}, cfg['reviewer'], cfg['review_model'])


def apply(payload, values):
    if not values:
        return payload
    if 'top_p' in values:
        payload.pop('temperature', None)
    if 'temperature' in values:
        payload.pop('top_p', None)
    for key in ('temperature', 'top_p', 'top_k', 'max_tokens'):
        if key in values:
            payload[key] = values[key]
    if 'enable_thinking' in values:
        template = dict(payload.get('chat_template_kwargs') or {})
        template.pop('reasoning_effort', None)
        template.update({k: values[k] for k in ('enable_thinking', 'reasoning_effort') if k in values})
        payload['chat_template_kwargs'] = template
    return payload


def sdk_request(payload):
    request = dict(payload)
    extra = {key: request.pop(key) for key in ('top_k', 'chat_template_kwargs') if key in request}
    if extra:
        request['extra_body'] = extra
    return request


def describe(cfg):
    raw = cfg.get('review_parameters') or {}
    values = {key: raw[key] for key in FIELDS if key in raw}
    if cfg.get('reviewer') == 'dsh_skill' and 'dsh_max_output_tokens' in cfg:
        values['max_tokens'] = cfg['dsh_max_output_tokens']
    if cfg.get('reviewer') == 'llm_direct':
        defaults = cfg.get('parameters', {})
        if 'top_p' not in values and 'temperature' in defaults:
            values.setdefault('temperature', defaults['temperature'])
        if 'max_tokens' in defaults:
            values.setdefault('max_tokens', defaults['max_tokens'])
    return values or None


def report_note(cfg):
    values = describe(cfg)
    return ('检视推理参数（批次配置） `' + json.dumps(values, sort_keys=True) + '`') if values else ''
