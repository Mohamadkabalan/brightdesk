"""A simulated Brightdesk REST API, served in-process through ``httpx2.MockTransport``.

Nothing here touches the network. The client builds a real ``httpx2.Request``; instead of
sending it over a socket, MockTransport hands it to ``FakeBrightdeskAPI.handle``, which returns
the ``httpx2.Response`` a real server would have sent. Faults (429, 503, timeouts) are
*scripted*, so every test is deterministic.
"""

from __future__ import annotations

import asyncio  # Only used to simulate network latency in the async handler
import base64  # Cursors are opaque base64 strings, like many real APIs use
import json  # Parse request bodies and load the ticket dataset
from collections import deque  # A queue of scripted faults, consumed one per request
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import httpx2

# examples/ch03/ch03_fake_api.py -> parents[2] is the code/ directory that holds data/.
DATA_FILE = Path(__file__).resolve().parents[2] / "data" / "tickets.jsonl"
MAX_PAGE_SIZE = 100  # The help center says: "request up to 100 records per page"


def load_ticket_rows(path: Path = DATA_FILE) -> list[dict[str, Any]]:
    """Read the 20 Brightdesk support tickets from JSONL (one JSON object per line)."""
    with path.open(encoding="utf-8") as file:  # Always pass an explicit encoding
        return [json.loads(line) for line in file if line.strip()]  # Skip blank lines


def encode_cursor(offset: int) -> str:
    """Turn a position into an opaque cursor string (clients must not parse it)."""
    return base64.urlsafe_b64encode(f"o:{offset}".encode()).decode()


def decode_cursor(cursor: str) -> int:
    """Inverse of encode_cursor; raises ValueError for anything we did not issue."""
    raw = base64.urlsafe_b64decode(cursor.encode()).decode()  # binascii.Error is a ValueError
    if not raw.startswith("o:"):  # Not one of our cursors (e.g. an empty string)
        raise ValueError(f"invalid cursor: {cursor!r}")
    return int(raw.removeprefix("o:"))  # int() also raises ValueError on garbage


def error_response(
    status: int, code: str, message: str, headers: dict[str, str] | None = None
) -> httpx2.Response:
    """Build an error in Brightdesk's JSON shape: {"error": {"code": ..., "message": ...}}."""
    return httpx2.Response(
        status, headers=headers, json={"error": {"code": code, "message": message}}
    )


def summary(row: dict[str, Any]) -> dict[str, Any]:
    """The list endpoint returns only these fields; fetch /tickets/{id} for the full ticket."""
    return {"id": row["id"], "subject": row["subject"], "created_at": row["created_at"]}


class FakeBrightdeskAPI:
    """In-memory stand-in for https://api.brightdesk.example/v1.

    Routes: GET /v1/tickets?limit=&cursor=   GET /v1/tickets/{id}   POST /v1/tickets/{id}/notes

    ``faults`` scripts what happens to each incoming request, in order: ``None`` (normal),
    ``"429"``, ``"503"``, ``"timeout"`` (raise before the server does anything) or
    ``"lost_response"`` (the server does the work, then the reply is lost).
    """

    def __init__(
        self,
        tickets: Iterable[dict[str, Any]] | None = None,
        *,
        api_key: str = "sk-test-123",
        faults: Iterable[str | None] = (),
        retry_after: str = "2",
        max_concurrency: int | None = None,
        latency_s: float = 0.0,
    ) -> None:
        rows = list(tickets) if tickets is not None else load_ticket_rows()
        self.tickets = {row["id"]: row for row in rows}  # Index tickets by id for O(1) lookups
        self.api_key = api_key  # The only key this fake server accepts
        self.faults: deque[str | None] = deque(faults)  # Scripted outcomes, one per request
        self.retry_after = retry_after  # Value of the Retry-After header on 429s (seconds)
        self.max_concurrency = max_concurrency  # Async only: more parallel requests -> 429
        self.latency_s = latency_s  # Async only: pretend each request takes this long
        self.requests: list[httpx2.Request] = []  # Every request received, for assertions
        self.created_notes: list[dict[str, Any]] = []  # Notes in creation order
        self._notes_by_key: dict[str, dict[str, Any]] = {}  # Idempotency-Key -> note
        self.in_flight = 0  # Requests currently being "processed" (async handler)
        self.max_in_flight = 0  # Highest concurrency we ever saw

    # --- Transports ----------------------------------------------------------------------
    def transport(self) -> httpx2.MockTransport:
        """A transport for ``httpx2.Client`` (sync handler)."""
        return httpx2.MockTransport(self.handle)

    def async_transport(self) -> httpx2.MockTransport:
        """A transport for ``httpx2.AsyncClient`` (async handler with latency)."""
        return httpx2.MockTransport(self.handle_async)

    # --- Request handling ----------------------------------------------------------------
    def handle(self, request: httpx2.Request) -> httpx2.Response:
        """Process one request: apply the next scripted fault, check auth, then route."""
        self.requests.append(request)  # Record it so tests can count calls and inspect headers
        fault = self.faults.popleft() if self.faults else None  # Next scripted outcome
        match fault:
            case "429":  # Rate limited: tell the client how long to back off
                return error_response(
                    429, "E429", "Rate limit exceeded", {"Retry-After": self.retry_after}
                )
            case "503":  # Planned maintenance (Brightdesk error E503)
                return error_response(503, "E503", "Scheduled maintenance, retry later")
            case "timeout":  # The server never answered in time
                raise httpx2.ReadTimeout("Simulated read timeout", request=request)
        if request.headers.get("authorization") != f"Bearer {self.api_key}":
            return error_response(401, "unauthorized", "Missing or invalid API key")
        response = self._route(request)  # The real work happens here
        if fault == "lost_response":  # Work done, but the reply never reached the client
            raise httpx2.ReadTimeout("Simulated: response lost after processing", request=request)
        return response

    async def handle_async(self, request: httpx2.Request) -> httpx2.Response:
        """Async variant: tracks concurrency and simulates latency with a non-blocking sleep."""
        self.in_flight += 1  # One more request is being served right now
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            if self.max_concurrency is not None and self.in_flight > self.max_concurrency:
                self.requests.append(request)  # Count rejected requests too
                return error_response(
                    429, "E429", "Too many concurrent requests", {"Retry-After": self.retry_after}
                )
            await asyncio.sleep(self.latency_s)  # Other requests can run while this one "waits"
            return self.handle(request)
        finally:
            self.in_flight -= 1  # Always runs, even if handle() raised

    def _route(self, request: httpx2.Request) -> httpx2.Response:
        """Dispatch on (method, path segments) with structural pattern matching."""
        parts = request.url.path.strip("/").split(
            "/"
        )  # "/v1/tickets/T-1" -> ["v1", "tickets", "T-1"]
        match (request.method, parts):
            case ("GET", ["v1", "tickets"]):
                return self._list_tickets(request)
            case ("GET", ["v1", "tickets", ticket_id]):
                return self._get_ticket(ticket_id)
            case ("POST", ["v1", "tickets", ticket_id, "notes"]):
                return self._add_note(request, ticket_id)
            case _:
                return error_response(
                    404, "not_found", f"No route for {request.method} {request.url.path}"
                )

    def _list_tickets(self, request: httpx2.Request) -> httpx2.Response:
        params = request.url.params  # Parsed query string, e.g. ?limit=25&cursor=...
        try:
            limit = int(params.get("limit", "25"))  # Default page size
            offset = decode_cursor(params["cursor"]) if "cursor" in params else 0
        except ValueError:
            return error_response(
                400, "invalid_parameter", "Bad limit or cursor (use next_cursor as-is)"
            )
        if not 1 <= limit <= MAX_PAGE_SIZE:
            return error_response(400, "invalid_parameter", f"limit must be 1..{MAX_PAGE_SIZE}")
        rows = sorted(self.tickets.values(), key=lambda row: row["id"])  # Stable order
        page = rows[offset : offset + limit]  # The slice for this page
        next_offset = offset + limit
        next_cursor = encode_cursor(next_offset) if next_offset < len(rows) else None
        return httpx2.Response(
            200, json={"data": [summary(r) for r in page], "next_cursor": next_cursor}
        )

    def _get_ticket(self, ticket_id: str) -> httpx2.Response:
        row = self.tickets.get(ticket_id)
        if row is None:
            return error_response(404, "not_found", f"Ticket {ticket_id} not found")
        return httpx2.Response(200, json=row)

    def _add_note(self, request: httpx2.Request, ticket_id: str) -> httpx2.Response:
        if ticket_id not in self.tickets:
            return error_response(404, "not_found", f"Ticket {ticket_id} not found")
        try:
            body = json.loads(request.content)  # The raw bytes the client sent
        except ValueError:
            return error_response(400, "invalid_json", "Body must be JSON")
        text = body.get("text") if isinstance(body, dict) else None
        if not isinstance(text, str) or not text.strip():
            return error_response(422, "validation_error", "'text' must be a non-empty string")
        key = request.headers.get("idempotency-key")  # Header names are case-insensitive
        if key is not None and key in self._notes_by_key:  # A retry of a request we already did
            return httpx2.Response(200, json=self._notes_by_key[key])  # Replay; create nothing
        note = {"id": f"N-{len(self.created_notes) + 1}", "ticket_id": ticket_id, "text": text}
        self.created_notes.append(note)
        if key is not None:
            self._notes_by_key[key] = note  # Remember it so retries are harmless
        return httpx2.Response(201, json=note)
