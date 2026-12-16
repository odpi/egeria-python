# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""pyegeria.layout.profile_to_template."""
import json
from pathlib import Path

import pytest

from pyegeria.core import directory_layout as dl
from pyegeria.layout import LayoutTemplateError, profile_to_template

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "egeria-layout"
CAE = json.loads((FIXTURES / "profiles" / "cae-sweep-conformance.json").read_text(encoding="utf-8"))
RELEVANCE = {"profile_id": "generic-relevance", "version": "0.1.0"}


def _cae():
    return profile_to_template(CAE, {"generic-relevance": RELEVANCE})


@pytest.mark.parametrize("case", ["cae-sweep-clean", "cae-sweep-faulty"])
def test_the_translation_is_the_surveyed_template(case):
    expected = (FIXTURES / "conformance" / case / "layout.template.txt").read_text(encoding="utf-8")

    assert _cae().template == expected


def test_what_is_not_carried_is_listed_with_its_gap():
    t = _cae()

    assert t.publishable and t.gaps == [1, 2, 6]
    assert [n["item"] for n in t.not_carried if n["gap"] == 1] == ["RQ-dp-deck", "RQ-dp-log", "RQ-dp-kpis"]
    assert [n["item"] for n in t.not_carried if n["gap"] == 2] == ["PG-dp-any"]
    assert "{cid}" in [n["item"] for n in t.not_carried if n["gap"] == 6]
    assert t.description().startswith("Translated from layout profile cae-sweep 0.1.0. Not carried: PG-dp-any (gap 2")
    assert all(isinstance(v, str) for v in t.additional_properties().values())


SMALL = {"profile_id": "tiny", "version": "1.0.0",
         "path_grammar": [
             {"id": "PG-run", "pattern": "run-{r}", "tokens": {"r": {"regex": "[0-9]+"}}},
             {"id": "PG-part", "pattern": "run-{r}/part={k}",
              "tokens": {"r": {"regex": "[0-9]+"}, "k": {"values": ["b", "aa"]}}},
             {"id": "PG-odd", "pattern": "run-{r}/odd{x}",
              "tokens": {"r": {"regex": "[0-9]+"}, "x": {"regex": "[0-9]++"}}}],
         "allowed_only": [
             {"id": "AO-root", "under": ".", "dirs": ["PG-run"]},
             {"id": "AO-run", "under": ["PG-run"], "dirs": ["PG-part", "PG-odd"],
              "files": ["notes.txt", "done.flag"]}],
         "required": [{"id": "RQ-done", "of": "PG-run", "path": "done.flag", "when_absent": "part=*"}],
         "content_checks": [{"id": "C"}]}


def test_values_tokens_conditions_and_other_gaps():
    t = profile_to_template(SMALL)

    # PG-odd cannot be written, so Egeria must not judge the folder that allows it.
    assert t.template.splitlines() == ["run-{r:[0-9]+}/ [optional] [multiple]"]
    assert t.not_judged == ["run-{r}"]
    assert [(n["gap"], n["item"]) for n in t.not_carried] == [
        (9, "PG-odd (x)"), (1, "RQ-done"), (5, "content_checks"), (9, "PG-run contents"), (6, "{r}")]

    t = profile_to_template({**SMALL, "path_grammar": SMALL["path_grammar"][:2],
                             "allowed_only": [SMALL["allowed_only"][0], {**SMALL["allowed_only"][1], "dirs": ["PG-part"]}]})
    assert t.template.splitlines() == [
        "run-{r:[0-9]+}/ [optional] [multiple]",
        "run-{r:[0-9]+}/done.flag [optional]",
        "run-{r:[0-9]+}/notes.txt [optional]",
        "run-{r:[0-9]+}/part={k:aa|b}/ [optional] [multiple]"]
    assert t.not_judged == []
    assert dl.segments_to_template(dl.template_to_segments(t.template)) == t.template


def test_a_profile_with_no_conformance_part_is_not_publishable():
    t = profile_to_template(RELEVANCE)

    assert (t.template, t.publishable, t.not_carried) == ("", False, [])


@pytest.mark.parametrize("profile, extended, words", [
    ({"version": "1"}, None, "profile_id"),
    (CAE, None, "was not supplied"),
    (CAE, {"generic-relevance": {**RELEVANCE, "required": [{"id": "x", "path": "a"}]}}, "inherited"),
    ({**SMALL, "required": [{"id": "RQ", "for_each": "x"}]}, None, "not translated"),
    ({**SMALL, "allowed_only": [{"id": "AO", "under": ".", "dirs": ["PG-none"]}]}, None, "does not define"),
    ({**SMALL, "allowed_only": [{"id": "AO", "under": [".", "PG-run"], "dirs": ["PG-run"]}]}, None, "below itself"),
    ({**SMALL, "path_grammar": [{"pattern": "a"}]}, None, "expected shape"),
], ids=["no-id", "base-missing", "inherited", "for-each", "unknown-pattern", "cycle", "malformed"])
def test_a_profile_that_cannot_be_translated_is_refused(profile, extended, words):
    with pytest.raises(LayoutTemplateError) as raised:
        profile_to_template(profile, extended)

    assert words in str(raised.value)
