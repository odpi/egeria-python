# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Publish a translated layout (pyegeria.layout.specification) as an Egeria folder layout specification (model 0583).

:func:`async_publish_specification` walks the :class:`~pyegeria.layout.specification.Translation` through the Data
Designer view service, in this order: the specification; each path segment (anchored to the specification and
declared by PathGrammar); the data fields, their data classes and the content data structures; the tokens; the folder
rules (allowed, required, unchecked); the extended bases; and the LayoutStandardRule's DataFolderLayoutDefinition when
a rule is given. Every name and URL path is in pyegeria.core.egeria_layout_names.

**Running it again finds and updates what is there; it never makes a second copy.**

  * An element is found by its qualifiedName, and only by that. One found with another type stops the publish:
    nothing is created beside it. A lookup that fails for another reason (several elements with the name, a failed
    request) stops it too.
  * An element found with the properties it should have is left alone; one whose properties differ is updated with
    those properties, so a second run that changes nothing changes nothing in Egeria. The update merges, unless a
    property the publisher sets is stored and no longer wanted (a data class going from a pattern to a value list):
    then it replaces the element's properties, which clears it.
  * A link that is there with the same properties is left alone. One with other properties is detached and attached
    again. A link of one of the specification's own kinds (a folder rule, a token, a content structure, a member
    field) that the translation no longer has is detached. Elements the translation no longer has are not deleted;
    the path segments among them are listed in ``PublishResult.stale``. A data field that no segment uses any more is
    left with no token link, so Egeria's survey, which follows those links, no longer reads it.

**Zones.** With ``zones`` given (a list, an empty one included), every element the publisher *creates* (the
specification, segments, data fields, data classes and data structures) is created with a ZoneMembership
classification holding exactly that list; an empty list is sent as an empty list, meaning "no zones". Without
``zones`` (None, the default) no ZoneMembership is sent. **An element that is already there is not re-zoned**: a
re-run neither adds, changes nor removes its zones, and how many such elements there were is in
``PublishResult.not_rezoned``.

The qualified names are ``DataFolderLayoutSpecification::<profile id>::<version>``, the specification's name with
``::<segment path>`` for each segment, and ``<type>::<profile id>::<version>::<key>`` for the data fields, data classes
and data structures. Every one carries the profile version in ``versionIdentifier``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

from loguru import logger

from pyegeria.core import egeria_layout_names as names
from pyegeria.core.directory_layout import (async_guid_by_qualified_name, async_related, async_retrieve,
                                              element_guid, element_properties, element_type, is_type)
from pyegeria.core.egeria_6_4_bodies import e64_url, refuse
from pyegeria.core.egeria_layout_gate import async_require_specification_types
from pyegeria.layout.specification import FIRST_POSITION, TOP, Translation, specification_qualified_name

METHOD = "publish_specification"
#: Properties Egeria returns that the publisher does not set, ignored when comparing.
_NOT_COMPARED = {"class", "typeName", "effectiveFrom", "effectiveTo", "extendedProperties"}
#: The element properties the publisher sets, per kind of element (see _Publisher.element).
_SPECIFICATION_MANAGED = frozenset({names.DISPLAY_NAME, names.DESCRIPTION, names.APPLIES_TO,
                                    names.ADDITIONAL_PROPERTIES})
_SEGMENT_MANAGED = frozenset({names.DISPLAY_NAME, names.SEGMENT_TYPE, names.NAME_PATTERN, names.ARTIFACT_ROLE,
                              names.CATEGORY, names.TOKEN_SEPARATOR, names.KEY_SEPARATOR})
_FIELD_MANAGED = frozenset({names.DISPLAY_NAME, names.IS_NULLABLE})
_CLASS_MANAGED = frozenset({names.DISPLAY_NAME, names.DATA_PATTERNS, names.VALUE_LIST})
_STRUCTURE_MANAGED = frozenset({names.DISPLAY_NAME})
_RULE_TYPES = {"allowed": names.ALLOWED_PATH_SEGMENT, "required": names.REQUIRED_PATH_SEGMENT,
               "unchecked": names.UNCHECKED_PATH_SEGMENT}


@dataclass
class PublishResult:
    """What a publish did. Counts are of elements and links; ``stale`` lists the qualified names of path segments the
    specification had and the translation no longer has (not deleted)."""

    specification_guid: str = ""
    qualified_name: str = ""
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    linked: int = 0
    relinked: int = 0
    kept: int = 0
    detached: int = 0
    guids: dict = field(default_factory=dict)          # qualifiedName -> GUID
    stale: list = field(default_factory=list)
    #: With zones given: elements found already there, whose zones were left as they are (not re-zoned).
    not_rezoned: int = 0


#: The relationship properties the publisher sets. One stored that the translation no longer sets is a difference.
_LINK_PROPERTIES = {names.LABEL, names.MULTIPLE, names.WHEN_ABSENT, names.WHEN_PRESENT, names.FOR_EACH_TOKENS,
                    names.CATEGORY, names.TOKEN_NAME, names.POSITION, names.TOKEN_KEY, names.OPTIONAL,
                    names.WHEN_TOKEN_NAME, names.WHEN_VALUES, names.REQUIRED_WHEN_TOKEN_NAME,
                    names.REQUIRED_WHEN_VALUES, names.RECORD_VALUE}


def _same(wanted: Mapping, stored: Mapping, also: set = frozenset()) -> bool:
    """The stored properties have every wanted value; `also` are keys that must be unset when not wanted."""
    keys = (set(wanted) | (set(stored) & set(also))) - _NOT_COMPARED
    return all(_norm(wanted.get(k)) == _norm(stored.get(k)) for k in keys)


def _norm(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
    if isinstance(value, Mapping):
        return {k: _norm(v) for k, v in value.items() if v is not None}
    return value


class _Publisher:
    def __init__(self, client: Any, translation: Translation, rule_guid: Optional[str],
                 bases: Mapping[str, str], zones: Optional[list[str]] = None):
        self.client, self.t, self.rule_guid, self.bases = client, translation, rule_guid, dict(bases)
        self.zones = None if zones is None else [str(z) for z in zones]
        self.result = PublishResult(qualified_name=translation.qualified_name)

    # --- requests ----------------------------------------------------------------------------------------------
    def url(self, path: str, **parts: str) -> str:
        return e64_url(self.client.platform_url, self.client.view_server, path, **parts)

    async def post(self, path: str, body: Optional[dict], **parts: str) -> Any:
        response = await self.client._async_make_request("POST", self.url(path, **parts), body)
        try:
            return response.json()
        except Exception:  # noqa: BLE001 -- an attach may answer with no body
            return None

    async def find(self, qualified_name: str, type_name: str) -> Optional[dict]:
        """The element with this qualifiedName, or None. Several with the name, another type, or an answer that
        can't be read, stops."""
        guid = await async_guid_by_qualified_name(self.client, qualified_name, METHOD)
        if guid is None:
            return None
        element = await async_retrieve(self.client, names.ELEMENT_BY_GUID, graph_query_depth=0, elementGUID=guid)
        if element is None:
            refuse(METHOD, f"{METHOD}: {qualified_name} names {guid}, which could not be read; nothing was created.")
        if not is_type(element, type_name):
            refuse(METHOD, f"{METHOD}: {qualified_name} is the name of a {element_type(element) or 'element'} "
                           f"({guid}), not a {type_name}. Nothing was created beside it.")
        return element

    async def element(self, qualified_name: str, type_name: str, properties_class: str, create_path: str,
                      update_path: str, update_part: str, properties: dict, managed: frozenset = frozenset(),
                      **anchor: Any) -> str:
        """Find, else create; update when the stored properties differ. `managed` are the properties the publisher
        sets on this kind of element: one stored that the translation no longer sets is a difference, and it is
        cleared by a replacing (not merging) update."""
        wanted = {"class": properties_class, "typeName": type_name, names.QUALIFIED_NAME: qualified_name,
                  names.VERSION_IDENTIFIER: self.t.version, **{k: v for k, v in properties.items() if v is not None}}
        found = await self.find(qualified_name, type_name)
        if found is None:
            body = {"class": "NewElementRequestBody", "properties": wanted, **anchor}
            if self.zones is not None:          # Egeria's Map<String, ClassificationProperties>: the flat shape
                body["initialClassifications"] = {names.ZONE_MEMBERSHIP: {
                    "class": names.ZONE_MEMBERSHIP_PROPERTIES, "zoneMembership": list(self.zones)}}
            answer = await self.post(create_path, body)
            guid = answer.get("guid") if isinstance(answer, dict) else None
            if not guid:
                refuse(METHOD, f"{METHOD}: Egeria did not return the GUID of the new {type_name} {qualified_name}.")
            self.result.created += 1
        else:
            guid = element_guid(found)
            stored = element_properties(found)
            if self.zones is not None:
                self.result.not_rezoned += 1
            if _same(wanted, stored, managed):
                self.result.unchanged += 1
            else:
                dropped = any(stored.get(k) is not None and k not in wanted for k in managed)
                body = {"class": "UpdateElementRequestBody", "mergeUpdate": not dropped, "properties": wanted}
                await self.post(update_path, body, **{update_part: guid})
                self.result.updated += 1
        self.result.guids[qualified_name] = guid
        return guid

    async def links(self, from_guid: str, relationship: str, path: str, from_part: str, to_part: str,
                    wanted: dict[str, Optional[dict]], properties_class: Optional[str], prune: bool) -> None:
        """Make the `relationship` links from `from_guid` exactly `wanted` (target GUID -> properties)."""
        existing: dict = {}
        for element in await async_related(self.client, from_guid, relationship, start_at_end=1):
            related = element.get("relatedBy") or {}
            existing.setdefault(element_guid(element), related.get("relationshipProperties") or {})
        for target, props in wanted.items():
            parts = {from_part: from_guid, to_part: target}
            body = None
            if properties_class is not None:
                body = {"class": "NewRelationshipRequestBody",
                        "properties": {"class": properties_class, **{k: v for k, v in (props or {}).items()
                                                                    if v is not None}}}
            if target in existing:
                if _same({k: v for k, v in (props or {}).items() if v is not None}, existing[target],
                         _LINK_PROPERTIES):
                    self.result.kept += 1
                    continue
                await self.post(path, {"class": "DeleteRelationshipRequestBody"}, verb="detach", **parts)
                self.result.relinked += 1
            else:
                self.result.linked += 1
            await self.post(path, body, verb="attach", **parts)
        if prune:
            for target in set(existing) - set(wanted):
                await self.post(path, {"class": "DeleteRelationshipRequestBody"}, verb="detach",
                                **{from_part: from_guid, to_part: target})
                self.result.detached += 1

    # --- the walk ------------------------------------------------------------------------------------------------
    def qn(self, type_name: str, key: str) -> str:
        return f"{type_name}::{self.t.profile_id}::{self.t.version}::{key}"

    async def run(self) -> PublishResult:
        t = self.t
        spec = await self.element(t.qualified_name, names.DATA_FOLDER_LAYOUT_SPECIFICATION,
                                  names.DATA_FOLDER_LAYOUT_SPECIFICATION_PROPERTIES, names.SPECIFICATIONS,
                                  names.SPECIFICATION_UPDATE, "specificationGUID",
                                  {names.DISPLAY_NAME: f"{t.profile_id} {t.version}",
                                   names.DESCRIPTION: t.description(),
                                   names.APPLIES_TO: t.applies_to,
                                   names.ADDITIONAL_PROPERTIES: t.additional_properties()},
                                  _SPECIFICATION_MANAGED, isOwnAnchor=True)
        self.result.specification_guid = spec
        segments = {}
        for seg in t.segments:
            props = {k: v for k, v in seg.items() if k != "key"}
            props[names.DISPLAY_NAME] = seg["key"]
            segments[seg["key"]] = await self.element(
                t.segment_qualified_name(seg["key"]), names.PATH_SEGMENT_SPECIFICATION,
                names.PATH_SEGMENT_SPECIFICATION_PROPERTIES, names.SEGMENTS, names.SEGMENT_UPDATE, "segmentGUID", props,
                _SEGMENT_MANAGED, anchorGUID=spec, parentGUID=spec, parentRelationshipTypeName=names.PATH_GRAMMAR,
                parentAtEnd1=True)
        fields = {}
        for f in t.fields:
            fields[f["key"]] = await self.element(
                self.qn(names.DATA_FIELD, f["key"]), names.DATA_FIELD, names.DATA_FIELD_PROPERTIES, names.DATA_FIELDS,
                names.DATA_FIELD_UPDATE, "dataFieldGUID",
                {names.DISPLAY_NAME: f[names.DISPLAY_NAME], names.IS_NULLABLE: f.get(names.IS_NULLABLE)},
                _FIELD_MANAGED, anchorGUID=spec, isOwnAnchor=False)
            data_class = None
            if f.get("regex") is not None or f.get("values") is not None:
                data_class = await self.element(
                    self.qn(names.DATA_CLASS, f["key"]), names.DATA_CLASS, names.DATA_CLASS_PROPERTIES,
                    names.DATA_CLASSES, names.DATA_CLASS_UPDATE, "dataClassGUID",
                    {names.DISPLAY_NAME: f[names.DISPLAY_NAME],
                     names.DATA_PATTERNS: [f["regex"]] if f.get("regex") is not None else None,
                     names.VALUE_LIST: list(f["values"]) if f.get("values") is not None else None},
                    _CLASS_MANAGED, anchorGUID=spec, isOwnAnchor=False)
            # also when the field has no class now: a class it had before is detached
            await self.links(fields[f["key"]], names.DATA_VALUE_DEFINITION, names.DATA_CLASS_DEFINITION_LINK,
                             "dataDefinitionGUID", "dataClassGUID", {data_class: {}} if data_class else {},
                             names.DATA_VALUE_DEFINITION_PROPERTIES, prune=True)
        structures = {}
        for c in t.content:
            structure = await self.element(
                self.qn(names.DATA_STRUCTURE, c["segment"]), names.DATA_STRUCTURE, names.DATA_STRUCTURE_PROPERTIES,
                names.DATA_STRUCTURES, names.DATA_STRUCTURE_UPDATE, "dataStructureGUID",
                {names.DISPLAY_NAME: f"{c['segment']} content"}, _STRUCTURE_MANAGED, anchorGUID=spec,
                isOwnAnchor=False)
            await self.links(structure, names.MEMBER_DATA_FIELD, names.MEMBER_DATA_FIELD_LINK, "dataStructureGUID",
                             "dataFieldGUID", {fields[k]: {names.POSITION: i}
                                                          for i, k in enumerate(c["fields"], FIRST_POSITION)},
                             names.MEMBER_DATA_FIELD_PROPERTIES, prune=True)
            structures[c["segment"]] = structure
        for key, guid in segments.items():
            tokens = [tk for tk in t.tokens if tk["segment"] == key]
            wanted = {fields[tk["field"]]: {k: v for k, v in tk.items() if k not in ("segment", "field")}
                      for tk in tokens}
            if len(wanted) != len(tokens):
                refuse(METHOD, f"{METHOD}: segment {key} links one data field twice; nothing more was published.")
            await self.links(guid, names.PATH_SEGMENT_TOKEN, names.PATH_SEGMENT_TOKEN_LINK, "segmentGUID",
                             "dataFieldGUID", wanted, names.PATH_SEGMENT_TOKEN_PROPERTIES, prune=True)
            content = {structures[c["segment"]]: {names.LABEL: c[names.LABEL]} for c in t.content
                       if c["segment"] == key}
            await self.links(guid, names.PATH_SEGMENT_CONTENT, names.PATH_SEGMENT_CONTENT_LINK, "segmentGUID",
                             "dataStructureGUID", content, names.PATH_SEGMENT_CONTENT_PROPERTIES, prune=True)
        folders = {TOP: spec, **{k: g for k, g in segments.items() if k.endswith("/")}}
        for folder_key, folder_guid in folders.items():
            for kind, relationship in _RULE_TYPES.items():
                wanted = {}
                for rule in [r for r in t.rules if r["folder"] == folder_key and r["kind"] == kind]:
                    props = {k: v for k, v in rule.items() if k not in ("kind", "folder", "segment")}
                    if segments[rule["segment"]] in wanted:
                        refuse(METHOD, f"{METHOD}: folder {folder_key} has two {relationship} rules for "
                                       f"{rule['segment']}; nothing more was published.")
                    wanted[segments[rule["segment"]]] = props
                await self.links(folder_guid, relationship, names.FOLDER_RULE_PATHS[relationship], "folderGUID",
                                 "segmentGUID", wanted, names.PROPERTIES_CLASS_BY_RULE[relationship], prune=True)
        if t.extends:
            missing = [b for b in t.extends if b not in self.bases]
            if missing:
                refuse(METHOD, f"{METHOD}: {t.profile_id} extends {', '.join(missing)}: give the published base "
                               f"specification's GUID for each (bases=...). The rest was published.")
            await self.links(spec, names.DATA_FOLDER_LAYOUT_EXTENSION, names.EXTENSION_LINK, "extensionGUID",
                             "baseGUID", {self.bases[b]: {} for b in t.extends},
                             names.DATA_FOLDER_LAYOUT_EXTENSION_PROPERTIES, prune=True)
        if self.rule_guid is not None:
            await self.links(self.rule_guid, names.DATA_FOLDER_LAYOUT_DEFINITION, names.LAYOUT_DEFINITION_LINK,
                             "ruleGUID", "specificationGUID", {spec: {}},
                             names.DATA_FOLDER_LAYOUT_DEFINITION_PROPERTIES,
                             prune=False)
        wanted_names = set(self.result.guids)
        for element in await async_related(self.client, spec, names.PATH_GRAMMAR, start_at_end=1):
            name = element_properties(element).get(names.QUALIFIED_NAME)
            if name and name not in wanted_names:
                self.result.stale.append(name)
        logger.info(f"Published {t.qualified_name}: {self.result.created} created, {self.result.updated} updated, "
                    f"{self.result.unchanged} unchanged; {self.result.linked} linked, {self.result.relinked} "
                    f"relinked, {self.result.kept} kept, {self.result.detached} detached.")
        return self.result


async def async_publish_specification(client: Any, translation: Translation, *, rule_guid: Optional[str] = None,
                                      bases: Optional[Mapping[str, str]] = None,
                                      zones: Optional[list[str]] = None) -> PublishResult:
    """Publish `translation` as a folder layout specification (see the module docstring).

    `client` is a pyegeria client with a bearer token (EgeriaTech, or any ServerClient). `rule_guid` is a
    LayoutStandardRule to bind it to (DataFolderLayoutDefinition); folders are then governed through that rule as
    before (GovernedBy). `bases` maps each profile id in ``translation.extends`` to its published specification's GUID.
    `zones`, when given (an empty list included), is the ZoneMembership of every element this run creates; None sends
    none. Elements already there are not re-zoned (counted in ``PublishResult.not_rezoned``).

    Refused locally, with nothing sent, on a platform without the specification model and for a translation with
    nothing to check (``translation.publishable`` is False).
    """
    await async_require_specification_types(client, METHOD)
    if not translation.publishable:
        refuse(METHOD, f"{METHOD}: {translation.profile_id} {translation.version} has nothing Egeria can check, and "
                       f"an empty specification would score 100%. Nothing was sent to Egeria.")
    return await _Publisher(client, translation, rule_guid, bases or {}, zones).run()


def publish_specification(client: Any, translation: Translation, *, rule_guid: Optional[str] = None,
                          bases: Optional[Mapping[str, str]] = None,
                          zones: Optional[list[str]] = None) -> PublishResult:
    """Publish `translation` as a folder layout specification. See `async_publish_specification`."""
    from pyegeria.core.async_runner import run_sync
    return run_sync(async_publish_specification(client, translation, rule_guid=rule_guid, bases=bases, zones=zones))


__all__ = ["PublishResult", "async_publish_specification", "publish_specification", "specification_qualified_name"]
