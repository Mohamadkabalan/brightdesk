from __future__ import annotations

import argparse  # Command-line options
import logging  # Progress and problems go to the log
import sys  # stderr for the error report
from collections import Counter  # Count tickets per email domain
from collections.abc import Sequence  # argv type
from pathlib import Path  # File paths

from pydantic import BaseModel, Field  # The report is a model, so it can be dumped as JSON

from .errors import DataError  # Our exception for unreadable input
from brightdesk.files import atomic_write  # Exercise 2.5: never leave a half-written output file
from .jsonl import load_tickets  # The lenient loader from Section 2.5
from .log_setup import configure_logging  # Logging is configured at the entry point only

logger = logging.getLogger(__name__)


class RowProblem(BaseModel):
    """One bad line, ready to be printed or serialized."""

    line: int  # 1-based line number
    message: str  # Why it was rejected


class ValidationReport(BaseModel):
    """The result of validating one file."""

    path: str
    valid: int = 0  # Number of good, unique tickets
    invalid: int = 0  # Number of rejected lines
    problems: list[RowProblem] = Field(default_factory=list)
    by_domain: dict[str, int] = Field(default_factory=dict)  # e.g. {"northwind.example": 2}


def validate_file(path: Path, out: Path | None = None) -> ValidationReport:
    """Validate every row, reject duplicate ids, optionally write the clean rows."""
    result = load_tickets(path)  # Valid tickets + InvalidRowError for each bad line
    problems = [RowProblem(line=e.line_number, message=e.message) for e in result.errors]

    seen: set[str] = set()  # Ticket ids we have already accepted
    unique = []  # Valid tickets whose id was not seen before
    for ticket in result.tickets:
        if ticket.id in seen:  # Duplicate ids would break joins and evals later
            problems.append(RowProblem(line=0, message=f"duplicate id {ticket.id}"))
            continue
        seen.add(ticket.id)
        unique.append(ticket)

    if out is not None:  # Write only the good rows, atomically
        with atomic_write(out) as file:
            for ticket in unique:
                file.write(ticket.model_dump_json() + "\n")
        logger.info("wrote clean tickets path=%s rows=%d", out, len(unique))

    domains = Counter(ticket.domain for ticket in unique)  # Counter counts equal values
    return ValidationReport(
        path=str(path),
        valid=len(unique),
        invalid=len(problems),
        problems=sorted(problems, key=lambda p: p.line),  # File order; duplicates (line 0) first
        by_domain=dict(domains.most_common()),  # Most frequent domains first
    )


def print_report(report: ValidationReport) -> None:
    """Human-readable output: summary on stdout, problems on stderr."""
    print(f"{report.path}: {report.valid} valid, {report.invalid} invalid")
    for problem in report.problems:
        where = f"line {problem.line}" if problem.line else "file"
        print(f"  {where}: {problem.message}", file=sys.stderr)
    for domain, count in list(report.by_domain.items())[:3]:  # Top 3 customers by volume
        print(f"  {domain}: {count} ticket(s)")


def main(argv: Sequence[str] | None = None) -> int:
    """Exit code: 0 = all rows valid, 1 = some rows invalid, 2 = could not read the file."""
    parser = argparse.ArgumentParser(prog="validate_tickets")
    parser.add_argument("path", type=Path, help="JSONL file to validate")  # Positional argument
    parser.add_argument("--out", type=Path, help="write valid rows to this JSONL file")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument("--log-level", default="WARNING", help="DEBUG, INFO, WARNING, ...")
    args = parser.parse_args(argv)

    configure_logging(args.log_level)  # The entry point decides how logs look
    try:
        report = validate_file(args.path, args.out)
    except DataError as error:  # Missing file etc.: a clear message, not a traceback
        print(f"error: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(report.model_dump_json(indent=2))  # Machine-readable for CI
    else:
        print_report(report)
    return 0 if report.invalid == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
