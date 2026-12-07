# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Dr.Egeria Location Arena commands (md_processing/v2/location_arena.py), run as documents.

A document goes through the real extractor, dispatcher and processor to the REAL pyegeria LocationArena client,
whose request is recorded (e64_dre_harness). So each test sees the URL and body pyegeria would send.

No live server.
"""
import importlib.util
import json
import pathlib

import pytest

from pyegeria.omvs.location_arena import LocationArena

_spec = importlib.util.spec_from_file_location("e64_dre_harness",
                                               pathlib.Path(__file__).with_name("e64_dre_harness.py"))
h = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h)

SPEC_FILE = (pathlib.Path(__file__).parents[2] / "md_processing" / "data" / "compact_commands"
             / "commands_location_arena_compact.json")
BUILDING, ROOM, CORRIDOR, SERVER_GUID = (f"1oc00000-0000-4000-8000-00000000000{i}" for i in range(1, 5))
NAMES = {"Location::building-1": BUILDING, "Location::room-101": ROOM, "Location::corridor-1": CORRIDOR,
         "SoftwareServer::db-1": SERVER_GUID}


@pytest.fixture(autouse=True)
def _fresh_element_cache():
    from md_processing.md_processing_utils.common_md_utils import (
        clear_element_dictionary,
    )
    clear_element_dictionary()
    yield
    clear_element_dictionary()


def _fake(monkeypatch, existing_relationships=()):
    fake = h.FakeEgeria(monkeypatch, names=dict(NAMES))
    monkeypatch.setattr(LocationArena, "check_connection", lambda self: "test")
    arena = fake._wrap(LocationArena(h.SERVER, h.PLATFORM, "user", "pwd"))
    for name in dir(arena):
        if name.startswith("_async_") and "location" in name:
            setattr(fake, name, getattr(arena, name))

    async def find_relationships(body):
        return {"relationships": [r for r in existing_relationships
                                  if r["relationshipType"] == body["relationshipTypeName"]]}
    fake._async_find_relationships_between_elements = find_relationships
    return fake


def _relationship(type_name, end1, end2, guid="re1a0000-0000-4000-8000-000000000001"):
    """As find_relationships_between_elements returns one (the fields the matcher reads)."""
    return {"relationshipGUID": guid, "relationshipType": type_name,
            "elementGUIDAtEnd1": end1, "elementGUIDAtEnd2": end2}


def _doc(command, **attributes):
    text = f"## {command}\n"
    for attribute, value in attributes.items():
        text += f"### {attribute.replace('_', ' ')}\n{value}\n"
    return text


def _posts(fake, path_part):
    return [c for c in fake.writes(path_part) if c["method"] == "POST"]


@pytest.mark.asyncio
async def test_create_location(monkeypatch):
    fake = _fake(monkeypatch)
    [result] = await h.run_doc(fake, _doc("Create Location", Display_Name="Building 1",
                                          Qualified_Name="Location::building-2", Description="The main building"))
    assert result["status"] == "success", result
    [create] = _posts(fake, "location-arena/locations")
    assert create["path"].endswith("location-arena/locations")
    props = create["body"]["properties"]
    assert props["class"] == "LocationProperties"
    assert (props["qualifiedName"], props["displayName"], props["description"]) == \
        ("Location::building-2", "Building 1", "The main building")


@pytest.mark.asyncio
async def test_delete_location_is_a_soft_delete(monkeypatch):
    fake = _fake(monkeypatch)
    [result] = await h.run_doc(fake, _doc("Delete Location", Location="Location::room-101"))
    assert result["status"] == "success", result
    [delete] = fake.writes(f"locations/{ROOM}/delete")
    assert delete["body"]["class"] == "DeleteElementRequestBody"
    assert not delete["body"].get("cascadedDelete")
    assert delete["body"].get("deleteMethod") in (None, "SOFT_DELETE")


@pytest.mark.asyncio
async def test_delete_location_needs_a_location_that_resolves(monkeypatch):
    fake = _fake(monkeypatch)
    [result] = await h.run_doc(fake, _doc("Delete Location", Location="Location::nowhere"))
    assert result["status"] != "success"
    assert not fake.writes("/delete")


@pytest.mark.asyncio
@pytest.mark.parametrize("command, attributes, path, props_class", [
    ("Link Nested Location", {"Parent_Location": "Location::building-1", "Nested_Location": "Location::room-101"},
     f"locations/{BUILDING}/nested-locations/{ROOM}/attach", "NestedLocationProperties"),
    ("Link Adjacent Location", {"Location": "Location::room-101", "Adjacent_Location": "Location::corridor-1"},
     f"locations/{ROOM}/adjacent-locations/{CORRIDOR}/attach", "AdjacentLocationProperties"),
    ("Link Known Location", {"Located_Element": "SoftwareServer::db-1", "Location": "Location::room-101"},
     f"elements/{SERVER_GUID}/known-locations/{ROOM}/attach", "KnownLocationProperties"),
])
async def test_links_go_to_their_ends_in_order(monkeypatch, command, attributes, path, props_class):
    fake = _fake(monkeypatch)
    [result] = await h.run_doc(fake, _doc(command, Label="main", Description="why", **attributes))
    assert result["status"] == "success", result
    [link] = fake.writes(path)
    assert link["body"]["class"] == "NewRelationshipRequestBody"
    assert link["body"]["properties"]["class"] == props_class
    assert (link["body"]["properties"]["label"], link["body"]["properties"]["description"]) == ("main", "why")


@pytest.mark.asyncio
@pytest.mark.parametrize("command, attributes, path", [
    ("Detach Nested Location", {"Parent_Location": "Location::building-1", "Nested_Location": "Location::room-101"},
     f"locations/{BUILDING}/nested-locations/{ROOM}/detach"),
    ("Detach Adjacent Location", {"Location": "Location::room-101", "Adjacent_Location": "Location::corridor-1"},
     f"locations/{ROOM}/adjacent-locations/{CORRIDOR}/detach"),
    ("Detach Known Location", {"Located_Element": "SoftwareServer::db-1", "Location": "Location::room-101"},
     f"elements/{SERVER_GUID}/known-locations/{ROOM}/detach"),
])
async def test_detach(monkeypatch, command, attributes, path):
    fake = _fake(monkeypatch)
    [result] = await h.run_doc(fake, _doc(command, **attributes))
    assert result["status"] == "success", result
    [detach] = fake.writes(path)
    assert detach["body"]["class"] == "DeleteRelationshipRequestBody"


@pytest.mark.asyncio
async def test_an_existing_link_is_reused(monkeypatch):
    fake = _fake(monkeypatch, [_relationship("NestedLocation", BUILDING, ROOM)])
    [result] = await h.run_doc(fake, _doc("Link Nested Location", Parent_Location="Location::building-1",
                                          Nested_Location="Location::room-101"))
    assert result["status"] == "success", result
    assert not fake.writes("/attach")


@pytest.mark.asyncio
async def test_an_adjacency_either_way_round_is_reused(monkeypatch):
    fake = _fake(monkeypatch, [_relationship("AdjacentLocation", CORRIDOR, ROOM)])
    [result] = await h.run_doc(fake, _doc("Link Adjacent Location", Location="Location::room-101",
                                          Adjacent_Location="Location::corridor-1"))
    assert result["status"] == "success", result
    assert not fake.writes("/attach")


@pytest.mark.asyncio
async def test_a_link_needs_both_ends(monkeypatch):
    fake = _fake(monkeypatch)
    [result] = await h.run_doc(fake, _doc("Link Nested Location", Parent_Location="Location::building-1",
                                          Nested_Location="Location::nowhere"))
    assert result["status"] != "success"
    assert not fake.writes("/attach")


@pytest.mark.asyncio
@pytest.mark.parametrize("command, attributes, path, expected", [
    ("Classify Location as Fixed Location",
     {"Coordinates": "51.5, -0.1", "Map_Projection": "WGS84", "Postal_Address": "1 High St", "Location_Time_Zone": "Europe/London"},
     "fixed-location", {"class": "FixedLocationProperties", "coordinates": "51.5, -0.1", "mapProjection": "WGS84",
                        "postalAddress": "1 High St", "timeZone": "Europe/London"}),
    ("Classify Location as Cyber Location", {"Location_Network_Address": "10.0.0.12"},
     "cyber-location", {"class": "CyberLocationProperties", "networkAddress": "10.0.0.12"}),
    ("Classify Location as Secure Location", {"Description": "Badge access", "Security_Level": "restricted"},
     "secure-location", {"class": "SecureLocationProperties", "description": "Badge access", "level": "restricted"}),
])
async def test_classify(monkeypatch, command, attributes, path, expected):
    fake = _fake(monkeypatch)
    [result] = await h.run_doc(fake, _doc(command, Location="Location::room-101", **attributes))
    assert result["status"] == "success", result
    [classify] = [c for c in fake.writes(f"locations/{ROOM}/{path}") if not c["path"].endswith("/remove")]
    assert classify["body"]["class"] == "NewClassificationRequestBody"
    assert classify["body"]["properties"] == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("noun, path", [("Fixed Location", "fixed-location"), ("Cyber Location", "cyber-location"),
                                        ("Secure Location", "secure-location")])
async def test_declassify(monkeypatch, noun, path):
    fake = _fake(monkeypatch)
    [result] = await h.run_doc(fake, _doc(f"Declassify Location as {noun}", Location="Location::room-101"))
    assert result["status"] == "success", result
    [remove] = fake.writes(f"locations/{ROOM}/{path}/remove")
    assert remove["body"]["class"] == "DeleteClassificationRequestBody"


def test_the_spec_and_the_processors_agree():
    from md_processing.v2.location_arena import (
        LOCATION_ARENA_PROCESSORS,
        LOCATION_CLASSIFICATIONS,
        LOCATION_LINKS,
    )
    spec = json.loads(SPEC_FILE.read_text(encoding="utf-8"))
    commands = spec["commands"]
    assert commands["Create Location"]["upsert"] is True
    for name, command in commands.items():
        assert command["family"] == "Location Arena"
        assert name in LOCATION_ARENA_PROCESSORS, name
        if command["verb"] == "Link":
            assert command["OM_TYPE"] in LOCATION_LINKS
            assert f"Detach {command['display_name']}" in LOCATION_ARENA_PROCESSORS
        if command["verb"] in ("Classify", "Declassify"):
            assert command["OM_TYPE"] in LOCATION_CLASSIFICATIONS
    for om_type, (_, _, fields) in LOCATION_CLASSIFICATIONS.items():
        classify = commands[f"Classify Location as {om_type.replace('Location', ' Location')}"]
        bundle_attrs = spec["bundles"][classify["bundle"]]["own_attributes"]
        assert set(fields) <= set(classify["custom_attributes"]) | set(bundle_attrs), om_type


def test_the_properties_egeria_reads():
    from md_processing.md_processing_utils.properties_class_fields import (
        PROPERTIES_CLASS_FIELDS,
    )
    from md_processing.v2.location_arena import LOCATION_CLASSIFICATIONS
    for om_type, (_, _, fields) in LOCATION_CLASSIFICATIONS.items():
        assert set(fields.values()) <= set(PROPERTIES_CLASS_FIELDS[f"{om_type}Properties"][1]), om_type


@pytest.mark.asyncio
async def test_create_on_an_existing_location_updates_it(monkeypatch):
    fake = _fake(monkeypatch)
    element = {"elementHeader": {"guid": BUILDING, "type": {"typeName": "Location"}},
               "properties": {"qualifiedName": "Location::building-1", "displayName": "Building 1"}}

    async def by_guid(guid, *args, **kwargs):
        return element if guid == BUILDING else h.NO_ELEMENTS_FOUND
    fake._async_get_element_by_guid_ = by_guid
    fake._async_get_metadata_element_by_guid = by_guid
    [result] = await h.run_doc(fake, _doc("Create Location", Qualified_Name="Location::building-1",
                                          Display_Name="Building 1", Description="Now with a lift"))
    assert result["status"] == "success", result
    assert not [c for c in fake.calls if c["path"].endswith("location-arena/locations")]     # no second location
    [update] = fake.writes(f"locations/{BUILDING}/update")
    assert update["body"]["class"] == "UpdateElementRequestBody"
    assert update["body"]["properties"]["description"] == "Now with a lift"
