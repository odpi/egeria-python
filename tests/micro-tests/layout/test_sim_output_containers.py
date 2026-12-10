# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""sim-output-containers 0.1.0: XDMF/HDF5 run folders and Zarr stores, by names only. Synthetic names only; each rule tested both ways."""
from . import _paths
import json

import pytest

from pyegeria.layout.profiles import ProfileError, load_profile, parse_profile
from pyegeria.layout.recognize import Recognizer

PROFILES = _paths.PROFILES
SOC = load_profile("sim-output-containers", PROFILES)


def run(tmp_path, paths, prof=SOC, name="o"):
    lst = tmp_path / f"{name}.tsv"
    lst.write_text("".join(f"{p}\t0\n" for p in sorted(paths)))
    c = Recognizer(prof).run(lst, tmp_path / name)
    fs = [json.loads(x) for x in (tmp_path / name / "findings.jsonl").read_text().splitlines()]
    comps = {f["path"]: f for f in fs if f.get("grain") == "component"}
    return c, comps, fs


RUNS = [f"outputs/case_{i}/{f}" for i in (1, 2) for f in ("velocity.xdmf", "velocity.h5", "pressure.xdmf", "pressure.h5")]
STORE = ["fields/stress.zarr/zarr.json", "fields/stress.zarr/sigma/zarr.json", "fields/stress.zarr/sigma/c/0/0",
         "fields/stress.zarr/sigma/c/0/1", "fields/stress.zarr/temp/zarr.json", "fields/stress.zarr/temp/c/0"]


def test_the_profile_extends_generic_relevance_and_has_no_conformance_block():
    import yaml
    doc = yaml.safe_load((PROFILES / "sim-output-containers.yaml").read_text())
    assert SOC.version == "0.1.0" and doc["extends"] == ["generic-relevance"]
    assert not (SOC.path_grammar or SOC.name_grammar or SOC.required or SOC.allowed_only)


def test_each_xdmf_hdf5_run_folder_and_the_folder_of_runs_are_components(tmp_path):
    _, comps, _ = run(tmp_path, RUNS + ["README.md"])
    assert {p for p, x in comps.items() if x["kind"] == "simulation-output"} == {"outputs", "outputs/case_1", "outputs/case_2"}
    assert all(x.get("part_of") is None for x in comps.values())     # a convention component has no parts (only a manifest's does)


def test_a_lone_run_folder_is_a_component(tmp_path):
    _, comps, _ = run(tmp_path, ["notes.txt", "run/u.xdmf", "run/u.h5"])
    assert comps["run"]["kind"] == "simulation-output" and comps["run"].get("part_of") is None


def test_a_folder_of_hdf5_without_any_xdmf_is_not_xdmf_output(tmp_path):
    _, comps, _ = run(tmp_path, ["notes.txt", "data/a.h5", "data/b.hdf5"])
    assert "data" not in comps


def test_a_folder_with_other_files_beside_its_xdmf_is_not_a_run(tmp_path):
    _, comps, _ = run(tmp_path, ["notes.txt", "mixed/u.xdmf", "mixed/u.h5", "mixed/plot.png"])
    assert "mixed" not in comps


def test_a_zarr_v3_store_is_one_component_and_its_arrays_are_not(tmp_path):
    _, comps, fs = run(tmp_path, STORE + ["README.md"])
    assert comps["fields/stress.zarr"]["kind"] == "array-store"
    assert not any(p.startswith("fields/stress.zarr/") for p in comps)
    inside = {f["path"]: (f["grain"], f.get("role")) for f in fs if f.get("path", "").startswith("fields/stress.zarr/")}
    assert inside == {"fields/stress.zarr/sigma": ("subtree", "generated"), "fields/stress.zarr/temp": ("subtree", "generated")}


def test_a_zarr_v2_store_is_recognized_by_zgroup(tmp_path):
    _, comps, _ = run(tmp_path, ["README.md", "old.zarr/.zgroup", "old.zarr/.zattrs", "old.zarr/a/.zarray", "old.zarr/a/0.0"])
    assert comps["old.zarr"]["kind"] == "array-store"


@pytest.mark.parametrize("marker", ["zarr.json", ".zgroup", ".zarray", ".zmetadata"])
def test_a_folder_with_zarr_metadata_is_a_store_whatever_its_name(marker, tmp_path):
    _, comps, _ = run(tmp_path, ["README.md", f"fields/{marker}", "fields/a/zarr.json", "fields/a/c/0"])
    assert comps["fields"]["kind"] == "array-store"


def test_the_outermost_store_wins_and_arrays_inside_it_are_hidden(tmp_path):
    _, comps, fs = run(tmp_path, ["README.md", "fields/zarr.json", "fields/g/zarr.json", "fields/g/b/zarr.json", "fields/g/b/c/0",
                                  "fields/inner.zarr/zarr.json"])
    assert {p for p, x in comps.items() if x["kind"] == "array-store"} == {"fields"}
    assert {f["path"]: f.get("role") for f in fs if f.get("grain") == "subtree"} == {"fields/g": "generated", "fields/inner.zarr": "generated"}


def test_a_folder_named_zarr_is_a_store_by_its_name_alone(tmp_path):
    _, comps, _ = run(tmp_path, ["README.md", "empty.zarr/notes.txt"])
    assert comps["empty.zarr"]["kind"] == "array-store" and comps["empty.zarr"]["rule_id"] == "R-soc-zarr-directory"


def test_a_folder_with_no_zarr_metadata_or_name_is_not_a_store(tmp_path):
    _, comps, _ = run(tmp_path, ["README.md", "fields/data.json", "fields/a/c/0"])
    assert not any(x.get("kind") == "array-store" for x in comps.values())


def test_the_header_states_the_xdmf_grain_differs_from_egeria():
    header = (PROFILES / "sim-output-containers.yaml").read_text().split("schema_version:")[0]
    assert "xdmf-hdf5-pair" in header and "NOT the same grain" in header
    for rule in ("zarr-v3-store", "zarr-v2-store", "zarr-directory"):
        assert rule in header


def test_min_content_takes_an_empty_files_list_but_not_a_missing_one():
    base = {"profile_id": "mct", "version": "1.0.0", "status": "proposed", "applies_to": "any", "roles": ["component"],
            "relevance": {"primary": ["component"]}}
    rule = {"id": "R-x", "assign": {"role": "component", "kind": "k"}, "grain": "component", "basis": "convention", "confidence": "low", "evidence": "e"}
    parse_profile({**base, "rules": [{**rule, "match": {"path_glob": "*", "min_content": {"files": [], "min_files": 1, "extensions": [".xdmf"]}}}]})
    with pytest.raises(ProfileError, match="min_content"):
        parse_profile({**base, "rules": [{**rule, "match": {"path_glob": "*", "min_content": {"min_files": 1, "extensions": [".xdmf"]}}}]})
    with pytest.raises(ProfileError, match="min_content"):
        parse_profile({**base, "rules": [{**rule, "match": {"path_glob": "*", "min_content": {"files": None, "min_files": 1, "extensions": [".xdmf"]}}}]})
