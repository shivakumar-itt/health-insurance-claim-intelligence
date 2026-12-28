"""Loads the prompt templates in ``prompts/*.md`` by name and fills them in.

Template format (one file per ``PromptName``)::

    # System
    ...instructions...
    # User
    ...task, with ${placeholders}...

Placeholders use ``string.Template`` syntax. Rendering needs exactly the template's placeholders:
a missing or unexpected variable is a programming error and fails loudly.

Untrusted text (documents, letters) is fenced in templates as ``<<<NAME ... NAME>>>``. The fence
markers are neutralised inside every value, so document text cannot close its own fence and pose
as instructions.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from string import Template
from types import MappingProxyType
from typing import Final

from app.core.errors import ConfigurationError
from app.domain.enums import PromptName

TEMPLATE_SUFFIX: Final = ".md"
SYSTEM_HEADING: Final = "# System"
USER_HEADING: Final = "# User"
FENCE_OPEN: Final = "<<<"
FENCE_CLOSE: Final = ">>>"
# Look-alike angle quotes (U+2039, U+203A), so the text stays readable for the model.
FENCE_REPLACEMENTS: Final = MappingProxyType({FENCE_OPEN: "\u2039" * 3, FENCE_CLOSE: "\u203a" * 3})

_SECTIONS = re.compile(
    rf"^{re.escape(SYSTEM_HEADING)}\s*$(?P<system>.*?)^{re.escape(USER_HEADING)}\s*$(?P<user>.*)\Z",
    re.MULTILINE | re.DOTALL,
)


@dataclass(frozen=True, slots=True)
class RenderedPrompt:
    """A filled-in template: what is sent to the language model."""

    name: PromptName
    system: str
    user: str


@dataclass(frozen=True, slots=True)
class PromptTemplate:
    name: PromptName
    system: str
    user: Template
    variables: frozenset[str]

    def render(self, values: Mapping[str, str]) -> RenderedPrompt:
        given = frozenset(values)
        if given != self.variables:
            missing = sorted(self.variables - given)
            unexpected = sorted(given - self.variables)
            msg = f"Prompt '{self.name}' needs {missing or 'nothing more'}; got extra {unexpected}"
            raise ConfigurationError(msg)
        safe_values = {key: _neutralise_fences(value) for key, value in values.items()}
        return RenderedPrompt(
            name=self.name, system=self.system, user=self.user.substitute(safe_values).strip()
        )


def _neutralise_fences(value: str) -> str:
    for marker, replacement in FENCE_REPLACEMENTS.items():
        value = value.replace(marker, replacement)
    return value


def parse_template(name: PromptName, text: str) -> PromptTemplate:
    match = _SECTIONS.match(text.strip())
    if match is None:
        msg = f"Prompt '{name}' must have a '{SYSTEM_HEADING}' section then a '{USER_HEADING}' one"
        raise ConfigurationError(msg)
    system, user = match["system"].strip(), match["user"].strip()
    if not system or not user:
        msg = f"Prompt '{name}' has an empty system or user section"
        raise ConfigurationError(msg)
    if "$" in system:
        msg = f"Prompt '{name}': placeholders belong in the user section only"
        raise ConfigurationError(msg)
    template = Template(user)
    if not template.is_valid():
        msg = f"Prompt '{name}' has an invalid placeholder (use ${{name}}, and $$ for a dollar)"
        raise ConfigurationError(msg)
    return PromptTemplate(
        name=name, system=system, user=template, variables=frozenset(template.get_identifiers())
    )


class PromptLoader:
    """Reads and validates every template once, at construction (fail fast at startup)."""

    def __init__(self, prompts_dir: Path) -> None:
        self._templates = MappingProxyType(
            {name: self._load(prompts_dir, name) for name in PromptName}
        )

    @staticmethod
    def _load(prompts_dir: Path, name: PromptName) -> PromptTemplate:
        path = prompts_dir / f"{name.value}{TEMPLATE_SUFFIX}"
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            msg = f"Prompt template '{path.name}' cannot be read from {prompts_dir}"
            raise ConfigurationError(msg) from exc
        return parse_template(name, text)

    def get(self, name: PromptName) -> PromptTemplate:
        return self._templates[name]

    def render(self, name: PromptName, values: Mapping[str, str]) -> RenderedPrompt:
        return self.get(name).render(values)
