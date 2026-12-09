"""
Governance Officer Processors for Dr.Egeria v2.
"""
from typing import Dict, Any, Optional

from loguru import logger
import json

from pyegeria.core.utils import is_guid_reference
from pyegeria import EgeriaTech, PyegeriaException
from md_processing.v2.processors import AsyncBaseCommandProcessor
from md_processing.v2.multilink import async_link_or_update, update_body
from md_processing.md_processing_utils.md_processing_constants import get_command_spec
from md_processing.md_processing_utils.common_md_utils import (
    set_gov_prop_body, set_create_body, set_update_body, 
    update_element_dictionary, set_delete_request_body,
    set_delete_rel_request_body,
    set_peer_gov_def_request_body, set_rel_prop_body, set_rel_properties,
    ALL_GOVERNANCE_DEFINITIONS
)
from pyegeria.core.utils import body_slimmer

class GovernanceProcessor(AsyncBaseCommandProcessor):
    """
    Processor for Governance Definitions.
    """

    @staticmethod
    def _is_security_group_type_name(type_name: str) -> bool:
        normalized = "".join(ch for ch in (type_name or "") if ch.isalnum()).lower()
        return normalized == "securitygroup"

    @staticmethod
    def _prune_security_group_properties(properties: Dict[str, Any], egeria_type_name: str) -> Dict[str, Any]:
        if not GovernanceProcessor._is_security_group_type_name(egeria_type_name):
            return properties
        # SecurityGroup is modeled with a narrower property set on some server versions.
        for field in ("domainIdentifier", "summary", "scope", "importance", "implications", "outcomes", "results", "usage"):
            properties.pop(field, None)
        return properties

    @staticmethod
    def _strip_keys_recursive(
        payload: Any,
        disallowed_keys: set[str],
        *,
        preserve_under: Optional[set[str]] = None,
        context_label: str = "payload",
    ) -> Any:
        preserve_under = preserve_under or set()
        dropped: list[str] = []

        def _walk(node: Any, path: tuple[str, ...], in_preserved_branch: bool) -> Any:
            if isinstance(node, dict):
                cleaned: Dict[str, Any] = {}
                for key, value in node.items():
                    key_str = str(key)
                    current_path = ".".join((*path, key_str))
                    next_preserved = in_preserved_branch or (key_str in preserve_under)
                    if not in_preserved_branch and key_str in disallowed_keys:
                        dropped.append(current_path)
                        continue
                    cleaned[key] = _walk(value, (*path, key_str), next_preserved)
                return cleaned
            if isinstance(node, list):
                return [_walk(v, (*path, "[]"), in_preserved_branch) for v in node]
            return node

        cleaned_payload = _walk(payload, tuple(), False)
        if dropped:
            unique_dropped = sorted(set(dropped))
            logger.warning(
                f"Dropped unsupported keys while sanitizing {context_label}: {', '.join(unique_dropped)}"
            )
        return cleaned_payload

    @staticmethod
    def _is_security_group_property_rejection(exc: Exception) -> bool:
        msg = str(exc)
        msg_lower = msg.lower()
        return (
            "securitygroup" in msg_lower
            and "domainidentifier" in msg_lower
            and ("unsupported property named newproperties" in msg_lower or "not supported for this type" in msg_lower)
        )

    @staticmethod
    def _requires_base_governance_definition_properties(exc: Exception) -> bool:
        msg = str(exc).lower()
        return (
            "omag-common-400-029" in msg
            and "creategovernancedefinition" in msg
            and "governancedefinitionproperties" in msg
        )

    @staticmethod
    def _fields_dropped_by_base_fallback(create_props: Dict[str, Any], fallback_props: Dict[str, Any]) -> list[str]:
        """The set (non-empty) properties the base GovernanceDefinitionProperties retry would not send.
        A field the fallback moves into additionalProperties (SecurityGroup's distinguishedName) is kept."""
        carried = fallback_props.get("additionalProperties") or {}
        return sorted(
            k for k, v in create_props.items()
            if k not in fallback_props and k not in carried and k != "class" and v not in (None, "", [], {})
        )

    @staticmethod
    def _to_base_governance_definition_properties(properties: Dict[str, Any], object_type: str) -> Dict[str, Any]:
        source = dict(properties)
        fallback: Dict[str, Any] = {
            "class": "GovernanceDefinitionProperties",
            "typeName": source.get("typeName"),
        }

        # Keep only cross-type governance definition keys in base-class fallback payloads.
        for key in (
            "qualifiedName",
            "displayName",
            "description",
            "category",
            "identifier",
            "contentStatus",
            "userDefinedContentStatus",
            "versionIdentifier",
            "effectiveFrom",
            "effectiveTo",
            "additionalProperties",
            "extendedProperties",
        ):
            if key in source:
                fallback[key] = source.get(key)

        # SecurityGroup server-compat fallback: carry distinguishedName via additionalProperties only.
        if GovernanceProcessor._is_security_group_type_name(object_type) or GovernanceProcessor._is_security_group_type_name(
            str(source.get("typeName"))
        ):
            distinguished_name = source.get("distinguishedName")
            if distinguished_name:
                additional = fallback.get("additionalProperties")
                if not isinstance(additional, dict):
                    additional = {}
                additional.setdefault("distinguishedName", distinguished_name)
                fallback["additionalProperties"] = additional

        return fallback

    async def fetch_element(self, guid: str) -> Optional[Dict[str, Any]]:
        try:
            return await self.client._async_get_governance_definition_by_guid(guid)
        except PyegeriaException:
            return None

    async def apply_changes(self) -> str:
        verb = self.command.verb
        object_type = getattr(self, 'canonical_object_type', self.command.object_type)
        object_aliases = {
            "governance_drivers": "Governance Drivers",
            "governance_policies": "Governance Policies",
            "governance_controls": "Governance Controls",
        }
        object_type = object_aliases.get(object_type, object_type)
        attributes = self.parsed_output["attributes"]
        qualified_name = self.parsed_output["qualified_name"]
        display_name = attributes.get('Display Name', {}).get('value', qualified_name)

        spec = self.get_command_spec()
        om_type = spec.get("OM_TYPE")
        
        # 1. Properties
        prop_body = set_gov_prop_body(om_type or object_type, qualified_name, attributes)
        prop_body = self._prune_security_group_properties(prop_body, self.egeria_type_name)

        if verb == "Update":
            guid = self.parsed_output.get("guid") or (self.as_is_element['elementHeader']['guid'] if self.as_is_element else None)
            if not guid:
                return self.command.raw_block
            self.parsed_output["guid"] = guid

            self.last_body = body = {
                "class": "UpdateElementRequestBody",
                "properties": self.filter_update_properties(prop_body, attributes.get('Merge Update', {}).get('value', True)),
                "mergeUpdate": attributes.get('Merge Update', {}).get('value', True)
            }
            await self.client._async_update_governance_definition(guid, body)
            
            # Relationships
            await self._sync_rels(guid, attributes)
            
            logger.success(f"Updated {object_type} '{display_name}' with GUID {guid}")
            update_element_dictionary(qualified_name, {'guid': guid, 'display_name': display_name})
            return await self.render_result_markdown(guid)

        elif verb == "Create":
            self.last_body = body = set_create_body(om_type or object_type, attributes)
            create_props = dict(prop_body)
            # Always use the most specific subtype properties class for create payloads.
            # set_gov_prop_body()/update_gov_body_for_type already choose the correct class.
            outgoing_type_name = str(create_props.get("typeName") or self.egeria_type_name or om_type or object_type)

            # Defensive: always prune SecurityGroup governance-only fields based on the outgoing type,
            # even if spec/type derivation drifts.
            if self._is_security_group_type_name(outgoing_type_name) or self._is_security_group_type_name(object_type):
                create_props = self._prune_security_group_properties(create_props, "SecurityGroup")
                create_props = self._strip_keys_recursive(
                    create_props,
                    {"domainIdentifier", "summary", "scope", "importance", "implications", "outcomes", "results", "usage"},
                    preserve_under={"extendedProperties", "additionalProperties"},
                    context_label=f"Create {object_type} initial payload",
                )

            body['properties'] = create_props
            if self._is_security_group_type_name(outgoing_type_name) or self._is_security_group_type_name(object_type):
                logger.debug(f"Create SecurityGroup payload properties: {json.dumps(body.get('properties', {}), sort_keys=True)}")

            try:
                raw_guid = await self.client._async_create_governance_definition(body_slimmer(body))
            except Exception as exc:
                # Some servers reject SecurityGroup payloads when governance-only fields leak into create properties.
                retry_type_name = str(create_props.get("typeName") or self.egeria_type_name or object_type)
                if (
                    not self._is_security_group_type_name(retry_type_name)
                    and not self._is_security_group_type_name(object_type)
                ) or not self._is_security_group_property_rejection(exc):
                    if not self._requires_base_governance_definition_properties(exc):
                        raise
                    retry_body = dict(body)
                    retry_body["properties"] = self._to_base_governance_definition_properties(dict(create_props), object_type)
                    # The base-class retry keeps only cross-type fields. Creating the element without the
                    # type-specific ones and reporting success lost them silently (ISSUE-158), so refuse instead.
                    dropped = self._fields_dropped_by_base_fallback(create_props, retry_body["properties"])
                    if dropped:
                        raise ValueError(
                            f"Egeria would only create this {object_type} as a plain governance definition "
                            f"(OMAG-COMMON-400-029), which would drop: {', '.join(dropped)}. Not created."
                        ) from exc
                    logger.debug(
                        f"Create SecurityGroup fallback payload properties: {json.dumps(retry_body.get('properties', {}), sort_keys=True)}"
                    )
                    logger.warning(
                        "Retrying create with GovernanceDefinitionProperties for server compatibility"
                    )
                    raw_guid = await self.client._async_create_governance_definition(body_slimmer(retry_body))
                else:
                    retry_body = dict(body)
                    retry_props = self._prune_security_group_properties(dict(create_props), "SecurityGroup")
                    retry_props = self._strip_keys_recursive(
                        retry_props,
                        {"domainIdentifier", "summary", "scope", "importance", "implications", "outcomes", "results", "usage"},
                        preserve_under={"extendedProperties", "additionalProperties"},
                        context_label=f"Create {object_type} retry payload",
                    )
                    retry_body["properties"] = retry_props
                    logger.warning("Retrying Create Security Group with narrowed property set after server rejected governance-only fields")
                    raw_guid = await self.client._async_create_governance_definition(body_slimmer(retry_body))

            guid = self.extract_guid_or_raise(raw_guid, f"Create {object_type}")
            if guid:
                self.parsed_output["guid"] = guid
                await self._sync_rels(guid, attributes)
                update_element_dictionary(qualified_name, {'guid': guid, 'display_name': display_name})
                logger.success(f"Created {object_type} '{display_name}' with GUID {guid}")
                return await self.render_result_markdown(guid)

        return self.command.raw_block

    async def _sync_rels(self, guid: str, attributes: Dict[str, Any]):
        to_be_supports = attributes.get("Supports Policies", {}).get("guid_list", [])
        to_be_drivers = attributes.get("Governance Drivers", {}).get("guid_list", [])
        
        for policy in to_be_supports:
            try:
                await self.client._async_attach_supporting_definitions(policy, "GovernanceImplementation", guid)
                self.add_related_result("Supports Policy", policy)
            except Exception as e:
                self.add_related_result("Supports Policy", policy, status="failure", message=str(e))

        for driver in to_be_drivers:
            try:
                await self.client._async_attach_supporting_definitions(driver, "GovernanceResponse", guid)
                self.add_related_result("Governance Driver", driver)
            except Exception as e:
                self.add_related_result("Governance Driver", driver, status="failure", message=str(e))

#: PY-50: attributes the Link/Update Certification commands list (they share their definitions with License) but that
#: Egeria's CertificationProperties does not read, so they were dropped silently. A Certification relationship has no home
#: for them: they are properties of the Certification TYPE (CertificationTypeProperties), as of License/LicenseType.
CERTIFICATION_UNREAD_ATTRIBUTES = ("Entitlements", "Obligations", "Restrictions")


def refuse_certification_attributes_it_cannot_hold(verb: str, attributes: Dict[str, Any]) -> None:
    """Raise, naming where they belong, if a Link/Update Certification command was given a value for an attribute the
    Certification relationship cannot hold. Nothing has been sent when this raises."""
    given = [a for a in CERTIFICATION_UNREAD_ATTRIBUTES if (attributes.get(a) or {}).get("value") not in (None, "", {}, [])]
    if given:
        raise ValueError(
            f"{verb} Certification cannot take {', '.join(given)}: Egeria's Certification relationship has no such "
            f"propert{'y' if len(given) == 1 else 'ies'} (it would drop them without an error). They are properties of the "
            f"Certification Type, so set them there, when it is created (Create Certification Type lists them). "
            f"Nothing was sent to Egeria.")


class GovernanceLinkProcessor(AsyncBaseCommandProcessor):
    """
    Processor for Governance Peer/Supporting/Governed-By links.
    """

    def supports_target_element_lookup(self) -> bool:
        # A relationship-only processor -- there is no target Referenceable
        # element for AsyncBaseCommandProcessor.execute() to look up by
        # qualified name. Without this override, step 5's Create<->Update
        # upsert-transition logic (as_is_element always None here + no
        # qualified_name to plan against) silently rewrites every "Update
        # Certification"/"Update License" command to "Create" instead --
        # confirmed live (ISSUE-68 follow-up) and reproduced independently
        # against the pre-existing "Update Lineage Relationship" command
        # too, so this isn't specific to the new commands added here.
        return False

    async def fetch_as_is(self) -> Optional[Dict[str, Any]]:
        return None

    @staticmethod
    def _normalize_guid(value: Any) -> Optional[str]:
        if not isinstance(value, str):
            return None
        candidate = value.strip()
        if not candidate:
            return None
        return candidate if is_guid_reference(candidate) else None  # a GUID (plain or type-prefixed), not a name

    @staticmethod
    def _resolve_endpoint_guid(attributes: Dict[str, Any], keys: Any) -> Optional[str]:
        key_list = (keys,) if isinstance(keys, str) else tuple(keys)
        for key in key_list:
            guid = (attributes.get(key) or {}).get("guid")
            if guid:
                return guid
        return None

    def _resolve_relationship_guid(self, object_type: str, attributes: Dict[str, Any]) -> Optional[str]:
        guid_sources = [
            self.parsed_output.get("guid") if self.parsed_output else None,
            (attributes.get("GUID") or {}).get("guid"),
            (attributes.get("GUID") or {}).get("value"),
        ]

        # Backward compatibility: some markdown templates use these labels for relationship ids.
        if object_type == "Certification":
            guid_sources.append((attributes.get("Certificate GUID") or {}).get("value"))
        elif object_type == "License":
            guid_sources.append((attributes.get("License GUID") or {}).get("value"))

        for raw in guid_sources:
            guid = self._normalize_guid(raw)
            if guid:
                return guid
        return None

    async def apply_changes(self) -> str:
        verb = self.command.verb
        object_type = getattr(self, 'canonical_object_type', self.command.object_type)
        object_aliases = {
            "T&C": "Agreement T&C",
            "Agreement Terms and Conditions": "Agreement T&C",
        }
        object_type = object_aliases.get(object_type, object_type)
        attributes = self.parsed_output["attributes"]
        established_verbs = {"Link", "Attach", "Add"}
        remove_verbs = {"Detach", "Unlink", "Remove"}

        spec = self.get_command_spec()
        om_type = spec.get("OM_TYPE")

        if verb == "Update" and object_type in {"Certification", "License"}:
            # Certification/License are MULTI_LINK (see
            # pyegeria.core.relationship_multiplicity) -- more than one may
            # exist between the same pair, so updating one requires its own
            # relationship GUID, not the pair of element GUIDs the rest of
            # this method resolves via endpoint_map below. Handled here,
            # before that resolution, since "Update Certification"/"Update
            # License" don't carry the "Certification Type"/"Referenceable"
            # attributes endpoint_map would otherwise require. Unlike every
            # other object_type here, Update isn't auto-generated by
            # build_command_variants (LINK_VERBS has no "Update") -- these
            # are hand-added compact-spec commands, same pattern as Lineage
            # Linker's "Update Lineage Relationship".
            rel_guid = self._resolve_relationship_guid(object_type, attributes)
            if not rel_guid:
                raise ValueError(
                    f"Update {object_type} requires the relationship GUID. Provide it in `Certificate GUID`/`License GUID` (as returned by the original Link {object_type})."
                )
            if object_type == "Certification":
                refuse_certification_attributes_it_cannot_hold(verb, attributes)
                properties = {
                    "class": "CertificationProperties",
                    "coverageStart": attributes.get("Start Date", {}).get("value"),
                    "coverageEnd": attributes.get("End Date", {}).get("value"),
                    "conditions": attributes.get("Conditions", {}).get("value"),
                    "certifiedBy": attributes.get("Certified By", {}).get("value"),
                    "certifiedByTypeName": attributes.get("Certified By Type Name", {}).get("value"),
                    "certifiedByPropertyName": attributes.get("Certified By Property Name", {}).get("value"),
                    "custodian": attributes.get("Custodian", {}).get("value"),
                    "custodianTypeName": attributes.get("Custodian Type Name", {}).get("value"),
                    "custodianPropertyName": attributes.get("Custodian Property Name", {}).get("value"),
                    "recipient": attributes.get("Recipient", {}).get("value"),
                    "recipientTypeName": attributes.get("Recipient Type Name", {}).get("value"),
                    "recipientPropertyName": attributes.get("Recipient Property Name", {}).get("value"),
                }
                body = body_slimmer({"class": "UpdateRelationshipRequestBody", "properties": properties, "mergeUpdate": True})
                await self.client._async_update_certification(rel_guid, body)
            else:
                properties = {
                    "class": "LicenseProperties",
                    "coverageStart": attributes.get("Start Date", {}).get("value"),
                    "coverageEnd": attributes.get("End Date", {}).get("value"),
                    "conditions": attributes.get("Conditions", {}).get("value"),
                    "licensedBy": attributes.get("Licensed By", {}).get("value"),
                    "licensedByTypeName": attributes.get("Licensed By Type Name", {}).get("value"),
                    "licensedByPropertyName": attributes.get("Licensed By Property Name", {}).get("value"),
                    "custodian": attributes.get("Custodian", {}).get("value"),
                    "custodianTypeName": attributes.get("Custodian Type Name", {}).get("value"),
                    "custodianPropertyName": attributes.get("Custodian Property Name", {}).get("value"),
                    "licensee": attributes.get("Licensee", {}).get("value"),
                    "licenseeTypeName": attributes.get("Licensee Type Name", {}).get("value"),
                    "licenseePropertyName": attributes.get("Licensee Property Name", {}).get("value"),
                    "entitlements": attributes.get("Entitlements", {}).get("value"),
                    "obligations": attributes.get("Obligations", {}).get("value"),
                    "restrictions": attributes.get("Restrictions", {}).get("value"),
                }
                body = body_slimmer({"class": "UpdateRelationshipRequestBody", "properties": properties, "mergeUpdate": True})
                await self.client._async_update_license(rel_guid, body)

            logger.success(f"Updated {object_type} relationship {rel_guid}")
            return f"\n\n# {verb} {object_type}\n\nUpdated relationship {rel_guid}."

        endpoint_map = {
            "Governance Response": ("Driver", "Policy"),
            "Governance Mechanism": ("Policy", "Mechanism"),
            "Governed By": ("Referenceable", "Governance Definition"),
            "Governance Drivers": ("Governance Driver 1", "Governance Driver 2"),
            "Governance Policies": ("Governance Policy 1", "Governance Policy 2"),
            "Governance Controls": ("Governance Control 1", "Governance Control 2"),
            "Notification Subscriber": ("Notification Type", "Subscriber"),
            "Zone Hierarchy": ("Parent Zone", "Child Zone"),
            "Certification": ("Certification Type", "Referenceable"),
            "License": ("License Type", "Referenceable"),
            "Agreement T&C": ("Agreement Name", ("Terms & Conditions Id", "Referenceable")),
            "Associated List": ("Access Control", "Security List"),
            "Associated Group": ("Access Control", "Security Group"),
            "Monitored Resource": (("Notification Type", "Monitoring Control"), "Monitored Resource"),
            "Regulation Certification Type": ("Regulation", "Certification Type"),
            "Regulator": ("Regulation", "Organization Reference"),
            "Governance Results": ("Governance Metric", "Data Asset"),
        }

        endpoint_keys = endpoint_map.get(object_type)
        if not endpoint_keys:
            raise NotImplementedError(
                f"Governance link type '{object_type}' is not yet supported by GovernanceLinkProcessor."
            )

        left_key, right_key = endpoint_keys
        left_guid = self._resolve_endpoint_guid(attributes, left_key)
        right_guid = self._resolve_endpoint_guid(attributes, right_key)

        left_label = left_key if isinstance(left_key, str) else " / ".join(left_key)
        right_label = right_key if isinstance(right_key, str) else " / ".join(right_key)

        missing = []
        if not left_guid:
            missing.append(left_label)
        if not right_guid:
            missing.append(right_label)
        if missing:
            raise ValueError(
                f"Missing unresolved reference GUID(s) for {', '.join(missing)} in '{verb} {object_type}'."
            )

        if verb in established_verbs:
            # Populated only for MULTI_LINK relationship types (see
            # pyegeria.core.relationship_multiplicity) where the relationship's
            # own GUID is needed to target this specific instance later via
            # Update/Detach -- e.g. GovernanceLinkProcessor's own Detach branch
            # below already requires this GUID for Certification/License.
            new_rel_guid = None
            if object_type in {"Governance Drivers", "Governance Policies", "Governance Controls"}:
                rel_type = om_type or {
                    "Governance Drivers": "GovernanceDriverLink",
                    "Governance Policies": "GovernancePolicyLink",
                    "Governance Controls": "GovernanceControlLink",
                }.get(object_type)
                body = set_peer_gov_def_request_body(om_type or object_type, attributes)
                await self.client._async_link_peer_definitions(left_guid, rel_type, right_guid, body)

            elif object_type == "Regulator":
                body = body_slimmer({
                    "class": "NewRelationshipRequestBody",
                    "properties": {
                        "class": "RegulatorProperties",
                        "description": attributes.get("Description", {}).get("value"),
                        "scope": attributes.get("Scope", {}).get("value"),
                        "effectiveFrom": attributes.get("Effective From", {}).get("value"),
                        "effectiveTo": attributes.get("Effective To", {}).get("value"),
                    },
                })
                await self.client._async_add_regulator_to_regulation(left_guid, right_guid, body)

            elif object_type in {"Governance Response", "Governance Mechanism"}:
                rel_type = om_type or {
                    "Governance Response": "GovernanceResponse",
                    "Governance Mechanism": "GovernanceMechanism",
                }.get(object_type)
                body = set_peer_gov_def_request_body(om_type or object_type, attributes)
                body["properties"] = {
                    "class": "SupportingDefinitionProperties",
                    "typeName": rel_type,
                    "rationale": attributes.get("Rationale", {}).get("value"),
                    "effectiveFrom": attributes.get("Effective From", {}).get("value"),
                    "effectiveTo": attributes.get("Effective To", {}).get("value"),
                }
                await self.client._async_attach_supporting_definitions(left_guid, rel_type, right_guid, body)

            elif object_type == "Governed By":
                body = body_slimmer(set_rel_properties(
                    {"class": "NewRelationshipRequestBody"},
                    set_rel_prop_body(object_type, attributes), attributes))
                await self.client._async_attach_governed_by_definition(left_guid, right_guid, body)

            elif object_type == "Notification Subscriber":
                body = body_slimmer(set_rel_properties(
                    {"class": "NewRelationshipRequestBody"},
                    set_rel_prop_body(object_type, attributes), attributes))
                await self.client._async_link_notification_subscriber(left_guid, right_guid, body)

            elif object_type == "Zone Hierarchy":
                body = body_slimmer(set_rel_properties(
                    {"class": "NewRelationshipRequestBody"},
                    set_rel_prop_body(object_type, attributes), attributes))
                await self.client._async_link_governance_zones(left_guid, right_guid, body)

            elif object_type == "Certification":
                refuse_certification_attributes_it_cannot_hold(verb, attributes)
                body = body_slimmer({
                    "class": "NewRelationshipRequestBody",
                    "properties": {
                        "class": "CertificationProperties",
                        "certificateId": attributes.get("Certificate GUID", {}).get("value"),
                        "coverageStart": attributes.get("Start Date", {}).get("value"),
                        "coverageEnd": attributes.get("End Date", {}).get("value"),
                        "conditions": attributes.get("Conditions", {}).get("value"),
                        "certifiedBy": attributes.get("Certified By", {}).get("value"),
                        "certifiedByTypeName": attributes.get("Certified By Type Name", {}).get("value"),
                        "certifiedByPropertyName": attributes.get("Certified By Property Name", {}).get("value"),
                        "custodian": attributes.get("Custodian", {}).get("value"),
                        "custodianTypeName": attributes.get("Custodian Type Name", {}).get("value"),
                        "custodianPropertyName": attributes.get("Custodian Property Name", {}).get("value"),
                        "recipient": attributes.get("Recipient", {}).get("value"),
                        "recipientTypeName": attributes.get("Recipient Type Name", {}).get("value"),
                        "recipientPropertyName": attributes.get("Recipient Property Name", {}).get("value"),
                        "effectiveFrom": attributes.get("Effective From", {}).get("value"),
                        "effectiveTo": attributes.get("Effective To", {}).get("value"),
                    },
                })
                # Certification's end 1 is the certified element and end 2 the
                # CertificationType -- the reverse of this command's argument order.
                new_rel_guid, _ = await async_link_or_update(
                    self.client, "Certification", right_guid, left_guid,
                    {"certificateId": body["properties"].get("certificateId")},
                    create=lambda: self.client._async_add_certification_to_element(left_guid, right_guid, body),
                    update=lambda g: self.client._async_update_certification(g, update_body(body["properties"])))

            elif object_type == "License":
                body = body_slimmer({
                    "class": "NewRelationshipRequestBody",
                    "properties": {
                        "class": "LicenseProperties",
                        "licenseId": attributes.get("License GUID", {}).get("value"),
                        "coverageStart": attributes.get("Start Date", {}).get("value"),
                        "coverageEnd": attributes.get("End Date", {}).get("value"),
                        "conditions": attributes.get("Conditions", {}).get("value"),
                        "licensedBy": attributes.get("Licensed By", {}).get("value"),
                        "licensedByTypeName": attributes.get("Licensed By Type Name", {}).get("value"),
                        "licensedByPropertyName": attributes.get("Licensed By Property Name", {}).get("value"),
                        "custodian": attributes.get("Custodian", {}).get("value"),
                        "custodianTypeName": attributes.get("Custodian Type Name", {}).get("value"),
                        "custodianPropertyName": attributes.get("Custodian Property Name", {}).get("value"),
                        "licensee": attributes.get("Licensee", {}).get("value"),
                        "licenseeTypeName": attributes.get("Licensee Type Name", {}).get("value"),
                        "licenseePropertyName": attributes.get("Licensee Property Name", {}).get("value"),
                        "entitlements": attributes.get("Entitlements", {}).get("value"),
                        "obligations": attributes.get("Obligations", {}).get("value"),
                        "restrictions": attributes.get("Restrictions", {}).get("value"),
                        "effectiveFrom": attributes.get("Effective From", {}).get("value"),
                        "effectiveTo": attributes.get("Effective To", {}).get("value"),
                    },
                })
                # License's end 1 is the licensed element and end 2 the LicenseType.
                new_rel_guid, _ = await async_link_or_update(
                    self.client, "License", right_guid, left_guid,
                    {"licenseId": body["properties"].get("licenseId")},
                    create=lambda: self.client._async_add_license_to_element(left_guid, right_guid, body),
                    update=lambda g: self.client._async_update_license(g, update_body(body["properties"])))

            elif object_type == "Agreement T&C":
                body = body_slimmer({
                    "class": "NewRelationshipRequestBody",
                    "properties": {
                        "class": "AgreementItemProperties",
                        "agreementItemId": attributes.get("Agreement Item Id", {}).get("value"),
                        "agreementStart": attributes.get("Agreement Start Date", {}).get("value"),
                        "agreementEnd": attributes.get("Agreement End Date", {}).get("value"),
                        "entitlements": attributes.get("Entitlements", {}).get("value"),
                        "obligations": attributes.get("Obligations", {}).get("value"),
                        "restrictions": attributes.get("Restrictions", {}).get("value"),
                        "usageMeasurements": attributes.get("Usage Measurements", {}).get("value"),
                        "effectiveFrom": attributes.get("Effective From", {}).get("value"),
                        "effectiveTo": attributes.get("Effective To", {}).get("value"),
                    },
                })
                new_rel_guid, _ = await async_link_or_update(
                    self.client, "AgreementItem", left_guid, right_guid,
                    {"agreementItemId": body["properties"].get("agreementItemId")},
                    create=lambda: self.client._async_link_agreement_item(left_guid, right_guid, body),
                    update=lambda g: self.client._async_update_agreement_item(g, update_body(body["properties"])))

            elif object_type == "Associated List":
                # AssociatedSecurityList (SecurityAccessControl -> SecurityList)
                # has no dedicated SDK method or .http ground truth -- confirmed
                # live via ValidMetadataManager._async_get_all_relationship_defs()
                # that it's a real relationship (attribute: operationName) and
                # that MetadataExpert._async_create_related_elements is the
                # correct generic mechanism (already used in production by
                # AsyncBaseCommandProcessor._sync_parent_relationship for the
                # same reason: no bespoke wrapper exists). Do not route this
                # through _async_link_peer_definitions like the neighboring
                # "Associated Group"/"Regulation Certification Type" branch --
                # that call is explicitly documented as valid only for
                # GovernanceDriverLink/GovernancePolicyLink/GovernanceControlLink,
                # and SecurityList is not a governance definition peer of
                # SecurityAccessControl.
                body = body_slimmer({
                    "class": "NewRelatedElementsRequestBody",
                    "typeName": "AssociatedSecurityList",
                    "metadataElement1GUID": left_guid,
                    "metadataElement2GUID": right_guid,
                    "properties": {
                        "class": "AssociatedSecurityListProperties",
                        "operationName": attributes.get("Operation Name", {}).get("value"),
                    },
                })
                # operationName is this type's only property, so an existing match
                # is already identical -- reuse it; no update needed.
                new_rel_guid, _ = await async_link_or_update(
                    self.client, "AssociatedSecurityList", left_guid, right_guid,
                    {"operationName": body["properties"].get("operationName")},
                    create=lambda: self.client.metadata_expert._async_create_related_elements(body))

            elif object_type in {"Associated Group", "Regulation Certification Type"}:
                rel_map = {
                    "Associated Group": "AssociatedSecurityGroup",
                    "Regulation Certification Type": "RegulationCertificationType",
                }
                rel_type = rel_map[object_type]
                self.last_body = body = set_peer_gov_def_request_body(object_type, attributes)
                await self.client._async_link_peer_definitions(left_guid, rel_type, right_guid, body)

            elif object_type == "Monitored Resource":
                body = body_slimmer(set_rel_properties(
                    {"class": "NewRelationshipRequestBody"},
                    set_rel_prop_body(object_type, attributes), attributes))
                await self.client._async_link_monitored_resource(left_guid, right_guid, body)

            elif object_type == "Governance Results":
                # Look up existing GovernanceResults relationships from left_guid
                # (the governance metric) before linking -- _async_link_governance_results
                # has no dedupe of its own, so re-running a doc containing this
                # command against an already-linked pair silently duplicated the
                # relationship every time (reported 2026-08-19 via egeria-workspaces-fs,
                # PORTAL_STARTUP.md's OVERVIEW_GOVERNANCE_METRICS.dr-egeria.md hit this
                # live). Best-effort: on lookup failure, fall through to the old
                # unconditional-link behavior rather than blocking the command.
                already_linked = False
                try:
                    existing = await self.client._async_get_related_elements(
                        left_guid, relationship_type="GovernanceResults", start_at_end=1
                    )
                    if existing and not isinstance(existing, str):
                        already_linked = any(
                            e.get('elementHeader', {}).get('guid') == right_guid for e in existing
                        )
                except Exception as e:
                    logger.warning(f"Could not check for existing Governance Results relationship: {e}")

                if already_linked:
                    logger.info(f"Governance Results relationship between {left_guid} and {right_guid} already exists -- skipping duplicate link.")
                else:
                    body = body_slimmer(set_rel_properties(
                        {"class": "NewRelationshipRequestBody"},
                        set_rel_prop_body(object_type, attributes), attributes))
                    await self.client._async_link_governance_results(left_guid, right_guid, body)

            logger.success(f"Linked Governance {object_type}")
            if new_rel_guid:
                self.parsed_output["guid"] = new_rel_guid
                return f"\n\n# {verb} {object_type}\n\nCreated relationship {new_rel_guid} between {left_guid} and {right_guid}."
            return f"\n\n# {verb} {object_type}\n\nOperation completed."

        elif verb in remove_verbs:
            self.last_body = body = set_delete_rel_request_body(object_type, attributes)
            if object_type in {"Governance Drivers", "Governance Policies", "Governance Controls"}:
                rel_map = {
                    "Governance Drivers": "GovernanceDriverLink",
                    "Governance Policies": "GovernancePolicyLink",
                    "Governance Controls": "GovernanceControlLink",
                }
                rel_type = rel_map[object_type]
                await self.client._async_detach_peer_definitions(left_guid, rel_type, right_guid, body)

            elif object_type in {"Governance Response", "Governance Mechanism"}:
                rel_map = {
                    "Governance Response": "GovernanceResponse",
                    "Governance Mechanism": "GovernanceMechanism",
                }
                rel_type = rel_map[object_type]
                await self.client._async_detach_supporting_definitions(left_guid, rel_type, right_guid, body)

            elif object_type == "Governed By":
                await self.client._async_detach_governed_by_definition(left_guid, right_guid, body)

            elif object_type == "Notification Subscriber":
                await self.client._async_detach_notification_subscriber(left_guid, right_guid, body)

            elif object_type == "Zone Hierarchy":
                await self.client._async_detach_governance_zones(left_guid, right_guid, body)

            elif object_type == "Agreement T&C":
                await self.client._async_detach_agreement_item(left_guid, right_guid, body)

            elif object_type == "Regulator":
                await self.client._async_detach_regulator_from_regulation(left_guid, right_guid, body)

            elif object_type == "Associated List":
                # _async_detach_related_elements_in_store validates against
                # OpenMetadataDeleteRequestBody (strict "class" literal) --
                # not the DeleteRelationshipRequestBody `body` built above,
                # which every other branch here uses.
                await self.client.metadata_expert._async_detach_related_elements_in_store(
                    left_guid, "AssociatedSecurityList", right_guid,
                    {"class": "OpenMetadataDeleteRequestBody"})

            elif object_type in {"Associated Group", "Regulation Certification Type"}:
                rel_map = {
                    "Associated Group": "AssociatedSecurityGroup",
                    "Regulation Certification Type": "RegulationCertificationType",
                }
                rel_type = rel_map[object_type]
                await self.client._async_detach_peer_definitions(left_guid, rel_type, right_guid, body)

            elif object_type == "Monitored Resource":
                await self.client._async_detach_monitored_resource(left_guid, right_guid, body)

            elif object_type == "Governance Results":
                await self.client._async_detach_governance_results(left_guid, right_guid, body)

            elif object_type in {"Certification", "License"}:
                rel_guid = self._resolve_relationship_guid(object_type, attributes)
                if not rel_guid:
                    raise ValueError(
                        f"{verb} {object_type} requires the relationship GUID. Provide it in `GUID` (or the legacy id field)."
                    )
                if object_type == "Certification":
                    await self.client._async_decertify_element(rel_guid, body)
                else:
                    await self.client._async_unlicense_element(rel_guid, body)

            logger.success(f"Detached Governance {object_type}")
            return f"\n\n# {verb} {object_type}\n\nOperation completed."

        return self.command.raw_block

class GovernanceContextProcessor(AsyncBaseCommandProcessor):
    """
    Processor for Governance Definition Context retrieval.
    """



    async def fetch_as_is(self) -> Optional[Dict[str, Any]]:
        return None

    async def apply_changes(self) -> str:
        attributes = self.parsed_output["attributes"]
        guid = self.parsed_output.get("guid")
        output_format = attributes.get('Output Format', {}).get('value', 'LIST')
        
        if not guid:
            return self.command.raw_block
            
        body = set_update_body(self.command.object_type, attributes)
        # get_governance_definition_by_guid returns the context by default; the old
        # retrieve-context endpoint never existed on Egeria 6 (ISSUE-165).
        struct = await self.client._async_get_governance_definition_by_guid(guid, body=body, output_format=output_format)
        
        if output_format.upper() == "DICT":
            return f"\n# Context Graph for {guid}\n\n```json\n{json.dumps(struct, indent=4)}\n```"
        return f"\n# Context Graph for {guid}\n\n{struct}"
