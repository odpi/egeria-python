# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Write the conformance part of a layout profile as an Egeria directory layout template.

**This is the template model, for an Egeria without the folder layout specification model (0583).** On a platform
with 0583 the folder survey no longer checks a template; translate with pyegeria.layout.specification and publish with
pyegeria.layout.publish instead (the Schema Maker client refuses template writes there).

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
    (directories, then files), then the variable directories, then the names that are never judged.

The names never judged in a folder are those of ``allowed_only.not_checked`` (files and directories) and those a rule of
the profile hides there (hidden.py). They are one directory segment and one file segment, ``{ignored:<names>}``, both
``[optional] [multiple]`` and with nothing below, so they are accepted and never looked into. When the two would be
written alike, the file one is ``{ignored_file:<names>}``: Egeria would give both the same qualified name. A hidden directory name that
a variable directory would also match comes before it. Egeria counts them as checked, so they raise its score a little.

Leaving something out may make Egeria find less. It should not make Egeria report an entry the profile allows. So a
folder is written with no children, and Egeria checks nothing inside it, when

  * one of the entries it allows cannot be written (gap 5, a name grammar; gap 9);
  * the profile requires something in it without a closed set for it;
  * another path pattern takes one of its names too and allows more there (gap 11): the profile accepts what either
    allows, and Egeria uses one, the fixed name or else the first variable;
  * its path pattern fits only some of the folders it is allowed in (gap 11);
  * the profile hides it. This one is not listed: the profile does not look inside it either.

It is in ``not_carried`` and its path pattern is in ``not_judged``. When it is the top folder there is nothing to publish.
Two cases are only listed, and there Egeria can still report what the profile allows: a hide rule for every folder that
names and places cannot say, and a folder that holds only hidden files (both gap 10).

What an Egeria template cannot say is listed in ``not_carried`` and never guessed, each with a gap number:

  * 1: a conditional requirement (``when_absent``, ``when_present``): written ``[optional]``, or left out when it names
    a path below another folder (writing it would make that folder required, and closed);
  * 2: a misnamed catch-all (a path pattern with a token that never matches, ``(?!)``): left out, so the folder is
    reported as unexpected;
  * 5: name grammars, content checks, manifest reading, structural rules, and a requirement below another folder, and
    a required name that the profile also accepts as the other kind of entry (a folder for a file): written ``[optional]``;
  * 6: a token shared across levels: each level's variable stands alone;
  * 9: a token regex Java and Python would read differently: that pattern and what is below it are left out, and the
    folder that allows it is not checked inside;
  * 10: files the profile hides. A hide rule that names and places cannot say: when it is about one kind of folder, that
    folder is not checked inside; when it applies everywhere it is only listed, because leaving every folder unchecked
    would empty the layout. Nor can a layout say that a folder holding only hidden files is ignored. And a file hidden
    in most folders of a kind, but shown in some by an earlier rule, is accepted in all of them: Egeria finds less;
  * 11: a folder that two path patterns describe differently.

Other keys of the dict are not read.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Mapping, Optional

from pyegeria.core import egeria_layout_names as names
from pyegeria.core.directory_layout import (LayoutTemplateError, compile_name_pattern, segments_to_template,
                                              template_to_segments)
from pyegeria.core.directory_layout_overlap import may_share_a_name, surely_covers
from pyegeria.core.directory_layout_regex import shared_regex_problem
from pyegeria.layout.grammar import is_glob
from pyegeria.layout.hidden import HiddenNames, HideRules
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
    10: "files the profile hides, which Egeria may report",
    11: "a folder that two path patterns describe differently",
}


#: What is not carried of a folder written with no children.
NOT_JUDGED_WORDS = "Egeria does not check inside this folder"
#: What is not carried where the profile shows a file that its layout must accept.
MISSED_WORDS = "Egeria does not report it there; the profile's own check does"


@dataclass
class Translation:
    """A profile's conformance part as a template, and what the template does not carry."""

    profile_id: str
    version: str
    template: str                                     # "" when there is nothing to publish
    not_carried: list = field(default_factory=list)   # {"gap", "item", "what"}, in the order found; a hidden file shown in some folders also has "files" (globs) and "folders" (names)
    not_judged: list = field(default_factory=list)    # path patterns ("." is the root) of the folders with no children for the reason above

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


def _name_segments(name: str) -> Optional[tuple]:
    """(name pattern, multiple) for an exact name or a glob of one entry; None when its regex is not shared (gap 9)."""
    if not is_glob(name):
        return name, False
    rx = glob_to_regex(name)[1:-1]
    return None if shared_regex_problem(rx) else ("{file:" + rx + "}", True)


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
        return _translate(profile, extended or {})
    except (KeyError, TypeError, AttributeError) as exc:
        _refuse(f"{profile['profile_id']}: the profile is not in the expected shape ({type(exc).__name__}: {exc})")


def _translate(profile: Mapping, extended: Mapping[str, Mapping]) -> Translation:
    out = Translation(str(profile["profile_id"]), str(profile["version"]), "")
    if not any(profile.get(k) for k in CONFORMANCE_KEYS):
        return out

    def skip(gap: int, item: str) -> None:
        out.not_carried.append({"gap": gap, "item": item, "what": GAP_WORDS[gap]})

    patterns: dict = {}
    left_out: set = set()
    bad_patterns: set = set()                         # those left out for gap 9; a misnamed catch-all (gap 2) allows nothing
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
            bad_patterns.add(pattern.id)
            continue
        patterns[pattern.id] = pattern

    allowed: dict = {}                                # parent ("." or a pattern id) -> (pattern ids, file names, not_checked)
    unwritable: dict = {}                             # parent -> the gap of an entry it allows that cannot be written
    for raw in profile.get("allowed_only") or []:
        if raw.get("name_grammar"):
            skip(5, f"{raw['id']} name grammar")
        under = raw["under"] if isinstance(raw["under"], list) else [raw["under"]]
        unknown = [d for d in raw.get("dirs") or [] if d not in patterns and d not in left_out]
        if unknown:
            _refuse(f"{raw['id']} names path patterns the profile does not define: {', '.join(unknown)}")
        for glob in [g for key in ("files", "not_checked") for g in raw.get(key) or [] if _name_segments(g) is None]:
            skip(9, f"{raw['id']} glob {glob}")
            unwritable.update((parent, 9) for parent in under)
        for parent in under:
            directories, files, unchecked = allowed.setdefault(parent, ([], [], []))
            unchecked.extend(n for n in raw.get("not_checked") or [] if n not in unchecked)
            if raw.get("name_grammar"):
                unwritable.setdefault(parent, 5)
            if any(d in bad_patterns for d in raw.get("dirs") or []):
                unwritable.setdefault(parent, 9)
            directories.extend(d for d in raw.get("dirs") or [] if d not in directories)
            files.extend(f for f in raw.get("files") or [] if f not in files)

    required: dict = {}                               # parent -> [(name, condition or None, rule id)]
    for raw in profile.get("required") or []:
        of, name = raw.get("of") or ".", raw.get("path") or raw.get("file")
        if not name or raw.get("for_each"):
            _refuse(f"required {raw['id']} has a form that is not translated")
        condition = raw.get("when_absent") or raw.get("when_present")
        if condition or "/" in name:
            skip(1 if condition else 5, raw["id"])
        if "/" in name:                               # written, it would make the folder that holds it required, and closed
            required.setdefault(of, [])
            continue
        required.setdefault(of, []).append((name, condition, raw["id"]))
    for key in _UNCARRIED_KEYS:
        if profile.get(key):
            skip(5, key)

    hide, hidden, missed = HideRules(profile, extended), {}, {}
    if hide.any:
        out.not_carried.append({"gap": 10, "item": "a folder that holds only hidden files", "what": GAP_WORDS[10]})

    def never_judged(segment_type: str, regexes: list) -> dict:
        return segment(segment_type, "{ignored:" + "|".join(dict.fromkeys(regexes)) + "}", False, True)

    def segment(segment_type: str, name_pattern: str, is_required: bool, multiple: bool) -> dict:
        return {names.SEGMENT_TYPE: segment_type, names.NAME_PATTERN: name_pattern, names.LEGACY_SEGMENT_REQUIRED: is_required,
                names.MULTIPLE: multiple}

    def hidden_in(parent: str):
        """What the profile's rules hide directly in a folder with a closed set. Asked once for each path pattern."""
        if parent not in hidden:
            levels = [] if parent == "." else [(_Pattern("", [x], patterns[parent].tokens).rendered()) for x in patterns[parent].levels]
            hidden[parent] = hide.inside([(x, compile_name_pattern(x, "profile_to_template")) for x in levels])
            for name, where in hidden[parent].missed:
                missed.setdefault(where, {})[name] = None
            for rule, local in dict.fromkeys(hidden[parent].problems):
                if local:
                    unwritable.setdefault(parent, 10)
                if (item := {"gap": 10, "item": f"hide rule {rule}", "what": GAP_WORDS[10]}) not in out.not_carried:
                    out.not_carried.append(item)
        return hidden[parent]

    def allows_more(other: _Pattern, kid: _Pattern) -> bool:
        """A folder of both patterns may hold an entry that the closed set of `kid` does not have."""
        if other.id not in allowed or kid.id not in allowed:      # without a closed set it adds nothing to the other's
            return False
        return other.id in unwritable or any(set(a) - set(b) for a, b in zip(allowed[other.id], allowed[kid.id]))

    def taken_twice(kid: _Pattern, kids: list) -> bool:
        """Egeria would judge a folder by `kid` that another pattern takes too and allows more in."""
        if kid.variable:                              # names a fixed pattern or an earlier variable takes are judged by that one
            rivals = [k for k in kids[kids.index(kid) + 1:] if k.variable]
        else:
            rivals = [k for k in kids if k is not kid]
        return any(allows_more(k, kid) and may_share_a_name(kid.rendered(), k.rendered()) for k in rivals)

    def above(kid: _Pattern, parent: str) -> list:
        """(the path level as `kid` writes it, as its parent does), for each level above `kid` written differently."""
        if parent == ".":
            return []
        mine, theirs = ([_Pattern("", [x], p.tokens).rendered() for x in p.levels] for p in (kid, patterns[parent]))
        return [(a, b) for a, b in zip(mine, theirs) if a != b]

    def not_inside(pattern_id: str, gap: int) -> None:
        path = "." if pattern_id == "." else "/".join(patterns[pattern_id].levels)
        if path not in out.not_judged:
            out.not_judged.append(path)
            out.not_carried.append({"gap": gap, "item": f"{pattern_id} contents", "what": NOT_JUDGED_WORDS})

    def children(parent: str, ancestors: tuple) -> list:
        if parent in ancestors:
            _refuse(f"path pattern {parent} is allowed below itself")
        if parent in allowed:
            hidden_in(parent)
        gap = unwritable.get(parent) or (5 if parent in required and parent not in allowed else None)
        if gap:
            not_inside(parent, gap)
            return []
        directories, files, unchecked = allowed.get(parent, ([], [], []))
        depth = 1 if parent == "." else len(patterns[parent].levels) + 1
        for d in directories:
            if d == parent or d in ancestors:
                _refuse(f"path pattern {d} is allowed below itself")
        kids = [patterns[d] for d in directories if d in patterns and len(patterns[d].levels) == depth
                and all(may_share_a_name(*pair) for pair in above(patterns[d], parent))]
        by_name: dict = {}
        for kid in kids:
            if not kid.variable:
                by_name.setdefault(kid.name, kid)
        secret = hidden_in(parent) if parent in allowed else HiddenNames()
        taken = [compile_name_pattern(k.rendered(), "profile_to_template") for k in kids if k.variable]
        unjudged = [glob_to_regex(n)[1:-1] if is_glob(n) else re.escape(n) for n in unchecked]
        # A requirement is met by a file or a folder; a segment is one of them. These are the names accepted as the other.
        as_file = unjudged + secret.files + [glob_to_regex(f)[1:-1] if is_glob(f) else re.escape(f) for f in files]
        as_folder = unjudged + [t.pattern for t in taken] + [re.escape(n) for n in secret.directories]
        done: set = set()                                     # (is it a directory, name)
        ordered: list = []
        for name, condition, rule in required.get(parent, []):      # 1. the required ones, in `required` order
            kid = by_name.get(name)
            if (kid is not None, name) in done:
                continue
            done.add((kid is not None, name))
            either = any(re.fullmatch(rx, name) for rx in (as_folder if kid is None else as_file))
            if either and not condition and {"gap": 5, "item": rule, "what": GAP_WORDS[5]} not in out.not_carried:
                skip(5, rule)
            ordered.append((kid, name, not condition and not either))
        for kid in by_name.values():                          # 2. the other fixed names: directories, then files
            if (True, kid.name) not in done:
                ordered.append((kid, kid.name, False))
        for file_name in files:
            if (False, file_name) not in done:
                done.add((False, file_name))
                ordered.append((None, file_name, False))
        # 3. the variable directories. Two written alike are one segment, the first: see `taken_twice`.
        written: dict = {}
        for kid in kids:
            if kid.variable:
                written.setdefault(kid.rendered(), kid)
        ordered.extend((kid, kid.name, False) for kid in written.values())
        early = [n for n in secret.directories if n not in by_name and any(t.fullmatch(n) for t in taken)]     # else looked into
        written_early = [re.escape(n) for n in early]
        result = []
        for pattern, name, is_required in ordered:
            if pattern is None and is_glob(name):           # a glob of one entry: a variable file segment, its regex the glob's
                result.append(segment(names.SEGMENT_TYPE_FILE, _name_segments(name)[0], False, True))
            elif pattern is None:
                result.append(segment(names.SEGMENT_TYPE_FILE, name, is_required, False))
            else:
                if pattern.variable and early and pattern is next(k for k in kids if k.variable):
                    result.append(never_judged(names.SEGMENT_TYPE_DIRECTORY, written_early))
                entry = segment(names.SEGMENT_TYPE_DIRECTORY, pattern.rendered(), is_required, pattern.variable)
                if not pattern.variable and name in secret.directories:
                    entry["children"] = []
                elif pattern.id not in unwritable and (taken_twice(pattern, kids)
                                                      or not all(surely_covers(*pair) for pair in above(pattern, parent))):
                    not_inside(pattern.id, 11)
                    entry["children"] = []
                else:
                    entry["children"] = children(pattern.id, ancestors + (parent,))
                result.append(entry)
        ignored_folders = unjudged + [re.escape(n) for n in secret.directories if n not in by_name]
        for segment_type, ignored in ((names.SEGMENT_TYPE_DIRECTORY, [rx for rx in ignored_folders if rx not in written_early]),
                                      (names.SEGMENT_TYPE_FILE, unjudged + secret.files)):
            if ignored:
                result.append(never_judged(segment_type, ignored))
        # Egeria names a segment by its path, without saying file or directory: two written alike would be one element.
        folder_names = {s[names.NAME_PATTERN] for s in result if s[names.SEGMENT_TYPE] == names.SEGMENT_TYPE_DIRECTORY}
        for s in result:
            text = s[names.NAME_PATTERN]
            if s[names.SEGMENT_TYPE] == names.SEGMENT_TYPE_FILE and text in folder_names:
                s[names.NAME_PATTERN] = re.sub(r"^\{(\w+)", r"{\1_file", text) if text.startswith("{") else "{file:" + re.escape(text) + "}"
        return result

    segments = children(".", ())
    for where, hidden_names in missed.items():
        out.not_carried.append({"gap": 10, "item": f"a file named {', '.join(hidden_names)} {where.words}", "what": MISSED_WORDS,
                                "files": list(hidden_names), "folders": list(where.folders)})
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
