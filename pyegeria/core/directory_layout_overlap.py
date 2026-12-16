# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Whether one name can match two name patterns of a directory layout, and whether one pattern takes every name of another.

Egeria checks a folder against one path segment only, so a layout whose sibling patterns can take the same name needs to
know it. The regexes are those of directory_layout_regex.py (both engines read them alike), so the question has an
answer: the two are turned into one expression and its derivatives (the expression left after each character) are
searched for one that accepts the empty string. A lookahead tests the rest of the name, so it is an intersection with
what follows it.

When the search would be too large, or a lookahead is inside a long repeat, the answer is the careful one: they may share
a name, and neither covers the other.
"""
from __future__ import annotations

from functools import lru_cache
from re import _constants as sc, _parser as sre_parse
from typing import Optional

from pyegeria.core.directory_layout import compile_name_pattern

#: Expressions looked at before giving up, and the longest counted repeat that is written out.
MAX_STATES, MAX_COUNT = 4000, 64
_TOP = 0x110000
_NOTHING, _END = ("or", frozenset()), ("end",)
_ANYTHING = ("not", _NOTHING)


class _TooLarge(Exception):
    """The search was given up."""


# ── expressions: ("set", characters), ("end",), ("cat", a, b), ("star", a), ("or", {…}), ("and", {…}), ("not", a) ────────
def _or(parts) -> tuple:
    flat = frozenset(x for p in parts for x in (p[1] if p[0] == "or" else (p,)))
    return _ANYTHING if _ANYTHING in flat else next(iter(flat)) if len(flat) == 1 else ("or", flat)


def _and(parts) -> tuple:
    flat = frozenset(x for p in parts for x in (p[1] if p[0] == "and" else (p,))) - {_ANYTHING}
    if _NOTHING in flat:
        return _NOTHING
    return _ANYTHING if not flat else next(iter(flat)) if len(flat) == 1 else ("and", flat)


def _not(a: tuple) -> tuple:
    return a[1] if a[0] == "not" else ("not", a)


def _cat(a: tuple, b: tuple) -> tuple:
    if a == _NOTHING or b == _NOTHING:
        return _NOTHING
    if a == _END:
        return b
    if b == _END:
        return a
    return ("cat", a[1], _cat(a[2], b)) if a[0] == "cat" else ("cat", a, b)


@lru_cache(maxsize=None)
def _accepts_end(e: tuple) -> bool:
    op = e[0]
    if op == "cat":
        return _accepts_end(e[1]) and _accepts_end(e[2])
    if op == "or":
        return any(map(_accepts_end, e[1]))
    if op == "and":
        return all(map(_accepts_end, e[1]))
    return not _accepts_end(e[1]) if op == "not" else op in ("end", "star")


@lru_cache(maxsize=None)
def _after(e: tuple, ch: int) -> tuple:
    """What must follow once `ch` was read."""
    op = e[0]
    if op == "set":
        return _END if ch in e[1] else _NOTHING
    if op == "end":
        return _NOTHING
    if op == "cat":
        first = _cat(_after(e[1], ch), e[2])
        return _or([first, _after(e[2], ch)]) if _accepts_end(e[1]) else first
    if op == "star":
        return _cat(_after(e[1], ch), e)
    if op == "not":
        return _not(_after(e[1], ch))
    return (_or if op == "or" else _and)([_after(x, ch) for x in e[1]])


# ── from a parsed regex ──────────────────────────────────────────────────────────────────────────────────────────
def _ranges(op, av) -> tuple:
    """(the character ranges an item names, True when it is every other character)."""
    if op == sc.ANY:
        return [(10, 10)], True
    if op in (sc.LITERAL, sc.NOT_LITERAL):
        return [(av, av)], op == sc.NOT_LITERAL
    out, negated = [], False
    for in_op, in_av in av:
        if in_op == sc.NEGATE:
            negated = True
        elif in_op == sc.LITERAL:
            out.append((in_av, in_av))
        elif in_op == sc.RANGE:
            out.append(in_av)
        elif in_av == sc.CATEGORY_DIGIT:
            out.append((48, 57))
        else:                                             # \D, the only other one a shared regex may use
            out += [(0, 47), (58, _TOP - 1)]
    return out, negated


def _items(items):
    for op, av in items:
        yield op, av
        subs = [av[2]] if op in (sc.MAX_REPEAT, sc.MIN_REPEAT) else [av[3]] if op == sc.SUBPATTERN else \
            av[1] if op == sc.BRANCH else [av[1]] if op in (sc.ASSERT, sc.ASSERT_NOT) else []
        for sub in subs:
            yield from _items(sub)


_CHARACTERS = (sc.LITERAL, sc.NOT_LITERAL, sc.ANY, sc.IN)


def _alphabet(parsed: list) -> list:
    """One character for each group of characters the regexes never tell apart. A name holds no ``/`` and no NUL."""
    edges = {1, 47, 48}
    for p in parsed:
        for op, av in _items(p):
            if op in _CHARACTERS:
                edges |= {x for lo, hi in _ranges(op, av)[0] for x in (lo, hi + 1)}
    return sorted(edges - {0, 47, _TOP})


def _build(items, rest: tuple, alphabet: list) -> tuple:
    """`items`, then `rest`: what follows is passed in, because a lookahead tests it."""
    for op, av in reversed(list(items)):
        if op in _CHARACTERS:
            ranges, negated = _ranges(op, av)
            found = frozenset(c for c in alphabet if any(lo <= c <= hi for lo, hi in ranges) != negated)
            rest = _cat(("set", found), rest) if found else _NOTHING
        elif op == sc.SUBPATTERN:
            rest = _build(av[3], rest, alphabet)
        elif op == sc.BRANCH:
            rest = _or([_build(b, rest, alphabet) for b in av[1]])
        elif op == sc.ASSERT:
            rest = _and([_build(av[1], _ANYTHING, alphabet), rest])
        elif op == sc.ASSERT_NOT:
            rest = _and([_not(_build(av[1], _ANYTHING, alphabet)), rest])
        elif op == sc.FAILURE:
            rest = _NOTHING
        elif op in (sc.MAX_REPEAT, sc.MIN_REPEAT):
            rest = _repeat(av, rest, alphabet)
        else:
            raise _TooLarge(str(op))
    return rest


def _repeat(av, rest: tuple, alphabet: list) -> tuple:
    low, high, sub = av
    endless = high == sc.MAXREPEAT
    if low > MAX_COUNT or (not endless and high > MAX_COUNT) \
            or (endless and any(op in (sc.ASSERT, sc.ASSERT_NOT) for op, _ in _items(sub))):
        raise _TooLarge("repeat")
    if endless:
        rest = _cat(("star", _build(sub, _END, alphabet)), rest)
    else:
        after = rest
        for _ in range(high - low):
            rest = _or([after, _build(sub, rest, alphabet)])
    for _ in range(low):
        rest = _build(sub, rest, alphabet)
    return rest


def find_name(first: str, second: str, matching_second: bool = True) -> Optional[str]:
    """The shortest name that matches the name pattern `first`, and `second` too (or, with False, not `second`). None
    when there is none. Raises _TooLarge when that was not settled."""
    parsed = [sre_parse.parse(compile_name_pattern(p, "find_name").pattern) for p in (first, second)]
    alphabet = _alphabet(parsed)
    one, other = (_build(p, _END, alphabet) for p in parsed)
    start = _and([one, other if matching_second else _not(other)])
    seen, todo = set(), [(start, "")]                     # no name is empty, so coming back to `start` counts as found
    for state, name in todo:                              # `todo` grows as states are found
        if _accepts_end(state) and name:
            return name
        for ch in alphabet:
            following = _after(state, ch)
            if following != _NOTHING and following not in seen:
                if len(seen) >= MAX_STATES:
                    raise _TooLarge("states")
                seen.add(following)
                todo.append((following, name + chr(ch)))
    return None


@lru_cache(maxsize=4096)
def _none_found(first: str, second: str, matching_second: bool) -> bool:
    try:
        return find_name(first, second, matching_second) is None
    except (_TooLarge, RecursionError):
        return False
    finally:
        _accepts_end.cache_clear()
        _after.cache_clear()


def may_share_a_name(first: str, second: str) -> bool:
    """False only when no name matches both name patterns."""
    return not _none_found(first, second, True)


def surely_covers(wide: str, narrow: str) -> bool:
    """True only when every name that matches `narrow` matches `wide`."""
    return wide == narrow or _none_found(narrow, wide, False)
