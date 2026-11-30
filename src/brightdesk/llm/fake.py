"""A fake LLM for fast, free, deterministic tests.

Use a *script* (a queue of canned responses) or a *responder* function that computes a reply
from the conversation. Every call is recorded in ``calls`` so tests can assert on what was sent.
"""

from __future__ import annotations

import re  # Used to split text into words for fake streaming
from collections import deque  # A queue with fast pops from the left
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field  # Lightweight record type for logged calls

from pydantic import BaseModel

from .tokens import estimate_tokens
from .types import LLMResponse, Message, ToolSpec, Usage

# A responder receives (messages, system prompt) and returns text or a full LLMResponse.
Responder = Callable[[list[Message], str | None], "str | LLMResponse"]


@dataclass
class FakeCall:
    """One recorded call to the fake, for assertions in tests."""

    messages: list[Message]
    system: str | None
    max_tokens: int
    tools: list[ToolSpec] = field(default_factory=list)
    output_schema: type[BaseModel] | None = None


class FakeLLM:
    """Implements the LLMClient protocol without any network calls."""

    def __init__(
        self,
        script: Iterable[str | LLMResponse] = (),
        *,
        responder: Responder | None = None,
        model: str = "fake-model",
    ) -> None:
        self.model = model  # Satisfies the LLMClient protocol
        self._script: deque[str | LLMResponse] = deque(script)  # Canned replies, used in order
        self._responder = responder  # Fallback when the script is empty
        self.calls: list[FakeCall] = []  # Everything we were asked, in order

    def _next_response(self, messages: list[Message], system: str | None) -> LLMResponse:
        """Pick the next reply: scripted first, then the responder."""
        if self._script:  # Scripted replies take priority
            item = self._script.popleft()
        elif self._responder is not None:  # Otherwise compute a reply
            item = self._responder(messages, system)
        else:  # Nothing left: fail loudly so the test author notices
            raise AssertionError("FakeLLM has no scripted responses left and no responder")
        if isinstance(item, LLMResponse):  # Already a full response object
            return item
        # Wrap plain text in a response with rough token usage, like a real provider would.
        prompt_text = (system or "") + "".join(m.content for m in messages)
        return LLMResponse(
            text=item,
            model=self.model,
            usage=Usage(
                input_tokens=estimate_tokens(prompt_text), output_tokens=estimate_tokens(item)
            ),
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
        """Record the call, then return the next fake response."""
        history = list(messages)  # Copy so later mutations by the caller don't change our log
        self.calls.append(FakeCall(history, system, max_tokens, list(tools or []), output_schema))
        response = self._next_response(history, system)
        validate = response.stop_reason not in ("refusal", "max_tokens")  # Real adapters skip these
        if output_schema is not None and response.parsed is None and validate:
            # Mimic native structured output: validate the scripted JSON into the schema.
            # A ValidationError here means your test scripted invalid JSON — that's useful too.
            parsed = output_schema.model_validate_json(response.text)
            response = response.model_copy(update={"parsed": parsed})
        return response

    def stream(
        self,
        messages: Sequence[Message],
        *,
        system: str | None = None,
        max_tokens: int = 1024,
    ) -> Iterator[str]:
        """Yield the next response word by word (whitespace kept) to imitate streaming."""
        response = self.complete(messages, system=system, max_tokens=max_tokens)
        for piece in re.split(r"(\s+)", response.text):  # Keep separators so text re-joins exactly
            if piece:  # Skip empty strings produced by re.split
                yield piece
