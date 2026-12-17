"""Shared throttling policy for the DSH relay and AACR judge. No network I/O."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import math

RATE_LIMIT_STATUSES = frozenset({425, 429, 432, 433})
RATE_LIMIT_DELAYS = (10, 30, 60)


def retry_after_seconds(value):
    if not value:
        return None
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        try:
            when = parsedate_to_datetime(value)
            seconds = max(0, (when - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


def throttle_delay(attempt, retry_after, remaining, *, limit=None, fallback=None):
    """One-based transmission number. Never shorten Retry-After to fit a deadline."""
    if attempt > len(RATE_LIMIT_DELAYS) or (limit is not None and attempt >= limit):
        return None
    delay = RATE_LIMIT_DELAYS[attempt - 1] if fallback is None else fallback
    if retry_after is not None:
        delay = retry_after
    return delay if delay <= remaining else None


def notice(source, status, attempt, delay, retries=len(RATE_LIMIT_DELAYS)):
    if delay is None:
        reason = '已达重试上限' if attempt > retries else '剩余等待预算不足'
        action = f'{reason}，停止重试'
    else:
        action = f'{delay:g} 秒后重试（{attempt}/{retries}）'
    return f'{source}限流（HTTP {status}），{action}'
