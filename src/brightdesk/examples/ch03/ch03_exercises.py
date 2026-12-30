import asyncio
from typing import Callable, Iterable, Literal
import httpx2
import tenacity
import time
from brightdesk.examples.ch03.ch03_retry import _policy
from brightdesk.examples.ch03.ch03_async_client import AsyncBrightdeskClient
from brightdesk.examples.ch03.ch03_models import Ticket

Action= Literal["ok","retry","fix"]

def classify_status(status_code: int) -> Action:
    if 200<=status_code<300:
        return "ok"
    elif 500<=status_code<600  or status_code in (408, 429):
        return "retry"
    else:
        return "fix"

print(classify_status(200))

def make_flaky_handler(
    statuses: Iterable[int],
) -> tuple[Callable[[httpx2.Request], httpx2.Response], list[str]]:
    """Return (handler, seen): the handler answers with `statuses` in order, then 200 forever."""
    remaining = list(statuses)  # The closure below mutates this list - that is the "state"
    seen: list[str] = []  # Paths of requests the handler received, for assertions

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request.url.path)
        status = remaining.pop(0) if remaining else 200  # Next scripted status, or success
        if status == 200:
            return httpx2.Response(
                200,
                json={
                    "id": "T-1003",
                    "subject": "429 errors from API",
                    "created_at": "2026-10-03T09:14:00Z",
                    "customer_email": "dev@pixelforge.example",
                    "body": "...",
                },
            )
        return httpx2.Response(
            status, json={"error": {"code": f"E{status}", "message": "scripted"}}
        )

    return handler, seen

def make_budgeted_retrying(
    *, max_attempts: int = 5, budget_s: float = 30.0, sleep: Callable[[float], None] = time.sleep
) -> tenacity.Retrying:
    """Same policy as make_retrying, but give up early if the NEXT wait would blow the budget."""
    policy = _policy(max_attempts, max_wait=60.0)  # Reuse retry/wait/logging/reraise
    # `|` combines stop conditions: stop when EITHER is true. stop_before_delay looks ahead:
    # it stops if (time spent so far + the upcoming sleep) would reach budget_s.
    policy["stop"] = tenacity.stop_after_attempt(max_attempts) | tenacity.stop_before_delay(
        budget_s
    )
    return tenacity.Retrying(sleep=sleep, **policy)


async def fetch_full_tickets(
    client: AsyncBrightdeskClient, *, deadline_s: float = 30.0
) -> list[Ticket]:
    """List all ticket ids (async generator), then fetch full tickets concurrently.

    Raises TimeoutError if the whole operation takes longer than ``deadline_s``.
    """
    async with asyncio.timeout(deadline_s):  # One deadline for EVERYTHING inside the block
        ids = [
            summary.id async for summary in client.iter_tickets(page_size=10)
        ]  # Async comprehension
        return await client.get_tickets(ids)  # gather + the client's semaphore
