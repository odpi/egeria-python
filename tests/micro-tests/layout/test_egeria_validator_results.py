# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""What Egeria's own folder checker says of the shipped layouts (samples/egeria_validator_results.json, which names the
Egeria commit) is what each profile's own check says, apart from the rules the translation says it does not carry.

The results are saved, since the checker is Java: after a change to a shipped layout or to the translation, run it again."""
from . import _paths
import json

import pytest
import yaml

from pyegeria.layout.profiles import load_profile
from pyegeria.layout.recognize import Recognizer
from pyegeria.layout.specification import profile_to_specification
from .samples import ectd_gen, fea_sweep_gen

SAMPLES = _paths.PROFILES.parents[2] / "tests" / "micro-tests" / "layout" / "samples"
CASES = json.loads((SAMPLES / "egeria_validator_results.json").read_text())["cases"]
DOCS = {p.stem: yaml.safe_load(p.read_text()) for p in _paths.PROFILES.glob("*.yaml")}


def _entries(case):
    if case["sample"] is None:
        out = []
    elif case["sample"].endswith(".tsv"):
        lines = (SAMPLES / case["sample"]).read_text().splitlines()
        out = [x.split("\t")[0] for x in lines if x and not x.startswith("#")]
    elif case["sample"].startswith("ectd_gen"):
        out = {"good": ectd_gen.good, "faulty": ectd_gen.faulty}[case["sample"].split()[1]]()
    else:
        out = list(fea_sweep_gen.generate(1, (2, 2, 1))[0])
    # the recognizer reads files: an empty folder is given one
    return sorted(p + "empty.parquet" if p.endswith("/") else p for p in out + case["also"])


@pytest.mark.parametrize("case", CASES, ids=[c["case"] for c in CASES])
def test_egeria_finds_what_the_profiles_own_check_finds(tmp_path, case):
    listing = tmp_path / "paths.tsv"
    listing.write_text("".join(f"{p}\t0\n" for p in _entries(case)))
    Recognizer(load_profile(case["profile"], _paths.PROFILES)).run(listing, tmp_path / "out", per_file=True)
    found = [json.loads(x) for x in (tmp_path / "out" / "findings.jsonl").read_text().splitlines()]
    own = {(f["path"].rstrip("/"), f["status"] == "missing"): f["rule_id"] for f in found if f["grain"] == "conformance"}
    egeria = {(v["path"] if v["violationType"] != "MISSING_REQUIRED" else
               f"{v['path']}/{v['expected']}".strip("/"), v["violationType"] == "MISSING_REQUIRED")
              for v in case["egeria"]["violations"]}
    assert egeria <= set(own)
    assert {own[k] for k in set(own) - egeria} == set(case["only_the_profiles_own_check"])
    not_carried = {n["item"] for n in profile_to_specification(DOCS[case["profile"]], DOCS).not_carried}
    assert set(case["only_the_profiles_own_check"]) <= not_carried


def test_every_shipped_layout_that_can_be_published_has_a_case():
    publishable = {n for n, raw in DOCS.items() if profile_to_specification(raw, DOCS).publishable}
    assert publishable == {c["profile"] for c in CASES}
    assert {c["profile"]: c["version"] for c in CASES} == {n: str(DOCS[n]["version"]) for n in publishable}
