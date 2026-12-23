# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""
Dr.Egeria commands for directory layouts (md_processing/v2/directory_layouts.py), and the request-body checks
they rely on.

- The top-level key check: every request-body class refuses a key it does not bind, naming the class and keys.
- TemplateRequestBody sends ``isTemplateSubstitute`` (the key Egeria's TemplateOptions binds).
- update_layout_standard_rule takes a whole body, as create does.
- Each command's document goes through the real extractor, dispatcher and processor into the real pyegeria
  methods, whose HTTP calls are captured (tests/micro-tests/e64_dre_harness.py).

GUIDs are made up. Most carry Egeria's ``<TypeName>-`` prefix, as Egeria returns them for these types; one case
per command uses a plain GUID. No live server.
"""
import importlib.util
import json
import pathlib
import types

import pytest

from pyegeria.core import egeria_6_4_bodies as bodies
from pyegeria.core import egeria_layout_gate as layout_gate
from pyegeria.core._exceptions import PyegeriaInvalidParameterException
from pyegeria.core._server_client import ServerClient
from pyegeria.models import TemplateRequestBody
from pyegeria.omvs.data_discovery import DataDiscovery

_spec = importlib.util.spec_from_file_location("e64_dre_harness",
                                               pathlib.Path(__file__).with_name("e64_dre_harness.py"))
h = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h)

RULE = "LayoutStandardRule-6c1f0a2e-0000-4000-8000-000000000001"
RULE_PLAIN = "6c1f0a2e-0000-4000-8000-000000000002"
ST = "DirectorySchemaType-5b2e1d3c-0000-4000-8000-000000000001"
ST_PLAIN = "5b2e1d3c-0000-4000-8000-000000000002"
SEG = "PathSegmentAttribute-4a3d2c1b-0000-4000-8000-000000000001"
SEG2 = "PathSegmentAttribute-4a3d2c1b-0000-4000-8000-000000000002"
FOLDER = "FileFolder-3f4e5d6c-0000-4000-8000-000000000001"
REPORT = "SurveyReport-2e3f4a5b-0000-4000-8000-000000000001"
NOT_IN_LAYOUT_TYPES = "needs an Egeria with the directory layout types"


@pytest.fixture(autouse=True)
def _gate_unknown():
    """Each test starts with no cached gate answer (unknown: the request is sent)."""
    layout_gate.clear_cache()
    yield
    layout_gate.clear_cache()


@pytest.fixture(autouse=True)
def _fresh_element_cache():
    """Dr.Egeria caches name -> GUID across commands; each test starts from an empty cache, so a name one test
    resolved is not reused by the next."""
    from md_processing.md_processing_utils.common_md_utils import clear_element_dictionary
    clear_element_dictionary()
    yield
    clear_element_dictionary()


@pytest.fixture(autouse=True)
def _no_local_qualifier(monkeypatch):
    """EGERIA_LOCAL_QUALIFIER would prefix every derived qualified name."""
    monkeypatch.delenv("EGERIA_LOCAL_QUALIFIER", raising=False)


def _refusal(fn, *args, **kwargs) -> str:
    with pytest.raises(PyegeriaInvalidParameterException) as raised:
        fn(*args, **kwargs)
    return str(raised.value)


def _fake(monkeypatch, names=None, respond=None):
    fake = h.FakeEgeria(monkeypatch, names=names, respond=respond)
    monkeypatch.setattr(DataDiscovery, "check_connection", lambda self: "test")
    fake.data_discovery = fake._wrap(DataDiscovery(h.SERVER, h.PLATFORM, "user", "pwd"))
    fake.collections = _QualifiedNames()
    return fake


class _QualifiedNames:
    """Stands in for the `collections` subclient the processor takes its qualified-name helper from
    (md_processing/v2/processors.py derive_qualified_name). The shared harness has none, so without this the
    processor's fallback is used, which keeps whitespace. This calls the real ServerClient helper on a stub with
    no local qualifier; no client is constructed."""

    def __create_qualified_name__(self, *args, **kwargs):
        return ServerClient.__create_qualified_name__(types.SimpleNamespace(local_qualifier=None), *args, **kwargs)


def _no_layout_types(fake):
    layout_gate.set_status(h.PLATFORM, h.SERVER, False)


def _layout_writes(fake):
    """The recorded writes: POSTs that are not reads (a /retrieve path, a by-relationship query, or any request
    whose body is a GetRequestBody, such as the element-by-GUID lookup of a Parent)."""
    return [c for c in fake.calls if c["method"] == "POST" and not c["path"].endswith("/retrieve")
            and "by-relationship" not in c["path"] and (c.get("body") or {}).get("class") != "GetRequestBody"]


# ------------------------------------------------------------------------------- top-level request keys

@pytest.mark.parametrize("request_class", sorted(bodies.REQUEST_CLASS_FIELDS))
def test_each_request_class_refuses_a_key_it_does_not_bind(request_class):
    words = _refusal(bodies.check_unbound_request_keys, {"class": request_class, "notAnOption": True},
                     request_class, "a_method")
    assert f"a {request_class} does not read notAnOption" in words
    assert "Egeria would drop it silently" in words


@pytest.mark.parametrize("request_class", sorted(bodies.REQUEST_CLASS_FIELDS))
def test_each_request_class_accepts_every_key_it_binds(request_class):
    data = {"class": request_class, **{k: None for k in bodies.REQUEST_CLASS_FIELDS[request_class]}}
    bodies.check_unbound_request_keys(data, request_class, "a_method")


def test_the_table_covers_the_eleven_classes_checked_bodies_send():
    assert set(bodies.REQUEST_CLASS_FIELDS) == {
        "NewElementRequestBody", "NewAnnotationRequestBody", "NewRelationshipRequestBody", "UpdateElementRequestBody",
        "UpdateRelationshipRequestBody", "DeleteElementRequestBody", "DeleteRelationshipRequestBody",
        "TemplateRequestBody", "NewClassificationRequestBody", "MetadataSourceRequestBody",
        "UpdateWithTemplateRequestBody"}


def test_a_misspelt_option_is_refused_through_checked_body():
    words = _refusal(bodies.checked_body, {"class": "NewElementRequestBody", "anchorScopeGUID": ["x"]},
                     "a_method", request_class="NewElementRequestBody")
    assert "does not read anchorScopeGUID;" in words


def test_a_class_outside_the_table_is_not_key_checked():
    bodies.check_unbound_request_keys({"class": "FilterRequestBody", "filter": "x"}, "FilterRequestBody", "m")


# ------------------------------------------------------------------------------- TemplateRequestBody

def test_template_body_sends_is_template_substitute_false_by_default():
    dumped = TemplateRequestBody(class_="TemplateRequestBody", template_guid="t").model_dump(
        mode="json", by_alias=True, exclude_none=True)
    assert dumped["isTemplateSubstitute"] is False
    assert "templateSubstitute" not in dumped


@pytest.mark.parametrize("spelling", ["isTemplateSubstitute", "templateSubstitute", "template_substitute"])
def test_template_body_reads_every_spelling_and_sends_true(spelling):
    model = TemplateRequestBody.model_validate({"class": "TemplateRequestBody", "templateGUID": "t", spelling: True})
    dumped = model.model_dump(mode="json", by_alias=True, exclude_none=True)
    assert dumped["isTemplateSubstitute"] is True
    assert "templateSubstitute" not in dumped


@pytest.mark.asyncio
async def test_both_template_wrappers_send_a_template_model_through_the_key_check(monkeypatch):
    fake = _fake(monkeypatch)
    model = TemplateRequestBody(class_="TemplateRequestBody", template_guid="t")
    await fake.data_engineer._async_create_data_value_from_template(model)
    await fake.governance_officer._async_create_decision_from_template(model)
    sent = [c["body"] for c in fake.calls]
    assert len(sent) == 2
    for body in sent:
        assert body["isTemplateSubstitute"] is False
        assert set(body) - {"class"} <= set(bodies.REQUEST_CLASS_FIELDS["TemplateRequestBody"])


# ------------------------------------------------------------------------------- update_layout_standard_rule body

RULE_UPDATE_BODY = {"class": "UpdateElementRequestBody", "mergeUpdate": True,
                    "properties": {"class": "LayoutStandardRuleProperties", "typeName": "LayoutStandardRule",
                                   "description": "Run folders", "enforcementMode": "advisory"}}


@pytest.mark.asyncio
async def test_update_rule_sends_a_whole_body_as_given(monkeypatch):
    fake = _fake(monkeypatch)
    await fake.governance_officer._async_update_layout_standard_rule(RULE, body=RULE_UPDATE_BODY)
    [update] = fake.writes(f"governance-definitions/{RULE}/update")
    assert update["body"] == RULE_UPDATE_BODY


@pytest.mark.asyncio
async def test_update_rule_body_with_an_unknown_mode_is_refused(monkeypatch):
    fake = _fake(monkeypatch)
    body = json.loads(json.dumps(RULE_UPDATE_BODY))
    body["properties"]["enforcementMode"] = "strict"
    with pytest.raises(PyegeriaInvalidParameterException) as raised:
        await fake.governance_officer._async_update_layout_standard_rule(RULE, body=body)
    assert "enforcementMode must be one of enforced, advisory" in str(raised.value)
    assert not fake.writes("/update")


@pytest.mark.asyncio
async def test_update_rule_body_with_an_unbound_option_is_refused(monkeypatch):
    fake = _fake(monkeypatch)
    body = {**RULE_UPDATE_BODY, "isOwnAnchor": True}
    with pytest.raises(PyegeriaInvalidParameterException) as raised:
        await fake.governance_officer._async_update_layout_standard_rule(RULE, body=body)
    assert "a UpdateElementRequestBody does not read isOwnAnchor" in str(raised.value)
    assert not fake.writes("/update")


# ------------------------------------------------------------------------------- Layout Standard Rule

def _rule_create_answer(guid):
    def respond(method, path, body):
        if path == "governance-officer/governance-definitions" and method == "POST":
            return {"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": guid}
        return None
    return respond


def _rule_creates(fake):
    return [c for c in fake.calls if c["method"] == "POST" and c["path"] == "governance-officer/governance-definitions"]


@pytest.mark.asyncio
@pytest.mark.parametrize("guid", [RULE, RULE_PLAIN])
async def test_create_rule_sends_only_what_the_document_gives(monkeypatch, guid):
    fake = _fake(monkeypatch, respond=_rule_create_answer(guid))
    [result] = await h.run_doc(fake, """
## Create Layout Standard Rule
### Display Name
Run folders
### Description
Each run folder holds a report.
### Enforcement Mode
advisory
""")
    assert result["status"] == "success", result
    [create] = _rule_creates(fake)
    assert create["body"] == {"class": "NewElementRequestBody", "isOwnAnchor": True, "properties": {
        "class": "LayoutStandardRuleProperties", "typeName": "LayoutStandardRule",
        "qualifiedName": "LayoutStandardRule::Run-folders::1.0", "displayName": "Run folders",
        "description": "Each run folder holds a report.", "enforcementMode": "advisory"}}
    assert result["guid"] == guid   # printed exactly as Egeria returned it


@pytest.mark.asyncio
async def test_create_rule_with_no_mode_sends_none(monkeypatch):
    fake = _fake(monkeypatch, respond=_rule_create_answer(RULE))
    [result] = await h.run_doc(fake, "## Create Layout Standard Rule\n### Display Name\nNo mode\n")
    assert result["status"] == "success", result
    [create] = _rule_creates(fake)
    assert "enforcementMode" not in create["body"]["properties"]


@pytest.mark.asyncio
async def test_update_rule_sends_no_unsupplied_defaults(monkeypatch):
    qn = "LayoutStandardRule::Run-folders::1.0"

    def respond(method, path, body):
        if path == f"governance-officer/governance-definitions/{RULE}/retrieve":
            return {"class": "GovernanceDefinitionResponse", "relatedHTTPCode": 200,
                    "element": {"elementHeader": {"guid": RULE, "type": {"typeName": "LayoutStandardRule"}},
                                "properties": {"qualifiedName": qn, "displayName": "Run folders"}}}
        return None
    fake = _fake(monkeypatch, names={qn: RULE}, respond=respond)
    [result] = await h.run_doc(fake, "## Update Layout Standard Rule\n### Display Name\nRun folders\n"
                                     "### Enforcement Mode\nenforced\n")
    assert result["status"] == "success", result
    [update] = fake.writes(f"governance-definitions/{RULE}/update")
    props = update["body"]["properties"]
    assert props == {"class": "LayoutStandardRuleProperties", "typeName": "LayoutStandardRule",
                     "displayName": "Run folders", "enforcementMode": "enforced"}
    for key in ("authors", "implications", "outcomes", "results", "domainIdentifier"):
        assert key not in props


@pytest.mark.asyncio
async def test_a_label_the_command_does_not_have_is_warned_and_not_sent(monkeypatch):
    """The parser's existing unknown-label warning (md_processing/v2/parsing.py); the label never reaches the body."""
    fake = _fake(monkeypatch, respond=_rule_create_answer(RULE))
    [result] = await h.run_doc(fake, "## Create Layout Standard Rule\n### Display Name\nWith terms\n"
                                     "### Obligations\nkeep: forever\n")
    assert result["status"] == "success", result
    assert "Unknown attribute label: 'Obligations'" in str(result)
    [create] = _rule_creates(fake)
    assert not any("obligation" in key.lower() for key in create["body"]["properties"])
    assert not any("obligation" in key.lower() for key in create["body"])


def test_rule_properties_drops_a_given_property_the_class_does_not_read_and_reports_it():
    """Layer 2 (rule_properties docstring): set_gov_prop_body -> complete_bundle_properties -> drop_unread_keys
    removes the key and records a not-applied note."""
    from md_processing.md_processing_utils.typed_properties import not_applied_notes
    from md_processing.v2.directory_layouts import rule_properties

    attributes = {"Display Name": {"value": "With terms"}, "Obligations": {"value": {"keep": "forever"}}}
    props = rule_properties("LayoutStandardRule::With-terms::1.0", attributes)
    assert "obligations" not in props
    assert any("LayoutStandardRuleProperties has no obligations property" in note
               for note in not_applied_notes(attributes))


def test_checked_body_refuses_a_direct_rule_body_with_a_property_the_class_does_not_read():
    """Layer 3: a direct pyegeria caller's hand-built body is refused in words."""
    body = {"class": "NewElementRequestBody", "isOwnAnchor": True,
            "properties": {"class": "LayoutStandardRuleProperties", "qualifiedName": "LayoutStandardRule::x::1.0",
                           "displayName": "x", "obligations": {"keep": "forever"}}}
    words = _refusal(bodies.checked_body, body, "create_layout_standard_rule", request_class="NewElementRequestBody",
                     properties_classes={"LayoutStandardRuleProperties"}, required=True)
    assert "LayoutStandardRuleProperties does not read obligations" in words
    assert "Egeria would drop it silently" in words


@pytest.mark.asyncio
async def test_create_rule_on_a_platform_without_the_layout_types(monkeypatch):
    fake = _fake(monkeypatch, respond=_rule_create_answer(RULE))
    _no_layout_types(fake)
    [result] = await h.run_doc(fake, "## Create Layout Standard Rule\n### Display Name\nNo types\n")
    assert result["status"] == "failure", result
    assert NOT_IN_LAYOUT_TYPES in result["message"]
    assert not fake.writes("governance-officer/governance-definitions")


# ------------------------------------------------------------------------------- Directory Schema Type

def _creates_answer(guids):
    """Answer each create (schema type, then segments) with the next GUID in `guids`."""
    queue = list(guids)

    def respond(method, path, body):
        if method == "POST" and path in ("schema-maker/schema-types", "schema-maker/schema-attributes"):
            return {"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": queue.pop(0)}
        return None
    return respond


@pytest.mark.asyncio
async def test_create_schema_type_with_a_folder_and_a_template(monkeypatch):
    guids = [ST, SEG, SEG2, "PathSegmentAttribute-4a3d2c1b-0000-4000-8000-000000000003"]
    fake = _fake(monkeypatch, names={"Run area": FOLDER}, respond=_creates_answer(guids))
    [result] = await h.run_doc(fake, """
## Create Directory Schema Type
### Display Name
Runs
### Folder
Run area
### Layout Template
run_{n:\\d+}/ [multiple]
run_{n:\\d+}/report.pdf
notes.txt [optional] [role=notes]
""")
    assert result["status"] == "success", result
    [st_create] = fake.writes("schema-maker/schema-types")[:1]
    assert st_create["body"] == {"class": "NewElementRequestBody", "isOwnAnchor": False, "anchorGUID": FOLDER,
                                 "parentGUID": FOLDER, "parentRelationshipTypeName": "Schema", "parentAtEnd1": True,
                                 "properties": {"class": "DirectorySchemaTypeProperties",
                                                "typeName": "DirectorySchemaType",
                                                "qualifiedName": "DirectorySchemaType::Runs::1.0", "displayName": "Runs"}}
    segments = [c for c in fake.calls if c["path"] == "schema-maker/schema-attributes"]
    assert [s["body"]["properties"]["qualifiedName"] for s in segments] == [
        "DirectorySchemaType::Runs::1.0::run_{n:\\d+}/", "DirectorySchemaType::Runs::1.0::run_{n:\\d+}/report.pdf",
        "DirectorySchemaType::Runs::1.0::notes.txt"]
    assert all(s["body"]["anchorGUID"] == FOLDER for s in segments)
    links = [(c["path"], c["body"]["properties"]["position"]) for c in fake.calls if c["path"].endswith("/attach")]
    assert links == [
        (f"schema-maker/schema-types/{ST}/attribute-for-schema/{SEG}/attach", 1),
        (f"schema-maker/schema-attributes/{SEG}/nested-schema-attributes/{SEG2}/attach", 1),
        (f"schema-maker/schema-types/{ST}/attribute-for-schema/{guids[3]}/attach", 2)]
    assert result["guid"] == ST


@pytest.mark.asyncio
async def test_update_schema_type_template_adds_and_moves_but_never_deletes(monkeypatch):
    qn = "DirectorySchemaType::Runs::1.0"

    def respond(method, path, body):
        if path == f"schema-maker/schema-types/{ST_PLAIN}/retrieve":
            return {"class": "SchemaTypeResponse", "relatedHTTPCode": 200,
                    "element": {"elementHeader": {"guid": ST_PLAIN, "type": {"typeName": "DirectorySchemaType"}},
                                "properties": {"qualifiedName": qn}}}
        if method == "POST" and path == "schema-maker/schema-attributes":
            return {"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": SEG2}
        return None
    fake = _fake(monkeypatch, names={qn: ST_PLAIN}, respond=respond)

    async def current_layout(schema_type, *, include_guids=True):
        return {"schemaType": {"guid": ST_PLAIN, "qualifiedName": qn}, "rule": None, "segments": [
            {"position": 1, "segmentType": "file", "namePattern": "old.txt", "guid": SEG},
            {"position": 3, "segmentType": "file", "namePattern": "report.pdf", "required": True,
             "guid": "PathSegmentAttribute-keep"}]}
    monkeypatch.setattr(fake.schema_maker, "_async_get_directory_layout", current_layout)
    [result] = await h.run_doc(fake, "## Update Directory Schema Type\n### Display Name\nRuns\n"
                                     "### Layout Template\nreport.pdf [optional]\nnew.txt\n")
    assert result["status"] == "success", result
    paths = [c["path"] for c in fake.calls]
    assert f"schema-maker/schema-attributes/PathSegmentAttribute-keep/update" in paths
    assert f"schema-maker/schema-types/{ST_PLAIN}/attribute-for-schema/PathSegmentAttribute-keep/detach" in paths
    assert f"schema-maker/schema-types/{ST_PLAIN}/attribute-for-schema/{SEG2}/attach" in paths
    assert not any(SEG in p and ("detach" in p or "delete" in p) for p in paths)
    assert any("old.txt" in w and "left in place" in w for w in result.get("warnings", []))


@pytest.mark.asyncio
async def test_create_schema_type_on_a_platform_without_the_layout_types(monkeypatch):
    fake = _fake(monkeypatch, respond=_creates_answer([ST]))
    _no_layout_types(fake)
    [result] = await h.run_doc(fake, "## Create Directory Schema Type\n### Display Name\nNo types\n")
    assert result["status"] == "failure", result
    assert NOT_IN_LAYOUT_TYPES in result["message"]
    assert not _layout_writes(fake)


# ------------------------------------------------------------------------------- Path Segment

def _parent_is(parent_guid, type_name, segment_type=None):
    def respond(method, path, body):
        if path == f"classification-explorer/elements/{parent_guid}":
            props = {"segmentType": segment_type} if segment_type else {}
            return {"class": "OpenMetadataRootElementResponse", "relatedHTTPCode": 200,
                    "element": {"elementHeader": {"guid": parent_guid, "type": {"typeName": type_name}},
                                "properties": props}}
        if method == "POST" and path == "schema-maker/schema-attributes":
            return {"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": SEG}
        return None
    return respond


@pytest.mark.asyncio
@pytest.mark.parametrize("parent", [ST, ST_PLAIN])
async def test_create_path_segment_under_a_schema_type(monkeypatch, parent):
    fake = _fake(monkeypatch, names={"Runs": parent}, respond=_parent_is(parent, "DirectorySchemaType"))
    [result] = await h.run_doc(fake, """
## Create Path Segment
### Display Name
report
### Parent
Runs
### Position
2
### Segment Type
file
### Name Pattern
report.pdf
### Required
false
""")
    assert result["status"] == "success", result
    [create] = [c for c in fake.calls if c["path"] == "schema-maker/schema-attributes"]
    assert create["body"]["properties"] == {
        "class": "PathSegmentAttributeProperties", "typeName": "PathSegmentAttribute",
        "qualifiedName": "PathSegmentAttribute::report::1.0", "displayName": "report", "segmentType": "file",
        "namePattern": "report.pdf", "required": False}
    [link] = fake.writes("/attach")
    assert link["path"] == f"schema-maker/schema-types/{parent}/attribute-for-schema/{SEG}/attach"
    assert link["body"]["properties"]["position"] == 2
    assert result["guid"] == SEG


SEGMENT_DOC = ("## Create Path Segment\n### Display Name\nreport\n### Parent\nRuns\n{position}"
               "### Segment Type\nfile\n### Name Pattern\nreport.pdf\n")


@pytest.mark.asyncio
async def test_create_path_segment_without_a_position_is_refused_before_any_request(monkeypatch):
    fake = _fake(monkeypatch, names={"Runs": ST}, respond=_parent_is(ST, "DirectorySchemaType"))
    [result] = await h.run_doc(fake, SEGMENT_DOC.format(position=""))
    assert result["status"] == "failure", result
    assert "needs a Position: it is required, and counts from 1" in result["message"]
    assert fake.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("position", ["0", "-1"])
async def test_create_path_segment_below_position_1_is_refused_before_any_request(monkeypatch, position):
    fake = _fake(monkeypatch, names={"Runs": ST}, respond=_parent_is(ST, "DirectorySchemaType"))
    [result] = await h.run_doc(fake, SEGMENT_DOC.format(position=f"### Position\n{position}\n"))
    assert result["status"] == "failure", result
    assert "position must be an int of 1 or more" in result["message"]
    assert "Egeria reads 0 as no position" in result["message"]
    assert fake.calls == []


@pytest.mark.asyncio
async def test_create_path_segment_at_position_1_is_accepted(monkeypatch):
    fake = _fake(monkeypatch, names={"Runs": ST}, respond=_parent_is(ST, "DirectorySchemaType"))
    [result] = await h.run_doc(fake, SEGMENT_DOC.format(position="### Position\n1\n"))
    assert result["status"] == "success", result
    [link] = fake.writes("/attach")
    assert link["body"]["properties"]["position"] == 1


@pytest.mark.asyncio
async def test_a_file_segment_cannot_be_a_parent(monkeypatch):
    fake = _fake(monkeypatch, names={"report": SEG2}, respond=_parent_is(SEG2, "PathSegmentAttribute", "file"))
    [result] = await h.run_doc(fake, "## Create Path Segment\n### Display Name\nx\n### Parent\nreport\n"
                                     "### Position\n1\n### Segment Type\nfile\n### Name Pattern\nx\n")
    assert result["status"] == "failure", result
    assert "is a file segment" in result["message"]
    assert not _layout_writes(fake)
    assert not [c for c in fake.calls if c["path"] == "schema-maker/schema-attributes" or c["path"].endswith("/attach")]


@pytest.mark.asyncio
async def test_update_path_segment_with_a_position_relinks_it(monkeypatch):
    qn = "PathSegmentAttribute::report::1.0"
    parent = _parent_is(SEG2, "PathSegmentAttribute", "directory")

    def respond(method, path, body):
        if path == f"schema-maker/schema-attributes/{SEG}/retrieve":
            return {"class": "SchemaAttributeResponse", "relatedHTTPCode": 200,
                    "element": {"elementHeader": {"guid": SEG, "type": {"typeName": "PathSegmentAttribute"}},
                                "properties": {"qualifiedName": qn}}}
        return parent(method, path, body)
    fake = _fake(monkeypatch, names={qn: SEG, "run dir": SEG2}, respond=respond)
    [result] = await h.run_doc(fake, "## Update Path Segment\n### Display Name\nreport\n### Parent\nrun dir\n"
                                     "### Position\n3\n")
    assert result["status"] == "success", result
    paths = [c["path"] for c in fake.calls]
    detach = f"schema-maker/schema-attributes/{SEG2}/nested-schema-attributes/{SEG}/detach"
    attach = f"schema-maker/schema-attributes/{SEG2}/nested-schema-attributes/{SEG}/attach"
    assert paths.index(detach) < paths.index(attach)
    [link] = fake.writes(attach)
    assert link["body"]["properties"]["position"] == 3


# ------------------------------------------------------------------------------- views

@pytest.mark.asyncio
async def test_view_directory_layout_says_an_unset_mode_is_treated_as_enforced(monkeypatch):
    fake = _fake(monkeypatch)
    asked = []

    async def get_layout(schema_type, *, include_guids=True):
        asked.append(schema_type)
        return {"schemaType": {"guid": ST, "qualifiedName": "DirectorySchemaType::Runs"},
                "rule": {"guid": RULE, "qualifiedName": "LayoutStandardRule::Runs"},
                "segments": [{"position": 1, "segmentType": "file", "namePattern": "report.pdf", "guid": SEG}]}
    monkeypatch.setattr(fake.schema_maker, "_async_get_directory_layout", get_layout)
    [result] = await h.run_doc(fake, f"## View Directory Layout\n### Directory Schema Type\n{ST}\n")
    assert result["status"] == "success", result
    assert asked == [ST]
    assert "enforcementMode**: unset (treated as enforced)" in result["output"]
    assert "report.pdf\n" in result["output"]
    assert RULE in result["output"] and SEG in result["output"]


@pytest.mark.asyncio
async def test_view_directory_layout_of_a_folder_with_none(monkeypatch):
    fake = _fake(monkeypatch, names={"Run area": FOLDER})

    async def get_folder_layout(folder_guid, *, include_guids=True):
        assert folder_guid == FOLDER
        return None
    monkeypatch.setattr(fake.schema_maker, "_async_get_folder_layout", get_folder_layout)
    [result] = await h.run_doc(fake, "## View Directory Layout\n### Folder\nRun area\n")
    assert result["status"] == "success", result
    assert "The folder has no directory layout" in result["output"]


@pytest.mark.asyncio
@pytest.mark.parametrize("command, method", [("View Layout Conformance", "_async_get_layout_conformance"),
                                             ("View Path Violations", "_async_get_path_violations")])
@pytest.mark.parametrize("attribute, name, expected", [("Layout Survey Report", "Survey 1", (None, REPORT)),
                                                       ("Folder", "Run area", (FOLDER, None))])
async def test_layout_annotation_views_by_folder_or_survey_report(monkeypatch, command, method, attribute, name,
                                                                  expected):
    fake = _fake(monkeypatch, names={"Survey 1": REPORT, "Run area": FOLDER})
    asked = []

    async def read(folder_guid=None, *, survey_report_guid=None, start_from=0, page_size=100):
        asked.append((folder_guid, survey_report_guid))
        return [{"guid": "Annotation-1", "typeName": "PathViolationAnnotation",
                 "properties": {"offendingPath": "run_7/x.tmp", "actionProperties": {"k": "v"}},
                 "elementHeader": {"versions": {"createdBy": "surveyor",
                                                "createTime": "2026-12-07T10:00:00.000+00:00"}}},
                {"guid": "Annotation-2", "typeName": "PathViolationAnnotation", "properties": {}}]
    monkeypatch.setattr(fake.data_discovery, method, read)
    [result] = await h.run_doc(fake, f"## {command}\n### {attribute}\n{name}\n")
    assert result["status"] == "success", result
    assert asked == [expected]
    assert '"offendingPath": "run_7/x.tmp"' in result["output"]
    assert "Written 2026-12-07T10:00:00.000+00:00 by surveyor" in result["output"]
    assert "Written: Egeria returned no versions for this annotation" in result["output"]


@pytest.mark.asyncio
async def test_a_layout_annotation_view_needs_a_folder_or_a_survey_report(monkeypatch):
    fake = _fake(monkeypatch)
    [result] = await h.run_doc(fake, "## View Path Violations\n### Description\nnone given\n")
    assert result["status"] == "failure", result
    assert "needs a Folder or a Layout Survey Report" in result["message"]


@pytest.mark.asyncio
async def test_a_layout_view_on_a_platform_without_the_layout_types(monkeypatch):
    fake = _fake(monkeypatch)
    _no_layout_types(fake)
    [result] = await h.run_doc(fake, f"## View Directory Layout\n### Directory Schema Type\n{ST}\n")
    assert result["status"] == "failure", result
    assert NOT_IN_LAYOUT_TYPES in result["message"]


# ------------------------------------------------------------------------------- reused link commands

@pytest.mark.asyncio
async def test_link_governed_by_folder_to_a_rule_takes_prefixed_guids(monkeypatch):
    fake = _fake(monkeypatch)
    fake._async_attach_governed_by_definition = fake.governance_officer._async_attach_governed_by_definition
    [result] = await h.run_doc(fake, f"## Link Governed By\n### Governance Definition\n{RULE}\n"
                                     f"### Referenceable\n{FOLDER}\n")
    assert result["status"] == "success", result
    [link] = [c for c in fake.calls if RULE in c["path"] and FOLDER in c["path"]]
    assert link["body"]["class"] == "NewRelationshipRequestBody"


@pytest.mark.asyncio
async def test_link_schema_folder_to_a_layout_takes_prefixed_guids(monkeypatch):
    fake = _fake(monkeypatch)
    [result] = await h.run_doc(fake, f"## Link Schema\n### Schema Element GUID\n{FOLDER}\n"
                                     f"### Schema Type GUID\n{ST}\n")
    assert result["status"] == "success", result
    [link] = fake.writes(f"elements/{FOLDER}/schema-types/{ST}/attach")
    assert link["body"]["class"] == "NewRelationshipRequestBody"


@pytest.mark.asyncio
@pytest.mark.parametrize("om_type", ["DirectorySchemaType", "PathSegmentAttribute"])
async def test_the_element_to_update_is_read_whole(monkeypatch, om_type):
    """The search keywords it already has are read from its related elements, so that none is added twice."""
    from md_processing.v2 import directory_layouts as commands
    asked = []

    async def retrieve(client, path, *, graph_query_depth=None, **guids):
        asked.append(graph_query_depth)
        return {}
    monkeypatch.setattr(commands.dl, "async_retrieve", retrieve)
    processor = types.SimpleNamespace(client=types.SimpleNamespace(schema_maker=None), _om_type=lambda: om_type)
    cls = next(c for c in vars(commands).values()
               if isinstance(c, type) and "_merge_segments" in vars(c))
    await cls.fetch_element(processor, "guid-1")
    assert asked == [None]
