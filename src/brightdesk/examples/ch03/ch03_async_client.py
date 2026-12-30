"""AsyncBrightdeskClient plus helpers for bounded concurrency with asyncio."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from types import TracebackType
from typing import Any, Self

import httpx2

from brightdesk.examples.ch03.ch03_client import DEFAULT_BASE_URL, DEFAULT_TIMEOUT
from brightdesk.examples.ch03.ch03_models import BrightdeskAPIError, Ticket, TicketPage, TicketSummary, error_from_response
from brightdesk.examples.ch03.ch03_retry import make_async_retrying


class AsyncBrightdeskClient:
    """The async twin of BrightdeskClient: same behaviour, but every request is awaited."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: httpx2.Timeout = DEFAULT_TIMEOUT,
        max_attempts: int = 5,
        max_concurrency: int = 5,
        transport: httpx2.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,  # Tests inject a no-op
    ) -> None:
        self.max_attempts = max_attempts  # Total tries per request
        self._sleep = sleep  # Used by tenacity between attempts
        # At most `max_concurrency` requests in flight at once, however many tasks we start.
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._http = httpx2.AsyncClient(  # Same options as the sync client, async I/O
            base_url=base_url,  # "/tickets" -> https://api.brightdesk.example/v1/tickets
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
            timeout=timeout,  # Per-request limits; asyncio.timeout adds an overall deadline
            transport=transport,  # MockTransport(async handler) in tests
        )

    async def __aenter__(self) -> Self:  # `async with AsyncBrightdeskClient(...) as c:`
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self._http.aclose()  # Closing is I/O too, so it is awaited

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        """Async twin of BrightdeskClient._request: retries, typed errors, decoded JSON."""
        retrying = make_async_retrying(max_attempts=self.max_attempts, sleep=self._sleep)
        async for attempt in retrying:  # `async for`: waiting between attempts is awaited
            with attempt:  # A plain `with` - the attempt itself is not async
                async with self._semaphore:  # Hold a slot only while the request is in flight
                    response = await self._http.request(method, path, **kwargs)  # Suspends here
                if response.is_error:  # 4xx/5xx -> typed error; tenacity decides on a retry
                    raise error_from_response(response)
                return response.json()  # Success
        raise AssertionError("unreachable")  # tenacity re-raises the last error

    async def list_tickets_page(self, *, limit: int = 25, cursor: str | None = None) -> TicketPage:
        """GET /tickets: one page of summaries."""
        params: dict[str, Any] = {"limit": limit}
        if cursor is not None:  # First page: no cursor parameter at all
            params["cursor"] = cursor
        return TicketPage.model_validate(await self._request("GET", "/tickets", params=params))

    async def iter_tickets(self, *, page_size: int = 25) -> AsyncIterator[TicketSummary]:
        """An async generator: `async for ticket in client.iter_tickets(): ...`."""
        cursor: str | None = None  # Start at the beginning
        while True:
            page = await self.list_tickets_page(limit=page_size, cursor=cursor)  # Await a page
            for ticket in page.data:
                yield ticket  # `yield` inside `async def` makes this an async generator
            if page.next_cursor is None:  # Last page reached
                return
            cursor = page.next_cursor  # Opaque: pass it back unchanged

    async def get_ticket(self, ticket_id: str) -> Ticket:
        """GET /tickets/{id}: the full ticket."""
        return Ticket.model_validate(await self._request("GET", f"/tickets/{ticket_id}"))

    async def get_tickets(self, ticket_ids: Iterable[str]) -> list[Ticket]:
        """Fetch many tickets concurrently. The semaphore keeps us under the server's limit."""
        coroutines = [self.get_ticket(tid) for tid in ticket_ids]  # Created, not yet running
        return list(await asyncio.gather(*coroutines))  # Run all; results in input order

    async def get_tickets_settled(
        self, ticket_ids: Iterable[str]
    ) -> dict[str, Ticket | BrightdeskAPIError]:
        """Like get_tickets, but one bad id does not sink the whole batch."""
        ids = list(ticket_ids)  # We need the ids twice: to start tasks and to label results
        results = await asyncio.gather(*(self.get_ticket(t) for t in ids), return_exceptions=True)
        settled: dict[str, Ticket | BrightdeskAPIError] = {}
        for tid, result in zip(ids, results, strict=True):  # gather keeps the input order
            if isinstance(result, BrightdeskAPIError):  # An expected API failure: record it
                settled[tid] = result
            elif isinstance(result, BaseException):  # A bug or cancellation: never swallow it
                raise result
            else:  # A Ticket
                settled[tid] = result
        return settled
