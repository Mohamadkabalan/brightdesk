"""The LLMClient interface and a small, provider-neutral error hierarchy."""

from __future__ import annotations

from collections.abc import Iterator, Sequence  # Abstract types for "iterable stream" / "list-like"
from typing import Protocol, runtime_checkable  # Protocol = structural ("duck") typing

from pydantic import BaseModel

from .types import LLMResponse, Message, ToolSpec


class LLMError(Exception):
    """Base class for every LLM failure our adapters raise."""


class LLMAuthError(LLMError):
    """Missing or invalid API key (HTTP 401/403). Retrying will not help."""


class LLMBadRequestError(LLMError):
    """The request itself is invalid (HTTP 400/404/422). Fix the code; retrying will not help."""


class LLMRateLimitError(LLMError):
    """Too many requests (HTTP 429). Retry later with backoff."""


class LLMTimeoutError(LLMError):
    """The request took longer than the configured timeout."""


class LLMServerError(LLMError):
    """The provider failed or was unreachable (HTTP 5xx, overloaded, connection error)."""


@runtime_checkable  # Lets tests do ``isinstance(obj, LLMClient)``
class LLMClient(Protocol):
    """Anything with these attributes and methods can be used as an LLM in Brightdesk."""

    model: str  # The model identifier this client talks to

    def complete(
        self,
        messages: Sequence[Message],
        *,
        system: str | None = None,
        max_tokens: int = 1024,
        tools: Sequence[ToolSpec] | None = None,
        output_schema: type[BaseModel] | None = None,
    ) -> LLMResponse:
        """Send a conversation and return the full response.

        If ``output_schema`` is given, the provider is asked for JSON matching that Pydantic model
        and the validated object is placed in ``LLMResponse.parsed`` (``None`` if it failed).
        """
        ...

    def stream(
        self,
        messages: Sequence[Message],
        *,
        system: str | None = None,
        max_tokens: int = 1024,
    ) -> Iterator[str]:
        """Yield the response text in small pieces as the model generates it."""
        ...


def ask(llm: LLMClient, prompt: str, *, system: str | None = None, max_tokens: int = 1024) -> str:
    """Convenience helper: one user prompt in, response text out."""
    response = llm.complete([Message.user(prompt)], system=system, max_tokens=max_tokens)
    return response.text
