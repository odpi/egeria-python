# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Request-body keys Egeria never reads, across the whole code base.

Egeria reads request bodies ignoring unknown keys, and pyegeria's request models ignore extra keys too, so a key
neither binds is dropped without a word. REQUEST_CLASS_FIELDS (pyegeria/core/egeria_6_4_bodies.py) lists the
top-level keys each of eleven request-body classes binds.

- Every dict literal in pyegeria/ and md_processing/ whose "class" is one of those classes uses only keys that
  class binds, or the pyegeria model's own field names for them (the models accept either).
- Every alias a pyegeria request model sends for one of those classes is a key the class binds.
- The fixes: Create Glossary Term sends its anchor scope as anchorScopeGUIDs; the generic Create Element sends the
  element type as metadataElementSubtypeName; create_folder_element_from_template sends its classifications as
  replacementClassifications.

Keys added later by subscript (body["x"] = ...) are not seen by the scan.
"""
import ast
import json
import pathlib

import pytest

import pyegeria.models as models
from pyegeria.core.egeria_6_4_bodies import REQUEST_CLASS_FIELDS
from pyegeria.models import NewElementRequestBody, TemplateRequestBody
from pyegeria.omvs.automated_curation import AutomatedCuration

REPO = pathlib.Path(__file__).resolve().parents[2]
SCANNED = ("pyegeria", "md_processing")


def _sent_alias(model, field_name, field):
    if field.serialization_alias:
        return field.serialization_alias
    if field.alias:
        return field.alias
    generator = model.model_config.get("alias_generator")
    return generator(field_name) if generator else field_name


def _accepted_keys(request_class):
    """The keys the class binds, plus the model field names whose sent alias is one of them."""
    binds = set(REQUEST_CLASS_FIELDS[request_class])
    accepted = binds | {"class"}
    model = getattr(models, request_class, None)
    if model is not None:
        accepted |= {name for name, f in model.model_fields.items() if _sent_alias(model, name, f) in binds}
    return accepted


def _unbound_dict_keys():
    found = []
    accepted = {c: _accepted_keys(c) for c in REQUEST_CLASS_FIELDS}
    for top in SCANNED:
        for path in sorted((REPO / top).rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Dict):
                    continue
                keys = {k.value: v for k, v in zip(node.keys, node.values)
                        if isinstance(k, ast.Constant) and isinstance(k.value, str)}
                cls = keys.get("class")
                if not (isinstance(cls, ast.Constant) and cls.value in REQUEST_CLASS_FIELDS):
                    continue
                for key in sorted(set(keys) - accepted[cls.value]):
                    found.append(f"{path.relative_to(REPO)}:{node.lineno} {cls.value} {key}")
    return found


def test_no_dict_literal_sends_a_key_its_request_class_does_not_bind():
    assert _unbound_dict_keys() == []


@pytest.mark.parametrize("request_class", sorted(REQUEST_CLASS_FIELDS))
def test_request_model_aliases_are_keys_the_class_binds(request_class):
    model = getattr(models, request_class, None)
    if model is None:
        pytest.skip(f"pyegeria has no {request_class} model")
    sent = {_sent_alias(model, name, f) for name, f in model.model_fields.items()} - {"class"}
    assert sorted(sent - set(REQUEST_CLASS_FIELDS[request_class])) == []


def test_template_request_body_sends_the_element_subtype():
    body = TemplateRequestBody.model_validate({"class": "TemplateRequestBody", "templateGUID": "t",
                                               "metadataElementSubtypeName": "DataFile"})
    assert json.loads(body.model_dump_json(exclude_none=True))["metadataElementSubtypeName"] == "DataFile"


def test_new_element_body_keeps_a_listed_anchor_scope_and_drops_the_singular():
    sent = json.loads(NewElementRequestBody.model_validate(
        {"class": "NewElementRequestBody", "anchorScopeGUIDs": ["g1"]}).model_dump_json(exclude_none=True))
    assert sent["anchorScopeGUIDs"] == ["g1"]
    dropped = json.loads(NewElementRequestBody.model_validate(
        {"class": "NewElementRequestBody", "anchorScopeGUID": "g1"}).model_dump_json(exclude_none=True))
    assert "anchorScopeGUIDs" not in dropped and "anchorScopeGUID" not in dropped


def test_glossary_term_create_sets_the_listed_anchor_scope():
    source = (REPO / "md_processing" / "v2" / "glossary.py").read_text(encoding="utf-8")
    assert 'body["anchorScopeGUID"]' not in source
    assert 'body["anchorScopeGUIDs"] = [glossary_guids[0]]' in source


class _Response:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


@pytest.mark.asyncio
async def test_folder_from_template_sends_replacement_classifications(monkeypatch):
    monkeypatch.setattr(AutomatedCuration, "check_connection", lambda self: "test")
    client = AutomatedCuration("view-server", "https://localhost:1", "user", "pwd")
    sent = []

    async def template_guid(self, technology_type):
        return "fbdd8efd-1b69-474c-bb6d-0a304b394146"

    async def fake_make_request(method, url, payload=None, *args, **kwargs):
        sent.append(json.loads(payload))
        return _Response({"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": "new-guid"})

    monkeypatch.setattr(AutomatedCuration, "_async_get_template_guid_for_technology_type", template_guid)
    client._async_make_request = fake_make_request
    classifications = {"Confidentiality": {"class": "ConfidentialityProperties", "levelIdentifier": 2}}
    await client._async_create_folder_element_from_template("/data/in", "in", "fs",
                                                            initial_classifications=classifications)
    [body] = sent
    assert body["replacementClassifications"] == classifications
    assert "initialClassifications" not in body
