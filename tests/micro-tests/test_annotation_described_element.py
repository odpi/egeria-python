# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""create_annotation and Egeria's NewAnnotationRequestBody (odpi/egeria #9499).

- described_element_guid is sent as describedElementGUID, in a NewAnnotationRequestBody.
- A body with no described element is sent as before, as a NewElementRequestBody.
- A NewAnnotationRequestBody given by the caller, as a dict or a model, keeps its describedElementGUID.
- describedElementGUID in a NewElementRequestBody, a key Egeria would drop, is refused before sending; so is a
  described_element_guid that differs from the body's own, a blank one, and any other body class.
"""
import json

import pytest

from pyegeria.core._exceptions import PyegeriaException
from pyegeria.core.egeria_6_4_bodies import REQUEST_CLASS_FIELDS
from pyegeria.models import NewAnnotationRequestBody, NewElementRequestBody
from pyegeria.omvs.data_discovery import DataDiscovery

REPORT = "SurveyReport-2b1c0b7e-0d1f-4c55-9a6e-1f0f3e1a5c11"
COLUMN = "RelationalColumn-6a8f1d22-5c3e-4b8e-9d17-0c2a4b6e8f90"
URL_TAIL = "/api/open-metadata/data-discovery/annotations"


def _body(**extra):
    return {"class": "NewElementRequestBody", "parentGUID": REPORT,
            "parentRelationshipTypeName": "ReportedAnnotation", "isOwnAnchor": False, "anchorGUID": REPORT,
            "properties": {"class": "ResourceMeasureAnnotationProperties", "qualifiedName": "run-1::measure",
                           "annotationType": "Row Count", "resourceProperties": {"rows": "12"}}, **extra}


class _Response:
    def json(self):
        return {"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": "ResourceMeasureAnnotation-new"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(DataDiscovery, "check_connection", lambda self: "test")
    c = DataDiscovery("view-server", "https://localhost:1", "user", "pwd")
    c.sent = []

    async def fake_make_request(method, url, payload=None, *args, **kwargs):
        c.sent.append((method, url, json.loads(payload)))
        return _Response()

    c._async_make_request = fake_make_request
    return c


def _only_body(client):
    [(method, url, body)] = client.sent
    assert method == "POST" and url.endswith(URL_TAIL)
    return body


def test_described_element_is_sent_in_an_annotation_request_body(client):
    assert client.create_annotation(_body(), described_element_guid=COLUMN) == "ResourceMeasureAnnotation-new"
    body = _only_body(client)
    assert body["class"] == "NewAnnotationRequestBody"
    assert body["describedElementGUID"] == COLUMN
    assert body["parentGUID"] == REPORT and body["parentRelationshipTypeName"] == "ReportedAnnotation"
    assert body["properties"]["resourceProperties"] == {"rows": "12"}


def test_a_body_without_a_described_element_is_sent_as_before(client):
    client.create_annotation(_body())
    body = _only_body(client)
    assert body["class"] == "NewElementRequestBody"
    assert "describedElementGUID" not in body


def test_an_annotation_request_body_dict_keeps_its_described_element(client):
    client.create_annotation(_body(**{"class": "NewAnnotationRequestBody", "describedElementGUID": COLUMN}))
    body = _only_body(client)
    assert body["class"] == "NewAnnotationRequestBody" and body["describedElementGUID"] == COLUMN


def test_an_annotation_request_body_model_keeps_its_described_element(client):
    model = NewAnnotationRequestBody.model_validate(
        _body(**{"class": "NewAnnotationRequestBody", "describedElementGUID": COLUMN}))
    client.create_annotation(model)
    assert _only_body(client)["describedElementGUID"] == COLUMN


def test_a_new_element_model_with_a_described_element_argument_becomes_an_annotation_body(client):
    client.create_annotation(NewElementRequestBody.model_validate(_body()), described_element_guid=COLUMN)
    body = _only_body(client)
    assert body["class"] == "NewAnnotationRequestBody" and body["describedElementGUID"] == COLUMN


def test_the_same_described_element_twice_is_accepted(client):
    client.create_annotation(_body(**{"class": "NewAnnotationRequestBody", "describedElementGUID": COLUMN}),
                             described_element_guid=COLUMN)
    assert _only_body(client)["describedElementGUID"] == COLUMN


@pytest.mark.parametrize("body, described, says", [
    (_body(describedElementGUID=COLUMN), None, "does not read describedElementGUID"),
    (_body(**{"class": "NewAnnotationRequestBody", "describedElementGUID": "Other-1"}), COLUMN, "give one of them"),
    (_body(), "  ", "non-blank"),
    (_body(**{"class": "NewRelationshipRequestBody"}), None, "not a 'NewRelationshipRequestBody'"),
    (_body(describedElementGuid=COLUMN), None, "does not read describedElementGuid"),
])
def test_refused_before_anything_is_sent(client, body, described, says):
    with pytest.raises(PyegeriaException) as raised:
        client._annotation_request_body(body, described)
    assert says in str(raised.value.__dict__) or says in str(raised.value)
    assert client.sent == []


def test_the_annotation_body_binds_what_egeria_reads():
    # NewAnnotationRequestBody extends NewElementRequestBody with describedElementGUID (odpi/egeria 38ae6032).
    assert set(REQUEST_CLASS_FIELDS["NewAnnotationRequestBody"]) == (
        set(REQUEST_CLASS_FIELDS["NewElementRequestBody"]) | {"describedElementGUID"})
