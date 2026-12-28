"""OpenRouter adapter (main provider): settings -> ``ChatEndpoint``.

OpenRouter speaks the OpenAI-compatible chat-completions API. With
``OPENROUTER_DENY_DATA_COLLECTION=true`` requests are routed only to providers that do not store or
train on prompts (OpenRouter's ``provider.data_collection = "deny"`` routing option).
OpenRouter tries the models of ``OPENROUTER_FALLBACK_MODELS`` when the first one fails.
"""

from __future__ import annotations

from typing import Final

from app.core.errors import ConfigurationError
from app.core.settings import Settings
from app.infrastructure.ai.chat_completions import ChatEndpoint

PROVIDER_NAME: Final = "openrouter"
DATA_COLLECTION_DENY: Final = "deny"


def openrouter_endpoint(settings: Settings) -> ChatEndpoint:
    if settings.openrouter_api_key is None or settings.openrouter_model is None:
        msg = "Set OPENROUTER_API_KEY and OPENROUTER_MODEL in .env to use the language model"
        raise ConfigurationError(msg)
    extra_body: dict[str, object] = {}
    if settings.openrouter_deny_data_collection:
        extra_body["provider"] = {"data_collection": DATA_COLLECTION_DENY}
    return ChatEndpoint(
        provider=PROVIDER_NAME,
        base_url=str(settings.openrouter_base_url),
        api_key=settings.openrouter_api_key.get_secret_value(),
        model=settings.openrouter_model,
        extra_body=extra_body,
        fallback_models=tuple(settings.openrouter_fallback_models),
    )
