"""Groq adapter (alternative provider with a free plan): settings -> ``ChatEndpoint``.

Groq exposes an OpenAI-compatible chat-completions API, so it shares the transport in
``chat_completions.py``. Select it with ``AI_PROVIDER=groq``.
"""

from __future__ import annotations

from typing import Final

from app.core.errors import ConfigurationError
from app.core.settings import Settings
from app.infrastructure.ai.chat_completions import ChatEndpoint

PROVIDER_NAME: Final = "groq"


def groq_endpoint(settings: Settings) -> ChatEndpoint:
    if settings.groq_api_key is None or settings.groq_model is None:
        msg = "Set GROQ_API_KEY and GROQ_MODEL in .env to use Groq"
        raise ConfigurationError(msg)
    extra_body: dict[str, object] = {}
    if settings.groq_reasoning_effort is not None:
        extra_body["reasoning_effort"] = settings.groq_reasoning_effort
    return ChatEndpoint(
        provider=PROVIDER_NAME,
        base_url=str(settings.groq_base_url),
        api_key=settings.groq_api_key.get_secret_value(),
        model=settings.groq_model,
        extra_body=extra_body,
    )
