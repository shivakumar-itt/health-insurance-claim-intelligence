"""Robots exclusion rules (RFC 9309): the most specific rule wins, and "Allow" wins a tie.

The standard library's parser uses the first matching rule instead, so a file that starts with
"Allow: /" would switch off every rule below it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Final

ANY_CLIENT: Final = "*"
END_MARK: Final = "$"


@dataclass(slots=True)
class _Group:
    clients: list[str] = field(default_factory=list)
    rules: list[tuple[str, bool]] = field(default_factory=list)  # path pattern, allowed


def is_allowed(robots_text: str, client: str, path: str) -> bool:
    groups = _groups(robots_text)
    name = client.split("/", maxsplit=1)[0].lower()
    own = [group for group in groups if name in group.clients]
    chosen = own or [group for group in groups if ANY_CLIENT in group.clients]
    matching = [
        (len(pattern), allowed)
        for group in chosen
        for pattern, allowed in group.rules
        if _matches(pattern, path)
    ]
    return max(matching)[1] if matching else True


def _groups(text: str) -> list[_Group]:
    groups: list[_Group] = []
    for raw in text.splitlines():
        key, separator, value = raw.split("#", 1)[0].partition(":")
        if not separator:
            continue
        name, content = key.strip().lower(), value.strip()
        if name == "user-agent":
            if not groups or groups[-1].rules:
                groups.append(_Group())
            groups[-1].clients.append(content.lower())
        elif name in ("allow", "disallow") and groups and content:
            groups[-1].rules.append((content, name == "allow"))
    return groups


def _matches(pattern: str, path: str) -> bool:
    ends = pattern.endswith(END_MARK)
    body = pattern.removesuffix(END_MARK)
    expression = ".*".join(re.escape(part) for part in body.split(ANY_CLIENT))
    return re.match(expression + (END_MARK if ends else ""), path) is not None
