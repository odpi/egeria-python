# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""cae-sweep 0.2.0 and the two engine features it needs, each tested both ways. Synthetic names only.

  * allowed_only.files takes globs of one entry (`*.step`) beside exact names; a name that matches a glob only ignoring case is misnamed;
    the Egeria translation writes a glob as one variable file segment;
  * required.when_absent takes a list of globs (the item applies only where no direct entry matches any of them); one glob stays a string,
    so a profile written before lists keeps its config_sha256;
  * cae-sweep recognizes three campaign roots (campaign=…/, <name>-<yyyy>-<mm>/, an RO-Crate root) and key=value design points that are a
    CalculiX run, an OpenFOAM case or attempt=NN/ folders; the 0.1.0 layout keeps its findings and their ids.
"""
from . import _paths
import copy
import json

import pytest

from pyegeria.layout import translate
from pyegeria.layout.configuration import config_sha256
from pyegeria.layout.grammar import GrammarError, absent_glob_matches, is_glob
from pyegeria.layout.profiles import ProfileError, load_profile, parse_profile
from pyegeria.layout.recognize import Recognizer

PROFILES = _paths.PROFILES
CAE = load_profile("cae-sweep", PROFILES)
C = {"basis": "convention", "confidence": "high"}


def run(tmp_path, paths, prof=CAE, name="o"):
    lst = tmp_path / f"{name}.tsv"
    lst.write_text("".join(f"{p}\t0\n" for p in sorted(paths)))
    c = Recognizer(prof).run(lst, tmp_path / name)
    fs = [json.loads(x) for x in (tmp_path / name / "findings.jsonl").read_text().splitlines()]
    conf = {(f["path"], f["status"]): f for f in fs if f.get("grain") == "conformance"}
    comps = {f["path"]: f for f in fs if f.get("grain") == "component"}
    return c, conf, comps


# ---- allowed_only.files: globs ----------------------------------------------------------------------------------------------------------------
GDOC = {
    "profile_id": "globtest", "version": "1.0.0", "status": "proposed", "applies_to": "any", "roles": ["component"],
    "relevance": {"primary": ["component"]}, "rules": [],
    "path_grammar": [{"id": "PG-in", "pattern": "inputs", "tokens": {}, **C, "evidence": "inputs"}],
    "allowed_only": [{"id": "AO-root", "under": ".", "dirs": ["PG-in"], **C, "evidence": "root"},
                     {"id": "AO-in", "under": ["PG-in"], "files": ["*.step", "notes.txt"], **C, "evidence": "inputs"}],
}


def gprof(**changes):
    d = copy.deepcopy(GDOC)
    d.update(changes)
    return parse_profile(d)


@pytest.mark.parametrize("entry,glob", [("*.step", True), ("part-?.msh", True), ("[ab].yaml", True), ("notes.txt", False), ("_references.json", False)])
def test_a_files_entry_is_a_glob_when_it_has_a_glob_character(entry, glob):
    assert is_glob(entry) is glob


def test_a_glob_allows_every_name_it_matches_and_exact_names_still_match(tmp_path):
    c, f, _ = run(tmp_path, ["inputs/a.step", "inputs/b-v2.step", "inputs/notes.txt"], gprof())
    assert f == {} and c["conformance"]["score"] == 1.0


def test_a_name_no_glob_matches_is_unexpected(tmp_path):
    _, f, _ = run(tmp_path, ["inputs/a.step", "inputs/a.iges"], gprof())
    assert set(f) == {("inputs/a.iges", "unexpected")} and f[("inputs/a.iges", "unexpected")]["rule_id"] == "AO-in"


def test_a_name_that_matches_a_glob_only_ignoring_case_is_misnamed(tmp_path):
    _, f, _ = run(tmp_path, ["inputs/A.STEP", "inputs/NOTES.TXT"], gprof())
    assert set(f) == {("inputs/A.STEP", "misnamed"), ("inputs/NOTES.TXT", "misnamed")}


def test_a_glob_never_matches_across_a_slash():
    with pytest.raises((ProfileError, GrammarError), match="(?i)one entry"):
        gprof(allowed_only=[GDOC["allowed_only"][0], {**GDOC["allowed_only"][1], "files": ["sub/*.step"]}])


def test_the_egeria_translation_writes_a_glob_as_one_variable_file_segment():
    out = translate.profile_to_template(copy.deepcopy(GDOC))
    lines = out.template.splitlines()
    assert "inputs/notes.txt [optional]" in lines
    assert "inputs/{file:[^/]*\\.step} [optional] [multiple]" in lines
    assert out.not_carried == []


# ---- required.when_absent: one glob or a list ---------------------------------------------------------------------------------------------------
def test_absent_glob_matches_one_glob_or_any_of_a_list():
    assert absent_glob_matches("attempt=*", "attempt=01")
    assert not absent_glob_matches("attempt=*", "system")
    assert absent_glob_matches(("system", "attempt=*"), "system")
    assert absent_glob_matches(("system", "attempt=*"), "attempt=02")
    assert not absent_glob_matches(("system", "attempt=*"), "kpis.json")


WDOC = {
    "profile_id": "wtest", "version": "1.0.0", "status": "proposed", "applies_to": "any", "roles": ["component"],
    "relevance": {"primary": ["component"]}, "rules": [],
    "path_grammar": [{"id": "PG-run", "pattern": "run-{n}", "tokens": {"n": {"regex": "[0-9]+"}}, **C, "evidence": "runs"}],
    "allowed_only": [{"id": "AO-root", "under": ".", "dirs": ["PG-run"], **C, "evidence": "root"},
                     {"id": "AO-run", "under": ["PG-run"], "files": ["deck.inp"], "not_checked": ["case", "try-*"], **C, "evidence": "a run"}],
    "required": [{"id": "RQ-deck", "of": "PG-run", "path": "deck.inp", "when_absent": ["case", "try-*"], **C, "evidence": "a deck"}],
}


def test_a_when_absent_list_skips_a_folder_holding_any_of_its_globs(tmp_path):
    _, f, _ = run(tmp_path, ["run-1/deck.inp", "run-2/case/x", "run-3/try-1/x", "run-4/other.txt"], parse_profile(copy.deepcopy(WDOC)))
    missing = {p for p, s in f if s == "missing"}
    assert missing == {"run-4/deck.inp"}                      # run-2 (case) and run-3 (try-1) are the other variants


def test_a_when_absent_list_must_hold_globs_of_one_entry():
    for bad in ([], ["a/b"], [""]):
        d = copy.deepcopy(WDOC)
        d["required"][0]["when_absent"] = bad
        with pytest.raises((ProfileError, GrammarError), match="when_absent"):
            parse_profile(d)


def test_one_when_absent_glob_hashes_as_before_and_a_list_hashes_differently():
    one = copy.deepcopy(WDOC)
    one["required"][0]["when_absent"] = "case"
    listed = copy.deepcopy(one)
    listed["required"][0]["when_absent"] = ["case"]
    assert parse_profile(one).required[0].when_absent == "case"            # a string stays a string: the hash of existing profiles is kept
    assert config_sha256(parse_profile(one)) != config_sha256(parse_profile(listed))


# ---- cae-sweep 0.2.0 -------------------------------------------------------------------------------------------------------------------------
def test_the_profile_is_minor_bumped_so_finding_ids_compare_with_0_1():
    assert CAE.version == "0.2.0"
    ids = {r.id for r in CAE.rules} | {p.id for p in CAE.path_grammar} | {a.id for a in CAE.allowed_only} | {q.id for q in CAE.required}
    for kept in ("R-cae-campaign", "R-cae-design-point", "R-cae-baseline", "PG-campaign", "PG-dp", "PG-dp-any", "PG-attempt",
                 "AO-root", "AO-campaign", "AO-baseline", "AO-materials", "AO-dp", "AO-attempt", "RQ-dp-kpis", "RQ-dp-deck"):
        assert kept in ids, kept


def test_no_testbed_file_names_are_left_in_the_closed_sets():
    by_id = {a.id: a for a in CAE.allowed_only}
    for ao in ("AO-baseline", "AO-materials", "AO-baseline-kv"):     # shared inputs are named by kind (globs), never by a campaign's own names
        assert all(is_glob(f) or f == "_references.json" for f in by_id[ao].files), ao
    assert {"*.step", "*.msh", "_references.json"} <= set(by_id["AO-baseline"].files) and by_id["AO-materials"].files == ("*.yaml",)


# The 0.1.0 layout: campaign=<yyyy-mm-name>/ with dp=… points.
CLASSIC = ["campaign=2025-01-demo/_campaign_manifest.json", "campaign=2025-01-demo/_directory_schema.json",
          "campaign=2025-01-demo/baseline/part_a.step", "campaign=2025-01-demo/baseline/part_a.msh",
          "campaign=2025-01-demo/baseline/materials/steel.yaml"] + [
          f"campaign=2025-01-demo/dp=00{i}_pressure=1{i}0.0_cup=1.0_fric=0.1/{f}" for i in (1, 2)
          for f in ("_dp_manifest.json", "input_deck.inp", "solve.log", "kpis.json")]


def test_the_0_1_layout_with_any_baseline_names_is_clean(tmp_path):
    c, f, comps = run(tmp_path, CLASSIC)
    assert f == {} and c["conformance"]["score"] == 1.0
    assert sum(1 for x in comps.values() if x.get("part_of") == "campaign=2025-01-demo") == 2


def test_a_baseline_by_reference_is_clean(tmp_path):
    paths = [p for p in CLASSIC if "/baseline/" not in p] + ["campaign=2025-01-demo/baseline/_references.json"]
    _, f, _ = run(tmp_path, paths)
    assert f == {}


def test_a_baseline_file_of_another_kind_is_unexpected(tmp_path):
    _, f, _ = run(tmp_path, CLASSIC + ["campaign=2025-01-demo/baseline/scratch.tmp"])
    assert set(f) == {("campaign=2025-01-demo/baseline/scratch.tmp", "unexpected")}


# A dated campaign of OpenFOAM cases: <name>-<yyyy>-<mm>/ with key=value points.
def foam(point):
    return [f"{point}/{f}" for f in ("system/controlDict", "system/fvSchemes", "system/fvSolution", "constant/transportProperties",
                                     "0/U", "0/p", "0.5/U", "postProcessing/probes.csv", "kpis.json")]


DATED = ["mixer-2025-03/_campaign_manifest.json", "mixer-2025-03/baseline/vessel.step"] + \
        foam("mixer-2025-03/speed=100_flow=1.5") + foam("mixer-2025-03/speed=200_flow=1.5")


def test_a_dated_campaign_of_openfoam_cases_is_recognized_with_its_points_as_parts(tmp_path):
    c, f, comps = run(tmp_path, DATED)
    assert f == {} and c["conformance"]["score"] == 1.0
    assert comps["mixer-2025-03"]["kind"] == "simulation-campaign"
    points = {p for p, x in comps.items() if x.get("kind") == "design-point"}
    assert points == {"mixer-2025-03/speed=100_flow=1.5", "mixer-2025-03/speed=200_flow=1.5"}
    assert all(comps[p].get("part_of") == "mixer-2025-03" for p in points)


def test_an_openfoam_case_without_its_control_dict_is_missing_it(tmp_path):
    _, f, _ = run(tmp_path, [p for p in DATED if p != "mixer-2025-03/speed=100_flow=1.5/system/controlDict"])
    assert set(f) == {("mixer-2025-03/speed=100_flow=1.5/system/controlDict", "missing")}


def test_an_openfoam_case_is_not_asked_for_a_calculix_deck(tmp_path):
    _, f, _ = run(tmp_path, DATED)
    assert not any(p.endswith(("input_deck.inp", "solve.log")) for p, _s in f)


def test_a_point_named_without_key_value_pairs_is_misnamed_and_a_stray_folder_unexpected(tmp_path):
    _, f, _ = run(tmp_path, DATED + ["mixer-2025-03/speed=100_flow/x", "mixer-2025-03/notes/x"])
    assert ("mixer-2025-03/speed=100_flow", "misnamed") in f
    assert ("mixer-2025-03/notes", "unexpected") in f


def test_a_retried_point_keeps_its_runs_in_attempts(tmp_path):
    point = "mixer-2025-03/speed=300_flow=1.5"
    retried = [f"{point}/_dp_manifest.json"] + [f"{point}/attempt=01/attempt_status.json"] + \
        [p.replace(point, f"{point}/attempt=02") for p in foam(point)] + [f"{point}/attempt=02/attempt_status.json"] + \
        [f"{point}/attempt=01/{x}" for x in ("system/controlDict", "system/fvSchemes", "system/fvSolution", "constant/transportProperties")]
    _, f, _ = run(tmp_path, DATED + retried)
    assert f == {}                                             # no kpis.json, deck or log asked of the point itself


def test_an_attempt_without_its_status_is_missing_it(tmp_path):
    point = "mixer-2025-03/speed=300_flow=1.5"
    retried = [p.replace(point, f"{point}/attempt=01") for p in foam(point)]
    _, f, _ = run(tmp_path, DATED + retried)
    assert set(f) == {(f"{point}/attempt=01/attempt_status.json", "missing")}


def test_a_root_folder_with_two_dashes_is_a_misnamed_campaign_and_others_are_unexpected(tmp_path):
    _, f, _ = run(tmp_path, DATED + ["old-run-copy/x", "scratch/x"])
    assert ("old-run-copy", "misnamed") in f and ("scratch", "unexpected") in f


# An RO-Crate root of CalculiX runs: the root is the campaign.
CRATE = ["ro-crate-metadata.json", "baseline/housing.step"] + [
    f"run=0{i}_thick=1.{i}mm_load=4{i}N/{f}" for i in (1, 2) for f in ("input_deck.inp", "solve.log", "results.frd", "kpis.json")]


def test_an_ro_crate_root_of_calculix_runs_is_recognized(tmp_path):
    c, f, comps = run(tmp_path, CRATE)
    assert f == {} and c["conformance"]["score"] == 1.0
    assert comps["."]["kind"] == "root-project" and comps["."].get("manifest_kind") == "simulation-campaign"
    assert {p for p, x in comps.items() if x.get("kind") == "design-point"} == {"run=01_thick=1.1mm_load=41N", "run=02_thick=1.2mm_load=42N"}


def test_a_calculix_run_without_its_deck_is_missing_it(tmp_path):
    _, f, _ = run(tmp_path, [p for p in CRATE if p != "run=01_thick=1.1mm_load=41N/input_deck.inp"])
    assert set(f) == {("run=01_thick=1.1mm_load=41N/input_deck.inp", "missing")}


def test_an_ro_crate_without_a_baseline_is_not_a_campaign(tmp_path):
    _, _, comps = run(tmp_path, [p for p in CRATE if not p.startswith("baseline/")])
    assert comps.get(".", {}).get("manifest_kind") != "simulation-campaign"


def test_the_key_campaign_is_never_a_design_point(tmp_path):
    _, _, comps = run(tmp_path, CLASSIC)
    assert comps["campaign=2025-01-demo"]["kind"] == "simulation-campaign"
    assert comps["campaign=2025-01-demo"].get("rule_id") != "R-cae-design-point-kv"
