"""The dense embedding model's own tokenizer, so that passages fit what the model can read."""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.core.errors import ExternalServiceError

if TYPE_CHECKING:
    from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer


def load_tokenizer(model: str, max_tokens: int) -> HuggingFaceTokenizer:
    from docling_core.transforms.chunker.tokenizer.huggingface import (  # noqa: PLC0415 - slow
        HuggingFaceTokenizer,
    )

    try:
        return HuggingFaceTokenizer.from_pretrained(model_name=model, max_tokens=max_tokens)
    except OSError as exc:  # download or cache failure
        msg = f"Tokenizer for '{model}' could not be loaded"
        raise ExternalServiceError(msg) from exc
