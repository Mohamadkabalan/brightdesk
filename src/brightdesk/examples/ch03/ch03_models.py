from __future__ import annotations

import httpx2

from datetime import datetime
from pydantic import BaseModel


# --- Payload models: validate JSON at the boundary, then work with typed objects -----------
class TicketSummary(BaseModel):
    """One row of GET /v1/tickets (the list endpoint returns summaries only)."""

    id: str
    subject: str
    created_at: datetime  # Pydantic parses the ISO 8601 string into a datetime


class Ticket(TicketSummary):
    """The full ticket from GET /v1/tickets/{id}."""

    customer_email: str
    body: str


class TicketPage(BaseModel):
    """One page of results plus the cursor for the next page (None on the last page)."""

    data: list[TicketSummary]
    next_cursor: str | None = None


class Note(BaseModel):
    """An internal note created with POST /v1/tickets/{id}/notes."""

    id: str
    ticket_id: str
    text: str

class BrightdeskAPIError(Exception):
    """Base class for every error the Brightdesk API client raises."""

    retryable: bool = False  # Subclasses that are worth retrying override this

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)  # Keeps str(error) == message for the base Exception
        self.status_code = status_code  # HTTP status, e.g. 429
        self.code = code  # Brightdesk error code from the body, e.g. "E429"
        self.retry_after = retry_after  # Seconds the server asked us to wait, if it said


class BadRequestError(BrightdeskAPIError):
    """400/404/409/422...: our request is wrong. Fix the code; retrying cannot help."""


class AuthError(BadRequestError):
    """401/403: missing, invalid or under-privileged API key."""


class NotFoundError(BadRequestError):
    """404: the resource does not exist."""


class RateLimitedError(BrightdeskAPIError):
    """429 (E429): too many requests. Wait Retry-After seconds, then retry."""

    retryable = True


class ServerError(BrightdeskAPIError):
    """5xx (e.g. E503 maintenance) or 408: a temporary server-side problem. Retry with backoff."""

    retryable = True


def parse_retry_after(value: str | None) -> float | None:
    """Parse a Retry-After header given in seconds ("2", "0.5"). Unknown formats -> None."""
    if value is None:  # Header absent
        return None
    try:
        return max(0.0, float(value))  # Never return a negative wait
    except ValueError:  # e.g. an HTTP date (see Exercise 3.2) or garbage
        return None


def error_from_response(response: httpx2.Response) -> BrightdeskAPIError:
    """Translate an HTTP error response into the matching BrightdeskAPIError subclass."""
    try:
        payload = response.json()  # Brightdesk errors look like {"error": {"code", "message"}}
    except ValueError:  # Not JSON at all (an HTML page from a proxy, an empty body...)
        payload = {}
    error = payload.get("error", {}) if isinstance(payload, dict) else {}
    message = error.get("message") or response.reason_phrase  # Fall back to "Not Found" etc.
    status = response.status_code
    retry_after = parse_retry_after(response.headers.get("retry-after"))
    details = {"status_code": status, "code": error.get("code"), "retry_after": retry_after}
    if status == 429:
        return RateLimitedError(message, **details)
    if status >= 500 or status == 408:  # 408 Request Timeout is transient as well
        return ServerError(message, **details)
    if status in (401, 403):
        return AuthError(message, **details)
    if status == 404:
        return NotFoundError(message, **details)
    return BadRequestError(message, **details)  # Every other 4xx
