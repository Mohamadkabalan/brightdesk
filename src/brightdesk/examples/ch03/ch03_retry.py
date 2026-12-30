"""The retry policy shared by the sync and async Brightdesk clients (tenacity 9)."""

from __future__ import annotations
from brightdesk.examples.ch03.ch03_models import BrightdeskAPIError

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx2
import tenacity
from tenacity.wait import wait_base  # Base class for custom wait strategies



logger = logging.getLogger("brightdesk.api")  # Library code logs; it never prints

# Transport-level failures that are usually temporary: timeouts, refused or reset
# connections, and servers that hang up mid-response.
RETRYABLE_TRANSPORT_ERRORS = (
    httpx2.TimeoutException,
    httpx2.NetworkError,
    httpx2.RemoteProtocolError,
)


def is_retryable(exc: BaseException) -> bool:
    """Decide whether one failed attempt deserves another try."""
    if isinstance(exc, BrightdeskAPIError):  # Our own errors know whether they are transient
        return exc.retryable  # True for 429/5xx/408, False for 400/401/403/404/422
    return isinstance(exc, RETRYABLE_TRANSPORT_ERRORS)  # Anything else (bugs!) is not retried


class wait_retry_after(wait_base):  # noqa: N801 - lowercase to match tenacity's naming style
    """Wait as long as the server asked (Retry-After), but never less than the backoff."""

    def __init__(self, fallback: wait_base, *, max_wait: float = 60.0) -> None:
        self.fallback = fallback  # Strategy used when the server gives no hint
        self.max_wait = max_wait  # Upper bound so a bad header cannot stall us for hours

    def __call__(self, retry_state: tenacity.RetryCallState) -> float:
        backoff = self.fallback(retry_state)  # Exponential backoff with jitter
        exc = retry_state.outcome.exception() if retry_state.outcome else None
        retry_after = getattr(exc, "retry_after", None)  # Set by error_from_response
        if retry_after is None:
            return backoff
        return min(max(retry_after, backoff), self.max_wait)  # "At least" Retry-After


def log_retry(retry_state: tenacity.RetryCallState) -> None:
    """before_sleep hook: one WARNING line per retry, with the reason and the wait."""
    exc = retry_state.outcome.exception() if retry_state.outcome else None
    wait = retry_state.next_action.sleep if retry_state.next_action else 0.0
    logger.warning(
        "attempt %d failed with %s: %s; retrying in %.2fs",
        retry_state.attempt_number,  # 1 for the first try
        type(exc).__name__,  # e.g. RateLimitedError
        exc,  # The error message
        wait,  # What our wait strategy decided
    )


def _policy(max_attempts: int, max_wait: float) -> dict[str, Any]:
    """Keyword arguments common to Retrying and AsyncRetrying."""
    return {
        "retry": tenacity.retry_if_exception(is_retryable),  # WHAT to retry
        "stop": tenacity.stop_after_attempt(max_attempts),  # WHEN to give up
        # HOW LONG to wait: random in [0, 0.5*2**(n-1)] seconds, capped at 8 ("full jitter").
        "wait": wait_retry_after(
            tenacity.wait_random_exponential(multiplier=0.5, max=8), max_wait=max_wait
        ),
        "before_sleep": log_retry,  # Log each retry (never retry silently)
        "reraise": True,  # After the last attempt, raise the real error (not tenacity.RetryError)
    }


def make_retrying(
    *, max_attempts: int = 5, max_wait: float = 60.0, sleep: Callable[[float], None] = time.sleep
) -> tenacity.Retrying:
    """A fresh synchronous retry controller (create one per logical request)."""
    return tenacity.Retrying(sleep=sleep, **_policy(max_attempts, max_wait))


def make_async_retrying(
    *,
    max_attempts: int = 5,
    max_wait: float = 60.0,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> tenacity.AsyncRetrying:
    """The same policy for coroutines; waits with a non-blocking ``asyncio.sleep``."""
    return tenacity.AsyncRetrying(sleep=sleep, **_policy(max_attempts, max_wait))
