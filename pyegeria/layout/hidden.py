# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Which names a profile's rules hide in a folder of its layout, for the Egeria translation (translate.py).

The recognizer never judges a file that the first rule claiming it hides (recognize.py `classify`). An Egeria layout has no
such rules, so each name hidden in a folder must be one the folder accepts. Two kinds of rule can be written so:

  * a directory name: ``path_segment``, ``name`` (grain subtree), or a ``path_glob`` that names the directory;
  * a file name: ``extension``, ``name`` or ``name_regex``, anywhere or where a ``path_glob`` says, or the last level of a
    ``path_glob``.

A rule that shows files and comes first wins, so nothing is hidden where one always applies. Where one applies in some
folders only (a table that happens to be called ``build``), the name is still given as hidden and the case is in
`HiddenNames.missed`: a layout may find less than the profile, never more. A hide rule that tests more than names and
places, or that may or may not apply in a folder, cannot be written: see `HiddenNames.problems`. Names that start with a
dot are left out: Egeria never looks at them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Mapping, Optional

from pyegeria.core.directory_layout_regex import shared_regex_problem
from pyegeria.layout.grammar import is_glob
from pyegeria.layout.profiles import glob_to_regex

NEVER, MAYBE, ALWAYS = 0, 1, 2
_PLACE = {"path_segment", "path_glob"}
_NAME = {"extension", "name", "name_regex"}
#: Keys of `match` that make a rule test a directory's contents, so it claims directories and not files.
_DIRECTORY_TESTS = {"has_file", "parent_has_file", "has_entry", "ancestor_has_entry", "has_child_dir", "no_source_files",
                    "orphaned", "parent_name_token", "only_files"}


@dataclass
class HiddenNames:
    """What is hidden directly in one folder."""

    directories: list = field(default_factory=list)   # names
    files: list = field(default_factory=list)         # regexes of whole names
    problems: list = field(default_factory=list)      # (rule id, True when the rule is about this kind of folder only)
    missed: list = field(default_factory=list)        # (file name as a glob, Shown: where an earlier rule shows it)


@dataclass(frozen=True)
class Shown:
    """Where a rule that comes first shows a file."""

    words: str
    folders: tuple = ()                               # the folder names, when the rule is about those


@dataclass
class _Rule:
    id: str
    hidden: bool
    grain: str
    match: dict                                       # key -> list of strings
    readable: bool                                    # every value is plain strings and nothing switches the rule on or off


def _rules(profile: Mapping, extended: Mapping[str, Mapping], key: str = "rules") -> list:
    """The rules (or ``file_roles``) in the order the recognizer tries them: the profile's own, then those of each profile
    it extends (a replaced rule keeps its inherited place), without the disabled ones."""
    levels = {role: level for level, roles in (profile.get("relevance") or {}).items() for role in roles or []}

    def read(raw: Mapping) -> _Rule:
        assign, match, plain = raw.get("assign") or {}, {}, not raw.get("when")
        for test, value in (raw.get("match") or {}).items():
            values = value if isinstance(value, list) else [value]
            if test in _PLACE | _NAME and not all(isinstance(v, str) for v in values):
                plain, values = False, []
            match[test] = values
        return _Rule(str(raw.get("id")), (assign.get("relevance") or levels.get(assign.get("role"))) == "hidden",
                     raw.get("grain") or "dir", match, plain)

    own = {r.id: r for r in map(read, profile.get(key) or [])}
    disabled, inherited = set(profile.get("disable") or []), {}
    for base in profile.get("extends") or []:
        for rule in _rules(extended[base], extended, key):
            if rule.id not in disabled:
                inherited.setdefault(rule.id, own.get(rule.id, rule))
    return [r for r in own.values() if r.id not in inherited] + list(inherited.values())


def _level(glob: str, level: str, regex: "re.Pattern") -> int:
    """Does one level of a path glob match every name of a layout level (`level` as rendered, `regex` compiled)?"""
    if glob == "*":
        return ALWAYS
    if "{" not in level:
        return ALWAYS if re.fullmatch(glob_to_regex(glob)[1:-1], level) else NEVER
    if not is_glob(glob):
        return MAYBE if regex.fullmatch(glob) else NEVER
    wanted, fixed = re.split(r"[*?\[]", glob)[0], level.partition("{")[0]
    if not wanted.startswith(fixed) and not fixed.startswith(wanted):
        return NEVER
    return ALWAYS if glob == wanted + "*" and fixed.startswith(wanted) else MAYBE


def _place(globs: list, levels: list) -> int:
    """Do the levels of a path glob match the levels of a folder? ``**`` is one level or more, as in a path glob."""
    if not globs or not levels:
        return ALWAYS if not globs and not levels else NEVER
    if globs[0] == "**":
        return max(_place(globs[1:], levels[n:]) for n in range(1, len(levels) + 1))
    return min(_level(globs[0], *levels[0]), _place(globs[1:], levels[1:]))


def _in_segments(segments: list, levels: list) -> int:
    best = NEVER
    for level, regex in levels:
        if "{" not in level:
            best = max(best, ALWAYS if level in segments else NEVER)
        elif any(regex.fullmatch(s) for s in segments):
            best = max(best, MAYBE)
    return best


def _names(rule: _Rule) -> Optional[list]:
    """The regexes of the file names a rule tests, [] when it tests none, None when that cannot be written."""
    used = [k for k in _NAME if k in rule.match]
    if len(used) > 1:
        return None
    if not used:
        return []
    values = rule.match[used[0]]
    if used[0] == "extension":
        return ["[^/]*" + re.escape(v) for v in values]
    if used[0] == "name":
        return [re.escape(v) for v in values]
    if not all(v.startswith("^") and v.endswith("$") and not v.endswith("\\$") for v in values):
        return None
    return [v[1:-1] for v in values]


def _suffix(regex: str) -> Optional[str]:
    """The fixed end of a file name regex made here ("" when it has none to compare), or None when it is a fixed name."""
    if regex.startswith("[^/]*"):
        rest = re.sub(r"\\(.)", r"\1", regex[5:])
        return rest if re.escape(rest) == regex[5:] else ""
    return None if re.escape(re.sub(r"\\(.)", r"\1", regex)) == regex else ""


def _names_meet(shown: list, hidden: str) -> int:
    """Do the names a rule shows take in the hidden ones: every one, some, or none?"""
    best, b = NEVER, _suffix(hidden)
    fixed = re.sub(r"\\(.)", r"\1", hidden) if b is None else None
    for regex in shown:
        a = _suffix(regex)
        if fixed is not None:
            best = max(best, ALWAYS if re.fullmatch(regex, fixed) else NEVER)
        elif a is None:
            best = max(best, MAYBE if re.fullmatch(hidden, re.sub(r"\\(.)", r"\1", regex)) else NEVER)
        elif a == "" or b == "":
            best = max(best, MAYBE)
        else:
            best = max(best, ALWAYS if b.endswith(a) else MAYBE if a.endswith(b) else NEVER)
    return best


def _below(rule: _Rule, levels: list) -> list:
    """[(how sure, file name regex or None for every name)] for the files directly in a folder that the rule's places and
    names take in. None in the second place of the pair only when the rule tests no name."""
    tested = _names(rule)
    sure = ALWAYS if "path_segment" not in rule.match else _in_segments(rule.match["path_segment"], levels)
    if "path_glob" not in rule.match:
        return [(sure, r) for r in tested or [None]]
    out = []
    for glob in rule.match["path_glob"]:
        *place, last = glob.split("/")
        here = _place(place + ["**"], levels + [("", re.compile(""))]) if last == "**" else _place(place, levels)
        here = min(here, sure)
        if not here:
            continue
        if last in ("*", "**"):
            out += [(here, r) for r in tested or [None]]
        else:
            name = glob_to_regex(last)[1:-1]
            out.append((here, name) if not tested else (MAYBE, name))
    return out


class HideRules:
    """A profile's rules, asked about one folder of its layout at a time."""

    def __init__(self, profile: Mapping, extended: Optional[Mapping[str, Mapping]] = None):
        self.rules = _rules(profile, extended or {}) + _rules(profile, extended or {}, "file_roles")

    @property
    def any(self) -> bool:
        return any(r.hidden for r in self.rules)

    def _claims_directories(self, rule: _Rule) -> bool:
        match = rule.match
        if rule.grain == "component" or set(match) & _DIRECTORY_TESTS:
            return True
        return rule.grain == "subtree" and "path_segment" not in match and (
            "path_glob" not in match or not any(g.endswith("/**") for g in match["path_glob"]))

    def _shown(self, before: int, levels: list, name: Optional[str]) -> tuple:
        """(does an earlier rule show the files called `name` in a folder (None: every file in it), [Shown] where it may)."""
        best, where = NEVER, []
        for rule in self.rules[:before]:
            if rule.hidden or rule.grain == "component":
                continue
            if self._claims_directories(rule):            # it shows a folder, and everything below it
                here = MAYBE
                shown = Shown(f"where rule {rule.id} shows files")
                if rule.readable and set(rule.match) == {"name"}:
                    here = _in_segments(rule.match["name"], levels)
                    called = sorted(n for n in rule.match["name"] if _in_segments([n], levels))
                    shown = Shown("in a folder named " + " or ".join(filter(None, [", ".join(called[:-1]), *called[-1:]])), tuple(called))
                elif rule.readable and set(rule.match) == {"path_glob"}:
                    here = max(_place(g.split("/"), levels[:n]) for g in rule.match["path_glob"] for n in range(len(levels) + 1))
                if here == MAYBE:
                    where.append(shown)
                best = max(best, here)
                continue
            tested = _names(rule)
            for sure, regex in _below(rule, levels):
                meet = ALWAYS if regex is None else MAYBE if name is None else _names_meet([regex], name)
                if tested is None or not rule.readable or set(rule.match) - _PLACE - _NAME:
                    meet = min(meet, MAYBE)
                if min(sure, meet) == MAYBE:
                    where.append(Shown(f"where rule {rule.id} shows files"))
                best = max(best, min(sure, meet))
        return best, where

    def inside(self, levels: list) -> HiddenNames:
        """What is hidden directly in the folder with these path levels ([] is the top), each (rendered name, its regex)."""
        out = HiddenNames()
        for n, rule in enumerate(self.rules):
            if not rule.hidden:
                continue
            globs = rule.match.get("path_glob") or []
            local = bool(globs) and not any(g.split("/")[0] == "**" for g in globs)
            keys = set(rule.match)
            if not rule.readable or keys - _PLACE - _NAME or not keys:
                here = max([min(_place(g.split("/")[:-1], levels), ALWAYS) for g in globs] or [MAYBE])
                if here:
                    out.problems.append((rule.id, local))
                continue
            (self._directories if rule.grain == "subtree" else self._files)(n, rule, levels, local, out)
        return out

    def _directories(self, n: int, rule: _Rule, levels: list, local: bool, out: HiddenNames) -> None:
        keys, found = set(rule.match), []
        if keys in ({"path_segment"}, {"name"}):
            found = [(ALWAYS, v) for v in rule.match[keys.pop()]]
        elif keys == {"path_glob"}:
            for glob in rule.match["path_glob"]:
                *place, last = (glob[:-3] if glob.endswith("/**") else glob).split("/")
                sure = _place(place, levels)
                if sure:
                    found.append((MAYBE if is_glob(last) else sure, last))
        else:
            out.problems.append((rule.id, local))
            return
        for sure, name in found:
            if name.startswith("."):
                continue
            if sure == MAYBE:
                out.problems.append((rule.id, local))
            # A rule that shows only some of what a hidden directory may hold does not stop the directory being hidden.
            elif self._shown(n, levels + [(name, re.compile(re.escape(name)))], None)[0] != ALWAYS and name not in out.directories:
                out.directories.append(name)

    def _files(self, n: int, rule: _Rule, levels: list, local: bool, out: HiddenNames) -> None:
        tested = _names(rule)
        found = _below(rule, levels)
        if not found:
            return
        for sure, regex in found:
            if tested is None or regex is None or shared_regex_problem(regex) or sure == MAYBE:
                out.problems.append((rule.id, local))
                continue
            shown, where = self._shown(n, levels, regex)
            if shown == ALWAYS:
                continue
            if regex not in out.files:
                out.files.append(regex)
            suffix = _suffix(regex)
            out.missed += [("*" + suffix if suffix else re.sub(r"\\(.)", r"\1", regex), place) for place in where]
