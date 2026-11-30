"""Build the right LLMClient from settings — the only place that knows about every provider."""

from __future__ import annotations

from ..config import Settings, get_settings
from .base import LLMClient
from .fake import FakeLLM


def make_llm(settings: Settings | None = None) -> LLMClient:
    """Return an LLMClient for ``settings.llm_provider``."""
    settings = settings or get_settings()  # Fall back to the global settings
    match settings.llm_provider:  # Structural pattern matching (Python 3.10+)
        case "anthropic":
            from .anthropic_client import AnthropicLLM  # Import lazily: only load what we use

            key = settings.anthropic_api_key
            return AnthropicLLM(
                model=settings.anthropic_model,
                api_key=key.get_secret_value() if key else None,  # Unwrap the SecretStr
                timeout=settings.llm_timeout_s,
                max_retries=settings.llm_max_retries,
            )
        case "openai":
            from .openai_client import OpenAILLM

            key = settings.openai_api_key
            return OpenAILLM(
                model=settings.openai_model,
                api_key=key.get_secret_value() if key else None,
                timeout=settings.llm_timeout_s,
                max_retries=settings.llm_max_retries,
            )
        case "local":
            from .openai_client import OpenAICompatibleLLM

            return OpenAICompatibleLLM(model=settings.local_model, base_url=settings.local_base_url)
        case "fake":
            return FakeLLM(responder=lambda messages, system: "This is a fake response.")
    raise ValueError(f"Unknown LLM provider: {settings.llm_provider!r}")
