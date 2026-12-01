# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""The Metadata Expert update-properties calls send Egeria's mergeUpdate, never replaceProperties.

Egeria's UpdatePropertiesRequestBody extends UpdateOptions, which reads only mergeUpdate (default true) and ignores
unknown keys. pyegeria used to send replaceProperties, which Egeria ignored, so a replace merged; and its model
didn't declare merge_update, so a caller's mergeUpdate: false was dropped before sending. These tests check the
request bodies offline, by recording the request each method would send. No live server.
"""
from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError

from md_processing.v2.metadata_expert import update_properties_body
from pyegeria.core._exceptions import PyegeriaException
from pyegeria.models.models import UpdatePropertiesRequestBody
from pyegeria.omvs.metadata_expert import MetadataExpert

PROPS = {"class": "EntityElementProperties", "propertyValueMap": {}}
#: The declared property types Dr.Egeria would read from the type definition (as test_metadata_expert_processors).
DECLARED = {"qualifiedName": ("string", "PRIMITIVE")}


def _dump(body: dict) -> dict:
    return UpdatePropertiesRequestBody.model_validate({"class": "UpdatePropertiesRequestBody", **body}).model_dump(
        by_alias=True, exclude_none=True)


# ------------------------------------------------------------------------------------------------ the model

@pytest.mark.parametrize("given, merge", [
    ({"replaceProperties": True}, False),
    ({"replaceProperties": False}, True),
    ({"replace_properties": True}, False),
    ({"mergeUpdate": False}, False),
    ({"mergeUpdate": True}, True),
    ({"merge_update": False}, False),
    ({"replaceProperties": True, "mergeUpdate": False}, False),
    ({"replaceProperties": False, "mergeUpdate": True}, True),
])
def test_the_flag_given_becomes_merge_update(given, merge):
    body = _dump({"properties": PROPS, **given})
    assert body["mergeUpdate"] is merge
    assert "replaceProperties" not in body


def test_a_caller_merge_update_false_is_no_longer_dropped():
    assert _dump({"mergeUpdate": False})["mergeUpdate"] is False


def test_no_flag_sends_no_merge_update():
    for dumped in (_dump({"properties": PROPS}),
                   UpdatePropertiesRequestBody.model_validate({"class": "UpdatePropertiesRequestBody"}).model_dump(
                       exclude_none=True)):
        assert "mergeUpdate" not in dumped and "merge_update" not in dumped
        assert "replaceProperties" not in dumped and "replace_properties" not in dumped


@pytest.mark.parametrize("given", [{"replaceProperties": True, "mergeUpdate": True},
                                   {"replaceProperties": False, "mergeUpdate": False}])
def test_a_contradicting_pair_is_refused(given):
    with pytest.raises(ValidationError, match="contradicts"):
        UpdatePropertiesRequestBody.model_validate({"class": "UpdatePropertiesRequestBody", **given})


@pytest.mark.parametrize("by_alias", [True, False])
def test_replace_properties_is_never_dumped(by_alias):
    model = UpdatePropertiesRequestBody.model_validate({"class": "UpdatePropertiesRequestBody",
                                                        "replaceProperties": True})
    dumped = model.model_dump(by_alias=by_alias)
    assert "replaceProperties" not in dumped and "replace_properties" not in dumped


# ------------------------------------------------------------------------------------- the three calls, as sent

def _client():
    with patch("pyegeria.core._base_server_client.BaseServerClient.check_connection", return_value=""):
        return MetadataExpert(view_server="vs", platform_url="https://localhost:9443", user_id="u", user_pwd="p")


def _recording(client):
    sent = []

    async def fake(method, url, body=None, **kwargs):
        sent.append((method, url, body))
        resp = MagicMock()
        resp.json = MagicMock(return_value={})
        return resp

    client._async_make_request = fake
    return sent


CALLS = [
    ("update_metadata_element_properties", ("e-guid",), "/metadata-elements/e-guid/update-properties"),
    ("reclassify_metadata_element", ("e-guid", "Confidence"),
     "/metadata-elements/e-guid/classifications/Confidence/update-properties"),
    ("update_related_elements_properties", ("r-guid",), "/related-elements/r-guid/update-properties"),
]


@pytest.mark.parametrize("given, merge", [({}, None), ({"replaceProperties": True}, False),
                                          ({"replaceProperties": False}, True), ({"mergeUpdate": False}, False)],
                         ids=["unset", "replace-true", "replace-false", "merge-false"])
@pytest.mark.parametrize("method, args, tail", CALLS, ids=[c[0] for c in CALLS])
def test_each_call_sends_merge_update_and_never_replace_properties(method, args, tail, given, merge):
    client = _client()
    sent = _recording(client)
    getattr(client, method)(*args, {"class": "UpdatePropertiesRequestBody", "properties": PROPS, **given})
    [(verb, url, body)] = sent
    assert verb == "POST" and url.endswith(tail)
    assert body.get("mergeUpdate") is merge
    assert "replaceProperties" not in body


# ------------------------------------------------------------------------------------------------- Dr.Egeria

@pytest.mark.parametrize("replace, merge", [("true", False), ("yes", False), ("false", True), ("no", True),
                                            (None, None), ("not a boolean", None)])
def test_dr_egeria_replace_properties_maps_to_merge_update(replace, merge):
    attributes = {} if replace is None else {"Replace Properties": {"value": replace}}
    body = update_properties_body({"qualifiedName": "v"}, "EntityElementProperties", attributes, DECLARED, "Thing")
    assert body.get("mergeUpdate") is merge
    assert "replaceProperties" not in body
    assert _dump(body).get("mergeUpdate") is merge


def test_dr_egeria_still_needs_a_property():
    with pytest.raises(PyegeriaException):
        update_properties_body({}, "EntityElementProperties", {"Replace Properties": {"value": "true"}}, DECLARED)
