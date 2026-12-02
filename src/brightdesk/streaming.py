"""Section 2.8: generators for streaming and batching.

LLM SDKs deliver streamed answers as an iterator of small text pieces. Our own
``LLMClient.stream(...)`` (Chapter 6) returns ``Iterator[str]`` for exactly that reason.
"""

from __future__ import annotations

import itertools  # batched() (Python 3.12+), islice(), ...
import re  # Split text into words while keeping the spaces
import sys  # Default output stream
from collections.abc import Iterable, Iterator  # Generator types
from typing import TextIO  # Type for "a file-like object you can write text to"
import time

def fake_stream(text: str) -> Iterator[str]:
    """Yield `text` one word at a time (spaces kept), the way a streaming API delivers it."""
    for piece in re.split(r"(\s+)", text):  # The ( ) group keeps the separators in the result
        if piece:  # re.split can produce empty strings at the edges
            time.sleep(1)
            yield piece  # Pause here until the consumer asks for the next piece


def print_stream(chunks: Iterable[str], out: TextIO = sys.stdout) -> str:
    """Show each chunk as soon as it arrives and return the full text at the end."""
    pieces: list[str] = []  # Keep everything so the caller gets the complete answer
    for chunk in chunks:  # Pulls one chunk at a time from the generator
        out.write(chunk)  # Display it immediately
        out.flush()  # Don't let the terminal buffer it; the user should see it now
        pieces.append(chunk)
    out.write("\n")
    return "".join(pieces)  # str.join is much faster than += in a loop

def iter_batches[T](items: Iterable[T], size: int) -> Iterator[list[T]]:
    """Group any iterable into lists of `size` (the last batch may be smaller)."""
    if size < 1:  # batched() would raise too, but our message is clearer
        raise ValueError("size must be at least 1")
    # strict=False: a short last batch is fine (strict=True would raise ValueError instead).
    for batch in itertools.batched(items, size, strict=False):  # batched yields tuples
        yield list(batch)  # Lists are friendlier for callers that want to append or sort
