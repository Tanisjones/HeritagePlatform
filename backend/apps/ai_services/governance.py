"""Rate limit + budget + usage accounting shared by every AI entry point
(the JSON assists, the streaming assistants, the background jobs)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from django.core.cache import cache

from .availability import AICapacity, AIStreamBusy
from .budget import AIBudgetExceeded, enforce_budget
from .models import AIUsageRecord
from .providers.base import TokenUsage, sum_usage
from .rate_limit import AIRateLimited, enforce_user_rate_limit
from .usage import record_ai_usage


@dataclass
class AICall:
    user_id: int | None
    city: object
    operation: str
    config: object
    started: float = field(default_factory=time.monotonic)
    usage: TokenUsage | None = None

    def add(self, usage: TokenUsage | None) -> None:
        self.usage = sum_usage(self.usage, usage)

    def ok(self) -> None:
        self._record(AIUsageRecord.STATUS_OK, '')

    def failed(self, exc: Exception) -> None:
        self.add(getattr(exc, 'usage', None))  # failed calls are billed too
        self._record(AIUsageRecord.STATUS_ERROR, type(exc).__name__)

    def _record(self, status: str, error_type: str) -> None:
        record_ai_usage(
            user_id=self.user_id, city=self.city, operation=self.operation, config=self.config,
            usage=self.usage, duration_ms=int((time.monotonic() - self.started) * 1000),
            status=status, error_type=error_type,
        )


def begin(*, user_id, city, operation, config, rate_limit_per_minute=None, rate_owner=None) -> AICall:
    """Check the per-minute limit and the monthly budget (recording a refusal),
    then return the call to account usage against. `rate_owner` keys the
    per-minute limit when there is no user (e.g. 'ip:<client>')."""
    kwargs = {'limit_per_minute': rate_limit_per_minute} if rate_limit_per_minute else {}
    try:
        owner = user_id if user_id is not None else rate_owner
        if owner is not None:
            enforce_user_rate_limit(user_id=owner, operation=operation, **kwargs)
        enforce_budget(user_id=user_id, config=config)
    except (AIRateLimited, AIBudgetExceeded) as exc:
        record_ai_usage(
            user_id=user_id, city=city, operation=operation, config=config, usage=None, duration_ms=None,
            status=AIUsageRecord.STATUS_RATE_LIMITED,
            error_type='budget_exceeded' if isinstance(exc, AIBudgetExceeded) else '',
        )
        raise
    return AICall(user_id=user_id, city=city, operation=operation, config=config)


# Concurrent assistant streams. Each holds a gunicorn thread for up to ~2 min
# (3 workers × 8 threads on the shared host), so they are capped per user and
# site-wide. Counters live in the shared cache (Redis in the containers) with
# a TTL, so a crashed request can't leak a slot forever.
STREAM_SLOT_TTL = 180


def acquire_stream_slot(user_id, *, per_user=1, site_wide=6):
    """Reserve a stream slot or raise AIStreamBusy/AICapacity. Returns a
    release() callable (idempotent)."""
    user_key, site_key = f'ai:streams:user:{user_id}', 'ai:streams:site'
    for key in (user_key, site_key):
        cache.add(key, 0, STREAM_SLOT_TTL)
    if cache.incr(user_key) > per_user:
        cache.decr(user_key)
        raise AIStreamBusy()
    if cache.incr(site_key) > site_wide:
        cache.decr(site_key)
        cache.decr(user_key)
        raise AICapacity()
    released = []

    def release():
        if released:
            return
        released.append(True)
        for key in (user_key, site_key):
            try:
                if cache.decr(key) < 0:
                    cache.set(key, 0, STREAM_SLOT_TTL)
            except ValueError:
                pass  # expired meanwhile
    return release
