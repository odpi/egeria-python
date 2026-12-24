# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Rules that can't be checked are listed (grammar.uncheckable_rules): a folder is given only the patterns that the `dirs` of its parent's allowed_only
items name, so a rule about any other pattern is skipped. It was skipped without a word, and a missing required file went unreported."""
from . import _paths
import copy

import pytest
import yaml

from pyegeria.layout.profiles import load_profile
from pyegeria.layout.recognize import Recognizer

pytestmark = pytest.mark.unit

C = {"basis": "convention", "confidence": "high", "evidence": "synthetic"}
HEAD = {"version": "0.1.0", "status": "proposed", "applies_to": "any", "roles": ["component"], "relevance": {"primary": ["component"]}, "rules": []}
N = {"n": {"regex": "[0-9]+"}}
BOX = {"id": "PG-box", "pattern": "box={n}", "tokens": N, **C}
AGAIN = {**BOX, "id": "PG-box-again"}
TOP = {"id": "AO-top", "under": ".", "dirs": ["PG-box"], **C}
BASE = {"profile_id": "base-a", **HEAD, "path_grammar": [BOX], "allowed_only": [TOP, {"id": "AO-box", "under": ["PG-box"], "files": ["a.csv"], **C}]}


def extension(pattern: str, **more) -> dict:
    return {"profile_id": "ext-a", "extends": ["base-a"], **HEAD, "required": [{"id": "RQ-b", "of": pattern, "path": "b.csv", **C}],
            "allowed_only": [{"id": "AO-b", "under": [pattern], "files": ["b.csv"], **C}], **more}


def check(tmp_path, profile_id: str, files: list, *docs) -> dict:
    """The conformance block of a check of `files`, and its findings as (path, status, rule id)."""
    for d in docs:
        (tmp_path / f"{d['profile_id']}.yaml").write_text(yaml.safe_dump(copy.deepcopy(d)), encoding="utf-8")
    result = Recognizer(load_profile(profile_id, search_dirs=[tmp_path])).conformance(sorted(files))
    return {**result, "said": [(f["path"], f["status"], f["rule_id"]) for f in result["_findings"]]}


LISTED = [{"rule_id": "RQ-b", "kind": "required", "patterns": ["PG-box-again"]}, {"rule_id": "AO-b", "kind": "allowed_only", "patterns": ["PG-box-again"]}]


@pytest.mark.parametrize("files, score, said", [
    (["box=1/a.csv"], 1.0, []),
    (["box=1/a.csv", "box=1/b.csv"], 0.666667, [("box=1/b.csv", "unexpected", "AO-box")]),
])
def test_a_repeated_pattern_no_dirs_names_is_listed_and_the_score_stays(tmp_path, files, score, said):
    r = check(tmp_path, "ext-a", files, BASE, extension("PG-box-again", path_grammar=[AGAIN]))
    assert r["uncheckable_rules"] == LISTED
    assert (r["score"], r["said"]) == (score, said)


@pytest.mark.parametrize("ext", [
    extension("PG-box"),
    {**extension("PG-box-again", path_grammar=[AGAIN]), "allowed_only": [{"id": "AO-top2", "under": ".", "dirs": ["PG-box-again"], **C},
                                                                       {"id": "AO-b", "under": ["PG-box-again"], "files": ["b.csv"], **C}]},
], ids=["the-base's-own-id", "the-pattern-placed-too"])
def test_nothing_is_listed_when_the_rules_apply(tmp_path, ext):
    absent = check(tmp_path, "ext-a", ["box=1/a.csv"], BASE, ext)
    there = check(tmp_path, "ext-a", ["box=1/a.csv", "box=1/b.csv"], BASE, ext)
    assert "uncheckable_rules" not in absent and "uncheckable_rules" not in there
    assert absent["said"] == [("box=1/b.csv", "missing", "RQ-b")] and there["said"] == []


def test_a_base_that_is_right_only_once_extended_loads_and_the_extension_lists_nothing(tmp_path):
    base = {**BASE, "allowed_only": [BASE["allowed_only"][1]]}          # says what a box holds, not where a box goes
    ext = {"profile_id": "ext-a", "extends": ["base-a"], **HEAD, "allowed_only": [TOP]}
    alone = check(tmp_path, "base-a", ["box=1/a.csv"], base, ext)
    assert alone["uncheckable_rules"] == [{"rule_id": "AO-box", "kind": "allowed_only", "patterns": ["PG-box"]}]
    extended = check(tmp_path, "ext-a", ["box=1/x.csv"], base, ext)
    assert "uncheckable_rules" not in extended and extended["said"] == [("box=1/x.csv", "unexpected", "AO-box")]


PLACES = [("b_{n}", False), ("a_{n}/b_{n2}", True), ("a_{n}/c/b_{n2}", False)]


@pytest.mark.parametrize("pattern, placed", PLACES, ids=[p for p, _ in PLACES])
def test_a_pattern_is_placed_only_one_level_below_the_folder_that_names_it(tmp_path, pattern, placed):
    tokens = {t: N["n"] for t in ("n", "n2") if "{%s}" % t in pattern}
    doc = {"profile_id": "alone", **HEAD,
           "path_grammar": [{"id": "PG-a", "pattern": "a_{n}", "tokens": N, **C}, {"id": "PG-b", "pattern": pattern, "tokens": tokens, **C}],
           "required": [{"id": "RQ-b", "of": "PG-b", "path": "readme.md", **C}],
           "allowed_only": [{"id": "AO-top", "under": ".", "dirs": ["PG-a"], **C}, {"id": "AO-a", "under": ["PG-a"], "dirs": ["PG-b"], **C}]}
    r = check(tmp_path, "alone", ["a_1/b_1/x.csv"], doc)
    assert (("a_1/b_1/readme.md", "missing", "RQ-b") in r["said"]) is placed           # what the check really looked at
    assert r.get("uncheckable_rules") == (None if placed else [{"rule_id": "RQ-b", "kind": "required", "patterns": ["PG-b"]}])


def test_a_pattern_placed_at_the_right_level_too_is_not_listed(tmp_path):
    doc = {"profile_id": "alone", **HEAD, "path_grammar": [BOX, {"id": "PG-b", "pattern": "b_{n}", "tokens": N, **C}],
           "required": [{"id": "RQ-b", "of": "PG-b", "path": "readme.md", **C}],
           "allowed_only": [{"id": "AO-top", "under": ".", "dirs": ["PG-box", "PG-b"], **C}, {"id": "AO-box", "under": ["PG-box"], "dirs": ["PG-b"], **C}]}
    r = check(tmp_path, "alone", ["b_1/x.csv"], doc)
    assert "uncheckable_rules" not in r and ("b_1/readme.md", "missing", "RQ-b") in r["said"]


def test_a_pattern_placed_only_below_an_unreachable_one_is_listed(tmp_path):
    inner = {"id": "PG-in", "pattern": "box={n}/in", "tokens": N, **C}
    doc = {"profile_id": "alone", **HEAD, "path_grammar": [BOX, inner],
           "required": [{"id": "RQ-top", "path": "readme.md", **C}, {"id": "RQ-in", "of": "PG-in", "path": "c.csv", **C}],
           "states": [{"id": "ST-in", "of": "PG-in", "name": "open", "absent": "done.txt", **C}],
           "allowed_only": [{"id": "AO-top", "under": ".", "files": ["readme.md"], **C}, {"id": "AO-box", "under": ["PG-box"], "dirs": ["PG-in"], **C}]}
    r = check(tmp_path, "alone", ["readme.md", "box=1/in/x.csv"], doc)
    assert [(x["rule_id"], x["kind"], x["patterns"]) for x in r["uncheckable_rules"]] == [
        ("RQ-in", "required", ["PG-in"]), ("AO-box", "allowed_only", ["PG-box"]), ("ST-in", "states", ["PG-in"])]


def test_an_allowed_only_item_with_one_reachable_folder_is_not_listed(tmp_path):
    doc = {**BASE, "path_grammar": [BOX, AGAIN], "allowed_only": [TOP, {"id": "AO-box", "under": ["PG-box", "PG-box-again"], "files": ["a.csv"], **C}]}
    assert "uncheckable_rules" not in check(tmp_path, "base-a", ["box=1/a.csv"], doc)


RAW = {"id": "PG-raw", "pattern": "raw_{n}", "tokens": N, **C}
OUT = {"id": "PG-out", "pattern": "out_{n}", "tokens": N, "match_of": "PG-raw", **C}
PAIR_FILES = ["raw_1/a.csv", "out_1/a.csv", "out_2/a.csv"]


def pair(dirs: list) -> dict:
    return {"profile_id": "pair", **HEAD, "path_grammar": [RAW, OUT],
            "allowed_only": [{"id": "AO-top", "under": ".", **({"dirs": dirs} if dirs else {"files": ["x.csv"]}), "not_checked": ["raw_*", "out_*"], **C}]}


@pytest.mark.parametrize("dirs, unmatched, listed", [
    (["PG-raw", "PG-out"], ["out_2"], None),
    (["PG-raw"], [], "PG-out"),                    # the pairing was skipped without a word
    (["PG-out"], ["out_1", "out_2"], "PG-raw"),    # raw_1 is there, and no folder can be given its pattern
    ([], [], "PG-out"),
], ids=["both-placed", "itself-not-placed", "its-pair-not-placed", "neither-placed"])
def test_a_pairing_that_cannot_be_checked_is_listed(tmp_path, dirs, unmatched, listed):
    r = check(tmp_path, "pair", PAIR_FILES, pair(dirs))
    assert [f for f, _s, rule in r["said"] if rule == "PG-out"] == unmatched
    assert r.get("uncheckable_rules") == ([{"rule_id": "PG-out", "kind": "match_of", "patterns": [listed]}] if listed else None)


def test_an_extension_that_repeats_a_pattern_with_match_of_is_listed(tmp_path):
    ext = {"profile_id": "ext-a", "extends": ["pair"], **HEAD, "path_grammar": [{**OUT, "id": "PG-out-again"}]}
    r = check(tmp_path, "ext-a", PAIR_FILES, pair(["PG-raw", "PG-out"]), ext)
    assert r["uncheckable_rules"] == [{"rule_id": "PG-out-again", "kind": "match_of", "patterns": ["PG-out-again"]}]
    assert r["said"] == [("out_2", "unexpected", "PG-out")]


def test_an_unreachable_pattern_that_no_rule_uses_is_not_listed(tmp_path):
    assert "uncheckable_rules" not in check(tmp_path, "base-a", ["box=1/a.csv"], {**BASE, "path_grammar": [BOX, AGAIN]})


@pytest.mark.parametrize("path", sorted(_paths.PROFILES.glob("*.yaml")), ids=lambda p: p.stem)
def test_no_shipped_layout_has_a_rule_that_cannot_be_checked(path):
    p = load_profile(path.stem)
    from pyegeria.layout.grammar import uncheckable_rules
    assert uncheckable_rules(p.path_grammar, p.allowed_only, p.required, p.states) == []
