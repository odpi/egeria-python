# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Reading a folder survey's layout results, before and after the specification model (0583)."""
from __future__ import annotations

import json

import pytest

from pyegeria.core import egeria_layout_names as names
from pyegeria.layout import survey_results as sr

SPEC = "DataFolderLayoutSpecification::bids-dataset::0.1.1"


def _result(**json_props) -> dict:
    """An annotation as DataDiscovery returns it, its jsonProperties a JSON string as Egeria stores them."""
    return {"guid": "g", "typeName": names.PATH_VIOLATION_ANNOTATION,
            "properties": {sr.JSON_PROPERTIES: json.dumps(json_props)}, "elementHeader": {}}


def test_the_specification_key_is_read():
    annotation = _result(layoutSpecification=SPEC)
    assert sr.governing_layout(annotation) == SPEC
    assert sr.layout_model(annotation) == "specification"


def test_a_survey_before_0583_is_still_read():
    annotation = _result(layoutStandard="DirectorySchemaType::cae")
    assert sr.governing_layout(annotation) == "DirectorySchemaType::cae"
    assert sr.layout_model(annotation) == "template"


def test_the_specification_key_wins_when_both_are_there():
    assert sr.governing_layout(_result(layoutSpecification=SPEC, layoutStandard="old")) == SPEC


@pytest.mark.parametrize("raw", [None, "not json", "[1, 2]", 7])
def test_unreadable_json_properties_read_as_nothing(raw):
    annotation = {"properties": {sr.JSON_PROPERTIES: raw}}
    assert sr.json_properties(annotation) == {}
    assert (sr.governing_layout(annotation), sr.violation_type(annotation), sr.rule_label(annotation)) == \
        (None, None, None)


def test_the_properties_themselves_may_be_given():
    assert sr.governing_layout({sr.JSON_PROPERTIES: {"layoutSpecification": SPEC}}) == SPEC


@pytest.mark.parametrize("violation", names.SPECIFICATION_VIOLATION_TYPES)
def test_each_of_the_eight_types_is_read_from_violation_type(violation):
    assert sr.violation_type(_result(violationType=violation, ruleId="bids-dataset:AO-root")) == violation


def test_the_older_annotation_types_give_their_violation_type():
    for violation, annotation_type in names.ANNOTATION_TYPE_BY_VIOLATION_TYPE.items():
        assert sr.violation_type({"properties": {names.ANNOTATION_TYPE: annotation_type}}) == violation


def test_the_single_type_before_the_split_is_not_guessed():
    annotation = {"properties": {names.ANNOTATION_TYPE: names.PATH_VIOLATION_LEGACY_ANNOTATION_TYPE}}
    assert sr.violation_type(annotation) is None


def test_the_rule_label_is_read():
    assert sr.rule_label(_result(ruleId="bids-dataset:RQ-readme")) == "bids-dataset:RQ-readme"


def test_counts_list_all_eight_types_then_others_then_unread():
    annotations = [_result(violationType="MISNAMED"), _result(violationType="MISNAMED"),
                   _result(violationType="SOMETHING_NEW"), {"properties": {}}]
    counts = sr.count_violations(annotations)
    assert list(counts)[:8] == list(names.SPECIFICATION_VIOLATION_TYPES)
    assert counts["MISNAMED"] == 2 and counts["TOO_MANY"] == 0
    assert list(counts)[8:] == ["SOMETHING_NEW", None] and counts[None] == 1


def test_eight_distinct_types():
    assert len(set(names.SPECIFICATION_VIOLATION_TYPES)) == 8
