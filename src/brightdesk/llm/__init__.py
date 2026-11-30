"""Provider-neutral LLM access. Import from here:``from brightdesk.llm import Message, FakeLLM``."""

from .base import (
    LLMAuthError,
    LLMBadRequestError,
    LLMClient,
    LLMError,
    LLMRateLimitError,
    LLMServerError,
    LLMTimeoutError,
    ask,
)
from .factory import make_llm
from .fake import FakeCall, FakeLLM
from .pricing import EXAMPLE_PRICES, ModelPrice, estimate_cost
from .tokens import estimate_tokens
from .types import LLMResponse, Message, StopReason, ToolCall, ToolResult, ToolSpec, Usage

__all__ = [
    "EXAMPLE_PRICES",
    "FakeCall",
    "FakeLLM",
    "LLMAuthError",
    "LLMBadRequestError",
    "LLMClient",
    "LLMError",
    "LLMRateLimitError",
    "LLMResponse",
    "LLMServerError",
    "LLMTimeoutError",
    "Message",
    "ModelPrice",
    "StopReason",
    "ToolCall",
    "ToolResult",
    "ToolSpec",
    "Usage",
    "ask",
    "estimate_cost",
    "estimate_tokens",
    "make_llm",
]
