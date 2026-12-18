"""
SPDX-License-Identifier: Apache-2.0
Copyright Contributors to the ODPi Egeria project.

 Automated Curation View Service Methods

"""

from pyegeria.core._no_password import NO_PASSWORD, carried_password, password_as_given, resolve_password
import functools
import asyncio
import warnings
from datetime import datetime

from httpx import Response
from loguru import logger
from pydantic import HttpUrl
from typing import Unpack
from pyegeria.core.request_filters import deprecated_names
from pyegeria.core.request_filters import GetFilters, ListFilters, SearchFilters
from pyegeria.core._globals import NO_ELEMENTS_FOUND
from pyegeria.core._server_client import ServerClient
from pyegeria.core._validators import validate_guid, validate_name, validate_search_string
from pyegeria.core._exceptions import PyegeriaException, PyegeriaInvalidParameterException
# from pyegeria._exceptions import (
#     PyegeriaInvalidParameterException,
#     PyegeriaAPIException,
#     PyegeriaUnauthorizedException,
# )
from pyegeria.models import GetRequestBody, FilterRequestBody, SearchStringRequestBody, TemplateRequestBody
from typing import Any, Optional
from pyegeria.core.utils import body_slimmer, dynamic_catch, to_camel_case
from pyegeria.core.config import settings
from pyegeria.view.base_report_formats import select_report_format, get_report_spec_match
from pyegeria.view.output_formatter import (
    _extract_referenceable_properties,
    populate_columns_from_properties,
    get_required_relationships,
)
from pyegeria.core.async_runner import run_sync
settings.Logging.console_logging_level = "ERROR"



# The deployed implementation type (Egeria technology type) of the catalog template each
# create_<key>_element_from_template method instantiates. One source: Dr.Egeria's Asset Maker
# commands create elements through these methods, and gen_report_specs reads this table so the
# matching report specs list exactly that technology ("Create UC Table Element" -> "uc_table").
ELEMENT_TEMPLATE_TECHNOLOGY: dict[str, str] = {
    "kafka_server": "Apache Kafka Server",
    "postgres_server": "PostgreSQL Server",
    "postgres_database": "PostgreSQL Relational Database",
    "uc_server": "Unity Catalog Server",
    "uc_catalog": "Unity Catalog Catalog",
    "uc_schema": "Unity Catalog Schema",
    "uc_table": "Unity Catalog Table",
    "uc_function": "Unity Catalog Function",
    "uc_volume": "Unity Catalog Volume",
}

class AutomatedCuration(ServerClient):
    """
    Client for the Automated Curation View Service.

    The Automated Curation View Service provides methods to automate the
    curation of metadata, including creating elements from templates,
    initiating surveys, and managing engine actions.

    Attributes
    ----------
    view_server : str
        The name of the View Server to use.
    platform_url : str
        URL of the server platform to connect to.
    user_id : str
        The identity of the user calling the method.
    user_pwd : str
        The password associated with the user_id. Defaults to None.
    """

    def __init__(
            self,
            view_server: str,
            platform_url: str,
            user_id: str,
            user_pwd: Optional[str] = None,
            token: Optional[str] = None,
            timeout: int = None,
    ):
        self.view_server = view_server
        self.platform_url = platform_url
        self.user_id = user_id
        self.user_pwd = password_as_given(user_pwd)
        ServerClient.__init__(self, view_server, platform_url, user_id, user_pwd, token=token, timeout=timeout)
        self.ref_curation_command_base = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/automated-curation"

        # Default entity label used by the output formatter for Technology Types
        self.TECH_TYPE_ENTITY_LABEL = "TechType"
        self.GOV_ACTION_TYPE_LABEL = "GovActionType"
        self.CATALOG_TARGET_LABEL = "CatalogTarget"
        self.ENGINE_ACTION_LABEL = "EngineAction"
        self.GOV_ACTION_PROCESS_LABEL = "GovActionProcess"


    def _extract_tech_type_element_properties(self, element: dict, columns_struct: dict) -> dict:
        """
        Extract properties from a technology type element and populate the provided columns_struct.
        Tolerant to missing fields.
        """
        # Populate direct properties first
        col_data = populate_columns_from_properties(element, columns_struct)
        columns_list = col_data.get("formats", {}).get("attributes", [])

        # Referenceable header extraction (GUID, qualifiedName, displayName, etc.)
        header_props = _extract_referenceable_properties(element)
        for column in columns_list:
            key = column.get("key")
            if key in header_props:
                column["value"] = header_props.get(key)
            elif isinstance(key, str) and key.lower() == "guid":
                column["value"] = header_props.get("GUID")
            elif key == "mermaidGraph":
                column["value"] = element.get("mermaidGraph","")
            elif key == "specificationMermaidGraph":
                column["value"] = element.get("specificationMermaidGraph","")

        return col_data
        # return columns_struct

    def _extract_tech_type_properties(self, element: dict, columns_struct: dict) -> dict:
        """
        Extract properties from a technology type element and populate the provided columns_struct.
        Tolerant to missing fields.
        """
        # Populate direct properties first
        col_data = populate_columns_from_properties(element, columns_struct)
        columns_list = col_data.get("formats", {}).get("attributes", [])

        catalog_templates = element.get('catalogTemplates',None)
        # Normalize catalog templates and their placeholders for consistent reporting
        normalized_templates = []
        for template in (catalog_templates or []):
            if not isinstance(template, dict):
                normalized_templates.append(template)
                continue
            t_copy = template.copy()
            
            # Normalize template properties
            t_copy['template_display_name'] = t_copy.get('displayName') or t_copy.get('templateName')
            t_copy['template_description'] = t_copy.get('description') or t_copy.get('templateDescription')

            related_props = t_copy.get('relatedElement', {}).get('properties', {})
            t_copy['target_display_name'] = related_props.get('displayName')
            t_copy['target_qualified_name'] = related_props.get('qualifiedName')

            if 'displayName' not in t_copy:
                t_copy['displayName'] = t_copy.get('templateName')
            if 'description' not in t_copy:
                t_copy['description'] = t_copy.get('templateDescription')
            if 'guid' not in t_copy:
                t_copy['guid'] = t_copy.get('templateGUID')
            
            # Normalize placeholder properties within the specification
            spec = t_copy.get('specification', {})
            normalized_placeholders = []
            if isinstance(spec, dict):
                spec = spec.copy()
                t_copy['specification'] = spec
                raw_placeholders = spec.get('placeholderProperty', []) or []
                for p in raw_placeholders:
                    if not isinstance(p, dict):
                        normalized_placeholders.append(p)
                        continue
                    p_norm = p.copy()
                    # Map Egeria keys to standard short keys if missing
                    if 'name' not in p_norm and 'placeholderPropertyName' in p_norm:
                        p_norm['name'] = p_norm['placeholderPropertyName']
                    if 'description' not in p_norm and 'placeholderPropertyDescription' in p_norm:
                        p_norm['description'] = p_norm['placeholderPropertyDescription']
                    if 'dataType' not in p_norm and 'placeholderPropertyDataType' in p_norm:
                        p_norm['dataType'] = p_norm['placeholderPropertyDataType']
                    if 'example' not in p_norm and 'placeholderPropertyExample' in p_norm:
                        p_norm['example'] = p_norm['placeholderPropertyExample']
                    if 'required' not in p_norm and 'placeholderPropertyRequired' in p_norm:
                        p_norm['required'] = p_norm['placeholderPropertyRequired']
                    normalized_placeholders.append(p_norm)
                
                # Update t_copy's specification with normalized placeholders
                spec['placeholderProperty'] = normalized_placeholders
            
            # Always provide a flattened copy for easier access by Column specs
            t_copy['placeHolderProperty'] = normalized_placeholders
            normalized_templates.append(t_copy)
        catalog_templates = normalized_templates

        governance_processes = element.get('governanceActionProcesses',None)
        # Normalize governance processes for consistent reporting
        normalized_processes = []
        for proc in (governance_processes or []):
            if not isinstance(proc, dict):
                normalized_processes.append(proc)
                continue
            p_copy = proc.copy()
            proc_props = p_copy.get('relatedElement', {}).get('properties', {})
            p_copy['proc_display_name'] = proc_props.get('displayName')
            p_copy['proc_description'] = proc_props.get('description')
            p_copy['proc_qualified_name'] = proc_props.get('qualifiedName')
            p_copy['proc_params'] = p_copy.get("specification", {}).get("supportedRequestParameter", {})
            normalized_processes.append(p_copy)
        governance_processes = normalized_processes
        external_references = element.get('externalReferences',None)
        # Normalize external references for consistent reporting
        normalized_refs = []
        for ref in (external_references or []):
            if not isinstance(ref, dict):
                normalized_refs.append(ref)
                continue
            r_copy = ref.copy()
            ref_props = r_copy.get('relatedElement', {}).get('properties', {})
            r_copy['ref_display_name'] = ref_props.get('displayName')
            r_copy['ref_description'] = ref_props.get('description')
            r_copy['ref_qualified_name'] = ref_props.get('qualifiedName')
            # Extract URL - it could be in properties or at the root of the ref object
            r_copy['ref_url'] = ref_props.get('url') or r_copy.get('url')
            normalized_refs.append(r_copy)
        external_references = normalized_refs
        url = element.get('url',None)

        # Mermaid graph support if present
        mermaid_val = element.get("mermaidGraph", "") or ""
        for column in columns_list:
            key = column.get("key")
            if key == "mermaidGraph":
                column["value"] = mermaid_val
            elif key == "catalog_template_placeholders":
                column["value"] = [t.get('specification',{}).get('placeholderProperty',[]) for t in (catalog_templates or [])]
            elif key == "catalog_template_specs":
                specs = ""
                for template in (catalog_templates or []):
                    spec = template.get('specification', {})

                    for placeholder in (spec.get('placeholderProperty', []) or []):
                        specs += (f"* Placeholder Property: {placeholder.get('name','')}\n\t"
                                  f"Type: {placeholder.get('dataType',"")}\n\t"
                                  f"Description:  {placeholder.get('description',"")}\n\t"
                                  f"Required: {placeholder.get('required',"")}\n\t"
                                  f"Example: {placeholder.get('example',"")}\n\n")
                column["value"] = specs
            elif key == "catalog_templates":
                column["value"] = catalog_templates

            elif key == "governance_action_processes":
                column["value"] = governance_processes
            elif key == "governance_processes":
                procs = ""
                if governance_processes:
                    for proc in governance_processes:
                        proc_qn = proc.get("proc_qualified_name", "")
                        proc_dn = proc.get("proc_display_name", "")
                        proc_description = proc.get("proc_description", "")

                        specs = ""
                        proc_specs = proc.get("proc_params", {})
                        for spec in proc_specs:
                            name = spec.get("name","")
                            description = spec.get("description","")
                            data_type = spec.get("dataType","")
                            example = spec.get("example","")
                            required = str(spec.get("required",""))
                            specs += (f"* Name: {name}\n"
                                      f"* Description: {description}\n"
                                      f"* Data Type: {data_type}\n"
                                      f"* Example: {example}\n"
                                      f"* Required: {required}\n\t---------\n"
                                      )

                        procs += (f"* Display Name: {proc_dn}\n"
                                  f"* Resource Use: {proc.get("resourceUse", "")}\n"
                                  f"* Description: {proc_description}\n"
                                  f"* Qualified Name: {proc_qn}\n"
                                  f"* Parameters:\n\t---------\n{specs}\n\t==========\n\n"
                                  )
                column['value'] = procs
            elif key == "governance_processes_d":
                column['value'] = governance_processes

            elif key == "external_references":
                column["value"] = external_references
            elif key == "ref_url":
                if isinstance(external_references, list) and len(external_references) > 0:
                    column["value"] = external_references[0].get('ref_url',"")
            elif key == "url":
                column["value"] = url
            elif key == "guid" and column.get("value") is None:
                column["value"] = element.get("technologyTypeGUID")
            elif key == "qualified_name" and column.get("value") is None:
                column["value"] = element.get("qualifiedName")
            elif key == "display_name" and column.get("value") is None:
                column["value"] = element.get("displayName")
            elif key == "description" and column.get("value") is None:
                column["value"] = element.get("description")

        columns_struct["formats"]["attributes"] = columns_list
        return columns_struct

    def _generate_tech_type_output(
        self,
        elements: dict | list[dict],
        filter_string: Optional[str] = None,
        element_type_name: Optional[str] = None,
        output_format: str = "DICT",
        report_spec: dict | str | None = None,
        **kwargs,
    ) -> str | list[dict]:
        """Generate output for technology types in the specified format."""
        return self._generate_formatted_output(
            elements=elements,
            query_string=filter_string,
            element_type_name=element_type_name or self.TECH_TYPE_ENTITY_LABEL,
            output_format=output_format,
            report_spec=report_spec,
            extract_properties_func=self._extract_tech_type_properties,
            **kwargs,
        )

    def _generate_tech_type_element_output(
        self,
        elements: dict | list[dict],
        filter_string: Optional[str] = None,
        element_type_name: Optional[str] = None,
        output_format: str = "DICT",
        report_spec: dict | str | None = None,
        **kwargs,
    ) -> str | list[dict]:
        """Generate output for technology type elements in the specified format."""
        return self._generate_formatted_output(
            elements=elements,
            query_string=filter_string,
            element_type_name=element_type_name or self.TECH_TYPE_ENTITY_LABEL,
            output_format=output_format,
            report_spec=report_spec,
            extract_properties_func=self._extract_tech_type_element_properties,
            **kwargs,
        )

    def _extract_gov_action_type_properties(self, element: dict, columns_struct: dict) -> dict:
        col_data = populate_columns_from_properties(element, columns_struct)
        columns_list = col_data.get("formats", {}).get("attributes", [])
        header_props = _extract_referenceable_properties(element)
        for column in columns_list:
            key = column.get("key")
            if key in header_props:
                column["value"] = header_props.get(key)
            elif isinstance(key, str) and key.lower() == "guid":
                column["value"] = header_props.get("GUID")
        col_data = get_required_relationships(element, col_data)
        mermaid_val = element.get("mermaidGraph", "") or ""
        for column in columns_list:
            if column.get("key") == "mermaid":
                column["value"] = mermaid_val
                break
        return col_data

    def _generate_gov_action_type_output(
        self,
        elements: dict | list[dict],
        filter_string: Optional[str] = None,
        element_type_name: Optional[str] = None,
        output_format: str = "DICT",
        report_spec: dict | str | None = None,
        **kwargs,
    ) -> str | list[dict]:
        return self._generate_formatted_output(
            elements=elements,
            query_string=filter_string,
            element_type_name=element_type_name or self.GOV_ACTION_TYPE_LABEL,
            output_format=output_format,
            report_spec=report_spec,
            extract_properties_func=self._extract_gov_action_type_properties,
            **kwargs,
        )

    #: The CatalogTarget relationship properties a catalog-target row shows: column key -> Egeria property.
    CATALOG_TARGET_RELATIONSHIP_COLUMNS = {
        "catalog_target_name": "catalogTargetName",
        "metadata_collection_qualified_name": "metadataCollectionQualifiedName",
        "permitted_synchronization": "permittedSynchronization",
        "templates": "templates",
        "metadata_source_qualified_name": "metadataSourceQualifiedName",
        "connection_name": "connectionName",
        "delete_method": "deleteMethod",
        "configuration_properties": "configurationProperties",
    }

    @staticmethod
    def _catalog_target_relationship_properties(element: dict, connector_guid: Optional[str]) -> dict:
        """The CatalogTarget relationshipProperties of the entry in the row's refreshedByConnectors whose
        connector is `connector_guid` (PY-53 Q2). A target is refreshed by several connectors, each with its own
        entry, so the first is never taken; no match (or no connector guid) is {}."""
        if not connector_guid:
            return {}
        for entry in element.get("refreshedByConnectors") or []:
            if not isinstance(entry, dict):
                continue
            related = entry.get("relatedElement") or {}
            if (related.get("elementHeader") or {}).get("guid") == connector_guid:
                return entry.get("relationshipProperties") or {}
        return {}

    def _extract_catalog_target_properties(self, element: dict, columns_struct: dict,
                                           integ_connector_guid: Optional[str] = None) -> dict:
        """A catalog-target row is the TARGET element (get_catalog_targets): its own name, type and description
        come from the row's properties and header; the CatalogTarget relationship properties come from the entry
        of refreshedByConnectors for `integ_connector_guid`."""
        col_data = populate_columns_from_properties(element, columns_struct)
        columns_list = col_data.get("formats", {}).get("attributes", [])
        header_props = _extract_referenceable_properties(element)

        props = element.get('properties') or {}
        header_type = (element.get('elementHeader') or {}).get('type') or {}
        rel_props = self._catalog_target_relationship_properties(element, integ_connector_guid)

        for column in columns_list:
            key = column.get("key")
            if key in self.CATALOG_TARGET_RELATIONSHIP_COLUMNS:
                value = rel_props.get(self.CATALOG_TARGET_RELATIONSHIP_COLUMNS[key])
                column["value"] = "" if value is None else value
            elif key == "target_display_name":
                column["value"] = props.get('displayName') or ""
            elif key == "target_qualified_name":
                column["value"] = props.get('qualifiedName') or ""
            elif key == "target_description":
                column["value"] = props.get('description') or ""
            elif key == "target_type_name":
                column["value"] = header_type.get('typeName') or ""
            elif key in header_props:
                column["value"] = header_props.get(key)
            elif isinstance(key, str) and key.lower() == "guid":
                column["value"] = header_props.get("GUID")

        col_data = get_required_relationships(element, col_data)
        mermaid_val = element.get("mermaidGraph", "") or ""
        for column in columns_list:
            if column.get("key") == "mermaid":
                column["value"] = mermaid_val
                break
        return col_data

    def _generate_catalog_target_output(
        self,
        elements: dict | list[dict],
        filter_string: Optional[str] = None,
        element_type_name: Optional[str] = None,
        output_format: str = "DICT",
        report_spec: dict | str | None = None,
        integ_connector_guid: Optional[str] = None,
        **kwargs,
    ) -> str | list[dict]:
        return self._generate_formatted_output(
            elements=elements,
            query_string=filter_string,
            element_type_name=element_type_name or self.CATALOG_TARGET_LABEL,
            output_format=output_format,
            report_spec=report_spec,
            extract_properties_func=functools.partial(self._extract_catalog_target_properties,
                                                      integ_connector_guid=integ_connector_guid),
            **kwargs,
        )

    def _extract_engine_action_properties(self, element: dict, columns_struct: dict) -> dict:

        col_data = populate_columns_from_properties(element, columns_struct)
        columns_list = col_data.get("formats", {}).get("attributes", [])

        # Normalize actionTargets
        action_targets = element.get('actionTargets', [])
        normalized_targets = []
        for target in (action_targets or []):
            if not isinstance(target, dict):
                normalized_targets.append(target)
                continue
            t_copy = target.copy()
            related_props = t_copy.get('relatedElement', {}).get('properties', {})
            t_copy['target_display_name'] = related_props.get('displayName')
            t_copy['target_qualified_name'] = related_props.get('qualifiedName')
            t_copy['target_description'] = related_props.get('description')
            normalized_targets.append(t_copy)

        # Normalize actionRequestSources
        action_sources = element.get('actionRequestSources', [])
        normalized_sources = []
        for source in (action_sources or []):
            if not isinstance(source, dict):
                normalized_sources.append(source)
                continue
            s_copy = source.copy()
            related_props = s_copy.get('relatedElement', {}).get('properties', {})
            s_copy['source_display_name'] = related_props.get('displayName')
            s_copy['source_qualified_name'] = related_props.get('qualifiedName')
            normalized_sources.append(s_copy)

        header_props = _extract_referenceable_properties(element)
        for col in columns_list:
            key = col.get("key")
            if key in header_props:
                col["value"] = header_props.get(key)
            elif isinstance(key, str) and key.lower() == "guid":
                col["value"] = header_props.get("GUID")
            elif key == "action_targets":
                col["value"] = normalized_targets
            elif key == "action_request_sources":
                col["value"] = normalized_sources

        # EngineAction specifics: status, process_name, received_guards, completion_guards, request_type
        status = (
            element.get("properties", {}).get("status")
            or element.get("elementProperties", {}).get("status")
            or element.get("status")
        )
        process_name = (
            element.get("properties", {}).get("processName")
            or element.get("elementProperties", {}).get("processName")
            or element.get("processName")
        )
        req_type = (
            element.get("properties", {}).get("requestType")
            or element.get("elementProperties", {}).get("requestType")
            or element.get("requestType")
        )
        rec_guards = element.get("receivedGuards") or element.get("received_guards") or []
        comp_guards = element.get("completionGuards") or element.get("completion_guards") or []
        # assign to columns if present
        for col in columns_list:
            key = col.get("key")
            if key == "status":
                col["value"] = status
            elif key in ("process_name", "processName"):
                col["value"] = process_name
            elif key in ("request_type", "requestType"):
                col["value"] = req_type
            elif key in ("received_guards", "receivedGuards"):
                col["value"] = ", ".join(map(str, rec_guards)) if isinstance(rec_guards, list) else rec_guards
            elif key in ("completion_guards", "completionGuards"):
                col["value"] = ", ".join(map(str, comp_guards)) if isinstance(comp_guards, list) else comp_guards
        col_data = get_required_relationships(element, col_data)
        mermaid_val = element.get("mermaidGraph", "") or ""
        for col in columns_list:
            if col.get("key") == "mermaid":
                col["value"] = mermaid_val
                break
        return col_data

    def _generate_engine_action_output(
        self,
        elements: dict | list[dict],
        filter_string: Optional[str] = None,
        element_type_name: Optional[str] = None,
        output_format: str = "DICT",
        report_spec: dict | str | None = None,
        **kwargs,
    ) -> str | list[dict]:
        return self._generate_formatted_output(
            elements=elements,
            query_string=filter_string,
            element_type_name=element_type_name or self.ENGINE_ACTION_LABEL,
            output_format=output_format,
            report_spec=report_spec,
            extract_properties_func=self._extract_engine_action_properties,
            **kwargs,
        )

    def _extract_gov_action_process_properties(self, element: dict, columns_struct: dict) -> dict:
        col_data = populate_columns_from_properties(element, columns_struct)
        columns_list = col_data.get("formats", {}).get("attributes", [])

        # Normalize governanceActionSteps
        action_steps = element.get('governanceActionSteps', [])
        normalized_steps = []
        for step in (action_steps or []):
            if not isinstance(step, dict):
                normalized_steps.append(step)
                continue
            s_copy = step.copy()
            # If steps have relatedElements (e.g. the GovernanceActionType), namespace them
            related_props = s_copy.get('relatedElement', {}).get('properties', {})
            s_copy['step_display_name'] = s_copy.get('displayName') # step's own name
            s_copy['type_display_name'] = related_props.get('displayName') # type it's based on
            normalized_steps.append(s_copy)

        header_props = _extract_referenceable_properties(element)
        for col in columns_list:
            key = col.get("key")
            if key in header_props:
                col["value"] = header_props.get(key)
            elif isinstance(key, str) and key.lower() == "guid":
                col["value"] = header_props.get("GUID")
            elif key == "governance_action_steps":
                col["value"] = normalized_steps

        # GAP specifics: processStatus, elementTypeName, stepCount
        proc_status = (
            element.get("properties", {}).get("processStatus")
            or element.get("elementProperties", {}).get("processStatus")
            or element.get("processStatus")
        )
        step_count = (
            element.get("properties", {}).get("stepCount")
            or element.get("elementProperties", {}).get("stepCount")
            or element.get("stepCount")
        )
        for col in columns_list:
            key = col.get("key")
            if key in ("process_status", "processStatus"):
                col["value"] = proc_status
            elif key == "stepCount":
                col["value"] = step_count
        col_data = get_required_relationships(element, col_data)
        mermaid_val = element.get("mermaidGraph", "") or ""
        for col in columns_list:
            if col.get("key") == "mermaid":
                col["value"] = mermaid_val
                break
        return col_data

    def _generate_gov_action_process_output(
        self,
        elements: dict | list[dict],
        filter_string: Optional[str] = None,
        element_type_name: Optional[str] = None,
        output_format: str = "DICT",
        report_spec: dict | str | None = None,
        **kwargs,
    ) -> str | list[dict]:
        return self._generate_formatted_output(
            elements=elements,
            query_string=filter_string,
            element_type_name=element_type_name or self.GOV_ACTION_PROCESS_LABEL,
            output_format=output_format,
            report_spec=report_spec,
            extract_properties_func=self._extract_gov_action_process_properties,
            **kwargs,
        )

    async def _async_create_elem_from_template(self, body: Optional[dict | TemplateRequestBody] = None) -> str:
        """Create a new metadata element from a template.  Async version.
        Parameters
        ----------
        body : str
            The json body used to instantiate the template.

        Returns
        -------
        Response
           The guid of the resulting element

        Raises
        ------
        PyegeriaException
        Notes
        -----
        See also: https://egeria-project.org/features/templated-cataloguing/overview/
        The full description of the body is shown below:
           {
             "metadataElementSubtypeName" : "",
             "replacementClassifications" : {},
             "anchorGUID" : "",
             "isOwnAnchor" : "",
             "effectiveFrom" : "",
             "effectiveTo" : "",
             "templateGUID" : "",
             "replacementProperties" : {},
             "placeholderPropertyValues" : {
               "placeholderPropertyName1" : "placeholderPropertyValue1",
               "placeholderPropertyName2" : "placeholderPropertyValue2"
             },
             "parentGUID" : "",
             "parentRelationshipTypeName" : "",
             "parentRelationshipProperties" : "",
             "parentAtEnd1" : "",
             "effectiveTime" : ""
           }
        """

        url = f"{self.ref_curation_command_base}/catalog-templates/new-element"
        return await self._async_create_element_from_template(url, body)

    def create_elem_from_template(self, body: Optional[dict | TemplateRequestBody] = None) -> str:
        """Create a new metadata element from a template.  Async version.
        Parameters
        ----------
        body : str
             The json body used to instantiate the template.


        Returns
        -------
        Response
            The guid of the resulting element

         Raises
         ------
         PyegeriaInvalidParameterException
         PyegeriaAPIException
         PyegeriaUnauthorizedException

         Notes
         -----
         See also: https://egeria-project.org/features/templated-cataloguing/overview/
         The full description of the body is shown below:
             {
               "metadataElementSubtypeName" : "",
               "replacementClassifications" : {},
               "anchorGUID" : "",
               "isOwnAnchor" : "",
               "effectiveFrom" : "",
               "effectiveTo" : "",
               "templateGUID" : "",
               "replacementProperties" : {},
               "placeholderPropertyValues" : {
                 "placeholderPropertyName1" : "placeholderPropertyValue1",
                 "placeholderPropertyName2" : "placeholderPropertyValue2"
               },
               "parentGUID" : "",
               "parentRelationshipTypeName" : "",
               "parentRelationshipProperties" : "",
               "parentAtEnd1" : "",
               "effectiveTime" : ""
             }
        """
        response = run_sync(
            self._async_create_elem_from_template(body)
        )
        return response

    async def _async_check_catalog_template(self, technology_type: str, template_guid: str) -> None:
        """Confirm that the named catalog template is registered for the technology type on this server.

        Reads the technology type report (technology-types/by-name) and looks for template_guid among its
        catalogTemplates; it never falls back to another template. A missing technology type or template raises
        PyegeriaException naming the technology type and the Egeria release that adds the template.
        """
        details = await self._async_get_tech_type_detail(technology_type)
        registered = []
        if isinstance(details, dict):
            for template in details.get("catalogTemplates") or []:
                header = ((template or {}).get("relatedElement") or {}).get("elementHeader") or {}
                registered.append(header.get("guid"))
        if template_guid not in registered:
            raise PyegeriaException(
                response=f"The '{technology_type}' catalog template {template_guid} is not registered on this "
                         f"Egeria server: creating a '{technology_type}' element from it needs Egeria 6.4+ "
                         f"(generic asset templates). Nothing was created.",
                context={"technology_type": technology_type, "template_guid": template_guid,
                         "reason": "catalog template not registered for the technology type"},
            )

    async def _async_create_element_from_generic_template(self, technology_type: str, template_guid: str,
                                                          placeholder_property_values: dict, *,
                                                          parent_guid: Optional[str] = None,
                                                          parent_relationship_type_name: Optional[str] = None,
                                                          parent_relationship_properties: Optional[dict] = None,
                                                          parent_at_end1: Optional[bool] = None,
                                                          anchor_guid: Optional[str] = None,
                                                          is_own_anchor: Optional[bool] = None,
                                                          anchor_scope_guids: Optional[list] = None,
                                                          effective_from: Optional[str] = None,
                                                          effective_to: Optional[str] = None,
                                                          external_source_guid: Optional[str] = None,
                                                          external_source_name: Optional[str] = None,
                                                          replacement_properties: Optional[dict] = None,
                                                          deep_copy: Optional[bool] = None) -> str:
        """Create an element from one of Egeria's generic asset templates. Async version.

        Parameters
        ----------
        technology_type : str
            The technology type the template is linked to, for example "Data Store".
        template_guid : str
            The template's fixed GUID. It must be among the technology type's catalog templates on the server;
            otherwise PyegeriaException is raised before the create is sent ("needs Egeria 6.4+").
        placeholder_property_values : dict
            Every placeholder to send. A None value is sent as JSON null, not dropped and not turned into "":
            the body is built as a TemplateRequestBody and sent through model_dump_json(exclude_none=True), which
            drops None fields of the model but keeps None values inside this dict. Neither body_slimmer nor
            _placeholder_values is used.
        parent_guid, parent_relationship_type_name, parent_relationship_properties, parent_at_end1 : optional
            Link the new element to a parent in the same request (TemplateRequestBody parentGUID,
            parentRelationshipTypeName, parentRelationshipProperties, parentAtEnd1). parent_relationship_properties
            is a typed RelationshipProperties dict (with its "class"); a raw dict is refused by Egeria.
        anchor_guid, is_own_anchor, anchor_scope_guids : optional
            The new element's anchor (anchorGUID, isOwnAnchor, anchorScopeGUIDs).
        effective_from, effective_to : optional
            When the new element is effective (ISO 8601).
        external_source_guid, external_source_name : optional
            The external source that owns the new element.
        replacement_properties : optional
            A typed properties dict (with its "class", for example "SoftwareServerProperties") laid over the
            template's own values, qualifiedName included. It changes the new element only: an endpoint, connection
            or capability the template makes with it keeps the name made from the placeholders.
            If an element of the same type already has the qualified name, Egeria returns its GUID and changes
            nothing.
        deep_copy : optional
            False makes the element alone, without the endpoint, connection and capability its template has.
            Egeria's default is True.
        Each of these is sent only when given (not None); left out, Egeria uses its own default.

        Returns
        -------
        str
            The GUID of the new element.

        Raises
        ------
        PyegeriaException
            If the template is not registered for the technology type, or the create fails.
        """
        await self._async_check_catalog_template(technology_type, template_guid)
        options = {"parent_guid": parent_guid, "parent_relationship_type_name": parent_relationship_type_name,
                   "parent_relationship_properties": parent_relationship_properties,
                   "parent_at_end_1": parent_at_end1, "anchor_guid": anchor_guid, "is_own_anchor": is_own_anchor,
                   "anchor_scope_guids": anchor_scope_guids, "effective_from": effective_from,
                   "effective_to": effective_to, "external_source_guid": external_source_guid,
                   "external_source_name": external_source_name, "replacement_properties": replacement_properties,
                   "deep_copy": deep_copy}
        body = TemplateRequestBody(class_="TemplateRequestBody", template_guid=template_guid,
                                   placeholder_property_values=dict(placeholder_property_values),
                                   **{k: v for k, v in options.items() if v is not None})
        json_body = body.model_dump_json(exclude_none=True)
        url = f"{self.ref_curation_command_base}/catalog-templates/new-element"
        response = await self._async_make_request("POST", url, json_body, is_json=True)
        return response.json().get("guid")

    def create_element_from_generic_template(self, technology_type: str, template_guid: str,
                                             placeholder_property_values: dict, **options) -> str:
        """Create an element from one of Egeria's generic asset templates.

        See _async_create_element_from_generic_template for the parameters (including the optional parent,
        anchor, effectivity, external source, replacement property and deep copy keywords) and the null handling.
        """
        return run_sync(self._async_create_element_from_generic_template(technology_type, template_guid,
                                                                         placeholder_property_values, **options))

    async def _async_update_element_from_template(self, element_guid: str, template_guid: str,
                                                  placeholder_property_values: Optional[dict] = None,
                                                  merge_update: bool = True,
                                                  merge_classifications: bool = True,
                                                  properties: Optional[dict] = None) -> None:
        """Update an existing element from a catalog template (odpi/egeria #9498, Egeria 6.4+). Async version.

        POST .../automated-curation/catalog-templates/{template_guid}/update-element/{element_guid} with an
        UpdateWithTemplateRequestBody. The template's placeholders are replaced by placeholder_property_values and
        the result is copied to the element, which keeps its own qualified name.

        Parameters
        ----------
        element_guid : str
            The element to update.
        template_guid : str
            The catalog template whose properties and classifications are copied.
        placeholder_property_values : dict, optional
            Placeholder name to value. The dict is sent exactly as given (no body_slimmer):
            - a placeholder left out of the dict leaves the template property that uses it uncopied, so the element
              keeps its own value (or has none when merge_update is False);
            - a placeholder sent with None (JSON null) removes the property it fills from the element, even when
              merge_update is True;
            - a placeholder sent with "" sets the property to the empty string.
        merge_update : bool, default True
            True merges the template's properties into the element's; False replaces them.
        merge_classifications : bool, default True
            True merges the template's classifications with the element's; False replaces them.
        properties : dict, optional
            A typed properties dict (with its "class") laid over the template's values. additionalProperties
            replaces the element's whole map. Leave qualifiedName out: Egeria would rename the element.

        Raises
        ------
        PyegeriaException
            If the request fails, or the body has a key Egeria would not read.
        """
        from pyegeria.core.egeria_6_4_bodies import checked_body
        validate_guid(element_guid)
        validate_guid(template_guid)
        body = {"class": "UpdateWithTemplateRequestBody", "mergeUpdate": merge_update,
                "mergeClassifications": merge_classifications}
        if placeholder_property_values is not None:
            body["placeholderPropertyValues"] = dict(placeholder_property_values)
        if properties is not None:
            body["properties"] = dict(properties)
        json_body = checked_body(body, "update_element_from_template",
                                 request_class="UpdateWithTemplateRequestBody", required=True)
        url = (f"{self.ref_curation_command_base}/catalog-templates/{template_guid}/update-element/"
               f"{element_guid}")
        await self._async_make_request("POST", url, json_body, is_json=True)

    def update_element_from_template(self, element_guid: str, template_guid: str,
                                     placeholder_property_values: Optional[dict] = None,
                                     merge_update: bool = True, merge_classifications: bool = True,
                                     properties: Optional[dict] = None) -> None:
        """Update an existing element from a catalog template (Egeria 6.4+).

        See _async_update_element_from_template for the parameters and how a placeholder that is left out, null
        or "" is handled.
        """
        return run_sync(self._async_update_element_from_template(element_guid, template_guid,
                                                                 placeholder_property_values, merge_update,
                                                                 merge_classifications, properties))

    async def _async_update_element_from_generic_template(self, technology_type: str, template_guid: str,
                                                          element_guid: str, placeholder_property_values: dict,
                                                          merge_update: bool = True,
                                                          properties: Optional[dict] = None) -> None:
        """Update an element from one of Egeria's generic asset templates. Async version.

        First checks, as the create does, that template_guid is among the technology type's catalog templates on
        this server; if not, raises PyegeriaException ("needs Egeria 6.4+") and sends no update. Then calls
        _async_update_element_from_template with placeholder_property_values and properties exactly as given.
        """
        await self._async_check_catalog_template(technology_type, template_guid)
        await self._async_update_element_from_template(element_guid, template_guid, placeholder_property_values,
                                                       merge_update=merge_update, properties=properties)

    def update_element_from_generic_template(self, technology_type: str, template_guid: str, element_guid: str,
                                             placeholder_property_values: dict, merge_update: bool = True,
                                             properties: Optional[dict] = None) -> None:
        """Update an element from one of Egeria's generic asset templates (Egeria 6.4+).

        See _async_update_element_from_generic_template.
        """
        return run_sync(self._async_update_element_from_generic_template(technology_type, template_guid,
                                                                         element_guid, placeholder_property_values,
                                                                         merge_update, properties))

    @staticmethod
    def _placeholder_values(values: dict) -> dict:
        """ISSUE-160: Egeria stores an unsent template placeholder as the literal ~{name}~, and body_slimmer
        drops None values, so send "" for any placeholder the caller left unset."""
        return {k: ("" if v is None else v) for k, v in values.items()}

    async def _async_create_secrets_store_element_from_template(
            self,
            file_path_name: str,
            file_name: str,
            description: str,
            version_identifier: str,
            file_system_name: Optional[str] = "",
            file_type: str = "Open Metadata Secrets Store File",
            file_extension: str = "omsecrets",
            file_encoding: str = "YAML",
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a YAML File Secrets Collection element from a template. Async version.

        Parameters
        ----------
        file_path_name : str
            Full path name of the secrets store file,
            e.g. ``secrets/mySecrets.omsecrets``.
        file_name : str
            File name without enclosing directory names,
            e.g. ``mySecrets.omsecrets``.
        description : str
            A description of the secrets store.
        version_identifier : str
            Version identifier, e.g. ``V1.0``.
        file_system_name : str, optional
            Name of the file system the secrets store file is hosted on.
        file_type : str, optional
            The type of the secrets store file.
            Defaults to ``"Open Metadata Secrets Store File"``.
        file_extension : str, optional
            File extension of the secrets store file.
            Defaults to ``"omsecrets"``.
        file_encoding : str, optional
            Encoding of the secrets store file.
            Defaults to ``"YAML"``.
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the newly created secrets store element.

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        See: https://egeria-project.org/features/templated-cataloguing/overview/

        The template is looked up by the technology type name
        ``"YAML File Secrets Collection"``.  The equivalent manual body is:

        ```json
        {
          "templateGUID": "130d819e-e17d-46bf-bfea-d09d862e341f",
          "isOwnAnchor": true,
          "placeholderPropertyValues": self._placeholder_values({
            "fileSystemName": "",
            "filePathName": "secrets/mySecrets.omsecrets",
            "fileName": "mySecrets.omsecrets",
            "description": "Add description",
            "fileType": "Open Metadata Secrets Store File",
            "fileExtension": "omsecrets",
            "fileEncoding": "YAML",
            "versionIdentifier": "V1.0"
          })
        }
        ```
        """
        template_guid = await self._async_get_template_guid_for_technology_type(
            "YAML File Secrets Collection"
        )
        body = {
            "class": "TemplateRequestBody",
            "templateGUID": template_guid,
            "isOwnAnchor": True,
            "replacementProperties": replacement_properties,
            "placeholderPropertyValues": {
                "fileSystemName": file_system_name,
                "filePathName": file_path_name,
                # ISSUE-160: the template's endpoint address is ~{fileAddress}~.
                "fileAddress": file_path_name,
                "deployedImplementationType": "YAML File Secrets Collection",
                "fileName": file_name,
                "description": description,
                "fileType": file_type,
                "fileExtension": file_extension,
                "fileEncoding": file_encoding,
                "versionIdentifier": version_identifier
            }
        }
        body_s = body_slimmer(body)
        return await self._async_create_elem_from_template(body_s)

    def create_secrets_store_element_from_template(
            self,
            file_path_name: str,
            file_name: str,
            description: str,
            version_identifier: str,
            file_system_name: Optional[str] = "",
            file_type: str = "Open Metadata Secrets Store File",
            file_extension: str = "omsecrets",
            file_encoding: str = "YAML",
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a YAML File Secrets Collection element from a template.

        Parameters
        ----------
        file_path_name : str
            Full path name of the secrets store file,
            e.g. ``secrets/mySecrets.omsecrets``.
        file_name : str
            File name without enclosing directory names,
            e.g. ``mySecrets.omsecrets``.
        description : str
            A description of the secrets store.
        version_identifier : str
            Version identifier, e.g. ``V1.0``.
        file_system_name : str, optional
            Name of the file system the secrets store file is hosted on.
        file_type : str, optional
            The type of the secrets store file.
            Defaults to ``"Open Metadata Secrets Store File"``.
        file_extension : str, optional
            File extension of the secrets store file.
            Defaults to ``"omsecrets"``.
        file_encoding : str, optional
            Encoding of the secrets store file.
            Defaults to ``"YAML"``.
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the newly created secrets store element.

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        See: https://egeria-project.org/features/templated-cataloguing/overview/

        The template is looked up by the technology type name
        ``"YAML File Secrets Collection"``.  The equivalent manual body is:

        ```json
        {
          "templateGUID": "130d819e-e17d-46bf-bfea-d09d862e341f",
          "isOwnAnchor": true,
          "placeholderPropertyValues": {
            "fileSystemName": "",
            "filePathName": "secrets/mySecrets.omsecrets",
            "fileName": "mySecrets.omsecrets",
            "description": "Add description",
            "fileType": "Open Metadata Secrets Store File",
            "fileExtension": "omsecrets",
            "fileEncoding": "YAML",
            "versionIdentifier": "V1.0"
          }
        }
        ```
        """
        response = run_sync(
            self._async_create_secrets_store_element_from_template(
                file_path_name, file_name, description, version_identifier,
                file_system_name, file_type, file_extension, file_encoding,
                replacement_properties=replacement_properties,
            )
        )
        return response

    async def _async_create_kafka_server_element_from_template(
            self,
            kafka_server: str,
            host_name: str,
            port: str,
            description: Optional[str] = None,
            resource_name: Optional[str] = None,
            version: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Kafka server element from a template. Async version.

        Parameters
        ----------
        kafka_server : str
            The name of the Kafka server.

        host_name : str
            The host name of the Kafka server.

        port : str
            The port number of the Kafka server.

        description: str, opt
            A description of the Kafka server.
        resource_name : str, optional
            Technical identifier for the element (the template's resourceName). Defaults to the element's name.
        version : str, optional
            Version identifier for the element.
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the Kafka server element.
        """
        template_guid = await self._async_get_template_guid_for_technology_type(ELEMENT_TEMPLATE_TECHNOLOGY["kafka_server"])
        body = {
            "class": "TemplateRequestBody",
            "templateGUID": template_guid,
            "isOwnAnchor": True,
            "replacementProperties": replacement_properties,
            "placeholderPropertyValues": self._placeholder_values({
                "serverName": kafka_server,
                "hostIdentifier": host_name,
                "portNumber": port,
                "description": description,
                "resourceName": resource_name or kafka_server,
                "versionIdentifier": version,
            }),
        }
        body_s = body_slimmer(body)
        return await self._async_create_elem_from_template(body_s)

    def create_kafka_server_element_from_template(
            self,
            kafka_server: str,
            host_name: str,
            port: str,
            description: Optional[str] = None,
            resource_name: Optional[str] = None,
            version: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Kafka server element from a template.

        Parameters
        ----------
        kafka_server : str
            The name of the Kafka server.

        host_name : str
            The host name of the Kafka server.

        port : str
            The port number of the Kafka server.

        description: str, opt
            A description of the Kafka server.
        resource_name : str, optional
            Technical identifier for the element (the template's resourceName). Defaults to the element's name.
        version : str, optional
            Version identifier for the element.
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the Kafka server element.
        """
        response = run_sync(
            self._async_create_kafka_server_element_from_template(
                kafka_server, host_name, port, description,

                resource_name=resource_name,

                version=version,
                replacement_properties=replacement_properties,
            )
        )
        return response

    async def _async_create_csv_data_file_element_from_template(
            self,
            file_name: str,
            file_type: str,
            file_path_name: str,
            version_identifier: str,
            file_encoding: str = "UTF-8",
            file_extension: str = "csv",
            file_system_name: Optional[str] = None,
            description: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a CSV file element from a template. Async version.

        Parameters
        ----------
        file_name : str
            The name of the Kafka server.
        file_type : str
            The host name of the Kafka server.
        file_path_name : str
            The port number of the Kafka server.
        version_identifier : str
            The version identifier of the CSV file..
        file_encoding: str, opt, default UTF-8
            The encoding of the CSV file.
        file_extension: str, opt, default is CSV
            File extension of the CSV file.
        file_system_name: str, opt
            Name of the file system the CSV file is hosted on.
        description: str, opt
            A description of the CSV file..
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the CSV File element.
        """
        template_guid = await self._async_get_template_guid_for_technology_type("CSV Data File")
        body = {
            "class": "TemplateRequestBody",
            "templateGUID": template_guid,
            "isOwnAnchor": True,
            "replacementProperties": replacement_properties,
            "placeholderPropertyValues": self._placeholder_values({
                "fileName": file_name,
                "fileType": file_type,
                "filePathName": file_path_name,
                # ISSUE-160: the template's endpoint address is ~{fileAddress}~.
                "fileAddress": file_path_name,
                "deployedImplementationType": "CSV Data File",
                "versionIdentifier": version_identifier,
                "fileEncoding": file_encoding,
                "fileExtension": file_extension,
                "fileSystemName": file_system_name,
                "description": description
            }),
        }
        body_s = body_slimmer(body)
        return await self._async_create_elem_from_template(body_s)

    def create_csv_data_file_element_from_template(
            self,
            file_name: str,
            file_type: str,
            file_path_name: str,
            version_identifier: str,
            file_encoding: str = "UTF-8",
            file_extension: str = "csv",
            file_system_name: Optional[str] = None,
            description: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a CSV file element from a template. Async version.

        Parameters
        ----------
        file_name : str
            The name of the Kafka server.
        file_type : str
            The host name of the Kafka server.
        file_path_name : str
            The port number of the Kafka server.
        version_identifier : str
            The version identifier of the CSV file..
        file_encoding: str, opt, default UTF-8
            The encoding of the CSV file.
        file_extension: str, opt, default is CSV
            File extension of the CSV file.
        file_system_name: str, opt
            Name of the file system the CSV file is hosted on.
        description: str, opt
            A description of the CSV file..
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the CSV File element.
        """
        response = run_sync(
            self._async_create_csv_data_file_element_from_template(
                file_name, file_type, file_path_name, version_identifier,
                file_encoding, file_extension, file_system_name, description,
                replacement_properties=replacement_properties,
            )
        )
        return response

    async def _async_get_create_csv_data_file_element_from_template(
            self,
            file_name: str,
            file_type: str,
            file_path_name: str,
            version_identifier: str,
            file_encoding: str = "UTF-8",
            file_extension: str = "csv",
            file_system_name: Optional[str] = None,
            description: Optional[str] = None,
            **kwargs,
    ) -> str:
        """Create a CSV file element from a template if it doesn't exist. If it does exist,
           the guid will be returned. Async version.

        Parameters
        ----------
        file_name : str
            The name of the Kafka server.
        file_type : str
            The host name of the Kafka server.
        file_path_name : str
            The port number of the Kafka server.
        version_identifier : str
            The version identifier of the CSV file..
        file_encoding: str, opt, default UTF-8
            The encoding of the CSV file.
        file_extension: str, opt, default is CSV
            File extension of the CSV file.
        file_system_name: str, opt
            Name of the file system the CSV file is hosted on.
        description: str, opt
            A description of the CSV file..
        **kwargs : Any
            Additional keyword arguments to pass to the creation request.


        Returns
        -------
        str
            The GUID of the CSV File element.
        """
        template_guid = await self._async_get_template_guid_for_technology_type("CSV Data File")
        body = {
            "class": "TemplateRequestBody",
            "templateGUID": template_guid,
            "isOwnAnchor": True,
            "allowRetrieve": True,
            "placeholderPropertyValues": self._placeholder_values({
                "fileName": file_name,
                "fileType": file_type,
                "filePathName": file_path_name,
                # ISSUE-160: the template's endpoint address is ~{fileAddress}~.
                "fileAddress": file_path_name,
                "deployedImplementationType": "CSV Data File",
                "versionIdentifier": version_identifier,
                "fileEncoding": file_encoding,
                "fileExtension": file_extension,
                "fileSystemName": file_system_name,
                "description": description
            }),
            **kwargs,
        }
        body_s = body_slimmer(body)
        return await self._async_create_elem_from_template(body_s)

    def get_create_csv_data_file_element_from_template(
            self,
            file_name: str,
            file_type: str,
            file_path_name: str,
            version_identifier: str,
            file_encoding: str = "UTF-8",
            file_extension: str = "csv",
            file_system_name: Optional[str] = None,
            description: Optional[str] = None,
            **kwargs,
    ) -> str:
        """Create a CSV file element from a template if it doesn't exist. If it does exist,
           the guid will be returned.

        Parameters
        ----------
        file_name : str
            The name of the Kafka server.
        file_type : str
            The host name of the Kafka server.
        file_path_name : str
            The port number of the Kafka server.
        version_identifier : str
            The version identifier of the CSV file..
        file_encoding: str, opt, default UTF-8
            The encoding of the CSV file.
        file_extension: str, opt, default is CSV
            File extension of the CSV file.
        file_system_name: str, opt
            Name of the file system the CSV file is hosted on.
        description: str, opt
            A description of the CSV file..
        **kwargs : Any
            Additional keyword arguments to pass to the creation request.

        Returns
        -------
        str
            The GUID of the CSV File element.
        """
        response = run_sync(
            self._async_get_create_csv_data_file_element_from_template(
                file_name,
                file_type,
                file_path_name,
                version_identifier,
                file_encoding,
                file_extension,
                file_system_name,
                description,
                **kwargs,
            )
        )
        return response

    async def _async_create_postgres_server_element_from_template(
            self,
            postgres_server: str,
            host_name: str,
            port: str,
            db_user: Optional[str] = None,
            db_pwd: Optional[str] = None,
            description: Optional[str] = None,
            secrets_store_path_name: Optional[str] = None,
            secrets_collection_name: Optional[str] = None,
            version: Optional[str] = None,
            resource_name: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Postgres server element from a template. Async version.

        Parameters
        ----------
        postgres_server : str
            The name of the Postgres server.

        host_name : str
            The host name of the Postgres server.

        port : str
            The port number of the Postgres server.

        db_user: str
            User name to connect to the database

        db_pwd: str
            User password to connect to the database

        description: str, opt
            A description of the element.
        secrets_store_path_name : str, optional
            Path name of the secrets store file holding the connection's credentials (secretsStorePathName).
        secrets_collection_name : str, optional
            Name of the secrets collection in that store (secretsCollectionName).
        version : str, optional
            Version identifier for the element.
        resource_name : str, optional
            Technical identifier for the element (the template's resourceName). Defaults to the element's name.
        db_user, db_pwd : str, optional
            Deprecated and ignored (ISSUE-160): the templates now take credentials from a secrets store.
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the Postgres server element.
        """
        if db_user is not None or db_pwd is not None:
            # ISSUE-160: Egeria's Postgres templates take credentials from a secrets store
            # (secretsStorePathName / secretsCollectionName); databaseUserId / databasePassword
            # are no longer template placeholders, so these values are not sent.
            warnings.warn("db_user and db_pwd are deprecated and ignored; pass secrets_store_path_name "
                          "and secrets_collection_name instead (ISSUE-160)", DeprecationWarning, stacklevel=2)
        template_guid = await self._async_get_template_guid_for_technology_type(ELEMENT_TEMPLATE_TECHNOLOGY["postgres_server"])

        body = {
            "class": "TemplateRequestBody",
            "templateGUID": template_guid,
            "isOwnAnchor": True,
            "replacementProperties": replacement_properties,
            "placeholderPropertyValues": self._placeholder_values({
                "serverName": postgres_server,
                "hostIdentifier": host_name,
                "portNumber": port,
                "description": description,
                "secretsStorePathName": secrets_store_path_name,
                "secretsCollectionName": secrets_collection_name,
                "resourceName": resource_name or postgres_server,
                "versionIdentifier": version,
            }),
        }
        body_s = body_slimmer(body)
        return await self._async_create_elem_from_template(body_s)

    def create_postgres_server_element_from_template(
            self,
            postgres_server: str,
            host_name: str,
            port: str,
            db_user: Optional[str] = None,
            db_pwd: Optional[str] = None,
            description: Optional[str] = None,
            secrets_store_path_name: Optional[str] = None,
            secrets_collection_name: Optional[str] = None,
            version: Optional[str] = None,
            resource_name: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Postgres server element from a template.

        Parameters
        ----------
        postgres_server : str
            The name of the Postgres server.

        host_name : str
            The host name of the Postgres server.

        port : str
            The port number of the Postgres server.



        description: str, opt
            A description of the elementr.

        db_user: str
            User name to connect to the database

        db_pwd: str
            User password to connect to the database
        secrets_store_path_name : str, optional
            Path name of the secrets store file holding the connection's credentials (secretsStorePathName).
        secrets_collection_name : str, optional
            Name of the secrets collection in that store (secretsCollectionName).
        version : str, optional
            Version identifier for the element.
        resource_name : str, optional
            Technical identifier for the element (the template's resourceName). Defaults to the element's name.
        db_user, db_pwd : str, optional
            Deprecated and ignored (ISSUE-160): the templates now take credentials from a secrets store.
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the Postgres server element.
        """
        response = run_sync(
            self._async_create_postgres_server_element_from_template(
                postgres_server, host_name, port, db_user, db_pwd, description,

                secrets_store_path_name=secrets_store_path_name,

                secrets_collection_name=secrets_collection_name,

                version=version,

                resource_name=resource_name,
                replacement_properties=replacement_properties,
            )
        )
        return response

    async def _async_create_postgres_database_element_from_template(
            self,
            postgres_database: str,
            server_name: str,
            host_identifier: str,
            port: str,
            db_user: Optional[str] = None,
            db_pwd: Optional[str] = None,
            description: Optional[str] = None,
            secrets_store_path_name: Optional[str] = None,
            secrets_collection_name: Optional[str] = None,
            version: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Postgres database element from a template. Async version.

        Parameters
        ----------
        postgres_database : str
            The name of the Postgres database.
        server_name : str
            The server name of the Postgres server.
        host_identifier: str
            The host IP address or domain name.
        port : str
            The port number of the Postgres server.
        db_user: str
            User name to connect to the database
        db_pwd: str
            User password to connect to the database
        description: str, opt
            A description of the element.
        secrets_store_path_name : str, optional
            Path name of the secrets store file holding the connection's credentials (secretsStorePathName).
        secrets_collection_name : str, optional
            Name of the secrets collection in that store (secretsCollectionName).
        version : str, optional
            Version identifier for the element.
        db_user, db_pwd : str, optional
            Deprecated and ignored (ISSUE-160): the templates now take credentials from a secrets store.
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the Postgres database element.
        """
        if db_user is not None or db_pwd is not None:
            # ISSUE-160: Egeria's Postgres templates take credentials from a secrets store
            # (secretsStorePathName / secretsCollectionName); databaseUserId / databasePassword
            # are no longer template placeholders, so these values are not sent.
            warnings.warn("db_user and db_pwd are deprecated and ignored; pass secrets_store_path_name "
                          "and secrets_collection_name instead (ISSUE-160)", DeprecationWarning, stacklevel=2)
        template_guid = await self._async_get_template_guid_for_technology_type(ELEMENT_TEMPLATE_TECHNOLOGY["postgres_database"])

        body = {
            "class": "TemplateRequestBody",
            "templateGUID": template_guid,
            "isOwnAnchor": True,
            "replacementProperties": replacement_properties,
            "placeholderPropertyValues": self._placeholder_values({
                "databaseName": postgres_database,
                "serverName": server_name,
                "hostIdentifier": host_identifier,
                "portNumber": port,
                "description": description,
                "secretsStorePathName": secrets_store_path_name,
                "secretsCollectionName": secrets_collection_name,
                "versionIdentifier": version,
                # ISSUE-160: the database template's description placeholder is databaseDescription.
                "databaseDescription": description,
            }),
        }
        body_s = body_slimmer(body)
        response = await self._async_create_elem_from_template(body_s)
        return str(response)

    def create_postgres_database_element_from_template(
            self,
            postgres_database: str,
            server_name: str,
            host_identifier: str,
            port: str,
            db_user: Optional[str] = None,
            db_pwd: Optional[str] = None,
            description: Optional[str] = None,
            secrets_store_path_name: Optional[str] = None,
            secrets_collection_name: Optional[str] = None,
            version: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Postgres database element from a template. Async version.

        Parameters
        ----------
        postgres_database : str
            The name of the Postgres database.
        server_name : str
            The server name of the Postgres server.
        host_identifier: str
            The host IP address or domain name.
        port : str
            The port number of the Postgres server.
        db_user: str
            User name to connect to the database
        db_pwd: str
            User password to connect to the database
        description: str, opt
            A description of the element.
        secrets_store_path_name : str, optional
            Path name of the secrets store file holding the connection's credentials (secretsStorePathName).
        secrets_collection_name : str, optional
            Name of the secrets collection in that store (secretsCollectionName).
        version : str, optional
            Version identifier for the element.
        db_user, db_pwd : str, optional
            Deprecated and ignored (ISSUE-160): the templates now take credentials from a secrets store.
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the Postgres database element.
        """
        response = run_sync(
            self._async_create_postgres_database_element_from_template(
                postgres_database,
                server_name,
                host_identifier,
                port,
                db_user,
                db_pwd,
                description,

                secrets_store_path_name=secrets_store_path_name,

                secrets_collection_name=secrets_collection_name,

                version=version,
                replacement_properties=replacement_properties,
            )
        )
        return response

    async def _async_create_folder_element_from_template(
            self,
            path_name: str,
            folder_name: str,
            file_system: str,
            description: Optional[str] = None,
            version: Optional[str] = None,
            is_own_anchor: bool = True,
            initial_classifications: Optional[dict] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a File folder element from a template.
        Async version.

        Parameters
        ----------
        path_name : str
            The path including the folder..

        folder_name : str
            The name of the folder to create.

        file_system : str
            The unique name for the file system that the folder belongs to. It may be a machine name or URL to a
            remote file store.

        description: str, opt
            A description of the element.

        version: str, opt
            version of the element - typically of the form x.y.z

        is_own_anchor : bool, optional
            Whether the element is its own anchor. Defaults to True.

        initial_classifications : dict, optional
            Classifications to add to the new element, keyed by classification name, each a
            ClassificationProperties dict (Egeria's replacementClassifications). Defaults to None.
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the File Folder element.
        """
        template_guid = await self._async_get_template_guid_for_technology_type("File System Directory")

        body = {
            "class": "TemplateRequestBody",
            "templateGUID": template_guid,
            "isOwnAnchor": is_own_anchor,
            # TemplateRequestBody reads replacementClassifications, a map; it has no initialClassifications.
            "replacementClassifications": initial_classifications,
            "replacementProperties": replacement_properties,
            "placeholderPropertyValues": self._placeholder_values({
                "directoryPathName": path_name,
                # ISSUE-160: the template's endpoint address is ~{directoryAddress}~.
                "directoryAddress": path_name,
                "directoryName": folder_name,
                "deployedImplementationType": "File System Directory",
                "versionIdentifier": version,
                "fileSystemName": file_system,
                "description": description,
            }),
        }
        body_s = body_slimmer(body)
        response = await self._async_create_elem_from_template(body_s)
        return str(response)

    def create_folder_element_from_template(
            self,
            path_name: str,
            folder_name: str,
            file_system: str,
            description: Optional[str] = None,
            version: Optional[str] = None,
            is_own_anchor: bool = True,
            initial_classifications: Optional[dict] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a File folder element from a template.

        Parameters
        ----------
        path_name : str
            The path including the folder..

        folder_name : str
            The name of the folder to create.

        file_system : str
            The unique name for the file system that the folder belongs to. It may be a machine name or URL to a
            remote file store.

        description: str, opt
            A description of the element.

        version: str, opt
            version of the element - typically of the form x.y.z

        is_own_anchor : bool, optional
            Whether the element is its own anchor. Defaults to True.

        initial_classifications : dict, optional
            Classifications to add to the new element, keyed by classification name, each a
            ClassificationProperties dict (Egeria's replacementClassifications). Defaults to None.
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the File Folder element.
        """
        response = run_sync(
            self._async_create_folder_element_from_template(
                path_name, folder_name, file_system, description, version, is_own_anchor, initial_classifications,
                replacement_properties=replacement_properties,
            )
        )
        return response

    async def _async_create_uc_server_element_from_template(
            self,
            server_name: str,
            host_url: str,
            port: str,
            description: Optional[str] = None,
            version: Optional[str] = None,
            resource_name: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Unity Catalog Server element from a template. Async version.

        Parameters
        ----------
        server_name : str
            The name of the Unity Catalog server we are configuring.

        host_url : str
            The URL of the server.

        port : str
            The port number of the server.

        description: str, opt
                A description of the server.

        version: str, opt
                version of the element - typically of the form x.y.z
        resource_name : str, optional
            Technical identifier for the element (the template's resourceName). Defaults to the element's name.
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the File Folder element.
        """
        template_guid = await self._async_get_template_guid_for_technology_type(ELEMENT_TEMPLATE_TECHNOLOGY["uc_server"])

        body = {
            "class": "TemplateRequestBody",
            "templateGUID": template_guid,
            "isOwnAnchor": True,
            "replacementProperties": replacement_properties,
            "placeholderPropertyValues": self._placeholder_values({
                "serverName": server_name,
                "hostURL": host_url,
                "versionIdentifier": version,
                "portNumber": port,
                "description": description,
                "resourceName": resource_name or server_name,
            }),
        }
        body_s = body_slimmer(body)
        response = await self._async_create_elem_from_template(body_s)
        return str(response)

    def create_uc_server_element_from_template(
            self,
            server_name: str,
            host_url: str,
            port: str,
            description: Optional[str] = None,
            version: Optional[str] = None,
            resource_name: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Unity Catalog Server element from a template. Async version.

        Parameters
        ----------
        server_name : str
            The name of the Unity Catalog server we are configuring.

        host_url : str
            The URL of the server.

        port : str
            The port number of the server.

        description: str, opt
                A description of the server.

        version: str, opt
                version of the element - typically of the form x.y.z
        resource_name : str, optional
            Technical identifier for the element (the template's resourceName). Defaults to the element's name.
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the File Folder element.
        """
        response = run_sync(
            self._async_create_uc_server_element_from_template(
                server_name, host_url, port, description, version,

                resource_name=resource_name,
                replacement_properties=replacement_properties,
            )
        )
        return response

    async def _async_create_uc_catalog_element_from_template(
            self,
            uc_catalog: str,
            network_address: str,
            description: Optional[str] = None,
            version: Optional[str] = None,
            uc_server_qualified_name: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Unity Catalog Catalog element from a template. Async version.

        Parameters
        ----------
        uc_catalog : str
            The name of the UC catalog we are configuring.

        network_address : str
            The endpoint of the catalog.

        description: str, opt
                A description of the server.

        version: str, opt
                version of the element - typically of the form x.y.z
        uc_server_qualified_name : str, optional
            Qualified name of the Unity Catalog server element (ucServerQualifiedName).
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the File Folder element.
        """
        template_guid = await self._async_get_template_guid_for_technology_type(ELEMENT_TEMPLATE_TECHNOLOGY["uc_catalog"])

        body = {
            "class": "TemplateRequestBody",
            "templateGUID": template_guid,
            "isOwnAnchor": True,
            "replacementProperties": replacement_properties,
            "placeholderPropertyValues": self._placeholder_values({
                "ucCatalogName": uc_catalog,
                "serverNetworkAddress": network_address,
                "versionIdentifier": version,
                "description": description,
                "ucServerQualifiedName": uc_server_qualified_name,
            }),
        }
        body_s = body_slimmer(body)
        response = await self._async_create_elem_from_template(body_s)
        return str(response)

    def create_uc_catalog_element_from_template(
            self,
            uc_catalog: str,
            network_address: str,
            description: Optional[str] = None,
            version: Optional[str] = None,
            uc_server_qualified_name: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Unity Catalog Catalog element from a template.

        Parameters
        ----------
        uc_catalog : str
            The name of the UC catalog we are configuring.

        network_address : str
            The endpoint of the catalog.

        description: str, opt
                A description of the server.

        version: str, opt
                version of the element - typically of the form x.y.z
        uc_server_qualified_name : str, optional
            Qualified name of the Unity Catalog server element (ucServerQualifiedName).
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the File Folder element.
        """
        response = run_sync(
            self._async_create_uc_catalog_element_from_template(
                uc_catalog, network_address, description, version,

                uc_server_qualified_name=uc_server_qualified_name,
                replacement_properties=replacement_properties,
            )
        )
        return response

    async def _async_create_uc_schema_element_from_template(
            self,
            uc_catalog: str,
            uc_schema: str,
            network_address: str,
            description: Optional[str] = None,
            version: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Unity Catalog schema element from a template. Async version.

        Parameters
        ----------
        uc_catalog : str
            The name of the UC catalog we are configuring.

        uc_schema: str
            The name of the UC schema we are configuring.

        network_address : str
            The endpoint of the catalog.

        description: str, opt
                A description of the server.

        version: str, opt
                version of the element - typically of the form x.y.z
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the File Folder element.
        """
        template_guid = await self._async_get_template_guid_for_technology_type(ELEMENT_TEMPLATE_TECHNOLOGY["uc_schema"])

        body = {
            "class": "TemplateRequestBody",
            "templateGUID": template_guid,
            "isOwnAnchor": True,
            "replacementProperties": replacement_properties,
            "placeholderPropertyValues": self._placeholder_values({
                "ucCatalogName": uc_catalog,
                "ucSchemaName": uc_schema,
                "serverNetworkAddress": network_address,
                "versionIdentifier": version,
                "description": description,
            }),
        }
        body_s = body_slimmer(body)
        response = await self._async_create_elem_from_template(body_s)
        return str(response)

    def create_uc_schema_element_from_template(
            self,
            uc_catalog: str,
            uc_schema: str,
            network_address: str,
            description: Optional[str] = None,
            version: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Unity Catalog schema element from a template. Async version.

        Parameters
        ----------
        uc_catalog : str
            The name of the UC catalog we are configuring.

        uc_schema: str
            The name of the UC schema we are configuring.

        network_address : str
            The endpoint of the catalog.

        description: str, opt
                A description of the server.

        version: str, opt
                version of the element - typically of the form x.y.z
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the File Folder element.
        """
        response = run_sync(
            self._async_create_uc_schema_element_from_template(
                uc_catalog, uc_schema, network_address, description, version,
                replacement_properties=replacement_properties,
            )
        )
        return response

    async def _async_create_uc_table_element_from_template(
            self,
            uc_catalog: str,
            uc_schema: str,
            uc_table: str,
            uc_table_type: str,
            uc_storage_loc: str,
            uc_data_source_format: str,
            network_address: str,
            description: Optional[str] = None,
            version: Optional[str] = None,
            root_schema_type_qualified_name: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Unity Catalog table element from a template. Async version.

        Parameters
        ----------
        uc_catalog : str
            The name of the UC catalog we are configuring.

        uc_schema: str
            The name of the UC schema we are configuring.

        uc_table: str
            The name of the UC table we are configuring.
        uc_table_type: str
            The type of table - expect either Managed or External.
        uc_storage_loc: str
            The location where the data associated with this element is stored.
        uc_data_source_format: str
            The format of the data source - currently DELTA, CSV, JSON, AVRO, PARQUET, ORC, TEXT.

        network_address : str
            The endpoint of the catalog.

        description: str, opt
                A description of the server.

        version: str, opt
                version of the element - typically of the form x.y.z
        root_schema_type_qualified_name : str, optional
            Qualified name of the root schema type (rootSchemaTypeQualifiedName).
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the File Folder element.
        """
        template_guid = await self._async_get_template_guid_for_technology_type(ELEMENT_TEMPLATE_TECHNOLOGY["uc_table"])

        body = {
            "class": "TemplateRequestBody",
            "templateGUID": template_guid,
            "isOwnAnchor": True,
            "replacementProperties": replacement_properties,
            "placeholderPropertyValues": self._placeholder_values({
                "ucCatalogName": uc_catalog,
                "ucSchemaName": uc_schema,
                "ucTableName": uc_table,
                "ucTableType": uc_table_type,
                "ucStorageLocation": uc_storage_loc,
                "ucDataSourceFormat": uc_data_source_format,
                "serverNetworkAddress": network_address,
                "versionIdentifier": version,
                "description": description,
                "rootSchemaTypeQualifiedName": root_schema_type_qualified_name,
            }),
        }
        body_s = body_slimmer(body)
        response = await self._async_create_elem_from_template(body_s)
        return str(response)

    def create_uc_table_element_from_template(
            self,
            uc_catalog: str,
            uc_schema: str,
            uc_table: str,
            uc_table_type: str,
            uc_storage_loc: str,
            uc_data_source_format: str,
            network_address: str,
            description: Optional[str] = None,
            version: Optional[str] = None,
            root_schema_type_qualified_name: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Unity Catalog table element from a template.

        Parameters
        ----------
        uc_catalog : str
            The name of the UC catalog we are configuring.

        uc_schema: str
            The name of the UC schema we are configuring.

        uc_table: str
            The name of the UC table we are configuring.
        uc_table_type: str
            The type of table - expect either Managed or External.
        uc_storage_loc: str
            The location where the data associated with this element is stored.
        uc_data_source_format: str
            The format of the data source - currently DELTA, CSV, JSON, AVRO, PARQUET, ORC, TEXT.

        network_address : str
            The endpoint of the catalog.

        description: str, opt
                A description of the server.

        version: str, opt
                version of the element - typically of the form x.y.z
        root_schema_type_qualified_name : str, optional
            Qualified name of the root schema type (rootSchemaTypeQualifiedName).
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the File Folder element.
        """
        response = run_sync(
            self._async_create_uc_table_element_from_template(
                uc_catalog,
                uc_schema,
                uc_table,
                uc_table_type,
                uc_storage_loc,
                uc_data_source_format,
                network_address,
                description,
                version,

                root_schema_type_qualified_name=root_schema_type_qualified_name,
                replacement_properties=replacement_properties,
            )
        )
        return response

    async def _async_create_uc_function_element_from_template(
            self,
            uc_catalog: str,
            uc_schema: str,
            uc_function: str,
            network_address: str,
            description: Optional[str] = None,
            version: Optional[str] = None,
            root_schema_type_qualified_name: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Unity Catalog function element from a template. Async version.

        Parameters
        ----------
        uc_catalog : str
            The name of the UC catalog we are configuring.

        uc_schema: str
            The name of the UC schema we are configuring.

        uc_function: str
            The name of the UC function we are configuring.

        network_address : str
            The endpoint of the catalog.

        description: str, opt
                A description of the server.

        version: str, opt
                version of the element - typically of the form x.y.z
        root_schema_type_qualified_name : str, optional
            Qualified name of the root schema type (rootSchemaTypeQualifiedName).
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the File Folder element.
        """
        template_guid = await self._async_get_template_guid_for_technology_type(ELEMENT_TEMPLATE_TECHNOLOGY["uc_function"])

        body = {
            "class": "TemplateRequestBody",
            "templateGUID": template_guid,
            "isOwnAnchor": True,
            "replacementProperties": replacement_properties,
            "placeholderPropertyValues": self._placeholder_values({
                "ucCatalogName": uc_catalog,
                "ucSchemaName": uc_schema,
                "ucFunctionName": uc_function,
                "serverNetworkAddress": network_address,
                "versionIdentifier": version,
                "description": description,
                "rootSchemaTypeQualifiedName": root_schema_type_qualified_name,
            }),
        }
        body_s = body_slimmer(body)
        response = await self._async_create_elem_from_template(body_s)
        return str(response)

    def create_uc_function_element_from_template(
            self,
            uc_catalog: str,
            uc_schema: str,
            uc_function: str,
            network_address: str,
            description: Optional[str] = None,
            version: Optional[str] = None,
            root_schema_type_qualified_name: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Unity Catalog function element from a template.

        Parameters
        ----------
        uc_catalog : str
            The name of the UC catalog we are configuring.

        uc_schema: str
            The name of the UC schema we are configuring.

        uc_function: str
            The name of the UC function we are configuring.

        network_address : str
            The endpoint of the catalog.

        description: str, opt
                A description of the server.

        version: str, opt
                version of the element - typically of the form x.y.z
        root_schema_type_qualified_name : str, optional
            Qualified name of the root schema type (rootSchemaTypeQualifiedName).
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the File Folder element.
        """
        response = run_sync(
            self._async_create_uc_function_element_from_template(
                uc_catalog,
                uc_schema,
                uc_function,
                network_address,
                description,
                version,

                root_schema_type_qualified_name=root_schema_type_qualified_name,
                replacement_properties=replacement_properties,
            )
        )
        return response

    async def _async_create_uc_volume_element_from_template(
            self,
            uc_catalog: str,
            uc_schema: str,
            uc_volume: str,
            uc_vol_type: str,
            uc_storage_loc: str,
            network_address: str,
            description: Optional[str] = None,
            version: Optional[str] = None,
            directory_path_name: Optional[str] = None,
            local_storage_location: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Unity Catalog volume element from a template. Async version.

        Parameters
        ----------
        uc_catalog : str
            The name of the UC catalog we are configuring.

        uc_schema: str
            The name of the UC schema we are configuring.

        uc_volume: str
            The name of the UC volume we are configuring.

        uc_vol_type: str
            The volume type of the UC volume we are configuring. Currently Managed or External.
        uc_storage_loc: str
            The location with the data associated with this element is stored.

        network_address : str
            The endpoint of the catalog.

        description: str, opt
                A description of the server.

        version: str, opt
                version of the element - typically of the form x.y.z
        directory_path_name : str, optional
            Path name of the volume's directory (directoryPathName).
        local_storage_location : str, optional
            Local storage location of the volume (localStorageLocation).
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the File Folder element.
        """
        template_guid = await self._async_get_template_guid_for_technology_type(ELEMENT_TEMPLATE_TECHNOLOGY["uc_volume"])

        body = {
            "class": "TemplateRequestBody",
            "templateGUID": template_guid,
            "isOwnAnchor": True,
            "replacementProperties": replacement_properties,
            "placeholderPropertyValues": self._placeholder_values({
                "ucCatalogName": uc_catalog,
                "ucSchemaName": uc_schema,
                "ucVolumeName": uc_volume,
                "ucVolumeType": uc_vol_type,
                "ucStorageLocation": uc_storage_loc,
                "serverNetworkAddress": network_address,
                "versionIdentifier": version,
                "description": description,
                "directoryPathName": directory_path_name,
                "localStorageLocation": local_storage_location,
            }),
        }
        body_s = body_slimmer(body)
        response = await self._async_create_elem_from_template(body_s)
        return str(response)

    def create_uc_volume_element_from_template(
            self,
            uc_catalog: str,
            uc_schema: str,
            uc_volume: str,
            uc_vol_type: str,
            uc_storage_loc: str,
            network_address: str,
            description: Optional[str] = None,
            version: Optional[str] = None,
            directory_path_name: Optional[str] = None,
            local_storage_location: Optional[str] = None,
            replacement_properties: Optional[dict] = None,
    ) -> str:
        """Create a Unity Catalog volume element from a template. Async version.

        Parameters
        ----------
        uc_catalog : str
            The name of the UC catalog we are configuring.

        uc_schema: str
            The name of the UC schema we are configuring.

        uc_volume: str
            The name of the UC volume we are configuring.

        uc_vol_type: str
            The volume type of the UC volume we are configuring. Currently Managed or External.

        uc_storage_loc: str
            The location with the data associated with this element is stored.

        network_address : str
            The endpoint of the catalog.

        description: str, opt
                A description of the server.

        version: str, opt
                version of the element - typically of the form x.y.z
        directory_path_name : str, optional
            Path name of the volume's directory (directoryPathName).
        local_storage_location : str, optional
            Local storage location of the volume (localStorageLocation).
        replacement_properties : dict, optional
            Properties of the new element that the template's placeholders don't carry (Egeria's
            replacementProperties), with their "class". They take precedence over the template's own values, and a
            map such as additionalProperties replaces the template's as a whole. Left out, nothing extra is sent.

        Returns
        -------
        str
            The GUID of the File Folder element.
        """
        response = run_sync(
            self._async_create_uc_volume_element_from_template(
                uc_catalog,
                uc_schema,
                uc_volume,
                uc_vol_type,
                uc_storage_loc,
                network_address,
                description,
                version,

                directory_path_name=directory_path_name,

                local_storage_location=local_storage_location,
                replacement_properties=replacement_properties,
            )
        )
        return response

    #
    # Client-Side Secrets
    # https://egeria-project.org/concepts/client-side-secret
    #

    async def _async_save_client_side_secret(
        self,
        secrets_store_guid: str,
        body: dict,
    ) -> None:
        """Creates or replaces the details of a client-side secret in the requested secret store. Async version.

        Parameters
        ----------
        secrets_store_guid : str
            The unique identifier of the secrets store asset.
        body : dict
            A dict containing the secrets collection details. Must use class
            ``SecretsCollectionRequestBody`` with a ``secretsCollection`` property.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        Sample JSON body:
        ```json
        {
          "class": "SecretsCollectionRequestBody",
          "secretsCollection": {
            "collectionName": "add secret name here",
            "displayName": "add display name here",
            "description": "add description here",
            "refreshTimeInterval": 60,
            "secrets": {
              "secretName1": "secretValue1",
              "secretName2": "secretValue2"
            },
            "tokenAPI": {
              "httpRequestType": "GET",
              "url": "Add URL for REST API call to retrieve bearer token.",
              "contentType": "application/json",
              "requestBody": {
                "requestBodyProperty1": "value1"
              },
              "responseBodyMapping": {
                "responseProperty1": "secretName1"
              }
            }
          }
        }
        ```
        """
        validate_guid(secrets_store_guid)
        url = f"{self.ref_curation_command_base}/secrets-stores/{secrets_store_guid}/client-side-secret/save"
        new_body = body_slimmer(body)
        await self._async_make_request("POST", url, new_body)

    @dynamic_catch
    def save_client_side_secret(
        self,
        secrets_store_guid: str,
        body: dict,
    ) -> None:
        """Creates or replaces the details of a client-side secret in the requested secret store.

        Parameters
        ----------
        secrets_store_guid : str
            The unique identifier of the secrets store asset.
        body : dict
            A dict containing the secrets collection details. Must use class
            ``SecretsCollectionRequestBody`` with a ``secretsCollection`` property.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        Sample JSON body:
        ```json
        {
          "class": "SecretsCollectionRequestBody",
          "secretsCollection": {
            "collectionName": "add secret name here",
            "displayName": "add display name here",
            "description": "add description here",
            "refreshTimeInterval": 60,
            "secrets": {
              "secretName1": "secretValue1",
              "secretName2": "secretValue2"
            },
            "tokenAPI": {
              "httpRequestType": "GET",
              "url": "Add URL for REST API call to retrieve bearer token.",
              "contentType": "application/json",
              "requestBody": {
                "requestBodyProperty1": "value1"
              },
              "responseBodyMapping": {
                "responseProperty1": "secretName1"
              }
            }
          }
        }
        ```
        """
        run_sync(self._async_save_client_side_secret(secrets_store_guid, body))

    async def _async_delete_client_side_secret(
        self,
        secrets_store_guid: str,
        secret_name: str,
    ) -> None:
        """Deletes a client-side secret from the requested secret store. Async version.

        Parameters
        ----------
        secrets_store_guid : str
            The unique identifier of the secrets store asset.
        secret_name : str
            The name of the secret to delete.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        See: https://egeria-project.org/concepts/client-side-secret
        """
        validate_guid(secrets_store_guid)
        url = f"{self.ref_curation_command_base}/secrets-stores/{secrets_store_guid}/client-side-secret/delete"
        body = {"class": "NameRequestBody", "name": secret_name}
        await self._async_make_request("POST", url, body)

    @dynamic_catch
    def delete_client_side_secret(
        self,
        secrets_store_guid: str,
        secret_name: str,
    ) -> None:
        """Deletes a client-side secret from the requested secret store.

        Parameters
        ----------
        secrets_store_guid : str
            The unique identifier of the secrets store asset.
        secret_name : str
            The name of the secret to delete.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        See: https://egeria-project.org/concepts/client-side-secret
        """
        run_sync(self._async_delete_client_side_secret(secrets_store_guid, secret_name))

    #
    # Engine Actions
    #

    async def _async_cancel_engine_action(self, engine_action_guid: str) -> None:
        """Request that an engine action request is cancelled and any running governance service is stopped. Async Ver.

        On Egeria 6.3 (odpi/egeria#9371) an engine action that has already finished (COMPLETED, INVALID,
        IGNORED, FAILED, CANCELLED or ABANDONED) is left unchanged and the call still succeeds.
        Parameters
        ----------
        engine_action_guid : str
            The GUID of the engine action to retrieve.



        Returns
        -------
        dict
            The JSON representation of the engine action.

        Raises
        ------
        PyegeriaException
        Notes
        -----
        For more information see: https://egeria-project.org/concepts/engine-action
        """

        validate_guid(engine_action_guid)

        url = f"{self.ref_curation_command_base}/engine-actions/{engine_action_guid}/cancel"

        await self._async_make_request("POST", url)

    def cancel_engine_action(self, engine_action_guid: str) -> None:
        """Request that an engine action request is cancelled and any running governance service is stopped.
        Parameters
        ----------
        engine_action_guid : str
            The GUID of the engine action to retrieve.



        Returns
        -------
        dict
            The JSON representation of the engine action.

        Raises
        ------
        PyegeriaException
        Notes
        -----
        For more information see: https://egeria-project.org/concepts/engine-action
        """
        run_sync(self._async_cancel_engine_action(engine_action_guid))
        return

    # The operations below moved to the Governance Engine view service in Egeria odpi/egeria#9371. These
    # wrappers are deprecated for one release: they delegate to
    # pyegeria.omvs.governance_engine.GovernanceEngine on the new URLs. If (and only if) the new URL
    # answers HTTP 404 - an Egeria built before #9371 - the call is retried once on the old
    # automated-curation URL, and the URL family that worked is remembered for this client. No other
    # error triggers a fallback.

    def _governance_engine_client(self):
        from pyegeria.omvs.governance_engine import GovernanceEngine
        client = getattr(self, "_gov_engine_client", None)
        if client is None:
            from pyegeria.core._helper_client import helper_client
            client = helper_client(GovernanceEngine, self, timeout=getattr(self, "timeout", None),
                                   legacy_fallback=True)
            self._gov_engine_client = client
        return client

    @staticmethod
    def _warn_moved(name: str) -> None:
        import warnings
        warnings.warn(
            f"AutomatedCuration.{name} is deprecated; the operation moved to the Governance Engine view "
            f"service - use GovernanceEngine.{name} (egeria_client.gov_engine).",
            DeprecationWarning, stacklevel=3)

    async def _async_claim_engine_action(self, engine_action_guid: str) -> None:
        """Deprecated - use GovernanceEngine. Claim an engine action for the caller. Async version."""
        self._warn_moved("claim_engine_action")
        await self._governance_engine_client()._async_claim_engine_action(engine_action_guid)

    def claim_engine_action(self, engine_action_guid: str) -> None:
        """Deprecated - use GovernanceEngine. Claim an engine action for the caller."""
        run_sync(self._async_claim_engine_action(engine_action_guid))

    async def _async_update_engine_action_status(self, engine_action_guid: str, status: str,
                                                 body: Optional[dict] = None) -> None:
        """Deprecated - use GovernanceEngine. Update the status of an engine action. Async version."""
        self._warn_moved("update_engine_action_status")
        await self._governance_engine_client()._async_update_engine_action_status(
            engine_action_guid, status, body)

    def update_engine_action_status(self, engine_action_guid: str, status: str,
                                    body: Optional[dict] = None) -> None:
        """Deprecated - use GovernanceEngine. Update the status of an engine action."""
        run_sync(self._async_update_engine_action_status(engine_action_guid, status, body))

    async def _async_update_action_target_status(
            self, action_target_guid: str, status: str,
            start_date: Optional[str] = None, completion_date: Optional[str] = None,
            completion_message: Optional[str] = None, body: Optional[dict] = None) -> None:
        """Deprecated - use GovernanceEngine. Update the status of an action target. Async version."""
        self._warn_moved("update_action_target_status")
        await self._governance_engine_client()._async_update_action_target_status(
            action_target_guid, status, start_date, completion_date, completion_message, body)

    def update_action_target_status(
            self, action_target_guid: str, status: str,
            start_date: Optional[str] = None, completion_date: Optional[str] = None,
            completion_message: Optional[str] = None, body: Optional[dict] = None) -> None:
        """Deprecated - use GovernanceEngine. Update the status of an action target."""
        run_sync(self._async_update_action_target_status(
            action_target_guid, status, start_date, completion_date, completion_message, body))

    async def _async_record_completion_status(
            self, engine_action_guid: str, status: str,
            request_parameters: Optional[dict] = None, output_guards: Optional[list[str]] = None,
            new_action_targets: Optional[list[dict]] = None, completion_message: Optional[str] = None,
            body: Optional[dict] = None) -> None:
        """Deprecated - use GovernanceEngine. Record the completion status of an engine action. Async version."""
        self._warn_moved("record_completion_status")
        await self._governance_engine_client()._async_record_completion_status(
            engine_action_guid, status, request_parameters, output_guards, new_action_targets,
            completion_message, body)

    def record_completion_status(
            self, engine_action_guid: str, status: str,
            request_parameters: Optional[dict] = None, output_guards: Optional[list[str]] = None,
            new_action_targets: Optional[list[dict]] = None, completion_message: Optional[str] = None,
            body: Optional[dict] = None) -> None:
        """Deprecated - use GovernanceEngine. Record the completion status of an engine action."""
        run_sync(self._async_record_completion_status(
            engine_action_guid, status, request_parameters, output_guards, new_action_targets,
            completion_message, body))

    async def _async_get_active_claimed_engine_actions(
            self, governance_engine_guid: str, start_from: int = 0, page_size: int = 0) -> list | str:
        """Deprecated - use GovernanceEngine. Engine actions in process claimed by this caller. Async version."""
        self._warn_moved("get_active_claimed_engine_actions")
        return await self._governance_engine_client()._async_get_active_claimed_engine_actions(
            governance_engine_guid, start_from, page_size)

    def get_active_claimed_engine_actions(
            self, governance_engine_guid: str, start_from: int = 0, page_size: int = 0) -> list | str:
        """Deprecated - use GovernanceEngine. Engine actions in process claimed by this caller."""
        return run_sync(self._async_get_active_claimed_engine_actions(
            governance_engine_guid, start_from, page_size))

    @dynamic_catch
    async def _async_cancel_governance_action_process(self, process_instance_guid: str) -> None:
        """Request that a running governance action process instance is cancelled. Async version.

        Each of its engine actions that has not yet finished is cancelled and any governance service running
        one is stopped; engine actions that have already finished are left unchanged.

        Parameters
        ----------
        process_instance_guid : str
            The GUID of the governance action process instance.

        Notes
        -----
        POST {automated-curation}/governance-action-process-instances/{processInstanceGUID}/cancel, no body.
        Needs an Egeria that includes odpi/egeria#9371.
        For more information see: https://egeria-project.org/concepts/governance-action-process
        """
        validate_guid(process_instance_guid)
        url = f"{self.ref_curation_command_base}/governance-action-process-instances/{process_instance_guid}/cancel"
        await self._async_make_request("POST", url)

    def cancel_governance_action_process(self, process_instance_guid: str) -> None:
        """Request that a running governance action process instance is cancelled."""
        run_sync(self._async_cancel_governance_action_process(process_instance_guid))

    async def _async_get_active_engine_actions(
            self,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: str | dict = "EngineAction",
            **kwargs,
    ) -> list | str:
        """Retrieve the engine actions that are still in process.

        Async version.

        Parameters
        ----------
        start_from : int, default 0
            The starting index of the actions to retrieve.
        page_size : int, default 0
            The maximum number of actions to retrieve per page.
        output_format : str, default "JSON"
            The desired output format (e.g., "JSON", "DICT").
        report_spec : str | dict, default "EngineAction"
            The desired output columns/fields to include.
        **kwargs : Any
            Additional keyword arguments to pass to the request and output formatter.

        Returns
        -------
        list | str
            A list of JSON representations of governance action processes matching the provided name.

        Raises
        ------
        PyegeriaInvalidParameterException
            If the API response indicates an error (non-200 status code).

        Notes
        -----
        For more information see: https://egeria-project.org/concepts/engine-action
        """

        url = (
            f"{self.ref_curation_command_base}/engine-actions/active"
        )
        params = {
            "startFrom": start_from,
            "pageSize": page_size
        }

        response = await self._async_make_request('GET', url, params=params)
        elements = response.json().get("elements", NO_ELEMENTS_FOUND)
        if type(elements) is str:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format.upper() != "JSON":
            return self._generate_engine_action_output(elements, "All", "EngineAction",
                                                    output_format, report_spec, **kwargs)
        return elements


    def get_active_engine_actions(
            self,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: str | dict = "EngineAction",
            **kwargs,
    ) -> list | str:
        """Retrieve the engine actions that are still in process.

        Parameters:
        ----------

        start_from : int, optional
            The starting index of the actions to retrieve. Default is 0.
        page_size : int, optional
            The maximum number of actions to retrieve per page. Default is the global maximum paging size.
        output_format : str, default "JSON"
            The desired output format (e.g., "JSON", "DICT").
        report_spec : str | dict, default "EngineAction"
            The desired output columns/fields to include.
        **kwargs : Any
            Additional keyword arguments to pass to the request and output formatter.

        Returns
        -------
            List[dict]: A list of JSON representations of governance action processes matching the provided name.

        Raises
        ------
            PyegeriaInvalidParameterException: If the API response indicates an error (non-200 status code),
            this exception is raised with details from the response content.
        Notes
        -----
        For more information see: https://egeria-project.org/concepts/engine-action

        """
        response = run_sync(
            self._async_get_active_engine_actions(
                start_from,
                page_size,
                output_format=output_format,
                report_spec=report_spec,
                **kwargs,
            )
        )
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    async def _async_get_engine_actions_by_name(
            self,
            name: str = None,
            metadata_element_type: str | None = "EngineAction",
            metadata_element_subtypes: list[str] | None = None,
            include_only_relationships: list[str] | None = None,
            skip_relationships: list[str] | None = None,
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = "EngineAction",
            body: Optional[dict | FilterRequestBody] = None,
            **kwargs,
    ) -> list | str:
        """Retrieve the list of engine action metadata elements with a matching qualified or display name.

        There are no wildcards supported on this request. Async version.

        Parameters
        ----------
        name : str, optional
            The name of the engine action to retrieve.
        metadata_element_type : str, default "EngineAction"
            The metadata element type to filter on.
        metadata_element_subtypes : list[str], optional
            Subtypes to filter on.
        include_only_relationships : list[str], optional
            Only include these relationship types.
        skip_relationships : list[str], optional
            Relationship types to skip.
        graph_query_depth : int, default 3
            Depth of graph traversal.
        start_from : int, default 0
            The index to start retrieving engine actions from.
        page_size : int, default 0
            The maximum number of engine actions to retrieve in a single request.
        output_format : str, default "JSON"
            The desired output format (e.g., "JSON", "DICT").
        report_spec : str | dict, default "EngineAction"
            The desired output columns/fields to include.
        body : dict | FilterRequestBody, optional
            Provides a full request body. If specified, the body supersedes the name parameter.
        **kwargs : dict, optional
            Additional query parameters.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        list | str
            A list of dictionaries representing the retrieved engine actions, or "no actions" if no engine actions were
            found with the given name.

        Raises
        ------
        PyegeriaException
            If there is an error in communication or processing.

        Notes
        -----
        For more information see: https://egeria-project.org/concepts/engine-action
        """
        if name is None and "filter_string" in kwargs:
            name = kwargs.pop("filter_string")

        # A supplied body supersedes the name (as documented), so only require a name without one (ISSUE-135).
        if body is None:
            validate_name(name)

        url = f"{self.ref_curation_command_base}/assets/by-name"

        metadata_element_type = kwargs.pop("metadata_element_type", metadata_element_type)

        params = {
            'filter_string': name,
            'metadata_element_type': metadata_element_type,
            'metadata_element_subtypes': metadata_element_subtypes,
            'include_only_relationships': include_only_relationships,
            'skip_relationships': skip_relationships,
            'graph_query_depth': graph_query_depth,
            'start_from': start_from,
            'page_size': page_size,
            'output_format': output_format,
            'report_spec': report_spec,
            'body': body
        }
        params.update(kwargs)
        params = {k: v for k, v in params.items() if v is not None}

        response = await self._async_get_name_request(url, _type=self.ENGINE_ACTION_LABEL,
                                                      _gen_output=self._generate_engine_action_output,
                                                      **params)
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    def get_engine_actions_by_name(
            self,
            name: str = None,
            metadata_element_type: str | None = "EngineAction",
            metadata_element_subtypes: list[str] | None = None,
            include_only_relationships: list[str] | None = None,
            skip_relationships: list[str] | None = None,
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = "EngineAction",
            body: Optional[dict | FilterRequestBody] = None,
            **kwargs,
    ) -> list | str:
        """Retrieve the list of engine action metadata elements with a matching qualified or display name.
        There are no wildcards supported on this request.

        Parameters
        ----------
        name : str
            The name of the engine action to retrieve.
        metadata_element_type : str, default "EngineAction"
            The metadata element type to filter on.
        metadata_element_subtypes : list[str], optional
            Subtypes to filter on.
        include_only_relationships : list[str], optional
            Only include these relationship types.
        skip_relationships : list[str], optional
            Relationship types to skip.
        graph_query_depth : int, default 3
            Depth of graph traversal.
        start_from : int, optional
            The index to start retrieving engine actions from. If not provided, the default value will be used.
        page_size : int, optional
            The maximum number of engine actions to retrieve in a single request. If not provided, the default global
             maximum paging size will be used.
        output_format: str, default = "JSON"
            - one of "DICT", "MERMAID" or "JSON"
        report_spec: dict , optional, default = "EngineAction"
            The desired output columns/fields to include.
        body: dict, optional, default = None
            Provides, a full request body. If specified, the body supercedes the name parameter.
        **kwargs : dict, optional
            Additional query parameters.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        list of dict | str
            A list of dictionaries representing the retrieved engine actions, or "no actions" if no engine actions were
            found with the given name.
        Raises:
        ------
        PyegeriaException
        Notes
        -----
        For more information see: https://egeria-project.org/concepts/engine-action
        """
        return run_sync(
            self._async_get_engine_actions_by_name(
                name=name,
                metadata_element_type=metadata_element_type,
                metadata_element_subtypes=metadata_element_subtypes,
                include_only_relationships=include_only_relationships,
                skip_relationships=skip_relationships,
                graph_query_depth=graph_query_depth,
                start_from=start_from,
                page_size=page_size,
                output_format=output_format,
                report_spec=report_spec,
                body=body,
                **kwargs,
            )
        )

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    async def _async_find_engine_actions(
            self,
            search_string: str = "*",
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = True,
            metadata_element_type: Optional[str] = "EngineAction",
            metadata_element_subtypes: Optional[list[str]] = None,
            include_only_relationships: Optional[list[str]] = None,
            skip_relationships: Optional[list[str]] = None,
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 100,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = "EngineAction",
            body: Optional[dict | SearchStringRequestBody] = None,
            **kwargs
    ) -> list | str:
        """Retrieve the list of engine action metadata elements that contain the search string.

        Async version.

        Parameters
        ----------
        search_string : str, default "*"
            Search string to match against - None or '*' indicate match against all engine actions.
        starts_with : bool, default True
            Starts with the supplied string.
        ends_with : bool, default False
            Ends with the supplied string.
        ignore_case : bool, default True
            Ignore case when searching.
        metadata_element_type : str, default "EngineAction"
            The metadata element type to filter on.
        metadata_element_subtypes : list[str], optional
            List of metadata element subtypes.
        include_only_relationships : list[str], optional
            Only include these relationship types.
        skip_relationships : list[str], optional
            Relationship types to skip.
        graph_query_depth : int, default 3
            Depth of graph traversal.
        start_from : int, default 0
            Starting index for pagination.
        page_size : int, default 100
            Number of items to return in a single page.
        output_format : str, default "JSON"
            Output format: "MD", "LIST", "FORM", "REPORT", "DICT", "MERMAID" or "JSON".
        report_spec : str | dict, default "EngineAction"
            Report specification for output formatting.
        body : dict | SearchStringRequestBody, optional
            Request body. If provided, overrides other parameters.
        **kwargs : dict, optional
            Additional query parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        list | str
            List of engine actions in the requested format.

        Raises
        ------
        PyegeriaException
            If there is an error in communication or processing.

        Notes
        -----
        For more information see: https://egeria-project.org/concepts/engine-action
        """
        url = f"{self.ref_curation_command_base}/assets/by-search-string"

        metadata_element_type = kwargs.pop("metadata_element_type", metadata_element_type)

        # Merge explicit parameters with kwargs
        params = {
            'search_string': search_string,
            'body': body,
            'starts_with': starts_with,
            'ends_with': ends_with,
            'ignore_case': ignore_case,
            'metadata_element_type': metadata_element_type,
            'metadata_element_subtypes': metadata_element_subtypes,
            'include_only_relationships': include_only_relationships,
            'skip_relationships': skip_relationships,
            'graph_query_depth': graph_query_depth,
            'start_from': start_from,
            'page_size': page_size,
            'output_format': output_format,
            'report_spec': report_spec
        }
        params.update(kwargs)

        # Filter out None values, but keep search_string even if None (it's required)
        params = {k: v for k, v in params.items() if v is not None or k == 'search_string'}

        response = await self._async_find_request(url, _type=self.ENGINE_ACTION_LABEL,
                                                  _gen_output=self._generate_engine_action_output, **params)
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    def find_engine_actions(
            self,
            search_string: str = "*",
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = True,
            metadata_element_type: Optional[str] = "EngineAction",
            metadata_element_subtypes: Optional[list[str]] = None,
            include_only_relationships: Optional[list[str]] = None,
            skip_relationships: Optional[list[str]] = None,
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 100,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = "EngineAction",
            body: Optional[dict | SearchStringRequestBody] = None,
            **kwargs
    ) -> list | str:
        """ Retrieve the list of engine action metadata elements that contain the search string.

        Parameters
        ----------
        search_string : str, default "*"
            Search string to match against - None or '*' indicate match against all engine actions.
        starts_with : bool, default True
            Starts with the supplied string.
        ends_with : bool, default False
            Ends with the supplied string.
        ignore_case : bool, default True
            Ignore case when searching.
        metadata_element_type : str, default "EngineAction"
            The metadata element type to filter on.
        metadata_element_subtypes : list[str], optional
            List of metadata element subtypes.
        include_only_relationships : list[str], optional
            Only include these relationship types.
        skip_relationships : list[str], optional
            Relationship types to skip.
        graph_query_depth : int, default 3
            Depth of graph traversal.
        start_from : int, default 0
            Starting index for pagination.
        page_size : int, default 100
            Number of items to return in a single page.
        output_format : str, default "JSON"
            Output format: "MD", "LIST", "FORM", "REPORT", "DICT", "MERMAID" or "JSON".
        report_spec : str | dict, default "EngineAction"
            Report specification for output formatting.
        body : dict | SearchStringRequestBody, optional
            Request body. If provided, overrides other parameters.
        **kwargs : dict, optional
            Additional query parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        list | str
            List of engine actions in the requested format.

        Raises
        ------
        ValidationError
            If the client passes incorrect parameters on the request that don't conform to the data model.
        PyegeriaException
            Issues raised in communicating or server side processing.
        NotAuthorizedException
            The principle specified by the user_id does not have authorization for the requested action.
        """
        return run_sync(
            self._async_find_engine_actions(
                search_string=search_string,
                starts_with=starts_with,
                ends_with=ends_with,
                ignore_case=ignore_case,
                metadata_element_type=metadata_element_type,
                metadata_element_subtypes=metadata_element_subtypes,
                include_only_relationships=include_only_relationships,
                skip_relationships=skip_relationships,
                graph_query_depth=graph_query_depth,
                start_from=start_from,
                page_size=page_size,
                output_format=output_format,
                report_spec=report_spec,
                body=body,
                **kwargs
            )
        )

    #
    # Governance action processes
    #


    async def _async_initiate_gov_action_process(
            self,
            action_type_qualified_name: str,
            request_source_guids: [str] = None,
            action_targets: list = None,
            start_time: datetime = None,
            request_parameters: dict = None,
            orig_service_name: Optional[str] = None,
            orig_engine_name: Optional[str] = None,
    ) -> str:
        """Initiate a governance action process using a template.

        Async version.

        Parameters
        ----------
        action_type_qualified_name : str
            The unique name for the governance process.
        request_source_guids : list[str], optional
            The request source elements for the resulting governance action service.
        action_targets : list[str], optional
            The list of action target names to GUIDs for the resulting governance action service.
        start_time : datetime, optional
            The time to start the process. Defaults to current time if not specified.
        request_parameters : dict, optional
            The parameters passed into the process.
        orig_service_name : str, optional
            The unique name of the requesting governance service.
        orig_engine_name : str, optional
            The unique name of the governance engine.

        Returns
        -------
        str
            The GUID of the newly started governance engine process, or "Action not initiated".

        Raises
        ------
        PyegeriaException
            If there is an error in communication or processing.

        Notes
        -----
        For more information see: https://egeria-project.org/concepts/governance-action-process
        """

        start_time = (
            datetime.now() if start_time is None else start_time
        )

        url = f"{self.ref_curation_command_base}/governance-action-processes/initiate"
        # Field names per InitiateGovernanceActionProcessRequestBody (Egeria ignores
        # unknown fields, so the previous "requestSourceGUIDs"/"startTime" were
        # silently dropped -- the request sources and start time never applied).
        body = {
            "class": "InitiateGovernanceActionProcessRequestBody",
            "processQualifiedName": action_type_qualified_name,
            "actionSourceGUIDs": request_source_guids,
            "actionTargets": action_targets,
            "startDate": int(start_time.timestamp() * 1000),
            "requestParameters": request_parameters,
            "originatorServiceName": orig_service_name,
            "originatorEngineName": orig_engine_name,
        }
        new_body = body_slimmer(body)
        response = await self._async_make_request("POST", url, new_body)
        return response.json().get("guid", "Action not initiated")

    def initiate_gov_action_process(
            self,
            action_type_qualified_name: str,
            request_source_guids: [str] = None,
            action_targets: [str] = None,
            start_time: datetime = None,
            request_parameters: dict = None,
            orig_service_name: Optional[str] = None,
            orig_engine_name: Optional[str] = None,
    ) -> str:
        """Initiate a governance action process using a template.

        Parameters
        ----------
        action_type_qualified_name : str
            The unique name for the governance process.
        request_source_guids : list[str], optional
            The request source elements for the resulting governance action service.
        action_targets : list[str], optional
            The list of action target names to GUIDs for the resulting governance action service.
        start_time : datetime, optional
            The time to start the process. Defaults to current time if not specified.
        request_parameters : dict, optional
            The parameters passed into the process.
        orig_service_name : str, optional
            The unique name of the requesting governance service.
        orig_engine_name : str, optional
            The unique name of the governance engine.

        Returns
        -------
        str
            The GUID of the newly started governance engine process, or "Action not initiated".
        """
        response = run_sync(
            self._async_initiate_gov_action_process(
                action_type_qualified_name=action_type_qualified_name,
                request_source_guids=request_source_guids,
                action_targets=action_targets,
                start_time=start_time,
                request_parameters=request_parameters,
                orig_service_name=orig_service_name,
                orig_engine_name=orig_engine_name,
            )
        )
        return response



    async def _async_initiate_gov_action_type(
            self,
            action_type_qualified_name: str,
            request_source_guids: [str],
            action_targets: list,
            start_time: datetime = None,
            request_parameters: dict = None,
            orig_service_name: Optional[str] = None,
            orig_engine_name: Optional[str] = None,
    ) -> str:
        """Initiate a governance action process using a governance action type.

        Async version.

        Parameters
        ----------
        action_type_qualified_name : str
            The unique name for the governance action type.
        request_source_guids : list[str]
            The request source elements for the resulting governance action service.
        action_targets : list[dict]
            The list of action target names to GUIDs for the resulting governance action service.
        start_time : datetime, optional
            The time to start the process. Defaults to current time if not specified.
        request_parameters : dict, optional
            The parameters passed into the process.
        orig_service_name : str, optional
            The unique name of the requesting governance service.
        orig_engine_name : str, optional
            The unique name of the governance engine.

        Returns
        -------
        str
            The GUID of the newly started governance engine process, or "Action not initiated".

        Raises
        ------
        PyegeriaException
            If there is an error in communication or processing.

        Notes
        -----
        For more information see: https://egeria-project.org/concepts/governance-action-type
        """
        start_time = (
            datetime.now() if start_time is None else start_time
        )
        url = f"{self.ref_curation_command_base}/governance-action-types/initiate"
        start = int(start_time.timestamp() * 1000)
        body = {
            "class": "InitiateGovernanceActionTypeRequestBody",
            "governanceActionTypeQualifiedName": action_type_qualified_name,
            # InitiateGovernanceActionTypeRequestBody's field is actionSourceGUIDs;
            # "requestSourceGUIDs" was silently ignored by Egeria.
            "actionSourceGUIDs": request_source_guids,
            "actionTargets": action_targets,
            "startDate": start,
            "requestParameters": request_parameters,
            "originatorServiceName": orig_service_name,
            "originatorEngineName": orig_engine_name,
        }
        new_body = body_slimmer(body)
        response = await self._async_make_request("POST", url, new_body)
        return response.json().get("guid", "Action not initiated")

    def initiate_gov_action_type(
            self,
            action_type_qualified_name: str,
            request_source_guids: [str],
            action_targets: list,
            start_time: datetime = None,
            request_parameters: dict = None,
            orig_service_name: Optional[str] = None,
            orig_engine_name: Optional[str] = None,
    ) -> str:
        """Initiate a governance action process using a governance action type.

        Parameters
        ----------
        action_type_qualified_name : str
            The unique name for the governance action type.
        request_source_guids : list[str]
            The request source elements for the resulting governance action service.
        action_targets : list[dict]
            The list of action target names to GUIDs for the resulting governance action service.
        start_time : datetime, optional
            The time to start the process. Defaults to current time if not specified.
        request_parameters : dict, optional
            The parameters passed into the process.
        orig_service_name : str, optional
            The unique name of the requesting governance service.
        orig_engine_name : str, optional
            The unique name of the governance engine.

        Returns
        -------
        str
            The GUID of the newly started governance engine process, or "Action not initiated".
        """
        response = run_sync(
            self._async_initiate_gov_action_type(
                action_type_qualified_name=action_type_qualified_name,
                request_source_guids=request_source_guids,
                action_targets=action_targets,
                start_time=start_time,
                request_parameters=request_parameters,
                orig_service_name=orig_service_name,
                orig_engine_name=orig_engine_name,
            )
        )
        return response

    #
    #   Initiate surveys
    #

    async def _async_get_supported_action_target_names(self, action_type_qualified_name: str) -> list[str] | None:
        """Return the action target names a governance action type declares it accepts
        (its specification's supportedActionTarget entries): [] when it was read and declares none, and None
        when it could not be read (PY-22: a failed read is not "none declared")."""
        try:
            guid = await self.__async_get_guid__(qualified_name=action_type_qualified_name)
            if not guid or guid == NO_ELEMENTS_FOUND:
                return None
            url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
                   f"classification-explorer/elements/{guid}")
            response = await self._async_make_request("POST", url, {"class": "GetRequestBody"})
            spec = (response.json().get("element") or {}).get("specification") or {}
            return [t.get("name") for t in spec.get("supportedActionTarget") or [] if t.get("name")]
        except Exception as e:
            logger.warning(f"Could not read supported action targets for {action_type_qualified_name}: {e}")
            return None

    async def _async_initiate_survey(
            self,
            survey_name: str,
            resource_guid: str,
            request_parameters: dict = None,
            action_target_name: Optional[str] = None,
    ) -> str:
        """Initiate a survey of a resource.

        Async version.

        Parameters
        ----------
        survey_name : str
            The name of the survey to initiate.
        resource_guid : str
            The GUID of the resource to be surveyed.
        request_parameters : dict, optional
            Survey-specific request parameters, e.g. `finalAnalysisStep`,
            `ignoreAnalysisSteps`, `analysisLevel`.
        action_target_name : str, optional
            The action target name the survey expects for the resource. If not given, it is read
            from the survey type's declared supportedActionTarget (e.g. "postgresDatabase",
            "fileToSurvey"); if that is missing or ambiguous, "serverToSurvey" is used.

        Returns
        -------
        str
            The GUID of the engine action created to run the survey, or "Action not initiated".

        Raises
        ------
        PyegeriaException
            If there is an error in communication or processing.

        Notes
        -----
        For more information see: https://egeria-project.org/concepts/survey-action-service
        """

        if not action_target_name:
            # Each survey type expects its own target name; a single hardcoded name
            # ("serverToSurvey") was wrong for e.g. database and folder surveys.
            # "*" means the survey accepts any name (e.g. the Kafka server survey).
            declared = await self._async_get_supported_action_target_names(survey_name)
            if declared is None:
                raise PyegeriaInvalidParameterException(None, {"caller": "_async_initiate_survey"}, {
                    "reason": f"The action targets of survey {survey_name} could not be read, so the target name "
                              f"is not known. Pass action_target_name to name it."})
            supported = [n for n in declared if n != "*"]
            action_target_name = supported[0] if len(supported) == 1 else "serverToSurvey"

        url = f"{self.ref_curation_command_base}/governance-action-types/initiate"

        body = {
            "class": "InitiateGovernanceActionTypeRequestBody",
            "governanceActionTypeQualifiedName": survey_name,
            "actionTargets": [
                {
                    "class": "NewActionTarget",
                    "actionTargetName": action_target_name,
                    "actionTargetGUID": resource_guid.strip(),
                }
            ],
            "requestParameters": request_parameters,
        }
        new_body = body_slimmer(body)
        response = await self._async_make_request("POST", url, new_body)
        return response.json().get("guid", "Action not initiated")

    def initiate_postgres_database_survey(
            self, postgres_database_guid: str, request_parameters: dict = None
    ) -> str:
        """Initiate a postgres database survey"""
        response = run_sync(
            self._async_initiate_survey(
                "PostgreSQLSurvey::survey-postgres-database",
                postgres_database_guid,
                request_parameters,
            )
        )
        return response

    def initiate_postgres_server_survey(
            self, postgres_server_guid: str, request_parameters: dict = None
    ) -> str:
        """Initiate a postgres server survey"""
        response = run_sync(
            self._async_initiate_survey(
                "PostgreSQLSurvey::survey-postgres-server",
                postgres_server_guid,
                request_parameters,
            )
        )
        return response

    def initiate_file_folder_survey(
            self,
            file_folder_guid: str,
            survey_name: str = "FileSurvey::survey-folder",
            request_parameters: dict = None,
    ) -> str:
        """Initiate a file folder survey - async version

        Parameters:
        ----------
            file_folder_guid: str
                The GUID of the File Folder that we wish to survey.
            survey_name: str, optional
                The unique name of the survey routine to execute. Defaults to a single-folder survey
                (non-recursive).

        Returns:
        -------
            str:
                The guid of the survey being run.

        Raises:
        ------
            PyegeriaInvalidParameterException: If the API response indicates an error (non-200 status code),
                                       this exception is raised with details from the response content.
            PyegeriaAPIException: If the API response indicates a server side error.
            PyegeriaUnauthorizedException:

        Notes:
            There are multiple kinds of file folder surveys available, each with their own purpose.

            A governance action type is registered under
            `<governanceEngineName>::<requestType>` (two colons); the engine
            for all of these is `FileSurvey`, not `AssetSurvey` -- no engine
            by that name exists, and passing a name it doesn't recognize
            raises OMAG-GENERIC-HANDLERS-400-013 ("the name is not
            recognized") without saying what it wanted instead. Confirmed
            live against a real server (2026-08-30) via
            `EgeriaTech.get_elements("GovernanceActionType")`. File Folder
            Survey Names currently include::
            - FileSurvey::survey-folder (this default -- one folder, not recursive)
            - FileSurvey::survey-folder-and-files
            - FileSurvey::survey-all-folders
            - FileSurvey::survey-all-folders-and-files


        """
        response = run_sync(
            self._async_initiate_survey(
                survey_name,
                file_folder_guid,
                request_parameters,
            )
        )
        return response

    def initiate_file_survey(self, file_guid: str, request_parameters: dict = None) -> str:
        """Initiate a file survey"""
        response = run_sync(
            self._async_initiate_survey(
                "FileSurvey::survey-data-file", file_guid, request_parameters
            )
        )
        return response

    def initiate_kafka_server_survey(
            self, kafka_server_guid: str, request_parameters: dict = None
    ) -> str:
        """Initiate survey of a kafka server.
        Parameters
        ----------
        kafka_server_guid : str
            The GUID of the Kafka server to be surveyed.


        Returns
        -------
        str
            The GUID of the initiated action or "Action not initiated" if the action was not initiated.

        """
        response = run_sync(
            self._async_initiate_survey(
                "ApacheKafkaSurvey::survey-kafka-server",
                kafka_server_guid,
                request_parameters,
            )
        )
        return response

    def initiate_uc_server_survey(
            self, uc_server_guid: str, request_parameters: dict = None
    ) -> str:
        """Initiate survey of a Unity Catalog server. Async Version.
        Parameters
        ----------
        uc_server_guid : str
            The GUID of the Kafka server to be surveyed.


        Returns
        -------
        str
            The GUID of the initiated action or "Action not initiated" if the action was not initiated.

        """
        response = run_sync(
            self._async_initiate_survey(
                "UnityCatalogSurvey::survey-unity-catalog-server",
                uc_server_guid,
                request_parameters,
            )
        )
        return response

    def initiate_uc_schema_survey(
            self, uc_schema_guid: str, request_parameters: dict = None
    ) -> str:
        """Initiate survey of a Unity Catalog schema. Async Version.
        Parameters
        ----------
        uc_schema_guid : str
            The GUID of the Kafka server to be surveyed.



        Returns
        -------
        str
            The GUID of the initiated action or "Action not initiated" if the action was not initiated.

        """
        response = run_sync(
            self._async_initiate_survey(
                "UnityCatalogSurvey::survey-unity-catalog-schema",
                uc_schema_guid,
                request_parameters,
            )
        )
        return response

    # async def _async_initiate_uc_function_survey(self, uc_server_guid: str) -> str:
    #     """ Initiate survey of a Unity Catalog server. Async Version.
    #     Parameters
    #     ----------
    #     Unity Catalog_server_guid : str
    #         The GUID of the Kafka server to be surveyed.
    #
    #     server : str, optional
    #         The name of the server. If not provided, the default server name is used.
    #
    #     Returns
    #     -------
    #     str
    #         The GUID of the initiated action or "Action not initiated" if the action was not initiated.
    #
    #     """
    #     server = self.view_server if server is None else server
    #     url = (f"{self.curation_command_root}/governance-action-types/"
    #            f"initiate")
    #
    #     body = {"class": "InitiateGovernanceActionTypeRequestBody",
    #             "governanceActionTypeQualifiedName": "AssetSurvey:survey-unity-catalog-server", "actionTargets": [
    #             {"class": "NewActionTarget", "actionTargetName": "serverToSurvey", "actionTargetGUID": uc_server_guid}]}
    #     response = await self._async_make_request("POST", url, body)
    #     return response.json().get("guid", "Action not initiated")
    #
    # def initiate_uc_function_survey(self, uc_server_guid: str) -> str:
    #     """ Initiate survey of a Unity Catalog server. Async Version.
    #     Parameters
    #     ----------
    #     Unity Catalog_server_guid : str
    #         The GUID of the Kafka server to be surveyed.
    #
    #     server : str, optional
    #         The name of the server. If not provided, the default server name is used.
    #
    #     Returns
    #     -------
    #     str
    #         The GUID of the initiated action or "Action not initiated" if the action was not initiated.
    #
    #     """
    #     loop = asyncio.get_event_loop()
    #     response = loop.run_until_complete(self._async_initiate_uc_server_survey(uc_server_guid))
    #     return response
    #
    # async def _async_initiate_uc_server_survey(self, uc_server_guid: str) -> str:
    #     """ Initiate survey of a Unity Catalog server. Async Version.
    #     Parameters
    #     ----------
    #     Unity Catalog_server_guid : str
    #         The GUID of the Kafka server to be surveyed.
    #
    #     server : str, optional
    #         The name of the server. If not provided, the default server name is used.
    #
    #     Returns
    #     -------
    #     str
    #         The GUID of the initiated action or "Action not initiated" if the action was not initiated.
    #
    #     """
    #     server = self.view_server if server is None else server
    #     url = (f"{self.curation_command_root}/governance-action-types/"
    #            f"initiate")
    #
    #     body = {"class": "InitiateGovernanceActionTypeRequestBody",
    #             "governanceActionTypeQualifiedName": "AssetSurvey:survey-unity-catalog-server", "actionTargets": [
    #             {"class": "NewActionTarget", "actionTargetName": "serverToSurvey", "actionTargetGUID": uc_server_guid}]}
    #     response = await self._async_make_request("POST", url, body)
    #     return response.json().get("guid", "Action not initiated")
    #
    # def initiate_uc_server_survey(self, uc_server_guid: str) -> str:
    #     """ Initiate survey of a Unity Catalog server. Async Version.
    #     Parameters
    #     ----------
    #     Unity Catalog_server_guid : str
    #         The GUID of the Kafka server to be surveyed.
    #
    #     server : str, optional
    #         The name of the server. If not provided, the default server name is used.
    #
    #     Returns
    #     -------
    #     str
    #         The GUID of the initiated action or "Action not initiated" if the action was not initiated.
    #
    #     """
    #     loop = asyncio.get_event_loop()
    #     response = loop.run_until_complete(self._async_initiate_uc_server_survey(uc_server_guid))
    #     return response
    #
    # async def _async_initiate_uc_server_survey(self, uc_server_guid: str) -> str:
    #     """ Initiate survey of a Unity Catalog server. Async Version.
    #     Parameters
    #     ----------
    #     Unity Catalog_server_guid : str
    #         The GUID of the Kafka server to be surveyed.
    #
    #     server : str, optional
    #         The name of the server. If not provided, the default server name is used.
    #
    #     Returns
    #     -------
    #     str
    #         The GUID of the initiated action or "Action not initiated" if the action was not initiated.
    #
    #     """
    #     server = self.view_server if server is None else server
    #     url = (f"{self.curation_command_root}/governance-action-types/"
    #            f"initiate")
    #
    #     body = {"class": "InitiateGovernanceActionTypeRequestBody",
    #             "governanceActionTypeQualifiedName": "AssetSurvey:survey-unity-catalog-server", "actionTargets": [
    #             {"class": "NewActionTarget", "actionTargetName": "serverToSurvey", "actionTargetGUID": uc_server_guid}]}
    #     response = await self._async_make_request("POST", url, body)
    #     return response.json().get("guid", "Action not initiated")
    #
    # def initiate_uc_server_survey(self, uc_server_guid: str) -> str:
    #     """ Initiate survey of a Unity Catalog server. Async Version.
    #     Parameters
    #     ----------
    #     Unity Catalog_server_guid : str
    #         The GUID of the Kafka server to be surveyed.
    #
    #     server : str, optional
    #         The name of the server. If not provided, the default server name is used.
    #
    #     Returns
    #     -------
    #     str
    #         The GUID of the initiated action or "Action not initiated" if the action was not initiated.
    #
    #     """
    #     loop = asyncio.get_event_loop()
    #     response = loop.run_until_complete(self._async_initiate_uc_server_survey(uc_server_guid))
    #     return response

    #
    #   Initiate general engine action
    #

    async def _async_initiate_engine_action(
            self,
            governance_engine_name: str,
            qualified_name: str,
            domain_identifier: int,
            display_name: str,
            description: str,
            request_source_guids: list[str],
            action_targets: list[dict],
            received_guards: list[str],
            start_time: datetime = None,
            request_type: str = None,
            request_parameters: dict = None,
            process_name: str = None,
            request_src_name: Optional[str] = None,
            originator_svc_name: Optional[str] = None,
            originator_eng_name: Optional[str] = None,
    ) -> str:
        """Initiate an engine action.

        Async version.

        Parameters
        ----------
        governance_engine_name : str
            The name of the governance engine that should execute the request (path parameter
            required by the REST endpoint -- .../governance-engines/{governanceEngineName}/
            engine-actions/initiate -- see AutomatedCurationResource.java).
        qualified_name : str
            The unique name for the engine action.
        domain_identifier : int
            The domain identifier.
        display_name : str
            The display name.
        description : str
            The description.
        request_source_guids : list[str]
            The GUIDs of the request sources.
        action_targets : list[dict]
            The action targets.
        received_guards : list[str]
            The received guards.
        start_time : datetime
            The start time.
        request_type : str
            The request type.
        request_parameters : dict
            The request parameters.
        process_name : str
            The process name.
        request_src_name : str, optional
            The request source name.
        originator_svc_name : str, optional
            The originator service name.
        originator_eng_name : str, optional
            The originator engine name.

        Returns
        -------
        str
            The GUID of the initiated action, or "Action not initiated".

        Raises
        ------
        PyegeriaException
            If there is an error in communication or processing.

        Notes
        -----
        For more information see: https://egeria-project.org/concepts/engine-action
        """
        start_time = (
            datetime.now() if start_time is None else start_time
        )
        url = f"{self.ref_curation_command_base}/governance-engines/{governance_engine_name}/engine-actions/initiate"

        body = {
            "class": "InitiateEngineActionRequestBody",
            "qualifiedName": qualified_name + str(int(start_time.timestamp())),
            "domainIdentifier": domain_identifier,
            "displayName": display_name,
            "description": description,
            # Egeria's InitiateEngineActionRequestBody names: requestSourceGUIDs and
            # startTime were dropped silently, so the action started at once (ISSUE-164)
            "actionSourceGUIDs": request_source_guids,
            "actionTargets": action_targets,
            "receivedGuards": received_guards,
            "startDate": int(start_time.timestamp() * 1000),
            "requestType": request_type,
            "requestParameters": request_parameters,
            "processName": process_name,
            "requestSourceName": request_src_name,
            "originatorServiceName": originator_svc_name,
            "originatorEngineName": originator_eng_name,
        }

        new_body = body_slimmer(body)

        response = await self._async_make_request("POST", url, new_body)
        return response.json().get("guid", "Action not initiated")

    def initiate_engine_action(
            self,
            governance_engine_name: str,
            qualified_name: str,
            domain_identifier: int,
            display_name: str,
            description: str,
            request_source_guids: list[str],
            action_targets: list[dict],
            received_guards: list[str],
            start_time: datetime = None,
            request_type: str = None,
            request_parameters: dict = None,
            process_name: str = None,
            request_src_name: Optional[str] = None,
            originator_svc_name: Optional[str] = None,
            originator_eng_name: Optional[str] = None,
    ) -> str:
        """Initiate an engine action.

        Parameters
        ----------
        governance_engine_name : str
            The name of the governance engine that should execute the request.
        qualified_name : str
            The unique name for the engine action.
        domain_identifier : int
            The domain identifier.
        display_name : str
            The display name.
        description : str
            The description.
        request_source_guids : list[str]
            The GUIDs of the request sources.
        action_targets : list[dict]
            The action targets.
        received_guards : list[str]
            The received guards.
        start_time : datetime
            The start time.
        request_type : str
            The request type.
        request_parameters : dict
            The request parameters.
        process_name : str
            The process name.
        request_src_name : str, optional
            The request source name.
        originator_svc_name : str, optional
            The originator service name.
        originator_eng_name : str, optional
            The originator engine name.

        Returns
        -------
        str
            The GUID of the initiated action, or "Action not initiated".
        """
        response = run_sync(
            self._async_initiate_engine_action(
                governance_engine_name=governance_engine_name,
                qualified_name=qualified_name,
                domain_identifier=domain_identifier,
                display_name=display_name,
                description=description,
                request_source_guids=request_source_guids,
                action_targets=action_targets,
                received_guards=received_guards,
                start_time=start_time,
                request_type=request_type,
                request_parameters=request_parameters,
                process_name=process_name,
                request_src_name=request_src_name,
                originator_svc_name=originator_svc_name,
                originator_eng_name=originator_eng_name,
            )
        )
        return response

    async def _async_get_catalog_targets(
            self,
            integ_connector_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: str | dict = "CatalogTarget",
            body: Optional[dict | FilterRequestBody] = None,
            **kwargs: Unpack[ListFilters],
    ) -> list | str:
        """Retrieve the list of catalog target metadata elements.

        Async version.

        Parameters
        ----------
        integ_connector_guid : str
            The GUID of the integration connector to retrieve catalog targets for.
        start_from : int, default 0
            The index from which to start fetching.
        page_size : int, default 0
            The maximum number to fetch.
        output_format : str, default "JSON"
            The desired output format (e.g., "JSON", "DICT").
        report_spec : str | dict, default "CatalogTarget"
            The report specification to use for formatting.
        body : dict | FilterRequestBody, optional
            The request body.
        **kwargs : Any
            Additional keyword arguments to pass to the request.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        list | str
            List of catalog targets.

        Raises
        ------
        PyegeriaInvalidParameterException
            If the API response indicates an error (non-200 status code).
        PyegeriaAPIException
            If the API response indicates a server side error.
        PyegeriaUnauthorizedException
            If the user is not authorized.

        Notes
        -----
        For more information see: https://egeria-project.org/concepts/catalog-target
        """

        validate_guid(integ_connector_guid)

        url = f"{self.ref_curation_command_base}/integration-connectors/{integ_connector_guid}/catalog-targets"

        response = await self._async_get_name_request(url, name_required=False, _type=self.CATALOG_TARGET_LABEL,
                                                      _gen_output=functools.partial(
                                                          self._generate_catalog_target_output,
                                                          integ_connector_guid=integ_connector_guid),
                                                      start_from=start_from, page_size=page_size,
                                                      output_format=output_format, report_spec=report_spec, body=body, **{"filter_string": None, **kwargs})

        return response

    def get_catalog_targets(
            self,
            integ_connector_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: str | dict = "CatalogTarget",
            body: Optional[dict | FilterRequestBody] = None,
            **kwargs: Unpack[ListFilters],
    ) -> list | str:
        """Retrieve the list of catalog target metadata elements.

        Parameters
        ----------
        integ_connector_guid : str
            The GUID of the integration connector to retrieve catalog targets for.
        start_from : int, default 0
            The index from which to start fetching.
        page_size : int, default 0
            The maximum number to fetch.
        output_format : str, default "JSON"
            The desired output format (e.g., "JSON", "DICT").
        report_spec : str | dict, default "CatalogTarget"
            The report specification to use for formatting.
        body : dict | FilterRequestBody, optional
            The request body.
        **kwargs : Any
            Additional keyword arguments to pass to the request.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        list | str
            List of catalog targets.
        """

        response = run_sync(
            self._async_get_catalog_targets(
                integ_connector_guid=integ_connector_guid,
                start_from=start_from,
                page_size=page_size,
                output_format=output_format,
                report_spec=report_spec,
                body=body,
                **kwargs,
            )
        )
        return response

    async def _async_get_catalog_target(
            self,
            relationship_guid: str,
            output_format: str = "JSON",
            report_spec: str | dict = "CatalogTarget",
            body: Optional[dict | GetRequestBody] = None,
            **kwargs: Unpack[GetFilters],
    ) -> dict | str:
        """Retrieve a specific catalog target associated with an integration connector.

        Async version.

        Parameters
        ----------
        relationship_guid : str
            The GUID of the catalog target relationship to retrieve.
        output_format : str, default "JSON"
            The desired output format.
        report_spec : str | dict, default "CatalogTarget"
            The report specification.
        body : dict | GetRequestBody, optional
            The request body.
        **kwargs : Any
            Additional keyword arguments to pass to the request.

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        dict | str
            JSON structure of the catalog target.

        Raises
        ------
        PyegeriaInvalidParameterException
            If the API response indicates an error (non-200 status code).
        PyegeriaAPIException
            If the API response indicates a server side error.
        PyegeriaUnauthorizedException
            If the user is not authorized.

        Notes
        -----
        For more information see: https://egeria-project.org/concepts/catalog-target
        """

        validate_guid(relationship_guid)

        url = f"{self.ref_curation_command_base}/catalog-targets/{relationship_guid}"
        response = await self._async_get_guid_request(
            url,
            _type=self.CATALOG_TARGET_LABEL,
            _gen_output=self._generate_catalog_target_output,
            output_format=output_format,
            report_spec=report_spec,
            body=body,
            **kwargs,
        )
        return response

    def get_catalog_target(
            self,
            relationship_guid: str,
            output_format: str = "JSON",
            report_spec: str | dict = "CatalogTarget",
            body: Optional[dict | GetRequestBody] = None,
            **kwargs: Unpack[GetFilters],
    ) -> dict | str:
        """Retrieve a specific catalog target associated with an integration connector.

        Parameters
        ----------
        relationship_guid : str
            The GUID of the catalog target relationship to retrieve.
        output_format : str, default "JSON"
            The desired output format.
        report_spec : str | dict, default "CatalogTarget"
            The report specification.
        body : dict | GetRequestBody, optional
            The request body.
        **kwargs : Any
            Additional keyword arguments to pass to the request.

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        dict | str
            JSON structure of the catalog target.
        """

        response = run_sync(
            self._async_get_catalog_target(
                relationship_guid=relationship_guid,
                output_format=output_format,
                report_spec=report_spec,
                body=body,
                **kwargs,
            )
        )
        return response

    @staticmethod
    def _catalog_target_properties(catalog_target_name: str, connection_name: Optional[str],
                                   metadata_src_qual_name: Optional[str], config_properties: Optional[dict],
                                   template_properties: Optional[dict], permitted_sync: Optional[str],
                                   delete_method: Optional[str]) -> dict:
        """Build the CatalogTargetProperties for add/update_catalog_target, omitting unset fields.
        `template_properties` maps to Egeria's `templates` (template name -> template GUID)."""
        props = {
            "class": "CatalogTargetProperties",
            "catalogTargetName": catalog_target_name,
            "connectionName": connection_name,
            "metadataSourceQualifiedName": metadata_src_qual_name,
            "configurationProperties": config_properties,
            "templates": template_properties,
            "permittedSynchronization": permitted_sync,
            "deleteMethod": delete_method,
        }
        return {k: v for k, v in props.items() if v is not None}

    async def _async_add_catalog_target(
            self,
            integ_connector_guid: str,
            metadata_element_guid: str,
            catalog_target_name: str,
            connection_name: Optional[str] = None,
            metadata_src_qual_name: Optional[str] = None,
            config_properties: dict = None,
            template_properties: dict = None,
            permitted_sync: Optional[str] = None,
            delete_method: Optional[str] = None,
    ) -> str:
        """Add a catalog target to an integration connector.

        Async version.

        Parameters
        ----------
        integ_connector_guid : str
            The GUID of the integration connector.
        metadata_element_guid : str
            The GUID of the metadata element to be cataloged.
        catalog_target_name : str
            The name of the catalog target.
        connection_name : str, optional
            The name of the connection to use.
        metadata_src_qual_name : str, optional
            The qualified name of the metadata source.
        config_properties : dict, optional
            Configuration properties for the catalog target.
        template_properties : dict, optional
            Template properties for the catalog target.
        permitted_sync : str, optional
            The permitted synchronization direction (BOTH_DIRECTIONS, FROM_THIRD_PARTY or TO_THIRD_PARTY).
            Unset - inherit the connector's setting: Egeria uses the connector's registered
            permittedSynchronization when the target's is null. On an update, unset leaves it unchanged.
        delete_method : str, optional
            The delete method for the catalog target (LOOK_FOR_LINEAGE, ARCHIVE, SOFT_DELETE or PURGE).
            Unset - inherit the connector's setting; on an update, unset leaves it unchanged.

        Returns
        -------
        str
            The GUID of the relationship created.

        Raises
        ------
        PyegeriaException
            If there is an error in communication or processing.

        Notes
        -----
        For more information see: https://egeria-project.org/concepts/catalog-target
        """

        validate_guid(integ_connector_guid)
        validate_guid(metadata_element_guid)

        url = f"{self.ref_curation_command_base}/integration-connectors/{integ_connector_guid}/catalog-targets/{metadata_element_guid}"

        # ISSUE-156: Egeria takes NewRelationshipRequestBody with CatalogTargetProperties
        # (AssetMakerResource.addCatalogTarget); there is no CatalogTargetRequestBody class.
        body = {
            "class": "NewRelationshipRequestBody",
            "properties": self._catalog_target_properties(
                catalog_target_name, connection_name, metadata_src_qual_name,
                config_properties, template_properties, permitted_sync, delete_method,
            ),
        }

        guid = await self._async_new_relationship_request(url, ["CatalogTargetProperties"], body)
        return guid or "No Guid returned"

    def add_catalog_target(
            self,
            integ_connector_guid: str,
            metadata_element_guid: str,
            catalog_target_name: str,
            connection_name: Optional[str] = None,
            metadata_src_qual_name: Optional[str] = None,
            config_properties: dict = None,
            template_properties: dict = None,
            permitted_sync: Optional[str] = None,
            delete_method: Optional[str] = None,
    ) -> str:
        """Add a catalog target to an integration connector.

        Parameters
        ----------
        integ_connector_guid : str
            The GUID of the integration connector.
        metadata_element_guid : str
            The GUID of the metadata element to be cataloged.
        catalog_target_name : str
            The name of the catalog target.
        connection_name : str, optional
            The name of the connection to use.
        metadata_src_qual_name : str, optional
            The qualified name of the metadata source.
        config_properties : dict, optional
            Configuration properties for the catalog target.
        template_properties : dict, optional
            Template properties for the catalog target.
        permitted_sync : str, optional
            The permitted synchronization direction (BOTH_DIRECTIONS, FROM_THIRD_PARTY or TO_THIRD_PARTY).
            Unset - inherit the connector's setting: Egeria uses the connector's registered
            permittedSynchronization when the target's is null. On an update, unset leaves it unchanged.
        delete_method : str, optional
            The delete method for the catalog target (LOOK_FOR_LINEAGE, ARCHIVE, SOFT_DELETE or PURGE).
            Unset - inherit the connector's setting; on an update, unset leaves it unchanged.

        Returns
        -------
        str
            The GUID of the relationship created.
        """

        response = run_sync(
            self._async_add_catalog_target(
                integ_connector_guid=integ_connector_guid,
                metadata_element_guid=metadata_element_guid,
                catalog_target_name=catalog_target_name,
                connection_name=connection_name,
                metadata_src_qual_name=metadata_src_qual_name,
                config_properties=config_properties,
                template_properties=template_properties,
                permitted_sync=permitted_sync,
                delete_method=delete_method,
            )
        )
        return response

    async def _async_update_catalog_target(
            self,
            relationship_guid: str,
            catalog_target_name: str,
            connection_name: Optional[str] = None,
            metadata_src_qual_name: Optional[str] = None,
            config_properties: dict = None,
            template_properties: dict = None,
            permitted_sync: Optional[str] = None,
            delete_method: Optional[str] = None,
    ) -> None:
        """Update a catalog target.

        Async version.

        Parameters
        ----------
        relationship_guid : str
            The GUID of the catalog target relationship to update.
        catalog_target_name : str
            The name of the catalog target.
        connection_name : str, optional
            The name of the connection to use.
        metadata_src_qual_name : str, optional
            The qualified name of the metadata source.
        config_properties : dict, optional
            Configuration properties for the catalog target.
        template_properties : dict, optional
            Template properties for the catalog target.
        permitted_sync : str, optional
            The permitted synchronization direction (BOTH_DIRECTIONS, FROM_THIRD_PARTY or TO_THIRD_PARTY).
            Unset - inherit the connector's setting: Egeria uses the connector's registered
            permittedSynchronization when the target's is null. On an update, unset leaves it unchanged.
        delete_method : str, optional
            The delete method for the catalog target (LOOK_FOR_LINEAGE, ARCHIVE, SOFT_DELETE or PURGE).
            Unset - inherit the connector's setting; on an update, unset leaves it unchanged.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
            If there is an error in communication or processing.

        Notes
        -----
        For more information see: https://egeria-project.org/concepts/catalog-target
        """

        validate_guid(relationship_guid)

        url = f"{self.ref_curation_command_base}/catalog-targets/{relationship_guid}/update"

        # ISSUE-156: Egeria takes UpdateRelationshipRequestBody with CatalogTargetProperties
        # (AssetMakerResource.updateCatalogTarget).
        body = {
            "class": "UpdateRelationshipRequestBody",
            "properties": self._catalog_target_properties(
                catalog_target_name, connection_name, metadata_src_qual_name,
                config_properties, template_properties, permitted_sync, delete_method,
            ),
        }

        await self._async_update_relationship_request(url, ["CatalogTargetProperties"], body)

    def update_catalog_target(
            self,
            relationship_guid: str,
            catalog_target_name: str,
            connection_name: Optional[str] = None,
            metadata_src_qual_name: Optional[str] = None,
            config_properties: dict = None,
            template_properties: dict = None,
            permitted_sync: Optional[str] = None,
            delete_method: Optional[str] = None,
    ) -> None:
        """Update a catalog target.

        Parameters
        ----------
        relationship_guid : str
            The GUID of the catalog target relationship to update.
        catalog_target_name : str
            The name of the catalog target.
        connection_name : str, optional
            The name of the connection to use.
        metadata_src_qual_name : str, optional
            The qualified name of the metadata source.
        config_properties : dict, optional
            Configuration properties for the catalog target.
        template_properties : dict, optional
            Template properties for the catalog target.
        permitted_sync : str, optional
            The permitted synchronization direction (BOTH_DIRECTIONS, FROM_THIRD_PARTY or TO_THIRD_PARTY).
            Unset - inherit the connector's setting: Egeria uses the connector's registered
            permittedSynchronization when the target's is null. On an update, unset leaves it unchanged.
        delete_method : str, optional
            The delete method for the catalog target (LOOK_FOR_LINEAGE, ARCHIVE, SOFT_DELETE or PURGE).
            Unset - inherit the connector's setting; on an update, unset leaves it unchanged.

        Returns
        -------
        None
        """

        run_sync(
            self._async_update_catalog_target(
                relationship_guid=relationship_guid,
                catalog_target_name=catalog_target_name,
                connection_name=connection_name,
                metadata_src_qual_name=metadata_src_qual_name,
                config_properties=config_properties,
                template_properties=template_properties,
                permitted_sync=permitted_sync,
                delete_method=delete_method,
            )
        )

    async def _async_remove_catalog_target(self, relationship_guid: str) -> None:
        """Remove a catalog target.

        Async version.

        Parameters
        ----------
        relationship_guid : str
            The GUID of the catalog target relationship to remove.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
            If there is an error in communication or processing.

        Notes
        -----
        For more information see: https://egeria-project.org/concepts/catalog-target
        """

        validate_guid(relationship_guid)

        url = f"{self.ref_curation_command_base}/catalog-targets/{relationship_guid}/remove"

        await self._async_make_request("POST", url)

    def remove_catalog_target(self, relationship_guid: str) -> None:
        """Remove a catalog target.

        Parameters
        ----------
        relationship_guid : str
            The GUID of the catalog target relationship to remove.

        Returns
        -------
        None
        """
        run_sync(self._async_remove_catalog_target(relationship_guid))

    #
    #   Get information about technologies
    #

    async def _async_get_tech_types_for_open_metadata_type(
            self,
            type_name: str,
            tech_name: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: str | dict = "TechType",
            body: Optional[dict | FilterRequestBody] = None,
            **kwargs: Unpack[ListFilters],
    ) -> list | str:
        """Retrieve the list of technology types linked to an open metadata type.

        Async version.

        Parameters
        ----------
        type_name : str
            The name of the open metadata type.
        tech_name : str
            The name of the technology type to filter by.
        start_from : int, default 0
            The index from which to start fetching.
        page_size : int, default 0
            The maximum number to fetch.
        output_format : str, default "JSON"
            The desired output format.
        report_spec : str | dict, default "TechType"
            The report specification to use for formatting.
        body : dict | FilterRequestBody, optional
            The request body.
        **kwargs : Any
            Additional keyword arguments to pass to the request.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        list | str
            List of technology types.

        Raises
        ------
        PyegeriaException
            If there is an error in communication or processing.

        Notes
        -----
        More information can be found at: https://egeria-project.org/types
        """

        url = f"{self.ref_curation_command_base}/open-metadata-types/{type_name}/technology-types"
        response = await self._async_get_name_request(url, name_required=False, _type=self.TECH_TYPE_ENTITY_LABEL,
                                                      _gen_output=self._generate_tech_type_output,
                                                      start_from=start_from,
                                                      page_size=page_size, output_format=output_format,
                                                      report_spec=report_spec, body=body, **{"filter_string": tech_name, **kwargs})

        return response

    def get_tech_types_for_open_metadata_type(
            self,
            type_name: str,
            tech_name: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: str | dict = "TechType",
            body: Optional[dict | FilterRequestBody] = None,
            **kwargs: Unpack[ListFilters],
    ) -> list | str:
        """Retrieve the list of technology types linked to an open metadata type.

        Parameters
        ----------
        type_name : str
            The name of the open metadata type.
        tech_name : str
            The name of the technology type to filter by.
        start_from : int, default 0
            The index from which to start fetching.
        page_size : int, default 0
            The maximum number to fetch.
        output_format : str, default "JSON"
            The desired output format.
        report_spec : str | dict, default "TechType"
            The report specification to use for formatting.
        body : dict | FilterRequestBody, optional
            The request body.
        **kwargs : Any
            Additional keyword arguments to pass to the request.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        list | str
            List of technology types.
        """
        response = run_sync(
            self._async_get_tech_types_for_open_metadata_type(
                type_name=type_name,
                tech_name=tech_name,
                start_from=start_from,
                page_size=page_size,
                output_format=output_format,
                report_spec=report_spec,
                body=body,
                **kwargs,
            )
        )
        return response

    async def _async_get_tech_type_detail(
            self,
            filter_string: Optional[str] = None,
            body: Optional[dict | FilterRequestBody] = None,
            output_format: str = "JSON",
            report_spec: str | dict = "TechType",
            **kwargs,
    ) -> list | str:
        """Retrieve the details of the named technology type.

        This name should be the name of the technology type and contain no wild cards.
        Async version.

        Parameters
        ----------
        filter_string : str, optional
            The name of the technology type to retrieve detailed information for.
        body : dict | FilterRequestBody, optional
            The request body. If provided, it overrides other parameters.
        output_format : str, default "JSON"
            The desired output format.
        report_spec : str | dict, default "TechType"
            The report specification to use for formatting.
        **kwargs : dict, optional
            Additional query parameters.

        Returns
        -------
        list | str
            Detailed information for the specified technology type, or "no type found".

        Raises
        ------
        PyegeriaException
            If there is an error in communication or processing.

        Notes
        -----
        More information can be found at: https://egeria-project.org/concepts/deployed-implementation-type
        """

        url = f"{self.ref_curation_command_base}/technology-types/by-name"
        if body is None:
            body = {
                "class": "FilterRequestBody",
                "filter": filter_string
            }

        response = await self._async_make_request("POST", url, body)
        element = response.json().get("element", NO_ELEMENTS_FOUND)
        if type(element) is str:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format != 'JSON':
            logger.info(f"Found elements, output format: {output_format} and report_spec: {report_spec}")
            return self._generate_tech_type_output(element, filter_string, "ValidMetadataValue",
                                                   output_format, report_spec)
        return element

    def get_tech_type_detail(
            self,
            filter_string: Optional[str] = None,
            body: Optional[dict | FilterRequestBody] = None,
            output_format: str = "JSON",
            report_spec: str | dict = "TechType",
            **kwargs,
    ) -> list | str:
        """Retrieve the details of the named technology type.

        This name should be the name of the technology type and contain no wild cards.

        Parameters
        ----------
        filter_string : str, optional
            The name of the technology type to retrieve detailed information for.
        body : dict | FilterRequestBody, optional
            The request body. If provided, it overrides other parameters.
        output_format : str, default "JSON"
            The desired output format.
        report_spec : str | dict, default "TechType"
            The report specification to use for formatting.
        **kwargs : dict, optional
            Additional query parameters.

        Returns
        -------
        list | str
            Detailed information for the specified technology type, or "no type found".
        """

        response = run_sync(
            self._async_get_tech_type_detail(
                filter_string=filter_string,
                body=body,
                output_format=output_format,
                report_spec=report_spec,
                **kwargs,
            )
        )
        return response


    async def _async_get_tech_type_hierarchy(
            self,
            filter_string: Optional[str] = None,
            body: Optional[dict | FilterRequestBody] = None,
            output_format: str = "JSON",
            report_spec: str | dict = "TechType",
            **kwargs,
    ) -> list | str:
        """Retrieve the hierarchy of the named technology type.

        This name should be the name of the technology type and contain no wild cards.
        Async version.

        Parameters
        ----------
        filter_string : str, optional
            The name of the technology type to retrieve the hierarchy for.
        body : dict | FilterRequestBody, optional
            The request body. If provided, it overrides other parameters.
        output_format : str, default "JSON"
            The desired output format.
        report_spec : str | dict, default "TechType"
            The report specification to use for formatting.
        **kwargs : dict, optional
            Additional query parameters.

        Returns
        -------
        list | str
            The hierarchy of technology types, or "no type found".

        Raises
        ------
        PyegeriaException
            If there is an error in communication or processing.

        Notes
        -----
        More information can be found at: https://egeria-project.org/concepts/deployed-implementation-type
        """

        if filter_string == "*":
            filter_string = "Root Technology Type"

        url = f"{self.ref_curation_command_base}/technology-types/hierarchy"
        if body is None:
            body = {
                "class": "FilterRequestBody",
                "filter": filter_string
            }
        body_s = body_slimmer(body)

        response = await self._async_make_request("POST", url, body_s)
        element = response.json().get("element", NO_ELEMENTS_FOUND)
        if type(element) is str:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format != 'JSON':
            logger.info(f"Found elements, output format: {output_format} and report_spec: {report_spec}")
            return self._generate_tech_type_output(element, filter_string, "ValidMetadataValue",
                                                   output_format, report_spec)
        return element

    def get_tech_type_hierarchy(
            self,
            filter_string: Optional[str] = None,
            body: Optional[dict | FilterRequestBody] = None,
            output_format: str = "JSON",
            report_spec: str | dict = "TechType",
            **kwargs,
    ) -> list | str:
        """Retrieve the hierarchy of the named technology type.

        This name should be the name of the technology type and contain no wild cards.

        Parameters
        ----------
        filter_string : str, optional
            The name of the technology type to retrieve the hierarchy for.
        body : dict | FilterRequestBody, optional
            The request body. If provided, it overrides other parameters.
        output_format : str, default "JSON"
            The desired output format.
        report_spec : str | dict, default "TechType"
            The report specification to use for formatting.
        **kwargs : dict, optional
            Additional query parameters.

        Returns
        -------
        list | str
            The hierarchy of technology types, or "no type found".
        """

        response = run_sync(
            self._async_get_tech_type_hierarchy(
                filter_string=filter_string,
                body=body,
                output_format=output_format,
                report_spec=report_spec,
                **kwargs,
            )
        )
        return response





    async def _async_get_template_guid_for_technology_type(self, type_name: str, **kwargs) -> str:
        """Retrieve the template GUID associated with the given technology type.

        Async version.

        Parameters
        ----------
        type_name : str
            The name of the technology type.
        **kwargs : Any
            Additional keyword arguments to pass to the request.

        Returns
        -------
        str
            The GUID of the template. Raises PyegeriaException, naming the technology type, when the type
            or its catalog template is missing on the server.
        """
        details = await self._async_get_tech_type_detail(type_name, **kwargs)
        if not isinstance(details, dict):
            # Returning None here sent "templateGUID": null and failed later with no useful message
            # (round-trip probe 2026-11-12): name what's missing instead.
            raise PyegeriaException(
                response=f"No technology type '{type_name}' on this Egeria server, so there is no catalog "
                         f"template to create from.",
                context={"type_name": type_name, "reason": "technology type not found"},
            )
        catalog_templates = details.get("catalogTemplates") or []
        if not catalog_templates:
            # Fallback for YAML File Secrets Collection to Keystore File template
            if type_name == "YAML File Secrets Collection":
                return await self._async_get_template_guid_for_technology_type("Keystore File", **kwargs)

            raise PyegeriaException(
                response=f"No catalog template is registered for technology type '{type_name}' on this Egeria server.",
                context={"type_name": type_name, "reason": "catalogTemplates is empty or missing"},
            )
        return catalog_templates[0].get("relatedElement", {}).get("elementHeader", {}).get("guid", None)

    def get_template_guid_for_technology_type(self, type_name: str, **kwargs) -> str:
        """Retrieve the template GUID associated with the given technology type.

        Parameters
        ----------
        type_name : str
            The name of the technology type.
        **kwargs : Any
            Additional keyword arguments to pass to the request.

        Returns
        -------
        str
            The GUID of the template. Raises PyegeriaException, naming the technology type, when the type
            or its catalog template is missing on the server.
        """
        response = run_sync(
            self._async_get_template_guid_for_technology_type(type_name, **kwargs)
        )
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    async def _async_find_technology_types(
        self,
        search_string: str = "*",
        starts_with: bool = False,
        ends_with: bool = False,
        ignore_case: bool = True,
        metadata_element_type: Optional[str] = None,
        metadata_element_subtypes: Optional[list[str]] = None,
        include_only_relationships: Optional[list[str]] = None,
        skip_relationships: Optional[list[str]] = None,
        graph_query_depth: int = 3,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: Optional[str | dict] = "TechType",
        body: Optional[dict | SearchStringRequestBody] = None,
        **kwargs
    ) -> list | str:
        """Retrieve the list of technology types that contain the search string.

        Async version.

        Parameters
        ----------
        search_string : str, default "*"
            The search string we are looking for.
        starts_with : bool, default False
            Whether to search technology types that start with the given search string.
        ends_with : bool, default False
            Whether to search technology types that end with the given search string.
        ignore_case : bool, default True
            Whether to ignore case while searching technology types.
        metadata_element_type : str, optional
            Metadata element type to search for.
        metadata_element_subtypes : list[str], optional
            Subtypes to filter.
        include_only_relationships : list[str], optional
            Only include these relationship types.
        skip_relationships : list[str], optional
            Relationship types to skip.
        graph_query_depth : int, default 3
            Depth of graph traversal.
        start_from : int, default 0
            The index from which to start fetching.
        page_size : int, default 0
            The maximum number to fetch in a single request.
        output_format : str, default "JSON"
            The format of the output.
        report_spec : str | dict, default "TechType"
            The report specification.
        body : dict | SearchStringRequestBody, optional
            The request body.
        **kwargs : dict, optional
            Additional parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        list | str
            List of elements describing the technology - or "no tech found" if not found.

        Raises
        ------
        PyegeriaException
            If there is an error in communication or processing.

        Notes
        -----
        For more information see: https://egeria-project.org/concepts/deployed-implementation-type
        """
        url = f"{self.ref_curation_command_base}/technology-types/by-search-string"

        # Set defaults for technology types if not provided in kwargs
        if 'limit_results_by_status' not in kwargs:
            kwargs['limit_results_by_status'] = ["ACTIVE"]
        if 'sequencing_order' not in kwargs:
            kwargs['sequencing_order'] = "PROPERTY_ASCENDING"
        if 'sequencing_property' not in kwargs:
            kwargs['sequencing_property'] = "qualifiedName"

        metadata_element_type = kwargs.pop("metadata_element_type", metadata_element_type)

        # Merge explicit parameters with kwargs
        params = {
            'search_string': search_string,
            'body': body,
            'starts_with': starts_with,
            'ends_with': ends_with,
            'ignore_case': ignore_case,
            'metadata_element_type': metadata_element_type,
            'metadata_element_subtypes': metadata_element_subtypes,
            'include_only_relationships': include_only_relationships,
            'skip_relationships': skip_relationships,
            'graph_query_depth': graph_query_depth,
            'start_from': start_from,
            'page_size': page_size,
            'output_format': output_format,
            'report_spec': report_spec
        }
        params.update(kwargs)

        # Filter out None values, but keep search_string even if None (it's required)
        params = {k: v for k, v in params.items() if v is not None or k == 'search_string'}

        return await self._async_find_request(url, _type="TechType", _gen_output=self._generate_tech_type_output,
                                              **params)


    @deprecated_names(metadata_element_type_name="metadata_element_type")
    def find_technology_types(
            self,
            search_string: str = "*",
            starts_with: bool = False,
            ends_with: bool = False,
            ignore_case: bool = True,
            metadata_element_type: Optional[str] = None,
            metadata_element_subtypes: Optional[list[str]] = None,
            include_only_relationships: Optional[list[str]] = None,
            skip_relationships: Optional[list[str]] = None,
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = "TechType",
            body: Optional[dict | SearchStringRequestBody] = None,
            **kwargs
    ) -> list | str:
        """Retrieve the list of technology types that contain the search string.

        Parameters
        ----------
        search_string : str, default "*"
            The search string we are looking for.
        starts_with : bool, default False
            Whether to search technology types that start with the given search string.
        ends_with : bool, default False
            Whether to search technology types that end with the given search string.
        ignore_case : bool, default True
            Whether to ignore case while searching.
        metadata_element_type : str, optional
            Metadata element type to search for.
        metadata_element_subtypes : list[str], optional
            List of metadata element subtypes.
        include_only_relationships : list[str], optional
            Only include these relationship types.
        skip_relationships : list[str], optional
            Relationship types to skip.
        graph_query_depth : int, default 3
            Depth of graph traversal.
        start_from : int, default 0
            The index from which to start fetching results.
        page_size : int, default 0
            The maximum number of results to fetch in a single request.
        output_format : str, default "JSON"
            Output format: "MD", "LIST", "FORM", "REPORT", "DICT", "MERMAID" or "JSON".
        report_spec : str | dict, default "TechType"
            Report specification for output formatting.
        body : dict | SearchStringRequestBody, optional
            Request body. If provided, overrides other parameters.
        **kwargs : dict, optional
            Additional query parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        list | str
            List of technology types in the requested format.
        """
        return run_sync(
            self._async_find_technology_types(
                search_string=search_string,
                starts_with=starts_with,
                ends_with=ends_with,
                ignore_case=ignore_case,
                metadata_element_type=metadata_element_type,
                metadata_element_subtypes=metadata_element_subtypes,
                include_only_relationships=include_only_relationships,
                skip_relationships=skip_relationships,
                graph_query_depth=graph_query_depth,
                start_from=start_from,
                page_size=page_size,
                output_format=output_format,
                report_spec=report_spec,
                body=body,
                **kwargs
            )
        )

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    async def _async_find_technology_types_body(
        self,
        search_string: str = "*",
        starts_with: bool = False,
        ends_with: bool = False,
        ignore_case: bool = True,
        anchor_domain: Optional[str] = None,
        metadata_element_type: Optional[str] = None,
        metadata_element_subtypes: Optional[list[str]] = None,
        skip_relationships: Optional[list[str]] = None,
        include_only_relationships: Optional[list[str]] = None,
        skip_classified_elements: Optional[list[str]] = None,
        include_only_classified_elements: Optional[list[str]] = None,
        graph_query_depth: int = 3,
        governance_zone_filter: Optional[list[str]] = None,
        as_of_time: Optional[str] = None,
        relationship_page_size: int = 0,
        limit_results_by_status: list[str] = ["ACTIVE"],
        sequencing_order: str = "PROPERTY_ASCENDING",
        sequencing_property: str = "qualifiedName",
        output_format: str = "JSON",
        report_spec: str | dict = "TechType",
        start_from: int = 0,
        page_size: int = 0,
        property_names: Optional[list[str]] = None,
        body: Optional[dict | SearchStringRequestBody] = None,
        **kwargs
    ) -> list | str:
        """Retrieve the list of technology types that contain the search string. Async version.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.
        """
        metadata_element_type = kwargs.pop("metadata_element_type", metadata_element_type)
        kwargs.pop("effective_time", None)

        return await self._async_find_technology_types(
            search_string=search_string,
            starts_with=starts_with,
            ends_with=ends_with,
            ignore_case=ignore_case,
            anchor_domain=anchor_domain,
            metadata_element_subtypes=metadata_element_subtypes,
            skip_relationships=skip_relationships,
            include_only_relationships=include_only_relationships,
            skip_classified_elements=skip_classified_elements,
            include_only_classified_elements=include_only_classified_elements,
            graph_query_depth=graph_query_depth,
            governance_zone_filter=governance_zone_filter,
            as_of_time=as_of_time,
            relationship_page_size=relationship_page_size,
            limit_results_by_status=limit_results_by_status,
            sequencing_order=sequencing_order,
            sequencing_property=sequencing_property,
            output_format=output_format,
            report_spec=report_spec,
            start_from=start_from,
            page_size=page_size,
            property_names=property_names,
            body=body,
            **{"metadata_element_type": metadata_element_type, **kwargs}
        )


    @deprecated_names(metadata_element_type_name="metadata_element_type")
    def find_technology_types_body(
        self,
        search_string: str = "*",
        starts_with: bool = False,
        ends_with: bool = False,
        ignore_case: bool = True,
        anchor_domain: Optional[str] = None,
        metadata_element_type: Optional[str] = None,
        metadata_element_subtypes: Optional[list[str]] = None,
        skip_relationships: Optional[list[str]] = None,
        include_only_relationships: Optional[list[str]] = None,
        skip_classified_elements: Optional[list[str]] = None,
        include_only_classified_elements: Optional[list[str]] = None,
        graph_query_depth: int = 3,
        governance_zone_filter: Optional[list[str]] = None,
        as_of_time: Optional[str] = None,
        relationship_page_size: int = 0,
        limit_results_by_status: list[str] = ["ACTIVE"],
        sequencing_order: str = "PROPERTY_ASCENDING",
        sequencing_property: str = "qualifiedName",
        output_format: str = "JSON",
        report_spec: str | dict = "TechType",
        start_from: int = 0,
        page_size: int = 0,
        property_names: Optional[list[str]] = None,
        body: Optional[dict | SearchStringRequestBody] = None,
        **kwargs
    ) -> list | str:
        """Retrieve the list of technology types using a full request body.

        Parameters
        ----------
        search_string : str, default "*"
            The search string we are looking for.
        starts_with : bool, default False
            Whether to search technology types that start with the given search string.
        ends_with : bool, default False
            Whether to search technology types that end with the given search string.
        ignore_case : bool, default True
            Whether to ignore case while searching.
        anchor_domain : str, optional
            Anchor domain to filter.
        metadata_element_type : str, optional
            Metadata element type to search for.
        metadata_element_subtypes : list[str], optional
            Subtypes to filter.
        skip_relationships : list[str], optional
            Relationship types to skip.
        include_only_relationships : list[str], optional
            Only include these relationship types.
        skip_classified_elements : list[str], optional
            Skip elements with these classifications.
        include_only_classified_elements : list[str], optional
            Only include elements with these classifications.
        graph_query_depth : int, default 3
            Depth of graph traversal.
        governance_zone_filter : list[str], optional
            Governance zones to filter.
        as_of_time : str, optional
            As of time for the query.
        relationship_page_size : int, default 0
            Page size for relationships.
        limit_results_by_status : list[str], default ["ACTIVE"]
            Limit results by status.
        sequencing_order : str, default "PROPERTY_ASCENDING"
            Sequencing order.
        sequencing_property : str, default "qualifiedName"
            Sequencing property.
        output_format : str, default "JSON"
            The desired output format.
        report_spec : str | dict, default "TechType"
            The report specification.
        start_from : int, default 0
            The index from which to start fetching.
        page_size : int, default 0
            The maximum number to fetch.
        property_names : list[str], optional
            List of property names to include.
        body : dict | SearchStringRequestBody, optional
            The request body.
        **kwargs : dict, optional
            Additional parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        list | str
            List of technology types in the requested format.

        Raises
        ------
        PyegeriaException
            If there is an error in communication or processing.

        Notes
        -----
        For more information see: https://egeria-project.org/concepts/deployed-implementation-type
        """
        return run_sync(
            self._async_find_technology_types_body(
                search_string=search_string,
                starts_with=starts_with,
                ends_with=ends_with,
                ignore_case=ignore_case,
                anchor_domain=anchor_domain,
                metadata_element_type=metadata_element_type,
                metadata_element_subtypes=metadata_element_subtypes,
                skip_relationships=skip_relationships,
                include_only_relationships=include_only_relationships,
                skip_classified_elements=skip_classified_elements,
                include_only_classified_elements=include_only_classified_elements,
                graph_query_depth=graph_query_depth,
                governance_zone_filter=governance_zone_filter,
                as_of_time=as_of_time,
                relationship_page_size=relationship_page_size,
                limit_results_by_status=limit_results_by_status,
                sequencing_order=sequencing_order,
                sequencing_property=sequencing_property,
                output_format=output_format,
                report_spec=report_spec,
                start_from=start_from,
                page_size=page_size,
                property_names=property_names,
                body=body,
                **kwargs
            )
        )

    async def _async_get_all_technology_types(
            self,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: str = "TechType",
            **kwargs: Unpack[SearchFilters],
    ) -> list | str:
        """Retrieve all technology types.

        Async version.

        Parameters
        ----------
        start_from : int, default 0
            The index from which to start fetching.
        page_size : int, default 0
            The maximum number to fetch.
        output_format : str, default "JSON"
            The desired output format.
        report_spec : str, default "TechType"
            The report specification.
        **kwargs : Any
            Additional keyword arguments to pass to the request.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        list | str
            List of all technology types.
        """
        return await self._async_find_technology_types(start_from=start_from,
                                                       page_size=page_size, output_format=output_format,
                                                       report_spec=report_spec, **{"search_string": "*", **kwargs})

    def get_all_technology_types(
            self,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: str = "TechType",
            **kwargs: Unpack[SearchFilters],
    ) -> list | str:
        """Retrieve all technology types.

        Parameters
        ----------
        start_from : int, default 0
            The index from which to start fetching.
        page_size : int, default 0
            The maximum number to fetch.
        output_format : str, default "JSON"
            The desired output format.
        report_spec : str, default "TechType"
            The report specification.
        **kwargs : Any
            Additional keyword arguments to pass to the request.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        list | str
            List of all technology types.
        """
        return self.find_technology_types(start_from=start_from, page_size=page_size,
                                          output_format=output_format, report_spec=report_spec, **{"search_string": "*", **kwargs})

    def print_engine_action_summary(self, governance_action: dict):
        """Print a summary of a governance engine action.

        Parameters
        ----------
        governance_action : dict
            The governance action to print a summary for.
        """
        if governance_action:
            name = governance_action.get("displayName")
            if not name:
                name = governance_action.get("qualifiedName")
            action_status = governance_action.get("action_status")
            completion_guards = governance_action.get("completion_guards", [])
            process_name = governance_action.get("process_name", "\t")
            completion_message = governance_action.get("completion_message", "")

            print(
                f"{action_status}\n\t| {name}\t| {process_name}\t| "
                f"{', '.join(map(str, completion_guards))}\t| {completion_message}"
            )

    def print_engine_actions(self):
        """Print all the engine actions."""
        # The View Server has no list-all engine-actions endpoint (ISSUE-151); EngineAction
        # is an Asset in 6.2, so the asset search is the list-all.
        governance_actions = self.find_engine_actions("*")
        if governance_actions is not None and isinstance(governance_actions, list):
            for x in range(len(governance_actions)):
                self.print_engine_action_summary(governance_actions[x])

    async def _async_get_technology_type_elements(
            self,
            filter_string: str,
            effective_time: Optional[str] = None,
            start_from: int = 0,
            page_size: int = 0,
            get_templates: bool = False,
            output_format: str = "JSON",
            report_spec: str = "Tech-Type-Elements",
            body: Optional[dict | FilterRequestBody] = None,
            **kwargs,
    ) -> list | str:
        """Retrieve the elements for the requested deployed implementation type.

        There are no wildcards allowed in the name. Async version.

        Parameters
        ----------
        filter_string : str
            The name of the deployed technology implementation type to retrieve elements for.
        effective_time : str, optional
            Effective time of the query. If not specified will default to any effective time.
            Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601).
        start_from : int, default 0
            The index from which to start fetching the results.
        page_size : int, default 0
            The maximum number of results to fetch in a single request. Default is `0`.
        get_templates : bool, default False
            Whether to include templates in the results.
        output_format : str, default "JSON"
            The desired output format (e.g., "JSON", "DICT").
        report_spec : str, default "Tech-Type-Elements"
            The report specification to use for formatting.
        body : dict | FilterRequestBody, optional
            The request body. If provided, it overrides other parameters.
        **kwargs : Any
            Additional keyword arguments to pass to the request.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        list | str
            List of elements describing the technology - or "no tech found" if not found.

        Raises
        ------
        PyegeriaInvalidParameterException
            If the API response indicates an error (non-200 status code).
        PyegeriaAPIException
            If the API response indicates a server side error.
        PyegeriaUnauthorizedException
            If the user is not authorized.

        Notes
        -----
        For more information see: https://egeria-project.org/concepts/deployed-implementation-type

        Sample JSON Body:
        ```json
        {
          "class": "FilterRequestBody",
          "filter": "File System Directory",
          "effectiveTime": "2023-10-27T10:00:00",
          "skipClassifiedElements": ["Template"],
          "startFrom": 0,
          "pageSize": 100
        }
        ```
        """

        # ISSUE-83: skipClassifiedElements must be [] to skip nothing (include
        # templates), not [""] -- a list containing an empty string is sent to
        # Egeria as a request to skip elements classified with an empty-string
        # classification name, which the server correctly rejects with
        # OMAG-COMMON-400-018 "The type name  ... is not recognized". That
        # made every get_technology_type_elements(get_templates=True) call
        # fail outright, silently masked downstream by callers that treat any
        # 400 as "no elements found" -- e.g. an entire Tech Catalog technology
        # type listing renders as empty (self-consistent, easy to mistake for
        # correct) instead of surfacing the real error.
        skip_classified_elements = [] if get_templates else ["Template"]
        validate_name(filter_string)

        url = (
            f"{self.ref_curation_command_base}/technology-types/elements"
        )
        if body is None:
            body = {
                    "class" : "FilterRequestBody",
                    "filter": filter_string,
                    "effectiveTime": effective_time,
                    "skipClassifiedElements": skip_classified_elements,
                    "startFrom": start_from,
                    "pageSize": page_size,
                    **kwargs,
                    }

        response = await self._async_get_name_request(url, "TechTypeElement", self._generate_tech_type_element_output,
                                                      filter_string=None, start_from=start_from, page_size=page_size,
                                                      output_format=output_format,
                                                      report_spec=report_spec, body=body, **kwargs)
        return response


    def get_technology_type_elements(
            self,
            filter_string: str,
            effective_time: Optional[str] = None,
            start_from: int = 0,
            page_size: int = 0,
            get_templates: bool = False,
            output_format: str = "JSON",
            report_spec: str = "Tech-Type-Elements",
            body: Optional[dict | FilterRequestBody] = None,
            **kwargs,
    ) -> list | str:
        """Retrieve the elements for the requested deployed implementation type.

        There are no wildcards allowed in the name.

        Parameters
        ----------
        filter_string : str
            The name of the deployed technology implementation type to retrieve elements for.
        effective_time : str, optional
            Effective time of the query. If not specified will default to any effective time.
            Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601).
        start_from : int, default 0
            The index from which to start fetching the results.
        page_size : int, default 0
            The maximum number of results to fetch in a single request. Default is `0`.
        get_templates : bool, default False
            Whether to include templates in the results.
        output_format : str, default "JSON"
            The desired output format (e.g., "JSON", "DICT").
        report_spec : str, default "Tech-Type-Elements"
            The report specification to use for formatting.
        body : dict | FilterRequestBody, optional
            The request body. If provided, it overrides other parameters.
        **kwargs : Any
            Additional keyword arguments to pass to the request.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        list | str
            List of elements describing the technology - or "no tech found" if not found.

        Raises
        ------
        PyegeriaInvalidParameterException
            If the API response indicates an error (non-200 status code).
        PyegeriaAPIException
            If the API response indicates a server side error.
        PyegeriaUnauthorizedException
            If the user is not authorized.

        Notes
        -----
        For more information see: https://egeria-project.org/concepts/deployed-implementation-type
        """
        response = run_sync(
            self._async_get_technology_type_elements(
                filter_string=filter_string,
                effective_time=effective_time,
                start_from=start_from,
                page_size=page_size,
                get_templates=get_templates,
                output_format=output_format,
                report_spec=report_spec,
                body=body,
                **kwargs,
            )
        )
        return response


if __name__ == "__main__":
    print("Main-Automated Curation")
