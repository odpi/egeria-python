# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Write the conformance part of a layout profile as an Egeria directory layout template.

A profile is a dict (however the caller stored it) that describes a layout. Its conformance part is what Egeria can
check:

    {"profile_id": "run-folders", "version": "1.0.0",
     "path_grammar": [{"id": "PG-run", "pattern": "run-{n}", "tokens": {"n": {"regex": "[0-9]+"}}}],
     "allowed_only": [{"id": "AO-root", "under": ".", "dirs": ["PG-run"]},
                      {"id": "AO-run", "under": ["PG-run"], "files": ["report.pdf", "notes.txt"]}],
     "required": [{"id": "RQ-report", "of": "PG-run", "path": "report.pdf"}]}

  * ``allowed_only`` gives each directory ("." is the root) its children; a directory with none has no children in
    the template, so nothing below it is checked;
  * a segment is required only when ``required`` names it unconditionally; everything else is ``[optional]``,
    variable directories included;
  * a variable directory is ``[multiple]``, and so is a file glob of ``allowed_only.files`` (``*.step``), written as
    one variable file segment ``{file:<regex>}`` with the glob's regex;
  * siblings are written with the required ones first (in ``required`` order), then the other fixed names
    (directories, then files), then the variable directories.

What an Egeria template cannot say is listed in ``not_carried`` and never guessed, each with a gap number:

  * 1: a conditional requirement (``when_absent``, ``when_present``): written ``[optional]``;
  * 2: a misnamed catch-all (a path pattern with a token that never matches, ``(?!)``): left out, so the folder is
    reported as unexpected;
  * 5: name grammars, content checks, manifest reading and structural rules;
  * 6: a token shared across levels: each level's variable stands alone;
  * 9: a token regex Java and Python would read differently: that pattern and what is below it are left out.

Other keys of the dict are not read.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Mapping, Optional

from pyegeria.core import egeria_layout_names as names
from pyegeria.core.directory_layout import LayoutTemplateError, segments_to_template, template_to_segments
from pyegeria.core.directory_layout_regex import shared_regex_problem
from pyegeria.layout.grammar import is_glob
from pyegeria.layout.profiles import glob_to_regex

#: A token regex that never matches: a path pattern written with it is a misnamed catch-all (gap 2).
NEVER_MATCHES = "(?!)"
CONFORMANCE_KEYS = ("path_grammar", "allowed_only", "required")
_UNCARRIED_KEYS = ("name_grammar", "content_checks", "manifest_reading", "structural_rules")
_TOKEN = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")

GAP_WORDS = {
    1: "a conditional requirement",
    2: "a misnamed form (Egeria reports an unexpected directory)",
    5: "a check Egeria's layouts do not have",
    6: "a token shared across levels (not compared)",
    9: "a token regex Java and Python would read differently",
}


@dataclass
class Translation:
    """A profile's conformance part as a template, and what the template does not carry."""

    profile_id: str
    version: str
    template: str                                     # "" when there is nothing to publish
    not_carried: list = field(default_factory=list)   # {"gap", "item", "what"}, in the order found

    @property
    def publishable(self) -> bool:
        """False when there is no template: an empty Egeria layout would score 100%, which reads as "conforms"."""
        return bool(self.template)

    @property
    def gaps(self) -> list:
        return sorted({n["gap"] for n in self.not_carried})

    def description(self) -> str:
        head = f"Translated from layout profile {self.profile_id} {self.version}."
        if not self.not_carried:
            return head
        return head + " Not carried: " + "; ".join(
            f"{n['item']} (gap {n['gap']}: {n['what']})" for n in self.not_carried) + "."

    def additional_properties(self) -> dict:
        """String values only, as Egeria's additionalProperties holds them."""
        return {"sourceProfile": self.profile_id, "sourceVersion": self.version,
                "notCarried": "; ".join(f"gap {n['gap']}: {n['item']}" for n in self.not_carried)}


@dataclass
class _Pattern:
    id: str
    levels: list            # the pattern's path levels, as written
    tokens: dict            # token -> regex

    @property
    def name(self) -> str:
        return self.levels[-1]

    @property
    def variable(self) -> bool:
        return bool(_TOKEN.search(self.name))

    def rendered(self) -> str:
        undefined = [t for t in _TOKEN.findall(self.name) if t not in self.tokens]
        if undefined:
            raise LayoutTemplateError(None, context={"caller_method": "profile_to_template"}, additional_info={
                "reason": f"path pattern {self.id} does not define its token(s): {', '.join(undefined)}"})
        return _TOKEN.sub(lambda m: f"{{{m.group(1)}:{self.tokens[m.group(1)]}}}", self.name)


def _refuse(reason: str) -> None:
    raise LayoutTemplateError(None, context={"caller_method": "profile_to_template"},
                              additional_info={"reason": f"profile_to_template: {reason}"})


def _check_extended(profile: Mapping, extended: Mapping[str, Mapping]) -> None:
    """Conformance items of an extended profile are not translated, so every profile in the chain must be supplied
    and must have none. Nothing is assumed about one that was not supplied."""
    pending, seen = list(profile.get("extends") or []), set()
    while pending:
        profile_id = pending.pop()
        if profile_id in seen:
            continue
        seen.add(profile_id)
        base = extended.get(profile_id)
        if base is None:
            _refuse(f"{profile['profile_id']} extends {profile_id}, which was not supplied in `extended`")
        if any(base.get(k) for k in CONFORMANCE_KEYS):
            _refuse(f"{profile['profile_id']}: conformance items inherited from {profile_id} are not translated")
        pending.extend(base.get("extends") or [])


def _token_regex(definition: Mapping) -> str:
    """A token's regex: its own, or its `values` as an alternation (longest first)."""
    if "regex" in definition:
        return str(definition["regex"])
    values = sorted((str(v) for v in definition["values"]), key=lambda v: (-len(v), v))
    return "|".join(re.escape(v) for v in values)


def profile_to_template(profile: Mapping, extended: Optional[Mapping[str, Mapping]] = None) -> Translation:
    """Translate a profile's conformance part (see the module docstring).

    `profile` is the parsed profile. When it has ``extends``, `extended` maps each extended profile id to its parsed
    dict. Raises LayoutTemplateError (a ValueError) when the profile cannot be translated as it stands: nothing
    partial is produced.
    """
    if not isinstance(profile, Mapping) or not profile.get("profile_id") or not profile.get("version"):
        _refuse("a profile is a dict with at least profile_id and version")
    _check_extended(profile, extended or {})
    try:
        return _translate(profile)
    except (KeyError, TypeError, AttributeError) as exc:
        _refuse(f"{profile['profile_id']}: the profile is not in the expected shape ({type(exc).__name__}: {exc})")


def _translate(profile: Mapping) -> Translation:
    out = Translation(str(profile["profile_id"]), str(profile["version"]), "")
    if not any(profile.get(k) for k in CONFORMANCE_KEYS):
        return out

    def skip(gap: int, item: str) -> None:
        out.not_carried.append({"gap": gap, "item": item, "what": GAP_WORDS[gap]})

    patterns: dict = {}
    left_out: set = set()
    for raw in profile.get("path_grammar") or []:
        tokens = {t: _token_regex(v) for t, v in (raw.get("tokens") or {}).items()}
        pattern = _Pattern(raw["id"], raw["pattern"].split("/"), tokens)
        if NEVER_MATCHES in tokens.values():
            skip(2, pattern.id)
            left_out.add(pattern.id)
            continue
        bad = [t for t, rx in tokens.items() if shared_regex_problem(rx)]
        if bad:
            skip(9, f"{pattern.id} ({', '.join(bad)})")
            left_out.add(pattern.id)
            continue
        patterns[pattern.id] = pattern

    allowed: dict = {}                                # parent ("." or a pattern id) -> (pattern ids, file names)
    for raw in profile.get("allowed_only") or []:
        if raw.get("name_grammar"):
            skip(5, f"{raw['id']} name grammar")
        if raw.get("not_checked"):
            skip(5, f"{raw['id']} not_checked")
        under = raw["under"] if isinstance(raw["under"], list) else [raw["under"]]
        unknown = [d for d in raw.get("dirs") or [] if d not in patterns and d not in left_out]
        if unknown:
            _refuse(f"{raw['id']} names path patterns the profile does not define: {', '.join(unknown)}")
        for parent in under:
            directories, files = allowed.setdefault(parent, ([], []))
            directories.extend(d for d in raw.get("dirs") or [] if d not in directories)
            files.extend(f for f in raw.get("files") or [] if f not in files)

    required: dict = {}                               # parent -> [(name, condition or None)]
    for raw in profile.get("required") or []:
        of, name = raw.get("of") or ".", raw.get("path") or raw.get("file")
        if not name or raw.get("for_each"):
            _refuse(f"required {raw['id']} has a form that is not translated")
        condition = raw.get("when_absent") or raw.get("when_present")
        if condition:
            skip(1, raw["id"])
        required.setdefault(of, []).append((name, condition))
    for key in _UNCARRIED_KEYS:
        if profile.get(key):
            skip(5, key)

    def segment(segment_type: str, name_pattern: str, is_required: bool, multiple: bool) -> dict:
        return {names.SEGMENT_TYPE: segment_type, names.NAME_PATTERN: name_pattern, names.REQUIRED: is_required,
                names.MULTIPLE: multiple}

    def children(parent: str, ancestors: tuple) -> list:
        if parent in ancestors:
            _refuse(f"path pattern {parent} is allowed below itself")
        directories, files = allowed.get(parent, ([], []))
        kids = [patterns[d] for d in directories if d in patterns]
        by_name = {k.name: k for k in kids if not k.variable}
        done: set = set()
        ordered: list = []
        for name, condition in required.get(parent, []):      # 1. the required ones, in `required` order
            if name not in done:
                done.add(name)
                ordered.append((by_name.get(name), name, not condition))
        for kid in kids:                                      # 2. the other fixed names: directories, then files
            if not kid.variable and kid.name not in done:
                done.add(kid.name)
                ordered.append((kid, kid.name, False))
        for file_name in files:
            if file_name not in done:
                done.add(file_name)
                ordered.append((None, file_name, False))
        ordered.extend((kid, kid.name, False) for kid in kids if kid.variable)     # 3. the variable directories
        result = []
        for pattern, name, is_required in ordered:
            if pattern is None and is_glob(name):           # a glob of one entry: a variable file segment, its regex the glob's
                rx = glob_to_regex(name)[1:-1]
                if shared_regex_problem(rx):
                    skip(9, f"file glob {name}")
                    continue
                result.append(segment(names.SEGMENT_TYPE_FILE, "{file:" + rx + "}", False, True))
                continue
            if pattern is None:
                result.append(segment(names.SEGMENT_TYPE_FILE, name, is_required, False))
                continue
            entry = segment(names.SEGMENT_TYPE_DIRECTORY, pattern.rendered(), is_required, pattern.variable)
            entry["children"] = children(pattern.id, ancestors + (parent,))
            result.append(entry)
        return result

    segments = children(".", ())
    for token in sorted({t for p in patterns.values() for t in p.tokens if _shared_across_levels(t, patterns)}):
        skip(6, "{" + token + "}")
    out.template = segments_to_template(segments)
    if out.template:
        template_to_segments(out.template, "profile_to_template")     # what is written must read back
    return out


def _shared_across_levels(token: str, patterns: dict) -> bool:
    """A path pattern uses the token above its last level: the profile means the same value at each level, which an
    Egeria template cannot say."""
    for pattern in patterns.values():
        levels = [i for i, level in enumerate(pattern.levels) if token in _TOKEN.findall(level)]
        if levels and levels[0] < len(pattern.levels) - 1:
            return True
    return False
