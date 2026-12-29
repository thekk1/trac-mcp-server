"""Find a whole term in a text: names, versions and the distance between them.

``-``, ``_`` and white space between the words of a name are the same and
case does not matter: "web app" finds "Web-App" and "web_app". A version
in the term ("web app 1.2.2") may stand apart from the name, as in "The
file web-app.jar ... contains V 1.2.2", but at most ``NEAR_CHARS``
characters away. The passages returned let the reader judge whether the
two belong together.
"""

from __future__ import annotations

import re
import unicodedata

SEPARATORS = re.compile(r"[\s_-]+")
VERSION = re.compile(r"[vV]?(\d+(?:\.\d+)+)")
NEAR_CHARS = 500
CONTEXT_CHARS = 120
MAX_PASSAGES = 2


def term_words(term: str) -> list[str]:
    """The words of a term, without quotes and separators."""
    bare = re.sub(r"[\"'„“”‚‘’]", " ", term)
    return [w for w in SEPARATORS.split(bare) if w]


def term_parts(term: str) -> list[str]:
    """The name as one part and each version as one: "web app 1.2" is
    ``["web app", "1.2"]``."""
    names: list[str] = []
    versions: list[str] = []
    for word in term_words(term):
        version = VERSION.fullmatch(word)
        if version:
            versions.append(version[1])
        else:
            names.append(word)
    return ([" ".join(names)] if names else []) + versions


def _part_regex(part: str) -> re.Pattern[str]:
    if VERSION.fullmatch(part):
        return re.compile(
            r"(?<![\d.])" + re.escape(part) + r"(?!\d|\.\d)"
        )
    words = r"[\s_-]+".join(
        re.escape(w)
        for w in SEPARATORS.split(unicodedata.normalize("NFC", part))
    )
    # An underscore separates words here, unlike in \w.
    return re.compile(
        r"(?<![^\W_])" + words + r"(?![^\W_])", re.IGNORECASE
    )


def passages(text: str, parts: list[str]) -> list[str]:
    """The shortest passages of ``text`` that hold every part within
    ``NEAR_CHARS`` characters, with some context; empty if there is none."""
    if not text or not parts:
        return []
    text = " ".join(unicodedata.normalize("NFC", text).split())
    hits = sorted(
        (m.start(), m.end(), i)
        for i, part in enumerate(parts)
        for m in _part_regex(part).finditer(text)
    )
    windows = []
    last: dict[int, tuple[int, int]] = {}
    for start, end, i in hits:
        last[i] = (start, end)
        if len(last) == len(parts):
            left = min(s for s, _ in last.values())
            right = max(e for _, e in last.values())
            if right - left <= NEAR_CHARS:
                windows.append((right - left, left, right))
    chosen: list[tuple[int, int]] = []
    for _, left, right in sorted(windows):
        if all(right < a or left > b for a, b in chosen):
            chosen.append((left, right))
            if len(chosen) == MAX_PASSAGES:
                break
    return [
        ("..." if a > CONTEXT_CHARS else "")
        + text[max(0, a - CONTEXT_CHARS) : b + CONTEXT_CHARS]
        + ("..." if b + CONTEXT_CHARS < len(text) else "")
        for a, b in sorted(chosen)
    ]
