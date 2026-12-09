# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""The regular expressions a directory layout template may use.

A template variable ``{name:regex}`` is read by Egeria (Java) when it surveys a folder, and by Python when pyegeria
checks one. A regex is accepted only when it is in a subset both read the same way: literals, ``.``, character
classes and ranges, ``\\d`` and ``\\D``, quantifiers (greedy or lazy), groups without names or flags, alternation and
lookahead. Anything else is refused rather than guessed at.

Patterns are compiled with ``re.ASCII``, so ``\\d`` matches the ASCII digits only,
as in Java. One difference is left: ``.`` matches a carriage return or a Unicode line separator in Python and not in
Java; a file name holding one of those can be judged differently.

``re._parser`` and ``re._constants`` are private modules of the standard library (``sre_parse`` is deprecated), so
the tests of this module are run on every Python version pyegeria supports.
"""
from __future__ import annotations

import re
from re import _constants as sc, _parser as sre_parse
from typing import Optional

_QUANTIFIER = re.compile(r"\{\d+(,\d*)?\}")
_OCTAL = re.compile(r"0|[1-7][0-7]{2}")

_OK_OPS = {sc.LITERAL, sc.NOT_LITERAL, sc.ANY, sc.IN, sc.MAX_REPEAT, sc.MIN_REPEAT, sc.SUBPATTERN, sc.BRANCH,
           sc.ASSERT, sc.ASSERT_NOT, sc.FAILURE}   # FAILURE: an empty negative lookahead, (?!)
_OK_IN = {sc.LITERAL, sc.RANGE, sc.NEGATE, sc.CATEGORY}
_OK_CATEGORIES = {sc.CATEGORY_DIGIT, sc.CATEGORY_NOT_DIGIT}
_OP_WORDS = {"AT": "an anchor or word boundary (a variable is always matched whole)", "GROUPREF": "a back-reference",
             "GROUPREF_EXISTS": "a conditional group", "POSSESSIVE_REPEAT": "a possessive quantifier",
             "ATOMIC_GROUP": "an atomic group"}


def _escape_problem(rx: str, i: int, in_class: bool) -> Optional[str]:
    """What is wrong with the escape that starts at ``rx[i]`` (the backslash), if anything."""
    ch = rx[i + 1:i + 2]
    if ch == "v":
        return "\\v (Java reads it as any vertical space, Python as one character)"
    if ch in ("U", "N"):
        return f"a \\{ch} escape, which Java does not have"
    if ch == "b" and in_class:
        return "\\b inside a character class, which Java refuses"
    if in_class and ch.isdigit():                       # [\1], [\12]: Python reads a control character, Java refuses (probed, Java 27)
        return "a numeric escape inside a character class, which Java refuses"
    if _OCTAL.match(rx, i + 1):
        return "an octal escape, which Java and Python read differently"
    return None


def _raw_problem(rx: str) -> Optional[str]:
    """What the parsed form cannot show: escapes and comment groups the two read differently, a brace that is not a
    quantifier, and a nested class or class intersection (set operations in Java, literal characters in Python)."""
    i, in_class = 0, False
    while i < len(rx):
        ch = rx[i]
        if ch == "\\":
            problem = _escape_problem(rx, i, in_class)
            if problem:
                return problem
            i += 2
            continue
        if in_class:
            if ch == "]":
                in_class = False
            elif ch == "[" or rx.startswith("&&", i):
                return "a nested character class or && inside a class"
        elif rx.startswith("(?#", i):
            return "a comment group, which Java does not have"
        elif ch == "[":
            in_class = True
            if rx.startswith("^", i + 1):
                i += 1
            if rx.startswith("]", i + 1):
                i += 1                                    # a leading ] is a literal in both
        elif ch == "{":
            m = _QUANTIFIER.match(rx, i)
            if m is None or i == 0:
                return "a { that is not a quantifier"
            i = m.end()
            continue
        elif ch == "}":
            return "a } that is not part of a quantifier"
        i += 1
    return None


def _walk(items) -> Optional[str]:
    for op, av in items:
        if op not in _OK_OPS:
            return _OP_WORDS.get(str(op), str(op).lower())
        subpatterns: list = []
        if op == sc.IN:
            for in_op, in_av in av:
                if in_op not in _OK_IN or (in_op == sc.CATEGORY and in_av not in _OK_CATEGORIES):
                    return "a class escape other than \\d (\\w, \\s and \\b differ between Java and Python)"
        elif op in (sc.MAX_REPEAT, sc.MIN_REPEAT):
            subpatterns = [av[2]]
        elif op == sc.SUBPATTERN:
            _group, add_flags, del_flags, sub = av
            if add_flags or del_flags:
                return "inline flags"
            subpatterns = [sub]
        elif op == sc.BRANCH:
            subpatterns = list(av[1])
        elif op in (sc.ASSERT, sc.ASSERT_NOT):
            direction, sub = av
            if direction != 1:
                return "a lookbehind"
            subpatterns = [sub]
        for sub in subpatterns:
            problem = _walk(sub)
            if problem:
                return problem
    return None


def shared_regex_problem(rx: str) -> Optional[str]:
    """None when `rx` is in the subset Java and Python read the same way; otherwise what is outside it."""
    if re.search(r"\(\?<[A-Za-z]", rx):
        return "a named group"                            # Java's (?<name>...); Python does not parse it
    problem = _raw_problem(rx)
    if problem:
        return problem
    try:
        parsed = sre_parse.parse(rx)
    except (re.error, OverflowError) as exc:
        return f"not a valid regex ({exc})"
    if parsed.state.groupdict:
        return "a named group"
    if parsed.state.flags & ~sc.SRE_FLAG_UNICODE:
        return "inline flags"
    return _walk(parsed)
