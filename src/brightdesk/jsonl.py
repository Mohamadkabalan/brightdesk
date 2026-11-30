"""Read and write JSON Lines (JSONL) files: one JSON object per line.

In your repository this file is ``src/brightdesk/jsonl.py``.
"""

from __future__ import annotations

import logging  # Libraries log; they never print
from collections.abc import Iterable, Iterator  # Types for "anything loopable" / "a generator"
from dataclasses import dataclass, field  # Simple result containers
from pathlib import Path  # Object-oriented file paths

from pydantic import BaseModel, ValidationError  # Base class for models + its error type

from .errors import DataError, InvalidRowError  # Our own exception hierarchy
from .tickets import Ticket  # The model each line must match

logger = logging.getLogger(__name__)  # Named after the module, e.g. "brightdesk.jsonl"


def read_lines(path: Path) -> Iterator[tuple[int, str]]:
    """Yield (line_number, text) for every non-blank line. Reads lazily, line by line."""
    if not path.exists():  # Fail with OUR error type and a clear message
        raise DataError(f"File not found: {path}")
    with path.open(encoding="utf-8") as file:  # The with-block closes the file, even on errors
        for line_number, line in enumerate(file, start=1):  # Count lines from 1, like editors
            if line.strip():  # Skip blank lines (a trailing newline at the end is common)
                yield line_number, line  # Hand one line to the caller, then pause here


def format_validation_error(error: ValidationError) -> str:
    """Compress Pydantic's multi-line message into 'field: reason; field: reason'."""
    parts = []
    for item in error.errors(include_url=False):  # One dict per problem
        location = ".".join(str(part) for part in item["loc"]) or "(row)"  # e.g. "created_at"
        parts.append(f"{location}: {item['msg']}")  # e.g. "created_at: Field required"
    return "; ".join(parts)


def parse_ticket(path: Path, line_number: int, line: str) -> Ticket:
    """Validate one line, converting Pydantic's error into our InvalidRowError."""
    try:
        return Ticket.model_validate_json(line)  # Parse JSON AND validate in one fast step
    except ValidationError as error:
        # `from error` keeps the original exception attached as __cause__ for debugging.
        raise InvalidRowError(path, line_number, format_validation_error(error)) from error


def iter_tickets(path: str | Path) -> Iterator[Ticket]:
    """Strict, lazy loader: yield tickets one by one; raise on the first bad row."""
    path = Path(path)  # Accept "data/tickets.jsonl" or a Path
    for line_number, line in read_lines(path):
        yield parse_ticket(path, line_number, line)


@dataclass
class LoadResult:
    """Everything a lenient load produced: the good tickets and the bad rows."""

    tickets: list[Ticket] = field(default_factory=list)  # Valid tickets, in file order
    errors: list[InvalidRowError] = field(default_factory=list)  # One entry per bad line

    @property
    def ok(self) -> bool:
        """True when every row was valid."""
        return not self.errors


def load_tickets(path: str | Path) -> LoadResult:
    """Lenient loader: keep going after bad rows and report all of them at the end."""
    path = Path(path)
    result = LoadResult()  # A fresh result object for every call
    for line_number, line in read_lines(path):
        try:
            result.tickets.append(parse_ticket(path, line_number, line))
        except InvalidRowError as error:  # Record the problem and move on to the next line
            logger.warning("invalid row: %s", error)  # %s: formatted only if the log is shown
            result.errors.append(error)
    logger.info(
        "loaded tickets path=%s valid=%d invalid=%d",  # key=value pairs are easy to search
        path,
        len(result.tickets),
        len(result.errors),
    )
    return result


def write_jsonl(path: str | Path, items: Iterable[BaseModel]) -> int:
    """Write models as JSONL (one compact JSON object per line). Returns the row count."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)  # Create missing folders, e.g. out/
    count = 0
    with path.open("w", encoding="utf-8") as file:  # Always say utf-8: "für" must survive
        for item in items:
            file.write(item.model_dump_json() + "\n")  # model_dump_json never adds newlines
            count += 1
    return count
