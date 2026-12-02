"""The property-value searches send `startsWith`, `endsWith` and `ignoreCase` to Egeria. They used to be dropped from
the FindPropertyNamesProperties body, so every such search matched "contains, ignoring case" whatever the caller
passed. Each test captures the body actually sent. No live server."""
import json

import pytest

from pyegeria.models import FindPropertyNamesRequestBody
from pyegeria.omvs.classification_explorer import ClassificationExplorer

pytestmark = pytest.mark.unit


class _Response:
    def json(self):
        return {"relatedHTTPCode": 200, "elements": [], "relationships": []}


def _client(calls, monkeypatch):
    monkeypatch.setattr(ClassificationExplorer, "check_connection", lambda self: "test")
    client = ClassificationExplorer("view-server", "https://localhost:1", "user", "pwd")

    async def fake_make_request(method, url, payload=None, *args, **kwargs):
        calls.append(json.loads(payload) if isinstance(payload, str) else payload)
        return _Response()

    client._async_make_request = fake_make_request
    return client


def test_the_body_model_accepts_the_three_options_under_egerias_names():
    body = FindPropertyNamesRequestBody.model_validate(
        {"class": "FindPropertyNamesProperties", "propertyValue": "E", "propertyNames": ["p"],
         "startsWith": True, "endsWith": False, "ignoreCase": False})
    sent = json.loads(body.model_dump_json(exclude_none=True, by_alias=True))
    assert (sent["startsWith"], sent["endsWith"], sent["ignoreCase"]) == (True, False, False)
    bare = json.loads(FindPropertyNamesRequestBody.model_validate(
        {"class": "FindPropertyNamesProperties", "propertyValue": "E"}).model_dump_json(
        exclude_none=True, by_alias=True))
    assert not {"startsWith", "endsWith", "ignoreCase"} & set(bare)


@pytest.mark.asyncio
@pytest.mark.parametrize("options", [
    {"starts_with": False, "ends_with": False, "ignore_case": True},
    {"starts_with": True, "ends_with": True, "ignore_case": False},
    {"starts_with": False, "ends_with": True, "ignore_case": False},
])
async def test_the_relationship_search_sends_the_options_it_was_given(monkeypatch, options):
    calls: list = []
    await _client(calls, monkeypatch)._async_find_relationships_with_property_value(
        "E", ["propertyName"], "SpecificationPropertyAssignment", **options)
    body = calls[0]
    assert (body["startsWith"], body["endsWith"], body["ignoreCase"]) == (
        options["starts_with"], options["ends_with"], options["ignore_case"])


@pytest.mark.asyncio
async def test_the_element_search_sends_the_options_it_was_given(monkeypatch):
    calls: list = []
    await _client(calls, monkeypatch)._async_get_elements_by_property_value(
        "E", ["qualifiedName"], starts_with=False, ends_with=False, ignore_case=True)
    body = calls[0]
    assert body["class"] == "FindPropertyNamesProperties"
    assert (body["startsWith"], body["endsWith"], body["ignoreCase"]) == (False, False, True)


@pytest.mark.asyncio
async def test_a_search_string_find_is_unchanged(monkeypatch):
    calls: list = []
    from pyegeria.omvs.project_manager import ProjectManager

    monkeypatch.setattr(ProjectManager, "check_connection", lambda self: "test")
    client = ProjectManager("view-server", "https://localhost:1", "user", "pwd")

    async def fake_make_request(method, url, payload=None, *args, **kwargs):
        calls.append(json.loads(payload))
        return _Response()

    client._async_make_request = fake_make_request
    await client._async_find_projects("x", starts_with=False, ends_with=True, ignore_case=False)
    assert calls[0]["class"] == "SearchStringRequestBody"
    assert (calls[0]["startsWith"], calls[0]["endsWith"], calls[0]["ignoreCase"]) == (False, True, False)
