"""The relationship searches answer with a list under `relationships`; the element searches answer under `elements`.
`_async_find_request` used to read only `elements`, so find_relationships_with_property_value always reported
"No elements found". Each test fakes the HTTP answer; no live server."""
import json

import pytest

from pyegeria.core._server_client import NO_ELEMENTS_FOUND
from pyegeria.omvs.classification_explorer import ClassificationExplorer
from pyegeria.omvs.project_manager import ProjectManager

pytestmark = pytest.mark.unit

RELATIONSHIP = {
    "relationshipGUID": "rel-1", "elementGUIDAtEnd1": "e1", "elementGUIDAtEnd2": "e2",
    "relationshipProperties": {"propertyValueMap": {
        "propertyName": {"class": "PrimitiveTypePropertyValue", "typeName": "string",
                         "primitiveValue": "placeholderProperty"}}},
}


class _Response:
    def __init__(self, answer):
        self.answer = answer

    def json(self):
        return self.answer


def _client(cls, answer, calls, monkeypatch):
    monkeypatch.setattr(cls, "check_connection", lambda self: "test")
    client = cls("view-server", "https://localhost:1", "user", "pwd")

    async def fake_make_request(method, url, payload=None, *args, **kwargs):
        calls.append({"url": url, "body": json.loads(payload) if isinstance(payload, str) else payload})
        return _Response(answer)

    client._async_make_request = fake_make_request
    return client


@pytest.mark.asyncio
@pytest.mark.parametrize("relationship_type, path", [
    (None, "/relationships/with-property-value-search"),
    ("SpecificationPropertyAssignment", "/relationships/SpecificationPropertyAssignment/with-property-value-search"),
])
async def test_the_relationship_search_returns_what_egeria_sends_under_relationships(
        monkeypatch, relationship_type, path):
    calls: list = []
    answer = {"class": "MetadataRelationshipSummariesResponse", "relatedHTTPCode": 200,
              "relationships": [RELATIONSHIP, dict(RELATIONSHIP, relationshipGUID="rel-2")]}
    client = _client(ClassificationExplorer, answer, calls, monkeypatch)

    found = await client._async_find_relationships_with_property_value(
        "E", ["propertyName"], relationship_type, starts_with=False)

    assert [r["relationshipGUID"] for r in found] == ["rel-1", "rel-2"]
    assert calls[0]["url"].endswith(path)
    assert calls[0]["body"]["class"] == "FindPropertyNamesProperties"


@pytest.mark.asyncio
async def test_an_answer_with_no_relationships_still_says_no_elements_found(monkeypatch):
    calls: list = []
    client = _client(ClassificationExplorer, {"class": "MetadataRelationshipSummariesResponse",
                                              "relatedHTTPCode": 200}, calls, monkeypatch)
    assert await client._async_find_relationships_with_property_value(
        "E", ["propertyName"], "SpecificationPropertyAssignment") == NO_ELEMENTS_FOUND


@pytest.mark.asyncio
async def test_the_relationship_search_does_not_read_a_field_named_elements(monkeypatch):
    calls: list = []
    client = _client(ClassificationExplorer, {"relatedHTTPCode": 200, "elements": [{"x": 1}]}, calls, monkeypatch)
    assert await client._async_find_relationships_with_property_value("E", ["propertyName"]) == NO_ELEMENTS_FOUND


@pytest.mark.asyncio
async def test_every_other_find_still_reads_elements(monkeypatch):
    calls: list = []
    element = {"elementHeader": {"guid": "p1"}, "properties": {"displayName": "P"}}
    client = _client(ProjectManager, {"relatedHTTPCode": 200, "elements": [element]}, calls, monkeypatch)
    assert await client._async_find_projects("P") == [element]
    # An answer carrying only `relationships` is not an element answer.
    client = _client(ProjectManager, {"relatedHTTPCode": 200, "relationships": [RELATIONSHIP]}, [], monkeypatch)
    assert await client._async_find_projects("P") == NO_ELEMENTS_FOUND
