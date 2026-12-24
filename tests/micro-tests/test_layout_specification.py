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
SUBJECT = "(?!emptyroom(?![a-zA-Z0-9]))[a-zA-Z0-9]+"


def _load(profile_id: str) -> dict:
    return yaml.safe_load((PROFILES_DIR / f"{profile_id}.yaml").read_text())


EXTENDED = {"generic-relevance": _load("generic-relevance")}


def _translate(profile_id: str, change=None):
    profile = _load(profile_id)
    if change:
        change(profile)
    return profile_to_specification(profile, EXTENDED)


@pytest.fixture(scope="module")
def bids():
    return _translate("bids-dataset")


def _rules(t, kind=None, folder=None, segment=None):
    return [r for r in t.rules if (kind is None or r["kind"] == kind) and (folder is None or r["folder"] == folder)
            and (segment is None or r["segment"] == segment)]


def _tokens(t, segment):
    return [x for x in t.tokens if x["segment"] == segment]


# --- names --------------------------------------------------------------------------------------------------------

def test_the_specification_is_named_by_profile_and_version(bids):
    assert bids.qualified_name == "DataFolderLayoutSpecification::bids-dataset::0.1.2"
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
    assert bids.segment("sub-{sub}/")[names.NAME_PATTERN] == "sub-{sub:" + SUBJECT + "}"


def _fields_of(t, token):
    return {x["segment"]: x["field"] for x in t.tokens if x[names.TOKEN_NAME] == token}


def test_a_token_name_used_again_down_a_path_has_a_field_of_its_own():
    """Egeria reads one field on two segments of a path as "the same value": region=eu/dt=2026-01-05 has two keys."""
    t = _translate("lakehouse-partitions")
    for token in ("k", "d", "s", "n", "v"):
        fields = _fields_of(t, token)
        assert len(fields) > 1 and len(set(fields.values())) == len(fields), token
    assert _fields_of(t, "k")["{t}/{k}={d}/"] == "token:k"
    assert _fields_of(t, "k")["{t}/{p1}/{k}={d}/"] == "token:k@{t}/{p1}/{k}={d}/"


def test_a_token_the_profile_repeats_shares_one_field(bids):
    """The subject and session of a file name are those of its folders."""
    assert set(_fields_of(bids, "sub").values()) == {"token:sub"} and len(_fields_of(bids, "sub")) == 3
    assert set(_fields_of(bids, "ses").values()) == {"token:ses"} and len(_fields_of(bids, "ses")) == 2
    t = profile_to_specification({"profile_id": "p", "version": "1", "path_grammar": [
        {"id": "A", "pattern": "run-{n}", "tokens": {"n": {"regex": "[0-9]+"}}},
        {"id": "B", "pattern": "run-{n}/part-{n}", "tokens": {"n": {"regex": "[0-9]+"}}},
        {"id": "C", "pattern": "run-{n}/part-{n}/{x}", "tokens": {"n": {"regex": "[0-9]+"}, "x": {"regex": "[a-z]"}}}],
        "allowed_only": [{"id": "1", "under": ".", "dirs": ["A"]}, {"id": "2", "under": ["A"], "dirs": ["B"]},
                         {"id": "3", "under": ["B"], "dirs": ["C"]}]})
    assert _fields_of(t, "n") == {"run-{n}/": "token:n", "run-{n}/part-{n}/": "token:n"}


def test_a_name_entity_with_a_folder_tokens_name_but_not_bound_to_it_has_its_own_field():
    profile = {"profile_id": "p", "version": "1", "path_grammar": [
        {"id": "A", "pattern": "run-{run}", "tokens": {"run": {"regex": "[a-z]+"}}}],
        "name_grammar": [{"id": "NG", "label": "[0-9]+", "entities": [{"key": "run"}], "suffixes": ["x"],
                          "extensions": {"default": [".csv"]}}],
        "allowed_only": [{"id": "1", "under": ".", "dirs": ["A"]},
                         {"id": "2", "under": ["A"], "name_grammar": ["NG"]}]}
    t = profile_to_specification(profile)
    fields = _fields_of(t, "run")
    assert fields == {"run-{run}/": "token:run", "run-{run}/{NG}": "token:run@run-{run}/{NG}"}
    assert {f["key"]: f.get("regex") for f in t.fields if f["key"] in fields.values()} == \
        {"token:run": None, "token:run@run-{run}/{NG}": "[0-9]+"}


def test_each_path_token_is_linked_to_a_data_field(bids):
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
    """An anchor in the BIDS subject regex: gap 9, and the top folder keeps only its requirements."""
    def anchored(profile):
        subject = next(p for p in profile["path_grammar"] if p["id"] == "PG-subject")
        subject["tokens"]["sub"]["regex"] = "(?!emptyroom$)[a-zA-Z0-9]+"

    t = _translate("bids-dataset", anchored)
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


def test_the_shipped_bids_layout_judges_its_top_folder(bids):
    assert bids.not_judged == [] and 9 not in bids.gaps
    assert _rules(bids, "allowed", TOP, "sub-{sub}/")


def test_a_for_each_requirement_carries_the_tokens_of_its_own_segment(bids):
    [session] = [r for r in bids.rules if r[names.LABEL] == "bids-dataset:RQ-session"]
    assert (session["kind"], session["folder"], session["segment"]) == \
        ("required", "sub-{sub}/", "sub-{sub}/ses-{ses}/")
    assert session[names.FOR_EACH_TOKENS] == ["ses"]        # Egeria compares what each subject folder holds


def test_a_for_each_requirement_is_not_asked_of_a_folder_that_has_the_other_form(bids):
    """Egeria reports "no folder has one" as missing from every folder, and a dataset without sessions is valid."""
    [session] = [r for r in bids.rules if r[names.LABEL] == "bids-dataset:RQ-session"]
    assert session[names.WHEN_ABSENT][:4] == ["anat", "func", "dwi", "fmap"]
    subject = next(a for a in _load("bids-dataset")["allowed_only"] if a["id"] == "AO-subject")
    assert set(session[names.WHEN_ABSENT][4:]) == {n for n in subject["not_checked"] if "*" not in n}
    assert "meg" in session[names.WHEN_ABSENT] and not [n for n in session[names.WHEN_ABSENT] if "*" in n]
    [note] = [n for n in bids.not_carried if n["item"].startswith("RQ-session")]
    assert note["gap"] == 5 and "anat, func, dwi, fmap" in note["what"]


@pytest.mark.parametrize("rule_id", ["RQ-datatype", "RQ-datatype-ses"])
def test_a_for_each_requirement_egeria_would_judge_differently_is_not_carried(bids, rule_id):
    assert not [r for r in bids.rules if r[names.LABEL] == f"bids-dataset:{rule_id}"]
    assert {"gap": 5, "item": rule_id, "what": "a check Egeria's layouts do not have"} in bids.not_carried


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
    for profile_id in ("bids-dataset", "cae-sweep", "ectd-submission", "fea-sweep", "lakehouse-partitions"):
        assert set(_translate(profile_id).gaps) <= {5, 9, 10, 11}, profile_id


def test_the_ectd_layout_is_carried_in_full():
    t = _translate("ectd-submission")
    assert t.publishable and t.not_carried == [] and t.not_judged == []


def test_a_base_without_conformance_items_is_not_an_extension(bids):
    assert bids.extends == []


def test_a_base_with_conformance_items_is_listed():
    base = copy.deepcopy(_load("fea-sweep"))
    base.update(profile_id="base-layout", extends=["generic-relevance"])
    child = _load("bids-dataset")
    child["extends"] = ["base-layout"]
    t = profile_to_specification(child, {**EXTENDED, "base-layout": base})
    assert t.extends == ["base-layout"]


def _study(profile_id, extends=(), files=(), required=(), **more):
    return {"profile_id": profile_id, "version": "1", "extends": list(extends),
            "allowed_only": [{"id": "AO", "under": ".", "files": list(files)}] if files else [],
            "required": [{"id": "RQ", "path": name} for name in required], **more}


@pytest.mark.parametrize("own", [{"files": ["LICENSE", "README.md"]}, {"required": ["README.md"]}])
def test_a_name_an_extended_profile_places_in_the_same_folder_is_refused(own):
    base, middle = _study("base", files=["README.md"], required=["README.md"]), _study("middle", ["base"])
    for parent in ("base", "middle"):                       # also through a profile in between
        with pytest.raises(LayoutTemplateError) as refused:
            profile_to_specification(_study("child", [parent], **own), {"base": base, "middle": middle})
        words = str(refused.value)
        assert ("child:AO" if "files" in own else "child:RQ") in words and "base:AO" in words
        assert "README.md in the top folder" in words


def test_two_extended_profiles_that_place_the_same_name_are_refused():
    one, two = (_study(p, files=["README.md"], required=["README.md"]) for p in ("one", "two"))
    with pytest.raises(LayoutTemplateError, match="one:AO and two:AO both place README.md in the top folder"):
        profile_to_specification(_study("child", ["one", "two"], files=["LICENSE"]), {"one": one, "two": two})


def test_an_extended_profile_reached_twice_is_no_clash():
    base = _study("base", files=["README.md"], required=["README.md"])
    left, right = _study("left", ["base"], files=["a.txt"]), _study("right", ["base"], files=["b.txt"])
    t = profile_to_specification(_study("child", ["left", "right"], files=["LICENSE"]),
                                 {"base": base, "left": left, "right": right})
    assert t.extends == ["left", "right"]


def test_the_same_name_in_another_folder_or_not_checked_is_not_refused():
    folder = {"path_grammar": [{"id": "D", "pattern": "docs"}],
              "allowed_only": [{"id": "1", "under": ".", "dirs": ["D"]}, {"id": "2", "under": ["D"], "files": ["README.md"]}]}
    base = _study("base", files=["README.md"], required=["README.md"])
    t = profile_to_specification({**_study("child", ["base"]), **folder}, {"base": base})
    assert t.extends == ["base"] and "docs/README.md" in {s["key"] for s in t.segments}
    unchecked = _study("child", ["base"])
    unchecked["allowed_only"] = [{"id": "AO", "under": ".", "files": ["LICENSE"], "not_checked": ["README.md"]}]
    assert profile_to_specification(unchecked, {"base": base}).extends == ["base"]


def test_a_folder_an_extended_profile_places_too_is_refused_whatever_its_token_is_called():
    def runs(token):
        return {"path_grammar": [{"id": "R", "pattern": f"run-{{{token}}}", "tokens": {token: {"regex": "[0-9]+"}}}],
                "allowed_only": [{"id": "AO", "under": ".", "dirs": ["R"]}]}
    with pytest.raises(LayoutTemplateError, match="both place run-"):
        profile_to_specification({**_study("child", ["base"]), **runs("m")}, {"base": {**_study("base"), **runs("n")}})


SITE = {"id": "PG-site", "pattern": "site={site}", "tokens": {"site": {"regex": "[a-z]+"}}}
VISIT = {"id": "PG-visit", "pattern": "site={site}/visit={n}",
         "tokens": {"site": {"regex": "[a-z]+"}, "n": {"regex": "[0-9]+"}}}


def _river(profile_id="river", **more):
    """A base with a folder in a folder: sites, and visits in them."""
    return {"profile_id": profile_id, "version": "1", "path_grammar": [SITE, VISIT],
            "allowed_only": [{"id": "AO-top", "under": ".", "dirs": ["PG-site"]},
                             {"id": "AO-site", "under": ["PG-site"], "dirs": ["PG-visit"]},
                             {"id": "AO-visit", "under": ["PG-visit"], "files": ["a.csv"]}], **more}


def _refused(profile, extended) -> str:
    with pytest.raises(LayoutTemplateError) as refused:
        profile_to_specification(profile, extended)
    return str(refused.value)


@pytest.mark.parametrize("folder", ["PG-site", "PG-visit"])
@pytest.mark.parametrize("parent", ["river", "middle"])     # the base itself, and a base of the base
@pytest.mark.parametrize("key, item", [
    ("allowed_only", {"id": "MINE", "under": ["{}"], "files": ["b.csv"]}),
    ("allowed_only", {"id": "MINE", "under": "{}", "files": ["b.csv"]}),
    ("allowed_only", {"id": "MINE", "under": [".", "{}"], "files": ["b.csv"]}),
    ("allowed_only", {"id": "MINE", "under": ".", "dirs": ["{}"]}),
    ("required", {"id": "MINE", "of": "{}", "path": "b.csv"}),
    ("required", {"id": "MINE", "of": "{}", "for_each": ["site"]})])
def test_a_rule_in_a_folder_an_extended_profile_describes_is_refused(key, item, parent, folder):
    item = {k: [x.format(folder) for x in v] if isinstance(v, list) else v.format(folder) for k, v in item.items()}
    words = _refused({"profile_id": "lab", "version": "1", "extends": [parent], key: [item]},
                     {"river": _river(), "middle": _study("middle", ["river"], files=["LICENSE"])})
    pattern = {"PG-site": "site={site}", "PG-visit": "site={site}/visit={n}"}[folder]
    assert f"lab: {key} MINE is about {folder} ({pattern}), a folder that river describes" in words
    assert "write one layout" in words and "Resource Explorer still uses the rule" in words


def test_a_base_with_such_a_rule_is_refused_by_its_own_name():
    middle = {**_study("middle", ["river"]), "allowed_only": [{"id": "MINE", "under": ["PG-visit"], "files": ["b.csv"]}]}
    words = _refused(_study("child", ["middle"], files=["LICENSE"]), {"river": _river(), "middle": middle})
    assert "middle: allowed_only MINE is about PG-visit" in words and "that river describes" in words


@pytest.mark.parametrize("path, name", [("site={place}", "a copy"), ("site={place}/notes", "a folder below")])
@pytest.mark.parametrize("key, item", [("allowed_only", {"id": "MINE", "under": ["PG-own"], "files": ["b.csv"]}),
                                       ("required", {"id": "MINE", "of": "PG-own", "path": "b.csv"})])
def test_a_rule_in_a_copy_of_an_extended_profiles_folder_is_refused(key, item, path, name):
    own = {"id": "PG-own", "pattern": path, "tokens": {"place": {"regex": "[a-z]+"}}}
    words = _refused({"profile_id": "lab", "version": "1", "extends": ["river"], "path_grammar": [own], key: [item]},
                     {"river": _river()})
    assert f"lab: {key} MINE is about PG-own ({path}), a folder that river describes" in words, name
    assert "still uses the rule" not in words                 # no folder is given the copy, so no check uses it


def test_a_folder_of_its_own_beside_the_extended_profiles_is_carried():
    lab = {"profile_id": "lab", "version": "1", "extends": ["river"], "path_grammar": [{"id": "PG-lab", "pattern": "lab"}],
           "allowed_only": [{"id": "AO-top2", "under": ".", "dirs": ["PG-lab"]},
                            {"id": "AO-lab", "under": ["PG-lab"], "files": ["methods.md"]}],
           "required": [{"id": "RQ-lab", "of": "PG-lab", "path": "methods.md"}]}
    t = profile_to_specification(lab, {"river": _river()})
    assert t.not_carried == [] and "lab/methods.md" in {s["key"] for s in t.segments}


def test_an_allowed_only_under_an_unknown_pattern_is_refused():
    profile = {**_river(), "allowed_only": [{"id": "MINE", "under": ["PG-nowhere"], "files": ["b.csv"]}]}
    assert "MINE names items the profile does not define: PG-nowhere" in _refused(profile, {})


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


def test_a_folder_that_needs_a_partner_is_said_to_be_not_carried():
    """`match_of`: Egeria has no such check. The preview says so in plain words, and nothing else changes."""
    t = _translate("fea-sweep")
    [note] = [n for n in t.not_carried if "match_of" in n["item"]]
    assert note == {"gap": 5, "item": "PG-post-case match_of PG-case",
                    "what": "Egeria does not check that each folder has its partner, a folder of PG-case with the same "
                            "token values"}
    assert note["what"] in t.description()

    without = _translate("fea-sweep", lambda p: [g.pop("match_of", None) for g in p["path_grammar"]])
    assert (t.segments, t.rules, t.tokens, t.fields) == \
        (without.segments, without.rules, without.tokens, without.fields)
    assert len(t.not_carried) == len(without.not_carried) + 1


def test_the_description_names_what_is_not_carried():
    t = _translate("cae-sweep")
    own, rest = t.description().split(" Translated from layout profile cae-sweep 0.3.0. Not carried: ")
    assert own == _load("cae-sweep")["description"] and "gap 5" in rest
    assert all(isinstance(v, str) for v in t.additional_properties().values())


@pytest.mark.parametrize("own, published", [
    ("A sweep", "A sweep. Translated from layout profile river 1."), ("Is it?\n  Yes.", "Is it? Yes. Translated from layout profile river 1."),
    (None, "Translated from layout profile river 1.")])
def test_the_profiles_own_description_comes_first(own, published):
    profile = {"profile_id": "river", "version": "1", "description": own, "allowed_only": [{"id": "AO", "under": ".", "files": ["a.csv"]}]}
    assert profile_to_specification(profile, {}).description() == published


def test_the_sources_that_ask_for_credit_are_in_what_is_published():
    assert "copyright ICH" in _translate("ectd-submission").description() and "Checks names only." in _translate("ectd-submission").description()
    assert "BIDS contributors, licensed CC BY 4.0" in _translate("bids-dataset").description()


# --- a required name that no allowed_only item lists ----------------------------------------------------------------

def _needs(path="docs", patterns=("docs",), allowed=(), key="path", **more):
    return profile_to_specification(
        {"profile_id": "p", "version": "1", "path_grammar": [{"id": f"PG-{n}", "pattern": n} for n in patterns],
         "required": [{"id": "RQ", key: path}, *more.get("required", [])], "allowed_only": list(allowed)}, {})


def test_a_required_name_with_a_folder_pattern_is_a_folder():
    t = _needs()
    assert [(s["key"], s[names.SEGMENT_TYPE]) for s in t.segments] == [("docs/", names.SEGMENT_TYPE_DIRECTORY)]
    assert [(r["kind"], r["segment"]) for r in t.rules] == [("required", "docs/")]      # required, not allowed
    assert t.read_as_files == [] and t.not_carried == []


def test_without_a_pattern_it_is_a_file_and_the_description_says_so():
    t = _needs(patterns=())
    assert [(s["key"], s[names.SEGMENT_TYPE]) for s in t.segments] == [("docs", names.SEGMENT_TYPE_FILE)]
    assert t.read_as_files == [{"item": "RQ", "name": "docs"}] and t.not_carried == []
    assert t.description() == "Translated from layout profile p 1. Checked as files: docs (RQ)."


@pytest.mark.parametrize("kwargs", [{"key": "file"}, {"allowed": [{"id": "AO", "under": ".", "files": ["docs"]}]},
                                    {"allowed": [{"id": "AO", "under": ".", "files": ["d*"]}]}])
def test_a_name_the_profile_says_is_a_file_is_not_noted(kwargs):
    t = _needs(patterns=(), **kwargs)
    assert t.read_as_files == [] and all(s[names.SEGMENT_TYPE] == names.SEGMENT_TYPE_FILE for s in t.segments)


def test_a_file_stays_a_file_beside_a_pattern_of_the_same_name():
    assert all(s[names.SEGMENT_TYPE] == names.SEGMENT_TYPE_FILE for s in _needs(key="file").segments)


def test_the_rules_inside_a_required_folder_are_carried():
    t = _needs(allowed=[{"id": "AO", "under": "PG-docs", "files": ["index.md"]}], required=[{"id": "RQ-in", "of": "PG-docs", "path": "index.md"}])
    assert ("allowed", "docs/", "docs/index.md") in {(r["kind"], r["folder"], r["segment"]) for r in t.rules}
    assert ("required", "docs/", "docs/index.md") in {(r["kind"], r["folder"], r["segment"]) for r in t.rules}


def test_a_pattern_of_another_folder_does_not_make_it_a_folder():
    assert _needs(patterns=("src/docs",)).read_as_files == [{"item": "RQ", "name": "docs"}]


def test_a_name_that_may_be_either_is_still_left_out_with_a_note():
    t = _needs(allowed=[{"id": "AO", "under": ".", "not_checked": ["*"]}])
    assert [n["item"] for n in t.not_carried] == ["RQ"] and "required" not in {r["kind"] for r in t.rules}


def test_ectd_needs_no_allowed_only_item_to_say_that_dtd_is_a_folder():
    t = _translate("ectd-submission", lambda p: p.update(allowed_only=[a for a in p["allowed_only"] if a["id"] != "AO-util"]))
    [dtd] = [s for s in t.segments if s["key"].endswith("util/dtd/")]
    assert dtd[names.SEGMENT_TYPE] == names.SEGMENT_TYPE_DIRECTORY


def test_job_sta_is_still_checked_and_is_the_only_shipped_name_read_as_a_file():
    found = {p: _translate(p).read_as_files for p in ("bids-dataset", "cae-sweep", "ectd-submission", "fea-sweep", "lakehouse-partitions")}
    assert {p: f for p, f in found.items() if f} == {"fea-sweep": [{"item": "RQ-case-status", "name": "job.sta"}]}
    assert any(r["kind"] == "required" and r["segment"].endswith("/job.sta") for r in _translate("fea-sweep").rules)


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


def test_the_short_list_of_extensions_gives_the_same_specification():
    def translated(extensions):
        profile = _small()
        profile["name_grammar"][0]["extensions"] = extensions
        return profile_to_specification(profile, {"generic-relevance": _load("generic-relevance")})

    short, full = translated([".csv", ".tsv"]), translated({"default": [".csv", ".tsv"], "by_suffix": {}})
    assert short == full
    assert short.tokens and any(f.get("values") == [".csv", ".tsv"] or ".tsv" in str(f) for f in full.fields)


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
    for profile_id in ("bids-dataset", "cae-sweep", "ectd-submission", "fea-sweep", "lakehouse-partitions"):
        positions = [tk[names.POSITION] for tk in _translate(profile_id).tokens]
        assert not positions or min(positions) == 1, profile_id
