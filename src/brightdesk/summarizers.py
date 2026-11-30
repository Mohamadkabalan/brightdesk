"""Section 2.4: Protocols — depend on what an object can DO, not on what class it is."""

from __future__ import annotations

from collections.abc import Iterable, Iterator  # Loopable inputs / generator outputs
from typing import Protocol, runtime_checkable  # Structural typing

from brightdesk.llm import LLMClient, ask  # The real interface you will build in Chapter 6

from .tickets import Ticket  # The Chapter 2 ticket model


@runtime_checkable  # Allows isinstance(obj, Summarizer) checks (method names only)
class Summarizer(Protocol):
    """Anything with a matching `summarize` method is a Summarizer. No inheritance needed."""

    def summarize(self, text: str, *, max_words: int = 12) -> str:
        """Return a short summary of `text`."""
        ...  # Protocol methods have no body; `...` is the conventional placeholder


class FirstSentenceSummarizer:
    """Rule-based: the first sentence, cut to `max_words`. Note: it does NOT subclass."""

    def summarize(self, text: str, *, max_words: int = 12) -> str:
        first = text.replace("!", ".").replace("?", ".").split(".")[0]  # Up to the first stop
        words = first.split()  # Split on any whitespace
        suffix = "…" if len(words) > max_words else ""  # Show that we cut something off
        return " ".join(words[:max_words]) + suffix


class LLMSummarizer:
    """LLM-based: the same method, implemented with a model. Previews Chapter 6."""

    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm  # Any LLMClient: AnthropicLLM, OpenAILLM, or FakeLLM in tests

    def summarize(self, text: str, *, max_words: int = 12) -> str:
        prompt = f"Summarize this support ticket in at most {max_words} words:\n\n{text}"
        return ask(self.llm, prompt).strip()  # ask() sends one user message, returns the text


def summarize_tickets(summarizer: Summarizer, tickets: Iterable[Ticket]) -> Iterator[str]:
    """Yield 'T-1001: summary' lines. Works with ANY object that satisfies Summarizer."""
    for ticket in tickets:
        yield f"{ticket.id}: {summarizer.summarize(ticket.body)}"
