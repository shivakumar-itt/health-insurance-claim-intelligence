"""Checks that an answer of the language model has the expected form."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.core.errors import InvalidModelOutputError

OutputT = TypeVar("OutputT", bound=BaseModel)


def validated_output(form: type[OutputT], output: Mapping[str, object], name: str) -> OutputT:
    """``output`` as ``form``. ``name`` says in the error what the model was asked for."""
    try:
        return form.model_validate(output)
    except ValidationError as exc:
        msg = f"The language model's {name} was not in the expected form"
        raise InvalidModelOutputError(msg) from exc
