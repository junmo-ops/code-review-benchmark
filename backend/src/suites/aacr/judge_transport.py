"""Retry judge requests and replay saved successes without paying for them again."""
import asyncio
import hashlib
import json
import os
from types import SimpleNamespace

from application.model_retry import RATE_LIMIT_DELAYS, RATE_LIMIT_STATUSES, notice, retry_after_seconds, throttle_delay
from runner.storage import save
from .decision import VERSION, MAX_INVALID, parse

REQUEST_TIMEOUT = 180
RETRY_DELAYS = (10, 30)
RETRY_HTTP_STATUSES = RATE_LIMIT_STATUSES | {408, 409, 500, 502, 503, 504, 585}
MAX_RETRIES = max(len(RETRY_DELAYS), len(RATE_LIMIT_DELAYS))
WAIT_BUDGET = sum(RATE_LIMIT_DELAYS)
REQUEST_BUDGET = REQUEST_TIMEOUT * (MAX_RETRIES + 1) + WAIT_BUDGET


def fingerprint(value):
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()


def successful(record):
    decision = parse(record.get('answer'))
    return (record.get('status') == 'success' and record.get('decision_version') == VERSION
            and record.get('finish_reason') == 'stop' and decision is not None
            and record.get('decision') == decision and 'invalid_reason' not in record)


class IncompleteResponse(ValueError):
    pass  # A truncated or empty response cannot become a successful judgment.


def retryable(error):
    from openai import APIConnectionError, APITimeoutError
    status = getattr(error, 'status_code', None)
    return (isinstance(error, (APIConnectionError, APITimeoutError, IncompleteResponse))
            or status in RETRY_HTTP_STATUSES)


def record_response(response, record):
    record['usage'] = response.usage.model_dump() if response.usage else None
    choice = response.choices[0] if response.choices else None
    record['finish_reason'] = getattr(choice, 'finish_reason', None)
    record['answer'] = choice.message.content if choice else None
    if len(response.choices) != 1:
        record['extra_answers'] = [item.message.content for item in response.choices[1:]]
        raise IncompleteResponse('裁判必须只返回一个回答')
    if record['finish_reason'] != 'stop':
        raise IncompleteResponse('裁判未正常结束')
    record['decision'] = parse(record['answer'])
    if record['decision'] is None:
        raise IncompleteResponse('裁判未明确回答 yes 或 no')
    record['status'] = 'success'


class JudgeTransport:
    def __init__(self, run):
        self.run = run
        path = run / 'judge-requests.json'
        self.records = json.loads(path.read_text()) if path.exists() else []
        if not isinstance(self.records, list) or not all(isinstance(r, dict) for r in self.records):
            raise ValueError('已有裁判请求记录损坏，拒绝覆盖')
        path = run / 'judge-checkpoints.json'
        self.checkpoints = json.loads(path.read_text()) if path.exists() else {}
        if not isinstance(self.checkpoints, dict):
            raise ValueError('裁判检查点格式无效')
        self.instance_id = None
        self.invalid = {}
        self.attempts = {}
        self.round = 0
        self.position = 0
        self.strict_replay = False
        self.last_record = None
        self.last_error = None
        # Recover a success saved immediately before a crash writing its index.
        for i, record in enumerate(self.records):
            self._restore(i, record)

    def _restore(self, index, record):
        if record.get('decision_version') != VERSION:
            raise ValueError('旧裁判请求不能按新协议续评')
        key = f"{record['round']}:{record['request_no']}"
        self.attempts[key] = self.attempts.get(key, 0) + 1
        if record.get('error_type') == 'IncompleteResponse':
            self.invalid[key] = self.invalid.get(key, 0) + 1
        if record.get('status') == 'success':
            if not successful(record):
                raise ValueError('已有裁判判定与原文不一致')
            self.checkpoints.setdefault(key, dict(index=index, request_sha256=record['request_sha256']))

    def begin_round(self, index, completed):
        self.round, self.position = index, 0
        self.strict_replay = completed

    def _remember(self, key, index, request_hash):
        self.checkpoints[key] = dict(index=index, request_sha256=request_hash)
        save(self.run / 'judge-checkpoints.json', self.checkpoints)

    def _cached(self, key, kwargs):
        request_hash = fingerprint(kwargs)
        checkpoint = self.checkpoints.get(key)
        if checkpoint is not None:
            if not isinstance(checkpoint, dict) or checkpoint.get('request_sha256') != request_hash:
                raise ValueError('裁判请求与已有检查点不一致，拒绝复用或覆盖')
            index = checkpoint['index']
            if type(index) is not int or not 0 <= index < len(self.records):
                raise ValueError('裁判检查点指向无效请求记录')
            record = self.records[index]
            if record.get('prompt_sha256') != fingerprint(kwargs['messages']):
                raise ValueError('裁判检查点引用了不同的请求')
            if (record.get('round'), record.get('request_no'), record.get('instance_id')) != (
                    self.round, self.position, self.instance_id) or record.get('request_sha256') != request_hash:
                raise ValueError('裁判检查点轮次、案例或请求不一致')
            return record
        return None

    def _replay(self, record):
        if not successful(record):
            raise ValueError('已有裁判成功记录不完整，拒绝复用')
        self.last_record = record
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=record['answer']))])

    async def create(self, **kwargs):
        self.position += 1
        self.last_record = None
        self.last_error = None
        try:
            return await self._create_or_replay(kwargs)
        except BaseException as error:
            self.last_error = str(error) if isinstance(error, (ValueError, RuntimeError)) else type(error).__name__
            raise

    async def _create_or_replay(self, kwargs):
        key = f'{self.round}:{self.position}'
        record = self._cached(key, kwargs)
        if record is not None:
            return self._replay(record)
        if self.strict_replay:
            raise ValueError('已完成轮次缺少成功请求证据，拒绝重新调用模型')
        return await self._request(key, kwargs)

    async def _request(self, key, kwargs):
        if self.invalid.get(key, 0) >= MAX_INVALID:
            raise ValueError('无效裁判回答已达上限，禁止继续调用')
        remaining = WAIT_BUDGET
        for attempt in range(MAX_RETRIES + 1):
            try:
                self.attempts[key] = self.attempts.get(key, 0) + 1
                response = await self._one_request(kwargs, self.attempts[key])
                self._remember(key, len(self.records) - 1, fingerprint(kwargs))
                return response
            except Exception as error:
                delay, message = self._retry_decision(key, error, attempt, remaining)
                if delay is None:
                    raise RuntimeError(f'{message}。进度已保存，可再次评分续评') from None
                print(message, flush=True)
                remaining -= delay
                await asyncio.sleep(delay)

    def _retry_decision(self, key, error, attempt, remaining):
        status = getattr(error, 'status_code', None)
        label = f'第 {self.round} 轮请求 {self.position}'
        if status in RATE_LIMIT_STATUSES:
            headers = getattr(getattr(error, 'response', None), 'headers', {})
            delay = throttle_delay(attempt + 1, retry_after_seconds(headers.get('Retry-After')), remaining)
            message = notice(f'裁判第 {self.round} 轮第 {self.position} 次请求', status, attempt + 1, delay)
            if self.last_record is not None:
                self.last_record.update(retry_delay_seconds=delay, retry_reason=message)
                save(self.run / 'judge-requests.json', self.records)
            return delay, message
        reason = f'HTTP {status}' if status is not None else '未返回 HTTP 状态码'
        failure = f'裁判请求失败（{reason}，{type(error).__name__}），{label}'
        if isinstance(error, IncompleteResponse):
            self.invalid[key] = self.invalid.get(key, 0) + 1
            if self.invalid[key] >= MAX_INVALID:
                raise RuntimeError(f'{failure}。无效裁判回答已达上限，停止评分') from None
        if not retryable(error) or attempt >= len(RETRY_DELAYS) or RETRY_DELAYS[attempt] > remaining:
            return None, failure
        delay = RETRY_DELAYS[attempt]
        return delay, f'{failure}。{delay} 秒后重试（{attempt + 1}/{len(RETRY_DELAYS)}）'

    async def _one_request(self, kwargs, attempt):
        from openai import AsyncOpenAI
        record = dict(prompt_sha256=fingerprint(kwargs['messages']), request_sha256=fingerprint(kwargs),
                      round=self.round, request_no=self.position, attempt=attempt,
                      instance_id=self.instance_id, decision_version=VERSION, decision=None)
        self.records.append(record)
        self.last_record = record
        # Record in-flight requests too; a killed process must not look successful.
        record['status'] = 'running'
        save(self.run / 'judge-requests.json', self.records)
        try:
            async with AsyncOpenAI(api_key=os.environ['JUDGE_API_KEY'], base_url=os.environ['JUDGE_BASE_URL'],
                                   timeout=REQUEST_TIMEOUT, max_retries=0) as client:
                response = await client.chat.completions.create(**kwargs)
            record_response(response, record)
            return response
        except Exception as error:
            if isinstance(error, IncompleteResponse):
                record['invalid_reason'] = str(error)
            record.update(status='failed', error_type=type(error).__name__, http_status=getattr(error, 'status_code', None))
            raise
        finally:
            save(self.run / 'judge-requests.json', self.records)
