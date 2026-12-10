# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""The annotation properties odpi/egeria #9500 (b66fa79c) adds, and its path violation annotation types.

- AnnotationProperties, and so every annotation subclass, has annotationSubject, measurementScope,
  measurementState and measurementTime; a create body carrying them sends them (pyegeria's models drop a key they
  don't declare, and the properties-class table refuses one Egeria doesn't read);
- measurementState is free text: a value outside Egeria's MeasurementState list is sent as given;
- the four path violation annotationType names and the measurement states are in egeria_layout_names.

No live server.
"""
import json

import pytest

from md_processing.md_processing_utils.properties_class_fields import (
    PROPERTIES_CLASS_FIELDS,
)
from pyegeria.core import egeria_layout_names as layout
from pyegeria.models import models
from pyegeria.omvs.data_discovery import DataDiscovery

NEW_FIELDS = ("annotationSubject", "measurementScope", "measurementState", "measurementTime")
SERVER, PLATFORM = "view-server", "https://localhost:1"
REPORT_GUID = "5e9e0000-0000-4000-8000-0000000e9e01"


def _annotation_classes():
    return [name for name, (kind, fields) in PROPERTIES_CLASS_FIELDS.items()
            if kind == "entity" and "annotationType" in fields]


def test_every_annotation_class_reads_the_new_fields():
    classes = _annotation_classes()
    assert "AnnotationProperties" in classes and "PathViolationAnnotationProperties" in classes
    assert len(classes) >= 22
    for name in classes:
        assert set(NEW_FIELDS) <= set(PROPERTIES_CLASS_FIELDS[name][1]), name


@pytest.mark.parametrize("model", [models.AnnotationProperties, models.ResourceMeasureAnnotationProperties,
                                   models.SecurityFindingAnnotationProperties])
def test_the_models_send_the_new_fields_by_their_egeria_names(model):
    class_name = model.__name__
    props = model.model_validate({"class": class_name, "qualifiedName": "q", "displayName": "d", "annotationType": "Unexpected File",
                                  "annotationSubject": "/data/x.tmp", "measurementScope": "loading_bay",
                                  "measurementState": "nothing found",
                                  "measurementTime": "2026-12-07T20:23:00Z"})
    sent = json.loads(props.model_dump_json(by_alias=True, exclude_none=True))
    assert sent["annotationSubject"] == "/data/x.tmp"
    assert sent["measurementScope"] == "loading_bay"
    assert sent["measurementState"] == "nothing found"
    assert sent["measurementTime"].startswith("2026-12-07T20:23:00")


def test_measurement_state_is_free_text():
    props = models.AnnotationProperties.model_validate({"class": "AnnotationProperties", "qualifiedName": "q", "displayName": "d",
                                                         "measurementState": "partly measured"})
    assert props.measurement_state == "partly measured"
    assert "partly measured" not in layout.MEASUREMENT_STATES


@pytest.mark.asyncio
async def test_create_annotation_sends_the_new_fields(monkeypatch):
    monkeypatch.setattr(DataDiscovery, "check_connection", lambda self: "test")
    client = DataDiscovery(SERVER, PLATFORM, "user", "pwd")
    sent = []

    class _Response:
        status_code = 200

        def json(self):
            return {"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": "a0000000-0000-4000-8000-00000000a001"}

    async def fake_make_request(method, url, payload=None, *args, **kwargs):
        sent.append(json.loads(payload) if isinstance(payload, str) else payload)
        return _Response()
    client._async_make_request = fake_make_request
    body = {"class": "NewElementRequestBody", "parentGUID": REPORT_GUID,
            "parentRelationshipTypeName": "ReportedAnnotation",
            "properties": {"class": "AnnotationProperties", "typeName": "Annotation", "qualifiedName": "q",
                           "annotationType": "Missing Required Path", "annotationSubject": "/data/README.md",
                           "measurementScope": "folder", "measurementState": "measured",
                           "measurementTime": "2026-12-07T20:23:00Z"}}
    await client._async_create_annotation(body)
    props = sent[-1]["properties"]
    for field in NEW_FIELDS:
        assert field in props, (field, props)
    assert props["annotationSubject"] == "/data/README.md"


def test_the_path_violation_annotation_types():
    assert layout.PATH_VIOLATION_ANNOTATION_TYPES == ("Missing Required Path", "Unexpected File",
                                                      "Unexpected Directory", "Too Many Path Matches")
    assert layout.PATH_VIOLATION_LEGACY_ANNOTATION_TYPE == "Path Violation"
    assert layout.MEASUREMENT_STATES == ("measured", "nothing found", "not measured", "not applicable", "failed")
    assert (layout.ANNOTATION_SUBJECT, layout.MEASUREMENT_SCOPE, layout.MEASUREMENT_STATE,
            layout.MEASUREMENT_TIME) == NEW_FIELDS


# --- Dr.Egeria: the security finding and posture commands carry the four fields ------------------------------

ATTRIBUTES = {"Annotation Subject": "annotationSubject", "Measurement Scope": "measurementScope",
              "Measurement State": "measurementState", "Measurement Time": "measurementTime"}
COMMANDS = ("Create Security Finding", "Create Vulnerability Finding", "Create Penetration Test Finding",
            "Create Security Posture Summary")


def test_the_commands_offer_the_four_attributes():
    from md_processing.md_processing_utils.md_processing_constants import (
        get_command_spec,
        load_commands,
    )
    load_commands()
    for command in COMMANDS:
        spec = get_command_spec(command)
        names = {a["name"] for a in spec["Attributes"]}
        assert set(ATTRIBUTES) <= names, (command, set(ATTRIBUTES) - names)


@pytest.mark.parametrize("om_type", ["SecurityFindingAnnotation", "VulnerabilityAnnotation",
                                     "PenetrationTestFindingAnnotation", "SecurityPostureAnnotation"])
def test_the_processor_sends_them_and_egeria_reads_them(om_type):
    from md_processing.v2.security_officer import _annotation_properties
    values = {"Annotation Subject": "/data/x.csv", "Measurement Scope": "landing folder",
              "Measurement State": "not applicable", "Measurement Time": "2026-12-07T20:00:00Z"}
    props = _annotation_properties(om_type, "q", {a: {"value": v} for a, v in values.items()})
    for attribute, key in ATTRIBUTES.items():
        assert props[key] == values[attribute]
        assert key in PROPERTIES_CLASS_FIELDS[props["class"]][1], (props["class"], key)


def test_blank_fields_are_left_to_egeria():
    from md_processing.v2.security_officer import _annotation_properties
    props = _annotation_properties("SecurityFindingAnnotation", "q", {a: {"value": ""} for a in ATTRIBUTES})
    assert not set(ATTRIBUTES.values()) & set(props)
