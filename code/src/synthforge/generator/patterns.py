"""Make random strings that match a regex pattern, e.g. ^[A-Z]{3}-[0-9]{4}$ -> "RRG-7851".

The pattern is parsed with Python's own regex parser and walked piece by piece: literal
characters are copied, character classes ([A-Z], \\d) pick a random member, repeats pick a
count, alternatives (a|b) pick a branch. Open-ended repeats (*, +) get a few extra
characters at most. Every result is checked with re.fullmatch before it is used.
"""
from __future__ import annotations

import random
import re
import string

try:                                    # Python 3.11+
    from re import _constants as _c
    from re import _parser as _p
except ImportError:                     # Python 3.10
    import sre_constants as _c
    import sre_parse as _p

_OPEN_REPEAT_EXTRA = 8                  # an open-ended repeat adds at most this many characters
_CATEGORIES = {
    _c.CATEGORY_DIGIT: string.digits,
    _c.CATEGORY_WORD: string.ascii_letters + string.digits + "_",
    _c.CATEGORY_SPACE: " ",
    _c.CATEGORY_NOT_DIGIT: string.ascii_letters,
    _c.CATEGORY_NOT_WORD: "-.",
    _c.CATEGORY_NOT_SPACE: string.ascii_letters + string.digits,
}
_PRINTABLE = string.ascii_letters + string.digits + " .-_'"


class PatternError(ValueError):
    """No string matching the pattern could be made."""


def from_pattern(pattern: str, rng: random.Random, min_length: int | None = None,
                 max_length: int | None = None, attempts: int = 200) -> str:
    """A random string that fully matches the pattern and fits the length limits."""
    parsed = _p.parse(pattern)
    regex = re.compile(pattern)
    for _ in range(attempts):
        text = "".join(_walk(parsed, rng))
        if regex.fullmatch(text) and (min_length or 0) <= len(text) <= (max_length or len(text)):
            return text
    raise PatternError(f"could not make a string matching {pattern!r} with length {min_length}..{max_length}")


def fixed_prefix_digits(pattern: str) -> tuple[str, int] | None:
    """('SUP-', 3) for ^SUP-[0-9]{3}$: a key pattern that can simply be numbered SUP-001, SUP-002, ..."""
    match = re.fullmatch(r"\^?([A-Za-z0-9_\-]*)(?:\[0-9\]|\\d)\{(\d+)\}\$?", pattern)
    return (match.group(1), int(match.group(2))) if match else None


def _walk(parsed, rng: random.Random) -> list[str]:
    out: list[str] = []
    for op, arg in parsed:
        if op == _c.LITERAL:
            out.append(chr(arg))
        elif op == _c.NOT_LITERAL:
            out.append(rng.choice([c for c in _PRINTABLE if ord(c) != arg]))
        elif op == _c.ANY:
            out.append(rng.choice(string.ascii_letters + string.digits))
        elif op == _c.IN:
            out.append(_pick_in(arg, rng))
        elif op in (_c.MAX_REPEAT, _c.MIN_REPEAT):
            low, high, sub = arg
            high = low + _OPEN_REPEAT_EXTRA if high == _c.MAXREPEAT else high
            for _ in range(rng.randint(low, high)):
                out += _walk(sub, rng)
        elif op == _c.SUBPATTERN:
            out += _walk(arg[-1], rng)
        elif op == _c.BRANCH:
            out += _walk(rng.choice(arg[1]), rng)
        elif op == _c.CATEGORY:
            out.append(rng.choice(_CATEGORIES.get(arg, string.ascii_letters)))
        # AT (anchors such as ^ and $) and other zero-width items add nothing
    return out


def _pick_in(items, rng: random.Random) -> str:
    """One character from a class such as [A-Za-z .'-] or [^0-9]."""
    negate = any(op == _c.NEGATE for op, _ in items)
    members: set[str] = set()
    for op, arg in items:
        if op == _c.LITERAL:
            members.add(chr(arg))
        elif op == _c.RANGE:
            members.update(chr(c) for c in range(arg[0], arg[1] + 1))
        elif op == _c.CATEGORY:
            members.update(_CATEGORIES.get(arg, ""))
    if negate:
        members = set(_PRINTABLE) - members
    # letters and digits first, so names look like names rather than punctuation
    preferred = sorted(c for c in members if c.isalnum()) or sorted(members)
    pool = preferred if rng.random() < 0.85 else sorted(members)
    return rng.choice(pool)
