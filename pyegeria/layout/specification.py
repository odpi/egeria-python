# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Translate the conformance part of a layout profile into an Egeria folder layout specification (model 0583).

The result is a small graph, :class:`Translation`, that pyegeria.layout.publish writes through the Data Designer view
service. Its parts are plain dicts:

    segments  {key, segmentType, namePattern, [artifactRole, category, tokenSeparator, keySeparator]}
              one PathSegmentSpecification each. ``key`` is the segment's path, which also makes its qualifiedName
              (the specification's, ``::``, then the path; directories end in ``/``). A segment is declared once and
              placed in every folder its rule names.
    rules     {kind: allowed | required | unchecked, folder: a segment key or "." (the top folder), segment, label,
              [multiple, whenAbsent, whenPresent, forEachTokens, category]}
    tokens    {segment, field, tokenName, position, [tokenKey, optional, whenTokenName, whenValues,
              requiredWhenTokenName, requiredWhenValues]}
    fields    {key, displayName, [regex, values, isNullable]}: a DataField each, with a DataClass when it has a regex
              or values
    content   {segment, label, fields: [field keys]}: a DataStructure each
    extends   profile ids of the bases with conformance items of their own (each is its own specification)

How the profile keys are carried:

  * ``path_grammar``: a directory segment per pattern, its last level as the name pattern, and ``yields`` (what such
    a folder is) as its ``artifactRole``. A token's regex is written
    inline (``{n:regex}``; ``values`` as an alternation), so two patterns can give one token different regexes, and
    every token is also linked (PathSegmentToken) to the profile's data field for that token name: a token shared with
    a folder above, or with a file name, then has to have the same value.
  * ``allowed_only``: an AllowedPathSegment from each ``under`` folder to each directory pattern and file (a glob is a
    file segment ``{file:<regex>}``, ``multiple``); ``not_checked``: an UncheckedPathSegment to a directory segment
    and a file segment for each name or glob. Names that start with a dot are left out: Egeria never looks at them
    unless a pattern there starts with a dot, and writing one would make it look at all of them.
  * ``required``: a RequiredPathSegment, with ``whenAbsent``, ``whenPresent``, ``forEachTokens`` and ``category``. A
    required name the folder does not allow gets a segment of its own: a folder when a path pattern of the profile says
    it is one, and otherwise a file, listed in ``read_as_files`` (``path`` may mean either). A folder with requirements
    and no allowed set is open (only its requirements are checked).
  * ``for_each``: Egeria compares what the folders of one rule hold, by the tokens of the required segment itself, and
    reports it missing from every folder when no folder has it. So a ``for_each`` item is carried only when its tokens
    are all the tokens above the pattern's last level (one folder for each of their values), with the last level's own
    tokens as ``forEachTokens``, and only when the names a folder may hold instead can be listed: they become
    ``whenAbsent``, so that a tree that uses the other form is not reported. Any other is gap 5.
  * ``name_grammar``: a file segment per folder it is allowed in (``tokenSeparator`` ``_``, ``keySeparator`` ``-``),
    with a token per entity, per suffix set and per extension set (keys below). An entity bound to a folder token is
    required where the folder has that token and left out where it has not.
  * ``content_checks``: a DataStructure on the file's segment, one data field per field (``isNullable`` false; a regex
    as the data class's pattern). An ``unreadable`` check needs nothing.
  * ``extends``: listed; a base with conformance items is published as its own specification and linked. A profile that
    places a name in a folder where one it extends places it too is refused, and so are two extended profiles that do:
    Egeria gives each entry to one segment, so the other profile's rule would report the entry as missing. A rule of a
    profile about a folder that one it extends describes is refused too: Egeria keeps each profile's folders apart, so
    it can't check such a rule.
  * the hide rules of the profile and its bases: what they hide in a folder is unchecked there.

Data field keys: ``token:<name>``, ``suffix:<token value>`` (or ``suffix``), ``extension`` and
``extension:<suffix>``, ``content:<file>:<field>``. Egeria reads one data field on two segments of a path as "the same
value in both". So segments share a token's field only where the profile says that: the pattern repeats the token
above its last level, or a name grammar binds an entity to it. Any other segment that uses the same token name has a
field of its own, ``token:<name>@<segment key>``; the first keeps ``token:<name>``.

What is not carried is in ``not_carried`` ({gap, item, what}), and a folder whose allowed set is left out, so that
Egeria checks only its requirements, is in ``not_judged`` (``.`` or the pattern's path):

  * 5: manifest reading, structural rules, a requirement below another folder (``path`` with ``/``), a ``for_each`` item
    Egeria would judge differently (above), a required name the
    profile also accepts as the other kind of entry, and a content check other than a regex or not empty. A required
    name the profile lists as an allowed file or a fixed folder is that kind, even where a ``not_checked`` glob would
    also accept the other kind (a folder called ``dataset_description.json``);
  * 9: a regex Java and Python would read differently: that pattern or glob is left out, and the folder that allows
    it is not judged;
  * 10: a hide rule that names and places cannot say (its folder is not judged when it is about one kind of folder),
    and a file hidden in most folders of a kind but shown in some;
  * 11: a folder that two path patterns describe differently (Egeria judges a folder by one segment): not judged.

A path pattern whose token never matches (``(?!)``, a misnamed catch-all) is left out without a note: Egeria reports
an entry with the fixed text of an allowed pattern that does not match it as MISNAMED itself.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterator, Mapping, Optional

from pyegeria.core import egeria_layout_names as names
from pyegeria.core.directory_layout import LayoutTemplateError, compile_name_pattern
from pyegeria.core.directory_layout_overlap import may_share_a_name, surely_covers
from pyegeria.core.directory_layout_regex import shared_regex_problem
from pyegeria.layout.grammar import is_glob
from pyegeria.layout.hidden import HiddenNames, HideRules
from pyegeria.layout.profiles import glob_to_regex
from pyegeria.layout.translate import NEVER_MATCHES, _Pattern, _token_regex

CONFORMANCE_KEYS = ("path_grammar", "allowed_only", "required", "name_grammar", "content_checks")
_UNCARRIED_KEYS = ("manifest_reading", "structural_rules")
_TOKEN = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
TOP = names.TOP_FOLDER

GAP_WORDS = {
    5: "a check Egeria's layouts do not have",
    9: "a regex Java and Python would read differently",
    10: "files the profile hides, which Egeria may report",
    11: "a folder that two path patterns describe differently",
}
#: What is not carried of a folder whose allowed set is left out.
NOT_JUDGED_WORDS = "Egeria checks only the requirements of this folder"
#: What is not carried where the profile shows a file that its layout must accept.
MISSED_WORDS = "Egeria does not report it there; the profile's own check does"

#: Positions of tokens in a name start here. Egeria counts positions from 1; 0 means "no position set"
#: (OpenMetadataProperty.POSITION), and its survey orders tokens by position, ascending (LayoutSegment), so a token
#: at 0 would come before the others.
FIRST_POSITION = 1
TOKEN_SEPARATOR = "_"
KEY_SEPARATOR = "-"


@dataclass
class Translation:
    """A profile's conformance part as an Egeria folder layout specification (see the module docstring)."""

    profile_id: str
    version: str
    applies_to: Optional[list] = None
    segments: list = field(default_factory=list)
    rules: list = field(default_factory=list)
    tokens: list = field(default_factory=list)
    fields: list = field(default_factory=list)
    content: list = field(default_factory=list)
    extends: list = field(default_factory=list)
    not_carried: list = field(default_factory=list)
    not_judged: list = field(default_factory=list)
    #: The profile's own description, published first (see description()).
    profile_description: str = ""
    #: {item, name} of each required ``path`` that the profile doesn't say is a file or a folder: carried as a file.
    read_as_files: list = field(default_factory=list)

    @property
    def publishable(self) -> bool:
        """False when nothing would be checked: an empty specification would score 100%, which reads as "conforms"."""
        return bool(self.rules)

    @property
    def gaps(self) -> list:
        return sorted({n["gap"] for n in self.not_carried})

    @property
    def qualified_name(self) -> str:
        return specification_qualified_name(self.profile_id, self.version)

    def segment_qualified_name(self, key: str) -> str:
        return f"{self.qualified_name}::{key}"

    def description(self) -> str:
        """The published description: the profile's own, what it was translated from, the required names read as files,
        and last what is not carried (the Portal shows what comes before " Not carried: " as the description)."""
        own = " ".join(self.profile_description.split())
        if own and own[-1] not in ".!?":
            own += "."
        head = f"{own} Translated from layout profile {self.profile_id} {self.version}.".strip()
        if self.read_as_files:
            head += " Checked as files: " + "; ".join(f"{n['name']} ({n['item']})" for n in self.read_as_files) + "."
        if not self.not_carried:
            return head
        return head + " Not carried: " + "; ".join(
            f"{n['item']} (gap {n['gap']}: {n['what']})" for n in self.not_carried) + "."

    def additional_properties(self) -> dict:
        """String values only, as Egeria's additionalProperties holds them."""
        return {"sourceProfile": self.profile_id, "sourceVersion": self.version,
                "notCarried": "; ".join(f"gap {n['gap']}: {n['item']}" for n in self.not_carried)}

    def segment(self, key: str) -> dict:
        return next(s for s in self.segments if s["key"] == key)


def specification_qualified_name(profile_id: str, version: str) -> str:
    """``DataFolderLayoutSpecification::<profile id>::<version>``: two versions of a profile never collide."""
    return f"{names.SPECIFICATION_QN_PREFIX}{profile_id}::{version}"


def _refuse(reason: str) -> None:
    raise LayoutTemplateError(None, context={"caller_method": "profile_to_specification"},
                              additional_info={"reason": f"profile_to_specification: {reason}"})


def _glob_regex(name: str) -> str:
    return glob_to_regex(name)[1:-1]


def _alike(name_pattern: str) -> str:
    """A name pattern without the names of its tokens, which do not change what it matches."""
    return re.sub(r"\{[A-Za-z_][A-Za-z0-9_]*:", "{:", name_pattern)


def _placed_names(t: Translation) -> dict:
    """(folder, segment type, name) -> (the name as written, its rule's label), for each name the translation places."""
    patterns = {s["key"]: s[names.NAME_PATTERN] for s in t.segments}

    def folder(key: str) -> tuple:
        levels = [] if key == TOP else key.rstrip("/").split("/")
        return tuple(_alike(patterns.get("/".join(levels[:i + 1]) + "/", level)) for i, level in enumerate(levels))

    out: dict = {}
    for rule in t.rules:
        if rule["kind"] != "unchecked":
            segment = t.segment(rule["segment"])
            where = (folder(rule["folder"]), segment[names.SEGMENT_TYPE], _alike(segment[names.NAME_PATTERN]))
            out.setdefault(where, (rule["segment"].rstrip("/").rpartition("/")[2], rule["folder"], rule[names.LABEL]))
    return out


def _refuse_names_placed_twice(out: Translation, profile: Mapping, extended: Mapping[str, Mapping]) -> None:
    """Refuse a name that two profiles of the set (the profile and every one it extends, at any depth) place in the
    same folder. A profile reached twice is one profile."""
    placed = {where: (out.profile_id, *what) for where, what in _placed_names(out).items()}
    pending, seen = list(profile.get("extends") or []), {out.profile_id}
    while pending:
        base = extended[pending.pop(0)]
        if base["profile_id"] in seen:
            continue
        seen.add(base["profile_id"])
        pending.extend(base.get("extends") or [])
        if not any(base.get(k) for k in CONFORMANCE_KEYS):
            continue
        for where, what in _placed_names(_Builder(base, extended).build()).items():
            owner, name, folder, label = placed.setdefault(where, (base["profile_id"], *what))
            if owner != base["profile_id"]:
                _refuse(f"{label} and {what[2]} both place {name} in "
                        f"{'the top folder' if folder == TOP else folder}. Egeria would match it to one of them and "
                        f"report it missing for the other: leave it out of "
                        f"{owner if owner == out.profile_id else 'one of them'}")


def _check_extended(profile: Mapping, extended: Mapping[str, Mapping]) -> list:
    """The bases in the `extends` chain that have conformance items of their own (published as their own
    specifications). Every profile in the chain must be supplied: nothing is assumed about one that was not."""
    pending, seen, out = list(profile.get("extends") or []), set(), []
    while pending:
        profile_id = pending.pop(0)
        if profile_id in seen:
            continue
        seen.add(profile_id)
        base = extended.get(profile_id)
        if base is None:
            _refuse(f"{profile['profile_id']} extends {profile_id}, which was not supplied in `extended`")
        if any(base.get(k) for k in CONFORMANCE_KEYS) and profile_id in (profile.get("extends") or []):
            out.append(profile_id)
        pending.extend(base.get("extends") or [])
    return out


def profile_to_specification(profile: Mapping, extended: Optional[Mapping[str, Mapping]] = None) -> Translation:
    """Translate a profile's conformance part (see the module docstring).

    `profile` is the parsed profile. When it has ``extends``, `extended` maps each extended profile id to its parsed
    dict. Raises LayoutTemplateError (a ValueError) when the profile cannot be translated as it stands: nothing
    partial is produced.
    """
    if not isinstance(profile, Mapping) or not profile.get("profile_id") or not profile.get("version"):
        _refuse("a profile is a dict with at least profile_id and version")
    bases = _check_extended(profile, extended or {})
    try:
        out = _Builder(profile, extended or {}).build()
        _refuse_names_placed_twice(out, profile, extended or {})
    except (KeyError, TypeError, AttributeError) as exc:
        _refuse(f"{profile['profile_id']}: the profile is not in the expected shape ({type(exc).__name__}: {exc})")
    out.extends = bases
    return out


class _Builder:
    def __init__(self, profile: Mapping, extended: Mapping[str, Mapping]):
        self.profile, self.extended = profile, extended
        applies = profile.get("applies_to")
        self.out = Translation(str(profile["profile_id"]), str(profile["version"]),
                               ([str(applies)] if isinstance(applies, str) else [str(a) for a in applies])
                               if applies else None, profile_description=str(profile.get("description") or ""))
        self.patterns: dict = {}            # id -> _Pattern
        self.values: dict = {}              # id -> {token: its listed values, or None when it has a regex}
        self.same: dict = {}                # (segment key, token) -> another one with the same value (see root)
        self.token_regexes: dict = {}       # (segment key, token) -> the regex of its data class
        self.yields: dict = {}              # id -> what a folder of the pattern is (its artifactRole)
        self.bad_patterns: set = set()      # left out for gap 9
        self.left_out: set = set()          # left out for gap 2 or 9
        self.allowed: dict = {}             # folder ("." or a pattern id) -> {"dirs": [(id, rule)], ...}
        self.unwritable: dict = {}          # folder -> gap of an entry it allows that cannot be written
        self.required: dict = {}            # folder -> [(raw required)]
        self.grammars: dict = {}            # name grammar id -> raw
        self.folder_paths: dict = {TOP: ""}  # folder -> its path ("" for the top), as placed
        self.placed: dict = {}              # segment key -> the folders it is placed in
        self.fields: dict = {}              # key -> field dict
        self.segment_by_folder_name: dict = {}   # (folder, segmentType, name) -> segment key
        self.hide = HideRules(profile, extended)
        self.hidden: dict = {}
        self.missed: dict = {}

    # --- notes ---------------------------------------------------------------------------------------------
    def skip(self, gap: int, item: str, what: Optional[str] = None) -> None:
        note = {"gap": gap, "item": item, "what": what or GAP_WORDS[gap]}
        if note not in self.out.not_carried:
            self.out.not_carried.append(note)

    def not_inside(self, folder: str, gap: int) -> None:
        path = TOP if folder == TOP else self.pattern_path(folder)
        if path not in self.out.not_judged:
            self.out.not_judged.append(path)
            self.skip(gap, f"{folder} contents", NOT_JUDGED_WORDS)

    # --- reading the profile -------------------------------------------------------------------------------
    def pattern_path(self, pattern_id: str) -> str:
        return "/".join(self.patterns[pattern_id].levels) + "/"

    def base_patterns(self) -> Iterator[tuple]:
        """(profile id, raw path pattern) of every profile this one extends, at any depth, each profile once."""
        pending, seen = list(self.profile.get("extends") or []), {self.out.profile_id}
        while pending:
            profile_id = pending.pop(0)
            if profile_id in seen:
                continue
            seen.add(profile_id)
            base = self.extended[profile_id]
            for raw in base.get("path_grammar") or []:
                yield profile_id, raw
            pending.extend(base.get("extends") or [])

    def refuse_rule_in_base(self, rule: str, folder: str, base: str, still: str = "") -> None:
        _refuse(f"{self.out.profile_id}: {rule} is about {folder}, a folder that {base} describes, and "
                f"{self.out.profile_id} extends {base}. Egeria can't check a rule of one layout inside a folder of "
                f"another. To publish it, write one layout that has the rules of both{still}")

    def refuse_folder_of_base(self, rule: str, pattern_id: str) -> None:
        """Refuse `rule` when `pattern_id` is a path pattern of a profile this one extends."""
        for base, raw in self.base_patterns():
            if raw["id"] == pattern_id:
                self.refuse_rule_in_base(rule, f"{pattern_id} ({raw['pattern']})", base,
                                         ". A check with pyegeria or Resource Explorer still uses the rule")

    def refuse_copied_folders(self) -> None:
        """Refuse the rules about a pattern that no allowed_only item places, when it repeats a folder that an extended
        profile describes, or is below one: they would be left out with nothing said."""
        rules = [(k, f"allowed_only {r['id']}") for r in self.profile.get("allowed_only") or []
                 for k in (r["under"] if isinstance(r["under"], list) else [r["under"]])]
        rules += [(r["of"], f"required {r['id']}") for r in self.profile.get("required") or [] if r.get("of")]
        for pattern_id, rule in rules:
            own = self.patterns.get(pattern_id)
            if own is None or pattern_id in self.folder_paths:
                continue
            for base, raw in self.base_patterns():
                levels = raw["pattern"].split("/")
                theirs = {t: _token_regex(v) for t, v in (raw.get("tokens") or {}).items()}
                if len(levels) <= len(own.levels) and all(
                        may_share_a_name(_Pattern("", [a], own.tokens).rendered(), _Pattern("", [b], theirs).rendered())
                        for a, b in zip(own.levels, levels)):
                    self.refuse_rule_in_base(rule, f"{pattern_id} ({'/'.join(own.levels)})", base)

    def read(self) -> None:
        for raw in self.profile.get("path_grammar") or []:
            tokens = {t: _token_regex(v) for t, v in (raw.get("tokens") or {}).items()}
            pattern = _Pattern(raw["id"], raw["pattern"].split("/"), tokens)
            if NEVER_MATCHES in tokens.values():
                self.left_out.add(pattern.id)
                continue
            if raw.get("match_of"):
                self.skip(5, f"{pattern.id} match_of {raw['match_of']}",
                          f"Egeria does not check that each folder has its partner, a folder of {raw['match_of']} "
                          "with the same token values")
            bad = [t for t, rx in tokens.items() if shared_regex_problem(rx)]
            if bad:
                self.skip(9, f"{pattern.id} ({', '.join(bad)})")
                self.left_out.add(pattern.id)
                self.bad_patterns.add(pattern.id)
                continue
            pattern.rendered()                      # refuses a token the pattern does not define
            self.patterns[pattern.id] = pattern
            self.yields[pattern.id] = raw.get("yields")
            self.values[pattern.id] = {t: v.get("values") for t, v in (raw.get("tokens") or {}).items()}
        self.grammars = {g["id"]: g for g in self.profile.get("name_grammar") or []}
        for raw in self.profile.get("allowed_only") or []:
            under = raw["under"] if isinstance(raw["under"], list) else [raw["under"]]
            unknown = [d for d in raw.get("dirs") or [] if d not in self.patterns and d not in self.left_out]
            unknown += [g for g in raw.get("name_grammar") or [] if g not in self.grammars]
            for pattern_id in [f for f in under if f != TOP] + unknown:
                if pattern_id not in self.patterns and pattern_id not in self.left_out:
                    self.refuse_folder_of_base(f"allowed_only {raw['id']}", pattern_id)
            unknown += [f for f in under if f != TOP and f not in self.patterns and f not in self.left_out]
            if unknown:
                _refuse(f"{raw['id']} names items the profile does not define: {', '.join(unknown)}")
            for glob in [g for key in ("files", "not_checked") for g in raw.get(key) or []
                         if is_glob(g) and not g.startswith(".") and shared_regex_problem(_glob_regex(g))]:
                self.skip(9, f"{raw['id']} glob {glob}")
                for folder in under:
                    self.unwritable.setdefault(folder, 9)
            for folder in under:
                entry = self.allowed.setdefault(folder, {"dirs": [], "files": [], "not_checked": [], "grammars": []})
                if any(d in self.bad_patterns for d in raw.get("dirs") or []):
                    self.unwritable.setdefault(folder, 9)
                entry["dirs"].extend((d, raw["id"]) for d in raw.get("dirs") or [] if d in self.patterns)
                entry["files"].extend((f, raw["id"]) for f in raw.get("files") or [])
                entry["not_checked"].extend((n, raw["id"]) for n in raw.get("not_checked") or [])
                entry["grammars"].extend((g, raw["id"]) for g in raw.get("name_grammar") or [])
        for raw in self.profile.get("required") or []:
            folder = raw.get("of") or TOP
            if raw.get("for_each") and not (raw.get("path") or raw.get("file")):
                if raw["of"] not in self.patterns:
                    self.refuse_folder_of_base(f"required {raw['id']}", raw["of"])
                    _refuse(f"required {raw['id']} names a path pattern the profile does not define: {raw['of']}")
                self.required.setdefault(("for_each", raw["of"]), []).append(raw)
                continue
            if folder != TOP and folder not in self.patterns:
                self.refuse_folder_of_base(f"required {raw['id']}", folder)
                _refuse(f"required {raw['id']} names a path pattern the profile does not define: {folder}")
            name = raw.get("path") or raw.get("file")
            if not name:
                _refuse(f"required {raw['id']} has a form that is not translated")
            if "/" in name:
                self.skip(5, raw["id"])
                continue
            self.required.setdefault(folder, []).append(raw)
        for key in _UNCARRIED_KEYS:
            if self.profile.get(key):
                self.skip(5, key)
        if self.hide.any:
            self.skip(10, "a folder that holds only hidden files")

    # --- segments --------------------------------------------------------------------------------------------
    def add_segment(self, key: str, segment_type: str, name_pattern: str, **more) -> str:
        if not any(s["key"] == key for s in self.out.segments):
            seg = {"key": key, names.SEGMENT_TYPE: segment_type, names.NAME_PATTERN: name_pattern}
            seg.update({k: v for k, v in more.items() if v is not None})
            self.out.segments.append(seg)
        return key

    def add_rule(self, kind: str, folder: str, segment: str, rule_id: str, **more) -> None:
        rule = {"kind": kind, "folder": folder, "segment": segment, names.LABEL: f"{self.out.profile_id}:{rule_id}"}
        rule.update({k: v for k, v in more.items() if v is not None})
        if rule not in self.out.rules:
            self.out.rules.append(rule)

    def add_field(self, key: str, display_name: str, **more) -> str:
        if key not in self.fields:
            self.fields[key] = {"key": key, names.DISPLAY_NAME: display_name}
            self.out.fields.append(self.fields[key])
        for k, v in more.items():
            if v is None:
                continue
            if k in self.fields[key] and self.fields[key][k] != v:
                _refuse(f"data field {key} would be given two {k}s: {self.fields[key][k]!r} and {v!r}")
            self.fields[key][k] = v
        return key

    def add_token(self, segment: str, field_key: str, token_name: str, position: int, **more) -> None:
        token = {"segment": segment, "field": field_key, names.TOKEN_NAME: token_name, names.POSITION: position}
        token.update({k: v for k, v in more.items() if v is not None})
        if token not in self.out.tokens:                    # a folder is walked once for each folder it is in
            self.out.tokens.append(token)

    # --- tokens that mean the same value -----------------------------------------------------------------------
    def root(self, use: tuple) -> tuple:
        while use in self.same:
            use = self.same[use]
        return use

    def share(self, use: tuple, token: str, levels: list, chain: tuple) -> None:
        """`use` has the value `token` has in each of `levels` that names it; `chain` are the folders of those levels."""
        for level, folder in zip(levels, chain):
            if token in _TOKEN.findall(level) and token in _TOKEN.findall(self.patterns[folder].name):
                above, mine = self.root((self.pattern_path(folder), token)), self.root(use)
                if above != mine:
                    self.same[mine] = above

    def token_fields(self) -> None:
        """Give each token that is still named by its use its data field: one for all uses with the same value."""
        keys: dict = {}
        for token in self.out.tokens:
            if isinstance(token["field"], tuple):
                first, name = self.root(token["field"])
                if (first, name) not in keys:
                    plain = f"token:{name}"
                    keys[first, name] = plain if plain not in keys.values() else f"{plain}@{token['segment']}"
                token["field"] = self.add_field(keys[first, name], name,
                                                regex=self.token_regexes.get(token["field"]))

    def file_key(self, folder: str, name: str) -> str:
        """A file segment's path: its first folder's path, then its name."""
        return f"{self.folder_paths[folder]}{name}"

    def directory_segment(self, pattern: _Pattern, chain: tuple) -> str:
        key = self.pattern_path(pattern.id)
        for token in dict.fromkeys(_TOKEN.findall(pattern.name)):
            self.share((key, token), token, pattern.levels[:-1], chain)
        if not any(s["key"] == key for s in self.out.segments):
            self.add_segment(key, names.SEGMENT_TYPE_DIRECTORY, pattern.rendered(),
                             **{names.ARTIFACT_ROLE: self.yields.get(pattern.id)})
            for position, token in enumerate(dict.fromkeys(_TOKEN.findall(pattern.name)), FIRST_POSITION):
                self.add_token(key, (key, token), token, position)
        return key

    # --- the walk --------------------------------------------------------------------------------------------
    def hidden_in(self, folder: str) -> HiddenNames:
        if folder not in self.hidden:
            levels = [] if folder == TOP else [_Pattern("", [x], self.patterns[folder].tokens).rendered()
                                               for x in self.patterns[folder].levels]
            found = self.hide.inside([(x, compile_name_pattern(x, "profile_to_specification")) for x in levels])
            self.hidden[folder] = found
            for name, where in found.missed:
                self.missed.setdefault(where, {})[name] = None
            for rule, local in dict.fromkeys(found.problems):
                if local:
                    self.unwritable.setdefault(folder, 10)
                self.skip(10, f"hide rule {rule}")
        return self.hidden[folder]

    def allows_more(self, other: _Pattern, kid: _Pattern) -> bool:
        """A folder of both patterns may hold an entry that the allowed set of `kid` does not have."""
        if other.id not in self.allowed or kid.id not in self.allowed:
            return False
        a, b = self.allowed[other.id], self.allowed[kid.id]
        return other.id in self.unwritable or any(
            {x for x, _ in a[k]} - {x for x, _ in b[k]} for k in ("dirs", "files", "not_checked", "grammars"))

    def taken_twice(self, kid: _Pattern, kids: list) -> bool:
        """Egeria would judge a folder by `kid` that another pattern takes too and allows more in."""
        rivals = [k for k in kids if k is not kid]
        return any(self.allows_more(k, kid) and may_share_a_name(kid.rendered(), k.rendered()) for k in rivals)

    def above(self, kid: _Pattern, folder: str) -> list:
        if folder == TOP:
            return []
        mine, theirs = ([_Pattern("", [x], p.tokens).rendered() for x in p.levels]
                        for p in (kid, self.patterns[folder]))
        return [(a, b) for a, b in zip(mine, theirs) if a != b]

    def walk(self, folder: str, ancestors: tuple) -> None:
        if folder in ancestors:
            _refuse(f"path pattern {folder} is allowed below itself")
        allowed = self.allowed.get(folder)
        secret = self.hidden_in(folder) if allowed else HiddenNames()
        closed = allowed is not None and folder not in self.unwritable
        if allowed is not None and folder in self.unwritable:
            self.not_inside(folder, self.unwritable[folder])
        depth = 1 if folder == TOP else len(self.patterns[folder].levels) + 1
        kids = []
        if allowed:
            for d, _ in allowed["dirs"]:
                if d == folder or d in ancestors:
                    _refuse(f"path pattern {d} is allowed below itself")
            kids = [self.patterns[d] for d, _ in dict.fromkeys(allowed["dirs"])
                    if len(self.patterns[d].levels) == depth
                    and all(may_share_a_name(*pair) for pair in self.above(self.patterns[d], folder))]
        needed = self.required_folders(folder)
        kids += needed
        # This folder's own entries first, so that a segment several folders share takes its key from the highest.
        placed = []
        for kid in kids:
            key = self.directory_segment(kid, (ancestors + (folder,))[1:])
            self.folder_paths.setdefault(kid.id, key)
            self.placed.setdefault(key, []).append(folder)
            if closed and kid not in needed:
                rule_id = next(r for d, r in allowed["dirs"] if d == kid.id)
                self.add_rule("allowed", self.folder_key(folder), key, rule_id, multiple=True if kid.variable else None)
            if not kid.variable and kid.name in secret.directories:
                continue                                    # hidden by the profile: accepted, never looked into
            if self.taken_twice(kid, kids) or not all(surely_covers(*pair) for pair in self.above(kid, folder)):
                self.not_inside(kid.id, 11)
                self.unwritable.setdefault(kid.id, 11)
            placed.append(kid)
        if allowed:
            self.files(folder, allowed, closed)
            self.unchecked(folder, allowed, secret, {k.name for k in kids if not k.variable})
            for grammar_id, rule_id in dict.fromkeys(allowed["grammars"]):
                self.name_grammar(folder, self.grammars[grammar_id], rule_id, closed, (ancestors + (folder,))[1:])
        for kid in placed:
            self.walk(kid.id, ancestors + (folder,))
        self.requirements(folder, {k.name: k for k in kids if not k.variable})

    def kinds_allowed(self, folder: str) -> tuple:
        """(names that may be either kind, names of files, name patterns of folders) `folder` allows, as regexes."""
        allowed = self.allowed.get(folder) or {}
        either, files = ([_glob_regex(n) if is_glob(n) else re.escape(n) for n, _ in allowed.get(key, [])]
                         for key in ("not_checked", "files"))
        dirs = [compile_name_pattern(self.patterns[d].rendered(), "profile_to_specification")
                for d, _ in allowed.get("dirs", [])]
        return either, files, dirs

    def required_folders(self, folder: str) -> list:
        """The path patterns that say a required name of `folder` is a folder, where no allowed_only item says what the
        name is."""
        parent = [] if folder == TOP else self.patterns[folder].levels
        either, files, dirs = self.kinds_allowed(folder)
        found = {}
        for raw in self.required.get(folder, []):
            name = raw.get("path")
            if not name or any(re.fullmatch(rx, name) for rx in either + files) or any(rx.fullmatch(name) for rx in dirs):
                continue
            for p in self.patterns.values():
                if p.name == name and len(p.levels) == len(parent) + 1 and all(
                        may_share_a_name(*pair) for pair in self.above(p, folder)):
                    found.setdefault(name, p)
        return list(found.values())

    def folder_key(self, folder: str) -> str:
        return TOP if folder == TOP else self.pattern_path(folder)

    def files(self, folder: str, allowed: dict, closed: bool) -> None:
        for name, rule_id in dict.fromkeys(allowed["files"]):
            if name.startswith("."):
                continue
            if is_glob(name):
                rx = _glob_regex(name)
                if shared_regex_problem(rx):
                    continue
                key = self.add_segment(self.shared_file_key(folder, name, rule_id), names.SEGMENT_TYPE_FILE,
                                       "{file:" + rx + "}")
                multiple = True
            else:
                key = self.add_segment(self.shared_file_key(folder, name, rule_id), names.SEGMENT_TYPE_FILE, name)
                multiple = None
            self.segment_by_folder_name[(folder, names.SEGMENT_TYPE_FILE, name)] = key
            if closed:
                self.add_rule("allowed", self.folder_key(folder), key, rule_id, multiple=multiple)

    def shared_file_key(self, folder: str, name: str, rule_id: str) -> str:
        """One segment for a file an allowed_only item names, however many folders it is under: the key of its first
        folder's placement."""
        remembered = self.__dict__.setdefault("_file_keys", {})
        return remembered.setdefault((rule_id, name), self.file_key(folder, name))

    def unchecked(self, folder: str, allowed: dict, secret: HiddenNames, fixed_dirs: set) -> None:
        entries = [(n, r) for n, r in dict.fromkeys(allowed["not_checked"]) if not n.startswith(".")]
        writes = []                                          # (segmentType, name pattern, written name, rule id)
        for name, rule_id in entries:
            if is_glob(name):
                rx = _glob_regex(name)
                if shared_regex_problem(rx):
                    continue
                pattern = "{unchecked:" + rx + "}"
            else:
                pattern = name
            writes.append((names.SEGMENT_TYPE_DIRECTORY, pattern, name, rule_id))
            writes.append((names.SEGMENT_TYPE_FILE, pattern, name, rule_id))
        for name in secret.directories:
            if name not in fixed_dirs and not name.startswith("."):
                writes.append((names.SEGMENT_TYPE_DIRECTORY, name, name, "hidden"))
        for rx in secret.files:
            writes.append((names.SEGMENT_TYPE_FILE, "{hidden:" + rx + "}", "{hidden:" + rx + "}", "hidden"))
        for segment_type, pattern, written, rule_id in writes:
            suffix = "/" if segment_type == names.SEGMENT_TYPE_DIRECTORY else ""
            remembered = self.__dict__.setdefault("_unchecked_keys", {})
            key = remembered.setdefault((rule_id, segment_type, written),
                                        f"{self.folder_paths[folder]}{written}{suffix}")
            self.add_segment(key, segment_type, pattern)
            self.add_rule("unchecked", self.folder_key(folder), key, rule_id)

    def name_grammar(self, folder: str, grammar: Mapping, rule_id: str, closed: bool,
                     chain: tuple) -> None:
        """A file segment for the grammar in this folder: an entity bound to a folder token is in it only where the
        folder has that token."""
        folder_tokens = set() if folder == TOP else {t for level in self.patterns[folder].levels
                                                     for t in _TOKEN.findall(level)}
        entities = [e for e in grammar["entities"] if e.get("token") is None or e["token"] in folder_tokens]
        shown = "".join((TOKEN_SEPARATOR if i else "") + f"{e['key']}{KEY_SEPARATOR}<label>" if e.get("token")
                        else f"[{TOKEN_SEPARATOR if i else ''}{e['key']}{KEY_SEPARATOR}<label>]"
                        for i, e in enumerate(entities))
        name_pattern = f"{shown}{TOKEN_SEPARATOR}<suffix><extension>"     # only shown in violations
        key = self.add_segment(self.file_key(folder, "{" + grammar["id"] + "}"), names.SEGMENT_TYPE_FILE, name_pattern,
                               **{names.TOKEN_SEPARATOR: TOKEN_SEPARATOR, names.KEY_SEPARATOR: KEY_SEPARATOR})
        if closed:
            self.add_rule("allowed", self.folder_key(folder), key, rule_id, multiple=True)
        default_label = grammar.get("label")
        position = FIRST_POSITION
        for entity in entities:
            token = entity.get("token") or entity["key"]
            # An entity bound to no folder token is one field for the grammar, in every folder it is allowed in.
            use = (key if entity.get("token") else f"{{{grammar['id']}}}", token)
            if entity.get("token"):
                self.share(use, token, self.patterns[folder].levels, chain)
            self.token_regexes[use] = self.checked_regex(entity.get("label", default_label),
                                                         f"{grammar['id']} entity {entity['key']}")
            required_for = list(entity.get("required_for") or [])
            self.add_token(key, use, token, position, **{
                names.TOKEN_KEY: entity["key"],
                names.OPTIONAL: None if entity.get("token") else True,
                names.REQUIRED_WHEN_TOKEN_NAME: "suffix" if required_for else None,
                names.REQUIRED_WHEN_VALUES: required_for or None})
            position += 1
        suffixes = grammar["suffixes"]
        if isinstance(suffixes, list):
            self.add_token(key, self.add_field("suffix", "suffix", values=list(suffixes)), "suffix", position)
        else:
            for value, listed in suffixes["values"].items():
                self.add_token(key, self.add_field(f"suffix:{value}", f"suffix ({value})", values=list(listed)),
                               "suffix", position, **{names.WHEN_TOKEN_NAME: suffixes["by_token"],
                                                      names.WHEN_VALUES: [str(value)]})
        position += 1
        extensions = grammar["extensions"]
        if isinstance(extensions, list):                # the short form: the same extensions after every suffix
            extensions = {"default": extensions}
        self.add_token(key, self.add_field("extension", "extension", values=list(extensions.get("default") or [])),
                       "extension", position)
        for suffix, listed in (extensions.get("by_suffix") or {}).items():
            self.add_token(key, self.add_field(f"extension:{suffix}", f"extension ({suffix})", values=list(listed)),
                           "extension", position, **{names.WHEN_TOKEN_NAME: "suffix", names.WHEN_VALUES: [suffix]})

    def checked_regex(self, regex: Optional[str], where: str) -> Optional[str]:
        if regex is not None and shared_regex_problem(regex):
            _refuse(f"{where}: the regex {regex!r} is read differently by Java and Python")
        return regex

    def requirements(self, folder: str, fixed_dirs: dict) -> None:
        allowed = self.allowed.get(folder) or {"files": [], "not_checked": []}
        either, file_rx, _ = self.kinds_allowed(folder)
        files_here = {n for n, _ in allowed["files"]}
        variable_dirs = [compile_name_pattern(self.patterns[d].rendered(), "profile_to_specification")
                         for d, _ in allowed.get("dirs", []) if d in self.patterns and self.patterns[d].variable]
        for raw in self.required.get(folder, []):
            name = raw.get("path") or raw.get("file")
            kid = fixed_dirs.get(name)
            listed = kid is not None or name in files_here     # the profile says which kind it is
            other_kind = (any(re.fullmatch(rx, name) for rx in file_rx) if kid is not None
                          else any(rx.fullmatch(name) for rx in variable_dirs))
            if other_kind or (not listed and any(re.fullmatch(rx, name) for rx in either)):
                self.skip(5, raw["id"])                     # the profile accepts a file or a folder here
                continue
            if kid is not None:
                key = self.pattern_path(kid.id)
            else:
                key = self.segment_by_folder_name.get((folder, names.SEGMENT_TYPE_FILE, name))
                if key is None:
                    key = self.add_segment(self.file_key(folder, name), names.SEGMENT_TYPE_FILE, name)
                    self.segment_by_folder_name[(folder, names.SEGMENT_TYPE_FILE, name)] = key
                    if raw.get("path") and not any(re.fullmatch(rx, name) for rx in file_rx):
                        self.out.read_as_files.append({"item": raw["id"], "name": name})
            self.add_rule("required", self.folder_key(folder), key, raw["id"], **self.conditions(raw))
        for (kind, pattern_id), raws in [(k, v) for k, v in self.required.items()
                                         if isinstance(k, tuple) and k[1] in self.patterns]:
            key = self.pattern_path(pattern_id)
            if self.placed.get(key) and folder in self.placed[key]:
                for raw in raws:
                    self.for_each(folder, key, raw)

    def for_each(self, folder: str, key: str, raw: Mapping) -> None:
        """A `for_each` item, where Egeria judges it as the profile does (see the module docstring)."""
        pattern = self.patterns[raw["of"]]
        above = {t for level in pattern.levels[:-1] for t in _TOKEN.findall(level)}
        own = [t for t in dict.fromkeys(_TOKEN.findall(pattern.name))]
        instead = self.names_instead(folder, raw["of"])
        if set(raw["for_each"]) != above or above & set(own) or not own or not instead:
            self.skip(5, raw["id"])
            return
        self.skip(5, f"{raw['id']} in some folders", f"Egeria does not ask it of a folder that holds one of: "
                                                     f"{', '.join(instead)}")
        self.add_rule("required", self.folder_key(folder), key, raw["id"],
                      **{**self.conditions(raw), names.FOR_EACH_TOKENS: own, names.WHEN_ABSENT: instead})

    def names_instead(self, folder: str, pattern_id: str) -> list:
        """The names of what `folder` may hold instead of a folder of the pattern: its other folders and the names it
        does not check. Empty when one of the other folders has a name that cannot be listed."""
        allowed = self.allowed.get(folder) or {"dirs": [], "not_checked": []}
        out: list = []
        for other in [self.patterns[d] for d, _ in dict.fromkeys(allowed["dirs"]) if d != pattern_id]:
            listed = [other.name]
            for token in dict.fromkeys(_TOKEN.findall(other.name)):
                values = self.values[other.id].get(token)
                if not values:
                    return []
                listed = [name.replace(f"{{{token}}}", str(v)) for name in listed for v in values]
            out += listed
        if not out:
            return []
        return list(dict.fromkeys(out + [n for n, _ in allowed["not_checked"] if not is_glob(n) and n[0] != "."]))

    def conditions(self, raw: Mapping) -> dict:
        absent = raw.get("when_absent")
        return {names.WHEN_ABSENT: ([absent] if isinstance(absent, str) else list(absent)) if absent else None,
                names.WHEN_PRESENT: raw.get("when_present"),
                names.CATEGORY: raw.get("category")}

    def content_checks(self) -> None:
        by_file: dict = {}
        for raw in self.profile.get("content_checks") or []:
            by_file.setdefault(raw["file"], []).append(raw)
        for file_name, checks in by_file.items():
            key = file_name if any(s["key"] == file_name for s in self.out.segments
                                   if s[names.SEGMENT_TYPE] == names.SEGMENT_TYPE_FILE) else None
            if key is None:
                for raw in checks:
                    self.skip(5, raw["id"])
                continue
            fields = []
            for raw in checks:
                if raw.get("unreadable"):
                    continue                    # Egeria reports an unreadable file whenever there are checks
                check = raw.get("check") or {}
                if set(check) - {"regex", "non_empty"} or not raw.get("field"):
                    self.skip(5, raw["id"])
                    continue
                regex = self.checked_regex(check.get("regex"), raw["id"]) if "regex" in check else None
                fields.append(self.add_field(f"content:{file_name}:{raw['field']}", raw["field"], regex=regex,
                                             **{names.IS_NULLABLE: False}))
            if fields:
                self.out.content.append({"segment": key, names.LABEL: f"{self.out.profile_id}:content:{file_name}",
                                         "fields": list(dict.fromkeys(fields))})

    def build(self) -> Translation:
        self.read()
        if not any(self.profile.get(k) for k in CONFORMANCE_KEYS):
            return self.out
        self.walk(TOP, ())
        self.token_fields()
        self.refuse_copied_folders()
        for key in [k for k in self.required if isinstance(k, str) and k != TOP and k not in self.folder_paths]:
            _refuse(f"required items of {key}, which no allowed_only item places in the layout")
        self.content_checks()
        for where, hidden_names in self.missed.items():
            self.out.not_carried.append({"gap": 10, "item": f"a file named {', '.join(hidden_names)} {where.words}",
                                         "what": MISSED_WORDS, "files": list(hidden_names),
                                         "folders": list(where.folders)})
        keys = [s["key"] for s in self.out.segments]
        duplicates = sorted({k for k in keys if keys.count(k) > 1})
        if duplicates:
            _refuse(f"two segments would have the same qualified name: {', '.join(duplicates)}")
        return self.out
