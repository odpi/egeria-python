"""
Solution Architect Processors for Dr.Egeria v2.
"""
from typing import Dict, Any, Optional, List, Set
from loguru import logger
import json

from pyegeria import EgeriaTech, PyegeriaException
from md_processing.v2.processors import AsyncBaseCommandProcessor
from md_processing.md_processing_utils.md_processing_constants import get_command_spec
from md_processing.md_processing_utils.properties_class_fields import PROPERTIES_CLASS_FIELDS
from md_processing.md_processing_utils.common_md_utils import (
    set_element_prop_body, set_create_body, set_update_body,
    set_rel_request_body, set_rel_prop_body, set_rel_properties, set_solution_architect_body,
    update_element_dictionary, add_note_in_dr_e, async_add_note_in_dr_e,
    set_delete_request_body, set_delete_rel_request_body
)
from pyegeria.core.utils import body_slimmer
from pyegeria.core.relationship_multiplicity import async_find_matching_relationship

class BlueprintProcessor(AsyncBaseCommandProcessor):
    """
    Processor for Solution Blueprints.
    """

    async def fetch_element(self, guid: str) -> Optional[Dict[str, Any]]:
        try:
            return await self.client._async_get_solution_blueprint_by_guid(guid)
        except PyegeriaException:
            return None

    async def apply_changes(self) -> str:
        verb = self.command.verb
        attributes = self.parsed_output["attributes"]
        qualified_name = self.parsed_output["qualified_name"]
        display_name = attributes.get('Display Name', {}).get('value', qualified_name)
        merge_update = attributes.get('Merge Update', {}).get('value', True)
        journal_entry = attributes.get('Journal Entry', {}).get('value')

        comp_guids = set(attributes.get('Solution Components', {}).get('guid_list', []))
        role_guids = set(attributes.get('Role List', {}).get('guid_list', []))

        spec = self.get_command_spec()
        om_type = spec.get("OM_TYPE")

        if verb == "Update":
            guid = self.parsed_output.get("guid") or (self.as_is_element['elementHeader']['guid'] if self.as_is_element else None)
            if not guid:
                return self.command.raw_block

            body = set_update_body(om_type or "Solution Blueprint", attributes)
            prop_body = set_element_prop_body(om_type or "Solution Blueprint", qualified_name, attributes)
            body['properties'] = self.filter_update_properties(prop_body, body.get('mergeUpdate', True))
            
            await self.client._async_update_solution_blueprint(guid, body)
            self.parsed_output["guid"] = guid

            sync_res = await self._sync_components(guid, comp_guids, not merge_update)
            if sync_res.get("added") or sync_res.get("removed"):
                self.add_related_result("Components Sync", message=f"Added {len(sync_res['added'])}, Removed {len(sync_res['removed'])}")
            if sync_res.get("errors"):
                self.add_related_result("Components Sync", status="failure", message="; ".join(sync_res["errors"]))

            role_sync_res = await self._sync_role_list(guid, role_guids, not merge_update)
            if role_sync_res.get("added") or role_sync_res.get("removed"):
                self.add_related_result("Role List Sync", message=f"Added {len(role_sync_res['added'])}, Removed {len(role_sync_res['removed'])}")
            if role_sync_res.get("errors"):
                self.add_related_result("Role List Sync", status="failure", message="; ".join(role_sync_res["errors"]))

            if journal_entry:
                try:
                    j_guid = await async_add_note_in_dr_e(self.client, qualified_name, display_name, journal_entry)
                    if j_guid:
                        self.add_related_result("Journal Entry", j_guid)
                except Exception as e:
                    self.add_related_result("Journal Entry", status="failure", message=str(e))

            logger.success(f"Updated Blueprint '{display_name}' with GUID {guid}")
            update_element_dictionary(qualified_name, {'guid': guid, 'display_name': display_name})
            return await self.render_result_markdown(guid)

        elif verb == "Create":
            body = set_create_body(om_type or "Solution Blueprint", attributes)
            body['properties'] = set_element_prop_body(om_type or "Solution Blueprint", qualified_name, attributes)
            body = body_slimmer(body)
            
            raw_guid = await self.client._async_create_solution_blueprint(body)
            guid = self.extract_guid_or_raise(raw_guid, "Create Solution Blueprint")
            if guid:
                self.parsed_output["guid"] = guid
                # known_new=True: this GUID was just created, so it cannot have
                # any existing component memberships yet -- skip the as-is fetch.
                sync_res = await self._sync_components(guid, comp_guids, replace_all=True, known_new=True)
                if sync_res.get("added") or sync_res.get("removed"):
                    self.add_related_result("Components Sync", message=f"Added {len(sync_res['added'])}, Removed {len(sync_res['removed'])}")
                if sync_res.get("errors"):
                    self.add_related_result("Components Sync", status="failure", message="; ".join(sync_res["errors"]))

                role_sync_res = await self._sync_role_list(guid, role_guids, replace_all=True, known_new=True)
                if role_sync_res.get("added") or role_sync_res.get("removed"):
                    self.add_related_result("Role List Sync", message=f"Added {len(role_sync_res['added'])}, Removed {len(role_sync_res['removed'])}")
                if role_sync_res.get("errors"):
                    self.add_related_result("Role List Sync", status="failure", message="; ".join(role_sync_res["errors"]))

                if journal_entry:
                    try:
                        j_guid = await async_add_note_in_dr_e(self.client, qualified_name, display_name, journal_entry)
                        if j_guid:
                            self.add_related_result("Journal Entry", j_guid)
                    except Exception as e:
                        self.add_related_result("Journal Entry", status="failure", message=str(e))
                
                update_element_dictionary(qualified_name, {'guid': guid, 'display_name': display_name})
                logger.success(f"Created Blueprint '{display_name}' with GUID {guid}")
                return await self.render_result_markdown(guid)

        return self.command.raw_block

    async def _sync_components(self, guid: str, to_be_guids: Set[str], replace_all: bool, known_new: bool = False) -> Dict[str, Any]:
        if known_new:
            as_is: Set[str] = set()
        else:
            bp_element = await self.client._async_get_solution_blueprint_by_guid(guid)
            as_is = {
                m['relatedElement']['elementHeader']['guid']
                for m in bp_element.get('collectionMembers', [])
                if m.get('relatedElement', {}).get('elementHeader', {}).get('type', {}).get('typeName') == 'SolutionComponent'
            }

        async def add_fn(comp_guid):
            body = {"class": "NewRelationshipRequestBody", "properties": {"class": "CollectionMembershipProperties", "membershipRationale": "linked by Dr.Egeria v2"}}
            await self.client._async_add_to_collection(guid, comp_guid, body)

        async def remove_fn(comp_guid):
            await self.client._async_remove_from_collection(guid, comp_guid, None)

        return await self.sync_members(as_is, to_be_guids, add_fn, remove_fn, replace_all)

    async def _sync_role_list(self, guid: str, to_be_guids: Set[str], replace_all: bool, known_new: bool = False) -> Dict[str, Any]:
        """CollectionMembership sync for 'Role List' -- same shape as the
        standalone 'Link Actor to Blueprint' command uses (both are plain
        collection membership; not a bespoke relationship type)."""
        if known_new:
            as_is: Set[str] = set()
        else:
            bp_element = await self.client._async_get_solution_blueprint_by_guid(guid)
            as_is = {
                m['relatedElement']['elementHeader']['guid']
                for m in bp_element.get('collectionMembers', [])
                if 'ActorRole' in (
                    [m.get('relatedElement', {}).get('elementHeader', {}).get('type', {}).get('typeName')]
                    + (m.get('relatedElement', {}).get('elementHeader', {}).get('type', {}).get('superTypeNames') or [])
                )
            }

        async def add_fn(role_guid):
            body = {"class": "NewRelationshipRequestBody", "properties": {"class": "CollectionMembershipProperties", "membershipRationale": "linked by Dr.Egeria v2"}}
            await self.client._async_add_to_collection(guid, role_guid, body)

        async def remove_fn(role_guid):
            await self.client._async_remove_from_collection(guid, role_guid, None)

        return await self.sync_members(as_is, to_be_guids, add_fn, remove_fn, replace_all)

class ComponentProcessor(AsyncBaseCommandProcessor):
    """
    Processor for Solution Components.
    """

    async def fetch_element(self, guid: str) -> Optional[Dict[str, Any]]:
        try:
            return await self.client._async_get_solution_component_by_guid(guid)
        except PyegeriaException:
            return None

    async def apply_changes(self) -> str:
        verb = self.command.verb
        attributes = self.parsed_output["attributes"]
        qualified_name = self.parsed_output["qualified_name"]
        display_name = attributes.get('Display Name', {}).get('value', qualified_name)
        merge_update = attributes.get('Merge Update', {}).get('value', True)
        journal_entry = attributes.get('Journal Entry', {}).get('value')
        
        spec = self.get_command_spec()
        om_type = spec.get("OM_TYPE")

        # 1. Properties
        prop_body = set_element_prop_body(om_type or "SolutionComponent", qualified_name, attributes)
        # SolutionComponentProperties-specific fields -- set_element_prop_body() only builds
        # the generic Referenceable-level property set, so these need adding here.
        # solutionComponentType/plannedDeployedImplementationType are SolutionComponentProperties'
        # own fields; canonicalName is inherited from DesignModelElementProperties (the shared
        # superclass for every "design model element" type -- SolutionComponent, SolutionPort,
        # and the ConceptBead* concept-modeling types -- confirmed via
        # frameworks/open-metadata-framework/.../designmodels/DesignModelElementProperties.java).
        # Solution Port and Concept Bead have no Dr.Egeria commands yet, so this is currently
        # Solution Component-only; wire canonicalName the same way if/when those are added.
        prop_body.update({
            "solutionComponentType": attributes.get('Solution Component Type', {}).get('value'),
            "plannedDeployedImplementationType": attributes.get('Planned Deployed Implementation Type', {}).get('value'),
            "userDefinedDeploymentStatus": attributes.get('User Defined Deployment Status', {}).get('value'),
            "canonicalName": attributes.get('Canonical Name', {}).get('value'),
        })

        # 2. Relationships
        actor_guids = set(attributes.get('Actors', {}).get('guid_list', []))
        blueprint_guids = set(attributes.get('In Solution Blueprints', {}).get('guid_list', []))
        # NOTE: attribute names below must match commands_solution_architect_compact.json's
        # attribute_definitions exactly -- "In Information Supply Chains" (plural) and
        # "Parent Components" don't exist there (the real names are singular "In Information
        # Supply Chain" and "In Solution Components"), so those spellings always resolved to
        # an empty attributes.get() default and silently synced nothing.
        supply_chain_guids = set(attributes.get('In Information Supply Chain', {}).get('guid_list', []))
        parent_comp_guids = set(attributes.get('In Solution Components', {}).get('guid_list', []))
        sub_comp_guids = set(attributes.get('Solution SubComponents', {}).get('guid_list', []))
        # Search Keywords are attached by the base processor's post-create sync (_sync_search_keywords), as for
        # every other command; this processor's own sync passed the keyword string where a request body goes.
        keywords: Set[str] = set()

        if verb == "Update":
            guid = self.parsed_output.get("guid") or (self.as_is_element['elementHeader']['guid'] if self.as_is_element else None)
            if not guid:
                return self.command.raw_block

            body = body_slimmer({
                "class": "UpdateElementRequestBody",
                "mergeUpdate": merge_update,
                "properties": prop_body
            })
            await self.client._async_update_solution_component(guid, body)
            self.parsed_output["guid"] = guid
            
            sync_res = await self._sync_all_rels(guid, supply_chain_guids, parent_comp_guids, actor_guids, blueprint_guids, keywords, not merge_update, sub_comp_guids)
            if sync_res.get("errors"):
                self.add_related_result("Relationships Sync", status="failure", message="; ".join(sync_res["errors"][:5]))
            elif sync_res.get("added") or sync_res.get("removed"):
                self.add_related_result("Relationships Sync", message=f"Added {len(sync_res['added'])}, Removed {len(sync_res['removed'])}")

            if journal_entry:
                try:
                    j_guid = await async_add_note_in_dr_e(self.client, qualified_name, display_name, journal_entry)
                    if j_guid:
                        self.add_related_result("Journal Entry", j_guid)
                except Exception as e:
                    self.add_related_result("Journal Entry", status="failure", message=str(e))

            logger.success(f"Updated Component '{display_name}' with GUID {guid}")
            update_element_dictionary(qualified_name, {'guid': guid, 'display_name': display_name})
            return await self.render_result_markdown(guid)

        elif verb == "Create":
            body = body_slimmer({
                "class": "NewElementRequestBody",
                "properties": prop_body,
            })
            # Anchor/Parent logic
            body["anchorGUID"] = attributes.get('Anchor ID', {}).get('guid')
            body["parentGUID"] = attributes.get('Parent ID', {}).get('guid')
            body["parentRelationshipTypeName"] = attributes.get('Parent Relationship Type Name', {}).get('value')
            body["isOwnAnchor"] = attributes.get('Is Own Anchor', {}).get('value', body["parentGUID"] is None)

            raw_guid = await self.client._async_create_solution_component(body)
            guid = self.extract_guid_or_raise(raw_guid, "Create Solution Component")
            if guid:
                self.parsed_output["guid"] = guid
                # known_new=True: this GUID was just created, so it cannot have
                # any existing relationships yet -- skip the as-is fetch.
                sync_res = await self._sync_all_rels(guid, supply_chain_guids, parent_comp_guids, actor_guids, blueprint_guids, keywords, replace_all=True, sc_sub_guids=sub_comp_guids, known_new=True)
                if sync_res.get("errors"):
                    self.add_related_result("Relationships Sync", status="failure", message="; ".join(sync_res["errors"][:5]))
                elif sync_res.get("added") or sync_res.get("removed"):
                    self.add_related_result("Relationships Sync", message=f"Added {len(sync_res['added'])}, Removed {len(sync_res['removed'])}")

                if journal_entry:
                    try:
                        j_guid = await async_add_note_in_dr_e(self.client, qualified_name, display_name, journal_entry)
                        if j_guid:
                            self.add_related_result("Journal Entry", j_guid)
                    except Exception as e:
                        self.add_related_result("Journal Entry", status="failure", message=str(e))
                
                update_element_dictionary(qualified_name, {'guid': guid, 'display_name': display_name})
                logger.success(f"Created Component '{display_name}' with GUID {guid}")
                return await self.render_result_markdown(guid)

        return self.command.raw_block

    async def _sync_all_rels(self, guid: str, sc_guids: Set[str], parent_guids: Set[str], actor_guids: Set[str], bp_guids: Set[str], keywords: Set[str],
                              replace_all: bool, sc_sub_guids: Set[str] = frozenset(), known_new: bool = False) -> Dict[str, Any]:
        """known_new=True skips the as-is fetch below -- a brand-new component cannot have any existing relationships yet."""
        rel_els = {} if known_new else await self._get_component_related_elements(guid)
        combined_results = {"added": [], "removed": [], "errors": []}
        
        # 1. Supply Chains -- InformationSupplyChain is a Collection subtype, so membership
        # (not ImplementedBy, which is a design->implementation relationship for a different
        # purpose) is the correct mechanism: the component is a CollectionMember of the ISC.
        as_is_sc = set(rel_els.get("supply_chain_guids", []))
        res = await self.sync_members(as_is_sc, sc_guids,
                               lambda sc: self.client._async_add_to_collection(sc, guid, {"class": "NewRelationshipRequestBody", "properties": {"class": "CollectionMembershipProperties", "membershipRationale": "linked by Dr.Egeria v2"}}),
                               lambda sc: self.client._async_remove_from_collection(sc, guid, None),
                               replace_all)
        for k in combined_results: combined_results[k].extend(res.get(k, []))
                               
        # 2. Parent Components
        as_is_parents = set(rel_els.get("parent_component_guids", []))
        res = await self.sync_members(as_is_parents, parent_guids,
                               lambda p: self.client._async_link_subcomponent(p, guid, None),
                               lambda p: self.client._async_detach_sub_component(p, guid, None),
                               replace_all)
        for k in combined_results: combined_results[k].extend(res.get(k, []))
                               
        # 2b. Sub-Components (this component's own children -- reverse direction of #2)
        as_is_subs = set(rel_els.get("sub_component_guids", []))
        res = await self.sync_members(as_is_subs, sc_sub_guids,
                               lambda s: self.client._async_link_subcomponent(guid, s, None),
                               lambda s: self.client._async_detach_sub_component(guid, s, None),
                               replace_all)
        for k in combined_results: combined_results[k].extend(res.get(k, []))

        # 3. Actors
        as_is_actors = set(rel_els.get("actor_guids", []))
        res = await self.sync_members(as_is_actors, actor_guids,
                               lambda a: self.client._async_link_component_to_actor(a, guid, None),
                               lambda a: self.client._async_detach_component_actor(a, guid, None),
                               replace_all)
        for k in combined_results: combined_results[k].extend(res.get(k, []))
                               
        # 4. Blueprints
        as_is_bps = set(rel_els.get("blueprint_guids", []))
        res = await self.sync_members(as_is_bps, bp_guids,
                               lambda bp: self.client._async_add_to_collection(bp, guid, {"class": "NewRelationshipRequestBody", "properties": {"class": "CollectionMembershipProperties", "membershipRationale": "linked by Dr.Egeria v2"}}),
                               lambda bp: self.client._async_remove_from_collection(bp, guid, None),
                               replace_all)
        for k in combined_results: combined_results[k].extend(res.get(k, []))
        
        # 5. Keywords
        as_is_kw = set(rel_els.get("keywords_list", {}).keys())
        kw_map = rel_els.get("keywords_list", {})
        res = await self.sync_members(as_is_kw, keywords,
                               lambda k: self.client._async_add_search_keyword_to_element(guid, k),
                               lambda k: self.client._async_remove_search_keyword(kw_map[k]),
                               replace_all)
        for k in combined_results: combined_results[k].extend(res.get(k, []))

        return combined_results

    async def _get_component_related_elements(self, guid: str) -> Dict[str, Any]:
        response = await self.client._async_get_solution_component_by_guid(guid)
        if not isinstance(response, dict):
            return {}

        res = {
            "sub_component_guids": [],
            "actor_guids": [],
            "blueprint_guids": [],
            "supply_chain_guids": [],
            "parent_component_guids": [],
            "keywords_list": {},
        }

        # memberOfCollections
        for member in response.get('memberOfCollections', []):
            m_guid = member['relatedElement']['elementHeader'].get('guid')
            type_name = member['relatedElement']['elementHeader']['type'].get('typeName')
            if type_name == 'SolutionBlueprint':
                res["blueprint_guids"].append(m_guid)
            elif type_name == 'InformationSupplyChain':
                res["supply_chain_guids"].append(m_guid)

        # derivedFrom
        for mem in response.get('derivedFrom', []):
            m_guid = mem['relatedElement']['elementHeader'].get('guid')
            type_name = mem['relatedElement']['elementHeader']['type'].get('typeName')
            if type_name == 'SolutionBlueprint' or type_name == 'InformationSupplyChain':
                res["supply_chain_guids"].append(m_guid)

        # searchKeywords
        for mem in response.get('searchKeywords', []):
            m_guid = mem['relatedElement']['elementHeader'].get('guid')
            keyword = mem['relatedElement']['properties'].get('displayName') or mem['relatedElement']['properties'].get('keyword')
            if keyword:
                res["keywords_list"][keyword] = m_guid

        # nestedSolutionComponents
        for comp in response.get('nestedSolutionComponents', []):
            res["sub_component_guids"].append(comp['relatedElement']['elementHeader'].get('guid'))

        # usedInSolutionComponents (Parents)
        for comp in response.get('usedInSolutionComponents', []):
            res["parent_component_guids"].append(comp['relatedElement']['elementHeader'].get('guid'))

        # actors
        for actor in response.get('actors', []):
            res["actor_guids"].append(actor['elementHeader'].get('guid'))

        return res

class SupplyChainProcessor(AsyncBaseCommandProcessor):
    """
    Processor for Information Supply Chains.
    """

    async def fetch_element(self, guid: str) -> Optional[Dict[str, Any]]:
        try:
            return await self.client._async_get_info_supply_chain_by_guid(guid)
        except PyegeriaException:
            return None

    async def apply_changes(self) -> str:
        verb = self.command.verb
        attributes = self.parsed_output["attributes"]
        qualified_name = self.parsed_output["qualified_name"]
        display_name = attributes.get('Display Name', {}).get('value', qualified_name)
        merge_update = attributes.get('Merge Update', {}).get('value', True)
        journal_entry = attributes.get('Journal Entry', {}).get('value')
        
        spec = self.get_command_spec()
        om_type = spec.get("OM_TYPE")

        prop_body = set_element_prop_body(om_type or "InformationSupplyChain", qualified_name, attributes)
        # InformationSupplyChainProperties-specific fields set_element_prop_body doesn't know
        # about (confirmed against Egeria-api-solution-architect.http's createInformationSupplyChain/
        # updateInformationSupplyChain worked examples -- ISSUE-64: these two were previously never
        # read from attributes at all, so Purposes/Scope validated and processed with SUCCESS but
        # were silently never persisted). Note the real wire property is "dataProcessingPurposes",
        # not "purposes" -- the compact spec's "Purposes" attribute has no property_name override,
        # so this can't be picked up generically; must be set explicitly here.
        # F-C renames the attribute "Data Processing Purposes" (keeping "Purposes" as an alternate): read either.
        prop_body["dataProcessingPurposes"] = (attributes.get('Data Processing Purposes', {}).get('value')
                                               or attributes.get('Purposes', {}).get('value'))
        prop_body["scope"] = attributes.get('Scope', {}).get('value')
        # InformationSupplyChainProperties also declares integrationStyle and estimatedVolumetrics
        # (odpi/egeria origin/main 0b7ee0fb); they were never read (round-trip probe: DROPPED).
        prop_body["integrationStyle"] = attributes.get('Integration Style', {}).get('value')
        prop_body["estimatedVolumetrics"] = attributes.get('Estimated Volumetrics', {}).get('value')

        in_sc_guids = set(attributes.get('In Information Supply Chain', {}).get('guid_list', []))
        nested_sc_guids = set(attributes.get('Nested Information Supply Chains', {}).get('guid_list', []))
        implemented_by_guids = set(attributes.get('Implemented By', {}).get('guid_list', []))

        if verb == "Update":
            guid = self.parsed_output.get("guid") or (self.as_is_element['elementHeader']['guid'] if self.as_is_element else None)
            if not guid:
                return self.command.raw_block

            body = set_update_body(om_type or "InformationSupplyChain", attributes)
            body['properties'] = self.filter_update_properties(prop_body, body.get('mergeUpdate', True))
            await self.client._async_update_info_supply_chain(guid, body)
            self.parsed_output["guid"] = guid
            
            # Sync parents/nested
            sync_res = await self._sync_rels(guid, in_sc_guids, nested_sc_guids, not merge_update, implemented_by_guids=implemented_by_guids)
            if any(sync_res.values()):
                self.add_related_result("Relationships Sync", message=f"Updated relationships (Success: {len(sync_res['added']) + len(sync_res['removed'])}, Errors: {len(sync_res['errors'])})")
            
            if journal_entry:
                try:
                    j_guid = await async_add_note_in_dr_e(self.client, qualified_name, display_name, journal_entry)
                    if j_guid:
                        self.add_related_result("Journal Entry", j_guid)
                except Exception as e:
                    self.add_related_result("Journal Entry", status="failure", message=str(e))

            logger.success(f"Updated Supply Chain '{display_name}' with GUID {guid}")
            update_element_dictionary(qualified_name, {'guid': guid, 'display_name': display_name})
            return await self.render_result_markdown(guid)

        elif verb == "Create":
            body = set_create_body(om_type or "InformationSupplyChain", attributes)
            body['properties'] = prop_body
            
            raw_guid = await self.client._async_create_info_supply_chain(body)
            guid = self.extract_guid_or_raise(raw_guid, "Create Information Supply Chain")
            if guid:
                self.parsed_output["guid"] = guid
                # known_new=True: this GUID was just created, so it cannot have
                # any existing relationships yet -- skip the as-is fetch.
                sync_res = await self._sync_rels(guid, in_sc_guids, nested_sc_guids, replace_all=True, known_new=True, implemented_by_guids=implemented_by_guids)
                if any(sync_res.values()):
                    self.add_related_result("Relationships Sync", message=f"Initial relationships (Success: {len(sync_res['added']) + len(sync_res['removed'])}, Errors: {len(sync_res['errors'])})")

                if journal_entry:
                    try:
                        j_guid = await async_add_note_in_dr_e(self.client, qualified_name, display_name, journal_entry)
                        if j_guid:
                            self.add_related_result("Journal Entry", j_guid)
                    except Exception as e:
                        self.add_related_result("Journal Entry", status="failure", message=str(e))
                
                update_element_dictionary(qualified_name, {'guid': guid, 'display_name': display_name})
                logger.success(f"Created Supply Chain '{display_name}' with GUID {guid}")
                return await self.render_result_markdown(guid)

        return self.command.raw_block

    async def _sync_rels(self, guid: str, parent_guids: Set[str], nested_guids: Set[str], replace_all: bool,
                          known_new: bool = False, implemented_by_guids: Optional[Set[str]] = None) -> Dict[str, Any]:
        """known_new=True skips the as-is fetch below -- a brand-new supply chain cannot have any existing relationships yet."""
        rel_els = {} if known_new else await self._get_supply_chain_rel_elements(guid)
        combined_results = {"added": [], "removed": [], "errors": []}

        # 1. Parents (this ISC is a member of the parent ISC's collection)
        as_is_parents = set(rel_els.get("parent_guids", []))
        res = await self.sync_members(as_is_parents, parent_guids,
                               lambda p: self.client._async_add_to_collection(p, guid, {"class": "NewRelationshipRequestBody", "properties": {"class": "CollectionMembershipProperties", "membershipRationale": "linked by Dr.Egeria v2"}}),
                               lambda p: self.client._async_remove_from_collection(p, guid, None),
                               replace_all)
        for k in combined_results: combined_results[k].extend(res.get(k, []))

        # 2. Nested (child ISCs are members of this ISC's collection)
        as_is_nested = set(rel_els.get("nested_guids", []))
        res = await self.sync_members(as_is_nested, nested_guids,
                               lambda n: self.client._async_add_to_collection(guid, n, {"class": "NewRelationshipRequestBody", "properties": {"class": "CollectionMembershipProperties", "membershipRationale": "linked by Dr.Egeria v2"}}),
                               lambda n: self.client._async_remove_from_collection(guid, n, None),
                               replace_all)
        for k in combined_results: combined_results[k].extend(res.get(k, []))

        # 3. Implemented By -- InformationSupplyChain is a Collection subtype, so membership
        # (not ImplementedBy -- that's a design->implementation relationship for a different
        # purpose) is the correct mechanism here too: the implementer is a CollectionMember
        # of this ISC. Mirrors the fix applied to SolutionComponentProcessor._sync_all_rels'
        # "1. Supply Chains" sync -- both were using ImplementedBy where CollectionMembership
        # was correct (2026-09-16, reported live: 71 components each carrying "In Information
        # Supply Chain" produced 143 ImplementedBy links fanning out from each chain, alongside
        # the 47 correct CollectionMemberships from explicit Add Member blocks).
        if implemented_by_guids is not None:
            as_is_implemented_by = set(rel_els.get("implemented_by_guids", []))
            res = await self.sync_members(as_is_implemented_by, implemented_by_guids,
                                   lambda i: self.client._async_add_to_collection(guid, i, {"class": "NewRelationshipRequestBody", "properties": {"class": "CollectionMembershipProperties", "membershipRationale": "linked by Dr.Egeria v2"}}),
                                   lambda i: self.client._async_remove_from_collection(guid, i, None),
                                   replace_all)
            for k in combined_results: combined_results[k].extend(res.get(k, []))

        return combined_results

    async def _get_supply_chain_rel_elements(self, guid: str) -> Dict[str, Any]:
        el_struct = await self.client._async_get_info_supply_chain_by_guid(guid)
        if not isinstance(el_struct, dict):
            return {}

        res = {
            "parent_guids": [],
            "nested_guids": [],
            "implemented_by_guids": [],
            "supply_to_guids": [],
            "supply_from_guids": [],
        }

        # Parents (this ISC is a member of a parent ISC's collection)
        for m in el_struct.get("memberOfCollections", []):
            related = m.get('relatedElement', {})
            if related.get('elementHeader', {}).get('type', {}).get('typeName') == 'InformationSupplyChain':
                res["parent_guids"].append(related['elementHeader']['guid'])

        # Nested (child ISCs) vs Implemented By (non-ISC members, e.g. components) --
        # both are now CollectionMembers of this ISC (see the "3. Implemented By" fix
        # in _sync_rels above), split by whether the member is itself an
        # InformationSupplyChain. Previously implemented_by_guids was read from a
        # separate "implementedBy" relationship field (ImplementedBy, 0737) -- now
        # stale since the sync no longer creates that relationship; collectionMembers
        # is the correct as-is source for both once membership is the mechanism.
        for element in el_struct.get("collectionMembers", []):
            related = element.get('relatedElement', {})
            m_guid = related.get('elementHeader', {}).get('guid')
            if related.get('elementHeader', {}).get('type', {}).get('typeName') == 'InformationSupplyChain':
                res["nested_guids"].append(m_guid)
            else:
                res["implemented_by_guids"].append(m_guid)

        # Supply To
        for element in el_struct.get("supplyTo", []):
            res["supply_to_guids"].append(element['relatedElement']['elementHeader']['guid'])

        # Supply From
        for element in el_struct.get("supplyFrom", []):
            res["supply_from_guids"].append(element['relatedElement']['elementHeader']['guid'])

        return res

#: The boundary types an Update must match exactly (SolutionBoundary is a subtype of DesignModelBoundary).
BOUNDARY_TYPES = ("SolutionBoundary", "DesignModelBoundary")


class SolutionArchitectProcessor(AsyncBaseCommandProcessor):
    """
    Generic Processor for Solution Architect elements (Supply Chain, Blueprint, Component, Role, Boundary).

    SolutionBoundary uses the solution-architect boundary requests. DesignModelBoundary has no request of its own in
    that view service, so it is created, updated and read through the generic collection requests.
    """

    async def fetch_element(self, guid: str) -> Optional[Dict[str, Any]]:
        spec = self.get_command_spec()
        om_type = spec.get("OM_TYPE")
        try:
            if om_type == "InformationSupplyChain":
                return await self.client._async_get_info_supply_chain_by_guid(guid)
            elif om_type == "SolutionBlueprint":
                return await self.client._async_get_solution_blueprint_by_guid(guid)
            elif om_type == "SolutionComponent":
                return await self.client._async_get_solution_component_by_guid(guid)
            elif om_type == "SolutionRole" or om_type == "SolutionActorRole":
                return await self.client._async_get_solution_role_by_guid(guid)
            elif om_type == "SolutionBoundary":
                return await self.client._async_get_solution_boundary_by_guid(guid)
            elif om_type == "DesignModelBoundary":
                return await self.client._async_get_collection_by_guid(guid)
            elif om_type == "DesignPattern":
                return await self.client._async_get_design_pattern_by_guid(guid)
            elif om_type in ("ConceptBead", "ConceptBeadAttribute", "ConceptBeadRelationship"):
                return await self.client._async_get_concept_model_element_by_guid(guid)
            return None
        except PyegeriaException:
            return None

    async def _refuse_other_boundary_type(self, om_type: str, guid: str) -> None:
        """An update of a boundary goes ahead only on an element of exactly the command's type.

        SolutionBoundary is a subtype of DesignModelBoundary, so a DesignModelBoundary lookup can find a
        SolutionBoundary (and a SolutionBoundary read can be handed the other type). Updating it through the
        other type's request would send the wrong properties class. Such a command is refused before any
        request is built: nothing is written and the element is not retyped.
        """
        element = self.as_is_element
        if not (isinstance(element, dict) and element.get("elementHeader", {}).get("guid") == guid):
            element = await self.fetch_element(guid)
        type_name = ((element or {}).get("elementHeader", {}).get("type", {}) or {}).get("typeName")
        if type_name == om_type:
            return
        if type_name is None:
            raise ValueError(f"Couldn't read the type of element {guid}, so the Update {om_type} was not sent; "
                             f"nothing was written.")
        raise ValueError(f"Element {guid} is a {type_name}, not a {om_type}: the Update {om_type} was refused and "
                         f"nothing was written. Use the {type_name} command to change it.")

    async def fetch_as_is(self) -> Optional[Dict[str, Any]]:
        """An Update of a boundary that names an explicit GUID targets that element or nothing.

        The generic lookup only warns when an explicit GUID can't be read through the command's own getter, then falls
        back to the derived qualified name; when that finds nothing the Update is rewritten to a Create. For a boundary
        that turned "Update Solution Boundary" aimed at a DesignModelBoundary GUID into a NEW SolutionBoundary (the
        solution-architect getter answers not-found for the other boundary type), so the type guard in apply_changes
        was never reached (live check 2026-11-26, D2). Here the element is read generically by GUID instead, and the
        command is refused, before any fallback or rewrite, when it is another type or can't be read. Other commands,
        Create, and boundary Updates without an explicit GUID keep the generic lookup.
        """
        spec = self.get_command_spec() or {}
        om_type = spec.get("OM_TYPE")
        attributes = (self.parsed_output or {}).get("attributes", {})
        explicit_guid = (attributes.get("GUID") or {}).get("value")
        if not (om_type in BOUNDARY_TYPES and self.command.verb == "Update"
                and isinstance(explicit_guid, str) and explicit_guid.strip()):
            return await super().fetch_as_is()
        guid = explicit_guid.strip()
        try:
            element = await self.fetch_element(guid)
        except Exception:  # noqa: BLE001 - as the generic lookup: an unreadable GUID is handled below, not raised raw
            element = None
        if isinstance(element, dict) and element.get("elementHeader"):
            return element  # a wrong type found through the subtype lookup is refused in apply_changes
        await self._refuse_unreadable_boundary_guid(om_type, guid)

    async def _refuse_unreadable_boundary_guid(self, om_type: str, guid: str) -> None:
        """The command's own getter found no element for this GUID: read its type generically and refuse."""
        try:
            element = await self.client._async_get_element_by_guid_(guid)
        except Exception:  # noqa: BLE001 - not found, or not readable: both refuse below
            element = None
        type_name = ((element or {}).get("elementHeader", {}).get("type", {}) or {}).get("typeName") \
            if isinstance(element, dict) else None
        if type_name is None:
            raise ValueError(f"Couldn't read element {guid}, so the Update {om_type} was not sent; nothing was "
                             f"written and nothing was created.")
        if type_name != om_type:
            raise ValueError(f"Element {guid} is a {type_name}, not a {om_type}: the Update {om_type} was refused and "
                             f"nothing was written. Use the {type_name} command to change it.")
        raise ValueError(f"The {om_type} request could not read element {guid}, so the Update {om_type} was not "
                         f"sent; nothing was written and nothing was created.")

    async def apply_changes(self) -> str:
        verb = self.command.verb
        attributes = self.parsed_output["attributes"]
        qualified_name = self.parsed_output["qualified_name"]
        display_name = attributes.get('Display Name', {}).get('value', qualified_name)
        journal_entry = attributes.get('Journal Entry', {}).get('value')
        
        spec = self.get_command_spec()
        om_type = spec.get("OM_TYPE")

        if verb == "Update":
            guid = self.parsed_output.get("guid") or (self.as_is_element['elementHeader']['guid'] if self.as_is_element else None)
            if not guid:
                return self.command.raw_block

            if om_type in BOUNDARY_TYPES:
                await self._refuse_other_boundary_type(om_type, guid)

            body = set_update_body(om_type, attributes)
            prop_body = set_solution_architect_body(om_type, qualified_name, attributes)
            body['properties'] = self.filter_update_properties(prop_body, body.get('mergeUpdate', True))

            if om_type == "InformationSupplyChain":
                await self.client._async_update_info_supply_chain(guid, body)
            elif om_type == "SolutionBlueprint":
                await self.client._async_update_solution_blueprint(guid, body)
            elif om_type == "SolutionComponent":
                await self.client._async_update_solution_component(guid, body)
            elif om_type == "SolutionActorRole":
                await self.client._async_update_solution_role(guid, body)
            elif om_type == "SolutionBoundary":
                await self.client._async_update_solution_boundary(guid, body)
            elif om_type == "DesignModelBoundary":
                await self.client._async_update_collection(guid, body)
            elif om_type == "DesignPattern":
                await self.client._async_update_design_pattern(guid, body)
            elif om_type in ("ConceptBead", "ConceptBeadAttribute", "ConceptBeadRelationship"):
                await self.client._async_update_concept_model_element(guid, body)

            self.parsed_output["guid"] = guid
            
            if journal_entry:
                await async_add_note_in_dr_e(self.client, qualified_name, display_name, journal_entry)

            logger.success(f"Updated {om_type} '{display_name}' with GUID {guid}")
            update_element_dictionary(qualified_name, {'guid': guid, 'display_name': display_name})
            return await self.render_result_markdown(guid)

        elif verb == "Create":
            body = set_create_body(om_type, attributes)
            body['properties'] = set_solution_architect_body(om_type, qualified_name, attributes)
            body = body_slimmer(body)

            raw_guid = None
            if om_type == "InformationSupplyChain":
                raw_guid = await self.client._async_create_info_supply_chain(body)
            elif om_type == "SolutionBlueprint":
                raw_guid = await self.client._async_create_solution_blueprint(body)
            elif om_type == "SolutionComponent":
                raw_guid = await self.client._async_create_solution_component(body)
            elif om_type == "SolutionActorRole":
                raw_guid = await self.client._async_create_solution_role(body)
            elif om_type == "SolutionBoundary":
                raw_guid = await self.client._async_create_solution_boundary(body)
            elif om_type == "DesignModelBoundary":
                # The call window P made against odpi/egeria-platform 5a8d6a12 (it returned a DesignModelBoundary GUID).
                # With a body, create_collection sends the body as given; `prop` is not used.
                raw_guid = await self.client._async_create_collection(body=body, prop=["DesignModelBoundaryProperties"])
            elif om_type == "DesignPattern":
                raw_guid = await self.client._async_create_design_pattern(body)
            elif om_type in ("ConceptBead", "ConceptBeadAttribute", "ConceptBeadRelationship"):
                raw_guid = await self.client._async_create_concept_model_element(body)

            guid = self.extract_guid_or_raise(raw_guid, f"Create {om_type}")
            if guid:
                self.parsed_output["guid"] = guid
                if journal_entry:
                    await async_add_note_in_dr_e(self.client, qualified_name, display_name, journal_entry)

                update_element_dictionary(qualified_name, {'guid': guid, 'display_name': display_name})
                logger.success(f"Created {om_type} '{display_name}' with GUID {guid}")
                return await self.render_result_markdown(guid)

        return self.command.raw_block

class SolutionLinkProcessor(AsyncBaseCommandProcessor):
    """
    Processor for Solution Architect relationships (Linking Wire, Supply Chain Link, SubComponent, Actor Link, etc.).
    """

    async def fetch_as_is(self) -> Optional[Dict[str, Any]]:
        return None

    async def apply_changes(self) -> str:
        verb = self.command.verb
        object_type = getattr(self, 'canonical_object_type', self.command.object_type)
        attributes = self.parsed_output["attributes"]
        
        spec = self.get_command_spec()
        om_type = spec.get("OM_TYPE")

        # Determine IDs based on spec custom_attributes or fallbacks
        custom_attrs = spec.get("custom_attributes", [])
        
        id1_key = None
        id2_key = None
        
        if len(custom_attrs) >= 2:
            id1_key = custom_attrs[0]
            id2_key = custom_attrs[1]
        else:
            # Fallback for ID1
            for k in ["Component1", "Segment1", "Blueprint", "Blueprint Parent", "Parent Blueprint", "Collection Id", "Parent Id", "ISC Parent", "Parent", "Isc Parent", "Element Id"]:
                if k in attributes:
                    id1_key = k
                    break
            
            # Fallback for ID2
            for k in ["Component2", "Segment2", "Element", "Member Id", "Child Id", "ISC Child", "Actor", "Role", "Child", "Blueprint Child", "Child Blueprint", "Element2 Id", "Element Id", "Component Child", "Isc Child", "Solution Role"]:
                if k in attributes and k != id1_key:
                    id2_key = k
                    break
                    
            if not (id1_key and id2_key):
                # Final attempt: just take the first two attributes that have GUIDs
                candidates = [k for k, v in attributes.items() if v.get('guid')]
                if len(candidates) >= 2:
                    id1_key = candidates[0]
                    id2_key = candidates[1]

        if not (id1_key and id2_key):
            msg = f"Command {object_type} has fewer than 2 attributes for linking - {list(attributes.keys())}"
            logger.error(msg)
            # Must raise, not return raw_block: execute() reports "status": "success"
            # for any string apply_changes() returns without raising - a silent
            # `return self.command.raw_block` here was previously misreported as
            # a successful link.
            raise ValueError(msg)
            
        id1 = attributes.get(id1_key, {}).get('guid')
        id2 = attributes.get(id2_key, {}).get('guid')
        
        # If not GUIDs, attempt resolution from name
        if not id1 and attributes.get(id1_key, {}).get('value'):
            # Try to get type constraint for ID1
            type1 = None
            spec_attrs = spec.get("attribute_definitions", {})
            if not spec_attrs:
                spec_attrs = {
                    a.get("name"): a
                    for a in spec.get("Attributes", [])
                    if isinstance(a, dict) and isinstance(a.get("name"), str)
                }
            if id1_key in spec_attrs:
                type1 = spec_attrs[id1_key].get("existing_element")
            elif "Collection Id" in id1_key:
                type1 = "Collection"
            
            id1 = await self.resolve_element_guid(attributes[id1_key]['value'], tech_type=type1)

        if not id2 and attributes.get(id2_key, {}).get('value'):
            # Try to get type constraint for ID2
            type2 = None
            spec_attrs = spec.get("attribute_definitions", {})
            if not spec_attrs:
                spec_attrs = {
                    a.get("name"): a
                    for a in spec.get("Attributes", [])
                    if isinstance(a, dict) and isinstance(a.get("name"), str)
                }
            if id2_key in spec_attrs:
                type2 = spec_attrs[id2_key].get("existing_element")
            
            id2 = await self.resolve_element_guid(attributes[id2_key]['value'], tech_type=type2)

        if not (id1 and id2):
            # This duplicate resolution (see note above the id1_key/id2_key
            # selection) is the one path in this processor that doesn't go
            # through execute()'s Step-7 loop, so it doesn't get that loop's
            # batch_target_qns-aware forward-reference deferral for free.
            # Check for it directly here: if whichever side failed to resolve
            # is a legitimate target of some other (not-yet-run) command in
            # this batch, defer the whole command instead of failing it.
            batch_targets = self.context.get("batch_target_qns", set())
            unresolved_names = []
            if not id1:
                unresolved_names.append(attributes.get(id1_key, {}).get('value'))
            if not id2:
                unresolved_names.append(attributes.get(id2_key, {}).get('value'))
            unresolved_names = [n for n in unresolved_names if n]

            if unresolved_names and all(n in batch_targets for n in unresolved_names):
                self.parsed_output["deferred"] = True
                logger.debug(f"Deferring {object_type}: waiting on {unresolved_names}")
                return self.command.raw_block

            msg = f"Missing GUIDs for {object_type}: {id1_key}={id1}, {id2_key}={id2}"
            logger.error(msg)
            # Must raise, not return raw_block: execute() reports "status": "success"
            # for any string apply_changes() returns without raising - a silent
            # `return self.command.raw_block` here was previously misreported as
            # a successful link.
            raise ValueError(msg)

        label = attributes.get('Wire Label', {}).get('value') or attributes.get('Link Label', {}).get('value') or attributes.get('Label', {}).get('value', "")
        description = attributes.get('Description', {}).get('value', "")
        
        if verb in ["Link", "Attach", "Add"]:
            properties = {
                "class": f"{om_type}Properties",
                "description": description,
                "effectiveFrom": attributes.get('Effective From', {}).get('value'),
                "effectiveTo": attributes.get('Effective To', {}).get('value')
            }
            
            # Determine which property to use for the 'label/role' field
            if om_type in ["SolutionLinkingWire", "InformationSupplyChainLink",
                            "NestedDesignPattern", "SpecializedDesignPattern", "RelatedDesignPattern"]:
                 properties["label"] = label
                 if om_type == "SolutionLinkingWire":
                     # Additional SolutionLinkingWire properties (0735)
                     properties["oneWay"] = attributes.get('One Way', {}).get('value', True)
                     properties["frequency"] = attributes.get('Frequency', {}).get('value')
                     properties["integrationStyle"] = attributes.get('Integration Style', {}).get('value')
                     properties["protocol"] = attributes.get('Protocol', {}).get('value')
                     properties["dataExchanged"] = attributes.get('Data Exchanged', {}).get('value')
                     properties["iscQualifiedNames"] = attributes.get('ISC Qualified Names', {}).get('value')
            elif om_type == "CollectionMembership":
                 rationale = attributes.get('Membership Rationale', {}).get('value')
                 properties["membershipRationale"] = rationale or description
                 if not rationale:
                     # CollectionMembership has no description: it is sent as the rationale, so nothing is lost.
                     del properties["description"]
                 properties["label"] = label     # not a CollectionMembership property: reported when given
                 # Additional CollectionMembership properties
                 properties["membershipType"] = attributes.get('Membership Type', {}).get('value')
                 properties["expression"] = attributes.get('Expression', {}).get('value')
                 properties["membershipStatus"] = attributes.get('Membership Status', {}).get('value', 'ACTIVE').upper()
            elif om_type == "ImplementedBy":
                 # ImplementedByProperties (0737) -- confirmed against
                 # Egeria-api-governance-officer.http's linkDesignToImplementation
                 # worked example.
                 properties["designStep"] = attributes.get('Design Step', {}).get('value')
                 properties["role"] = attributes.get('Implementation Role', {}).get('value')
                 properties["transformation"] = attributes.get('Transformation', {}).get('value')
            else:
                 # Composition relationships take the label as their 'role'; Design relationships have a 'label'
                 # and no 'role'.
                 role = attributes.get("Role", {}).get("value") or attributes.get("Solution Role", {}).get("value")
                 declared = PROPERTIES_CLASS_FIELDS.get(f"{om_type}Properties", ("", ()))[1]
                 if "role" in declared:
                     properties["role"] = role or label
                 else:
                     properties["role"] = role
                     properties["label"] = label

            if om_type == "SolutionBlueprintComposition":    # sent as, and checked as, a SolutionDesign link
                properties["class"] = "SolutionDesignProperties"

            body = set_rel_properties({"class": "NewRelationshipRequestBody"}, properties, attributes)
            properties = body.get("properties") or {"class": f"{om_type}Properties"}
            
            if om_type == "SolutionLinkingWire":
                # SolutionLinkingWire is a multi-link relationship (Egeria PR #9156,
                # 2026-08-09) -- ANY_NUMBER of wires can exist between the same ordered
                # pair of components. Dedupe on `label` so re-running the same markdown
                # file updates the matching wire in place rather than piling up
                # duplicates; a wire with no label is never matched (always creates a
                # new one), and two wires with genuinely different labels both persist.
                wire_guid = attributes.get('Wire GUID', {}).get('value')
                if not wire_guid and label:
                    # The find endpoint returns {"relationships": [...]} with properties in
                    # propertyValueMap form; the helper handles both, and narrows the search
                    # on the server by label so it does not depend on paging.
                    try:
                        wire_guid = await async_find_matching_relationship(
                            self.client, "SolutionLinkingWire", id1, id2, {"label": label})
                    except Exception as e:
                        logger.debug(f"Could not look up existing SolutionLinkingWire for {id1}->{id2} label={label!r}: {e}")

                if wire_guid:
                    update_body = {"class": "UpdateRelationshipRequestBody", "properties": properties, "mergeUpdate": True}
                    await self.client._async_update_solution_linking_wire(wire_guid, update_body)
                    logger.success(f"Updated existing SolutionLinkingWire {wire_guid} (label={label!r})")
                    return f"\n\n# {verb} {object_type}\n\nUpdated wire {wire_guid} between {id1} and {id2}"
                else:
                    new_wire_guid = await self.client._async_link_solution_linking_wire(id1, id2, body)
                    if new_wire_guid:
                        self.parsed_output["guid"] = new_wire_guid
                        logger.success(f"Created new SolutionLinkingWire {new_wire_guid} between {id1} and {id2}")
                        return f"\n\n# {verb} {object_type}\n\nCreated wire {new_wire_guid} between {id1} and {id2}"
            elif om_type == "InformationSupplyChainLink":
                await self.client._async_link_peer_info_supply_chains(id1, id2, body)
            elif om_type == "SolutionComposition":
                await self.client._async_link_subcomponent(id1, id2, body)
            elif om_type == "SolutionComponentActor":
                # Method signature: role_guid, component_guid
                # Spec has Component1, Role. Role is id2.
                await self.client._async_link_component_to_actor(id2, id1, body)
            elif om_type in ("SolutionBlueprintComposition", "SolutionDesign"):
                await self.client._async_link_solution_design(id1, id2, body)
            elif om_type == "CollectionMembership":
                 from pyegeria.core.utils import body_slimmer
                 await self.client._async_add_to_collection(id1, id2, body_slimmer(body))
            elif om_type == "NestedDesignPattern":
                 await self.client._async_link_nested_design_patterns(id1, id2, body)
            elif om_type == "SpecializedDesignPattern":
                 await self.client._async_link_specialized_design_patterns(id1, id2, body)
            elif om_type == "RelatedDesignPattern":
                 await self.client._async_link_related_design_patterns(id1, id2, body)
            elif om_type == "ConceptDesign":
                 await self.client._async_link_concept_design(id1, id2, body)
            elif om_type == "ConceptBeadRelationshipEnd":
                 await self.client._async_link_concept_bead_relationship_end(id1, id2, body)
            elif om_type == "TypedByConceptBead":
                 await self.client._async_link_typed_by_concept_bead(id1, id2, body)
            elif om_type == "IsAConceptBead":
                 await self.client._async_link_is_a_concept_bead(id1, id2, body)
            elif om_type == "ConceptBeadAttributeLink":
                 await self.client._async_link_concept_bead_attribute_link(id1, id2, body)
            elif om_type == "ConceptBeadExtension":
                 await self.client._async_link_concept_bead_extension(id1, id2, body)
            elif om_type == "SolutionComponentPort":
                 await self.client._async_link_solution_component_port(id1, id2, body)
            elif om_type == "SolutionPortDelegation":
                 await self.client._async_link_solution_port_delegation(id1, id2, body)
            elif om_type == "ImplementedBy":
                 # Cross-OMVS call: ImplementedBy (0737) is exposed via
                 # governance_officer's designs/.../implementations/.../attach
                 # endpoint, not a solution-architect one.
                 await self.client.governance_officer._async_link_design_to_implementation(id1, id2, body)
            else:
                 logger.warning(f"OM_TYPE {om_type} not yet supported in SolutionLinkProcessor")
                 return self.command.raw_block

            logger.success(f"Linked {object_type} ({om_type})")
            return f"\n\n# {verb} {object_type}\n\nLinked {id1} to {id2}"

        elif verb in ["Detach", "Unlink", "Remove"]:
            body = {"class": "DeleteRelationshipRequestBody"}
            if om_type == "SolutionLinkingWire":
                wire_guid = attributes.get('Wire GUID', {}).get('value')
                if wire_guid:
                    # Target one specific wire -- the pair-based endpoint below now
                    # detaches ALL wires between the pair (Egeria PR #9156).
                    await self.client._async_detach_solution_linking_wire_by_guid(wire_guid, body)
                else:
                    await self.client._async_detach_solution_linking_wire(id1, id2, body)
            elif om_type == "InformationSupplyChainLink":
                await self.client._async_unlink_peer_info_supply_chains(id1, id2, body)
            elif om_type == "SolutionComposition":
                await self.client._async_detach_sub_component(id1, id2, body)
            elif om_type == "SolutionComponentActor":
                await self.client._async_detach_component_actor(id2, id1, body)
            elif om_type in ("SolutionBlueprintComposition", "SolutionDesign"):
                await self.client._async_detach_solution_design(id1, id2, body)
            elif om_type == "CollectionMembership":
                await self.client._async_remove_from_collection(id1, id2, body)
            elif om_type == "NestedDesignPattern":
                await self.client._async_detach_nested_design_patterns(id1, id2, body)
            elif om_type == "SpecializedDesignPattern":
                await self.client._async_detach_specialized_design_patterns(id1, id2, body)
            elif om_type == "RelatedDesignPattern":
                await self.client._async_detach_related_design_patterns(id1, id2, body)
            elif om_type == "ConceptDesign":
                await self.client._async_detach_concept_design(id1, id2, body)
            elif om_type == "ConceptBeadRelationshipEnd":
                await self.client._async_detach_concept_bead_relationship_end(id1, id2, body)
            elif om_type == "TypedByConceptBead":
                await self.client._async_detach_typed_by_concept_bead(id1, id2, body)
            elif om_type == "IsAConceptBead":
                await self.client._async_detach_is_a_concept_bead(id1, id2, body)
            elif om_type == "ConceptBeadAttributeLink":
                await self.client._async_detach_concept_bead_attribute_link(id1, id2, body)
            elif om_type == "ConceptBeadExtension":
                await self.client._async_detach_concept_bead_extension(id1, id2, body)
            elif om_type == "SolutionComponentPort":
                await self.client._async_detach_solution_component_port(id1, id2, body)
            elif om_type == "SolutionPortDelegation":
                await self.client._async_detach_solution_port_delegation(id1, id2, body)
            elif om_type == "ImplementedBy":
                await self.client.governance_officer._async_detach_design_from_implementation(id1, id2, body)
            else:
                logger.warning(f"OM_TYPE {om_type} not yet supported in SolutionLinkProcessor for detach")
                return self.command.raw_block
                
            logger.success(f"Detached {object_type} ({om_type})")
            return f"\n\n# {verb} {object_type}\n\nDetached {id1} from {id2}"

        return self.command.raw_block
