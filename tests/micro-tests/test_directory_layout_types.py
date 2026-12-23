# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""The directory layout types (odpi/egeria c1bea4b08b): LayoutStandardRule, DirectorySchemaType,
PathSegmentAttribute, and the survey's DirectoryStructureAnnotation and PathViolationAnnotation.

No Egeria: every HTTP call is captured and answered from a table keyed by URL. Sample bodies come from Egeria's own
`.http` collections (tests/fixtures/egeria-layout/, see its SOURCE). Layouts here are made up for the tests.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from md_processing.md_processing_utils.properties_class_fields import PROPERTIES_CLASS_FIELDS
from pyegeria.core import directory_layout as dl
from pyegeria.core import egeria_layout_gate as gate
from pyegeria.core import egeria_layout_names as n
from pyegeria.core._exceptions import PyegeriaException, PyegeriaNotFoundException
from pyegeria.omvs.data_discovery import DataDiscovery
from pyegeria.omvs.governance_officer import GOV_DEF_PROPERTIES_LIST, GovernanceOfficer
from pyegeria.omvs.schema_maker import SchemaMaker

pytestmark = pytest.mark.unit

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "egeria-layout"
PLATFORM = "https://localhost:1"
VIEW = "view-server"
ROOT = f"{PLATFORM}/servers/{VIEW}/api/open-metadata/"
PREFIXED = "PathSegmentAttribute-0b6f2a1c-5d3e-4f70-9a81-2c4d6e8f0a1b"   # Egeria's typed GUID form
ST = "d1f0c2a4-3b5e-4c6d-8e9f-0a1b2c3d4e5f"                       # a plain GUID


def _sample(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def _url(template: str, **guids) -> str:
    return ROOT + template.format(**guids)


class _Response:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def _client(cls, calls: list, monkeypatch, answers: dict | None = None, has_types: bool | None = True,
            has_specification: bool | None = False):
    """A client whose requests are recorded. `answers` maps a URL to the JSON returned (or an exception to raise);
    any other URL answers a VoidResponse, or a new GUID for a create. By default the platform has the template layout
    types and not the specification model (0583)."""
    monkeypatch.setattr(cls, "check_connection", lambda self: "test", raising=False)
    client = cls(VIEW, PLATFORM, "user")
    answers = answers or {}
    counter = iter(range(1, 1000))

    async def fake_make_request(method, url, payload=None, *args, **kwargs):
        body = json.loads(payload) if isinstance(payload, str) else payload
        calls.append({"method": method, "url": url, "body": body})
        answer = answers.get(url)
        if isinstance(answer, Exception):
            raise answer
        if answer is not None:
            return _Response(answer)
        if url.endswith(("/schema-types", "/schema-attributes", "/governance-definitions")):
            return _Response({"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": f"new-guid-{next(counter)}"})
        return _Response({"class": "VoidResponse", "relatedHTTPCode": 200})

    client._async_make_request = fake_make_request
    gate.clear_cache()
    if has_types is not None:
        gate.set_status(PLATFORM, VIEW, has_types)
    if has_specification is not None:
        gate.set_status(PLATFORM, VIEW, has_specification, type_name=n.DATA_FOLDER_LAYOUT_SPECIFICATION)
    return client


@pytest.fixture(autouse=True)
def _clean_gate():
    gate.clear_cache()
    yield
    gate.clear_cache()


def _writes(calls):
    return [c for c in calls if "valid-metadata" not in c["url"]]


# --- The strict-mode table and the governance-definition list --------------------------------------------------

OWN_KEYS = {
    n.LAYOUT_STANDARD_RULE_PROPERTIES: {"enforcementMode"},
    n.DIRECTORY_SCHEMA_TYPE_PROPERTIES: set(),
    n.PATH_SEGMENT_ATTRIBUTE_PROPERTIES: {"segmentType", "namePattern", "required", "multiple", "artifactRole"},
    n.DIRECTORY_STRUCTURE_ANNOTATION_PROPERTIES: {"proposedTemplate", "homogeneity", "conformanceScore"},
    n.PATH_VIOLATION_ANNOTATION_PROPERTIES: {"ruleViolated", "offendingPath", "expectedPattern"},
}


@pytest.mark.parametrize("cls", sorted(OWN_KEYS))
def test_the_table_has_each_layout_class_with_its_own_keys(cls):
    kind, keys = PROPERTIES_CLASS_FIELDS[cls]
    assert kind == "entity"
    assert OWN_KEYS[cls] <= set(keys)
    assert {"qualifiedName", "displayName", "description", "additionalProperties", "typeName"} <= set(keys)


@pytest.mark.parametrize("name", ["create_layout_standard_rule", "create_directory_schema_type",
                                  "create_path_segment_attribute"])
def test_every_key_of_egerias_sample_is_one_the_class_reads(name):
    props = _sample(name)["properties"]
    reads = set(PROPERTIES_CLASS_FIELDS[props["class"]][1])
    assert set(props) - {"class"} <= reads


def test_the_governance_definition_list_has_the_layout_rule():
    assert n.LAYOUT_STANDARD_RULE_PROPERTIES in GOV_DEF_PROPERTIES_LIST
    assert len(GOV_DEF_PROPERTIES_LIST) == len(set(GOV_DEF_PROPERTIES_LIST))


# --- The capability gate ---------------------------------------------------------------------------------------

LOOKUP = _url(n.TYPE_DEF_BY_NAME, typeName=n.CAPABILITY_TYPE)


@pytest.mark.asyncio
async def test_the_gate_looks_the_type_up_once_and_lets_the_request_go(monkeypatch):
    calls: list = []
    answers = {LOOKUP: {"class": "TypeDefResponse", "relatedHTTPCode": 200,
                        "typeDef": {"class": "EntityDef", "name": n.CAPABILITY_TYPE}}}
    client = _client(GovernanceOfficer, calls, monkeypatch, answers, has_types=None)

    await client._async_create_layout_standard_rule("LayoutStandardRule::one")
    await client._async_create_layout_standard_rule("LayoutStandardRule::two")

    assert [c["url"] for c in calls].count(LOOKUP) == 1
    assert calls[0] == {"method": "GET", "url": LOOKUP, "body": None}
    assert len(_writes(calls)) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", [PyegeriaNotFoundException(None),
                                    {"class": "TypeDefResponse", "relatedHTTPCode": 404},
                                    {"class": "TypeDefResponse", "relatedHTTPCode": 200, "typeDef": None}],
                         ids=["not-found-exception", "related-404", "null-typedef"])
async def test_a_platform_without_the_types_is_refused_in_words(answer, monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch, {LOOKUP: answer}, has_types=None)

    with pytest.raises(PyegeriaException) as raised:
        await client._async_create_directory_schema_type("DirectorySchemaType::x")

    assert _writes(calls) == [], "nothing may be written"
    assert "layout types" in str(raised.value)


@pytest.mark.asyncio
async def test_an_unknown_answer_is_not_a_no(monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch, {LOOKUP: RuntimeError("connection reset")}, has_types=None)

    await client._async_create_directory_schema_type("DirectorySchemaType::x")

    assert len(_writes(calls)) == 1


SPEC_LOOKUP = _url(n.TYPE_DEF_BY_NAME, typeName=n.DATA_FOLDER_LAYOUT_SPECIFICATION)
TOP = {"parent_is_schema_type": True}
TEMPLATE_WRITES = [("_async_create_directory_schema_type", ("DirectorySchemaType::x",), {}),
                   ("_async_update_directory_schema_type", ("st-guid",), {"display_name": "x"}),
                   ("_async_create_path_segment", ("st-guid", 1, "file", "x"),
                    {**TOP, "qualified_name": "PathSegmentAttribute::x"}),
                   ("_async_update_path_segment", ("seg-guid",), {"name_pattern": "y"}),
                   ("_async_set_segment_position", ("st-guid", "seg-guid", 1), TOP),
                   ("_async_link_path_segment", ("st-guid", "seg-guid", 1), TOP)]


@pytest.mark.asyncio
@pytest.mark.parametrize("method,args,kwargs", TEMPLATE_WRITES, ids=[m for m, _, _ in TEMPLATE_WRITES])
async def test_a_template_write_is_refused_on_a_platform_with_the_specification_model(method, args, kwargs,
                                                                                       monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch, has_specification=None,
                     answers={SPEC_LOOKUP: {"class": "TypeDefResponse", "relatedHTTPCode": 200,
                                            "typeDef": {"name": n.DATA_FOLDER_LAYOUT_SPECIFICATION}}})

    with pytest.raises(PyegeriaException) as raised:
        await getattr(client, method)(*args, **kwargs)

    assert _writes(calls) == [], "nothing may be written"
    assert "Publish it as a specification instead" in str(raised.value)


@pytest.mark.asyncio
async def test_a_template_write_goes_ahead_when_the_specification_answer_is_unknown(monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch, has_specification=None,
                     answers={SPEC_LOOKUP: RuntimeError("connection reset")})

    await client._async_create_directory_schema_type("DirectorySchemaType::x")

    assert len(_writes(calls)) == 1


@pytest.mark.asyncio
async def test_a_template_layout_can_still_be_read_on_a_platform_with_the_specification_model(monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch, has_specification=True)

    await client._async_find_directory_layouts("x")

    assert any("schema-maker" in c["url"] or "classification-explorer" in c["url"] for c in calls)


@pytest.mark.asyncio
async def test_the_specification_gate_refuses_in_its_own_words(monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch, has_specification=None,
                     answers={SPEC_LOOKUP: {"class": "TypeDefResponse", "relatedHTTPCode": 404}})

    with pytest.raises(PyegeriaException) as raised:
        await gate.async_require_specification_types(client, "publish_specification")

    assert "folder layout specification types" in str(raised.value)
    assert [c["url"] for c in calls] == [SPEC_LOOKUP]


@pytest.mark.asyncio
async def test_the_two_models_are_remembered_separately(monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch, has_types=True, has_specification=False)

    assert await gate.async_layout_types_status(client) is True
    assert await gate.async_specification_types_status(client) is False
    assert calls == []


# --- LayoutStandardRule ----------------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_a_rule_sends_only_the_properties_given(monkeypatch):
    calls: list = []
    client = _client(GovernanceOfficer, calls, monkeypatch)

    guid = await client._async_create_layout_standard_rule("LayoutStandardRule::runs", "Runs layout",
                                                           enforcement_mode="enforced")

    assert guid == "new-guid-1"
    assert calls == [{"method": "POST", "url": _url(n.GOVERNANCE_DEFINITIONS), "body": {
        "class": "NewElementRequestBody", "isOwnAnchor": True,
        "properties": {"class": n.LAYOUT_STANDARD_RULE_PROPERTIES, "typeName": n.LAYOUT_STANDARD_RULE,
                       "qualifiedName": "LayoutStandardRule::runs", "displayName": "Runs layout",
                       "enforcementMode": "enforced"}}}]


@pytest.mark.asyncio
async def test_a_rule_without_a_mode_sends_no_mode(monkeypatch):
    calls: list = []
    client = _client(GovernanceOfficer, calls, monkeypatch)

    await client._async_create_layout_standard_rule("LayoutStandardRule::runs")

    assert "enforcementMode" not in calls[0]["body"]["properties"]


@pytest.mark.asyncio
async def test_egerias_rule_sample_is_sent_unchanged(monkeypatch):
    calls: list = []
    client = _client(GovernanceOfficer, calls, monkeypatch)
    body = _sample("create_layout_standard_rule")

    await client._async_create_layout_standard_rule("ignored", body=body)

    assert calls[0]["body"] == body


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["ENFORCED", "strict", ""])
async def test_an_unknown_enforcement_mode_is_refused_locally(mode, monkeypatch):
    calls: list = []
    client = _client(GovernanceOfficer, calls, monkeypatch)

    with pytest.raises(PyegeriaException) as raised:
        await client._async_create_layout_standard_rule("LayoutStandardRule::runs", enforcement_mode=mode)

    assert calls == []
    assert "enforced" in str(raised.value) and "advisory" in str(raised.value)


@pytest.mark.asyncio
async def test_an_unread_key_in_a_rule_body_is_refused_locally(monkeypatch):
    calls: list = []
    client = _client(GovernanceOfficer, calls, monkeypatch)
    body = _sample("create_layout_standard_rule")
    body["properties"]["findingId"] = "x"

    with pytest.raises(PyegeriaException) as raised:
        await client._async_create_layout_standard_rule("ignored", body=body)

    assert _writes(calls) == []
    assert "findingId" in str(raised.value)


@pytest.mark.asyncio
async def test_a_rule_update_sends_only_what_changes(monkeypatch):
    calls: list = []
    client = _client(GovernanceOfficer, calls, monkeypatch)

    await client._async_update_layout_standard_rule("LayoutStandardRule-1234", enforcement_mode="advisory")

    assert calls == [{"method": "POST",
                      "url": _url(n.GOVERNANCE_DEFINITION_UPDATE, governanceDefinitionGUID="LayoutStandardRule-1234"),
                      "body": {"class": "UpdateElementRequestBody", "mergeUpdate": True,
                               "properties": {"class": n.LAYOUT_STANDARD_RULE_PROPERTIES,
                                              "typeName": n.LAYOUT_STANDARD_RULE, "enforcementMode": "advisory"}}}]


@pytest.mark.asyncio
async def test_find_rules_keeps_only_rules(monkeypatch):
    calls: list = []
    answers = {_url(n.GOVERNANCE_DEFINITIONS_BY_SEARCH_STRING): {"elements": [
        _element("r1", n.LAYOUT_STANDARD_RULE, qualifiedName="LayoutStandardRule::a", enforcementMode="enforced"),
        _element("p1", "NamingStandardRule", qualifiedName="NamingStandard::b")]}}
    client = _client(GovernanceOfficer, calls, monkeypatch, answers)

    found = await client._async_find_layout_standard_rules("LayoutStandardRule")

    assert found == [{"guid": "r1", "qualifiedName": "LayoutStandardRule::a", "enforcementMode": "enforced"}]
    assert calls[0]["body"]["metadataElementTypeName"] == n.LAYOUT_STANDARD_RULE


# --- DirectorySchemaType and PathSegmentAttribute --------------------------------------------------------------

@pytest.mark.asyncio
async def test_a_shared_layout_is_its_own_anchor(monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch)

    await client._async_create_directory_schema_type("DirectorySchemaType::runs", additional_properties={"k": "v"})

    assert calls[0]["url"] == _url(n.SCHEMA_TYPES)
    assert calls[0]["body"] == {"class": "NewElementRequestBody", "isOwnAnchor": True,
                                "properties": {"class": n.DIRECTORY_SCHEMA_TYPE_PROPERTIES,
                                               "typeName": n.DIRECTORY_SCHEMA_TYPE,
                                               "qualifiedName": "DirectorySchemaType::runs",
                                               "additionalProperties": {"k": "v"}}}


@pytest.mark.asyncio
async def test_a_private_layout_is_anchored_to_its_folder_and_linked_by_schema(monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch)

    await client._async_create_directory_schema_type("DirectorySchemaType::runs", folder_guid="FileFolder-77")

    body = calls[0]["body"]
    assert body["isOwnAnchor"] is False
    assert body["anchorGUID"] == body["parentGUID"] == "FileFolder-77"
    assert body["parentRelationshipTypeName"] == n.SCHEMA
    assert body["parentAtEnd1"] is True


@pytest.mark.asyncio
async def test_egerias_schema_type_sample_is_sent_unchanged(monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch)
    body = _sample("create_directory_schema_type")

    await client._async_create_directory_schema_type("ignored", body=body)

    assert calls[0]["body"] == body


@pytest.mark.asyncio
async def test_a_schema_type_body_of_another_class_is_refused(monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch)
    body = _sample("create_directory_schema_type")
    body["properties"]["class"] = "SchemaTypeProperties"   # a parent class would lose the subtype

    with pytest.raises(PyegeriaException) as raised:
        await client._async_create_directory_schema_type("ignored", body=body)

    assert _writes(calls) == []
    assert n.DIRECTORY_SCHEMA_TYPE_PROPERTIES in str(raised.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("parent_is_schema_type, template, guids", [
    (True, n.ATTRIBUTE_FOR_SCHEMA_ATTACH, {"schemaTypeGUID": ST}),
    (False, n.NESTED_SCHEMA_ATTRIBUTE_ATTACH, {"schemaAttributeGUID": ST}),
], ids=["top-level", "nested"])
async def test_a_segment_is_created_then_linked_at_its_position(parent_is_schema_type, template, guids,
                                                                monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch)

    guid = await client._async_create_path_segment(
        ST, 2, "directory", "run_{n:\\d+}", parent_is_schema_type=parent_is_schema_type,
        qualified_name="DirectorySchemaType::runs::run_{n:\\d+}/", multiple=True, anchor_guid="st-root")

    assert guid == "new-guid-1"
    assert [c["url"] for c in calls] == [_url(n.SCHEMA_ATTRIBUTES),
                                         _url(template, nestedSchemaAttributeGUID="new-guid-1", **guids)]
    assert calls[0]["body"] == {"class": "NewElementRequestBody", "isOwnAnchor": False, "anchorGUID": "st-root",
                                "properties": {"class": n.PATH_SEGMENT_ATTRIBUTE_PROPERTIES,
                                               "typeName": n.PATH_SEGMENT_ATTRIBUTE,
                                               "qualifiedName": "DirectorySchemaType::runs::run_{n:\\d+}/",
                                               "segmentType": "directory", "namePattern": "run_{n:\\d+}",
                                               "multiple": True}}
    link_class = n.ATTRIBUTE_FOR_SCHEMA_PROPERTIES if parent_is_schema_type else n.NESTED_SCHEMA_ATTRIBUTE_PROPERTIES
    assert calls[1]["body"] == {"class": "NewRelationshipRequestBody",
                                "properties": {"class": link_class, "position": 2}}


@pytest.mark.asyncio
@pytest.mark.parametrize("args, words", [
    ((0, "file", "a.txt"), "position"),
    ((1, "folder", "a"), "segmentType"),
    ((1, "file", "a/b.txt"), "'/'"),
    ((1, "file", "run_{n.txt"), "not closed"),
    ((1, "file", "  "), "namePattern"),
], ids=["position-0", "bad-type", "slash", "unclosed", "blank"])
async def test_a_bad_segment_is_refused_before_anything_is_sent(args, words, monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch)

    with pytest.raises(PyegeriaException) as raised:
        await client._async_create_path_segment(ST, *args, parent_is_schema_type=True, qualified_name="q")

    assert calls == []
    assert words in str(raised.value)


@pytest.mark.asyncio
async def test_a_typed_guid_is_sent_as_given(monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch)

    await client._async_update_path_segment(PREFIXED, required=False)

    assert calls[0]["url"] == _url(n.SCHEMA_ATTRIBUTE_UPDATE, schemaAttributeGUID=PREFIXED)
    assert calls[0]["body"]["properties"] == {"class": n.PATH_SEGMENT_ATTRIBUTE_PROPERTIES,
                                              "typeName": n.PATH_SEGMENT_ATTRIBUTE, "required": False}


@pytest.mark.asyncio
async def test_moving_a_segment_detaches_and_links_again(monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch)

    await client._async_set_segment_position("seg-parent", PREFIXED, 3, parent_is_schema_type=False)

    guids = {"schemaAttributeGUID": "seg-parent", "nestedSchemaAttributeGUID": PREFIXED}
    assert [(c["url"], c["body"]) for c in calls] == [
        (_url(n.NESTED_SCHEMA_ATTRIBUTE_DETACH, **guids), None),
        (_url(n.NESTED_SCHEMA_ATTRIBUTE_ATTACH, **guids),
         {"class": "NewRelationshipRequestBody",
          "properties": {"class": n.NESTED_SCHEMA_ATTRIBUTE_PROPERTIES, "position": 3}})]


# --- Reading a layout back -------------------------------------------------------------------------------------

def _element(guid, type_name, position=None, supers=(), **props):
    element = {"elementHeader": {"guid": guid, "type": {"typeName": type_name, "superTypeNames": list(supers)}},
               "properties": props}
    if position is not None:
        element["relatedBy"] = {"relationshipProperties": {"position": position}}
    return element


def _related(guid, relationship, end=1):
    return _url(n.RELATED_ELEMENTS, elementGUID=guid, relationshipTypeName=relationship, startingAtEnd=str(end))


def _layout_answers():
    seg = n.PATH_SEGMENT_ATTRIBUTE
    return {
        _url(n.SCHEMA_TYPE_RETRIEVE, schemaTypeGUID=ST): {"element": _element(
            ST, n.DIRECTORY_SCHEMA_TYPE, qualifiedName="DirectorySchemaType::runs", displayName="Runs",
            additionalProperties={"source": "s", "hash": "sha256:00"})},
        _related(ST, n.IMPLEMENTED_BY, 2): {"elements": [_element(
            "r-1", n.LAYOUT_STANDARD_RULE, qualifiedName="LayoutStandardRule::runs", enforcementMode="advisory")]},
        _related(ST, n.ATTRIBUTE_FOR_SCHEMA): {"elements": [
            _element("s-readme", seg, 2, segmentType="file", namePattern="README.md", required=False),
            _element("s-run", seg, 1, segmentType="directory", namePattern="run_{n:\\d+}", multiple=True),
            _element("s-other", "SchemaAttribute", 3, namePattern="not a segment")]},
        _related("s-run", n.NESTED_SCHEMA_ATTRIBUTE): {"elements": [
            _element("s-out", seg, None, segmentType="file", namePattern="output.log"),
            _element("s-report", seg, 1, segmentType="file", namePattern="report.pdf", artifactRole="report")]},
        _related("s-readme", n.NESTED_SCHEMA_ATTRIBUTE): PyegeriaNotFoundException(None),
        _related("s-out", n.NESTED_SCHEMA_ATTRIBUTE): {"elements": []},
        _related("s-report", n.NESTED_SCHEMA_ATTRIBUTE): {"elements": []},
    }


# --- Linking an existing segment (link_path_segment) ------------------------------------------------------------

SEG = "0b6f2a1c-5d3e-4f70-9a81-2c4d6e8f0a1b"            # the segment in related_path_segments.json
PARENT_SEG = "5e4d3c2b-1a09-4f8e-8d7c-6b5a49382716"


def _found(guid, type_name):
    return {"class": "OpenMetadataRootElementResponse", "relatedHTTPCode": 200,
            "element": _element(guid, type_name, supers=("SchemaAttribute",) if type_name == n.PATH_SEGMENT_ATTRIBUTE else ())}


def _link_answers(parent_is_schema_type, linked, other_parent=None):
    """The parent and the segment as Schema Maker retrieves them, and the segment's own parents as Classification
    Explorer answers (from end 2 of each relationship). `linked` answers with the real-shape
    related_path_segments.json, its element turned into the given parent; `other_parent` adds a second parent."""
    import copy
    parent = ST if parent_is_schema_type else PARENT_SEG
    relationship = n.ATTRIBUTE_FOR_SCHEMA if parent_is_schema_type else n.NESTED_SCHEMA_ATTRIBUTE
    answers = {_url(n.SCHEMA_ATTRIBUTE_RETRIEVE, schemaAttributeGUID=SEG): _found(SEG, n.PATH_SEGMENT_ATTRIBUTE)}
    if parent_is_schema_type:
        answers[_url(n.SCHEMA_TYPE_RETRIEVE, schemaTypeGUID=ST)] = _found(ST, n.DIRECTORY_SCHEMA_TYPE)
    else:
        answers[_url(n.SCHEMA_ATTRIBUTE_RETRIEVE, schemaAttributeGUID=PARENT_SEG)] = _found(PARENT_SEG, n.PATH_SEGMENT_ATTRIBUTE)
    parents = {n.ATTRIBUTE_FOR_SCHEMA: [], n.NESTED_SCHEMA_ATTRIBUTE: []}
    if linked:
        answer = copy.deepcopy(_sample("related_path_segments"))["elements"][0]
        answer["elementHeader"]["guid"] = parent
        parents[relationship].append(answer)
    if other_parent is not None:
        parents[other_parent[1]].append(_element(other_parent[0], n.PATH_SEGMENT_ATTRIBUTE, 1))
    for rel, elements in parents.items():
        answers[_related(SEG, rel, 2)] = ({"class": "OpenMetadataRootElementsResponse", "relatedHTTPCode": 200,
                                           "elements": elements} if elements else PyegeriaNotFoundException(None))
    return answers


def _attaches(calls):
    return [c for c in calls if c["url"].endswith("/attach")]


def test_the_related_segments_fixture_reads_as_a_linked_segment():
    element = _sample("related_path_segments")["elements"][0]
    assert dl.element_guid(element) == SEG and dl.is_type(element, n.PATH_SEGMENT_ATTRIBUTE)
    assert dl.relationship_properties(element)["position"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("parent_is_schema_type, template, guids", [
    (True, n.ATTRIBUTE_FOR_SCHEMA_ATTACH, {"schemaTypeGUID": ST}),
    (False, n.NESTED_SCHEMA_ATTRIBUTE_ATTACH, {"schemaAttributeGUID": PARENT_SEG}),
], ids=["top-level", "nested"])
async def test_an_unlinked_segment_is_linked_as_create_links_it(parent_is_schema_type, template, guids, monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch, _link_answers(parent_is_schema_type, linked=False))
    parent = ST if parent_is_schema_type else PARENT_SEG

    assert await client._async_link_path_segment(parent, SEG, 2, parent_is_schema_type=parent_is_schema_type) is True

    link_class = n.ATTRIBUTE_FOR_SCHEMA_PROPERTIES if parent_is_schema_type else n.NESTED_SCHEMA_ATTRIBUTE_PROPERTIES
    assert [(c["url"], c["body"]) for c in _attaches(calls)] == [
        (_url(template, nestedSchemaAttributeGUID=SEG, **guids),
         {"class": "NewRelationshipRequestBody", "properties": {"class": link_class, "position": 2}})]
    assert not any(c["url"].endswith("/detach") for c in calls)


@pytest.mark.asyncio
@pytest.mark.parametrize("other", [("elsewhere-1", n.NESTED_SCHEMA_ATTRIBUTE), (ST, n.NESTED_SCHEMA_ATTRIBUTE),
                                   ("st-other", n.ATTRIBUTE_FOR_SCHEMA)], ids=["other-segment", "same-guid-other-link", "other-schema-type"])
@pytest.mark.parametrize("linked", [False, True], ids=["not-here", "also-here"])
async def test_a_segment_under_another_parent_is_refused_and_nothing_is_written(other, linked, monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch, _link_answers(True, linked=linked, other_parent=other))

    with pytest.raises(PyegeriaException) as raised:
        await client._async_link_path_segment(ST, SEG, 1, parent_is_schema_type=True)

    assert _attaches(calls) == []
    assert "one parent" in str(raised.value) and other[0] in str(raised.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("given", [SEG, f"PathSegmentAttribute-{SEG}", SEG.upper()], ids=["plain", "typed", "upper"])
async def test_a_segment_already_linked_is_left_as_it_is(given, monkeypatch):
    calls: list = []
    answers = _link_answers(True, linked=True)
    answers[_url(n.SCHEMA_ATTRIBUTE_RETRIEVE, schemaAttributeGUID=given)] = _found(given, n.PATH_SEGMENT_ATTRIBUTE)
    for rel in (n.ATTRIBUTE_FOR_SCHEMA, n.NESTED_SCHEMA_ATTRIBUTE):
        answers[_related(given, rel, 2)] = answers[_related(SEG, rel, 2)]
    client = _client(SchemaMaker, calls, monkeypatch, answers)

    assert await client._async_link_path_segment(ST, given, 5, parent_is_schema_type=True) is False
    assert _attaches(calls) == [] and not any(c["url"].endswith("/detach") for c in calls)


def test_the_sync_call_links_and_answers_as_the_async_one(monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch, _link_answers(True, linked=False))

    assert client.link_path_segment(ST, SEG, 1, parent_is_schema_type=True) is True
    assert len(_attaches(calls)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("parent, segment, position, words", [
    (ST, SEG, 0, "position"),
    ("  ", SEG, 1, "parent_guid"),
    (ST, None, 1, "segment_guid"),
    (SEG, f"PathSegmentAttribute-{SEG}", 1, "under itself"),
], ids=["position-0", "blank-parent", "no-segment", "itself"])
async def test_a_bad_link_is_refused_before_anything_is_sent(parent, segment, position, words, monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch)

    with pytest.raises(PyegeriaException) as raised:
        await client._async_link_path_segment(parent, segment, position, parent_is_schema_type=True)

    assert calls == []
    assert words in str(raised.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("change, words", [
    ({_url(n.SCHEMA_TYPE_RETRIEVE, schemaTypeGUID=ST): PyegeriaNotFoundException(None)}, "parent"),
    ({_url(n.SCHEMA_ATTRIBUTE_RETRIEVE, schemaAttributeGUID=SEG): PyegeriaNotFoundException(None)}, "not found"),
    ({_url(n.SCHEMA_TYPE_RETRIEVE, schemaTypeGUID=ST): _found(ST, "TabularSchemaType")}, "TabularSchemaType"),
    ({_url(n.SCHEMA_ATTRIBUTE_RETRIEVE, schemaAttributeGUID=SEG): _found(SEG, "SchemaAttribute")}, "not a PathSegmentAttribute"),
], ids=["no-parent", "no-segment", "parent-wrong-type", "segment-wrong-type"])
async def test_a_missing_or_wrong_element_is_refused_and_nothing_is_written(change, words, monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch, {**_link_answers(True, linked=False), **change})

    with pytest.raises(PyegeriaException) as raised:
        await client._async_link_path_segment(ST, SEG, 1, parent_is_schema_type=True)

    assert _attaches(calls) == []
    assert words in str(raised.value)


@pytest.mark.asyncio
async def test_a_layout_reads_back_in_the_surveys_order_as_a_plain_dict(monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch, _layout_answers())

    got = await client._async_get_directory_layout(ST)

    assert list(got) == ["schemaType", "rule", "segments"]
    assert got["schemaType"] == {"guid": ST, "qualifiedName": "DirectorySchemaType::runs", "displayName": "Runs",
                                 "additionalProperties": {"source": "s", "hash": "sha256:00"}}
    assert got["rule"] == {"guid": "r-1", "qualifiedName": "LayoutStandardRule::runs", "enforcementMode": "advisory"}
    assert [s["namePattern"] for s in got["segments"]] == ["run_{n:\\d+}", "README.md"]
    run = got["segments"][0]
    assert list(run) == ["position", "segmentType", "namePattern", "multiple", "guid", "children"]
    assert [c["namePattern"] for c in run["children"]] == ["report.pdf", "output.log"]   # no position: last
    assert "required" not in run, "nothing is defaulted"


@pytest.mark.asyncio
async def test_an_export_without_guids_has_none(monkeypatch):
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch, _layout_answers())

    got = await client._async_get_directory_layout(ST, include_guids=False)

    assert "guid" not in json.dumps(got)


@pytest.mark.asyncio
async def test_a_layout_is_found_by_its_qualified_name(monkeypatch):
    calls: list = []
    answers = _layout_answers()
    answers[_url(n.SCHEMA_TYPES_BY_NAME)] = {"elements": [answers[_url(n.SCHEMA_TYPE_RETRIEVE,
                                                                        schemaTypeGUID=ST)]["element"]]}
    client = _client(SchemaMaker, calls, monkeypatch, answers)

    got = await client._async_get_directory_layout("DirectorySchemaType::runs")

    assert got["schemaType"]["guid"] == ST
    by_name = next(c for c in calls if c["url"] == _url(n.SCHEMA_TYPES_BY_NAME))
    assert by_name["body"]["filter"] == "DirectorySchemaType::runs"
    assert by_name["body"]["metadataElementTypeName"] == n.DIRECTORY_SCHEMA_TYPE


@pytest.mark.asyncio
async def test_a_typed_guid_is_read_by_guid_not_by_name(monkeypatch):
    calls: list = []
    typed = "DirectorySchemaType-0b6f2a1c-5d3e-4f70-9a81-2c4d6e8f0a1b"
    answers = {_url(n.SCHEMA_TYPE_RETRIEVE, schemaTypeGUID=typed): {"element": _element(
        typed, n.DIRECTORY_SCHEMA_TYPE, qualifiedName="DirectorySchemaType::t")}}
    client = _client(SchemaMaker, calls, monkeypatch, answers)

    got = await client._async_get_directory_layout(typed)

    assert got["schemaType"]["guid"] == typed
    assert not any(c["url"] == _url(n.SCHEMA_TYPES_BY_NAME) for c in calls)


@pytest.mark.asyncio
async def test_a_folders_own_layout_wins_over_its_rule(monkeypatch):
    calls: list = []
    answers = _layout_answers()
    answers[_related("folder-1", n.SCHEMA)] = {"elements": [_element(ST, n.DIRECTORY_SCHEMA_TYPE,
                                                                     qualifiedName="DirectorySchemaType::runs")]}
    answers[_related("folder-1", n.GOVERNED_BY, 0)] = {"elements": [_element(
        "r-1", n.LAYOUT_STANDARD_RULE, qualifiedName="LayoutStandardRule::runs")]}
    answers[_url(n.ELEMENT_BY_GUID, elementGUID="folder-1")] = {"element": _element(
        "folder-1", "FileFolder", qualifiedName="Folder::runs")}
    client = _client(SchemaMaker, calls, monkeypatch, answers)

    got = await client._async_get_folder_layout("folder-1")

    assert got["schemaType"]["guid"] == ST
    assert got["binding"] == [{"folderGuid": "folder-1", "folderQualifiedName": "Folder::runs", "via": "Schema"},
                              {"folderGuid": "folder-1", "folderQualifiedName": "Folder::runs", "via": "GovernedBy"}]
    assert not any(c["url"] == _related("r-1", n.IMPLEMENTED_BY) for c in calls), "the rule's layout is not read"


@pytest.mark.asyncio
async def test_a_folder_governed_by_a_rule_gets_the_rules_layout(monkeypatch):
    calls: list = []
    answers = _layout_answers()
    answers[_related("folder-1", n.SCHEMA)] = PyegeriaNotFoundException(None)
    answers[_related("folder-1", n.GOVERNED_BY, 0)] = {"elements": [_element(
        "r-1", n.LAYOUT_STANDARD_RULE, qualifiedName="LayoutStandardRule::runs")]}
    answers[_related("r-1", n.IMPLEMENTED_BY)] = {"elements": [_element(
        ST, n.DIRECTORY_SCHEMA_TYPE, qualifiedName="DirectorySchemaType::runs")]}
    answers[_url(n.ELEMENT_BY_GUID, elementGUID="folder-1")] = PyegeriaNotFoundException(None)
    client = _client(SchemaMaker, calls, monkeypatch, answers)

    got = await client._async_get_folder_layout("folder-1", include_guids=False)

    assert got["rule"] == {"qualifiedName": "LayoutStandardRule::runs"}
    assert got["binding"] == [{"via": "GovernedBy"}]
    assert [s["namePattern"] for s in got["segments"]] == ["run_{n:\\d+}", "README.md"]


@pytest.mark.asyncio
async def test_a_folder_with_no_layout_has_none(monkeypatch):
    calls: list = []
    answers = {_related("folder-1", n.SCHEMA): {"elements": []},
               _related("folder-1", n.GOVERNED_BY, 0): {"elements": []}}
    client = _client(SchemaMaker, calls, monkeypatch, answers)

    assert await client._async_get_folder_layout("folder-1") is None


# --- Survey results --------------------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_violations_pass_their_action_properties_through_untouched(monkeypatch):
    calls: list = []
    action_properties = {"violationType": "UNEXPECTED_FILE", "relativePath": "run_7/x.tmp", "extra": "kept"}
    violation = _element("v-1", n.PATH_VIOLATION_ANNOTATION, supers=["RequestForAction", "Annotation"],
                         ruleViolated="LayoutStandardRule::runs", offendingPath="/data/runs/run_7/x.tmp",
                         expectedPattern="run_{n:\\d+}/", actionRequested="Unexpected or badly named file",
                         actionProperties=action_properties)
    answers = {_url(n.ASSOCIATED_ANNOTATIONS, elementGUID="folder-1"): {"elements": [
        violation, _element("d-1", n.DIRECTORY_STRUCTURE_ANNOTATION, conformanceScore=86)]}}
    client = _client(DataDiscovery, calls, monkeypatch, answers)

    got = await client._async_get_path_violations("folder-1")

    assert got == [{"guid": "v-1", "typeName": n.PATH_VIOLATION_ANNOTATION, "properties": violation["properties"],
                    "elementHeader": violation["elementHeader"]}]
    assert got[0]["properties"]["actionProperties"] == action_properties
    assert calls[0]["body"]["metadataElementTypeName"] == n.PATH_VIOLATION_ANNOTATION


@pytest.mark.asyncio
async def test_conformance_is_read_from_one_survey_report(monkeypatch):
    calls: list = []
    score = _element("d-1", n.DIRECTORY_STRUCTURE_ANNOTATION, conformanceScore=86, annotationType="x")
    answers = {_url(n.NEW_ANNOTATIONS, surveyReportGUID="report-1"): {"elements": [score]}}
    client = _client(DataDiscovery, calls, monkeypatch, answers)

    got = await client._async_get_layout_conformance(survey_report_guid="report-1")

    assert got == [{"guid": "d-1", "typeName": n.DIRECTORY_STRUCTURE_ANNOTATION,
                    "properties": {"conformanceScore": 86, "annotationType": "x"},
                    "elementHeader": score["elementHeader"]}]


@pytest.mark.asyncio
@pytest.mark.parametrize("read", ["_async_get_layout_conformance", "_async_get_path_violations"])
async def test_survey_results_keep_the_element_header_versions(read, monkeypatch):
    # The header's versions say when the survey wrote the annotation and as whom; dropping it lost both.
    calls: list = []
    annotation = _element("a-1", n.PATH_VIOLATION_ANNOTATION if "violations" in read
                          else n.DIRECTORY_STRUCTURE_ANNOTATION, offendingPath="x")
    versions = {"createdBy": "surveyor", "createTime": "2026-12-07T10:00:00.000+00:00", "version": 1}
    annotation["elementHeader"]["versions"] = versions
    client = _client(DataDiscovery, calls, monkeypatch,
                     {_url(n.ASSOCIATED_ANNOTATIONS, elementGUID="folder-1"): {"elements": [annotation]}})

    [got] = await getattr(client, read)("folder-1")

    assert got["elementHeader"]["versions"] == versions


@pytest.mark.asyncio
@pytest.mark.parametrize("kwargs", [{}, {"folder_guid": "f", "survey_report_guid": "r"}], ids=["neither", "both"])
async def test_results_need_a_folder_or_a_report(kwargs, monkeypatch):
    calls: list = []
    client = _client(DataDiscovery, calls, monkeypatch)

    with pytest.raises(PyegeriaException):
        await client._async_get_path_violations(**kwargs)

    assert calls == []


# --- The list key of each read ---------------------------------------------------------------------------------
# Every list read here answers with Egeria's OpenMetadataRootElementsResponse, whose list field is "elements" (and is
# left out when nothing matches). Each test answers once under "elements" and once under "elementList" only: the
# first is read, the second is not.

def _as(key, *elements):
    return {"class": "OpenMetadataRootElementsResponse", "relatedHTTPCode": 200, key: list(elements)}


@pytest.mark.asyncio
async def test_related_elements_read_from_open_metadata_root_elements_response(monkeypatch):
    # POST classification-explorer/elements/{elementGUID}/by-relationship/{relationshipTypeName}
    layout = _element(ST, n.DIRECTORY_SCHEMA_TYPE, qualifiedName="DirectorySchemaType::runs")
    for key, expected in (("elements", [layout]), ("elementList", [])):
        calls: list = []
        client = _client(SchemaMaker, calls, monkeypatch, {_related("folder-1", n.SCHEMA): _as(key, layout)})

        assert await dl.async_related(client, "folder-1", n.SCHEMA) == expected, key


@pytest.mark.asyncio
async def test_schema_type_by_name_reads_open_metadata_root_elements_response(monkeypatch):
    # POST schema-maker/schema-types/by-name
    layout = _element(ST, n.DIRECTORY_SCHEMA_TYPE, qualifiedName="DirectorySchemaType::runs")
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch, {_url(n.SCHEMA_TYPES_BY_NAME): _as("elements", layout)})
    assert await client._layout_resolve_schema_type("DirectorySchemaType::runs", "test") == layout

    client = _client(SchemaMaker, calls, monkeypatch, {_url(n.SCHEMA_TYPES_BY_NAME): _as("elementList", layout)})
    with pytest.raises(PyegeriaException):
        await client._layout_resolve_schema_type("DirectorySchemaType::runs", "test")


@pytest.mark.asyncio
async def test_find_directory_layouts_reads_open_metadata_root_elements_response(monkeypatch):
    # POST schema-maker/schema-types/by-search-string
    layout = _element(ST, n.DIRECTORY_SCHEMA_TYPE, qualifiedName="DirectorySchemaType::runs", displayName="Runs")
    other = _element("s-1", "SchemaType", qualifiedName="SchemaType::other")
    for key, expected in (("elements", [{"guid": ST, "qualifiedName": "DirectorySchemaType::runs",
                                         "displayName": "Runs"}]), ("elementList", [])):
        calls: list = []
        client = _client(SchemaMaker, calls, monkeypatch,
                         {_url(n.SCHEMA_TYPES_BY_SEARCH_STRING): _as(key, layout, other)})

        assert await client._async_find_directory_layouts("runs") == expected, key
        assert calls[-1]["body"]["searchString"] == "runs"
        assert calls[-1]["body"]["metadataElementTypeName"] == n.DIRECTORY_SCHEMA_TYPE


@pytest.mark.asyncio
async def test_find_layout_standard_rules_reads_open_metadata_root_elements_response(monkeypatch):
    # POST governance-officer/governance-definitions/by-search-string
    rule = _element("r-1", n.LAYOUT_STANDARD_RULE, qualifiedName="LayoutStandardRule::runs", enforcementMode="enforced")
    for key, expected in (("elements", [{"guid": "r-1", "qualifiedName": "LayoutStandardRule::runs",
                                         "enforcementMode": "enforced"}]), ("elementList", [])):
        calls: list = []
        client = _client(GovernanceOfficer, calls, monkeypatch,
                         {_url(n.GOVERNANCE_DEFINITIONS_BY_SEARCH_STRING): _as(key, rule)})

        assert await client._async_find_layout_standard_rules("runs") == expected, key


@pytest.mark.asyncio
async def test_layout_conformance_by_folder_reads_open_metadata_root_elements_response(monkeypatch):
    # POST data-discovery/elements/{elementGUID}/associated-annotations
    score = _element("d-1", n.DIRECTORY_STRUCTURE_ANNOTATION, conformanceScore=86)
    for key, expected in (("elements", [{"guid": "d-1", "typeName": n.DIRECTORY_STRUCTURE_ANNOTATION,
                                         "properties": {"conformanceScore": 86},
                                         "elementHeader": score["elementHeader"]}]), ("elementList", [])):
        calls: list = []
        client = _client(DataDiscovery, calls, monkeypatch,
                         {_url(n.ASSOCIATED_ANNOTATIONS, elementGUID="folder-1"): _as(key, score)})

        assert await client._async_get_layout_conformance("folder-1") == expected, key


@pytest.mark.asyncio
async def test_path_violations_by_report_reads_open_metadata_root_elements_response(monkeypatch):
    # POST data-discovery/survey-reports/{surveyReportGUID}/new-annotations
    violation = _element("v-1", n.PATH_VIOLATION_ANNOTATION, offendingPath="/data/runs/x.tmp")
    for key, expected in (("elements", [{"guid": "v-1", "typeName": n.PATH_VIOLATION_ANNOTATION,
                                         "properties": {"offendingPath": "/data/runs/x.tmp"},
                                         "elementHeader": violation["elementHeader"]}]), ("elementList", [])):
        calls: list = []
        client = _client(DataDiscovery, calls, monkeypatch,
                         {_url(n.NEW_ANNOTATIONS, surveyReportGUID="report-1"): _as(key, violation)})

        assert await client._async_get_path_violations(survey_report_guid="report-1") == expected, key


NO_MATCH = {
    "by-relationship": (SchemaMaker, _related("folder-1", n.SCHEMA),
                        lambda c: dl.async_related(c, "folder-1", n.SCHEMA)),
    "by-name": (SchemaMaker, _url(n.SCHEMA_TYPES_BY_NAME),
                lambda c: c._layout_resolve_schema_type("DirectorySchemaType::none", "test")),
    "schema-types-by-search-string": (SchemaMaker, _url(n.SCHEMA_TYPES_BY_SEARCH_STRING),
                                      lambda c: c._async_find_directory_layouts("none")),
    "governance-definitions-by-search-string": (GovernanceOfficer, _url(n.GOVERNANCE_DEFINITIONS_BY_SEARCH_STRING),
                                                lambda c: c._async_find_layout_standard_rules("none")),
    "associated-annotations": (DataDiscovery, _url(n.ASSOCIATED_ANNOTATIONS, elementGUID="folder-1"),
                               lambda c: c._async_get_layout_conformance("folder-1")),
    "new-annotations": (DataDiscovery, _url(n.NEW_ANNOTATIONS, surveyReportGUID="report-1"),
                        lambda c: c._async_get_path_violations(survey_report_guid="report-1")),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", list(NO_MATCH))
async def test_an_open_metadata_root_elements_response_without_its_list_is_nothing_found(endpoint, monkeypatch):
    # OpenMetadataRootElementsResponse leaves "elements" out when nothing matches.
    client_cls, url, call = NO_MATCH[endpoint]
    calls: list = []
    client = _client(client_cls, calls, monkeypatch, {url: {"class": "OpenMetadataRootElementsResponse",
                                                            "relatedHTTPCode": 200}})
    if endpoint == "by-name":
        with pytest.raises(PyegeriaException):    # nothing has that name: refused in words, not a KeyError
            await call(client)
    else:
        assert await call(client) == []
    assert any(c["url"] == url for c in calls)


# --- The template grammar --------------------------------------------------------------------------------------

TEMPLATE = ("run_{n:\\d+}/ [multiple]\n"
            "run_{n:\\d+}/report.pdf [role=report]\n"
            "run_{n:\\d+}/notes.txt [optional]\n"
            "data/raw/\n"
            "README.md [optional]\n")


def test_a_template_reads_as_egerias_parser_reads_it():
    segments = dl.template_to_segments("# a comment\n\n" + TEMPLATE)

    assert segments == [
        {"segmentType": "directory", "namePattern": "run_{n:\\d+}", "required": True, "multiple": True,
         "children": [
             {"segmentType": "file", "namePattern": "report.pdf", "required": True, "multiple": False,
              "artifactRole": "report"},
             {"segmentType": "file", "namePattern": "notes.txt", "required": False, "multiple": False}]},
        {"segmentType": "directory", "namePattern": "data", "required": True, "multiple": False,
         "children": [{"segmentType": "directory", "namePattern": "raw", "required": True, "multiple": False}]},
        {"segmentType": "file", "namePattern": "README.md", "required": False, "multiple": False},
    ]


def test_a_template_round_trips():
    segments = dl.template_to_segments(TEMPLATE)
    text = dl.segments_to_template(segments)

    assert dl.template_to_segments(text) == segments
    assert text == ("run_{n:\\d+}/ [multiple]\n"
                    "run_{n:\\d+}/report.pdf [role=report]\n"
                    "run_{n:\\d+}/notes.txt [optional]\n"
                    "data/\n"
                    "data/raw/\n"
                    "README.md [optional]\n")


def test_a_slash_inside_a_variable_is_not_a_level():
    segments = dl.template_to_segments("date={d:[0-9]{4}/[0-9]{2}}/\n")

    assert [s["namePattern"] for s in segments] == ["date={d:[0-9]{4}/[0-9]{2}}"]


@pytest.mark.parametrize("template", ["/\n", "a{b/\n", "a}b\n"], ids=["no-path", "unclosed", "not-opened"])
def test_a_bad_template_is_refused(template):
    with pytest.raises(PyegeriaException):
        dl.template_to_segments(template)


@pytest.mark.parametrize("segments, words", [
    ([{"segmentType": "file", "namePattern": "a", "children": [{"segmentType": "file", "namePattern": "b"}]}],
     "cannot have children"),
    ([{"segmentType": "file", "namePattern": "a", "findingId": "x"}], "findingId"),
    ([{"segmentType": "file", "namePattern": "a"}, {"segmentType": "file", "namePattern": "a"}], "repeats"),
    ([{"segmentType": "file", "namePattern": "a", "required": "yes"}], "true or false"),
], ids=["file-children", "unknown-key", "duplicate", "non-bool"])
def test_a_bad_segment_tree_is_refused(segments, words):
    with pytest.raises(PyegeriaException) as raised:
        dl.check_segments(segments, "test")

    assert words in str(raised.value)


def test_segments_sort_as_the_survey_sorts_them():
    segments = [{"position": 0, "segmentType": "file", "namePattern": "z"},
                {"segmentType": "directory", "namePattern": "b"},
                {"position": 2, "segmentType": "file", "namePattern": "a"},
                {"position": 2, "segmentType": "directory", "namePattern": "c"},
                {"position": 1, "segmentType": "file", "namePattern": "y"}]

    ordered = sorted(segments, key=dl.segment_sort_key)

    assert [s["namePattern"] for s in ordered] == ["y", "c", "a", "b", "z"]


def test_a_segment_is_named_as_egerias_adopt_action_names_it():
    seg = {"segmentType": "directory", "namePattern": "run_{n:\\d+}"}

    path = dl.segment_path("", seg)

    assert path == "run_{n:\\d+}/"
    assert dl.segment_qualified_name("DirectorySchemaType::runs", path) == "DirectorySchemaType::runs::run_{n:\\d+}/"


# --- How far Egeria follows an element's relationships (graphQueryDepth) ---------------------------------------
# Egeria's default sends back everything an element is related to, several steps out: 3.2 MB and 7 s for the 83 names
# of one layout. The layout reads use only headers, properties and links.

@pytest.mark.asyncio
async def test_related_elements_are_asked_for_without_their_own_relationships(monkeypatch):
    calls: list = []
    monkeypatch.setattr(dl, "RELATED_PAGE_SIZE", 1)
    client = _client(SchemaMaker, calls, monkeypatch)
    pages = iter([[_element(ST, n.DIRECTORY_SCHEMA_TYPE)], []])

    async def answer(method, url, body=None):
        calls.append(body)
        return _Response(_as("elements", *next(pages)))
    client._async_make_request = answer

    assert len(await dl.async_related(client, "folder-1", n.SCHEMA)) == 1
    assert calls == [{"class": "ResultsRequestBody", "startFrom": start, "pageSize": 1, "graphQueryDepth": 0}
                     for start in (0, 1)]


@pytest.mark.asyncio
@pytest.mark.parametrize("asked, sent", [({}, {}), ({"graph_query_depth": 0}, {"graphQueryDepth": 0}),
                                         ({"graph_query_depth": 2}, {"graphQueryDepth": 2})])
async def test_retrieve_sends_a_depth_only_when_asked(monkeypatch, asked, sent):
    """The default stays Egeria's own: callers outside this module read the diagram and related elements from it."""
    calls: list = []
    client = _client(SchemaMaker, calls, monkeypatch)
    await dl.async_retrieve(client, n.ELEMENT_BY_GUID, elementGUID="folder-1", **asked)
    assert [(c["url"], c["body"]) for c in calls] == [
        (_url(n.ELEMENT_BY_GUID, elementGUID="folder-1"), {"class": "GetRequestBody", **sent})]
