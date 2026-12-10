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


# --- Create Location's classification options (Fixed / Cyber / Secure Location groups) ---------------------------

FIXED = {"Fixed_Location_Coordinates": "51.5, -0.1", "Fixed_Location_Map_Projection": "WGS84",
         "Fixed_Location_Postal_Address": "1 High St", "Fixed_Location_Time_Zone": "Europe/London"}


def _existing_building(fake, header_extra=None):
    element = {"elementHeader": {"guid": BUILDING, "type": {"typeName": "Location"}, **(header_extra or {})},
               "properties": {"qualifiedName": "Location::building-1", "displayName": "Building 1"}}

    async def by_guid(guid, *args, **kwargs):
        return element if guid == BUILDING else h.NO_ELEMENTS_FOUND
    fake._async_get_element_by_guid_ = by_guid
    fake._async_get_metadata_element_by_guid = by_guid


def _classifications(fake, guid):
    return {c["path"].rsplit("/", 1)[-1]: c["body"] for c in fake.writes(f"locations/{guid}/")
            if c["path"].endswith(("fixed-location", "cyber-location", "secure-location"))}


@pytest.mark.asyncio
async def test_create_location_with_a_filled_group_classifies_it(monkeypatch):
    fake = _fake(monkeypatch)
    [result] = await h.run_doc(fake, _doc("Create Location", Display_Name="Building 2",
                                          Qualified_Name="Location::building-2", **FIXED))
    assert result["status"] == "success", result
    [create] = [c for c in _posts(fake, "location-arena/locations") if c["path"].endswith("/locations")]
    assert not {"coordinates", "mapProjection", "postalAddress", "timeZone"} & set(create["body"]["properties"])
    sent = _classifications(fake, h.NEW_GUID)
    assert set(sent) == {"fixed-location"}
    assert sent["fixed-location"]["class"] == "NewClassificationRequestBody"
    assert sent["fixed-location"]["properties"] == {
        "class": "FixedLocationProperties", "coordinates": "51.5, -0.1", "mapProjection": "WGS84",
        "postalAddress": "1 High St", "timeZone": "Europe/London"}
    # the create goes first, then the classification of the new location
    paths = [c["path"] for c in fake.calls if c["method"] == "POST"]
    assert paths.index(create["path"]) < paths.index(f"location-arena/locations/{h.NEW_GUID}/fixed-location")


@pytest.mark.asyncio
async def test_all_three_groups(monkeypatch):
    fake = _fake(monkeypatch)
    [result] = await h.run_doc(fake, _doc(
        "Create Location", Display_Name="Data centre", Qualified_Name="Location::dc-1",
        Description="The data centre", Fixed_Location_Time_Zone="UTC",
        Cyber_Location_Network_Address="10.0.0.12",
        Secure_Location_Description="Badge access", Secure_Location_Level="restricted"))
    assert result["status"] == "success", result
    sent = _classifications(fake, h.NEW_GUID)
    assert sent["fixed-location"]["properties"] == {"class": "FixedLocationProperties", "timeZone": "UTC"}
    assert sent["cyber-location"]["properties"] == {"class": "CyberLocationProperties", "networkAddress": "10.0.0.12"}
    assert sent["secure-location"]["properties"] == {"class": "SecureLocationProperties",
                                                     "description": "Badge access", "level": "restricted"}
    # the location's own Description stays the location's; the secure description is the classification's
    [create] = [c for c in _posts(fake, "location-arena/locations") if c["path"].endswith("/locations")]
    assert create["body"]["properties"]["description"] == "The data centre"
    assert "description" not in sent["fixed-location"]["properties"]


@pytest.mark.asyncio
async def test_blank_groups_send_nothing_and_remove_nothing(monkeypatch):
    fake = _fake(monkeypatch)
    [result] = await h.run_doc(fake, _doc("Create Location", Display_Name="Building 2",
                                          Qualified_Name="Location::building-2", Description="Plain"))
    assert result["status"] == "success", result
    assert not [c for c in fake.calls if "-location" in c["path"]]     # no classify, no declassify


@pytest.mark.asyncio
async def test_a_rerun_sets_the_classification_again_and_a_blank_value_keeps_its_value(monkeypatch):
    fake = _fake(monkeypatch)
    _existing_building(fake, {"otherClassifications": [{
        "classificationName": "FixedLocation",
        "classificationProperties": {"coordinates": "51.5, -0.1", "mapProjection": "WGS84",
                                     "postalAddress": "1 High St", "timeZone": "Europe/London"}}]})
    [result] = await h.run_doc(fake, _doc("Create Location", Qualified_Name="Location::building-1",
                                          Display_Name="Building 1", Fixed_Location_Postal_Address="2 High St"))
    assert result["status"] == "success", result
    assert fake.writes(f"locations/{BUILDING}/update")                 # updated, not created again
    assert not [c for c in fake.calls if c["path"].endswith("location-arena/locations")]
    sent = _classifications(fake, BUILDING)
    assert set(sent) == {"fixed-location"}                             # the blank Cyber/Secure groups: nothing
    assert sent["fixed-location"]["properties"] == {
        "class": "FixedLocationProperties", "coordinates": "51.5, -0.1", "mapProjection": "WGS84",
        "postalAddress": "2 High St", "timeZone": "Europe/London"}


@pytest.mark.asyncio
async def test_update_location_applies_the_groups(monkeypatch):
    fake = _fake(monkeypatch)
    _existing_building(fake)
    [result] = await h.run_doc(fake, _doc("Update Location", Qualified_Name="Location::building-1",
                                          Display_Name="Building 1", Cyber_Location_Network_Address="building-1.example.com"))
    assert result["status"] == "success", result
    sent = _classifications(fake, BUILDING)
    assert sent == {"cyber-location": sent["cyber-location"]}
    assert sent["cyber-location"]["properties"] == {"class": "CyberLocationProperties",
                                                    "networkAddress": "building-1.example.com"}


@pytest.mark.asyncio
async def test_a_failed_classification_is_said_plainly(monkeypatch):
    fake = _fake(monkeypatch)
    fake._respond = lambda method, path, body: (RuntimeError("refused") if path.endswith("secure-location")
                                                else None)
    [result] = await h.run_doc(fake, _doc("Create Location", Display_Name="Vault", Qualified_Name="Location::vault",
                                          Secure_Location_Level="high"))
    assert result["status"] != "success", result
    words = json.dumps(result)
    assert "setting its SecureLocation classification failed" in words and "Run the command again" in words


@pytest.mark.asyncio
async def test_validate_sends_nothing(monkeypatch):
    fake = _fake(monkeypatch)
    [result] = await h.run_doc(fake, _doc("Create Location", Display_Name="Building 2",
                                          Qualified_Name="Location::building-2", **FIXED), directive="validate")
    assert not [c for c in fake.calls if c["method"] == "POST" and "location-arena" in c["path"]]


def test_the_classification_groups_and_the_spec_agree():
    from md_processing.md_processing_utils.properties_class_fields import (
        PROPERTIES_CLASS_FIELDS,
    )
    from md_processing.v2.location_arena import (
        CREATE_LOCATION_CLASSIFICATION_GROUPS,
        LOCATION_CLASSIFICATIONS,
    )
    spec = json.loads(SPEC_FILE.read_text(encoding="utf-8"))
    create = spec["commands"]["Create Location"]
    grouped = [a for group in CREATE_LOCATION_CLASSIFICATION_GROUPS.values() for a in group]
    assert set(grouped) == set(create["custom_attributes"])
    for attribute in grouped:
        assert spec["attribute_definitions"][attribute]["level"] == "Advanced", attribute
    for om_type, group in CREATE_LOCATION_CLASSIFICATION_GROUPS.items():
        # the same properties the Classify command sets
        assert set(group.values()) == set(LOCATION_CLASSIFICATIONS[om_type][2].values()), om_type
        assert set(group.values()) <= set(PROPERTIES_CLASS_FIELDS[f"{om_type}Properties"][1]), om_type


def test_the_location_report_specs_have_an_action():
    """View Report refuses a report spec without an action ("does not have an action")."""
    from pyegeria.omvs.location_arena import LocationArena
    from pyegeria.view.base_report_formats import get_report_registry
    registry = get_report_registry()
    for label in ("Location-DrE-Basic", "Location-DrE-Advanced"):
        action = registry[label].action
        assert action is not None and action.function == "LocationArena.find_locations", label
        assert callable(getattr(LocationArena, action.function.split(".", 1)[1]))
