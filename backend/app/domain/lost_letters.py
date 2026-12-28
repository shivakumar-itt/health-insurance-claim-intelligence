"""Put back letters that some PDF files lose: "\ufffdoater" is "floater". Pure functions.

Such a file prints "fi", "fl" and "ff" as one sign and does not say which letters it stands for. A
word is mended only if exactly one choice gives a known word; otherwise it stays as it is.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from typing import Final

LOST: Final = "\ufffd"
JOINED_LETTERS: Final = ("fi", "fl", "ff", "ffi", "ffl")

_BROKEN_WORD = re.compile(rf"[A-Za-z]*{LOST}[A-Za-z]*")


def restore_lost_letters(text: str, known_words: Collection[str]) -> str:
    """``known_words`` are in lower case."""

    def mend(match: re.Match[str]) -> str:
        choices = [match[0].replace(LOST, letters) for letters in JOINED_LETTERS]
        known = [word for word in choices if word.lower() in known_words]
        return known[0] if len(known) == 1 else match[0]

    return _BROKEN_WORD.sub(mend, text)
