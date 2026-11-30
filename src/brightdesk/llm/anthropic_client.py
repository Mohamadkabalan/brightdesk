"""Adapter for Anthropic's Messages API (``anthropic`` Python SDK 2.x, API version 2026-10-21).

Note: API version 2026-10-21 removed ``temperature``/``top_p``/``top_k``. Consistency comes from
clear prompts, structured outputs and evaluations — not from sampling knobs.
"""

from __future__ import annotations

import time  # perf_counter() measures request latency
from collections.abc import Iterator, Sequence
from typing import Any

import anthropic  # Official SDK: pip install "anthropic>=2.3,<3"
from pydantic import BaseModel, ValidationError

from .base import (
    LLMAuthError,
    LLMBadRequestError,
    LLMError,
    LLMRateLimitError,
    LLMServerError,
    LLMTimeoutError,
)
from .types import LLMResponse, Message, StopReason, ToolCall, ToolSpec, Usage

# Map Anthropic's stop reasons onto our provider-neutral ones.
_STOP_REASONS: dict[str, StopReason] = {
    "end_turn": "end_turn",  # The model finished naturally
    "stop_sequence": "end_turn",  # A custom stop sequence was hit
    "tool_use": "tool_use",  # The model wants us to run one or more tools
    "max_tokens": "max_tokens",  # Output was cut off by max_tokens
    "refusal": "refusal",  # The model declined for safety reasons
}


def to_anthropic_messages(messages: Sequence[Message]) -> list[dict[str, Any]]:
    """Convert our Message objects into the Messages API's content-block format."""
    converted: list[dict[str, Any]] = []
    for message in messages:
        blocks: list[dict[str, Any]] = []  # Each message becomes a list of content blocks
        if message.role == "user":
            for result in message.tool_results:  # Tool results must come first in a user turn
                blocks.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": result.call_id,  # Links the result to the model's request
                        "content": result.content,
                        "is_error": result.is_error,
                    }
                )
            if message.content:  # Optional text after the tool results
                blocks.append({"type": "text", "text": message.content})
        else:  # Assistant turn: text first, then any tool calls it made
            if message.content:
                blocks.append({"type": "text", "text": message.content})
            for call in message.tool_calls:
                blocks.append(
                    {"type": "tool_use", "id": call.id, "name": call.name, "input": call.arguments}
                )
        if not blocks:  # The API rejects empty messages, so fail early with a clear error
            raise ValueError(f"Cannot send an empty {message.role} message")
        converted.append({"role": message.role, "content": blocks})
    return converted


def _error_type(error: anthropic.APIError) -> str | None:
    """The API's error type, e.g. "overloaded_error", read from the error body."""
    body = error.body
    if isinstance(body, dict):
        inner = body.get("error")
        return inner.get("type") if isinstance(inner, dict) else body.get("type")
    return None


def _map_error(error: anthropic.APIError) -> LLMError:
    """Translate SDK exceptions into our neutral error types (order matters: specific first)."""
    if isinstance(error, anthropic.APITimeoutError):
        return LLMTimeoutError(str(error))
    if isinstance(error, anthropic.APIConnectionError):
        return LLMServerError(f"Connection problem: {error}")
    # Errors that arrive in the middle of a stream carry the stream's HTTP status (200),
    # so we also look at the error type in the body, not only at the status code.
    kind = _error_type(error)
    if isinstance(error, anthropic.RateLimitError) or kind == "rate_limit_error":
        return LLMRateLimitError(str(error))
    if isinstance(error, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        return LLMAuthError(str(error))
    if isinstance(error, anthropic.APIStatusError) and (
        error.status_code >= 500 or kind in {"overloaded_error", "api_error", "timeout_error"}
    ):
        return LLMServerError(str(error))  # 500 internal error, 529 overloaded, mid-stream outages
    if isinstance(error, anthropic.APIStatusError):
        return LLMBadRequestError(str(error))  # Remaining 4xx errors: our request is wrong
    return LLMError(str(error))


class AnthropicLLM:
    """LLMClient implementation backed by the Anthropic Messages API."""

    def __init__(
        self,
        model: str = "claude-haiku-5-5",
        *,
        api_key: str | None = None,  # None -> the SDK reads ANTHROPIC_API_KEY from the environment
        timeout: float = 60.0,  # Seconds before a single request gives up
        max_retries: int = 2,  # SDK retries 408/409/429/5xx and connection errors with backoff
        client: anthropic.Anthropic | None = None,  # Inject a pre-built client (useful in tests)
    ) -> None:
        self.model = model
        self._client = client or anthropic.Anthropic(
            api_key=api_key, timeout=timeout, max_retries=max_retries
        )

    def _request_kwargs(
        self,
        messages: Sequence[Message],
        system: str | None,
        max_tokens: int,
        tools: Sequence[ToolSpec] | None = None,
    ) -> dict[str, Any]:
        """Build the keyword arguments shared by create() and stream()."""
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,  # Required: hard cap on generated tokens
            "messages": to_anthropic_messages(messages),
        }
        if system:  # Only send a system prompt when we have one
            kwargs["system"] = system
        if tools:  # Tool definitions use JSON Schema under "input_schema"
            kwargs["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.input_schema}
                for t in tools
            ]
        return kwargs

    def complete(
        self,
        messages: Sequence[Message],
        *,
        system: str | None = None,
        max_tokens: int = 1024,
        tools: Sequence[ToolSpec] | None = None,
        output_schema: type[BaseModel] | None = None,
    ) -> LLMResponse:
        """Call the Messages API and normalize the result."""
        kwargs = self._request_kwargs(messages, system, max_tokens, tools)
        if output_schema is not None:
            # Structured outputs: constrain the reply to our schema. transform_schema() removes
            # JSON Schema features the API doesn't support and moves them into descriptions.
            kwargs["output_config"] = {
                "format": {
                    "type": "json_schema",
                    "schema": anthropic.transform_schema(output_schema),
                }
            }
        start = time.perf_counter()  # Start the latency timer
        try:
            raw = self._client.messages.create(**kwargs)  # The actual HTTP request
        except anthropic.APIError as error:  # Any SDK error -> our neutral error type
            raise _map_error(error) from error
        latency_ms = (time.perf_counter() - start) * 1000

        text = "".join(block.text for block in raw.content if block.type == "text")
        tool_calls = [
            ToolCall(id=block.id, name=block.name, arguments=dict(block.input))
            for block in raw.content
            if block.type == "tool_use"
        ]
        parsed = None
        if output_schema is not None and raw.stop_reason not in ("refusal", "max_tokens"):
            try:
                parsed = output_schema.model_validate_json(text)  # Validate, including constraints
            except ValidationError:
                parsed = None  # Caller checks for None and decides what to do
        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            stop_reason=_STOP_REASONS.get(raw.stop_reason or "", "other"),
            usage=Usage(input_tokens=raw.usage.input_tokens, output_tokens=raw.usage.output_tokens),
            model=raw.model,
            parsed=parsed,
            latency_ms=latency_ms,
        )

    def stream(
        self,
        messages: Sequence[Message],
        *,
        system: str | None = None,
        max_tokens: int = 1024,
    ) -> Iterator[str]:
        """Yield text deltas as they arrive (server-sent events under the hood)."""
        kwargs = self._request_kwargs(messages, system, max_tokens)
        try:
            with self._client.messages.stream(**kwargs) as stream:  # Opens the HTTP stream
                yield from stream.text_stream  # Each item is a small piece of text
        except anthropic.APIError as error:
            raise _map_error(error) from error
