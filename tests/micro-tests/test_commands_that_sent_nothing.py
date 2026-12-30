# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Attach Comment, Assign Data Value Specification and Detach First Process Step never did their job. The first two
gave no sign of it."""
import importlib.util
from pathlib import Path

import pytest

from md_processing.v2.extraction import UniversalExtractor
from pyegeria.core._exceptions import PyegeriaException

pytestmark = pytest.mark.unit
_spec = importlib.util.spec_from_file_location("dre_wire_harness", Path(__file__).parent / "dre_wire_harness.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)
A, B = "QN::A", "QN::B"


def _document(command, **values):
    return f"## {command}\n" + "".join(f"\n### {n.replace('_', ' ')}\n{v}\n" for n, v in values.items())


def _comment(**properties):
    """An answer as Egeria gives it: the text is under `properties`, not at the top."""
    return {"/comments/": {"class": "OpenMetadataRootElementResponse", "relatedHTTPCode": 200, "element": {
        "class": "OpenMetadataRootElement", "elementHeader": {"guid": H.guid_of(B), "type": {"typeName": "Comment"}},
        "properties": {"class": "CommentProperties", **properties}}}}


async def test_attach_comment_copies_the_text_of_an_existing_comment(monkeypatch):
    wire = await H.run_document(monkeypatch, _document("Attach Comment", Commented_On_Element=A, Comment=B), (A, B),
                                reads=_comment(description="It works.", commentType="ANSWER"))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    (write,) = wire.writes
    assert write["path"].startswith(f"feedback-manager/elements/{H.guid_of(A)}/comments")
    assert (write["body"]["properties"]["description"], write["body"]["properties"]["commentType"]) == \
        ("It works.", "ANSWER")


@pytest.mark.parametrize("values, reads, words", [
    ({}, None, "'Comment'"), ({"Comment": ""}, None, "'Comment'"), ({"Comment": B}, _comment(), "no text")])
async def test_attach_comment_without_a_text_fails(monkeypatch, values, reads, words):
    wire = await H.run_document(monkeypatch, _document("Attach Comment", Commented_On_Element=A, **values), (A, B),
                                reads=reads)
    assert wire.results[0]["status"] == "failure" and words in wire.results[0]["message"]
    assert wire.writes == []


@pytest.mark.parametrize("verb, end", [("Assign", "attach"), ("Link", "attach"), ("Attach", "attach"),
                                       ("Detach", "detach"), ("Unlink", "detach")])
async def test_assign_data_value_specification_is_a_command(monkeypatch, verb, end):
    text = _document(f"{verb} Data Value Specification", Data_Value_Specification=A, Element_Id=B)
    wire = await H.run_document(monkeypatch, text, (A, B))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    (write,) = wire.writes
    assert H.guid_of(A) in write["path"] and H.guid_of(B) in write["path"] and write["path"].endswith(end)


@pytest.mark.parametrize("line", ["Assign owners to the data", "## Assign an owner", "Assign Data Value Specification to all"])
def test_other_text_that_starts_with_assign_stays_text(line):
    assert [c for c in UniversalExtractor(line + "\n").extract_commands() if c.is_command] == []


@pytest.mark.parametrize("verb", ["Assign", "Detach"])
async def test_data_value_specification_refused_by_egeria_is_a_failure(monkeypatch, verb):
    """The error was logged, and the command reported success."""
    from pyegeria.omvs.data_designer import DataDesigner

    async def refuse(self, *args, **kwargs):
        raise PyegeriaException(context={"issue": "Egeria refused it"})
    for method in ("_async_link_data_value_assignment", "_async_detach_data_value_assignment"):
        monkeypatch.setattr(DataDesigner, method, refuse)
    text = _document(f"{verb} Data Value Specification", Data_Value_Specification=A, Element_Id=B)
    wire = await H.run_document(monkeypatch, text, (A, B))
    assert wire.results[0]["status"] == "failure"


async def test_detach_first_process_step_names_both_ends(monkeypatch):
    text = _document("Detach First Process Step", Governance_Action_Process=A, Governance_Action_Process_Step=B)
    wire = await H.run_document(monkeypatch, text, (A, B))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    assert wire.paths() == [f"action-author/governance-action-processes/{H.guid_of(A)}/first-process-step/"
                            f"{H.guid_of(B)}/detach"]


@pytest.mark.parametrize("verb, sent", [("Add", "add"), ("Link", "add"), ("Attach", "add"),
                                        ("Remove", "remove"), ("Detach", "remove"), ("Unlink", "remove")])
@pytest.mark.parametrize("noun, end, values, properties", [
    ("Calculated Value", "Schema Attribute GUID", {"Formula": "a + b"}, {"formula": "a + b"}),
    ("Primary Key Classification", "Relational Column GUID", {"Primary Key Name": "id"}, {"displayName": "id"}),
    ("Type Embedded Attribute", "Schema Attribute GUID", {"Embedded Data Type": "int"}, {"dataType": "int"})])
async def test_a_schema_classification_is_added_or_removed_as_the_verb_says(monkeypatch, verb, sent, noun, end, values,
                                                                            properties):
    """Link and Attach, which mean Add, sent the removal."""
    wire = await H.run_document(monkeypatch, _document(f"{verb} {noun}", **{end: A}, **(values if sent == "add" else {})), (A,))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    (write,) = wire.writes
    assert H.guid_of(A) in write["path"] and write["path"].endswith("/remove") == (sent == "remove")
    if sent == "add":
        assert write["body"]["class"] == "NewClassificationRequestBody"
        assert properties.items() <= write["body"]["properties"].items()


async def test_declassify_ownership_removes_the_owner(monkeypatch):
    """Its request was passed on as `for_lineage`, so pyegeria refused every one."""
    wire = await H.run_document(monkeypatch, _document("Declassify Ownership", Target_Element=A), (A,))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    (write,) = wire.writes
    assert write["path"].endswith(f"elements/{H.guid_of(A)}/ownership/remove")
    assert write["body"]["class"] == "DeleteClassificationRequestBody"


async def test_add_comment_creates_a_comment(monkeypatch):
    """Create Comment lists Add Comment as another name, but it ran Attach Comment."""
    writes = []
    for command in ("Create Comment", "Add Comment"):
        text = _document(command, Display_Name="Note", Commented_On_Element=A, Description="It works.")
        wire = await H.run_document(monkeypatch, text, (A,))
        assert wire.results[0]["status"] == "success", wire.results[0]["message"]
        writes.append([(w["path"], w["body"]) for w in wire.writes])
    assert writes[0] == writes[1] and len(writes[0]) == 1
    (path, body), = writes[0]
    assert path.startswith(f"feedback-manager/elements/{H.guid_of(A)}/comments")
    assert body["properties"]["description"] == "It works."


_CLEARS = [("Clear Valid Metadata Value", {}, "clear-value/status?preferredValue=ACTIVE&typeName=Asset"),
           ("Clear Valid Metadata Map Name", {}, "clear-map-name/status?mapName=ACTIVE&typeName=Asset"),
           ("Clear Valid Metadata Map Value", {"Map Name": "m"}, "clear-map-value/status/m?preferredValue=ACTIVE&typeName=Asset")]


@pytest.mark.parametrize("command, more, path", _CLEARS)
async def test_a_clear_sends_the_value_it_is_given(monkeypatch, command, more, path):
    values = {"Metadata Property Name": "status", "Type Name": "Asset", "Preferred Value": "ACTIVE", **more}
    wire = await H.run_document(monkeypatch, _document(command, **values))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    assert wire.paths() == [f"valid-metadata/{path}"]


@pytest.mark.parametrize("value", [{}, {"Preferred Value": ""}])
@pytest.mark.parametrize("command, more, path", _CLEARS)
async def test_a_clear_without_its_value_is_refused(monkeypatch, command, more, path, value):
    """It asked Egeria to clear a value called "None"."""
    values = {"Metadata Property Name": "status", **more, **value}
    wire = await H.run_document(monkeypatch, _document(command, **values))
    assert wire.results[0]["status"] == "failure" and "'Preferred Value'" in wire.results[0]["message"]
    assert wire.writes == []


@pytest.mark.parametrize("missing", [None, "", " "])
@pytest.mark.parametrize("method, args", [("clear_valid_metadata_value", ()), ("clear_valid_metadata_map_name", ()),
                                          ("clear_valid_metadata_map_value", ("m",))])
def test_the_clear_methods_refuse_a_missing_value(monkeypatch, method, args, missing):
    from pyegeria.core._exceptions import PyegeriaInvalidParameterException
    from pyegeria.omvs.valid_metadata import ValidMetadataManager
    sent = []

    async def request(self, *args, **kwargs):
        sent.append(args)
    monkeypatch.setattr(ValidMetadataManager, "_async_make_request", request)
    client = object.__new__(ValidMetadataManager)
    client.platform_url, client.view_server = "https://localhost:1", "view-server"
    with pytest.raises(PyegeriaInvalidParameterException, match="is missing"):
        getattr(client, method)("status", "Asset", *args, missing)
    assert sent == []


@pytest.mark.parametrize("asked, stored", [
    ({}, B), ({"Owner Property Name": "qualifiedName"}, "Person::B"), ({"Owner Property Name": "displayName"}, "Bee"),
    ({"Owner Property Name": "guid"}, H.guid_of(B))])
async def test_ownership_stores_the_owner_that_was_asked_for(monkeypatch, asked, stored):
    """It stored the owner's GUID, whatever Owner Property Name said."""
    person = {f"/elements/{H.guid_of(B)}": {"class": "OpenMetadataRootElementResponse", "relatedHTTPCode": 200, "element": {
        "elementHeader": {"guid": H.guid_of(B)}, "properties": {"qualifiedName": "Person::B", "displayName": "Bee"}}}}
    text = _document("Classify Ownership", Target_Element=A, Owner=B, Owner_Type_Name="Person", **asked)
    wire = await H.run_document(monkeypatch, text, (A, B), reads=person)
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    (write,) = wire.writes
    assert write["body"]["properties"]["owner"] == stored
    assert write["body"]["properties"].get("ownerPropertyName") == asked.get("Owner Property Name")


@pytest.mark.parametrize("answer", [{"elementHeader": {}, "properties": {"qualifiedName": "Person::B"}}, None])
async def test_ownership_by_a_property_the_owner_lacks_is_refused(monkeypatch, answer):
    reads = {f"/elements/{H.guid_of(B)}": {"relatedHTTPCode": 200, **({"element": answer} if answer else {})}}
    text = _document("Classify Ownership", Target_Element=A, Owner=B, Owner_Property_Name="userId")
    wire = await H.run_document(monkeypatch, text, (A, B), reads=reads)
    assert wire.results[0]["status"] == "failure" and "userId" in wire.results[0]["message"]
    assert wire.writes == []
