# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""AutomatedCuration.create_element_from_generic_template: the template check and the body it sends.

- The template GUID must be among the technology type's catalogTemplates; otherwise a PyegeriaException naming
  the technology type and "needs Egeria 6.4+" is raised, and no create is sent. There is no fallback to another
  template.
- A None placeholder value reaches the JSON handed to _async_make_request as an explicit null (not dropped, not
  ""), and the body carries "isTemplateSubstitute": false.
- Neither body_slimmer nor _placeholder_values is used on this path.

GUIDs are made up, except the template GUIDs, which are Egeria's. No live server.
"""
import json

import pytest

from pyegeria import PyegeriaException
from pyegeria.omvs import automated_curation as ac_module
from pyegeria.omvs.automated_curation import AutomatedCuration

PLATFORM = "https://localhost:1"
SERVER = "view-server"
ROOT = f"{PLATFORM}/servers/{SERVER}/api/open-metadata/automated-curation/"
DATA_STORE = "485b0be5-60f6-4a2e-9eca-5c5f4bbc152d"
NEW_GUID = "0a9e9a52-0000-4000-8000-00000000c0de"
OTHER_TEMPLATE = "7c1d2e3f-0000-4000-8000-000000000001"


class _Response:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def _report(*template_guids):
    return {"class": "TechnologyTypeReportResponse", "relatedHTTPCode": 200,
            "element": {"name": "Data Store",
                        "catalogTemplates": [{"relatedElement": {"elementHeader": {"guid": g}}}
                                             for g in template_guids]}}


def _client(monkeypatch, report):
    monkeypatch.setattr(AutomatedCuration, "check_connection", lambda self: "test")
    client = AutomatedCuration(SERVER, PLATFORM, "user", "pwd")
    client.calls = []

    async def fake_make_request(method, url, payload=None, *args, **kwargs):
        path = url[len(ROOT):] if url.startswith(ROOT) else url
        client.calls.append({"method": method, "path": path, "payload": payload, "kwargs": kwargs})
        if path == "technology-types/by-name":
            return _Response(report)
        return _Response({"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": NEW_GUID})
    client._async_make_request = fake_make_request
    return client


def _creates(client):
    return [c for c in client.calls if c["path"] == "catalog-templates/new-element"]


@pytest.fixture(autouse=True)
def _no_shared_placeholder_helpers(monkeypatch):
    """The generic template path must not use the shared helpers that drop or rewrite None."""
    def refuse(*args, **kwargs):
        raise AssertionError("the generic template path used a shared placeholder helper")
    monkeypatch.setattr(ac_module, "body_slimmer", refuse)
    monkeypatch.setattr(AutomatedCuration, "_placeholder_values", staticmethod(refuse))


@pytest.mark.asyncio
async def test_create_sends_null_inside_placeholder_values(monkeypatch):
    client = _client(monkeypatch, _report(DATA_STORE))
    guid = await client._async_create_element_from_generic_template(
        "Data Store", DATA_STORE, {"displayName": "Sales store", "description": None, "networkAddress": "h:1"})
    assert guid == NEW_GUID
    [create] = _creates(client)
    assert isinstance(create["payload"], str) and create["kwargs"].get("is_json") is True
    assert '"description":null' in create["payload"].replace(" ", "")
    body = json.loads(create["payload"])
    assert body["class"] == "TemplateRequestBody"
    assert body["templateGUID"] == DATA_STORE
    assert body["placeholderPropertyValues"] == {"displayName": "Sales store", "description": None,
                                                 "networkAddress": "h:1"}
    assert "isTemplateSubstitute" in body and body["isTemplateSubstitute"] is False


@pytest.mark.asyncio
async def test_template_check_comes_first(monkeypatch):
    client = _client(monkeypatch, _report(DATA_STORE))
    await client._async_create_element_from_generic_template("Data Store", DATA_STORE, {"displayName": "x"})
    assert [c["path"] for c in client.calls] == ["technology-types/by-name", "catalog-templates/new-element"]
    assert json.loads(json.dumps(client.calls[0]["payload"]))["filter"] == "Data Store"


@pytest.mark.asyncio
@pytest.mark.parametrize("report", [
    _report(),                       # the technology type has no catalog template
    _report(OTHER_TEMPLATE),         # only another template: no fallback to it
    {"class": "TechnologyTypeReportResponse", "relatedHTTPCode": 200},   # no technology type
], ids=["no templates", "other template only", "no technology type"])
async def test_missing_template_needs_6_4_and_sends_nothing(monkeypatch, report):
    client = _client(monkeypatch, report)
    with pytest.raises(PyegeriaException) as raised:
        await client._async_create_element_from_generic_template("Data Store", DATA_STORE, {"displayName": "x"})
    words = str(raised.value.message)
    assert "'Data Store'" in words and "needs Egeria 6.4+" in words and DATA_STORE in words
    assert not _creates(client)


def test_sync_create(monkeypatch):
    client = _client(monkeypatch, _report(DATA_STORE))
    assert client.create_element_from_generic_template("Data Store", DATA_STORE,
                                                       {"displayName": "x", "description": None}) == NEW_GUID
    [create] = _creates(client)
    assert json.loads(create["payload"])["placeholderPropertyValues"]["description"] is None
