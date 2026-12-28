"""Hugging Face Inference Providers adapter (alternative provider): settings -> ``ChatEndpoint``.

The Inference Providers router exposes an OpenAI-compatible chat-completions API, so it shares the
transport in ``chat_completions.py``. Select it with ``AI_PROVIDER=huggingface``.
"""

from __future__ import annotations

from typing import Final

from app.core.errors import ConfigurationError
from app.core.settings import Settings
from app.infrastructure.ai.chat_completions import ChatEndpoint

PROVIDER_NAME: Final = "huggingface"


def huggingface_endpoint(settings: Settings) -> ChatEndpoint:
    if settings.huggingface_api_key is None or settings.huggingface_model is None:
        msg = "Set HUGGINGFACE_API_KEY and HUGGINGFACE_MODEL in .env to use Hugging Face"
        raise ConfigurationError(msg)
    return ChatEndpoint(
        provider=PROVIDER_NAME,
        base_url=str(settings.huggingface_base_url),
        api_key=settings.huggingface_api_key.get_secret_value(),
        model=settings.huggingface_model,
    )
