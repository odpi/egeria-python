# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""A finding keeps one id across hosts: `finding_id` hashes the path in Unicode NFC.

macOS can return a name in decomposed form (NFD) where Linux returns it composed (NFC); both spellings of a path must
give the same id. Only the hash changes: a finding still reports its path exactly as it was found, and ASCII paths keep
the ids they always had.
"""
import hashlib
import json
import unicodedata
from types import SimpleNamespace

from pyegeria.layout.profiles import parse_profile
from pyegeria.layout.recognize import Recognizer, finding_id

PATH = "caf\u00e9/donn\u00e9es"                  # "cafe/donnees" with accents, written with escapes so the source spelling is unambiguous
NFC = unicodedata.normalize("NFC", PATH)
NFD = unicodedata.normalize("NFD", PATH)


def profile(pid="synthetic", version="0.1.0", composed_of=()):
    return SimpleNamespace(profile_id=pid, version=version, major=version.split(".")[0], composed_of=composed_of)


def expected(pid, major, rule_id, path):
    return hashlib.sha256(f"{pid}@{major}|{rule_id}|{path}".encode("utf-8")).hexdigest()[:16]


def test_the_two_spellings_really_differ():
    assert NFC != NFD and len(NFC.encode("utf-8")) == 14 and len(NFD.encode("utf-8")) == 16


def test_nfd_and_nfc_spellings_of_a_path_give_one_id():
    p = profile()
    assert finding_id(p, "R-x", NFD) == finding_id(p, "R-x", NFC) == expected("synthetic", "0", "R-x", NFC)


def test_one_id_also_through_the_defining_profile():
    p = profile("top", "0.3.0", composed_of=(("top", "0.3.0"), ("base", "2.1.0")))
    assert finding_id(p, "R-x", NFD, "base") == finding_id(p, "R-x", NFC, "base") == expected("base", "2", "R-x", NFC)


def test_ascii_paths_keep_their_ids():
    assert finding_id(profile(), "R-nm", "a/node_modules") == hashlib.sha256(b"synthetic@0|R-nm|a/node_modules").hexdigest()[:16]


def test_reference_ids_still_reproduce():
    """Two published reference ids (profile id, major version, rule id, path): unchanged by NFC, as ASCII inputs."""
    assert finding_id(profile("bids", "2.0.0"), "required-anat", "sub-01/anat") == "83c873da59cbdfa0"
    assert finding_id(profile("ct-intake", "1.0.0"), "weekly-delivery", "hospital-a/2026-W48/delivery.csv") == "f94cda5fbaf00b2b"


def test_a_finding_on_a_decomposed_path_reports_the_path_as_found(tmp_path):
    p = parse_profile({
        "profile_id": "synthetic", "version": "0.1.0", "status": "proposed", "applies_to": "any",
        "roles": ["component"], "relevance": {"primary": ["component"], "supporting": [], "hidden": []},
        "rules": [{"id": "R-csv", "match": {"extension": ".csv"}, "assign": {"role": "component"}, "grain": "dir",
                   "basis": "convention", "confidence": "high", "evidence": "a folder of csv files"}]})
    listing = tmp_path / "paths.tsv"
    listing.write_text(f"{NFD}/a.csv\t10\n", encoding="utf-8")
    Recognizer(p).run(listing, tmp_path / "out")
    findings = [json.loads(line) for line in (tmp_path / "out" / "findings.jsonl").read_text(encoding="utf-8").splitlines()]
    (f,) = [x for x in findings if x["rule_id"] == "R-csv"]
    assert f["path"] == NFD and f["path"].encode("utf-8") == NFD.encode("utf-8")      # reported as found, byte for byte
    assert f["finding_id"] == expected("synthetic", "0", "R-csv", NFC)                  # identified as on every other host
