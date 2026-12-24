# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""The ectd-submission layout on two small made-up applications (samples/ectd_gen.py). It checks names only."""
from . import _paths
import json

import pytest

from pyegeria.layout import grammar
from pyegeria.layout.profiles import load_profile
from pyegeria.layout.recognize import Recognizer

from .samples import ectd_gen

PROFILE = load_profile("ectd-submission", _paths.PROFILES)
NAMES_ONLY = "Checks names only. It does not open files, compare checksums or validate a submission."


def survey(tmp_path, paths):
    listing = tmp_path / "paths.tsv"
    listing.write_text("".join(f"{p}\t1\n" for p in sorted(paths)), encoding="utf-8")
    Recognizer(PROFILE).run(listing, tmp_path / "out")
    return [json.loads(line) for line in (tmp_path / "out" / "findings.jsonl").read_text(encoding="utf-8").splitlines()]


def problems(tmp_path, paths):
    return sorted((f["path"], f["status"]) for f in survey(tmp_path, paths) if f["grain"] == "conformance")


def test_the_good_application_has_no_problems(tmp_path):
    assert problems(tmp_path, ectd_gen.good()) == []


def test_the_faulty_application_has_exactly_its_four_faults(tmp_path):
    assert problems(tmp_path, ectd_gen.faulty()) == sorted(ectd_gen.FAULTS)


def test_the_script_writes_the_lists_as_placeholder_files(tmp_path):
    ectd_gen.write(tmp_path)
    for name, paths in (("good", ectd_gen.good()), ("faulty", ectd_gen.faulty())):
        files = [p for p in (tmp_path / name).rglob("*") if p.is_file()]
        assert sorted(p.relative_to(tmp_path / name).as_posix() for p in files) == paths
        assert {p.read_text(encoding="utf-8") for p in files} == {ectd_gen.PLACEHOLDER}


@pytest.mark.parametrize("path", ["0000/m3/My Report.PDF", "0000/m5/" + "a-long-folder/" * 21 + "report.pdf"], ids=["bad name", "300 characters"])
def test_names_and_lengths_inside_a_module_are_not_checked_today(tmp_path, path):
    """Recorded so that nobody thinks they are."""
    assert problems(tmp_path, [*ectd_gen.good(), path]) == []


@pytest.mark.parametrize("path, reported", [("0000/index.xml.bak", "0000/index.xml.bak"), ("0000/run.log", "0000/run.log"),
                                            ("0000/.DS_Store", "0000/.DS_Store"), ("build/a.pdf", "build")])
def test_nothing_at_the_top_two_levels_is_hidden(tmp_path, path, reported):
    found = problems(tmp_path, [*ectd_gen.good(), path])
    assert [p for p, _ in found] == [reported]


@pytest.mark.parametrize("gone, found", [("0001/index.xml", [("0001/index.xml", "missing")]), ("0001/util/", [("0001/util", "missing")]),
                                         ("0001/m", [])])
def test_what_a_submission_must_hold(tmp_path, gone, found):
    assert problems(tmp_path, [p for p in ectd_gen.good() if not p.startswith(gone)]) == found


def test_util_without_dtd_and_a_number_that_isnt_four_digits(tmp_path):
    assert problems(tmp_path, [p.replace("0001/util/dtd", "0001/util/style") for p in ectd_gen.good()]) == [("0001/util/dtd", "missing")]
    assert problems(tmp_path, [p.replace("0001/", "1/") for p in ectd_gen.good()]) == [("1", "misnamed")]


def test_anything_else_in_util_is_accepted(tmp_path):
    assert problems(tmp_path, [*ectd_gen.good(), "0000/util/style/a.xsl", "0000/util/readme.txt"]) == []


def test_submissions_and_modules_are_components_and_every_file_has_a_role(tmp_path):
    found = survey(tmp_path, ectd_gen.good())
    kinds = {}
    for f in found:
        if f["grain"] == "component":
            kinds.setdefault(f["kind"], set()).add(f["path"])
    assert kinds == {"ectd-submission": {"0000", "0001", "0002"},
                     "ectd-module": {f"{n}/{m}" for n, modules in ectd_gen.SUBMISSIONS.items() for m in modules}}


def test_every_rule_can_apply_and_the_layout_says_what_it_does_not_do():
    assert grammar.uncheckable_rules(PROFILE.path_grammar, PROFILE.allowed_only, PROFILE.required) == []
    assert NAMES_ONLY in PROFILE.description and "copyright ICH" in PROFILE.description
    header = (_paths.PROFILES / "ectd-submission.yaml").read_text(encoding="utf-8").split("schema_version")[0]
    assert NAMES_ONLY in header and "copyright ICH" in header and "ICH doesn't endorse this layout" in header
