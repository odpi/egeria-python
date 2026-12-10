# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Dr.Egeria commands for the Location Arena view service (pyegeria/omvs/location_arena.py).

- **Create Location** upserts: run again when the location already exists (found by GUID, Qualified Name or name),
  it updates the location. Update Location is the same command's update. Its advanced Fixed Location, Cyber
  Location and Secure Location values classify the location after the create or update: a group with a value
  sets that classification (on a re-run too), merged with the classification's current properties so a blank
  value keeps its value; a blank group sends nothing and removes nothing. Declassify removes a classification.
- **Delete Location** is a soft delete only (Egeria keeps the history; nothing is purged). Nested locations and
  the elements linked to the location are not deleted.
- **Link / Detach Nested Location, Adjacent Location and Known Location.** A link that already exists between the
  same two elements is reused, not duplicated: the location arena has no relationship update, so a re-run leaves
  its Label and Description as they are. Adjacent Location is symmetric, so an existing link either way round
  counts.
- **Classify / Declassify Location as Fixed, Cyber or Secure Location** set or remove the classification with its
  properties.

Relationship ends, as Egeria's types define them (OpenMetadataTypesArchive1_2): NestedLocation has the grouping
(parent) location at end 1 and the nested location at end 2; KnownLocation has the element at end 1 and the
location at end 2; AdjacentLocation has a location at each end.
"""
from __future__ import annotations

from typing import Any

from loguru import logger

from md_processing.md_processing_utils.common_md_utils import (
    set_create_body,
    set_delete_rel_request_body,
    set_delete_request_body,
    set_element_prop_body,
    set_rel_request_body_for_type,
    set_update_body,
    update_element_dictionary,
)
from md_processing.v2.multilink import async_link_or_update
from md_processing.v2.processors import AsyncBaseCommandProcessor
from pyegeria.core.relationship_multiplicity import async_find_matching_relationship
from pyegeria.core.utils import body_slimmer

EMPTY = (None, "", [], {})
LINK_VERBS = {"Link", "Attach", "Add"}


def _value(attributes: dict[str, Any], name: str) -> Any:
    return (attributes.get(name) or {}).get("value")


def _guid(attributes: dict[str, Any], name: str) -> str | None:
    return (attributes.get(name) or {}).get("guid")


def _required_guids(command: str, attributes: dict[str, Any], *names: str) -> list[str]:
    """The GUIDs of the named reference attributes; refused, naming each one that did not resolve."""
    found = [_guid(attributes, n) for n in names]
    missing = [n for n, g in zip(names, found) if not g]
    if missing:
        raise ValueError(f"{command} needs {' and '.join(missing)}: a qualified name, display name or GUID that "
                         f"resolves to an element in Egeria.")
    return found  # type: ignore[return-value]


def _audit_fields(attributes: dict[str, Any]) -> dict[str, Any]:
    return body_slimmer({
        "externalSourceGUID": _guid(attributes, "External Source GUID"),
        "externalSourceName": _value(attributes, "External Source Name"),
        "effectiveTime": _value(attributes, "Effective Time"),
        "forLineage": _value(attributes, "For Lineage") or False,
        "forDuplicateProcessing": _value(attributes, "For Duplicate Processing") or False,
    })


class LocationProcessor(AsyncBaseCommandProcessor):
    """Create Location / Update Location."""

    async def apply_changes(self) -> str:
        attributes = self.parsed_output["attributes"]
        qualified_name = self.parsed_output.get("qualified_name") or self.derive_qualified_name(attributes)
        display_name = _value(attributes, "Display Name") or qualified_name
        merge_update = _value(attributes, "Merge Update")
        merge_update = True if merge_update in EMPTY else bool(merge_update)
        props = set_element_prop_body("Location", qualified_name, attributes)

        if self.as_is_element:
            guid = self.as_is_element["elementHeader"]["guid"]
            body = set_update_body("Location", attributes)
            body["properties"] = self.filter_update_properties(props, merge_update)
            body["mergeUpdate"] = merge_update
            self.last_body = body
            await self.client._async_update_location(guid, body_slimmer(body))
            verb_word = "Updated"
        else:
            body = set_create_body("Location", attributes)
            body["properties"] = props
            self.last_body = body
            raw_guid = await self.client._async_create_location(body_slimmer(body))
            guid = self.extract_guid_or_raise(raw_guid, "Create Location")
            verb_word = "Created"

        self.parsed_output["guid"] = guid
        update_element_dictionary(qualified_name, {"guid": guid, "display_name": display_name})
        logger.success(f"{verb_word} Location '{display_name}' with GUID {guid}")
        await self._apply_classification_groups(guid, display_name, verb_word, attributes)
        return await self.render_result_markdown(guid)

    async def _apply_classification_groups(self, guid: str, display_name: str, verb_word: str,
                                           attributes: dict[str, Any]) -> None:
        """Set each Fixed/Cyber/Secure Location classification whose group of values has one filled in.

        Egeria replaces a classification's properties when it is set again (no merge), so the values given are
        laid over the classification's current properties: a blank value keeps its value."""
        for om_type, group in CREATE_LOCATION_CLASSIFICATION_GROUPS.items():
            given = {key: _value(attributes, attribute) for attribute, key in group.items()}
            given = {key: value for key, value in given.items() if value not in EMPTY}
            if not given:
                continue  # a blank group sends nothing and removes nothing
            current = _current_classification_properties(self.as_is_element, om_type)
            properties = {"class": f"{om_type}Properties",
                          **{key: current[key] for key in group.values() if current.get(key) not in EMPTY},
                          **given}
            body = {"class": "NewClassificationRequestBody", "properties": properties, **_audit_fields(attributes)}
            set_method = LOCATION_CLASSIFICATIONS[om_type][0]
            try:
                await getattr(self.client, set_method)(guid, body)
            except Exception as e:  # noqa: BLE001 -- said plainly; the location itself is already written
                raise ValueError(f"{verb_word} Location '{display_name}' ({guid}), but setting its {om_type} "
                                 f"classification failed: {e}. Run the command again to retry.") from e
            logger.success(f"Location '{display_name}' ({guid}) classified as {om_type}")


def _current_classification_properties(element: dict[str, Any] | None, om_type: str) -> dict[str, Any]:
    """The properties of the element's `om_type` classification, wherever its header holds it (a named slot,
    otherClassifications or a classifications list); empty when the element does not have it."""
    def walk(node: Any) -> dict[str, Any] | None:
        if isinstance(node, dict):
            if node.get("classificationName") == om_type:
                return node.get("classificationProperties") or {}
            for child in node.values():
                found = walk(child)
                if found is not None:
                    return found
        elif isinstance(node, list):
            for child in node:
                found = walk(child)
                if found is not None:
                    return found
        return None
    header = (element or {}).get("elementHeader") or {}
    return walk(header) or {}


class _NoTargetProcessor(AsyncBaseCommandProcessor):
    """A command that acts on elements named by its attributes, with no target element of its own to look up or
    upsert (otherwise the base class would rewrite its verb)."""

    def supports_target_element_lookup(self) -> bool:
        return False

    async def fetch_as_is(self) -> dict[str, Any] | None:
        return None


class LocationDeleteProcessor(_NoTargetProcessor):
    """Delete Location: a soft delete, never cascaded."""

    async def apply_changes(self) -> str:
        attributes = self.parsed_output["attributes"]
        [location] = _required_guids("Delete Location", attributes, "Location")
        self.parsed_output["guid"] = location
        body = set_delete_request_body("Location", attributes)
        self.last_body = body
        await self.client._async_delete_location(location, body_slimmer(body), cascade=False)
        logger.success(f"Deleted Location {location}")
        return f"\n\n## Delete Location\n\nDeleted location {location} (soft delete).\n"


#: Link command OM_TYPE -> (end attributes in the relationship's end order, link method, detach method, symmetric)
LOCATION_LINKS = {
    "NestedLocation": (("Parent Location", "Nested Location"),
                       "_async_link_nested_location", "_async_detach_nested_location", False),
    "AdjacentLocation": (("Location", "Adjacent Location"),
                         "_async_link_peer_locations", "_async_detach_peer_locations", True),
    "KnownLocation": (("Located Element", "Location"),
                      "_async_link_known_location", "_async_detach_known_location", False),
}


class LocationLinkProcessor(_NoTargetProcessor):
    """Link / Detach Nested Location, Adjacent Location and Known Location."""

    async def apply_changes(self) -> str:
        verb = self.command.verb
        attributes = self.parsed_output["attributes"]
        om_type = self.get_command_spec().get("OM_TYPE")
        ends, link_method, detach_method, symmetric = LOCATION_LINKS[om_type]
        what = f"{verb} {self.canonical_object_type or self.command.object_type}"
        end1, end2 = _required_guids(what, attributes, *ends)

        if verb in LINK_VERBS:
            body = body_slimmer(set_rel_request_body_for_type(om_type, attributes))
            self.last_body = body
            rel_guid = None
            if symmetric:   # a link the other way round is the same adjacency
                try:
                    rel_guid = await async_find_matching_relationship(self.client, om_type, end2, end1, {})
                except Exception as e:  # noqa: BLE001 -- a failed lookup must not block the link itself
                    logger.warning(f"Could not look up an existing {om_type} from {end2} to {end1}: {e}")
            if not rel_guid:
                rel_guid, _ = await async_link_or_update(
                    self.client, om_type, end1, end2, {},
                    create=lambda: getattr(self.client, link_method)(end1, end2, body))
            self.parsed_output["guid"] = rel_guid if isinstance(rel_guid, str) else None
            logger.success(f"{what}: {end1} -> {end2} ({rel_guid})")
            return f"\n\n## {what}\n\nLinked {end1} to {end2} with {om_type} {rel_guid or ''}.\n"

        body = body_slimmer(set_delete_rel_request_body(om_type, attributes))
        self.last_body = body
        await getattr(self.client, detach_method)(end1, end2, body)
        logger.success(f"{what}: {end1} -/- {end2}")
        return f"\n\n## {what}\n\nRemoved {om_type} between {end1} and {end2}.\n"


#: Classify command OM_TYPE -> (set method, clear method, {Dr.Egeria attribute: property})
LOCATION_CLASSIFICATIONS = {
    "FixedLocation": ("_async_set_location_as_fixed_location", "_async_clear_location_as_fixed_location",
                      {"Coordinates": "coordinates", "Map Projection": "mapProjection",
                       "Postal Address": "postalAddress", "Location Time Zone": "timeZone"}),
    "CyberLocation": ("_async_set_location_as_cyber_location", "_async_clear_location_as_cyber_location",
                      {"Location Network Address": "networkAddress"}),
    "SecureLocation": ("_async_set_location_as_secure_location", "_async_clear_location_as_secure_location",
                       {"Description": "description", "Security Level": "level"}),
}


#: Create Location's advanced classification groups: OM_TYPE -> {Dr.Egeria attribute: property}
CREATE_LOCATION_CLASSIFICATION_GROUPS = {
    "FixedLocation": {"Fixed Location Coordinates": "coordinates", "Fixed Location Map Projection": "mapProjection",
                      "Fixed Location Postal Address": "postalAddress", "Fixed Location Time Zone": "timeZone"},
    "CyberLocation": {"Cyber Location Network Address": "networkAddress"},
    "SecureLocation": {"Secure Location Description": "description", "Secure Location Level": "level"},
}


class LocationClassifyProcessor(_NoTargetProcessor):
    """Classify / Declassify Location as Fixed, Cyber or Secure Location."""

    async def apply_changes(self) -> str:
        verb = self.command.verb
        attributes = self.parsed_output["attributes"]
        om_type = self.get_command_spec().get("OM_TYPE")
        set_method, clear_method, fields = LOCATION_CLASSIFICATIONS[om_type]
        what = f"{verb} Location as {self.canonical_object_type or self.command.object_type}"
        [location] = _required_guids(what, attributes, "Location")
        self.parsed_output["guid"] = location

        if verb == "Declassify":
            body = {"class": "DeleteClassificationRequestBody", **_audit_fields(attributes)}
            self.last_body = body
            await getattr(self.client, clear_method)(location, body)
            logger.success(f"{what}: {location}")
            return f"\n\n## {what}\n\nRemoved {om_type} from location {location}.\n"

        properties = {"class": f"{om_type}Properties"}
        for attribute, key in fields.items():
            given = _value(attributes, attribute)
            if given not in EMPTY:
                properties[key] = given
        body = {"class": "NewClassificationRequestBody", "properties": properties, **_audit_fields(attributes)}
        self.last_body = body
        await getattr(self.client, set_method)(location, body)
        logger.success(f"{what}: {location}")
        return f"\n\n## {what}\n\nApplied {om_type} to location {location}.\n"


LOCATION_ARENA_PROCESSORS = {
    "Create Location": LocationProcessor,
    "Update Location": LocationProcessor,
    "Delete Location": LocationDeleteProcessor,
    **{f"{verb} {noun}": LocationLinkProcessor
       for noun in ("Nested Location", "Adjacent Location", "Known Location")
       for verb in ("Link", "Detach")},
    **{f"{verb} Location as {noun}": LocationClassifyProcessor
       for noun in ("Fixed Location", "Cyber Location", "Secure Location")
       for verb in ("Classify", "Declassify")},
}
