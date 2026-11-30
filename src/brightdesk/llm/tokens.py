"""Rough token estimation.

Exact counts depend on each model's tokenizer; providers offer token-counting endpoints for
precise numbers. For budgeting and quick checks, ~4 characters per token is a good English
rule of thumb.
"""

import math  # math.ceil rounds up so we never under-estimate

# Average characters per token for English prose (code and other languages differ).
CHARS_PER_TOKEN = 4.0


def estimate_tokens(text: str) -> int:
    """Estimate how many tokens ``text`` will use (always at least 1 for non-empty text)."""
    if not text:  # Empty string -> zero tokens
        return 0
    return max(1, math.ceil(len(text) / CHARS_PER_TOKEN))  # Round up, minimum of one token
