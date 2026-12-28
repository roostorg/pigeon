"""Time and retry budgets for remote inference, shared by all transports."""

from __future__ import annotations

import asyncio
import math
import random
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import TypeVar

import httpx

from ..inference_config import MAX_CONCURRENCY, MAX_RETRIES, MAX_TIMEOUT_S, InferenceBinding

DEFAULT_INFERENCE_TIMEOUT_S = 30.0
DEFAULT_INFERENCE_MAX_RETRIES = 2
DEFAULT_INFERENCE_MAX_CONCURRENCY = 16
_RETRYABLE_STATUSES = frozenset({429, 502, 503, 504})
_T = TypeVar("_T")


class InferenceError(Exception):
    """An upstream failure safe to turn into a client-facing HTTP status."""

    def __init__(
        self, status: int, *, retryable: bool = False, retry_after: float = 0.0
    ) -> None:
        super().__init__("remote inference failed")
        self.status = status
        self.retryable = retryable
        self.retry_after = retry_after


@dataclass
class _BindingSlots:
    condition: asyncio.Condition = field(default_factory=asyncio.Condition)
    active: int = 0
    users: int = 0


def _retry_after_seconds(headers: Mapping[str, str]) -> float:
    value = headers.get("retry-after", "").strip()
    if value.isascii() and value.isdigit():
        # A value longer than this already exceeds the maximum request budget.
        value = value.lstrip("0") or "0"
        return float(value) if len(value) <= 9 else math.inf
    if value:
        try:
            when = parsedate_to_datetime(value)
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            pass
    return 0.0


def status_error(
    status: int | None, headers: Mapping[str, str] | None = None
) -> InferenceError:
    retryable = status in _RETRYABLE_STATUSES
    return InferenceError(
        504 if status == 504 else 503 if retryable else 502,
        retryable=retryable,
        retry_after=_retry_after_seconds(headers or {}) if retryable else 0.0,
    )


def response_json(response: httpx.Response) -> object:
    response.raise_for_status()
    try:
        return response.json()
    except ValueError:
        raise InferenceError(502) from None


def validate_inference_limits(timeout_s: float, max_retries: int, max_concurrency: int) -> None:
    if not 0 < timeout_s <= MAX_TIMEOUT_S:
        raise ValueError(f"PIGEON_INFERENCE_TIMEOUT_S must be > 0 and <= {MAX_TIMEOUT_S:g}")
    if not 0 <= max_retries <= MAX_RETRIES:
        raise ValueError(f"PIGEON_INFERENCE_MAX_RETRIES must be between 0 and {MAX_RETRIES}")
    if not 1 <= max_concurrency <= MAX_CONCURRENCY:
        raise ValueError(
            f"PIGEON_INFERENCE_MAX_CONCURRENCY must be between 1 and {MAX_CONCURRENCY}"
        )


class InferenceCalls:
    """Limit in-flight attempts per worker; waiting and backoff spend one deadline."""

    def __init__(
        self,
        timeout_s: float = DEFAULT_INFERENCE_TIMEOUT_S,
        max_retries: int = DEFAULT_INFERENCE_MAX_RETRIES,
        max_concurrency: int = DEFAULT_INFERENCE_MAX_CONCURRENCY,
    ) -> None:
        validate_inference_limits(timeout_s, max_retries, max_concurrency)
        self.timeout_s = timeout_s
        self._max_retries = max_retries
        self._slots = asyncio.Semaphore(max_concurrency)
        self._bindings: dict[tuple[str, str], _BindingSlots] = {}

    def deadline(self, binding: InferenceBinding | None = None) -> float:
        timeout = binding.config.timeout_s if binding else None
        return asyncio.get_running_loop().time() + (timeout or self.timeout_s)

    @asynccontextmanager
    async def _binding_slot(self, binding: InferenceBinding | None) -> AsyncIterator[None]:
        if binding is None or binding.config.max_concurrency is None:
            yield
            return
        key = (binding.org_id, binding.model_name)
        limit = binding.config.max_concurrency
        slots = self._bindings.get(key)
        if slots is None:
            self._bindings[key] = slots = _BindingSlots()
        slots.users += 1
        try:
            async with slots.condition:
                await slots.condition.wait_for(lambda: slots.active < limit)
                slots.active += 1
            try:
                yield
            finally:
                async with slots.condition:
                    slots.active -= 1
                    slots.condition.notify_all()
        finally:
            slots.users -= 1
            if not slots.users:
                del self._bindings[key]

    async def run(
        self,
        attempt: Callable[[float], Awaitable[_T]],
        *,
        deadline: float | None = None,
        retry: bool = True,
        binding: InferenceBinding | None = None,
    ) -> _T:
        loop = asyncio.get_running_loop()
        deadline = self.deadline(binding) if deadline is None else deadline
        override = binding.config.max_retries if binding else None
        retries = (self._max_retries if override is None else override) if retry else 0
        try:
            async with asyncio.timeout_at(deadline):
                for retry_index in range(retries + 1):
                    try:
                        async with self._binding_slot(binding), self._slots:
                            remaining = deadline - loop.time()
                            if remaining <= 0:
                                raise InferenceError(504)
                            return await attempt(remaining)
                    except httpx.HTTPStatusError as exc:
                        failure = status_error(exc.response.status_code, exc.response.headers)
                    except (httpx.ConnectError, httpx.ConnectTimeout):
                        failure = InferenceError(503, retryable=True)
                    except httpx.TimeoutException:
                        # The remote model may already be processing the input.
                        failure = InferenceError(504)
                    except httpx.HTTPError:
                        failure = InferenceError(502)
                    except InferenceError as exc:
                        failure = exc
                    if not failure.retryable or retry_index == retries:
                        raise failure from None
                    # Full jitter to avoid synchronized retries. Honor the upstream
                    # minimum even when it exceeds our backoff (but never our budget).
                    delay = max(failure.retry_after, random.uniform(0, 0.25 * 2**retry_index))
                    if delay >= deadline - loop.time():
                        raise failure from None
                    await asyncio.sleep(delay)
        except TimeoutError:
            raise InferenceError(504) from None
        raise AssertionError("unreachable: inference retry loop must return or raise")
