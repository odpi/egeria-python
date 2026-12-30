"""
Schema Maker Processor for Dr.Egeria v2.

Wraps `pyegeria/omvs/schema_maker.py`: SchemaType/SchemaAttribute element
lifecycle (create/update, plus create-from-template), the family's ~15
relationship link/detach pairs, and its three classification add/remove
pairs (PrimaryKey, TypeEmbeddedAttribute, CalculatedValue).
"""
from typing import Any, Dict, Optional

from loguru import logger

from md_processing.v2.processors import AsyncBaseCommandProcessor
from md_processing.md_processing_utils.md_processing_constants import (APPLY_CLASSIFICATION_VERBS, CREATION_LINK_VERBS,
                                                                       REMOVAL_LINK_VERBS, REMOVE_CLASSIFICATION_VERBS)
from md_processing.md_processing_utils.common_md_utils import (complete_bundle_properties, is_spec_default,
                                                               update_element_dictionary)
from md_processing.md_processing_utils.typed_properties import (type_declares_property, classification_map, entity_properties, long_value,
                                                                  parent_relationship_properties,
                                                                  record_not_applied, typed_properties)


def _v(attributes: dict, name: str, default=None):
    return attributes.get(name, {}).get("value", default)


def _guid(attributes: dict, name: str):
    return attributes.get(name, {}).get("guid")


#: Schema-attribute attributes that are properties of its link to the parent schema type / attribute in
#: Egeria 6 (AttributeForSchema, NestedSchemaAttribute; types archive ~8386/8436, written by
#: OpenMetadataRelationshipBuilder), not of the SchemaAttribute entity.
_LINK_PROPERTIES = {"Element Position": "position", "Min Cardinality": "minCardinality",
                    "Max Cardinality": "maxCardinality"}
_SCHEMA_LINKS = ("AttributeForSchema", "NestedSchemaAttribute")


def _schema_link_properties(attributes: dict, creating: bool) -> dict:
    """{key: int} for the link properties given; each reported "not applied" when there is no link to put it on
    (no Parent ID with an AttributeForSchema / NestedSchemaAttribute Parent Relationship Type Name, or an
    update, which doesn't change the link)."""
    values = {}
    for attribute, key in _LINK_PROPERTIES.items():
        value, notes = long_value(attributes, attribute)
        record_not_applied(attributes, attribute, notes)
        if value is not None:
            values[attribute] = (key, value)
    if not values:
        return {}
    rel_type = _v(attributes, "Parent Relationship Type Name")
    if creating and _guid(attributes, "Parent ID") and rel_type in _SCHEMA_LINKS:
        return {key: value for key, value in values.values()}
    reason = ("belongs on the link to the parent, which an update doesn't change" if not creating else
              "belongs on the link to the parent; give a Parent ID (Parent Relationship Type Name "
              "AttributeForSchema or NestedSchemaAttribute)")
    for attribute in values:
        if is_spec_default(attributes, attribute):
            # a spec default the document didn't give (Min/Max Cardinality default -1): nothing to report
            logger.debug(f"dropped default: {attribute}: {reason}")
        else:
            record_not_applied(attributes, attribute, [f"not applied: {attribute}: {reason}"])
    return {}


def _outer_body(attributes: dict, properties: dict, link_properties: dict | None = None) -> dict:
    """Build the NewElementRequestBody wrapper shared by Create Schema Type
    and Create Schema Attribute."""
    parent_props, notes = parent_relationship_properties(attributes)
    record_not_applied(attributes, "Parent Relationship Attributes", notes)
    if link_properties:
        rel_type = _v(attributes, "Parent Relationship Type Name")
        parent_props = {**(parent_props or {"class": f"{rel_type}Properties"}), **link_properties}
    classifications, notes = classification_map(_v(attributes, "Initial Classifications"), "Initial Classifications")
    record_not_applied(attributes, "Initial Classifications", notes)
    return {
        "class": "NewElementRequestBody",
        "anchorGUID": _guid(attributes, "Anchor ID"),
        "isOwnAnchor": _v(attributes, "Is Own Anchor", True),
        "anchorScopeGUIDs": attributes.get("Anchor Scope IDs", {}).get("guid_list"),
        "initialClassifications": classifications,
        "parentGUID": _guid(attributes, "Parent ID"),
        "parentRelationshipTypeName": _v(attributes, "Parent Relationship Type Name"),
        "parentRelationshipProperties": parent_props,
        "parentAtEnd1": _v(attributes, "Parent at End1", True),
        "properties": properties,
    }


# SchemaAttribute subtypes created through the schema-attributes endpoint with their own
# properties class (Egeria 6.3 report-spec formatters and dashboard layout).
_DISPLAY_ATTRIBUTE_TYPES = {"DisplayDataContainer", "DisplayDataField"}


class SchemaElementProcessor(AsyncBaseCommandProcessor):
    """Processor for Create/Update Schema Type and Create/Update Schema
    Attribute (both participate in the standard Create<->Update upsert
    transition, like every other element-lifecycle processor)."""

    async def apply_changes(self) -> str:
        attributes = self.parsed_output["attributes"]
        qualified_name = self.parsed_output.get("qualified_name") or self.derive_qualified_name(attributes)
        display_name = _v(attributes, "Display Name") or qualified_name
        om_type = self.get_command_spec().get("OM_TYPE")
        is_display = om_type in _DISPLAY_ATTRIBUTE_TYPES
        is_attribute = om_type == "SchemaAttribute" or is_display
        client = self.client.schema_maker

        if is_display:
            props_class = f"{om_type}Properties"
        else:
            props_class = "SchemaAttributeProperties" if is_attribute else "SchemaTypeProperties"
        props: Dict[str, Any] = {
            "class": props_class,
            "typeName": om_type,
            "qualifiedName": qualified_name,
            "displayName": display_name,
            "description": _v(attributes, "Description"),
            "category": _v(attributes, "Category"),
            "versionIdentifier": _v(attributes, "Version Identifier"),
            "url": _v(attributes, "URL"),
            "usage": _v(attributes, "Usage"),
            # contentStatus comes from complete_bundle_properties (element_status_properties): a written Status
            # or Content Status, not the parser's default for Content Status overriding a written Status.
            "authors": _v(attributes, "Authors"),
            "additionalProperties": _v(attributes, "Additional Properties"),
            "effectiveFrom": _v(attributes, "Effective From"),
            "effectiveTo": _v(attributes, "Effective To"),
        }
        if is_attribute:
            # SchemaAttributeProperties' key is orderedValues (odpi/egeria origin/main 0b7ee0fb); position and
            # the cardinalities are properties of the link to the parent (AttributeForSchemaProperties /
            # NestedSchemaAttributeProperties), not of the attribute entity: see _schema_link_properties.
            props.update({
                "allowsDuplicateValues": _v(attributes, "Allows Duplicate Values"),
                "orderedValues": _v(attributes, "Is Ordered Values"),
            })
            # defaultValueOverride is sent only when this Egeria's type system declares it for the target type
            # (it didn't in 757a5df0, where sending it failed the whole create with OMRS-REPOSITORY-400-028; main
            # c61bad65 declares it, OpenMetadataTypesArchive.java:1095). Otherwise it is reported as not applied.
            if _v(attributes, "Default Value Override") not in (None, ""):
                declared = await type_declares_property(self.client, om_type, "defaultValueOverride")
                if declared:
                    props["defaultValueOverride"] = _v(attributes, "Default Value Override")
                elif declared is None:
                    record_not_applied(attributes, "Default Value Override", [
                        f"not applied: Default Value Override: couldn't read {om_type}'s type definition to check it"])
                else:
                    record_not_applied(attributes, "Default Value Override",
                                       ["not applied: Default Value Override: not in this Egeria's type system"])
            if is_display:
                # Egeria 6.3 placement attributes (odpi/egeria#9432): a leaf placement is a
                # DisplayDataField, a sheet or nested sheet a DisplayDataContainer.
                props.update({
                    "placementKind": _v(attributes, "Placement Kind"),
                    "span": _v(attributes, "Span"),
                    "presentationStyle": _v(attributes, "Presentation Style"),
                    "markdownContent": _v(attributes, "Markdown Content"),
                })
                if om_type == "DisplayDataContainer":
                    props["renderer"] = _v(attributes, "Renderer")
                else:
                    props["inputField"] = _v(attributes, "Input Field")
        else:
            # SchemaTypeProperties (odpi/egeria origin/main 0b7ee0fb) has encodingStandard, namespacePath and
            # authors (a list) -- no "namespace", "author" or "isDeprecated": those keys were sent and silently
            # ignored (round-trip probe: Namespace / Author / Is Deprecated DROPPED, Egeria-side in shape only).
            props["encodingStandard"] = _v(attributes, "Encoding Standard")
            if _v(attributes, "Namespace") not in (None, ""):
                props["namespacePath"] = _v(attributes, "Namespace")
            author = _v(attributes, "Author")
            if author not in (None, "", []) and not props.get("authors"):
                props["authors"] = author if isinstance(author, list) else [author]
            if _v(attributes, "Is Deprecated") not in (None, ""):
                if is_spec_default(attributes, "Is Deprecated"):
                    logger.debug("dropped default: Is Deprecated: SchemaTypeProperties has no isDeprecated property")
                else:
                    record_not_applied(attributes, "Is Deprecated", [
                        "not applied: Is Deprecated: SchemaTypeProperties has no isDeprecated property"])
        complete_bundle_properties(props, attributes)

        if self.as_is_element:
            guid = self.as_is_element["elementHeader"]["guid"]
            if is_attribute:
                _schema_link_properties(attributes, creating=False)
            update_body = {
                "class": "UpdateElementRequestBody",
                "properties": self.filter_update_properties(props, _v(attributes, "Merge Update", True)),
                "mergeUpdate": _v(attributes, "Merge Update", True),
            }
            if is_attribute:
                await client._async_update_schema_attribute(guid, update_body)
            else:
                await client._async_update_schema_type(guid, update_body)
            verb_word = "Updated"
        else:
            create_body = _outer_body(attributes, props,
                                      _schema_link_properties(attributes, creating=True) if is_attribute else None)
            if is_attribute:
                guid = await client._async_create_schema_attribute(create_body)
            else:
                guid = await client._async_create_schema_type(create_body)
            guid = self.extract_guid_or_raise(guid, f"Create {om_type}")
            verb_word = "Created"

        self.parsed_output["guid"] = guid
        update_element_dictionary(qualified_name, {"guid": guid, "display_name": display_name})
        logger.success(f"{verb_word} {om_type} '{display_name}' with GUID {guid}")
        return await self.render_result_markdown(guid)


class SchemaTemplateProcessor(AsyncBaseCommandProcessor):
    """Processor for Create Schema Type/Attribute From Template -- pure
    create-from-template, no update path (matches Asset Maker's own
    template-based commands)."""

    def supports_target_element_lookup(self) -> bool:
        return False

    async def fetch_as_is(self) -> Optional[Dict[str, Any]]:
        return None

    async def apply_changes(self) -> str:
        attributes = self.parsed_output.get("attributes", {})
        om_type = self.get_command_spec().get("OM_TYPE")
        client = self.client.schema_maker

        # EntityProperties is polymorphic (TemplateRequestBody.java:30): typed by the command's type
        replacement, notes = entity_properties(om_type, _v(attributes, "Template Properties"), "Template Properties")
        for note in notes:
            self._add_warning(note)
        body = {
            "class": "TemplateRequestBody",
            "templateGUID": _guid(attributes, "Template GUID") or _v(attributes, "Template GUID"),
            "placeholderPropertyValues": _v(attributes, "Placeholder Property Values") or {},
            "replacementProperties": replacement,
        }
        if om_type == "SchemaAttribute":
            guid = await client._async_create_schema_attribute_from_template(body)
        else:
            guid = await client._async_create_schema_type_from_template(body)
        guid = self.extract_guid_or_raise(guid, f"Create {om_type} From Template")

        self.parsed_output["guid"] = guid
        logger.success(f"Created {om_type} from template with GUID {guid}")
        return await self.render_result_markdown(guid)


# ---------------------------------------------------------------- relationships

# command noun -> (link method name, detach method name, end1 attr, end2 attr)
_LINK_SPECS = {
    "NestedSchemaAttribute": ("_async_link_nested_schema_attribute", "_async_detach_nested_schema_attribute",
                               "Schema Attribute GUID", "Nested Schema Attribute GUID"),
    "AttributeForSchema": ("_async_link_attribute_for_schema", "_async_detach_attribute_for_schema",
                            "Schema Type GUID", "Schema Attribute GUID"),
    "ForeignKey": ("_async_link_foreign_key", "_async_detach_foreign_key",
                   "Primary Key Column GUID", "Foreign Key Column GUID"),
    "LinkedExternalSchemaType": ("_async_link_external_schema_type", "_async_detach_external_schema_type",
                                 "Schema Element GUID", "External Schema Type GUID"),
    "MapFromElementType": ("_async_link_map_from_schema_type", "_async_detach_map_from_schema_type",
                           "Schema Element GUID", "Schema Type GUID"),
    "MapToElementType": ("_async_link_map_to_schema_type", "_async_detach_map_to_schema_type",
                         "Schema Element GUID", "Schema Type GUID"),
    "GraphEdgeLink": ("_async_link_graph_edge", "_async_detach_graph_edge",
                      "Graph Edge GUID", "Graph Vertex GUID"),
    "DerivedSchemaTypeQueryTarget": ("_async_link_query_target", "_async_detach_query_target",
                                     "Schema Element GUID", "Query Target Schema Element GUID"),
    "Schema": ("_async_link_schema", "_async_detach_schema",
               "Schema Element GUID", "Schema Type GUID"),
    "RelationalDBSchema": ("_async_link_relational_db_schema", "_async_detach_relational_db_schema",
                           "Database Schema Type List GUID", "Relational DB Schema Type GUID"),
    "APIOperations": ("_async_link_api_operations", "_async_detach_api_operations",
                      "API Schema Type GUID", "API Operation GUID"),
    "APIHeader": ("_async_link_api_header", "_async_detach_api_header",
                 "API Operation GUID", "Schema Type GUID"),
    "APIRequest": ("_async_link_api_request", "_async_detach_api_request",
                  "API Operation GUID", "Schema Type GUID"),
    "APIResponse": ("_async_link_api_response", "_async_detach_api_response",
                    "API Operation GUID", "Schema Type GUID"),
    "SchemaTypeOption": ("_async_link_schema_type_option", "_async_detach_schema_type_option",
                        "Schema Element GUID", "Schema Type GUID"),
}


class SchemaLinkProcessor(AsyncBaseCommandProcessor):
    """Processor for every Link/Detach relationship command in the Schema
    Maker family. Dispatches on OM_TYPE to the matching schema_maker.py
    link_/detach_ method pair."""

    def supports_target_element_lookup(self) -> bool:
        return False

    async def fetch_as_is(self) -> Optional[Dict[str, Any]]:
        return None

    async def apply_changes(self) -> str:
        attributes = self.parsed_output.get("attributes", {})
        om_type = self.get_command_spec().get("OM_TYPE")
        spec = _LINK_SPECS.get(om_type)
        if not spec:
            raise ValueError(f"SchemaLinkProcessor: unrecognized relationship OM_TYPE {om_type!r}")
        link_method, detach_method, attr1, attr2 = spec

        end1 = _guid(attributes, attr1)
        end2 = _guid(attributes, attr2)
        is_link = self.command.verb in ("Link", "Attach", "Add")

        if is_link:
            props: Dict[str, Any] = {}
            label = _v(attributes, "Link Label")
            desc = _v(attributes, "Link Description")
            if label is not None:
                props["label"] = label
            if desc is not None:
                props["description"] = desc
            # `properties` needs the relationship's own class (a 400 without one), and only the keys that
            # class reads (strictPropertyValidation, 298e4ec1): most schema relationships read neither
            # label nor description, and those are reported as not applied instead of sent.
            typed: Dict[str, Any] = {}
            for key, attribute in (("label", "Link Label"), ("description", "Link Description")):
                if key in props:  # typed per attribute, so each note lands on the attribute it is about
                    one, one_notes = typed_properties("relationship", om_type, {key: props[key]}, attribute)
                    record_not_applied(attributes, attribute, one_notes)
                    typed.update(one or {})
            typed = typed or None
            if typed is not None and len(typed) == 1:  # only "class": nothing this relationship reads
                typed = None
            body = {"class": "NewRelationshipRequestBody", "properties": typed} if typed else None
            await getattr(self.client.schema_maker, link_method)(end1, end2, body)
            verb_word = "Linked"
        else:
            await getattr(self.client.schema_maker, detach_method)(end1, end2, None)
            verb_word = "Detached"

        self.add_related_result(f"{om_type} ({attr1} -> {attr2})", guid=end1)
        logger.success(f"{verb_word} {om_type} between {end1} and {end2}")
        return await self.display_only()


# ---------------------------------------------------------------- classifications

# command noun -> (add method, remove method, target attr, extra props: {json_key: attr_name})
_CLASSIFICATION_SPECS = {
    "PrimaryKey": ("_async_add_primary_key_classification", "_async_remove_primary_key_classification",
                   "Relational Column GUID",
                   # PrimaryKeyProperties has displayName, not name (0534/0581).
                   {"displayName": "Primary Key Name", "keyPattern": "Primary Key Pattern"}),
    "TypeEmbeddedAttribute": ("_async_add_type_embedded_attribute", "_async_remove_type_embedded_attribute",
                              "Schema Attribute GUID",
                              {"dataType": "Embedded Data Type", "defaultValue": "Embedded Default Value",
                               "fixedValue": "Embedded Fixed Value"}),
    "CalculatedValue": ("_async_add_calculated_value", "_async_remove_calculated_value",
                        "Schema Attribute GUID",
                        {"formula": "Formula", "formulaType": "Formula Type"}),
}


class SchemaClassificationProcessor(AsyncBaseCommandProcessor):
    """Processor for Add/Remove (and their synonyms: Link, Attach, Detach, Unlink) PrimaryKey, TypeEmbeddedAttribute, and
    CalculatedValue classifications on a schema attribute/column."""

    def supports_target_element_lookup(self) -> bool:
        return False

    async def fetch_as_is(self) -> Optional[Dict[str, Any]]:
        return None

    async def apply_changes(self) -> str:
        attributes = self.parsed_output.get("attributes", {})
        om_type = self.get_command_spec().get("OM_TYPE")
        spec = _CLASSIFICATION_SPECS.get(om_type)
        if not spec:
            raise ValueError(f"SchemaClassificationProcessor: unrecognized classification OM_TYPE {om_type!r}")
        add_method, remove_method, target_attr, prop_map = spec
        target_guid = _guid(attributes, target_attr)
        verb = self.command.verb
        is_add = verb in CREATION_LINK_VERBS | APPLY_CLASSIFICATION_VERBS
        if not is_add and verb not in REMOVAL_LINK_VERBS | REMOVE_CLASSIFICATION_VERBS:
            raise ValueError(f"{verb} {self.command.object_type}: use Add or Remove. Nothing was sent to Egeria")

        if is_add:
            props = {"class": f"{om_type}Properties"}
            for json_key, attr_name in prop_map.items():
                val = _v(attributes, attr_name)
                if val is not None:
                    props[json_key] = val
            body = {"class": "NewClassificationRequestBody", "properties": props}
            await getattr(self.client.schema_maker, add_method)(target_guid, body)
            verb_word = "Added"
        else:
            await getattr(self.client.schema_maker, remove_method)(target_guid, None)
            verb_word = "Removed"

        self.add_related_result(f"{om_type} classification", guid=target_guid)
        logger.success(f"{verb_word} {om_type} classification on {target_guid}")
        return await self.display_only()
