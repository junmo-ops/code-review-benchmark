"""Observe correlation IDs at Python model HTTP boundaries and child-process output."""
from datetime import datetime, timezone
from functools import wraps
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import parse_qsl, urlsplit


LOG_ENV = 'BENCH_MODEL_TRACE_LOG'
LOG_SUFFIX = '.model-trace.log'
_LOG_PREFIX = '[model-trace] '
_BODY_LIMIT = 64 * 1024
_ENDPOINTS = ('/chat/completions', '/completions', '/responses', '/v1/messages',
              ':generateContent', ':streamGenerateContent')
_TRACE_NAMES = ('x-trace-id', 'x-traceid', 'x-b3-traceid', 'trace-id', 'trace_id', 'traceid')
_REQUEST_NAMES = ('x-request-id', 'x-requestid', 'request-id', 'request_id', 'requestid', 'x-correlation-id')
_IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}')
_TRACEPARENT = re.compile(r'[0-9a-f]{2}-([0-9a-f]{32})-[0-9a-f]{16}-[0-9a-f]{2}')
_TEXT_ID = re.compile(
    r'''\b(?P<label>trace[-_]?id|request[-_]?id)["']?\s*[:=：]\s*["']?'''
    r'''(?P<id>[A-Za-z0-9_.:-]{1,128})(?=$|[\s"',;}\])])''', re.IGNORECASE)
_FAILURE = re.compile(r'\b(?:error|failed|failure|timeout|[45]\d{2})\b|失败|异常|超时', re.IGNORECASE)
_SECRET_ENV = ('LCR_LLM_TOKEN', 'JUDGE_API_KEY', 'REPORT_API_KEY', 'OPENAI_API_KEY',
               'GEMINI_API_KEY', 'GOOGLE_API_KEY', 'ANTHROPIC_API_KEY')
_installed = False


def log_path(output):
    return Path(output).with_suffix(LOG_SUFFIX)


def select_log(text, trace_only):
    if _LOG_PREFIX not in text:
        return '' if trace_only else text
    return ''.join(line for line in text.splitlines(keepends=True)
                   if line.startswith(_LOG_PREFIX) == trace_only)


def _identifier(value, credentials=()):
    if isinstance(value, str) and _IDENTIFIER.fullmatch(value) and not any(secret in value for secret in credentials):
        return value
    return None


def _fields(values, credentials=()):
    if not isinstance(values, dict):
        values = dict(values)
    values = {key.lower(): value for key, value in values.items() if isinstance(key, str)}
    result = {}
    for kind, names in (('trace_id', _TRACE_NAMES), ('request_id', _REQUEST_NAMES)):
        for name in names:
            if value := _identifier(values.get(name), credentials):
                result[kind] = value
                break
    if 'trace_id' not in result and isinstance(values.get('traceparent'), str):
        match = _TRACEPARENT.fullmatch(values['traceparent'])
        if match and match[1] != '0' * 32 and _identifier(match[1], credentials):
            result['trace_id'] = match[1]
    return result


def _text_fields(text, credentials=()):
    return {match['label'].lower().split('id', 1)[0].rstrip('-_') + '_id': value
            for match in _TEXT_ID.finditer(text) if (value := _identifier(match['id'], credentials))}


def _object(text):
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def _error_fields(status, headers, credentials, sample):
    if status < 400 and b'"error"' not in sample:
        return {}
    text = sample.decode('utf-8', 'replace')
    payload = _object(text)
    if status < 400 and not payload.get('error'):
        # An HTTP 200 stream may carry a structured error event.
        if headers.get('Content-Type', '').lower().startswith('text/event-stream'):
            payload = next((value for line in text.splitlines() if line.startswith('data:')
                            if (value := _object(line[5:])).get('error')), {})
        if not payload.get('error'):
            return {}
    error = payload.get('error')
    details = error if isinstance(error, dict) else {}
    messages = [text] if not payload else [payload.get('message'), details.get('message'), error]
    result = {**_fields(headers, credentials), 'error_kind': 'http' if status >= 400 else 'stream'}
    for message in messages:
        if isinstance(message, str):
            result.update(_text_fields(message, credentials))
    result.update(_fields(details, credentials))
    result.update(_fields(payload, credentials))
    return result


def _emit(source, **values):
    entry = dict(timestamp=datetime.now(timezone.utc).isoformat(), source=source, **values)
    for key in ('stage', 'generation'):
        if value := _identifier(os.getenv('BENCH_LOG_' + key.upper())):
            entry[key] = value
    line = _LOG_PREFIX + json.dumps(entry, ensure_ascii=False) + '\n'
    try:
        if path := os.getenv(LOG_ENV):
            descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(descriptor, line.encode('utf-8'))
            finally:
                os.close(descriptor)
        else:
            print(line, end='', file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass


def _model_request(request):
    if request is None or request.method != 'POST':
        return False
    try:
        path = urlsplit(str(request.url)).path.rstrip('/')
    except ValueError:
        return False
    return path.endswith(_ENDPOINTS)


def _credentials(request):
    key_names = ('authorization', 'api-key', 'x-api-key', 'x-goog-api-key')
    header_keys = [secret.split()[-1] for name in key_names if (secret := request.headers.get(name, '').strip())]
    url_keys = [secret for name, secret in parse_qsl(urlsplit(str(request.url)).query)
                if name.lower() in {'key', 'api_key', 'api-key', 'access_token'} and secret]
    return header_keys + url_keys


def _httpx_request(response):
    try:
        return response.request
    except RuntimeError:
        return None


def _observe(response, request, sample, extensions=None):
    try:
        fields = _error_fields(response.status_code, response.headers, _credentials(request), sample)
        if extensions is not None:
            previous = extensions.get('bench.model_trace', {})
            if all(previous.get(key) == value for key, value in fields.items()):
                return
            fields = extensions['bench.model_trace'] = {**previous, **fields}
        if fields:
            _emit('model_http', http_status=response.status_code, **fields)
    except Exception:
        # Observation must not change delivery, retries or the original exception.
        pass


def _observe_sent(response, httpx):
    if response.extensions.get('bench.model_trace_sampled'):
        return
    request = _httpx_request(response)
    if not _model_request(request):
        return
    try:
        sample = response.content[:_BODY_LIMIT]
    except httpx.ResponseNotRead:
        sample = b''
    _observe(response, request, sample, response.extensions)


def _observe_stream(response, request, preview):
    response.extensions['bench.model_trace_sampled'] = True
    _observe(response, request, preview, response.extensions)


def _sample(preview, chunk, streaming):
    if streaming:
        preview.extend(chunk[-_BODY_LIMIT:])
        del preview[:-_BODY_LIMIT]
    else:
        preview.extend(chunk[:_BODY_LIMIT - len(preview)])


def _transport_error(request, error):
    if _model_request(request) and not getattr(error, '_bench_logged', False):
        _emit('model_transport', error_kind=type(error).__name__)
        try:
            error._bench_logged = True
        except AttributeError:
            pass


def _install_httpx(httpx):
    sync_send, async_send = httpx.Client.send, httpx.AsyncClient.send
    sync_bytes, async_bytes = httpx.Response.iter_bytes, httpx.Response.aiter_bytes

    @wraps(sync_send)
    def send(client, request, **options):
        try:
            response = sync_send(client, request, **options)
        except httpx.TransportError as error:
            _transport_error(request, error)
            raise
        _observe_sent(response, httpx)
        return response

    @wraps(async_send)
    async def send_async(client, request, **options):
        try:
            response = await async_send(client, request, **options)
        except httpx.TransportError as error:
            _transport_error(request, error)
            raise
        _observe_sent(response, httpx)
        return response

    @wraps(sync_bytes)
    def iter_bytes(response, *args, **kwargs):
        request = _httpx_request(response)
        if not _model_request(request):
            yield from sync_bytes(response, *args, **kwargs)
            return
        preview = bytearray()
        streaming = response.headers.get('Content-Type', '').lower().startswith('text/event-stream')
        try:
            for chunk in sync_bytes(response, *args, **kwargs):
                _sample(preview, chunk, streaming)
                yield chunk
        except httpx.TransportError as error:
            _transport_error(request, error)
            raise
        finally:
            _observe_stream(response, request, preview)

    @wraps(async_bytes)
    async def iter_bytes_async(response, *args, **kwargs):
        request = _httpx_request(response)
        capture = _model_request(request)
        preview = bytearray()
        streaming = response.headers.get('Content-Type', '').lower().startswith('text/event-stream')
        try:
            async for chunk in async_bytes(response, *args, **kwargs):
                if capture:
                    _sample(preview, chunk, streaming)
                yield chunk
        except httpx.TransportError as error:
            _transport_error(request, error)
            raise
        finally:
            if capture:
                _observe_stream(response, request, preview)

    httpx.Client.send = send
    httpx.AsyncClient.send = send_async
    httpx.Response.iter_bytes = iter_bytes
    httpx.Response.aiter_bytes = iter_bytes_async


def _install_requests(requests):
    original = requests.Session.send

    @wraps(original)
    def send(session, request, **options):
        try:
            response = original(session, request, **options)
        except requests.RequestException as error:
            _transport_error(request, error)
            raise
        if _model_request(request):
            data = vars(response).get('_content')
            sample = data[:_BODY_LIMIT] if isinstance(data, bytes) else b''
            _observe(response, request, sample)
        return response

    requests.Session.send = send


def install():
    global _installed
    if _installed:
        return
    _installed = True
    for name, instrument in (('httpx', _install_httpx), ('requests', _install_requests)):
        try:
            module = __import__(name)
        except ImportError:
            continue
        instrument(module)


def child_output(paths, name, failed, redact):
    seen = set()
    credentials = [value for key in _SECRET_ENV if (value := os.getenv(key))]
    for path in paths:
        try:
            with path.open('rb') as stream:
                stream.seek(max(0, stream.seek(0, 2) - _BODY_LIMIT))
                text = redact(stream.read(_BODY_LIMIT).decode('utf-8', 'replace'))
        except (OSError, ValueError):
            continue
        for line in text.splitlines():
            if not failed and not _FAILURE.search(line):
                continue
            fields = _text_fields(line, credentials)
            key = tuple(sorted(fields.items()))
            if key and key not in seen:
                seen.add(key)
                _emit('tool_output', case=_identifier(name), **fields)
