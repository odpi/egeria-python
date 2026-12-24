# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""The layout format's definition (layout-profile-1.json) and pyegeria's loader must agree: the same keys and allowed
values, and the same answer to a layout with one thing changed. What only the loader can find is listed here by name."""
from . import _paths  # noqa: F401
import copy
import re

import jsonschema
import pytest
import yaml

from pyegeria.layout import format_page, grammar, profiles
from pyegeria.layout.profiles import SHIPPED_DIR, ProfileError, parse_profile

SCHEMA = format_page.load_schema()
DEFS = SCHEMA["$defs"]
CHECK = jsonschema.Draft202012Validator(SCHEMA)

# Every key of the parts the definition describes, in every form they take.
LAYOUT = yaml.safe_load("""
schema_version: 1
profile_id: river-watch
version: "0.1.0"
status: proposed
applies_to: any
description: River readings
extends: []
roles: [component, docs]
relevance: {primary: [component], supporting: [docs], hidden: []}
rules: []
path_grammar:
  - {id: PG-station, pattern: "station-{station}", tokens: {station: {regex: "[0-9]+"}}, yields: station, basis: convention, confidence: high, evidence: e, tuned_on: [here]}
  - {id: PG-year, pattern: "station-{station}/{year}", tokens: {station: {regex: "[0-9]+"}, year: {values: ["2025", "2026"]}}, basis: convention, confidence: high, evidence: e}
  - {id: PG-lab, pattern: "lab/{station}", tokens: {station: {regex: "[0-9]+"}}, match_of: PG-station, basis: convention, confidence: high, evidence: e}
required:
  - {id: RQ-readme, path: docs/README.md, category: standard, basis: convention, confidence: high, evidence: e, tuned_on: [here]}
  - {id: RQ-file, of: PG-year, path: readings.csv, when_present: raw/log.txt, when_absent: "closed*", basis: convention, confidence: high, evidence: e}
  - {id: RQ-either, of: PG-year, path: notes.md, when_absent: ["closed*", "empty"], basis: convention, confidence: high, evidence: e}
  - {id: RQ-years, of: PG-year, for_each: [year], basis: convention, confidence: high, evidence: e}
allowed_only:
  - {id: AO-top, under: ".", dirs: [PG-station], files: [README.md, "*.txt"], not_checked: [.DS_Store], basis: convention, confidence: high, evidence: e, tuned_on: [here]}
  - {id: AO-years, under: [PG-station], dirs: [PG-year], basis: convention, confidence: high, evidence: e}
""")


def loads(doc) -> bool:
    try:
        parse_profile(copy.deepcopy(doc), "test")
        return True
    except ProfileError:
        return False


def test_the_definition_is_a_valid_schema_and_the_layout_with_every_key_passes_both():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)
    assert list(CHECK.iter_errors(LAYOUT)) == []
    assert loads(LAYOUT)


@pytest.mark.parametrize("path", sorted(SHIPPED_DIR.glob("*.yaml")), ids=lambda p: p.stem)
def test_every_shipped_layout_passes_the_definition(path):
    assert [e.message for e in CHECK.iter_errors(yaml.safe_load(path.read_text(encoding="utf-8")))] == []


@pytest.mark.parametrize("item, required, optional", [
    ("path_pattern", grammar.PG_KEYS, grammar.PG_OPTIONAL),
    ("required_path", grammar.RQ_KEYS, grammar.RQ_OPTIONAL),
    ("allowed_only", grammar.AO_KEYS, grammar.AO_OPTIONAL),
])
def test_the_keys_are_the_loaders(item, required, optional):
    assert set(DEFS[item]["properties"]) == {*required, *optional}
    assert set(DEFS[item]["required"]) == set(required)
    assert DEFS[item]["additionalProperties"] is False


def test_the_header_and_the_allowed_values_are_the_loaders():
    props = SCHEMA["properties"]
    assert set(props) == set(profiles.TOP_KEYS)
    header = {k: v for k, v in LAYOUT.items() if k not in profiles.GRAMMAR_LISTS}
    assert {k for k in header if not loads({x: v for x, v in header.items() if x != k})} == set(SCHEMA["required"])
    assert props["schema_version"]["enum"] == list(profiles.SCHEMA_VERSIONS)
    assert props["status"]["enum"] == list(profiles.STATUSES)
    assert props["applies_to"]["enum"] == list(profiles.APPLIES_TO)
    assert props["roles"]["items"]["enum"] == list(profiles.ROLES)
    assert list(props["relevance"]["properties"]) == list(profiles.RELEVANCES)
    assert all(v["items"]["enum"] == list(profiles.ROLES) for v in props["relevance"]["properties"].values())
    assert DEFS["basis"]["enum"] == list(profiles.BASES)
    assert DEFS["confidence"]["enum"] == list(profiles.CONFIDENCES)
    assert DEFS["required_path"]["properties"]["category"]["enum"] == list(grammar.CATEGORIES)
    assert DEFS["id"]["pattern"] == profiles.RULE_ID.pattern
    assert props["profile_id"]["pattern"] == props["extends"]["items"]["pattern"] == profiles.SLUG.pattern
    assert props["version"]["pattern"] == profiles.SEMVER.pattern


# What each place is tried with: wrong kinds, empty ones, and text that some places take and others don't.
TRIED = (None, "", " ", 0, 1, True, [], [""], ["a", "a"], ["a/b"], {}, {"x": 1}, "a", "a b", "a/b", "/a", "a/", "a//b", "../a", "..",
         ".", "a/./b", "{a}", "{", "*", "A.b-1", "-a", "1.2.3", "1.2", ["*"], [1], [None], [["a"]])


def places(node, path=()):
    yield path
    for key, value in (node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ()):
        yield from places(value, (*path, key))


def at(doc, path):
    for key in path:
        doc = doc[key]
    return doc


def changed():
    """The layout with one thing changed: every key taken out, an unknown key added, every value replaced."""
    for path in places(LAYOUT):
        value = at(LAYOUT, path)
        if isinstance(value, dict):
            for key in value:
                doc = copy.deepcopy(LAYOUT)
                del at(doc, path)[key]
                yield f"{path} without {key}", path + (key,), doc
            doc = copy.deepcopy(LAYOUT)
            at(doc, path)["not-a-key"] = {"regex": "a"}
            yield f"{path} with an unknown key", path, doc
        if path:
            for new in TRIED:
                doc = copy.deepcopy(LAYOUT)
                at(doc, path[:-1])[path[-1]] = copy.deepcopy(new)
                yield f"{path} = {new!r}", path, doc


def test_the_definition_refuses_nothing_that_loads():
    """Except values that load only because an empty value counts as "nothing written"."""
    wrong = [what for what, path, doc in changed() if path[:1] != ("rules",) and loads(doc) and not CHECK.is_valid(doc)]
    assert wrong == [f"('extends',) = {v!r}" for v in ("", 0, {})]


# A change the loader refuses and the definition passes must be about one of these: what a JSON Schema can't say.
ONLY_THE_LOADER = re.compile(
    r"bad regex|does not compile|the defined tokens|token is used twice|not a path_grammar id|nor a path_grammar id|not a name_grammar id|"
    r"not another path_grammar id|shares no token|are not tokens of|ids must be unique|is not in this profile's roles|is listed under|"
    r"no profiles directory was given|extends cycle")


def test_what_only_the_loader_refuses_is_known():
    unknown = []
    for what, _, doc in changed():
        if CHECK.is_valid(doc):
            try:
                parse_profile(copy.deepcopy(doc), "test")
            except ProfileError as exc:
                if not ONLY_THE_LOADER.search(str(exc)):
                    unknown.append((what, str(exc)))
    assert unknown == []


def item(kind, **keys):
    return {kind: [*LAYOUT[kind], {"id": "NEW", "basis": "convention", "confidence": "high", "evidence": "e", **keys}]}


@pytest.mark.parametrize("change", [
    item("required"),                                                                  # neither path nor of
    item("required", of="PG-year"),                                                    # of alone
    item("required", path="a", for_each=["year"]),
    item("required", of="PG-year", path="a", for_each=["year"]),
    item("required", path="a", when_present="b"),
    item("required", of="PG-year", for_each=["year"], when_absent="b"),
    item("required", of="PG-year", path="a", when_absent=["a/b"]),
    item("allowed_only", under="."),                                                   # allows nothing
    item("allowed_only", under=".", not_checked=["a"]),
    item("path_grammar", pattern="{a}", tokens={"a": {"regex": "a", "values": ["a"]}}),
    item("path_grammar", pattern="{a b}", tokens={}),
    item("path_grammar", pattern="{a}", tokens={"a": {"values": ["a/b"]}}),
])
def test_both_refuse_what_doesnt_go_together(change):
    doc = {**LAYOUT, **change}
    assert not loads(doc)
    assert not CHECK.is_valid(doc)


ONE_MISTAKE_EACH = (
    [item("path_grammar", pattern="{a}", tokens={"a": {"regex": "["}})],
    [item("path_grammar", pattern="{a}", tokens={}), item("path_grammar", pattern="a", tokens={"a": {"regex": "a"}}),
     item("path_grammar", pattern="{a}/{a}", tokens={"a": {"regex": "a"}})],
    [item("required", of="NONE", path="a"), item("allowed_only", under="NONE", files=["a"]), item("allowed_only", under=".", dirs=["NONE"]),
     item("allowed_only", under=".", name_grammar=["NONE"]), item("path_grammar", pattern="a", tokens={}, match_of="NONE"), {"extends": ["none"]}],
    [{"extends": ["river-watch"]}, {"extends": ["other"]}],
    [item("path_grammar", pattern="a", tokens={}, match_of="NEW"), item("path_grammar", pattern="a", tokens={}, match_of="PG-station")],
    [item("required", of="PG-year", for_each=["other"])],
    [item("required", path="a", id="PG-year")],
    [{"relevance": {"primary": ["source"]}}, {"relevance": {"primary": ["component"], "hidden": ["component"]}}],
)


REFUSED_WITH = ("bad regex", "defined tokens|used twice in the pattern", "not a path_grammar id|nor a path_grammar id|not a name_grammar id|not another|not found|no profile",
                "extends cycle", "not another path_grammar id|shares no token", "are not tokens of", "must be unique", "not in this profile's roles|is listed under")


@pytest.mark.parametrize("mistake, changes, words", zip(format_page.LOADER_ONLY, ONE_MISTAKE_EACH, REFUSED_WITH, strict=True))
def test_the_page_is_right_about_what_only_the_loader_finds(mistake, changes, words, tmp_path):
    (tmp_path / "other.yaml").write_text(yaml.safe_dump({**LAYOUT, "profile_id": "other", "extends": ["river-watch"]}))
    for change in changes:
        doc = {**LAYOUT, **change}
        assert CHECK.is_valid(doc), (mistake, change)
        (tmp_path / "river-watch.yaml").write_text(yaml.safe_dump(doc))
        with pytest.raises(ProfileError, match=words):
            profiles.load_profile("river-watch", tmp_path)


def test_the_committed_page_is_current(tmp_path):
    assert format_page.main(["--check"]) == 0, "run python -m pyegeria.layout.format_page and commit the result"
    old = tmp_path / "page.md"
    old.write_text("old")
    assert format_page.main(["--check", "--page", str(old)]) == 1
