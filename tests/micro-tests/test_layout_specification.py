# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""profile_to_specification: a layout profile as an Egeria folder layout specification (model 0583)."""
from __future__ import annotations

import copy
import re
from pathlib import Path

import pytest
import yaml

from pyegeria.core import egeria_layout_names as names
from pyegeria.core.directory_layout import LayoutTemplateError
from pyegeria.layout.specification import TOP, profile_to_specification

PROFILES_DIR = Path(__file__).resolve().parents[2] / "pyegeria" / "layout" / "profiles"
ANCHOR_FREE_SUBJECT = "(?!emptyroom(?![a-zA-Z0-9]))[a-zA-Z0-9]+"


def _load(profile_id: str) -> dict:
    return yaml.safe_load((PROFILES_DIR / f"{profile_id}.yaml").read_text())


EXTENDED = {"generic-relevance": _load("generic-relevance")}


def _translate(profile_id: str, change=None):
    profile = _load(profile_id)
    if change:
        change(profile)
    return profile_to_specification(profile, EXTENDED)


def _bids_without_the_anchor(profile: dict) -> None:
    subject = next(p for p in profile["path_grammar"] if p["id"] == "PG-subject")
    subject["tokens"]["sub"]["regex"] = ANCHOR_FREE_SUBJECT


@pytest.fixture(scope="module")
def bids():
    return _translate("bids-dataset", _bids_without_the_anchor)


def _rules(t, kind=None, folder=None, segment=None):
    return [r for r in t.rules if (kind is None or r["kind"] == kind) and (folder is None or r["folder"] == folder)
            and (segment is None or r["segment"] == segment)]


def _tokens(t, segment):
    return [x for x in t.tokens if x["segment"] == segment]


# --- names --------------------------------------------------------------------------------------------------------

def test_the_specification_is_named_by_profile_and_version(bids):
    assert bids.qualified_name == "DataFolderLayoutSpecification::bids-dataset::0.1.1"
    assert bids.segment_qualified_name("sub-{sub}/") == bids.qualified_name + "::sub-{sub}/"


def test_every_segment_key_is_unique_and_directories_end_in_a_slash(bids):
    keys = [s["key"] for s in bids.segments]
    assert len(keys) == len(set(keys))
    for s in bids.segments:
        assert s["key"].endswith("/") == (s[names.SEGMENT_TYPE] == names.SEGMENT_TYPE_DIRECTORY), s


def test_every_rule_label_starts_with_the_profile_id(bids):
    assert bids.rules and all(r[names.LABEL].startswith("bids-dataset:") for r in bids.rules)
    assert all(c[names.LABEL].startswith("bids-dataset:") for c in bids.content)


def test_every_rule_and_token_names_a_segment_and_field_that_exist(bids):
    keys = {s["key"] for s in bids.segments}
    folders = {k for k in keys if k.endswith("/")} | {TOP}
    assert all(r["segment"] in keys and r["folder"] in folders for r in bids.rules)
    fields = {f["key"] for f in bids.fields}
    assert all(x["segment"] in keys and x["field"] in fields for x in bids.tokens)


# --- path grammar -------------------------------------------------------------------------------------------------

def test_path_patterns_become_directory_segments_with_their_last_level(bids):
    seg = bids.segment("sub-{sub}/ses-{ses}/{datatype}/")
    assert seg[names.SEGMENT_TYPE] == names.SEGMENT_TYPE_DIRECTORY
    name = seg[names.NAME_PATTERN]
    assert name.startswith("{datatype:") and set(name[len("{datatype:"):-1].split("|")) == {"anat", "func", "dwi", "fmap"}
    assert bids.segment("sub-{sub}/")[names.NAME_PATTERN] == "sub-{sub:" + ANCHOR_FREE_SUBJECT + "}"


def test_each_path_token_is_linked_to_one_data_field_per_token_name(bids):
    for key, token in [("sub-{sub}/", "sub"), ("sub-{sub}/ses-{ses}/", "ses"), ("sub-{sub}/{datatype}/", "datatype")]:
        [link] = _tokens(bids, key)
        assert (link["field"], link[names.TOKEN_NAME], link[names.POSITION]) == (f"token:{token}", token, 1)   # positions count from 1


def test_variable_folders_may_appear_many_times_and_fixed_ones_once():
    t = _translate("cae-sweep")
    allowed = _rules(t, "allowed")
    variable = [r for r in allowed if "{" in t.segment(r["segment"])[names.NAME_PATTERN]]
    assert variable and all(r.get(names.MULTIPLE) is True for r in variable)
    fixed = [r for r in allowed if "{" not in t.segment(r["segment"])[names.NAME_PATTERN]]
    assert fixed and all(names.MULTIPLE not in r for r in fixed)


def test_a_misnamed_catch_all_is_left_out_without_a_note():
    for profile_id in ("cae-sweep", "fea-sweep", "lakehouse-partitions"):
        t = _translate(profile_id)
        assert not any("(?!)" in s[names.NAME_PATTERN] for s in t.segments), profile_id
        assert 2 not in t.gaps, profile_id


def test_values_tokens_become_alternations():
    t = _translate("fea-sweep")
    patterns = [s[names.NAME_PATTERN] for s in t.segments if s[names.SEGMENT_TYPE] == names.SEGMENT_TYPE_DIRECTORY]
    assert any(re.search(r"\{\w+:\w+(\|\w+)+\}", p) for p in patterns), patterns


def test_a_regex_java_reads_differently_leaves_the_folder_open():
    """As shipped, the BIDS subject regex has an anchor: gap 9, and the top folder keeps only its requirements."""
    t = _translate("bids-dataset")
    assert {"gap": 9, "item": "PG-subject (sub)", "what": "a regex Java and Python would read differently"} \
        in t.not_carried
    assert t.not_judged == [TOP]
    assert not _rules(t, "allowed", TOP)
    assert {r[names.LABEL] for r in _rules(t, "required", TOP)} >= {"bids-dataset:RQ-readme", "bids-dataset:RQ-changes"}
    assert not any("emptyroom$" in s[names.NAME_PATTERN] for s in t.segments)


# --- allowed, unchecked, dot-names ---------------------------------------------------------------------------------

def test_the_top_folder_allows_the_listed_files(bids):
    allowed = {r["segment"] for r in _rules(bids, "allowed", TOP)}
    assert {"dataset_description.json", "README", "participants.tsv", "sub-{sub}/"} <= allowed


def test_not_checked_names_and_globs_are_unchecked_as_either_kind(bids):
    unchecked = {r["segment"] for r in _rules(bids, "unchecked", TOP)}
    assert {"derivatives/", "derivatives", "*.json/", "*.json"} <= unchecked
    assert bids.segment("*.json")[names.NAME_PATTERN] == r"{unchecked:[^/]*\.json}"


def test_names_that_start_with_a_dot_are_left_out(bids):
    assert not any(s[names.NAME_PATTERN].startswith(".") for s in bids.segments)
    assert not any(s["key"].rsplit("/", 2)[-1].startswith(".") or s["key"].startswith(".") for s in bids.segments)


def test_what_the_hide_rules_hide_is_unchecked(bids):
    hidden = {r["segment"] for r in _rules(bids, "unchecked", TOP) if r[names.LABEL] == "bids-dataset:hidden"}
    assert "node_modules/" in hidden and any(k.startswith("{hidden:") for k in hidden)


# --- required --------------------------------------------------------------------------------------------------------

def test_required_files_point_at_the_allowed_segment(bids):
    [rule] = _rules(bids, "required", TOP, "dataset_description.json")
    assert rule[names.LABEL] == "bids-dataset:RQ-dataset-description"
    [rule] = _rules(bids, "required", TOP, "README")
    assert rule[names.CATEGORY] == "study-consistency"


def test_for_each_requirements_carry_their_tokens(bids):
    [session] = [r for r in bids.rules if r[names.LABEL] == "bids-dataset:RQ-session"]
    assert (session["kind"], session["folder"], session["segment"]) == \
        ("required", "sub-{sub}/", "sub-{sub}/ses-{ses}/")
    assert session[names.FOR_EACH_TOKENS] == ["sub"]


def test_when_absent_and_when_present_are_carried():
    t = _translate("cae-sweep")
    raw = {r["id"]: r for r in _load("cae-sweep")["required"]}
    conditioned = [r for r in t.rules if r["kind"] == "required" and names.WHEN_ABSENT in r]
    assert conditioned
    for rule in conditioned:
        source = raw[rule[names.LABEL].split(":", 1)[1]]
        absent = source["when_absent"]
        assert rule[names.WHEN_ABSENT] == ([absent] if isinstance(absent, str) else absent)
        assert rule.get(names.WHEN_PRESENT) == source.get("when_present")
    [status] = [r for r in _translate("fea-sweep").rules if r[names.LABEL] == "fea-sweep:RQ-case-status"]
    assert (status[names.WHEN_PRESENT], status["kind"]) == ("job.frd", "required")


def test_a_requirement_below_another_folder_is_not_carried():
    t = _translate("cae-sweep")
    below = [r["id"] for r in _load("cae-sweep")["required"] if "/" in (r.get("path") or "")]
    assert below
    for rule_id in below:
        assert {"gap": 5, "item": rule_id, "what": "a check Egeria's layouts do not have"} in t.not_carried
        assert not [r for r in t.rules if r[names.LABEL] == f"cae-sweep:{rule_id}"]


# --- name grammar ----------------------------------------------------------------------------------------------------

NG_DIR = "sub-{sub}/ses-{ses}/{datatype}/{NG-bids}"


def test_the_name_grammar_is_a_file_segment_in_each_folder_it_is_allowed_in(bids):
    seg = bids.segment(NG_DIR)
    assert (seg[names.TOKEN_SEPARATOR], seg[names.KEY_SEPARATOR]) == ("_", "-")
    [allowed] = _rules(bids, "allowed", "sub-{sub}/ses-{ses}/{datatype}/", NG_DIR)
    assert allowed[names.MULTIPLE] is True
    assert bids.segment("sub-{sub}/{datatype}/{NG-bids}")


def test_entities_bound_to_folder_tokens_link_the_folder_fields(bids):
    by_name = {x[names.TOKEN_NAME]: x for x in _tokens(bids, NG_DIR) if x[names.TOKEN_NAME] not in
               ("suffix", "extension")}
    assert by_name["sub"]["field"] == "token:sub" and names.OPTIONAL not in by_name["sub"]
    assert by_name["ses"]["field"] == "token:ses" and by_name["ses"][names.TOKEN_KEY] == "ses"
    assert by_name["run"][names.OPTIONAL] is True
    assert [x[names.POSITION] for x in by_name.values()] == list(range(1, len(by_name) + 1))
    # no session folder above: no ses entity in the name
    assert "ses" not in {x[names.TOKEN_NAME] for x in _tokens(bids, "sub-{sub}/{datatype}/{NG-bids}")}


def test_required_for_becomes_required_when_the_suffix_is_one_of_them(bids):
    [task] = [x for x in _tokens(bids, NG_DIR) if x[names.TOKEN_NAME] == "task"]
    grammar = next(g for g in _load("bids-dataset")["name_grammar"] if g["id"] == "NG-bids")
    entity = next(e for e in grammar["entities"] if e["key"] == "task")
    assert task[names.OPTIONAL] is True
    assert task[names.REQUIRED_WHEN_TOKEN_NAME] == "suffix"
    assert task[names.REQUIRED_WHEN_VALUES] == list(entity["required_for"])


def test_suffixes_depend_on_the_datatype_and_extensions_on_the_suffix(bids):
    suffixes = [x for x in _tokens(bids, NG_DIR) if x[names.TOKEN_NAME] == "suffix"]
    assert {x[names.WHEN_VALUES][0] for x in suffixes} == {"anat", "func", "dwi", "fmap"}
    assert all(x[names.WHEN_TOKEN_NAME] == "datatype" for x in suffixes)
    extensions = [x for x in _tokens(bids, NG_DIR) if x[names.TOKEN_NAME] == "extension"]
    assert [x for x in extensions if names.WHEN_TOKEN_NAME not in x][0]["field"] == "extension"
    assert {x[names.WHEN_VALUES][0] for x in extensions if names.WHEN_TOKEN_NAME in x} == {"events", "dwi"}
    fields = {f["key"]: f for f in bids.fields}
    assert all(e.startswith(".") for e in fields["extension"]["values"])


def test_entity_labels_become_data_class_patterns(bids):
    fields = {f["key"]: f for f in bids.fields}
    assert fields["token:run"]["regex"] == "[0-9]+"
    assert fields["token:acq"]["regex"] == "[a-zA-Z0-9]+"


# --- content -----------------------------------------------------------------------------------------------------

def test_content_checks_become_a_data_structure_on_the_file(bids):
    [content] = bids.content
    assert content["segment"] == "dataset_description.json"
    fields = {f["key"]: f for f in bids.fields}
    members = [fields[k] for k in content["fields"]]
    assert {m[names.DISPLAY_NAME] for m in members} == {"BIDSVersion", "Name", "License"}
    assert all(m[names.IS_NULLABLE] is False for m in members)
    assert fields["content:dataset_description.json:BIDSVersion"]["regex"] == r"\d+\.\d+\.\d+"


# --- gaps, extends, refusals ---------------------------------------------------------------------------------------

def test_only_gaps_5_9_10_and_11_remain():
    for profile_id in ("bids-dataset", "cae-sweep", "fea-sweep", "lakehouse-partitions"):
        assert set(_translate(profile_id).gaps) <= {5, 9, 10, 11}, profile_id


def test_a_base_without_conformance_items_is_not_an_extension(bids):
    assert bids.extends == []


def test_a_base_with_conformance_items_is_listed():
    base = copy.deepcopy(_load("fea-sweep"))
    base.update(profile_id="base-layout", extends=["generic-relevance"])
    child = _load("bids-dataset")
    _bids_without_the_anchor(child)
    child["extends"] = ["base-layout"]
    t = profile_to_specification(child, {**EXTENDED, "base-layout": base})
    assert t.extends == ["base-layout"]


def test_an_extended_profile_that_was_not_supplied_is_refused():
    with pytest.raises(LayoutTemplateError, match="not supplied"):
        profile_to_specification(_load("bids-dataset"), {})


def test_a_profile_with_no_conformance_items_is_not_publishable():
    t = profile_to_specification(_load("generic-relevance"), {})
    assert not t.publishable and t.rules == []


def test_a_required_item_of_an_unknown_pattern_is_refused():
    profile = _load("cae-sweep")
    profile["required"].append({"id": "RQ-nowhere", "of": "PG-nowhere", "path": "x"})
    with pytest.raises(LayoutTemplateError, match="PG-nowhere"):
        profile_to_specification(profile, EXTENDED)


def test_the_translation_is_the_same_every_time():
    first, second = _translate("lakehouse-partitions"), _translate("lakehouse-partitions")
    assert (first.segments, first.rules, first.tokens, first.fields) == \
        (second.segments, second.rules, second.tokens, second.fields)


def test_the_description_names_what_is_not_carried():
    t = _translate("cae-sweep")
    assert t.description().startswith("Translated from layout profile cae-sweep 0.3.0.")
    assert "gap 5" in t.description()
    assert all(isinstance(v, str) for v in t.additional_properties().values())


# --- a small made-up profile for the branches the shipped ones do not reach -----------------------------------------

def _small(**changes) -> dict:
    profile = {
        "profile_id": "small", "version": "1.0.0", "extends": ["generic-relevance"],
        "path_grammar": [{"id": "PG-run", "pattern": "run-{n}", "tokens": {"n": {"regex": "[0-9]+"}}},
                         {"id": "PG-modules", "pattern": "node_modules"}],
        "name_grammar": [{"id": "NG-small", "label": "[a-z0-9]+",
                          "entities": [{"key": "part", "label": "[a-z]+"}],
                          "suffixes": ["data"], "extensions": {"default": [".csv"]}}],
        "allowed_only": [{"id": "AO-root", "under": ".", "dirs": ["PG-run", "PG-modules"],
                          "files": [".hidden-note", "README"], "name_grammar": ["NG-small"]},
                         {"id": "AO-modules", "under": ["PG-modules"], "files": ["index.js"]}],
    }
    profile.update(changes)
    return profile


def test_a_dot_name_in_files_is_left_out():
    t = profile_to_specification(_small(), EXTENDED)
    assert "README" in {s["key"] for s in t.segments}
    assert not any(".hidden-note" in s["key"] for s in t.segments)


def test_a_folder_the_profile_hides_is_allowed_but_not_looked_into():
    t = profile_to_specification(_small(), EXTENDED)
    assert _rules(t, "allowed", TOP, "node_modules/")
    assert not _rules(t, folder="node_modules/")
    assert "node_modules/index.js" not in {s["key"] for s in t.segments}


def test_a_name_grammar_in_an_open_folder_is_not_an_allowed_rule():
    bad = {"id": "PG-run", "pattern": "run-{n}", "tokens": {"n": {"regex": "[0-9]+$"}}}
    t = profile_to_specification(_small(path_grammar=[bad, {"id": "PG-modules", "pattern": "node_modules"}]),
                                 EXTENDED)
    assert t.not_judged == [TOP]
    assert not _rules(t, "allowed")
    assert t.segment("{NG-small}")                                  # declared, with its tokens, for a later rule


def test_every_position_counts_from_1():
    """Egeria reads position 0 as "no position set" (OpenMetadataProperty POSITION: "A positive value identifies the
    position starting from 1"), and its folder survey orders tokens by position, ascending (LayoutSegment), so a 0
    would come before the others. So no token, in any profile, is at 0."""
    from pyegeria.layout.specification import FIRST_POSITION
    assert FIRST_POSITION == 1
    for profile_id in ("bids-dataset", "cae-sweep", "fea-sweep", "lakehouse-partitions"):
        positions = [tk[names.POSITION] for tk in _translate(profile_id).tokens]
        assert not positions or min(positions) == 1, profile_id
