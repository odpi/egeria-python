# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Check a list of files and directories against a directory layout template, as Egeria's folder survey does.

**This mirrors the template model, the folder survey of an Egeria without the folder layout specification model
(0583).** It does not know open folders, unchecked segments, MISNAMED, shared tokens, conditional or for-each
requirements, name grammars or content checks, so on a 0583 platform its answers can differ from Egeria's.

This is Egeria's DirectoryLayout.validate (file-survey-connectors, ``surveyfolder/layout/``) in Python, so that a
layout can be tried before, or without, a survey. It works on names only: no file is opened, and nothing is read from
or written to Egeria.

  * every entry of a directory that has a segment list is one check; entries whose names start with a dot are neither
    checked nor counted;
  * an entry matches a segment of its own type (file or directory); a fixed-name segment wins over a variable one, and
    among variable segments the first in template order wins;
  * no match: UNEXPECTED_FILE or UNEXPECTED_DIRECTORY, ``expectedPattern`` every sibling pattern of that type joined
    with " | " (a directory pattern with a trailing "/"; "no files" or "no directories" when there are none);
  * a second match of a segment that is not ``[multiple]``: TOO_MANY;
  * a matched directory whose segment has children is looked into, unless it is a symbolic link (checked by name,
    never descended); nothing below an unexpected directory is looked at;
  * after the entries, each required segment with no match is one more check and MISSING_REQUIRED;
  * score: 100 when there are no violations or no checks, else ``(checks - violations) * 100 // checks``.

Entries are given one per line, relative and ``/``-separated. A trailing ``/`` marks a directory (needed only when
nothing is listed below it). A second tab-separated field ``symlink`` marks a symbolic link; any other second field is
ignored. Parent directories are implied by the paths below them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Mapping, Optional, Sequence

from pyegeria.core import egeria_layout_names as names
from pyegeria.core.directory_layout import compile_name_pattern, template_to_segments

SYMLINK = "symlink"


@dataclass
class Tree:
    """The entries being checked: directory path ("" is the root) -> {entry name: (is_directory, is_link)}."""

    dirs: dict = field(default_factory=lambda: {"": {}})

    def add(self, path: str, is_directory: bool, is_link: bool = False) -> None:
        parts = path.split("/")
        for i in range(len(parts) - 1):
            parent, name = "/".join(parts[:i]), parts[i]
            self.dirs.setdefault(parent, {}).setdefault(name, (True, False))
            self.dirs.setdefault("/".join(parts[:i + 1]), {})
        parent = "/".join(parts[:-1])
        self.dirs.setdefault(parent, {})[parts[-1]] = (is_directory, is_link)
        if is_directory and not is_link:
            self.dirs.setdefault(path, {})


def read_entries(lines: Iterable[str]) -> Tree:
    """The tree of the entry lines (see the module docstring). A line that is not a relative path is a ValueError."""
    tree = Tree()
    for number, line in enumerate(lines, 1):
        line = line.rstrip("\n").rstrip("\r")
        if not line.strip():
            continue
        path, _, rest = line.partition("\t")
        is_link = rest.strip() == SYMLINK
        is_directory = path.endswith("/")
        path = path.rstrip("/")
        if path.startswith("./"):
            path = path[2:]
        if not path or path.startswith("/") or any(s in ("", ".", "..") for s in path.split("/")):
            raise ValueError(f"line {number}: {line!r} is not a relative path")
        tree.add(path, is_directory, is_link)
    return tree


def _shown(segment: dict) -> str:
    directory = segment[names.SEGMENT_TYPE] == names.SEGMENT_TYPE_DIRECTORY
    return segment[names.NAME_PATTERN] + ("/" if directory else "")


def _finding(violation_type: str, offending_path: str, expected_pattern: str) -> dict:
    return {names.ANNOTATION_TYPE: names.ANNOTATION_TYPE_BY_VIOLATION_TYPE[violation_type],
            names.VIOLATION_TYPE: violation_type,
            names.OFFENDING_PATH: offending_path,
            names.EXPECTED_PATTERN: expected_pattern}


def _score(violations: int, checked: int) -> int:
    if not violations or not checked:
        return 100
    return max(0, checked - violations) * 100 // checked


class _Check:
    def __init__(self, tree: Tree):
        self.tree = tree
        self.findings: list[dict] = []
        self.checked = 0
        self._compiled: dict = {}

    def _match(self, segments: Sequence[dict], segment_type: str, name: str) -> Optional[dict]:
        variable_match = None
        for segment in segments:
            if segment[names.SEGMENT_TYPE] != segment_type:
                continue
            pattern = segment[names.NAME_PATTERN]
            if pattern not in self._compiled:
                self._compiled[pattern] = compile_name_pattern(pattern, "check_layout")
            if not self._compiled[pattern].fullmatch(name):
                continue
            if "{" not in pattern:
                return segment
            if variable_match is None:
                variable_match = segment
        return variable_match

    def directory(self, path: str, segments: Sequence[dict]) -> None:
        counts: dict = {}
        for name in sorted(self.tree.dirs.get(path, {})):
            if name.startswith("."):
                continue
            is_directory, is_link = self.tree.dirs[path][name]
            entry = f"{path}/{name}" if path else name
            segment_type = names.SEGMENT_TYPE_DIRECTORY if is_directory else names.SEGMENT_TYPE_FILE
            self.checked += 1
            segment = self._match(segments, segment_type, name)
            if segment is None:
                expected = " | ".join(_shown(s) for s in segments if s[names.SEGMENT_TYPE] == segment_type)
                self.findings.append(_finding(
                    names.VIOLATION_UNEXPECTED_DIRECTORY if is_directory else names.VIOLATION_UNEXPECTED_FILE,
                    entry, expected or ("no directories" if is_directory else "no files")))
                continue
            counts[id(segment)] = counts.get(id(segment), 0) + 1
            if counts[id(segment)] > 1 and not segment[names.MULTIPLE]:
                self.findings.append(_finding(names.VIOLATION_TOO_MANY, entry, segment[names.NAME_PATTERN]))
            elif is_directory and segment.get("children") and not is_link:
                self.directory(entry, segment["children"])
        for segment in segments:
            if segment[names.LEGACY_SEGMENT_REQUIRED] and id(segment) not in counts:
                self.checked += 1
                self.findings.append(_finding(names.VIOLATION_MISSING_REQUIRED, path, _shown(segment)))


def check_layout(template: str, entries: Iterable[str] | Tree) -> dict:
    """Check entries against a layout written as a template.

    Returns ``{"findings": [...], "checkedCount", "violationCount", "conformanceScore"}``. Each finding is
    ``{"annotationType", "violationType", "offendingPath", "expectedPattern"}``, in the order Egeria finds them.
    ``offendingPath`` is relative to the checked folder ("" is the folder itself); for a missing file or directory it
    is the directory where it is missing.

    A template with no segments checks nothing: ``checkedCount`` is 0 and the score is 100, which says nothing about
    the entries.

    Raises LayoutTemplateError (a ValueError) when the template cannot be used.
    """
    segments = template_to_segments(template, "check_layout")
    tree = entries if isinstance(entries, Tree) else read_entries(entries)
    run = _Check(tree)
    if segments:
        run.directory("", segments)
    return {"findings": run.findings,
            names.CHECKED_COUNT: run.checked,
            names.VIOLATION_COUNT: len(run.findings),
            names.CONFORMANCE_SCORE: _score(len(run.findings), run.checked)}


def misnamed_hints(findings: Sequence[Mapping], path_grammar: Sequence = (), name_grammar: Sequence = (),
                   allowed_files: Sequence[str] = ()) -> dict:
    """offendingPath -> a hint, for an unexpected entry that looks like a misnamed one.

    A file that differs only in case from one of `allowed_files` is hinted. `path_grammar` and `name_grammar` are
    optional objects with ``shaped(text) -> bool`` and ``id`` (a path pattern may also have ``yields``), supplied by
    a caller that has its own naming grammar. A hint never changes a finding or the score."""
    out: dict = {}
    lower = {f.lower(): f for f in allowed_files}
    for finding in findings:
        path = finding[names.OFFENDING_PATH]
        name = path.rpartition("/")[2]
        if finding[names.VIOLATION_TYPE] == names.VIOLATION_UNEXPECTED_DIRECTORY:
            grammar = next((g for g in path_grammar if g.shaped(path)), None)
            if grammar is not None:
                out[path] = {"hint": "misnamed", "looks_like": getattr(grammar, "yields", None) or grammar.id,
                             "rule_id": grammar.id}
        elif finding[names.VIOLATION_TYPE] == names.VIOLATION_UNEXPECTED_FILE:
            if name.lower() in lower:
                out[path] = {"hint": "misnamed", "looks_like": lower[name.lower()], "reason": "case"}
            else:
                grammar = next((g for g in name_grammar if g.shaped(name)), None)
                if grammar is not None:
                    out[path] = {"hint": "misnamed", "looks_like": grammar.id, "rule_id": grammar.id}
    return out
