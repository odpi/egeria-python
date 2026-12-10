# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""pyegeria.layout.check_layout and the name patterns a layout template may use."""
import json
from pathlib import Path

import pytest

from pyegeria.core import directory_layout as dl
from pyegeria.core import egeria_layout_names as names
from pyegeria.core._exceptions import PyegeriaException
from pyegeria.core.directory_layout_regex import shared_regex_problem
from pyegeria.layout import LayoutTemplateError, check_layout
from pyegeria.layout.egeria_check import misnamed_hints, read_entries

SUITE = Path(__file__).resolve().parent.parent / "fixtures" / "egeria-layout" / "conformance"
CASES = sorted(d.name for d in SUITE.iterdir() if d.is_dir())
PENDING = {"cae-sweep-faulty-gap1": "gap 1"}          # skipped by name, never passed; see each case's README.md


def _lines(case, file_name):
    return (SUITE / case / file_name).read_text(encoding="utf-8").splitlines()


def test_every_case_is_here():
    assert len(CASES) == 12


def test_pending_cases_exist_and_say_so():
    for name, gap in PENDING.items():
        assert name in CASES
        assert f"Pending {gap}" in (SUITE / name / "README.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("case", CASES)
def test_a_case_gives_egerias_findings_and_score(case):
    if case in PENDING:
        pytest.skip(f"pending {PENDING[case]}")
    expected = json.loads((SUITE / case / "expected.json").read_text(encoding="utf-8"))
    result = check_layout((SUITE / case / "layout.template.txt").read_text(encoding="utf-8"),
                          _lines(case, "tree.paths.tsv"))

    got = sorted(({"violationType": f["violationType"], "relativePath": f["offendingPath"],
                   "expectedPattern": f["expectedPattern"]} for f in result["findings"]),
                 key=lambda v: (v["relativePath"], v["violationType"], v["expectedPattern"]))
    assert got == expected["violations"]
    assert result["checkedCount"] == expected["checkedCount"]
    assert result["conformanceScore"] == expected["conformanceScore"]
    assert result["violationCount"] == len(result["findings"])
    for f in result["findings"]:
        assert f["annotationType"] == names.ANNOTATION_TYPE_BY_VIOLATION_TYPE[f["violationType"]]
        assert f["annotationType"] in names.PATH_VIOLATION_ANNOTATION_TYPES


def test_a_directory_a_line_passes_through_is_required():
    result = check_layout("a/b.txt [optional]\n", [])

    assert result["findings"] == [{"annotationType": "Missing Required Path", "violationType": "MISSING_REQUIRED",
                                   "offendingPath": "", "expectedPattern": "a/"}]
    assert (result["checkedCount"], result["conformanceScore"]) == (1, 0)


def test_a_template_with_no_segments_checks_nothing():
    result = check_layout("# nothing\n", ["a.txt"])

    assert (result["findings"], result["checkedCount"], result["conformanceScore"]) == ([], 0, 100)


def test_the_score_rounds_down():
    entries = [f"f{i}.csv" for i in range(2)] + ["x.bin"]

    assert check_layout("{n}.csv [multiple]\n", entries)["conformanceScore"] == 66


def test_entries_are_relative_paths_and_a_size_field_is_ignored():
    tree = read_entries(["a/b.txt\t12", "./c.txt", "d/\tsymlink"])

    assert tree.dirs[""] == {"a": (True, False), "c.txt": (False, False), "d": (True, True)}
    for bad in ["/a", "a/../b", "a//b"]:
        with pytest.raises(ValueError):
            read_entries([bad])


def test_a_file_differing_only_in_case_gets_a_hint():
    result = check_layout("data/\ndata/kpis.json\n", ["data/Kpis.json"])

    assert misnamed_hints(result["findings"], allowed_files=["kpis.json"]) == {
        "data/Kpis.json": {"hint": "misnamed", "looks_like": "kpis.json", "reason": "case"}}


@pytest.mark.parametrize("rx", [
    "[0-9]{4}-[0-9]{2}-[a-z0-9-]+", "[0-9]+(\\.[0-9]+)?", "\\d{3}", "\\D", "a|b", "(?=x)x", "(?!)", "a*?", "[^/]",
    "(?:ab)+", "[]a]", "\\x41", "a\\.b"])
def test_a_regex_both_read_the_same_way_is_accepted(rx):
    assert shared_regex_problem(rx) is None


@pytest.mark.parametrize("rx", [
    "(?P<n>a)", "(?<n>a)", "(?i)a", "a++", "(?>a)", "(?<=a)b", "\\w+", "\\s", "^a$", "a\\b", "[a-z&&[^b]]", "[[a]]",
    "a{", "x}", "x{,3}", "(a)\\1", "(", "a{2,1}",
    # read by Python and refused, or read differently, by Java
    "a(?#c)b", "\\v", "[\\b]", "\\0", "\\101", "\\U00000041", "\\N{DASH}",
    # a numeric escape inside a class: Python reads a control character, Java refuses (probed with Java 27)
    "[\\1]", "[\\7]", "[\\12]", "[\\17]", "a[\\2]b"])
def test_a_regex_outside_the_shared_subset_is_refused(rx):
    assert shared_regex_problem(rx) is not None


def test_a_refused_template_says_why_and_is_a_value_error():
    for read in (dl.template_to_segments, lambda t: check_layout(t, [])):
        with pytest.raises(LayoutTemplateError) as raised:
            read("{name:\\w+}.txt\n")
        assert isinstance(raised.value, ValueError) and isinstance(raised.value, PyegeriaException)
        assert "read the same way" in str(raised.value)


def test_a_segment_written_on_its_own_is_checked_too():
    with pytest.raises(LayoutTemplateError):
        dl.check_segments([{"segmentType": "file", "namePattern": "{n:\\w+}"}], "test")


def test_a_digit_is_an_ascii_digit_as_in_java():
    result = check_layout("run{n:\\d}\n", ["run\u0663"])

    assert [f["violationType"] for f in result["findings"]] == ["UNEXPECTED_FILE", "MISSING_REQUIRED"]


@pytest.mark.parametrize("pattern, name, matches", [
    ("run_{n:\\d+}.csv", "run_12.csv", True), ("run_{n:\\d+}.csv", "run_12xcsv", False),
    ("{any}", "x y", True), ("{any:}", "x", True), ("a+b", "a+b", True), ("a+b", "aab", False),
    ("v{x:[0-9]{2}}-{y:a|b}", "v10-b", True)])
def test_a_name_pattern_compiles_as_egeria_compiles_it(pattern, name, matches):
    assert bool(dl.compile_name_pattern(pattern).fullmatch(name)) is matches
