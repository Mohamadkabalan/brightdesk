"""Adapters for OpenAI-style APIs.

- ``OpenAILLM`` uses OpenAI's Responses API (``openai`` SDK 3.x), OpenAI's recommended API.
- ``OpenAICompatibleLLM`` uses the Chat Completions format, the de-facto standard spoken by
  local and self-hosted servers (Ollama, vLLM, LM Studio, SGLang, ...).
"""

from __future__ import annotations

import json  # Tool arguments travel as JSON strings in OpenAI-style APIs
import time
from collections.abc import Iterator, Sequence
from typing import Any

import openai  # Official SDK: pip install "openai>=3,<4"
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


def _map_error(error: openai.APIError) -> LLMError:
    """Translate OpenAI SDK exceptions into our neutral error types."""
    if isinstance(error, openai.APITimeoutError):
        return LLMTimeoutError(str(error))
    if isinstance(error, openai.APIConnectionError):
        return LLMServerError(f"Connection problem: {error}")
    if isinstance(error, openai.RateLimitError):
        return LLMRateLimitError(str(error))
    if isinstance(error, (openai.AuthenticationError, openai.PermissionDeniedError)):
        return LLMAuthError(str(error))
    if isinstance(error, openai.APIStatusError) and error.status_code >= 500:
        return LLMServerError(str(error))
    if isinstance(error, openai.APIStatusError):
        return LLMBadRequestError(str(error))
    return LLMError(str(error))


# ---------------------------------------------------------------------------------------------
# OpenAI Responses API
# ---------------------------------------------------------------------------------------------


def to_responses_input(messages: Sequence[Message]) -> list[dict[str, Any]]:
    """Convert our messages into Responses API input items."""
    items: list[dict[str, Any]] = []
    for message in messages:
        if message.role == "user":
            for result in message.tool_results:  # Tool outputs are their own item type
                output = f"ERROR: {result.content}" if result.is_error else result.content
                items.append(
                    {"type": "function_call_output", "call_id": result.call_id, "output": output}
                )
            if message.content:
                items.append({"role": "user", "content": message.content})
        else:
            if message.content:
                items.append({"role": "assistant", "content": message.content})
            for call in message.tool_calls:  # Replay the model's earlier tool requests
                items.append(
                    {
                        "type": "function_call",
                        "call_id": call.id,
                        "name": call.name,
                        "arguments": json.dumps(call.arguments),  # Arguments are a JSON string
                    }
                )
    return items


class OpenAILLM:
    """LLMClient implementation backed by OpenAI's Responses API."""

    def __init__(
        self,
        model: str,
        *,
        api_key: str | None = None,  # None -> the SDK reads OPENAI_API_KEY
        timeout: float = 60.0,
        max_retries: int = 2,
        store: bool = False,  # Don't keep responses on OpenAI's side unless you need to
        client: openai.OpenAI | None = None,
    ) -> None:
        self.model = model
        self.store = store
        self._client = client or openai.OpenAI(
            api_key=api_key, timeout=timeout, max_retries=max_retries
        )

    def _request_kwargs(
        self,
        messages: Sequence[Message],
        system: str | None,
        max_tokens: int,
        tools: Sequence[ToolSpec] | None = None,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "input": to_responses_input(messages),
            "max_output_tokens": max_tokens,
            "store": self.store,
        }
        if system:
            kwargs["instructions"] = system  # The Responses API name for the system prompt
        if tools:
            kwargs["tools"] = [
                {
                    "type": "function",
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.input_schema,
                }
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
        kwargs = self._request_kwargs(messages, system, max_tokens, tools)
        if output_schema is not None:
            # Structured outputs: ask for JSON that follows a strict version of our schema
            # (every field required, no extra keys). pydantic_function_tool() is the SDK's public
            # helper that builds that strict schema. We validate the reply ourselves AFTER
            # checking the status, so a truncated or refused reply gives parsed=None — the same
            # contract as AnthropicLLM.
            strict_schema = openai.pydantic_function_tool(output_schema)["function"]["parameters"]
            kwargs["text"] = {
                "format": {
                    "type": "json_schema",
                    "name": output_schema.__name__,
                    "strict": True,
                    "schema": strict_schema,
                }
            }
        start = time.perf_counter()
        try:
            raw = self._client.responses.create(**kwargs)
        except openai.APIError as error:
            raise _map_error(error) from error
        latency_ms = (time.perf_counter() - start) * 1000

        tool_calls = [
            ToolCall(id=item.call_id, name=item.name, arguments=json.loads(item.arguments or "{}"))
            for item in raw.output
            if item.type == "function_call"
        ]
        refused = any(
            part.type == "refusal"
            for item in raw.output
            if item.type == "message"
            for part in item.content
        )
        stop: StopReason = "end_turn"
        if tool_calls:
            stop = "tool_use"
        elif refused:
            stop = "refusal"
        elif raw.status == "incomplete":
            reason = raw.incomplete_details.reason if raw.incomplete_details else None
            stop = "max_tokens" if reason == "max_output_tokens" else "other"
        usage = Usage()
        if raw.usage is not None:
            usage = Usage(
                input_tokens=raw.usage.input_tokens, output_tokens=raw.usage.output_tokens
            )
        parsed = None
        if output_schema is not None and stop == "end_turn":  # Only complete replies can be valid
            try:
                parsed = output_schema.model_validate_json(raw.output_text)
            except ValidationError:
                parsed = None  # Caller checks for None, exactly as with AnthropicLLM
        return LLMResponse(
            text=raw.output_text,  # SDK helper that joins all output text
            tool_calls=tool_calls,
            stop_reason=stop,
            usage=usage,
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
        kwargs = self._request_kwargs(messages, system, max_tokens)
        try:
            for event in self._client.responses.create(stream=True, **kwargs):
                if event.type == "response.output_text.delta":  # Only text deltas matter here
                    yield event.delta
        except openai.APIError as error:
            raise _map_error(error) from error


# ---------------------------------------------------------------------------------------------
# OpenAI-compatible servers (Chat Completions format) — Ollama, vLLM, LM Studio, ...
# ---------------------------------------------------------------------------------------------

_FINISH_REASONS: dict[str, StopReason] = {
    "stop": "end_turn",
    "tool_calls": "tool_use",
    "length": "max_tokens",
    "content_filter": "refusal",
}


def to_chat_messages(messages: Sequence[Message], system: str | None) -> list[dict[str, Any]]:
    """Convert our messages to Chat Completions format (system prompt is the first message)."""
    out: list[dict[str, Any]] = []
    if system:
        out.append({"role": "system", "content": system})
    for message in messages:
        if message.role == "user":
            for result in message.tool_results:  # Each tool result is a "tool" role message
                content = f"ERROR: {result.content}" if result.is_error else result.content
                out.append({"role": "tool", "tool_call_id": result.call_id, "content": content})
            if message.content:
                out.append({"role": "user", "content": message.content})
        else:
            entry: dict[str, Any] = {"role": "assistant", "content": message.content or None}
            if message.tool_calls:
                entry["tool_calls"] = [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
                    }
                    for call in message.tool_calls
                ]
            out.append(entry)
    return out


class OpenAICompatibleLLM:
    """LLMClient for any server exposing an OpenAI-compatible /v1/chat/completions endpoint."""

    def __init__(
        self,
        model: str,
        *,
        base_url: str = "http://localhost:11434/v1",  # Ollama's default address
        api_key: str = "not-needed",  # Local servers usually ignore the key, but the SDK wants one
        timeout: float = 120.0,  # Local models on a laptop can be slow
        max_retries: int = 1,
        client: openai.OpenAI | None = None,
    ) -> None:
        self.model = model
        self._client = client or openai.OpenAI(
            base_url=base_url, api_key=api_key, timeout=timeout, max_retries=max_retries
        )

    def complete(
        self,
        messages: Sequence[Message],
        *,
        system: str | None = None,
        max_tokens: int = 1024,
        tools: Sequence[ToolSpec] | None = None,
        output_schema: type[BaseModel] | None = None,
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": to_chat_messages(messages, system),
            "max_tokens": max_tokens,  # The parameter name most compatible servers understand
        }
        if tools:
            kwargs["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.input_schema,
                    },
                }
                for t in tools
            ]
        if output_schema is not None:  # JSON-schema-constrained output (supported by most servers)
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": output_schema.__name__,
                    "schema": output_schema.model_json_schema(),
                },
            }
        start = time.perf_counter()
        try:
            raw = self._client.chat.completions.create(**kwargs)
        except openai.APIError as error:
            raise _map_error(error) from error
        latency_ms = (time.perf_counter() - start) * 1000

        choice = raw.choices[0]  # We only ever ask for one choice
        text = choice.message.content or ""
        tool_calls = [
            ToolCall(
                id=call.id,
                name=call.function.name,
                arguments=json.loads(call.function.arguments or "{}"),
            )
            for call in (choice.message.tool_calls or [])
        ]
        parsed = None
        if output_schema is not None:
            try:
                parsed = output_schema.model_validate_json(text)
            except ValidationError:
                parsed = None
        usage = Usage()
        if raw.usage is not None:
            usage = Usage(
                input_tokens=raw.usage.prompt_tokens, output_tokens=raw.usage.completion_tokens
            )
        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            stop_reason=_FINISH_REASONS.get(choice.finish_reason or "", "other"),
            usage=usage,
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
        try:
            chunks = self._client.chat.completions.create(
                model=self.model,
                messages=to_chat_messages(messages, system),
                max_tokens=max_tokens,
                stream=True,
            )
            for chunk in chunks:
                if chunk.choices and chunk.choices[0].delta.content:  # Skip empty keep-alives
                    yield chunk.choices[0].delta.content
        except openai.APIError as error:
            raise _map_error(error) from error
