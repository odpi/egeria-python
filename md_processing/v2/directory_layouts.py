# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Dr.Egeria commands for directory layouts (LayoutStandardRule, DirectorySchemaType, PathSegmentAttribute).

A directory layout says which folders and files a folder is expected to hold. It is a DirectorySchemaType whose
PathSegmentAttributes form a tree, one segment per name in a path. A LayoutStandardRule shares a layout with the
folders it governs and says whether a breach is only counted (advisory) or also raised as a request for action
(enforced). Egeria's folder survey checks a folder against its layout and writes DirectoryStructureAnnotations
(conformance, or a proposed layout) and PathViolationAnnotations.

The commands, each on the pyegeria methods of the same name:

- **Create/Update Layout Standard Rule** (Governance Officer): governance_officer.create/update_layout_standard_rule.
  Only the properties the document gives are sent, so an update never overwrites a value with an empty default.
- **Create/Update Directory Schema Type** (Schema Maker): schema_maker.create/update_directory_schema_type. A
  ``Folder`` makes the layout private to that folder (Schema). A ``Layout Template``, in Egeria's template grammar
  (one path per line; see pyegeria.core.directory_layout), becomes the segment tree: each segment is created and
  linked at its position (1, 2, ... per parent, in the order of the lines). On an update the template only adds
  segments and updates changed ones; a segment the template does not name is reported, never deleted.
- **Create/Update Path Segment** (Schema Maker): schema_maker.create/update_path_segment, and set_segment_position
  when an update gives a new Position.
- **View Directory Layout**, **View Layout Conformance**, **View Path Violations** (Schema Maker): read only.

Every layout request asks first whether the platform has the layout types (pyegeria.core.egeria_layout_gate); on
one without them the command fails with words and nothing is sent. GUIDs are carried and printed exactly as Egeria
returns them, with or without a ``<TypeName>-`` prefix.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from loguru import logger

from pyegeria.core import directory_layout as dl
from pyegeria.core import egeria_layout_names as layout
from pyegeria.core._exceptions import PyegeriaException, PyegeriaInvalidParameterException
from md_processing.md_processing_utils.common_md_utils import (is_spec_default, set_gov_prop_body,
                                                               update_element_dictionary)
from md_processing.md_processing_utils.typed_properties import record_not_applied
from md_processing.v2.processors import AsyncBaseCommandProcessor

EMPTY = (None, "", [], {})

# Attribute names (the compact spec entries).
ENFORCEMENT_MODE = "Enforcement Mode"
FOLDER = "Folder"
LAYOUT_TEMPLATE = "Layout Template"
PARENT = "Parent"
POSITION = "Position"
SEGMENT_TYPE = "Segment Type"
NAME_PATTERN = "Name Pattern"
REQUIRED = "Required"
MULTIPLE = "Multiple"
ARTIFACT_ROLE = "Artifact Role"
DIRECTORY_SCHEMA_TYPE = "Directory Schema Type"
SURVEY_REPORT = "Layout Survey Report"


def value(attributes: Dict[str, Any], name: str) -> Any:
    return (attributes.get(name) or {}).get("value")


def guid_of(attributes: Dict[str, Any], name: str) -> Optional[str]:
    return (attributes.get(name) or {}).get("guid")


def supplied(attributes: Dict[str, Any], name: str) -> bool:
    """The document gave the attribute a value (a spec default the parser filled in is not given)."""
    entry = attributes.get(name)
    return isinstance(entry, dict) and not is_spec_default(attributes, name) and entry.get("value") not in EMPTY


def bool_value(attributes: Dict[str, Any], name: str) -> Optional[bool]:
    """A given true/false attribute as a bool, None when not given."""
    if not supplied(attributes, name):
        return None
    raw = value(attributes, name)
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text in ("true", "yes", "1"):
        return True
    if text in ("false", "no", "0"):
        return False
    raise ValueError(f"{name} must be true or false, not {raw!r}.")


def position_value(attributes: Dict[str, Any]) -> Optional[int]:
    """A given Position as an int, None when not given (its spec default, 0, means not given)."""
    if not supplied(attributes, POSITION):
        return None
    raw = value(attributes, POSITION)
    try:
        return int(str(raw).strip())
    except ValueError:
        raise ValueError(f"{POSITION} must be a whole number of 1 or more; {raw!r} isn't one.") from None


def report_not_applied(attributes: Dict[str, Any], names: List[str], why: str) -> None:
    for name in names:
        if supplied(attributes, name):
            record_not_applied(attributes, name, [f"not applied: {name}: {why}"])


# --- Layout Standard Rule -------------------------------------------------------------------------------------

#: The LayoutStandardRuleProperties keys Dr.Egeria's governance builder fills, and the attribute each comes from.
RULE_KEY_ATTRIBUTE = {
    "displayName": "Display Name", "description": "Description", "category": "Category",
    "identifier": "Identifier", "url": "URL", "authors": "Authors",
    "userDefinedContentStatus": "User Defined Content Status", "contentStatus": "Content Status",
    "versionIdentifier": "Version Identifier", "effectiveFrom": "Effective From", "effectiveTo": "Effective To",
    "additionalProperties": "Additional Properties", "extendedProperties": "Extended Properties",
    "supportLevel": "Support Level", "serviceLevels": "Service Levels", "legal": "Legal",
    "domainIdentifier": "Domain Identifier", "summary": "Summary", "scope": "Scope", "importance": "Importance",
    "implications": "Implications", "outcomes": "Outcomes", "results": "Results", "entitlements": "Entitlements",
    "obligations": "Obligations", "restrictions": "Restrictions", "usage": "Usage",
    "implementationDescription": "Implementation Description",
}


def rule_properties(qualified_name: Optional[str], attributes: Dict[str, Any]) -> dict:
    """LayoutStandardRuleProperties with only the properties the document gave.

    The shared governance builder fills defaults for attributes the document left out ([] for Authors and
    Outcomes, 0 for Domain Identifier, ...); on a merge update they would overwrite stored values, so they are
    dropped here. A key whose attribute is not known is kept only when it has a value.

    A property LayoutStandardRuleProperties does not read (Entitlements, Obligations, Restrictions, Support
    Level, ...) is never sent. Three layers stop it:
    1. In a Dr.Egeria document, a label the command does not have is warned about ("Unknown attribute label")
       and dropped by the parser (md_processing/v2/parsing.py:100-104), so it never reaches this function.
    2. A value that does reach this function is removed by set_gov_prop_body, which ends in
       complete_bundle_properties (md_processing/md_processing_utils/common_md_utils.py:950); that ends in
       drop_unread_keys (:628, :649-674), which pops every key the class does not read and, for a given value,
       records "not applied: <attribute>: <class> has no <key> property" on the attributes.
    3. A direct pyegeria caller whose body carries such a key is refused in words by checked_body's properties
       check (pyegeria/core/egeria_6_4_bodies.py:202, check_unread_keys :88-100) before anything is sent."""
    built = set_gov_prop_body(layout.LAYOUT_STANDARD_RULE, qualified_name, attributes)
    props = {"class": layout.LAYOUT_STANDARD_RULE_PROPERTIES, "typeName": layout.LAYOUT_STANDARD_RULE}
    if qualified_name:
        props["qualifiedName"] = qualified_name
    for key, val in built.items():
        if key in ("class", "typeName", "qualifiedName"):
            continue
        attribute = RULE_KEY_ATTRIBUTE.get(key)
        keep = supplied(attributes, attribute) if attribute else val not in EMPTY
        if keep and val is not None:
            props[key] = val
    if supplied(attributes, ENFORCEMENT_MODE):
        props[layout.ENFORCEMENT_MODE] = str(value(attributes, ENFORCEMENT_MODE)).strip()
    return props


class LayoutRuleProcessor(AsyncBaseCommandProcessor):
    """Create Layout Standard Rule / Update Layout Standard Rule."""

    async def fetch_element(self, guid: str, _max_timeout_retries: int = 2) -> Optional[Dict[str, Any]]:
        try:
            element = await self.client.governance_officer._async_get_governance_definition_by_guid(guid)
        except PyegeriaException:
            return None
        return element if isinstance(element, dict) else None

    def _check_target_type(self) -> None:
        if self.as_is_element and not dl.is_type(self.as_is_element, layout.LAYOUT_STANDARD_RULE):
            found = dl.element_type(self.as_is_element) or "element"
            raise ValueError(f"{self.command.verb} Layout Standard Rule: '{self.parsed_output.get('qualified_name')}'"
                             f" is a {found}, not a {layout.LAYOUT_STANDARD_RULE}. Nothing was sent to Egeria.")

    async def apply_changes(self) -> str:
        attributes = self.parsed_output["attributes"]
        qualified_name = self.parsed_output.get("qualified_name")
        display_name = value(attributes, "Display Name")
        go = self.client.governance_officer
        self._check_target_type()

        if self.command.verb == "Update":
            guid = self.parsed_output.get("guid")
            if not guid:
                return self.command.raw_block
            merge = value(attributes, "Merge Update")
            props = rule_properties(None, attributes)
            body = {"class": "UpdateElementRequestBody", "mergeUpdate": True if merge in EMPTY else bool(merge),
                    "properties": props}
            self.last_body = body
            await go._async_update_layout_standard_rule(guid, body=body)
            logger.success(f"Updated Layout Standard Rule '{display_name}' ({guid})")
        else:
            props = rule_properties(qualified_name, attributes)
            body = {"class": "NewElementRequestBody", "isOwnAnchor": True, "properties": props}
            self.last_body = body
            guid = self.extract_guid_or_raise(
                await go._async_create_layout_standard_rule(qualified_name, display_name, body=body),
                "Create Layout Standard Rule")
            self.parsed_output["guid"] = guid
            logger.success(f"Created Layout Standard Rule '{display_name}' with GUID {guid}")
        update_element_dictionary(qualified_name, {"guid": guid, "display_name": display_name})
        return await self.render_result_markdown(guid)


# --- Directory Schema Type and Path Segment --------------------------------------------------------------------

#: Schema Type Base attributes the layout methods have no argument for.
SCHEMA_TYPE_NOT_APPLIED = ["Category", "URL", "Usage", "Content Status", "Authors", "Initial Classifications",
                           "Effective From", "Effective To", "Anchor Scope IDs", "Is Deprecated", "Author",
                           "Encoding Standard", "Namespace"]
#: Schema Attribute Base attributes the layout methods have no argument for.
SEGMENT_NOT_APPLIED = ["Description", "Category", "Version Identifier", "URL", "Usage", "Content Status", "Authors",
                       "Initial Classifications", "Effective From", "Effective To", "Anchor Scope IDs",
                       "Element Position", "Min Cardinality", "Max Cardinality", "Allows Duplicate Values",
                       "Is Ordered Values", "Default Value Override"]


def _matching(segments: List[dict], seg: dict) -> Optional[dict]:
    return next((s for s in segments if s.get("segmentType") == seg["segmentType"]
                 and s.get("namePattern") == seg["namePattern"]), None)


class DirectoryLayoutProcessor(AsyncBaseCommandProcessor):
    """Create/Update Directory Schema Type (with an optional Layout Template) and Create/Update Path Segment."""

    def _om_type(self) -> str:
        return self.get_command_spec().get("OM_TYPE") or layout.DIRECTORY_SCHEMA_TYPE

    def check_parsed_attributes(self, attributes: Dict[str, Any]) -> List[str]:
        """Path Segment positions, checked right after parsing, before any request: a Create needs one, and a
        given one must be 1 or more (Egeria reads 0 as no position)."""
        if self._om_type() != layout.PATH_SEGMENT_ATTRIBUTE:
            return []
        try:
            position = position_value(attributes)
        except ValueError as error:
            return [str(error)]
        if position is None:
            if self.command.verb == "Create":
                return [f"Create Path Segment needs a {POSITION}: it is required, and counts from 1 (1 is the "
                        f"first segment of its parent). Nothing was sent to Egeria."]
            return []
        try:
            dl.check_position(position, f"{self.command.verb} Path Segment")
        except PyegeriaInvalidParameterException as error:
            return [error.additional_info.get("reason") or str(error)]
        return []

    async def fetch_element(self, guid: str, _max_timeout_retries: int = 2) -> Optional[Dict[str, Any]]:
        # The whole answer, not graph_query_depth=0: the search keywords the element already has are read from it.
        sm = self.client.schema_maker
        if self._om_type() == layout.PATH_SEGMENT_ATTRIBUTE:
            return await dl.async_retrieve(sm, layout.SCHEMA_ATTRIBUTE_RETRIEVE, schemaAttributeGUID=guid)
        return await dl.async_retrieve(sm, layout.SCHEMA_TYPE_RETRIEVE, schemaTypeGUID=guid)

    def _check_target_type(self) -> None:
        om_type = self._om_type()
        if self.as_is_element and not dl.is_type(self.as_is_element, om_type):
            found = dl.element_type(self.as_is_element) or "element"
            raise ValueError(f"{self.command.verb} {self.command.object_type}: "
                             f"'{self.parsed_output.get('qualified_name')}' is a {found}, not a {om_type}. "
                             f"Nothing was sent to Egeria.")

    async def apply_changes(self) -> str:
        self._check_target_type()
        if self._om_type() == layout.PATH_SEGMENT_ATTRIBUTE:
            return await self._apply_segment()
        return await self._apply_schema_type()

    # Directory Schema Type ------------------------------------------------------------------------------------

    async def _apply_schema_type(self) -> str:
        attributes = self.parsed_output["attributes"]
        qualified_name = self.parsed_output.get("qualified_name")
        display_name = value(attributes, "Display Name")
        sm = self.client.schema_maker
        args = {"description": value(attributes, "Description") if supplied(attributes, "Description") else None,
                "version_identifier": (value(attributes, "Version Identifier")
                                       if supplied(attributes, "Version Identifier") else None),
                "additional_properties": (value(attributes, "Additional Properties")
                                          if supplied(attributes, "Additional Properties") else None)}
        report_not_applied(attributes, SCHEMA_TYPE_NOT_APPLIED,
                           "a DirectorySchemaType command sends only the display name, description, version "
                           "identifier and additional properties")
        template = value(attributes, LAYOUT_TEMPLATE) if supplied(attributes, LAYOUT_TEMPLATE) else None
        segments = dl.template_to_segments(template, "template_to_segments") if template is not None else None

        if self.command.verb == "Update":
            guid = self.parsed_output.get("guid")
            if not guid:
                return self.command.raw_block
            if supplied(attributes, FOLDER):
                record_not_applied(attributes, FOLDER, [
                    f"not applied: {FOLDER}: an update doesn't move a layout to a folder; link it with Link Schema"])
            merge = value(attributes, "Merge Update")
            self.last_body = {"display_name": display_name, **args}
            await sm._async_update_directory_schema_type(guid, display_name=display_name,
                                                         merge_update=True if merge in EMPTY else bool(merge),
                                                         **args)
            logger.success(f"Updated Directory Schema Type '{display_name}' ({guid})")
            if segments is not None:
                await self._merge_segments(guid, qualified_name, segments)
        else:
            folder = guid_of(attributes, FOLDER)
            self.last_body = {"qualified_name": qualified_name, "display_name": display_name,
                              "folder_guid": folder, **args}
            guid = self.extract_guid_or_raise(
                await sm._async_create_directory_schema_type(qualified_name, display_name, folder_guid=folder,
                                                             **args),
                "Create Directory Schema Type")
            self.parsed_output["guid"] = guid
            logger.success(f"Created Directory Schema Type '{display_name}' with GUID {guid}")
            if segments:
                await self._create_segments(guid, True, qualified_name, "", segments, folder or guid)
        update_element_dictionary(qualified_name, {"guid": guid, "display_name": display_name})
        return await self.render_result_markdown(guid)

    async def _create_segments(self, parent_guid: str, parent_is_schema_type: bool, schema_type_qn: str, parent_path: str, segments: List[dict], anchor_guid: str,
                               positions: Optional[List[int]] = None) -> None:
        """Create each segment (and its children) and link it to its parent at its position: 1, 2, ... in the
        order given, unless `positions` gives them."""
        sm = self.client.schema_maker
        for i, seg in enumerate(segments):
            position = positions[i] if positions else i + 1
            path = dl.segment_path(parent_path, seg)
            seg_guid = await sm._async_create_path_segment(
                parent_guid, position, seg["segmentType"], seg["namePattern"],
                parent_is_schema_type=parent_is_schema_type,
                qualified_name=dl.segment_qualified_name(schema_type_qn, path), display_name=seg["namePattern"],
                required=seg.get("required"), multiple=seg.get("multiple"), artifact_role=seg.get("artifactRole"),
                anchor_guid=anchor_guid)
            self.add_related_result(f"Path Segment {path} (position {position})", seg_guid, message="Created")
            if seg.get("children"):
                await self._create_segments(seg_guid, False, schema_type_qn, path, seg["children"], anchor_guid)

    async def _merge_segments(self, schema_type_guid: str, schema_type_qn: str, wanted: List[dict]) -> None:
        """Add and update only: a segment the template names and the layout lacks is created; one whose flags or
        position differ is updated; one the layout has and the template does not name is reported, not
        deleted."""
        current = await self.client.schema_maker._async_get_directory_layout(schema_type_guid)
        await self._merge_level(schema_type_guid, True, schema_type_qn, "", wanted, current.get("segments") or [],
                                schema_type_guid)

    async def _merge_level(self, parent_guid: str, parent_is_schema_type: bool, schema_type_qn: str,
                           parent_path: str, wanted: List[dict], have: List[dict], anchor: str) -> None:
        sm = self.client.schema_maker
        for i, seg in enumerate(wanted):
            position = i + 1
            path = dl.segment_path(parent_path, seg)
            existing = _matching(have, seg)
            if existing is None:
                await self._create_segments(parent_guid, parent_is_schema_type, schema_type_qn, parent_path, [seg],
                                            anchor, positions=[position])
                continue
            seg_guid = existing.get("guid")
            changes = {}
            for key, arg in (("required", "required"), ("multiple", "multiple"), ("artifactRole", "artifact_role")):
                if seg.get(key) is not None and seg.get(key) != existing.get(key):
                    changes[arg] = seg[key]
            if changes:
                await sm._async_update_path_segment(seg_guid, **changes)
                self.add_related_result(f"Path Segment {path}", seg_guid,
                                        message=f"Updated {', '.join(sorted(changes))}")
            if existing.get("position") != position:
                await sm._async_set_segment_position(parent_guid, seg_guid, position,
                                                     parent_is_schema_type=parent_is_schema_type)
                self.add_related_result(f"Path Segment {path}", seg_guid,
                                        message=f"Moved from position {existing.get('position')} to {position}")
            if seg.get("segmentType") == "directory":
                await self._merge_level(seg_guid, False, schema_type_qn, path, seg.get("children") or [],
                                        existing.get("children") or [], anchor)
        for extra in have:
            if _matching(wanted, extra) is None:
                path = dl.segment_path(parent_path, extra)
                msg = (f"Path segment {path} is in the layout but not in the Layout Template; it was left in "
                       f"place (an update never deletes a segment).")
                self._add_warning(msg)
                self.add_related_result(f"Path Segment {path}", extra.get("guid"), status="warning",
                                        message="Not in the template; left in place")

    # Path Segment ---------------------------------------------------------------------------------------------

    async def _parent(self, attributes: Dict[str, Any]) -> tuple[str, bool]:
        """The Parent's GUID, and whether it is a DirectorySchemaType (else a PathSegmentAttribute)."""
        parent_guid = guid_of(attributes, PARENT)
        if not parent_guid:
            raise ValueError(f"{self.command.verb} Path Segment needs a {PARENT}: the DirectorySchemaType or the "
                             f"directory Path Segment it belongs to. Nothing was sent to Egeria.")
        element = await dl.async_retrieve(self.client.schema_maker, layout.ELEMENT_BY_GUID, graph_query_depth=0,
                                          elementGUID=parent_guid)
        if element is None:
            raise ValueError(f"{PARENT} '{value(attributes, PARENT)}' ({parent_guid}) was not found. "
                             f"Nothing was sent to Egeria.")
        if dl.is_type(element, layout.DIRECTORY_SCHEMA_TYPE):
            return parent_guid, True
        if dl.is_type(element, layout.PATH_SEGMENT_ATTRIBUTE):
            if dl.element_properties(element).get("segmentType") == "file":
                raise ValueError(f"{PARENT} '{value(attributes, PARENT)}' is a file segment; only a directory "
                                 f"segment can hold segments. Nothing was sent to Egeria.")
            return parent_guid, False
        raise ValueError(f"{PARENT} '{value(attributes, PARENT)}' is a {dl.element_type(element) or 'element'}, not "
                         f"a {layout.DIRECTORY_SCHEMA_TYPE} or a {layout.PATH_SEGMENT_ATTRIBUTE}. Nothing was sent "
                         f"to Egeria.")

    async def _apply_segment(self) -> str:
        attributes = self.parsed_output["attributes"]
        qualified_name = self.parsed_output.get("qualified_name")
        display_name = value(attributes, "Display Name")
        sm = self.client.schema_maker
        report_not_applied(attributes, SEGMENT_NOT_APPLIED,
                           "a Path Segment command sends only the display name, segment type, name pattern, "
                           "required, multiple, artifact role and additional properties")
        fields = {
            "segment_type": value(attributes, SEGMENT_TYPE) if supplied(attributes, SEGMENT_TYPE) else None,
            "name_pattern": value(attributes, NAME_PATTERN) if supplied(attributes, NAME_PATTERN) else None,
            "required": bool_value(attributes, REQUIRED),
            "multiple": bool_value(attributes, MULTIPLE),
            "artifact_role": value(attributes, ARTIFACT_ROLE) if supplied(attributes, ARTIFACT_ROLE) else None,
            "additional_properties": (value(attributes, "Additional Properties")
                                      if supplied(attributes, "Additional Properties") else None),
        }
        position = position_value(attributes)

        if self.command.verb == "Update":
            guid = self.parsed_output.get("guid")
            if not guid:
                return self.command.raw_block
            merge = value(attributes, "Merge Update")
            self.last_body = {"display_name": display_name, **fields}
            await sm._async_update_path_segment(guid, display_name=display_name,
                                                merge_update=True if merge in EMPTY else bool(merge), **fields)
            if position is not None:
                parent_guid, parent_is_schema_type = await self._parent(attributes)
                await sm._async_set_segment_position(parent_guid, guid, position,
                                                     parent_is_schema_type=parent_is_schema_type)
                self.add_related_result(f"Position {position}", guid, message="Set")
            logger.success(f"Updated Path Segment '{display_name}' ({guid})")
        else:
            if position is None:   # checked before any request (check_parsed_attributes); kept as a guard
                raise ValueError(f"Create Path Segment needs a {POSITION}: it is required, and counts from 1. "
                                 f"Nothing was sent to Egeria.")
            for name, key in ((SEGMENT_TYPE, "segment_type"), (NAME_PATTERN, "name_pattern")):
                if fields[key] is None:
                    raise ValueError(f"Create Path Segment needs a {name}. Nothing was sent to Egeria.")
            parent_guid, parent_is_schema_type = await self._parent(attributes)
            anchor = guid_of(attributes, "Anchor ID")
            self.last_body = {"parent_guid": parent_guid, "position": position, "qualified_name": qualified_name,
                              "display_name": display_name, "anchor_guid": anchor, **fields}
            guid = self.extract_guid_or_raise(
                await sm._async_create_path_segment(
                    parent_guid, position, fields["segment_type"], fields["name_pattern"],
                    parent_is_schema_type=parent_is_schema_type, qualified_name=qualified_name,
                    display_name=display_name, required=fields["required"], multiple=fields["multiple"],
                    artifact_role=fields["artifact_role"], anchor_guid=anchor,
                    additional_properties=fields["additional_properties"]),
                "Create Path Segment")
            self.parsed_output["guid"] = guid
            logger.success(f"Created Path Segment '{display_name}' with GUID {guid}")
        update_element_dictionary(qualified_name, {"guid": guid, "display_name": display_name})
        return await self.render_result_markdown(guid)


# --- Views ------------------------------------------------------------------------------------------------------

def layout_markdown(title: str, found: dict) -> str:
    """A layout dict (pyegeria.core.directory_layout) as markdown: the schema type, the rule, the binding, the
    template text and the dict itself."""
    out = [f"\n# {title}\n"]
    st = found.get("schemaType") or {}
    out.append("## Directory Schema Type\n")
    out.extend(f"- **{k}**: {v}" for k, v in st.items())
    rule = found.get("rule")
    out.append("\n## Layout Standard Rule\n")
    if rule is None:
        out.append("No LayoutStandardRule is ImplementedBy this layout.")
    else:
        out.extend(f"- **{k}**: {v}" for k, v in rule.items())
        if rule.get(layout.ENFORCEMENT_MODE) is None:
            out.append(f"- **{layout.ENFORCEMENT_MODE}**: unset (treated as enforced)")
    if "binding" in found:
        out.append("\n## Binding\n")
        out.extend(f"- via **{b.get('via')}**: {b.get('folderQualifiedName') or ''} ({b.get('folderGuid')})"
                   for b in found.get("binding") or [])
    out.append("\n## Layout Template\n")
    out.append("```text\n" + dl.segments_to_template(found.get("segments") or []) + "```")
    out.append("\n## Layout\n")
    out.append("```json\n" + json.dumps(found, indent=2) + "\n```\n")
    return "\n".join(out)


def _written_line(annotation: dict) -> str:
    """When the survey wrote the annotation and as whom, from the header's versions; says so when Egeria did not
    return them rather than leaving the line blank."""
    versions = (annotation.get("elementHeader") or {}).get("versions") or {}
    when, who = versions.get("createTime"), versions.get("createdBy")
    return (f"Written {when or '(no createTime returned)'} by {who or '(no createdBy returned)'}\n"
            if versions else "Written: Egeria returned no versions for this annotation\n")


def annotations_markdown(title: str, annotations: List[dict]) -> str:
    """Annotations as returned ({guid, typeName, properties, elementHeader}): when and by whom each was written,
    then its properties as given."""
    out = [f"\n# {title}\n"]
    if not annotations:
        out.append("None found.\n")
        return "\n".join(out)
    for a in annotations:
        out.append(f"## {a.get('typeName')} {a.get('guid')}\n")
        out.append(_written_line(a))
        out.append("```json\n" + json.dumps(a.get("properties") or {}, indent=2) + "\n```\n")
    return "\n".join(out)


class LayoutViewProcessor(AsyncBaseCommandProcessor):
    """View Directory Layout / View Layout Conformance / View Path Violations: read only, no target element."""

    def supports_target_element_lookup(self) -> bool:
        return False

    async def fetch_as_is(self) -> Optional[Dict[str, Any]]:
        return None

    def _folder_or_report(self, attributes: Dict[str, Any]) -> tuple[Optional[str], Optional[str]]:
        folder, report = guid_of(attributes, FOLDER), guid_of(attributes, SURVEY_REPORT)
        if not folder and not report:
            raise ValueError(f"{self.command.verb} {self.command.object_type} needs a {FOLDER} or a "
                             f"{SURVEY_REPORT}.")
        return folder, report

    async def apply_changes(self) -> str:
        attributes = self.parsed_output["attributes"]
        noun = self.command.object_type
        if noun == "Directory Layout":
            schema_type = value(attributes, DIRECTORY_SCHEMA_TYPE)
            folder = guid_of(attributes, FOLDER)
            if schema_type not in EMPTY:
                found = await self.client.schema_maker._async_get_directory_layout(str(schema_type).strip())
                return layout_markdown(f"Directory Layout {schema_type}", found)
            if folder:
                found = await self.client.schema_maker._async_get_folder_layout(folder)
                if found is None:
                    return (f"\n# Directory Layout of {value(attributes, FOLDER)}\n\nThe folder has no directory "
                            f"layout: no DirectorySchemaType through Schema, and no LayoutStandardRule through "
                            f"GovernedBy.\n")
                return layout_markdown(f"Directory Layout of {value(attributes, FOLDER)}", found)
            raise ValueError(f"View Directory Layout needs a {DIRECTORY_SCHEMA_TYPE} (GUID or qualified name) or a "
                             f"{FOLDER}.")
        folder, report = self._folder_or_report(attributes)
        dd = self.client.data_discovery
        if noun == "Layout Conformance":
            found = await dd._async_get_layout_conformance(folder, survey_report_guid=report)
            return annotations_markdown("Layout Conformance", found)
        if noun == "Path Violations":
            found = await dd._async_get_path_violations(folder, survey_report_guid=report)
            return annotations_markdown("Path Violations", found)
        raise ValueError(f"{self.command.verb} {noun} is not a layout view.")


def register_directory_layout_processors(reg) -> List[str]:
    """Register the directory layout commands; returns their names."""
    names = {
        "Create Layout Standard Rule": LayoutRuleProcessor, "Update Layout Standard Rule": LayoutRuleProcessor,
        "Create Directory Schema Type": DirectoryLayoutProcessor,
        "Update Directory Schema Type": DirectoryLayoutProcessor,
        "Create Path Segment": DirectoryLayoutProcessor, "Update Path Segment": DirectoryLayoutProcessor,
        "View Directory Layout": LayoutViewProcessor, "View Layout Conformance": LayoutViewProcessor,
        "View Path Violations": LayoutViewProcessor,
    }
    for name, cls in names.items():
        reg(name, cls)
    from md_processing.v2.layout_specifications import register_layout_specification_processors
    return list(names) + register_layout_specification_processors(reg)
