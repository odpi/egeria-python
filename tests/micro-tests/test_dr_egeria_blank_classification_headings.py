# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""A blank classification heading leaves the existing value unchanged.

Documents go through the real extractor, parser, dispatcher, processors and pyegeria clients (dre_wire_harness), and
each test looks at the requests pyegeria would send. The term is a real response from Egeria. No live server.
"""
import importlib.util
import json
import pathlib

import pytest

from md_processing.v2.curation import CLASSIFICATION_METHODS

_here = pathlib.Path(__file__).parent
_spec = importlib.util.spec_from_file_location("dre_wire_harness", _here / "dre_wire_harness.py")
h = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h)

TEMPLATES = _here.parents[1] / "sample-data" / "templates"
TERM = json.loads((_here.parent / "fixtures" / "dr-egeria" / "glossary_term_real_shape_2026_12_10.json")
                  .read_text())["term"]
NAME = TERM["properties"]["qualifiedName"]
GUID = h.guid_of(NAME)
TERM["elementHeader"]["guid"] = GUID

# heading: (the classification, a value to write, the part of the request that shows it)
HEADINGS = {
    "Confidentiality Classification": ("Confidentiality", "SENSITIVE", {"confidentialityLevel": 3}),
    "Confidence Classification": ("Confidence", "AUTHORITATIVE", {"confidenceLevel": 3}),
    "Criticality Classification": ("Criticality", "CRITICAL", {"criticalityLevel": 3}),
    "Retention Classification": ("Retention", "TEMPORARY", {"retentionBasis": 1}),
    "Impact Classification": ("Impact", "UNCLASSIFIED", {"severityLevel": 0}),
    "Security Tags": ("Security Tags", "tag one, tag two", {"securityLabels": ["tag one", "tag two"]}),
    "Policy Management Point": ("Policy Management Point", '{"point_type": "PolicyDecisionPoint", "name": "one"}',
                                {"pointType": "PolicyDecisionPoint", "label": "one"}),
    "Class Word Classification": ("Class Word", "True", {}),
    "Modifier Classification": ("Modifier", "True", {}),
    "Prime Word Classification": ("Prime Word", "True", {}),
}
YES_NO = [k for k in HEADINGS if HEADINGS[k][1] == "True"]
VERBS = pytest.mark.parametrize("verb", ["Create", "Update"])


def _class(heading):
    return CLASSIFICATION_METHODS[HEADINGS[heading][0].replace(" ", "")].props_class


async def _run(monkeypatch, text, name=NAME):
    """Run `text`; Egeria holds the term, under `name` (None: it doesn't)."""
    reads = {f"terms/{h.guid_of(name)}": {"relatedHTTPCode": 200, "element": TERM}} if name else {}
    wire = await h.run_document(monkeypatch, text, names=(name,) if name else (), reads=reads)
    assert all(r["status"] == "success" for r in wire.results), wire.results
    return wire


def _doc(verb, *headings):
    """An update or re-run of the term; each heading is (name, value)."""
    return (f"## {verb} Glossary Term\n### Display Name\n{TERM['properties']['displayName']}\n"
            f"### Qualified Name\n{NAME}\n### Summary\nA new summary\n"
            + "".join(f"### {name}\n{value}\n" for name, value in headings))


def _set(wire):
    """The classifications it set: {properties class: properties}."""
    return {w["body"]["properties"]["class"]: w["body"]["properties"] for w in wire.writes
            if (w["body"] or {}).get("class") == "NewClassificationRequestBody"}


def _removed(wire):
    return [w["path"] for w in wire.writes if w["path"].rsplit("/", 1)[1] in ("remove", "delete")]


def _updated(wire):
    return [w for w in wire.writes if w["path"].endswith(f"terms/{GUID}/update")]


@pytest.mark.asyncio
@VERBS
@pytest.mark.parametrize("blank", ["", "   ", "\n"], ids=["nothing", "spaces", "an empty line"])
@pytest.mark.parametrize("heading", HEADINGS)
async def test_a_blank_heading_leaves_the_classification_unchanged(monkeypatch, verb, heading, blank):
    wire = await _run(monkeypatch, _doc(verb, (heading, blank)))
    assert _updated(wire), "the term itself is updated"
    assert _removed(wire) == [] and _set(wire) == {}


@pytest.mark.asyncio
@VERBS
async def test_headings_that_are_left_out_leave_the_classifications_unchanged(monkeypatch, verb):
    wire = await _run(monkeypatch, _doc(verb))
    assert _updated(wire) and _removed(wire) == [] and _set(wire) == {}


@pytest.mark.asyncio
@VERBS
@pytest.mark.parametrize("heading", HEADINGS)
async def test_a_value_sets_the_classification(monkeypatch, verb, heading):
    _, value, expected = HEADINGS[heading]
    others = [(name, "") for name in HEADINGS if name != heading]
    wire = await _run(monkeypatch, _doc(verb, (heading, value), *others))
    assert _set(wire) == {_class(heading): {"class": _class(heading), **expected}} and _removed(wire) == []


@pytest.mark.asyncio
@VERBS
@pytest.mark.parametrize("heading", YES_NO)
async def test_a_written_false_clears_a_yes_no_classification(monkeypatch, verb, heading):
    wire = await _run(monkeypatch, _doc(verb, (heading, "False")))
    [path] = _removed(wire)
    assert GUID in path and "is-" + HEADINGS[heading][0].lower().replace(" ", "-") in path
    assert _set(wire) == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("heading", HEADINGS)
async def test_declassify_removes_the_classification(monkeypatch, heading):
    wire = await _run(monkeypatch, f"## Declassify {HEADINGS[heading][0]}\n### Target Element\n{NAME}\n")
    [path] = _removed(wire)
    assert GUID in path


@pytest.mark.asyncio
@pytest.mark.parametrize("level", ["basic", "advanced"])
async def test_the_shipped_term_template_with_only_the_name(monkeypatch, level):
    text = (TEMPLATES / level / "Glossary" / "Create_Glossary_Term.md").read_text()
    if level == "advanced":
        assert all(f"### {heading}" in text for heading in HEADINGS)
    head, rest = text.split("### Display Name", 1)
    help_text, rest = rest.split("\n### ", 1)
    text = f"{head}### Display Name{help_text}\nTimestamp\n\n### {rest}"

    new = await _run(monkeypatch, text, name=None)
    [create] = [w for w in new.writes if w["path"].endswith("glossaries/terms")]
    again = await _run(monkeypatch, text, name=create["body"]["properties"]["qualifiedName"])
    assert not [w for w in again.writes if w["path"].endswith("glossaries/terms")], "the run again finds the term"
    for wire in (new, again):
        assert _removed(wire) == [] and _set(wire) == {}
