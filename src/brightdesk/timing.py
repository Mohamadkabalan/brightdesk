"""Section 2.7: two ways to write a context manager that measures elapsed time."""

from __future__ import annotations

import logging  # Report timings through logging, not print
import time  # perf_counter(): a high-resolution clock for measuring durations
from collections.abc import Iterator  # Return type of a generator-based context manager
from contextlib import contextmanager  # Turns a generator function into a context manager
from types import TracebackType  # Type of the traceback argument to __exit__

logger = logging.getLogger(__name__)


class Timer:
    """Class-based context manager: `with Timer() as t: ...` then read `t.elapsed_ms`."""

    def __init__(self) -> None:
        self.start = 0.0  # Set in __enter__
        self.elapsed_ms = 0.0  # Set in __exit__

    def __enter__(self) -> Timer:
        """Runs at the start of the with-block. Its return value is bound by `as`."""
        self.start = time.perf_counter()  # Remember when we started
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,  # The exception class, if the block raised
        exc: BaseException | None,  # The exception object itself
        tb: TracebackType | None,  # Its traceback
    ) -> None:
        """Runs when the block ends, normally OR because of an exception."""
        self.elapsed_ms = (time.perf_counter() - self.start) * 1000  # Seconds -> milliseconds
        # Returning None (falsy) means "don't swallow the exception": it keeps propagating.


@contextmanager  # The code before `yield` is __enter__, the code after it is __exit__
def timed(label: str) -> Iterator[None]:
    """Log how long the with-block took, even if it raised an exception."""
    start = time.perf_counter()  # "Enter" step
    try:
        yield  # The body of the with-block runs here
    finally:  # `finally` runs on success AND on exceptions
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info("timed label=%s elapsed_ms=%.1f", label, elapsed_ms)  # "Exit" step
