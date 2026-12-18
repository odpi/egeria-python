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


def test_counts_list_the_checked_types_then_others_then_unread():
    annotations = [_result(violationType="MISNAMED"), _result(violationType="MISNAMED"),
                   _result(violationType="SOMETHING_NEW"), {"properties": {}}]
    counts = sr.count_violations(annotations, names.SPECIFICATION_VIOLATION_TYPES)
    assert list(counts)[:8] == list(names.SPECIFICATION_VIOLATION_TYPES)
    assert counts["MISNAMED"] == 2 and counts["TOO_MANY"] == 0
    assert list(counts)[8:] == ["SOMETHING_NEW", None] and counts[None] == 1


def test_eight_distinct_types():
    assert len(set(names.SPECIFICATION_VIOLATION_TYPES)) == 8


def _egeria_violation(violation, annotation_type):
    """A PathViolationAnnotation as FolderSurveyService writes it (#9518): the new keys are in actionProperties."""
    return {"guid": "g", "typeName": names.PATH_VIOLATION_ANNOTATION, "elementHeader": {},
            "properties": {names.ANNOTATION_TYPE: annotation_type, "offendingPath": "sub-01/x",
                           names.ACTION_PROPERTIES: {"violationType": violation, "ruleId": "bids-dataset:AO-subject",
                                                     "layoutSpecification": SPEC}}}


@pytest.mark.parametrize("violation", names.SPECIFICATION_VIOLATION_TYPES)
def test_egerias_violation_shape_is_read(violation):
    annotation = _egeria_violation(violation, names.SPECIFICATION_ANNOTATION_TYPE_BY_VIOLATION_TYPE[violation])
    assert sr.violation_type(annotation) == violation
    assert sr.rule_label(annotation) == "bids-dataset:AO-subject"
    assert sr.governing_layout(annotation) == SPEC


@pytest.mark.parametrize("violation", names.SPECIFICATION_VIOLATION_TYPES)
def test_each_annotation_type_alone_gives_its_violation_type(violation):
    annotation_type = names.SPECIFICATION_ANNOTATION_TYPE_BY_VIOLATION_TYPE[violation]
    assert sr.violation_type({"properties": {names.ANNOTATION_TYPE: annotation_type}}) == violation


def test_counts_of_egerias_violations():
    annotations = [_egeria_violation("MISNAMED", "Misnamed Path"),
                   _egeria_violation("MISSING_CONTENT_FIELD", "Missing File Field")]
    assert sr.count_violations(annotations) == {"MISNAMED": 1, "MISSING_CONTENT_FIELD": 1}


def test_zeros_are_listed_only_for_the_types_the_survey_checked():
    annotations = [_egeria_violation("TOO_MANY", "Too Many Path Matches")]
    template_survey = list(names.ANNOTATION_TYPE_BY_VIOLATION_TYPE)
    counts = sr.count_violations(annotations, template_survey)
    assert counts == {"MISSING_REQUIRED": 0, "UNEXPECTED_FILE": 0, "UNEXPECTED_DIRECTORY": 0, "TOO_MANY": 1}
    assert "MISNAMED" not in counts
