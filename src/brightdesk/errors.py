"""A small exception hierarchy for Brightdesk data problems.

Callers can catch one specific error (InvalidRowError) or everything we raise (BrightdeskError).
``brightdesk.llm`` uses the same pattern: LLMError -> LLMRateLimitError, LLMAuthError, ...
"""

from __future__ import annotations

from pathlib import Path


class BrightdeskError(Exception):
    """Base class for every error our code raises on purpose."""


class DataError(BrightdeskError):
    """A problem with input data (missing file, bad rows, ...)."""


class InvalidRowError(DataError):
    """One line of a JSONL file is not valid JSON or does not match the model."""

    def __init__(self, path: Path, line_number: int, message: str) -> None:
        self.path = path  # Which file
        self.line_number = line_number  # 1-based, like your editor shows it
        self.message = message  # A short, human-readable reason
        super().__init__(f"{path}:{line_number}: {message}")  # The text str(error) returns
