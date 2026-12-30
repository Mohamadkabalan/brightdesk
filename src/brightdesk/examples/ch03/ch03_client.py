"""BrightdeskClient: a small synchronous client for the Brightdesk REST API (httpx2 + tenacity)."""

from __future__ import annotations

import time
import uuid  # uuid4() generates idempotency keys
from collections.abc import Callable, Iterator
from types import TracebackType
from typing import Any, Self

import httpx2

from brightdesk.examples.ch03.ch03_models import Note, Ticket, TicketPage, TicketSummary, error_from_response
from brightdesk.examples.ch03.ch03_retry import make_retrying

DEFAULT_BASE_URL = "https://api.brightdesk.example/v1"  # Fictional; .example never resolves
# Fail fast if we cannot even connect; allow longer for the server to produce the response.
DEFAULT_TIMEOUT = httpx2.Timeout(10.0, connect=3.0)


class BrightdeskClient:
    """Typed access to tickets and notes, with timeouts, retries and pagination built in."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: httpx2.Timeout = DEFAULT_TIMEOUT,
        max_attempts: int = 5,
        transport: httpx2.BaseTransport | None = None,  # Tests pass a MockTransport here
        sleep: Callable[[float], None] = time.sleep,  # Tests pass a no-op or a recorder
    ) -> None:
        self.max_attempts = max_attempts  # Total tries per request, including the first one
        self._sleep = sleep  # How tenacity waits between attempts
        self._http = httpx2.Client(  # ONE client, reused for every request (connection pooling)
            base_url=base_url,  # Relative paths like "/tickets" are joined onto this
            headers={
                "Authorization": f"Bearer {api_key}",  # Sent on every request
                "Accept": "application/json",  # We only understand JSON
                "User-Agent": "brightdesk-copilot/0.1",  # Identify ourselves to the API owner
            },
            timeout=timeout,  # Never wait forever (httpx2's default is 5 s for everything)
            transport=transport,  # None = real network; MockTransport = in-process fake
        )

    # --- Lifecycle: use the client as a context manager so connections get closed ----------
    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Close pooled connections."""
        self._http.close()

    # --- The one place that talks HTTP ------------------------------------------------------
    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        """Send a request with retries; return the decoded JSON body or raise our own error."""
        retrying = make_retrying(max_attempts=self.max_attempts, sleep=self._sleep)  # Fresh state
        for attempt in retrying:  # Each iteration is one try; tenacity sleeps between them
            with attempt:  # An exception inside this block counts as a failed attempt
                response = self._http.request(method, path, **kwargs)  # May raise a timeout
                if response.is_error:  # 4xx or 5xx
                    raise error_from_response(response)  # Typed: RateLimitedError, AuthError...
                return response.json()  # Success: hand back plain Python data
        # Never reached (tenacity re-raises the last error), but type checkers want a return.
        raise AssertionError("unreachable")

    # --- Endpoints ---------------------------------------------------------------------------
    def list_tickets_page(self, *, limit: int = 25, cursor: str | None = None) -> TicketPage:
        """GET /tickets: one page of summaries."""
        params: dict[str, Any] = {"limit": limit}
        if cursor is not None:  # Omit the parameter entirely on the first page
            params["cursor"] = cursor
        return TicketPage.model_validate(self._request("GET", "/tickets", params=params))

    def iter_tickets(self, *, page_size: int = 25) -> Iterator[TicketSummary]:
        """Yield every ticket across all pages, fetching each page only when it is needed."""
        cursor: str | None = None  # No cursor = start at the beginning
        while True:
            page = self.list_tickets_page(limit=page_size, cursor=cursor)
            yield from page.data  # Hand out this page's tickets one by one
            if page.next_cursor is None:  # The server says there is nothing more
                return
            cursor = page.next_cursor  # Opaque token: pass it back exactly as received

    def get_ticket(self, ticket_id: str) -> Ticket:
        """GET /tickets/{id}: the full ticket."""
        return Ticket.model_validate(self._request("GET", f"/tickets/{ticket_id}"))

    def add_note(self, ticket_id: str, text: str, *, idempotency_key: str | None = None) -> Note:
        """POST /tickets/{id}/notes. The idempotency key makes retries of this POST safe."""
        key = idempotency_key or str(uuid.uuid4())  # Same key for every retry of THIS call
        data = self._request(
            "POST",
            f"/tickets/{ticket_id}/notes",
            json={"text": text},
            headers={"Idempotency-Key": key},
        )
        return Note.model_validate(data)
