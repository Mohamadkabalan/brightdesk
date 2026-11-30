"""Provider-neutral data types for talking to LLMs.

Every adapter (Anthropic, OpenAI, local, fake) converts to and from these types, so the rest of
the application never depends on one vendor's SDK.
"""

from __future__ import annotations  # Allow type hints that refer to classes defined later

from typing import Any, Literal  # Any = "any type"; Literal = fixed set of allowed values

from pydantic import BaseModel, Field  # Pydantic models validate data and serialize to JSON

Role = Literal["user", "assistant"]  # The two conversation roles (system is passed separately)

# A normalized reason for why the model stopped generating.
StopReason = Literal["end_turn", "tool_use", "max_tokens", "refusal", "other"]


class ToolCall(BaseModel):
    """The model asking us to run a tool."""

    id: str  # Provider-generated ID; we must echo it back in the matching ToolResult
    name: str  # Which tool to run
    arguments: dict[str, Any] = Field(default_factory=dict)  # Parsed JSON arguments


class ToolResult(BaseModel):
    """Our answer to a ToolCall, sent back to the model."""

    call_id: str  # Must equal the ToolCall.id it answers
    content: str  # Tool output as text (JSON is fine)
    is_error: bool = False  # True tells the model the tool failed, so it can recover


class Message(BaseModel):
    """One turn in a conversation."""

    role: Role
    content: str = ""  # Plain text of the turn (may be empty for tool-only turns)
    tool_calls: list[ToolCall] = Field(default_factory=list)  # Only on assistant turns
    tool_results: list[ToolResult] = Field(default_factory=list)  # Only on user turns

    @classmethod
    def user(cls, text: str) -> Message:
        """Shortcut: ``Message.user("hi")`` instead of ``Message(role="user", content="hi")``."""
        return cls(role="user", content=text)

    @classmethod
    def assistant(cls, text: str) -> Message:
        """Shortcut for an assistant turn containing only text."""
        return cls(role="assistant", content=text)


class ToolSpec(BaseModel):
    """A tool definition the model can choose to call."""

    name: str  # Short identifier, e.g. "get_order_status"
    description: str  # Tells the model WHEN and HOW to use the tool — write it carefully
    input_schema: dict[str, Any]  # JSON Schema describing the arguments


class Usage(BaseModel):
    """Token counts reported by the provider for one or more calls."""

    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        """Input plus output tokens."""
        return self.input_tokens + self.output_tokens

    def __add__(self, other: Usage) -> Usage:
        """Allow ``total = total + response.usage`` to accumulate usage across calls."""
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
        )


class LLMResponse(BaseModel):
    """A normalized model response."""

    text: str = ""  # All text blocks joined together
    tool_calls: list[ToolCall] = Field(default_factory=list)  # Tools the model wants to run
    stop_reason: StopReason = "end_turn"  # Why generation stopped
    usage: Usage = Field(default_factory=Usage)  # Tokens used by this call
    model: str = ""  # The model that produced the response
    parsed: Any = None  # A validated Pydantic object when ``output_schema`` was requested
    latency_ms: float = 0.0  # Wall-clock time of the request, measured by the adapter
