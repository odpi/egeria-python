# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""docs/layout-standards-and-formats.md is generated (pyegeria.layout.standards_page) and must stay current: every
shipped profile has a coverage row, no field is left blank, and the committed page is what the generator writes."""
from . import _paths  # noqa: F401
import re

import pytest
import yaml

from pyegeria.layout import standards_page as sp
from pyegeria.layout.profiles import ProfileError, SHIPPED_DIR, load_profile, parse_profile


def test_the_committed_page_is_current():
    assert sp.PAGE.is_file(), "docs/layout-standards-and-formats.md is missing: run python -m pyegeria.layout.standards_page"
    assert sp.PAGE.read_text(encoding="utf-8") == sp.render(), \
        "the page is stale: run python -m pyegeria.layout.standards_page and commit the result"


def test_check_mode_reports_a_stale_page(tmp_path, capsys):
    page = tmp_path / "page.md"
    page.write_text("old\n")
    assert sp.main(["--check", "--page", str(page)]) == 1
    assert sp.main(["--page", str(page)]) == 0
    assert sp.main(["--check", "--page", str(page)]) == 0


def test_every_shipped_profile_has_a_coverage_row_and_a_description():
    coverage = sp.load_coverage()
    for p in SHIPPED_DIR.glob("*.yaml"):
        assert p.stem in coverage["profiles"]
        assert load_profile(p.stem, SHIPPED_DIR).description, f"{p.stem} has no description"


def _coverage(tmp_path, mutate):
    doc = yaml.safe_load(sp.COVERAGE_FILE.read_text())
    mutate(doc)
    path = tmp_path / "coverage.yaml"
    path.write_text(yaml.safe_dump(doc))
    return path


def test_a_profile_without_a_row_is_refused(tmp_path):
    path = _coverage(tmp_path, lambda d: d["profiles"].pop("fea-sweep"))
    with pytest.raises(sp.CoverageError, match="fea-sweep"):
        sp.load_coverage(path)


@pytest.mark.parametrize("field", sp.COVERAGE_FIELDS)
def test_a_blank_field_is_refused_rather_than_shown_empty(tmp_path, field):
    path = _coverage(tmp_path, lambda d: d["profiles"]["cae-sweep"].__setitem__(field, ""))
    with pytest.raises(sp.CoverageError, match="none"):
        sp.load_coverage(path)


def test_a_level_outside_the_scale_is_refused(tmp_path):
    path = _coverage(tmp_path, lambda d: d["profiles"]["cae-sweep"].__setitem__("level", 7))
    with pytest.raises(sp.CoverageError, match="0-5"):
        sp.load_coverage(path)


def test_the_page_names_the_egeria_build_and_every_compound_rule():
    page, coverage = sp.render(), sp.load_coverage()
    assert f"`{coverage['egeria_build']}`" in page
    for rule in coverage["compound_asset_rules"]:
        assert f"`{rule['rule']}`" in page


def test_the_page_lists_every_format_egeria_reads():
    page, readers = sp.render(), sp.load_coverage()["format_readers"]
    for r in readers:
        assert f"| {r['format']} | {r['files']} | {r['reads']} |" in page


def test_missing_format_readers_are_refused(tmp_path):
    path = _coverage(tmp_path, lambda d: d.pop("format_readers"))
    with pytest.raises(sp.CoverageError, match="format_readers"):
        sp.load_coverage(path)


def test_bids_is_publishable_with_every_folder_checked():
    cells = next(line for line in sp.render().splitlines() if line.startswith("| `bids-dataset`")).split(" | ")
    assert cells[4].startswith("publishable") and "requirements only" not in cells[4] and cells[5] == "5, 10"


def test_the_page_says_nothing_of_the_older_layout_template():
    page = sp.render()
    assert "template" not in page.split("## Shipped layout profiles")[0].lower() and "Template (" not in page
    assert "Egeria 6.3 and earlier don't check folder layouts." in page


def test_a_profile_egeria_cannot_take_says_why():
    """A refused profile: the page says why, and never shows an empty gap list for it."""
    raw = {"profile_id": "x", "version": "1", "extends": ["nowhere"]}
    words, gaps = sp._specification_cells(raw, {})
    assert words.startswith("not translated: x extends nowhere") and gaps == "not assessed (not translated)"


def test_the_public_page_names_no_private_corpus_or_host():
    page = sp.render().lower()
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", page)
    for word in ("testbed", "ground_truth", "cray", "rocky", "laz"):
        assert not re.search(rf"\b{word}\b", page), word


def test_description_must_be_a_string():
    doc = yaml.safe_load((SHIPPED_DIR / "generic-relevance.yaml").read_text())
    doc["description"] = ["not", "a", "string"]
    with pytest.raises(ProfileError, match="description"):
        parse_profile(doc, "x.yaml", SHIPPED_DIR)
