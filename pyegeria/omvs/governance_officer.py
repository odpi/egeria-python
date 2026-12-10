"""PDX-License-Identifier: Apache-2.0
Copyright Contributors to the ODPi Egeria project.

This module provides access to the Governance Officer OMVS module.


"""

import asyncio
import os
import sys
from typing import Annotated, Literal, Union
from typing import Dict, List, Optional

from loguru import logger
from pydantic import Field
from pyegeria.models.models import renamed_field

from typing import Unpack
from pyegeria.core._route_all import routes_all_to
from pyegeria.core.request_filters import GetFilters, ListFilters, SearchFilters
from pyegeria.core._server_client import ServerClient
from pyegeria.view.base_report_formats import select_report_spec, get_report_spec_match
from pyegeria.view.output_formatter import (
    extract_mermaid_only,
    overlay_additional_values,
    populate_common_columns,
)

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
from pyegeria.core._exceptions import PyegeriaInvalidParameterException
from pyegeria.core._globals import NO_GUID_RETURNED
from pyegeria.models import (GetRequestBody, SearchStringRequestBody, FilterRequestBody, NewElementRequestBody,
                             ReferenceableProperties, TemplateRequestBody,
                             UpdateElementRequestBody, NewRelationshipRequestBody,
                             DeleteElementRequestBody, DeleteRelationshipRequestBody,
                             UpdateRelationshipRequestBody, ResultsRequestBody,
                             NewClassificationRequestBody, DeleteClassificationRequestBody)
from pyegeria.core.utils import dynamic_catch
from pyegeria.core.async_runner import run_sync
from pyegeria.core import egeria_6_4_names as e64
from pyegeria.core.egeria_6_4_bodies import checked_body, e64_url, refuse
from pyegeria.core import directory_layout as dl
from pyegeria.core import egeria_layout_names as layout
from pyegeria.core._exceptions import PyegeriaNotFoundException
from pyegeria.core.egeria_layout_gate import async_require_layout_types
from pyegeria.core.directory_layout import check_enforcement_mode

# GovernanceDefinitionProperties and every subclass in its @JsonSubTypes tree, from Egeria main
# (8de9572c, 2026-10-26; LayoutStandardRuleProperties from c1bea4b08b, 2026-12-04). Regenerate from the
# Java when Egeria adds a type; a hand-kept list missed DataQualityRuleProperties and others, so
# update_governance_definition refused them (ISSUE-158).
GOV_DEF_PROPERTIES_LIST = [
    "AnalyticalActionProcessProperties", "BusinessImperativeProperties", "CataloguingActionProcessProperties",
    "CertificationTypeProperties", "DataLensProperties", "DataProcessingPurposeProperties",
    "DataQualityRuleProperties", "DeletingActionProcessProperties", "ExceptionTypeProperties",
    "ExploringActionProcessProperties", "GovernanceActionProcessProperties", "GovernanceActionProcessStepProperties",
    "GovernanceActionProperties", "GovernanceActionTypeProperties", "GovernanceApproachProperties",
    "GovernanceControlProperties", "GovernanceDefinitionProperties", "GovernanceDriverProperties",
    "GovernanceMetricProperties", "GovernanceObligationProperties", "GovernancePolicyProperties",
    "GovernancePrincipleProperties", "GovernanceProcedureProperties", "GovernanceResponsibilityProperties",
    "GovernanceRuleProperties", "GovernanceStrategyProperties", "GovernanceZoneProperties",
    "LayoutStandardRuleProperties", "LicenseTypeProperties", "MethodologyProperties",
    "NamingStandardRuleProperties",
    "NotificationTypeProperties", "ProvisioningActionProcessProperties", "RegulationArticleProperties",
    "RegulationProperties", "RequirementProperties", "ResearchQuestionProperties",
    "RiskProperties", "SecurityAccessControlProperties", "ServiceAccessControlProperties",
    "ServiceLevelObjectiveProperties", "SubscribingActionProcessProperties", "SurveyingActionProcessProperties",
    "TermsAndConditionsProperties", "ThreatProperties",
]

GOV_BASIC_TYPES = ["BusinessImperative", "RegulationArticle", "Threat", "GovernancePrinciple", "GovernanceObligation",
                   "GovernanceApproach", "GovernanceProcessingPurpose"]



DEFAULT_BODY_SKELETON = {
    "effective_time": None, "limitResultsByStatus": ["ACTIVE"], "asOfTime": None, "sequencingOrder": None,
    "sequencingProperty": None, "filter": None,
    }


def base_path(client, view_server: str):
    return f"{client.platform_url}/servers/governance-officer/api/open-metadata/metadata-expert"


class GovernanceDefinitionProperties(ReferenceableProperties):
    class_: Annotated[Literal["GovernanceDefinitionProperties"], Field(alias="class")]
    identifier: str | None = None
    domainIdentifier: int | None = None
    summary: str | None = None
    scope: str | None = None
    usage: str | None = None
    importance: str | None = None
    implications: list[str] | None = None
    outcomes: list[str] | None = None
    results: list[str] | None = None
    user_defined_content_status: str | None = renamed_field("user_defined_content_status", "user_defined_status", "userDefinedStatus")


class GovernanceOfficer(ServerClient):
    """
    Client for the Governance Officer View Service.

    The Governance Officer View Service provides methods to manage governance
    definitions, peer definitions, and governance results.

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

    def __init__(self, view_server: str = None, platform_url: str = None, user_id: Optional[str] = None, user_pwd: Optional[str] = None,
                 token: Optional[str] = None, timeout: int = None, **kwargs):
        ServerClient.__init__(self, view_server, platform_url, user_id=user_id, user_pwd=user_pwd, token=token, timeout=timeout, **kwargs)
        self.view_server = self.server_name
        self.platform_url = self.platform_url
        self.user_id = self.user_id
        self.user_pwd = self.user_pwd

        self.url_marker = "governance-officer"

    #
    # Extract properties functions
    #
    def _generate_governance_definition_output(self, elements: list | dict, search_string: Optional[str] = None, element_type_name: Optional[str] = None,
                                               output_format: str = 'DICT', report_spec: dict | str = None,
                                               **kwargs) -> str | list:
        """
        Render governance definitions using the shared output pipeline.

        Parameters
        ----------
        elements : dict | list[dict]
            Element(s) returned by the OMVS.
        search_string : str
            The search string used to retrieve these elements (shown in preamble for some formats).
        element_type_name : str, optional
            Friendly type label to display (defaults to "Governance Definition").
        output_format : str
            One of: MD, FORM, REPORT, LIST, DICT, MERMAID, HTML.
        report_spec : dict | str, optional
            Either a label for a format set or a concrete format-set dict. When omitted, a sensible
            default for Governance Definitions is chosen, falling back to "Default".
        **kwargs: Additional arguments.

        Returns
        -------
        str | list
            Rendered output in the requested format.
        """
        return self._generate_formatted_output(
            elements=elements,
            query_string=search_string,
            entity_type=element_type_name or "Governance Definition",
            output_format=output_format,
            extract_properties_func=self._extract_gov_def_properties,
            report_spec=report_spec,
            **kwargs
        )

    #
    #
    #

    def _extract_gov_def_properties(self, element: dict, columns_struct: dict) -> dict:
        """
        Extract and populate governance definition properties into columns_struct.

        This follows the columns_struct pattern: fill from element.properties (camelCase), overlay header
        attributes, and derive any relationship-based columns that are explicitly requested.

        Args:
            element: The governance definition element
            columns_struct: The columns structure to populate

        Returns:
            dict: columns_struct with populated 'value' fields
        """
        # Use the common population pipeline to reduce duplication
        col_data = populate_common_columns(element, columns_struct,
                                           include_header=True,
                                           include_relationships=True,
                                           include_subject_area=True,
                                           mermaid_source_key='mermaidGraph',
                                           mermaid_dest_key='mermaid')
        
        element_header = element.get("elementHeader", {})
        zone_profile = element_header.get("zoneMembershipProfile", None )
        
        if zone_profile:
            cp = zone_profile.get('classificationProperties', {})
            zone_extra = {
                'total_membership': cp.get("totalMembership"),
                'type_membership': cp.get("typeMembership"),
                'anchored_total_membership': cp.get("anchoredTotalMembership"),
                'anchored_type_membership': cp.get("anchoredTypeMembership"),
                'all_total_membership': cp.get("allTotalMembership"),
                'all_type_membership': cp.get("allTypeMembership"),
                'analysis_time': cp.get("analysisTime"),
            }
            col_data = overlay_additional_values(col_data, zone_extra)

        return col_data

    def _extract_gov_def_list(self, element: Union[Dict, List[Dict]]) -> List[Dict]:
        """
        Normalize for a list of dictionaries.
        Args:
            element: Dict or List

        Returns:
            list of Dict

        """
        if isinstance(element, dict):
            return [self._extract_gov_def_properties(element)]
        elif isinstance(element, list):
            def_list = []
            for i in range(len(element)):
                def_list.append(self._extract_gov_def_properties(element[i]))
            return def_list
        else:
            return []

    def _extract_solution_components_properties(self, element: Union[Dict, List[Dict]]) -> dict:
        """
        Extract properties from a solution component element.

        Args:
            element: Dictionary containing element data

        Returns:
            Dictionary with extracted properties
        """

        guid = element['elementHeader'].get("guid", None)
        properties = element.get('glossaryCategoryProperties', element.get('properties', {}))
        display_name = properties.get("displayName", None)
        description = properties.get("description", None)
        component_type = properties.get("solutionComponentType", properties.get("componentType", None))
        version = properties.get("version", None)
        qualified_name = properties.get("qualifiedName", None)

        # Extract extended properties
        extended_props = properties.get("extendedProperties", None)
        extended_props_md = ""
        if extended_props:
            for key in extended_props.keys():
                extended_props_md += "{" + f" {key}: {extended_props[key]}" + " }, "

        # Extract additional properties
        additional_props = properties.get("additionalProperties", None)
        additional_props_md = ""
        if additional_props:
            for key in additional_props.keys():
                additional_props_md += "{" + f" {key}: {additional_props[key]}" + " }, "

        # Extract blueprints
        blueprints_md = ""
        blueprints = element.get('blueprints', None)
        if blueprints:
            for blueprint in blueprints:
                if 'relatedElement' in blueprint:
                    bp_q_name = blueprint["relatedElement"]['properties']['qualifiedName']
                    blueprints_md += f" {bp_q_name}, \n"
                elif 'blueprint' in blueprint:
                    bp_prop = blueprint['blueprint']['properties']
                    bp_name = bp_prop.get("displayName", None)
                    bp_desc = bp_prop.get("description", None)
                    blueprints_md += "{" + f" {bp_name}:\t {bp_desc}" + " },\n"

        # Extract parent components
        parent_comp_md = ""
        context = element.get("context", None)
        if context:
            parent_components = element.get('parentComponents', None)
            if parent_components:
                for parent_component in parent_components:
                    parent_comp_prop = parent_component['parentComponent']['properties']
                    parent_comp_name = parent_comp_prop.get("name", None)
                    parent_comp_desc = parent_comp_prop.get("description", None)
                    parent_comp_md += f" {parent_comp_name}"

        # Extract sub components
        sub_comp_md = ""
        # Egeria returns children as nestedSolutionComponents (SolutionComposition); there is no
        # subComponents field in any REST response (ISSUE-133).
        sub_components = element.get('nestedSolutionComponents', None)
        if sub_components:
            for sub_component in sub_components:
                sub_comp_prop = sub_component['relatedElement']['properties']
                sub_comp_name = sub_comp_prop.get("displayName", None)
                sub_comp_md += f" {sub_comp_name}"

        comp_graph = element.get('mermaidGraph', None)

        return {
            'guid': guid, 'qualified_name': qualified_name, 'display_name': display_name, 'description': description,
            'component_type': component_type, 'version': version, 'blueprints': blueprints_md,
            'parent_components': parent_comp_md, 'sub_components': sub_comp_md,
            'additional_properties': additional_props_md, 'extended_properties': extended_props_md,
            'mermaid_graph': comp_graph
            }

    #
    # Markdown output support
    #
    @dynamic_catch
    async def _async_create_governance_definition(self, body: dict | NewElementRequestBody) -> str:
        """ Create a governance definition. There are many kinds of governance definition and
            while the overall body structure is the same, many will have different property
            structures nested within them. A list is shown in the notes below.

        It may be of type:
            * BusinessImperative
            * RegulationArticle
            * Threat
            * GovernancePrinciple
            * GovernanceObligation
            * GovernanceApproach
            * GovernanceProcessingPurpose
            The type is added to the "typeName" property.

            Async Version.

        Parameters
        ----------
        body: dict
            A dictionary containing the definition of the governance definition to create.

        Returns
        -------

        str - guid of the definition created.

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----
        Governance definitions can be simple or anchored to a parent element -  Both are shown below. depending on
        which structure is used for the body.

        Many kinds of governance definition have additional properties added. Details are described in the UML diagrams
        on the website and summarized in the table below which shows the property class name and which types
        of governance definitions use it. The test_governance_officer module offers some usage examples.

        Property Class Name     |       Definition Types
        ===================================================================================
        GovernanceDefinitionProperties | BusinessImperative, RegulationArticle, Threat, GovernanceProcessingPurpose,
                                       | GovernancePrinciple, GovernanceObligation, GovernanceApproach
        GovernanceStrategyProperties   | GovernanceStrategy
        RegulationProperties           | Regulation
        GovernanceControlProperties    | GovernanceControl
        NamingStandardRuleProperties   | NamingStandardRule
        CertificationTypeProperties    | CertificationType
        LicenseTyoeProperties          | LicenseType
        GovernanceApproachProperties   | GovernanceApproach


        Generic simple governance body structure:
        {
          "class": "NewElementRequestBody",
          "properties": {
            "class" : "GovernanceDefinitionProperties",
            "typeName" : "enter the type of the governance definition",
            "domainIdentifier": 0,
            "documentIdentifier": "add unique name here",
            "title": "add short name here",
            "summary": "add summary here",
            "description": "add description here",
            "scope": "add scope of effect for this definition",
            "importance": "add importance for this definition",
            "implications": [],
            "outcomes": [],
            "results": [],
            "additionalProperties": {
              "property1" : "propertyValue1",
              "property2" : "propertyValue2"
            }
          }
        }

        Generic governance Body structure with Parent:
        {
          "class" : "NewGovernanceDefinitionRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false,
          "anchorGUID" : "add guid here",
          "isOwnAnchor": false,
          "parentGUID": "add guid here",
          "parentRelationshipTypeName": "add type name here",
          "parentRelationshipProperties": {
            "class": "RelationshipElementProperties",
            "propertyValueMap" : {
              "description" : {
                "class": "PrimitiveTypePropertyValue",
                "typeName": "string",
                "primitiveValue" : "New description"
              }
            }
          },
          "parentAtEnd1": false,
          "properties": {
            "class" : "GovernanceDefinitionProperties",
            "typeName" : "enter the type of the governance definition",
            "domainIdentifier": 0,
            "documentIdentifier": "add unique name here",
            "title": "add short name here",
            "summary": "add summary here",
            "description": "add description here",
            "scope": "add scope of effect for this definition",
            "importance": "add importance for this definition",
            "implications": [],
            "outcomes": [],
            "results": [],
            "additionalProperties": {
              "property1" : "propertyValue1",
              "property2" : "propertyValue2"
            },
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          }
        }

       """
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
               f"{self.url_marker}/governance-definitions")
        return await self._async_create_element_body_request(url, GOV_DEF_PROPERTIES_LIST, body)

    @dynamic_catch
    def create_governance_definition(self, body: dict | NewElementRequestBody) -> str:
        """ Create a governance definition. It may be of type:
            * BusinessImperative
            * RegulationArticle
            * Threat
            * GovernancePrinciple
            * GovernanceObligation
            * GovernanceApproach
            * GovernanceProcessingPurpose
            The type is added to the "typeName" property.

        Parameters
        ----------
 
        body: dict
            A dictionary containing the definition of the governance definition to create.

        Returns
        -------

        str - guid of the definition created.

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----
       Governance definitions can be simple or anchored to a parent element -  Both are shown below. depending on
        which structure is used for the body.

        Many kinds of governance definition have additional properties added. Details are described in the UML diagrams
        on the website and summarized in the table below which shows the property class name and which types
        of governance definitions use it. The test_governance_officer module offers some usage examples.

        Property Class Name     |       Definition Types
        ===================================================================================
        GovernanceDefinitionProperties | BusinessImperative, RegulationArticle, Threat, GovernanceProcessingPurpose,
                                       | GovernancePrinciple, GovernanceObligation, GovernanceApproach
        GovernanceStrategyProperties   | GovernanceStrategy
        RegulationProperties           | Regulation
        GovernanceControlProperties    | GovernanceControl
        NamingStandardRuleProperties   | NamingStandardRule
        CertificationTypeProperties    | CertificationType
        LicenseTyoeProperties          | LicenseType
        GovernanceApproachProperties   | GovernanceApproach

        Simple body structure:
        {
          "class": "NewElementRequestBody",
          "properties": {
            "class" : "GovernanceDefinitionProperties",
            "typeName" : "enter the type of the governance definition",
            "domainIdentifier": 0,
            "documentIdentifier": "add unique name here",
            "title": "add short name here",
            "summary": "add summary here",
            "description": "add description here",
            "scope": "add scope of effect for this definition",
            "importance": "add importance for this definition",
            "implications": [],
            "outcomes": [],
            "results": [],
            "additionalProperties": {
              "property1" : "propertyValue1",
              "property2" : "propertyValue2"
            }
          }
        }

        Body structure with Parent:
        {
          "class" : "NewGovernanceDefinitionRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false,
          "anchorGUID" : "add guid here",
          "isOwnAnchor": false,
          "parentGUID": "add guid here",
          "parentRelationshipTypeName": "add type name here",
          "parentRelationshipProperties": {
            "class": "RelationshipElementProperties",
            "propertyValueMap" : {
              "description" : {
                "class": "PrimitiveTypePropertyValue",
                "typeName": "string",
                "primitiveValue" : "New description"
              }
            }
          },
          "parentAtEnd1": false,
          "properties": {
            "class" : "GovernanceDefinitionProperties",
            "typeName" : "enter the type of the governance definition",
            "domainIdentifier": 0,
            "documentIdentifier": "add unique name here",
            "title": "add short name here",
            "summary": "add summary here",
            "description": "add description here",
            "scope": "add scope of effect for this definition",
            "importance": "add importance for this definition",
            "implications": [],
            "outcomes": [],
            "results": [],
            "additionalProperties": {
              "property1" : "propertyValue1",
              "property2" : "propertyValue2"
            },
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          }
        }


       """

        response = run_sync(self._async_create_governance_definition(body))
        return response

    @dynamic_catch
    async def _async_create_data_lens(self, body: dict | NewElementRequestBody) -> str:
        """Create a data lens governance definition. Async version.

        Parameters
        ----------
        body: dict
            A dict representing the details of the data lens to create.

        Returns
        -------
        str - the guid of the created data lens.

        Raises
        ------
        PyegeriaException
        ValidationError

        Notes
        ----
        Body structure like:
        {
          "class" : "NewElementRequestBody",
          "anchorGUID" : "add guid here",
          "isOwnAnchor": false,
          "parentGUID": "add guid here",
          "parentRelationshipTypeName": "add type name here",
          "parentRelationshipProperties": {
            "class": "RelationshipElementProperties",
            "propertyValueMap" : {
              "description" : {
                "class": "PrimitiveTypePropertyValue",
                "typeName": "string",
                "primitiveValue" : "New description"
              }
            }
          },
          "parentAtEnd1": false,
          "properties": {
            "class" : "DataLensProperties",
            "domainIdentifier": 0,
            "qualifiedName": "add unique name here",
            "displayName": "add short name here",
            "summary": "add summary here",
            "description": "add description here",
            "scope": "add scope of effect for this definition",
            "importance": "add importance for this definition",
            "businessImperatives" : [],
            "implications": [],
            "outcomes": [],
            "results": [],
            "dataCollectionStartTime" : "{{$isoTimestamp}}",
            "dataCollectionEndTime" : "{{$isoTimestamp}}",
            "dataValidityStartTime" : "{{$isoTimestamp}}",
            "dataValidityEndTime" : "{{$isoTimestamp}}",
            "dataCoverageStartTime" : "{{$isoTimestamp}}",
            "dataCoverageEndTime" : "{{$isoTimestamp}}",
            "minLongitude" : 0,
            "minLatitude" : 0,
            "maxLongitude" : 0,
            "maxLatitude" : 0,
            "minHeight" : 0,
            "maxHeight" : 0,
            "scopeElements" : {
              "add scope element name" : "add scope element GUID"
            },
            "additionalProperties": {
              "property1" : "propertyValue1",
              "property2" : "propertyValue2"
            },
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          },
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }
        """

        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
               f"{self.url_marker}/governance-definitions")
        return await self._async_create_element_body_request(url, ["DataLensProperties"], body)

    @dynamic_catch
    def create_data_lens(self, body: dict | NewElementRequestBody) -> str:
        """Create a data lens governance definition.

        Parameters
        ----------
        body: dict
            A dict representing the details of the data lens to create.

        Returns
        -------
        str - the guid of the created data lens.

        Raises
        ------
        PyegeriaException
        ValidationError

        Notes
        ----
        Body structure like:
        {
          "class" : "NewElementRequestBody",
          "anchorGUID" : "add guid here",
          "isOwnAnchor": false,
          "parentGUID": "add guid here",
          "parentRelationshipTypeName": "add type name here",
          "parentRelationshipProperties": {
            "class": "RelationshipElementProperties",
            "propertyValueMap" : {
              "description" : {
                "class": "PrimitiveTypePropertyValue",
                "typeName": "string",
                "primitiveValue" : "New description"
              }
            }
          },
          "parentAtEnd1": false,
          "properties": {
            "class" : "DataLensProperties",
            "domainIdentifier": 0,
            "qualifiedName": "add unique name here",
            "displayName": "add short name here",
            "summary": "add summary here",
            "description": "add description here",
            "scope": "add scope of effect for this definition",
            "importance": "add importance for this definition",
            "businessImperatives" : [],
            "implications": [],
            "outcomes": [],
            "results": [],
            "dataCollectionStartTime" : "{{$isoTimestamp}}",
            "dataCollectionEndTime" : "{{$isoTimestamp}}",
            "dataValidityStartTime" : "{{$isoTimestamp}}",
            "dataValidityEndTime" : "{{$isoTimestamp}}",
            "dataCoverageStartTime" : "{{$isoTimestamp}}",
            "dataCoverageEndTime" : "{{$isoTimestamp}}",
            "minLongitude" : 0,
            "minLatitude" : 0,
            "maxLongitude" : 0,
            "maxLatitude" : 0,
            "minHeight" : 0,
            "maxHeight" : 0,
            "scopeElements" : {
              "add scope element name" : "add scope element GUID"
            },
            "additionalProperties": {
              "property1" : "propertyValue1",
              "property2" : "propertyValue2"
            },
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          },
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }
        """

        return run_sync(self._async_create_data_lens(body))

    @dynamic_catch
    async def _async_create_governance_definition_from_template(self, body: dict | TemplateRequestBody) -> str:
        """ Create a new metadata element to represent a governance definition using an existing metadata element
            as a template. The template defines additional classifications and relationships that should be added to
            the new element. Async version.

        Parameters
        ----------
 
        body: dict
            A dictionary containing the definition of the governance definition to create.

        Returns
        -------

        str - guid of the governance definition created.

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----
        https://egeria-project.org/concepts/governance-definition

        Body structure:

        {
          "class" : "TemplateRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false,
          "anchorGUID" : "add guid here",
          "isOwnAnchor": false,
          "parentGUID": "add guid here",
          "parentRelationshipTypeName": "add type name here",
          "parentRelationshipProperties": {
            "class": "RelationshipElementProperties",
            "propertyValueMap" : {
              "description" : {
                "class": "PrimitiveTypePropertyValue",
                "typeName": "string",
                "primitiveValue" : "New description"
              }
            }
          },
          "parentAtEnd1": false,
          "templateGUID": "add guid here",
          "replacementProperties": {
            "class": "EntityElementProperties",
            "propertyValueMap" : {
              "description" : {
                "class": "PrimitiveTypePropertyValue",
                "typeName": "string",
                "primitiveValue" : "New description"
              }
            }
          },
          "placeholderPropertyValues":  {
            "placeholder1" : "propertyValue1",
            "placeholder2" : "propertyValue2"
          }
        }

       """
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
               f"{self.url_marker}/governance-definitions/from-template")

        if isinstance(body, TemplateRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._template_request_adapter.validate_python(body)
        else:
            raise PyegeriaInvalidParameterException(
                additional_info={"reason": "body must be a dict or TemplateRequestBody"})

        json_body = validated_body.model_dump_json(indent=2, exclude_none=True, by_alias=True)
        logger.info(json_body)
        resp = await self._async_make_request("POST", url, json_body, is_json=True)
        logger.info(f"Created governance definition from template with GUID: {resp.json().get('guid')}")
        return resp.json().get("guid", NO_GUID_RETURNED)

    @dynamic_catch
    def create_governance_definition_from_template(self, body: dict | TemplateRequestBody) -> str:
        """ Create a new metadata element to represent a governance definition using an existing metadata element
            as a template. The template defines additional classifications and relationships that should be added to
            the new element.

        Parameters
        ----------
 
        body: dict
            A dictionary containing the definition of the governance definition to create.

        Returns
        -------

        str - guid of the governance definition created.

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----
        https://egeria-project.org/concepts/governance-definition

        Body structure:
 
        {
          "class" : "TemplateRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false,
          "anchorGUID" : "add guid here",
          "isOwnAnchor": false,
          "parentGUID": "add guid here",
          "parentRelationshipTypeName": "add type name here",
          "parentRelationshipProperties": {
            "class": "RelationshipElementProperties",
            "propertyValueMap" : {
              "description" : {
                "class": "PrimitiveTypePropertyValue",
                "typeName": "string",
                "primitiveValue" : "New description"
              }
            }
          },
          "parentAtEnd1": false,
          "templateGUID": "add guid here",
          "replacementProperties": {
            "class": "EntityElementProperties",
            "propertyValueMap" : {
              "description" : {
                "class": "PrimitiveTypePropertyValue",
                "typeName": "string",
                "primitiveValue" : "New description"
              }
            }
          },
          "placeholderPropertyValues":  {
            "placeholder1" : "propertyValue1",
            "placeholder2" : "propertyValue2"
          }
        }

       """

        response = run_sync(self._async_create_governance_definition_from_template(body))
        return response

    @dynamic_catch
    async def _async_update_governance_definition(self, guid: str, body: dict | UpdateElementRequestBody) -> None:
        """ Update the properties of a governance definition. Async Version.

        Parameters
        ----------
        guid: str
            guid of the governance definition to update.
        body: dict
            A dictionary containing the updates to the governance definition.
        replace_all_properties: bool, optional
            Whether to replace all properties with those provided in the body or to merge with existing properties.

        Returns
        -------

        None

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:
        {
          "class" : "UpdateElementRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false,
          "properties": {
            "class" : "GovernanceDefinitionProperties",
            "typeName" : "Add type name here",
            "qualifiedName": "add unique name here",
            "displayName": "add short name here",
            "description": "add description here",
            "namespacePath": "add namespace for this structure",
            "versionIdentifier": "add version for this structure",
            "additionalProperties": {
              "property1" : "propertyValue1",
              "property2" : "propertyValue2"
            },
            "extendedProperties": {
              "property1" : "propertyValue1",
              "property2" : "propertyValue2"
            },
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          }
        }
        """

        url = (
            f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
            f"{self.url_marker}/governance-definitions/"
            f"{guid}/update")
        await self._async_update_element_body_request(url, GOV_DEF_PROPERTIES_LIST, body)

    def update_governance_definition(self, guid: str, body: dict | UpdateElementRequestBody) -> None:
        """ Update the properties of a governance definition.

        Parameters
        ----------
        guid: str
            guid of the governance definition to update.
        body: dict
            A dictionary containing the updates to the governance definition.
        replace_all_properties: bool, optional
            Whether to replace all properties with those provided in the body or to merge with existing properties.

        Returns
        -------

        None

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:
        {
          "class" : "UpdateElementRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false,
          "properties": {
            "class" : "GovernanceDefinitionProperties",
            "typeName" : "Add type name here",
            "qualifiedName": "add unique name here",
            "displayName": "add short name here",
            "description": "add description here",
            "namespacePath": "add namespace for this structure",
            "versionIdentifier": "add version for this structure",
            "additionalProperties": {
              "property1" : "propertyValue1",
              "property2" : "propertyValue2"
            },
            "extendedProperties": {
              "property1" : "propertyValue1",
              "property2" : "propertyValue2"
            },
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          }
        }
        """
        run_sync(self._async_update_governance_definition(guid, body))

    @dynamic_catch
    async def _async_delete_governance_definition(self, definition_guid: str,
                                                  body: Optional[dict | DeleteElementRequestBody] = None,
                                                  cascade: bool = False) -> None:
        """ Delete a governance definition. Async Version.

        Parameters
        ----------
        definition_guid: str
            The guid of the governance definition to delete.

        cascade: bool, optional, defaults to True
            If true, a cascade delete is performed.

        body: dict DeleteElementRequestBodyt, optional, default = None
            A dict representing the details of the relationship.

        Returns
        -------
        Nothing

        Raises
        ------
        PyegeriaInvalidParameterException
          If the client passes incorrect parameters on the request - such as bad URLs or invalid values
        ValidationException
          Raised by pydantic when the request body is invalid.
        NotAuthorizedException
          The principle specified by the user_id does not have authorization for the requested action

        Notes
        _____
        JSON Structure looks like:
        {
          "class" : "MetadataSourceRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }
        """
        url = (
            f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/governance-officer/governance-definitions/"
            f"{definition_guid}/delete")
        await self._async_delete_element_request(url, body, cascade)
        logger.info(f"Deleted collection {definition_guid} with cascade {cascade}")

    def delete_governance_definition(self, definition_guid: str, body: Optional[dict | DeleteElementRequestBody] = None,
                                     cascade: bool = False) -> None:
        """Delete a governance definition.

        Parameters
        ----------
        definition_guid: str
            The guid of the governance definition to delete.

        cascade: bool, optional, defaults to True
            If true, a cascade delete is performed.

        body: dict DeleteElementRequestBodyt, optional, default = None
            A dict representing the details of the relationship.

        Returns
        -------
        Nothing

        Raises
        ------
        PyegeriaInvalidParameterException
          If the client passes incorrect parameters on the request - such as bad URLs or invalid values
        ValidationException
          Raised by pydantic when the request body is invalid.
        NotAuthorizedException
          The principle specified by the user_id does not have authorization for the requested action

        Notes
        _____
        JSON Structure looks like:
        {
          "class" : "MetadataSourceRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }
        """
        run_sync(self._async_delete_governance_definition(definition_guid, body, cascade))

    @dynamic_catch
    async def _async_link_peer_definitions(self, definition_guid1: str, relationship_type: str, definition_guid2: str,
                                           body: dict = None | NewRelationshipRequestBody) -> str | None:
        """ Attach two peer governance definitions. Request body is optional. Async Version.

        Parameters
        ----------
        definition_guid1: str
            guid of the first governance definition to link.
        definition_guid2: str
            guid of the second governance definition to link.
        relationship_type: str
            Relationship type name linking the governance definitions..
        body: dict
            The body describing the link between the two segments.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----
        The relationshipTypeNme can be:
        * GovernanceDriverLink between governance drivers (GovernanceStrategy, BusinessImperative, Regulation,
        RegulationArticle, Threat).
        * GovernancePolicyLink between governance policies (GovernancePrinciple, GovernanceObligation,
        GovernanceApproach).
        * GovernanceControlLink between governance controls (GovernanceRule, GovernanceProcess,
        GovernanceResponsibility, GovernanceProcedure, SecurityAccessControl).

        Body structure:
        {
          "class" : "RelationshipRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false,
          "properties": {
            "class": "PeerDefinitionProperties",
            "description": "",
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          }
        }
        """
        url = (
            f"{self.platform_url}/s"
            f"ervers/{self.view_server}/api/open-metadata/governance-officer/governance-definitions/"
            f"{definition_guid1}/peer-definitions/{relationship_type}/{definition_guid2}/attach")

        relationship_guid = await self._async_new_relationship_request(url, "PeerDefinitionProperties", body)
        logger.info(f"Linked {definition_guid1} -> {definition_guid2}")
        return relationship_guid

    @dynamic_catch
    def link_peer_definitions(self, definition_guid1: str, relationship_type: str, definition_guid2: str,
                              body: Optional[dict | NewElementRequestBody] = None) -> str | None:
        """ Attach two peer governance definitions. Async Version.

        Parameters
        ----------
        definition_guid1: str
            guid of the first governance definition to link.
        definition_guid2: str
            guid of the second governance definition to link.
        relationship_type: str
            Relationship type name linking the governance definitions..
        body: dict
            The body describing the link between the two segments.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----
        The relationshipTypeNme can be:
        * GovernanceDriverLink between governance drivers (GovernanceStrategy, BusinessImperitive, Regulation,
        RegulationArticle, Threat).
        * GovernancePolicyLink between governance policies (GovernancePrinciple, GovernanceObligation,
        GovernanceApproach).
        * GovernanceControlLink between governance controls (GovernanceRule, GovernanceProcess,
        GovernanceResponsibility, GovernanceProcedure, SecurityAccessControl).

        Body structure:
        {
          "class" : "RelationshipRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false,
          "properties": {
            "class": "PeerDefinitionProperties",
            "description": "",
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          }
        }
        """
        return run_sync(
            self._async_link_peer_definitions(definition_guid1, relationship_type, definition_guid2, body))

    @dynamic_catch
    async def _async_detach_peer_definitions(self, definition_guid1: str, relationship_type: str, definition_guid2: str,
                                             body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Detach two peer governance definitions. Request body is optional. Async Version.

        Parameters
        ----------
        definition_guid1: str
            guid of the first governance definition to link.
        definition_guid2: str
            guid of the second governance definition to link.
        relationship_type: str
            Relationship type name linking the governance definitions..
        body: dict, optional
            The body describing the link between the two segments.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:

        {
          "class": "MetadataSourceRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime": "{{$isoTimestamp}}",
          "forLineage": false,
          "forDuplicateProcessing": false
        }
        """
        url = (
            f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
            f"{self.url_marker}/governance-definitions/"
            f"{definition_guid1}/peer-definitions/{relationship_type}/{definition_guid2}/detach")
        await self._async_delete_relationship_request(url, body)
        logger.info(f"Detached peer definitions: {definition_guid1} -> {definition_guid2}")

    @dynamic_catch
    def detach_peer_definitions(self, definition_guid1: str, relationship_type: str, definition_guid2: str,
                                body: dict = None | DeleteRelationshipRequestBody) -> None:
        """ Detach two peer governance definitions. Request body is optional.

        Parameters
        ----------
        definition_guid1: str
            guid of the first governance definition to link.
        definition_guid2: str
            guid of the second governance definition to link.
        relationship_type: str
            Relationship type name linking the governance definitions..
        body: dict, optional
            The body describing the link between the two segments.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:

        {
          "class": "MetadataSourceRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime": "{{$isoTimestamp}}",
          "forLineage": false,
          "forDuplicateProcessing": false
        }
        """
        run_sync(
            self._async_detach_peer_definitions(definition_guid1, relationship_type, definition_guid2, body))

    @dynamic_catch
    async def _async_attach_supporting_definitions(self, definition_guid1: str, relationship_type: str,
                                                   definition_guid2: str,
                                                   body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """ Attach a supporting governance definition. Request body is optional.
            The relationshipTypeNme can be:
            * GovernanceResponse between governance drivers (GovernanceStrategy, BusinessImperative, Regulation,
            RegulationArticle, Threat) and governance policies (GovernancePrinciple, GovernanceObligation,
            GovernanceApproach).
            * GovernanceImplementation between governance policies (GovernancePrinciple, GovernanceObligation,
            GovernanceApproach) and governance controls (GovernanceRule, GovernanceProcess, GovernanceResponsibility,
            GovernanceProcedure, SecurityAccessControl).

        Async Version.

        Parameters
        ----------
        definition_guid1: str
            guid of the first governance definition to link.
        definition_guid2: str
            guid of the second governance definition to link.
        relationship_type: str
            Relationship type name linking the governance definitions..
        body: dict
            The body describing the link between the two segments.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:
         {
          "class" : "RelationshipRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false,
          "properties": {
            "class": "SupportingDefinitionProperties",
            "rationale": "",
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          }
        }
        """
        url = (
            f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
            f"{self.url_marker}/governance-definitions/"
            f"{definition_guid1}/supporting-definitions/{relationship_type}/{definition_guid2}/attach")
        relationship_guid = await self._async_new_relationship_request(url, "SupportingDefinitionProperties", body)
        logger.info(f"Linked {definition_guid1} -> {definition_guid2}")
        return relationship_guid

    @dynamic_catch
    def attach_supporting_definitions(self, definition_guid1: str, relationship_type: str, definition_guid2: str,
                                      body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """ Attach a supporting governance definition. Request body is optional.
            The relationshipTypeNme can be:
            * GovernanceResponse between governance drivers (GovernanceStrategy, BusinessImperative, Regulation,
            RegulationArticle, Threat) and governance policies (GovernancePrinciple, GovernanceObligation,
            GovernanceApproach).
            * GovernanceImplementation between governance policies (GovernancePrinciple, GovernanceObligation,
            GovernanceApproach) and governance controls (GovernanceRule, GovernanceProcess, GovernanceResponsibility,
            GovernanceProcedure, SecurityAccessControl).

        Parameters
        ----------
        definition_guid1: str
            guid of the first governance definition to link.
        definition_guid2: str
            guid of the second governance definition to link.
        relationship_type: str
            Relationship type name linking the governance definitions..
        body: dict
            The body describing the link between the two segments.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:
        {
          "class" : "RelationshipRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false,
          "properties": {
            "class": "SupportingDefinitionProperties",
            "rationale": "",
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          }
        }
        """
        return run_sync(
            self._async_attach_supporting_definitions(definition_guid1, relationship_type, definition_guid2, body))

    @dynamic_catch
    async def _async_detach_supporting_definitions(self, definition_guid1: str, relationship_type: str,
                                                   definition_guid2: str,
                                                   body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Detach a governance definition from a supporting governance definition.
            Request body is optional. Async Version.

        Parameters
        ----------
        definition_guid1: str
            guid of the first governance definition to unlink.
        definition_guid2: str
            guid of the second governance definition to unlink.
        relationship_type: str
            Relationship type name linking the governance definitions..
        body: dict, optional
            The body describing the link between the two segments.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:
        {
          "class": "MetadataSourceRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime": "{{$isoTimestamp}}",
          "forLineage": false,
          "forDuplicateProcessing": false
        }
        """
        url = (
            f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
            f"{self.url_marker}/governance-definitions/"
            f"{definition_guid1}/supporting-definitions/{relationship_type}/{definition_guid2}/detach"
        )
        await self._async_delete_relationship_request(url, body)
        logger.info(f"Detached digital supporting definitions: {definition_guid1} -> {definition_guid2}")

    @dynamic_catch
    def detach_supporting_definitions(self, definition_guid1: str, relationship_type: str, definition_guid2: str,
                                      body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Detach a governance definition from a supporting governance definition.
            Request body is optional.

        Parameters
        ----------
        definition_guid1: str
            guid of the first governance definition to unlink.
        definition_guid2: str
            guid of the second governance definition to unlink.
        relationship_type: str
            Relationship type name linking the governance definitions..
        body: dict, optional
            The body describing the link between the two segments.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:
        {
          "class" : "MetadataSourceRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }
        """
        run_sync(
            self._async_detach_supporting_definitions(definition_guid1, relationship_type, definition_guid2, body))



    async def _async_attach_governed_by_definition(self, element_guid: str, definition_guid: str,
                                                   body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """ Link a governance definition to an element using the GovernedBy relationship. Request body is optional.

        Async Version.

        Parameters
        ----------
        element_guid: str
            guid of the element to be governed.
        definition_guid: str
            the governance definition guid.
        body: dict
            The body describing the link between the two.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaException
        ValidationError

        Notes
        ----

        Body structure:
       {
           "class" : "NewRelationshipRequestBody",
           "properties" : {
             "class" : "GovernedByProperties",
             "label" : "add label here",
             "description" : "add description here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}"
        }
        """
        url = (
            f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
            f"{self.url_marker}/elements/{element_guid}/governed-by/definition/{definition_guid}/attach"
        )
        relationship_guid = await self._async_new_relationship_request(url, "GovernedByProperties", body)
        logger.info(f"Linked Governed-By {definition_guid} -> {element_guid}")
        return relationship_guid

    @dynamic_catch
    def attach_governed_by_definition(self, element_guid: str, definition_guid: str,
                                      body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """ Link a governance definition to an element using the GovernedBy relationship. Request body is optional.

        Parameters
        ----------
        element_guid: str
            guid of the element to be governed.
        definition_guid: str
            the governance definition guid.
        body: dict
            The body describing the link between the two.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaException
        ValidationError

        Notes
        ----

        Body structure:
       {
           "class" : "NewRelationshipRequestBody",
           "properties" : {
             "class" : "GovernedByProperties",
             "label" : "add label here",
             "description" : "add description here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}"
        }
        """
        return run_sync(
            self._async_attach_governed_by_definition(element_guid, definition_guid, body))

    @dynamic_catch
    async def _async_detach_governed_by_definition(self, element_guid: str, definition_guid: str,
                                                   body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Detach a governance definition from a supporting governance definition.
            Request body is optional. Async Version.

        Parameters
        ----------
        element_guid: str
            guid of the element to be governed.
        definition_guid: str
            the governance definition guid.
        body: dict
            The body describing the link between the two.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:
        {
          "class" : "DeleteRelationshipRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }
        """
        url = (
            f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
            f"{self.url_marker}/elements/{element_guid}/governed-by/definition/{definition_guid}/detach"
        )
        await self._async_delete_relationship_request(url, body)
        logger.info(f"Detached governed-by relationshup between: {definition_guid} -> {element_guid}")

    @dynamic_catch
    def detach_governed_by_definition(self, element_guid: str, definition_guid: str,
                                      body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Detach a governance definition from a supporting governance definition.
            Request body is optional.

        Parameters
        ----------
        element_guid: str
            guid of the element to be governed.
        definition_guid: str
            the governance definition guid.
        body: dict
            The body describing the link between the two.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:
        {
          "class" : "DeleteRelationshipRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }
        """
        run_sync(
            self._async_detach_governed_by_definition(element_guid, definition_guid, body))

    @dynamic_catch
    async def _async_license_element(self, element_guid: str, license_type_guid: str,
                                      body: Optional[dict | NewRelationshipRequestBody] = None) -> str:
        """ Link an element to a license type and include details of the license in the relationship
            properties. The GUID returned is the identifier of the relationship. Async Version.

        Parameters
        ----------
        element_guid: str
            guid of the element to license.
        license_type_guid: str
            the license type guid.
        body: dict
            The body describing the license.

        Returns
        -------
        str
            guid of the new License relationship.

        Raises
        ------
        PyegeriaException
        ValidationError

        Notes
        ----

        Body structure:
        {
           "class" : "NewRelationshipRequestBody",
           "properties" : {
             "class" : "LicenseProperties",
             "licenseId" : "add license id here",
             "startDate" : "{{$isoTimestamp}}",
             "endDate" : "{{$isoTimestamp}}",
             "conditions" : "add conditions here",
             "licensedBy" : "add value here",
             "licensedByTypeName" : "add value here",
             "licensedByPropertyName" : "add value here",
             "custodian" : "add value here",
             "custodianTypeName" : "add value here",
             "custodianPropertyName" : "add value here",
             "licensee" : "add value here",
             "licenseeTypeName" : "add value here",
             "licenseePropertyName" : "add value here",
             "entitlements" : "add value here",
             "restrictions" : "add value here",
             "obligations" : "add value here",
             "notes" : "add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}"
        }
        """
        url = (
            f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
            f"{self.url_marker}/elements/{element_guid}/license-types/{license_type_guid}/license"
        )
        validated_body = self.validate_new_relationship_request(body, ["LicenseProperties"])
        if validated_body:
            json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
            resp = await self._async_make_request("POST", url, json_body)
        else:
            resp = await self._async_make_request("POST", url)
        return resp.json().get("guid", NO_GUID_RETURNED)

    @dynamic_catch
    def license_element(self, element_guid: str, license_type_guid: str,
                        body: Optional[dict | NewRelationshipRequestBody] = None) -> str:
        """ Link an element to a license type and include details of the license in the relationship
            properties. The GUID returned is the identifier of the relationship.

        Parameters
        ----------
        element_guid: str
            guid of the element to license.
        license_type_guid: str
            the license type guid.
        body: dict
            The body describing the license.

        Returns
        -------
        str
            guid of the new License relationship.

        Raises
        ------
        PyegeriaException
        ValidationError

        Notes
        ----

        Body structure:
        {
           "class" : "NewRelationshipRequestBody",
           "properties" : {
             "class" : "LicenseProperties",
             "licenseId" : "add license id here",
             "startDate" : "{{$isoTimestamp}}",
             "endDate" : "{{$isoTimestamp}}",
             "conditions" : "add conditions here",
             "licensedBy" : "add value here",
             "licensedByTypeName" : "add value here",
             "licensedByPropertyName" : "add value here",
             "custodian" : "add value here",
             "custodianTypeName" : "add value here",
             "custodianPropertyName" : "add value here",
             "licensee" : "add value here",
             "licenseeTypeName" : "add value here",
             "licenseePropertyName" : "add value here",
             "entitlements" : "add value here",
             "restrictions" : "add value here",
             "obligations" : "add value here",
             "notes" : "add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}"
        }
        """
        return run_sync(
            self._async_license_element(element_guid, license_type_guid, body))

    @dynamic_catch
    async def _async_certify_element(self, element_guid: str, certification_type_guid: str,
                                      body: Optional[dict | NewRelationshipRequestBody] = None) -> str:
        """ Link an element to a certification type and include details of the certification in the
            relationship properties. The GUID returned is the identifier of the relationship. Async Version.

        Parameters
        ----------
        element_guid: str
            guid of the element to certify.
        certification_type_guid: str
            the certification type guid.
        body: dict
            The body describing the certification.

        Returns
        -------
        str
            guid of the new Certification relationship.

        Raises
        ------
        PyegeriaException
        ValidationError

        Notes
        ----

        Body structure:
        {
           "class" : "NewRelationshipRequestBody",
           "properties" : {
             "class" : "CertificationProperties",
             "certificateId" : "add certificate id here",
             "startDate" : "{{$isoTimestamp}}",
             "endDate" : "{{$isoTimestamp}}",
             "conditions" : "add conditions here",
             "certifiedBy" : "add value here",
             "certifiedByTypeName" : "add value here",
             "certifiedByPropertyName" : "add value here",
             "custodian" : "add value here",
             "custodianTypeName" : "add value here",
             "custodianPropertyName" : "add value here",
             "recipient" : "add value here",
             "recipientTypeName" : "add value here",
             "recipientPropertyName" : "add value here",
             "notes" : "add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}"
        }
        """
        url = (
            f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
            f"{self.url_marker}/elements/{element_guid}/certification-types/{certification_type_guid}/certify"
        )
        validated_body = self.validate_new_relationship_request(body, ["CertificationProperties"])
        if validated_body:
            json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
            resp = await self._async_make_request("POST", url, json_body)
        else:
            resp = await self._async_make_request("POST", url)
        return resp.json().get("guid", NO_GUID_RETURNED)

    @dynamic_catch
    def certify_element(self, element_guid: str, certification_type_guid: str,
                        body: Optional[dict | NewRelationshipRequestBody] = None) -> str:
        """ Link an element to a certification type and include details of the certification in the
            relationship properties. The GUID returned is the identifier of the relationship.

        Parameters
        ----------
        element_guid: str
            guid of the element to certify.
        certification_type_guid: str
            the certification type guid.
        body: dict
            The body describing the certification.

        Returns
        -------
        str
            guid of the new Certification relationship.

        Raises
        ------
        PyegeriaException
        ValidationError

        Notes
        ----

        Body structure:
        {
           "class" : "NewRelationshipRequestBody",
           "properties" : {
             "class" : "CertificationProperties",
             "certificateId" : "add certificate id here",
             "startDate" : "{{$isoTimestamp}}",
             "endDate" : "{{$isoTimestamp}}",
             "conditions" : "add conditions here",
             "certifiedBy" : "add value here",
             "certifiedByTypeName" : "add value here",
             "certifiedByPropertyName" : "add value here",
             "custodian" : "add value here",
             "custodianTypeName" : "add value here",
             "custodianPropertyName" : "add value here",
             "recipient" : "add value here",
             "recipientTypeName" : "add value here",
             "recipientPropertyName" : "add value here",
             "notes" : "add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}"
        }
        """
        return run_sync(
            self._async_certify_element(element_guid, certification_type_guid, body))



    # @dynamic_catch
    # async def _async_delete_governance_definition(self, guid: str, body: Optional[dict | DeleteElementRequestBody] = None) -> None:
    #     """ Delete an information supply. Async version.

    #     Parameters
    #     ----------
    #     guid: str
    #         GUID of the governance definition to delete.

    #     body: dict, optional
    #         A dictionary containing the definition of the governance definition to create.

    #     Returns
    #     -------

    #     str - guid of the governance definition created.

    #     Raises
    #     ------
    #     PyegeriaInvalidParameterException
    #         one of the parameters is null or invalid or
    #     PyegeriaAPIException
    #         There is a problem adding the element properties to the metadata repository or
    #     PyegeriaUnauthorizedException
    #         the requesting user is not authorized to issue this request.

    #     Notes
    #     ----
    #     https://egeria-project.org/concepts/governance-definition

    #     Body structure:
    #     {
    #       "class": "MetadataSourceRequestBody",
    #       "externalSourceGUID": "add guid here",
    #       "externalSourceName": "add qualified name here",
    #       "effectiveTime": "{{$isoTimestamp}}",
    #       "forLineage": false,
    #       "forDuplicateProcessing": false
    #     }

    #    """
    #     url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
    #            f"{self.url_marker}/governance-definitions/{guid}/delete")
    #     await self._async_delete_element_request(url, body)
    #     logger.info(f"Deleted governance definition: {guid} ")


    # @dynamic_catch
    # def delete_governance_definition(self, guid: str, body: Optional[dict | DeleteElementRequestBody] = None) -> None:
    #     """ Delete an information supply. Request body is optional. Async version.

    #     Parameters
    #     ----------
    #     guid: str
    #         GUID of the governance definition to delete.
 
    #     body: dict, optionl
    #         A dictionary containing the definition of the governance definition to create.

    #     Returns
    #     -------

    #     str - guid of the governance definition created.

    #     Raises
    #     ------
    #     PyegeriaInvalidParameterException
    #         one of the parameters is null or invalid or
    #     PyegeriaAPIException
    #         There is a problem adding the element properties to the metadata repository or
    #     PyegeriaUnauthorizedException
    #         the requesting user is not authorized to issue this request.

    #     Notes
    #     ----
    #     https://egeria-project.org/concepts/governance-definition

    #     Body structure:
    #     {
    #       "class": "MetadataSourceRequestBody",
    #       "externalSourceGUID": "add guid here",
    #       "externalSourceName": "add qualified name here",
    #       "effectiveTime": "{{$isoTimestamp}}",
    #       "forLineage": false,
    #       "forDuplicateProcessing": false
    #     }

    #    """

    #     loop = asyncio.get_event_loop()
    #     loop.run_until_complete(self._async_delete_governance_definition(guid, body))

    @dynamic_catch
    async def _async_find_governance_definitions(
        self,
        search_string: str = "*",
        body: Optional[dict | SearchStringRequestBody] = None,
        starts_with: bool = True,
        ends_with: bool = False,
        ignore_case: bool = False,
        start_from: int = 0,
        page_size: int = 100,
        graph_query_depth: int = 3, output_format: str = "JSON",
        report_spec: str | dict = None,
        **kwargs: Unpack[SearchFilters]
    ) -> list | str:
        """ Retrieve the list of governance definition metadata elements that contain the search string. Async Version.

        Parameters
        ----------
        search_string: str
            Search string to match against - None or '*' indicate match against all governance definitions.
        starts_with : bool, [default=True], optional
            Starts with the supplied string.
        ends_with : bool, [default=False], optional
            Ends with the supplied string
        ignore_case : bool, [default=False], optional
            Ignore case when searching
        anchor_domain: str, optional
            The anchor domain to search in.
        metadata_element_type: str, optional
            The type of metadata element to search for.
        metadata_element_subtypes: list[str], optional
            The subtypes of metadata element to search for.
        skip_relationships: list[str], optional
            The types of relationships to skip.
        include_only_relationships: list[str], optional
            The types of relationships to include.
        skip_classified_elements: list[str], optional
            The types of classified elements to skip.
        include_only_classified_elements: list[str], optional
            The types of classified elements to include.
        graph_query_depth: int, [default=3], optional
            The depth of the graph query.
        governance_zone_filter: list[str], optional
            The governance zones to search in.
        as_of_time: str, optional
            The time to search as of.
        effective_time: str, optional
            The effective time to search at.
        relationship_page_size: int, [default=0], optional
            The page size for relationships.
        limit_results_by_status: list[str], optional
            The statuses to limit results by.
        sequencing_order: str, optional
            The order to sequence results by.
        sequencing_property: str, optional
            The property to sequence results by.
        output_format: str, default = "JSON"
            - one of "MD", "LIST", "FORM", "REPORT", "DICT", "MERMAID" or "JSON"
        report_spec: str | dict , optional, default = None
            - The desired output columns/fields to include.
        start_from: int, [default=0], optional
            When multiple pages of results are available, the page number to start from.
        page_size: int, [default=100]
            The number of items to return in a single page.
        property_names: list[str], optional
            The names of properties to search for.
        body: dict | SearchStringRequestBody, optional, default = None
            - if provided, the search parameters in the body will supercede other attributes, such as "search_string"

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
-------
        List | str

        Output depends on the output format specified.

        Raises
-------

        ValidationError
          If the client passes incorrect parameters on the request that don't conform to the data model.
        PyegeriaException
          Issues raised in communicating or server side processing.
        NotAuthorizedException
          The principle specified by the user_id does not have authorization for the requested action

        """
        url = (
            f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
            f"{self.url_marker}/governance-definitions/"
            f"by-search-string")
        
        # Merge explicit parameters with kwargs
        params = {
            'graph_query_depth': graph_query_depth,
            'search_string': search_string,
            'body': body,
            'starts_with': starts_with,
            'ends_with': ends_with,
            'ignore_case': ignore_case,
            'start_from': start_from,
            'page_size': page_size,
            'output_format': output_format,
            'report_spec': report_spec
        }
        params.update(kwargs)
        
        # Filter out None values, but keep search_string even if None (it's required)
        params = {k: v for k, v in params.items() if v is not None or k == 'search_string'}
        
        response = await self._async_find_request(url, _type="GovernanceDefinition",
                                                  _gen_output=self._generate_governance_definition_output, **params)

        return response

    @dynamic_catch
    def find_governance_definitions(
        self,
        search_string: str = "*",
        body: Optional[dict] = None,
        starts_with: bool = True,
        ends_with: bool = False,
        ignore_case: bool = False,
        start_from: int = 0,
        page_size: int = 100,
        graph_query_depth: int = 3, output_format: str = "JSON",
        report_spec: str | dict = None,
        **kwargs: Unpack[SearchFilters]
    ) -> list | str:
        """ Retrieve the list of governance definition metadata elements that contain the search string.

        Parameters
        ----------
        search_string: str
            Search string to match against - None or '*' indicate match against all governance definitions.
        starts_with : bool, [default=True], optional
            Starts with the supplied string.
        ends_with : bool, [default=False], optional
            Ends with the supplied string
        ignore_case : bool, [default=False], optional
            Ignore case when searching
        anchor_domain: str, optional
            The anchor domain to search in.
        metadata_element_type: str, optional
            The type of metadata element to search for.
        metadata_element_subtypes: list[str], optional
            The subtypes of metadata element to search for.
        skip_relationships: list[str], optional
            The types of relationships to skip.
        include_only_relationships: list[str], optional
            The types of relationships to include.
        skip_classified_elements: list[str], optional
            The types of classified elements to skip.
        include_only_classified_elements: list[str], optional
            The types of classified elements to include.
        graph_query_depth: int, [default=3], optional
            The depth of the graph query.
        governance_zone_filter: list[str], optional
            The governance zones to search in.
        as_of_time: str, optional
            The time to search as of.
        effective_time: str, optional
            The effective time to search at.
        relationship_page_size: int, [default=0], optional
            The page size for relationships.
        limit_results_by_status: list[str], optional
            The statuses to limit results by.
        sequencing_order: str, optional
            The order to sequence results by.
        sequencing_property: str, optional
            The property to sequence results by.
        output_format: str, default = "JSON"
            - one of "MD", "LIST", "FORM", "REPORT", "DICT", "MERMAID" or "JSON"
        report_spec: str | dict , optional, default = None
            - The desired output columns/fields to include.
        start_from: int, [default=0], optional
            When multiple pages of results are available, the page number to start from.
        page_size: int, [default=100]
            The number of items to return in a single page.
        property_names: list[str], optional
            The names of properties to search for.
        body: dict | SearchStringRequestBody, optional, default = None
            - if provided, the search parameters in the body will supercede other attributes, such as "search_string"

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
-------
        List | str

        Output depends on the output format specified.

        Raises
-------

        ValidationError
          If the client passes incorrect parameters on the request that don't conform to the data model.
        PyegeriaException
          Issues raised in communicating or server side processing.
        NotAuthorizedException
          The principle specified by the user_id does not have authorization for the requested action

        """
        return run_sync(
            self._async_find_governance_definitions(
                search_string=search_string,
                graph_query_depth=graph_query_depth,
                body=body,
                starts_with=starts_with,
                ends_with=ends_with,
                ignore_case=ignore_case,
                start_from=start_from,
                page_size=page_size,
                output_format=output_format,
                report_spec=report_spec,
                **kwargs
            )
        )

    @dynamic_catch
    async def _async_find_governance_action_processes(
        self,
        search_string: str = "*",
        body: Optional[dict | SearchStringRequestBody] = None,
        starts_with: bool = True,
        ends_with: bool = False,
        ignore_case: bool = False,
        start_from: int = 0,
        page_size: int = 100,
        graph_query_depth: int = 3, output_format: str = "JSON",
        report_spec: str | dict = None,
        **kwargs: Unpack[SearchFilters]
    ) -> list | str:
        """ Retrieve the list of governance action process metadata elements that contain the search string.
            Async Version.

        Parameters
        ----------
        search_string: str
            Search string to match against - None or '*' indicate match against all governance action processes.
        starts_with : bool, [default=True], optional
            Starts with the supplied string.
        ends_with : bool, [default=False], optional
            Ends with the supplied string
        ignore_case : bool, [default=False], optional
            Ignore case when searching
        start_from: int, [default=0], optional
            When multiple pages of results are available, the page number to start from.
        page_size: int, [default=100]
            The number of items to return in a single page.
        graph_query_depth: int, [default=3], optional
            The depth of the graph query.
        output_format: str, default = "JSON"
            - one of "MD", "LIST", "FORM", "REPORT", "DICT", "MERMAID" or "JSON"
        report_spec: str | dict , optional, default = None
            - The desired output columns/fields to include.
        body: dict | SearchStringRequestBody, optional, default = None
            - if provided, the search parameters in the body will supercede other attributes, such as "search_string"

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        List | str

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.
        """
        # Egeria removed governance-action-processes/by-search-string when GovernanceActionProcess became a
        # GovernanceDefinition (Egeria d299b120f4; ISSUE-165): search the definitions for that type instead.
        import warnings
        warnings.warn("GovernanceOfficer.find_governance_action_processes is deprecated; use "
                      'find_governance_definitions(..., metadata_element_type="GovernanceActionProcess").',
                      DeprecationWarning, stacklevel=2)
        kwargs.setdefault("metadata_element_type", "GovernanceActionProcess")
        return await self._async_find_governance_definitions(
            search_string=search_string, body=body, starts_with=starts_with, ends_with=ends_with,
            ignore_case=ignore_case, start_from=start_from, page_size=page_size,
            graph_query_depth=graph_query_depth, output_format=output_format, report_spec=report_spec, **kwargs)

    @dynamic_catch
    def find_governance_action_processes(
        self,
        search_string: str = "*",
        body: Optional[dict | SearchStringRequestBody] = None,
        starts_with: bool = True,
        ends_with: bool = False,
        ignore_case: bool = False,
        start_from: int = 0,
        page_size: int = 100,
        graph_query_depth: int = 3, output_format: str = "JSON",
        report_spec: str | dict = None,
        **kwargs: Unpack[SearchFilters]
    ) -> list | str:
        """ Retrieve the list of governance action process metadata elements that contain the search string.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.
        """
        return run_sync(
            self._async_find_governance_action_processes(
                search_string=search_string,
                body=body,
                starts_with=starts_with,
                ends_with=ends_with,
                ignore_case=ignore_case,
                start_from=start_from,
                page_size=page_size,
                graph_query_depth=graph_query_depth,
                output_format=output_format,
                report_spec=report_spec,
                **kwargs
            )
        )

    @dynamic_catch
    async def _async_link_approved_purpose(self, element_guid: str, data_processing_purpose_guid: str,
                                           body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """ Attach an element to an approved purpose. Async version.

        Parameters
        ----------
        element_guid: str
            The unique identifier of the element.
        data_processing_purpose_guid: str
            The unique identifier of the approved (data processing) purpose.
        body: dict | NewRelationshipRequestBody, optional, default = None
            A structure representing the details of the relationship.

        Returns
        -------
        Nothing

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        JSON Structure looks like:
        {
          "class" : "NewRelationshipRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false,
          "properties": {
            "class": "ApprovedPurposeProperties"
          }
        }
        """
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/"
               f"{element_guid}/approved-purposes/{data_processing_purpose_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, ["ApprovedPurposeProperties"], body)
        logger.info(f"Linked approved purpose {data_processing_purpose_guid} to element {element_guid}")
        return relationship_guid

    @dynamic_catch
    def link_approved_purpose(self, element_guid: str, data_processing_purpose_guid: str,
                              body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """ Attach an element to an approved purpose."""
        return run_sync(self._async_link_approved_purpose(element_guid, data_processing_purpose_guid, body))

    @dynamic_catch
    async def _async_detach_approved_purpose(self, element_guid: str, data_processing_purpose_guid: str,
                                             body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Detach an element from an approved purpose. Async version.

        Parameters
        ----------
        element_guid: str
            The unique identifier of the element.
        data_processing_purpose_guid: str
            The unique identifier of the approved (data processing) purpose.
        body: dict | DeleteRelationshipRequestBody, optional, default = None
            A structure representing the details of the relationship.

        Returns
        -------
        Nothing

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.
        """
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/"
               f"{element_guid}/approved-purposes/{data_processing_purpose_guid}/detach")
        await self._async_delete_relationship_request(url, body)
        logger.info(f"Detached approved purpose {data_processing_purpose_guid} from element {element_guid}")

    @dynamic_catch
    def detach_approved_purpose(self, element_guid: str, data_processing_purpose_guid: str,
                                body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Detach an element from an approved purpose."""
        run_sync(self._async_detach_approved_purpose(element_guid, data_processing_purpose_guid, body))

    @dynamic_catch
    @routes_all_to("_async_find_governance_definitions")
    async def _async_get_governance_definitions_by_name(self, name: Optional[str] = None,
                                                        classification_names: Optional[list[str]] = None,
                                                        body: Optional[dict | FilterRequestBody] = None,
                                                        start_from: int = 0, page_size: int = 0,
                                                        graph_query_depth: int = 3, output_format: str = "JSON",
                                                        report_spec: dict = None,
                                                        **kwargs: Unpack[ListFilters]) -> list | str:
        """ Returns the list of governance definitions with a particular name. Async Version.

            Parameters
            ----------
            name: str
                name of the information governance definition to retrieve.
            body: dict, optional
                A dictionary containing parameters of the retrieval.
            output_format: str, default = 'JSON'
                Type of output to produce include:
                JSON - output standard json
                MD - output standard markdown with no preamble
                FORM - output markdown with a preamble for a form
                REPORT - output markdown with a preamble for a report
                MERMAID - output mermaid markdown

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

            Returns
            -------
            [dict] | str
                A list of information governance definitions matching the name.

            Raises
            ------
            PyegeriaInvalidParameterException
                one of the parameters is null or invalid or
            PyegeriaAPIException
                There is a problem adding the element properties to the metadata repository or
            PyegeriaUnauthorizedException
                the requesting user is not authorized to issue this request.

            Notes
            -----
            If a body is provided it overrides the filter_string parameter.
            Body structure:
            {
              "class": "FilterRequestBody",
              "asOfTime": {{isotime}},
              "effectiveTime": {{isotime}},
              "forLineage": false,
              "forDuplicateProcessing": false,
              "limitResultsByStatus": ["ACTIVE"],
              "sequencingOrder": "PROPERTY_ASCENDING",
              "sequencingProperty": "qualifiedName",
              "filter": "Add name here",
              "templateFilter": "NO_TEMPLATES"
            }

        """
        if name is None and "filter_string" in kwargs:
            name = kwargs.pop("filter_string")

        url = (
            f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
            f"{self.url_marker}/governance-definitions/by-name")
        
        params = {
            'graph_query_depth': graph_query_depth,
            'classification_names': classification_names,
            'start_from': start_from,
            'page_size': page_size,
            'output_format': output_format,
            'report_spec': report_spec,
            'body': body
        }
        params.update(kwargs)
        params = {k: v for k, v in params.items() if v is not None}

        response = await self._async_get_name_request(url, _type="GovernanceDefinition",
                                                      _gen_output=self._generate_governance_definition_output,
                                                      filter_string=name, **params)

        return response

    @dynamic_catch
    def get_governance_definitions_by_name(self, name: Optional[str] = None, classification_names: Optional[list[str]] = None,
                                           body: Optional[dict | FilterRequestBody] = None,
                                           start_from: int = 0, page_size: int = 0,
                                           graph_query_depth: int = 3, output_format: str = "JSON",
                                           report_spec: dict = None,
                                           **kwargs: Unpack[ListFilters]) -> list | str:
        """ Returns the list of governance definitions with a particular name.

            Parameters
            ----------
            name: str
                name of the information governance definition to retrieve.
            body: dict, optional
                A dictionary containing parameters of the retrieval.
            add_implementation: bool, optional
                Whether to add the implementation details to the response.
            start_from: int, [default=0], optional
                When multiple pages of results are available, the page number to start from.
            page_size: int, [default=0], optional
                The number of items to return in a single page. If not specified, the default will be taken from
                the class instance.
            output_format: str, default = 'JSON'
                Type of output to produce:
                JSON - output standard json
                MD - output standard markdown with no preamble
                FORM - output markdown with a preamble for a form
                REPORT - output markdown with a preamble for a report
                MERMAID - output mermaid markdown

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

            Returns
            -------
            [dict] | str
                A list of information governance definitions matching the name.

            Raises
            ------
            PyegeriaInvalidParameterException
                one of the parameters is null or invalid or
            PyegeriaAPIException
                There is a problem adding the element properties to the metadata repository or
            PyegeriaUnauthorizedException
                the requesting user is not authorized to issue this request.

            Notes
            -----
            Body structure:
            {
              "class": "FilterRequestBody",
              "asOfTime": {{isotime}},
              "effectiveTime": {{isotime}},
              "forLineage": false,
              "forDuplicateProcessing": false,
              "limitResultsByStatus": ["ACTIVE"],
              "sequencingOrder": "PROPERTY_ASCENDING",
              "sequencingProperty": "qualifiedName",
              "filter": "Add name here",
              "templateFilter": "NO_TEMPLATES"
            }

        """
        response = run_sync(
            self._async_get_governance_definitions_by_name(name=name, classification_names=classification_names, body=body,
                                                           graph_query_depth=graph_query_depth,
                                                           start_from=start_from, page_size=page_size, output_format=output_format, report_spec=report_spec,
                                                           **kwargs))
        return response

    async def _async_get_governance_definition_by_guid(self, guid: str, 
                                                       element_type: Optional[str] = None,
                                                        body: Optional[dict | GetRequestBody] = None,
                                                        graph_query_depth: int = 3, output_format: str = "JSON",
                                                        report_spec: dict = None,
                                                        **kwargs: Unpack[GetFilters]) -> list | str:
        """ Returns the  governance definitions with a particular GUID. Async Version.

            Parameters
            ----------
            guid: str
                identity of the information governance definition to retrieve.
            body: dict, optional
                A dictionary containing parameters of the retrieval.
            output_format: str, default = 'JSON'
                Type of output to produce include:
                JSON - output standard json
                MD - output standard markdown with no preamble
                FORM - output markdown with a preamble for a form
                REPORT - output markdown with a preamble for a report
                MERMAID - output mermaid markdown

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).

            Returns
            -------
            [dict] | str
                A list of information governance definitions matching the name.

            Raises
            ------
            PyegeriaInvalidParameterException
                one of the parameters is null or invalid or
            PyegeriaAPIException
                There is a problem adding the element properties to the metadata repository or
            PyegeriaUnauthorizedException
                the requesting user is not authorized to issue this request.

            Notes
            -----
            If a body is provided it overrides the filter_string parameter.
            Body structure:
            {
            "class" : "GetRequestBody",
            "metadataElementTypeName": "GovernancePolicy",
            "metadataElementSubtypeNames": [],
            "skipRelationships": [],
            "includeOnlyRelationships": [],
            "relationshipsPageSize": 100,
            "skipClassifiedElements": [],
            "includeOnlyClassifiedElements": [],
            "asOfTime" : "{{$isoTimestamp}}",
            "effectiveTime" : "{{$isoTimestamp}}",
            "forLineage" : false,
            "forDuplicateProcessing" : false
            }

        """
        if guid is None and "definition_guid" in kwargs:
            guid = kwargs.pop("definition_guid")

        url = (
            f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
            f"{self.url_marker}/governance-definitions/{guid}/retrieve")
        
        element_type = element_type if element_type else "GovernanceDefinition"
        
        params = {
            'graph_query_depth': graph_query_depth,
            'output_format': output_format,
            'report_spec': report_spec,
            'body': body
        }
        params.update(kwargs)
        params = {k: v for k, v in params.items() if v is not None}

        response = await self._async_get_guid_request(url, _type=element_type,
                                                      _gen_output=self._generate_governance_definition_output,
                                                      **params)

        return response

    @dynamic_catch
    def get_governance_definition_by_guid(self, guid: str, 
                                           element_type: Optional[str] = None,
                                           body: Optional[dict | GetRequestBody] = None,
                                           graph_query_depth: int = 3, output_format: str = "JSON",
                                           report_spec: dict = None,
                                           **kwargs: Unpack[GetFilters]) -> list | str:
        """ Returns the a governance definitions with a particular GUID. 

            Parameters
            ----------
            guid: str
                GUID of the information governance definition to retrieve.
            element_type: str
                Type of element to retrieve.
            body: dict, optional
                A dictionary containing parameters of the retrieval.
            
            output_format: str, default = 'JSON'
                Type of output to produce:
                JSON - output standard json
                MD - output standard markdown with no preamble
                FORM - output markdown with a preamble for a form
                REPORT - output markdown with a preamble for a report
                MERMAID - output mermaid markdown

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).

            Returns
            -------
            [dict] | str
                A list of information governance definitions matching the name.

            Raises
            ------
            PyegeriaInvalidParameterException
                one of the parameters is null or invalid or
            PyegeriaAPIException
                There is a problem adding the element properties to the metadata repository or
            PyegeriaUnauthorizedException
                the requesting user is not authorized to issue this request.

            Notes
            -----
            Body structure:
           {
            "class" : "GetRequestBody",
            "metadataElementTypeName": "GovernancePolicy",
            "metadataElementSubtypeNames": [],
            "skipRelationships": [],
            "includeOnlyRelationships": [],
            "relationshipsPageSize": 100,
            "skipClassifiedElements": [],
            "includeOnlyClassifiedElements": [],
            "asOfTime" : "{{$isoTimestamp}}",
            "effectiveTime" : "{{$isoTimestamp}}",
            "forLineage" : false,
            "forDuplicateProcessing" : false
            }
        """
        response = run_sync(
            self._async_get_governance_definition_by_guid(guid=guid, element_type=element_type, body=body,
                                                            graph_query_depth=graph_query_depth,
                                                            output_format=output_format, report_spec=report_spec,
                                                            **kwargs))
        return response

    async def _async_get_gov_def_in_context(self, guid: str, 
                                            element_type: Optional[str] = None,
                                            body: Optional[dict | GetRequestBody] = None,
                                            graph_query_depth: int = 3, output_format: str = "JSON",
                                            report_spec: dict = None,
                                            **kwargs: Unpack[GetFilters]) -> list | str:
        """ Returns the governance definitions in context. Async Version.

            Parameters
            ----------
            guid: str
                identity of the information governance definition to retrieve.
            body: dict, optional
                A dictionary containing parameters of the retrieval.
            output_format: str, default = 'JSON'
                Type of output to produce include:
                JSON - output standard json
                MD - output standard markdown with no preamble
                FORM - output markdown with a preamble for a form
                REPORT - output markdown with a preamble for a report
                MERMAID - output mermaid markdown

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).

            Returns
            -------
            [dict] | str
                A list of information governance definitions matching the name.
        """
        if guid is None and "definition_guid" in kwargs:
            guid = kwargs.pop("definition_guid")

        # Egeria removed governance-definitions/{guid}/retrieve-context (it never existed on 6.x): the
        # OpenMetadataRootElement returned by retrieve now carries the context by default (ISSUE-165).
        import warnings
        warnings.warn("GovernanceOfficer.get_gov_def_in_context is deprecated; get_governance_definition_by_guid "
                      "returns the context by default.", DeprecationWarning, stacklevel=2)
        return await self._async_get_governance_definition_by_guid(
            guid, element_type=element_type, body=body, graph_query_depth=graph_query_depth,
            output_format=output_format, report_spec=report_spec, **kwargs)

    @dynamic_catch
    def get_gov_def_in_context(self, guid: str, 
                               element_type: Optional[str] = None,
                               body: Optional[dict | GetRequestBody] = None,
                               graph_query_depth: int = 3, output_format: str = "JSON",
                               report_spec: dict = None,
                               **kwargs: Unpack[GetFilters]) -> list | str:
        """ Returns the governance definitions in context.

            Parameters
            ----------
            guid: str
                GUID of the information governance definition to retrieve.
            element_type: str
                Type of element to retrieve.
            body: dict, optional
                A dictionary containing parameters of the retrieval.
            
            output_format: str, default = 'JSON'
                Type of output to produce:
                JSON - output standard json
                MD - output standard markdown with no preamble
                FORM - output markdown with a preamble for a form
                REPORT - output markdown with a preamble for a report
                MERMAID - output mermaid markdown

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).
        """
        response = run_sync(
            self._async_get_gov_def_in_context(guid=guid, element_type=element_type, body=body,
                                                graph_query_depth=graph_query_depth,
                                                output_format=output_format, report_spec=report_spec,
                                                **kwargs))
        return response



    @dynamic_catch
    async def _async_get_governance_action_process_graph(self, guid: str, element_type: Optional[str] = None,
                                                       body: Optional[dict | FilterRequestBody] = None,
                                                       output_format: str = "JSON",
                                                       report_spec: dict = None, **kwargs: Unpack[GetFilters]) -> dict | str:

        """ Retrieve the governance action process metadata element with the supplied unique identifier
            along with the flow definition describing its implementation. Async version.

        Parameters
        ----------
        guid: str
            GUID of the governance definition to get.

        body: dict, optional
            A dictionary containing the definition of the governance definition to create.
        output_format: str
            The output format to use.

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------

        dict | str
                A list of information governance definition structures or a string if there are no elements found.


        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----
        https://egeria-project.org/concepts/governance-definition

        Body structure:
       {
          "class" : "GetRequestBody",
          "asOfTime" : "{{$isoTimestamp}}",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }

       """

        url = (
            f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
            f"{self.url_marker}/governance-action-processes/{guid}/graph")
        type = element_type if element_type else "GovernanceDefinition"

        # This endpoint documents ResultsRequestBody, not the GetRequestBody
        # this helper sends by default (Egeria-api-governance-officer.http).
        # Kept on _async_get_guid_request because only it reads the singular
        # "elementGraph" response key that the graph endpoint returns.
        response = await self._async_get_guid_request(url, _type=type,
                                                      _gen_output=self._generate_governance_definition_output,
                                                      output_format=output_format, report_spec=report_spec,
                                                      body=body, body_model=ResultsRequestBody, **kwargs)

        return response

    @dynamic_catch
    def get_governance_action_process_graph(self, guid: str, element_type: Optional[str] = None, body: dict = None,
                                          output_format: str = "JSON",
                                          report_spec: dict = None, **kwargs: Unpack[GetFilters]) -> dict | str:

        """ Retrieve the governance action process metadata element with the supplied unique identifier
            along with the flow definition describing its implementation.

        Parameters
        ----------
        guid: str
            GUID of the governance definition to get.

        body: dict, optional
            A dictionary containing the definition of the governance definition to create.
        output_format: str, default = "JSON"
            The output format to use.

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------

        dict | str
                A list of information governance definition structures or a string if there are no elements found.


        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----
        https://egeria-project.org/concepts/governance-definition
        Body structure:
        {
          "class" : "GetRequestBody",
          "asOfTime" : "{{$isoTimestamp}}",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }

       """

        response = run_sync(self._async_get_governance_action_process_graph(guid, element_type, body,
                                                                                         output_format,
                                                                                         report_spec, **kwargs))
        return response

    @dynamic_catch
    async def _async_get_governance_action_process(
        self,
        guid: str,
        element_type: Optional[str] = None,
        output_format: str = "JSON",
        report_spec: str | dict = None,
        body: dict | GetRequestBody | None = None,
        **kwargs: Unpack[GetFilters]
    ) -> dict | list | str:
        """Retrieve the governance action process metadata element with the supplied unique identifier. Async version.

        Parameters
        ----------
        guid : str
            The unique identifier of the governance action process.
        element_type : str, optional
            The element type. Defaults to None.
        output_format : str, optional
            The format of the output. Defaults to "JSON".
        report_spec : str | dict, optional
            The report specification. Defaults to None.
        body : dict | GetRequestBody, optional
            The request body. Defaults to None.

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        dict | list | str
            The governance action process.
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/governance-officer/governance-definitions/{guid}/retrieve"
        type = element_type if element_type else "GovernanceActionProcess"
        return await self._async_get_guid_request(
            url,
            type,
            self._generate_governance_definition_output,
            output_format=output_format,
            report_spec=report_spec,
            body=body,
            **kwargs
        )

    def get_governance_action_process(
        self,
        guid: str,
        element_type: Optional[str] = None,
        output_format: str = "JSON",
        report_spec: str | dict = None,
        body: dict | GetRequestBody | None = None,
        **kwargs: Unpack[GetFilters]
    ) -> dict | list | str:
        """Retrieve the governance action process metadata element with the supplied unique identifier.

        Parameters
        ----------
        guid : str
            The unique identifier of the governance action process.
        element_type : str, optional
            The element type. Defaults to None.
        output_format : str, optional
            The format of the output. Defaults to "JSON".
        report_spec : str | dict, optional
            The report specification. Defaults to None.
        body : dict | GetRequestBody, optional
            The request body. Defaults to None.

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        dict | list | str
            The governance action process.
        """
        return run_sync(
            self._async_get_governance_action_process(
                guid, element_type, output_format, report_spec, body, **kwargs
            )
        )

    @dynamic_catch
    async def _async_link_design_to_implementation(self, design_desc_guid: str, implementation_guid: str,
                                                   body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """ Attach a design object such as a solution component or governance definition to its implementation via the
            ImplementedBy relationship. Request body is optional. Async Version.
            https://egeria-project.org/types/7/0737-Solution-Implementation/

        Parameters
        ----------
        design_desc_guid: str
            guid of the design element to link.
        implementation_guid: str
            guid of the implementation definition to link.
        body: dict, optional
            The body describing the link between the two segments.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:
        {
          "class" : "RelationshipRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false,
          "properties": {
            "class": "ImplementedByProperties",
            "designStep": "",
            "role": "",
            "transformation": "",
            "description": "",
            "iscQualifiedName": "",
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          }
        }
        """
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/designs/"
               f"{design_desc_guid}/implementations/{implementation_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, "ImplementedByProperties", body)
        logger.info(f"Linked design to implementation: {design_desc_guid} -> {implementation_guid}")
        return relationship_guid

    @dynamic_catch
    def link_design_to_implementation(self, design_desc_guid: str, implementation_guid: str,
                                      body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """ Attach a design object such as a solution component or governance definition to its implementation via the
            ImplementedBy relationship. Request body is optional.
            https://egeria-project.org/types/7/0737-Solution-Implementation/

        Parameters
        ----------
        design_desc_guid: str
            guid of the design element to link.
        implementation_guid: str
            guid of the implementation definition to link.
        body: dict, optional
            The body describing the link between the two segments.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:
        {
          "class" : "RelationshipRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false,
          "properties": {
            "class": "ImplementedByProperties",
            "designStep": "",
            "role": "",
            "transformation": "",
            "description": "",
            "iscQualifiedName": "",
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          }
        }
        """
        return run_sync(self._async_link_design_to_implementation(design_desc_guid, implementation_guid, body))

    @dynamic_catch
    async def _async_detach_design_from_implementation(self, design_desc_guid: str, implementation_guid: str,
                                                       body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Detach a governance definition from its implementation. Async Version.

        Parameters
        ----------
        design_desc_guid: str
            guid of the technical control to link.
        implementation_guid: str
            guid of the implementation definition to unlink.
        body: dict
            The body describing the link between the two segments.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:
        {
          "class": "MetadataSourceRequestBody",
          "externalSourceGUID": "string",
          "externalSourceName": "string",
          "forLineage": true,
          "forDuplicateProcessing": true,
          "effectiveTime": "2025-06-13T15:13:31.339Z"
        }
        """

        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/designs/"
               f"{design_desc_guid}/implementations/{implementation_guid}/detach")
        await self._async_delete_relationship_request(url, body)
        logger.info(
            f"Detached design from implementation: {design_desc_guid} -> {implementation_guid}")

    @dynamic_catch
    def detach_design_from_implementation(self, design_desc_guid: str, implementation_guid: str,
                                          body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Detach a governance definition from its implementation. Request body is optional.

        Parameters
        ----------
        design_descl_guid: str
            guid of the technical control to unlink.
        implementation_guid: str
            guid of the implementation definition to unlink.
        body: dict, optional
            The body describing the link between the two segments.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:
        {
          "externalSourceGUID": "string",
          "externalSourceName": "string",
          "forLineage": true,
          "forDuplicateProcessing": true,
          "effectiveTime": "2025-06-13T15:13:31.339Z"
        }
        """
        run_sync(
            self._async_detach_design_from_implementation(design_desc_guid, implementation_guid, body))

    @dynamic_catch
    async def _async_link_implementation_resource(self, design_desc_guid: str, implementation_guid: str,
                                                  body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """ Attach a design object such as a solution component or governance definition to one of its implementation
            resource via the ImplementationResource relationship. Request body is optional.
            https://egeria-project.org/types/7/0737-Solution-Implementation/

        Parameters
        ----------
        design_desc_guid: str
            guid of the design element to link.
        implementation_guid: str
            guid of the implementation definition to link.
        body: dict, optional
            The body describing the link between the two segments.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:
        {
          "class" : "RelationshipRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false,
          "properties": {
            "class": "ImplementedByProperties",
            "designStep": "",
            "role": "",
            "transformation": "",
            "description": "",
            "iscQualifiedName": "",
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          }
        }
        """

        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/designs/"
               f"{design_desc_guid}/implementation-resources/{implementation_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, "ImplementationResourceProperties", body)
        logger.info(f"Linked design to implementation resource: {design_desc_guid} -> {implementation_guid}")
        return relationship_guid

    @dynamic_catch
    def link_implementation_resource(self, design_desc_guid: str, implementation_guid: str,
                                     body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """ Attach a design object such as a solution component or governance definition to its implementation via the
            ImplementedBy relationship. Request body is optional.
            https://egeria-project.org/types/7/0737-Solution-Implementation/

        Parameters
        ----------
        design_desc_guid: str
            guid of the design element to link.
        implementation_guid: str
            guid of the implementation definition to link.
        body: dict, optional
            The body describing the link between the two segments.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:
        {
          "class" : "RelationshipRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false,
          "properties": {
            "class": "ImplementedByProperties",
            "designStep": "",
            "role": "",
            "transformation": "",
            "description": "",
            "iscQualifiedName": "",
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          }
        }
        """
        return run_sync(self._async_link_implementation_resource(design_desc_guid, implementation_guid, body))

    @dynamic_catch
    async def _async_detach_implementation_resource(self, design_desc_guid: str, implementation_guid: str,
                                                    body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Detach a design object such as a solution component or governance definition from one of its implementation
            resources. Request body is optional. Async version.

        Parameters
        ----------
        design_desc_guid: str
            guid of the technical control to link.
        implementation_guid: str
            guid of the implementation definition to unlink.
        body: dict
            The body describing the link between the two segments.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:
        {
          "class": "MetadataSourceRequestBody",
          "externalSourceGUID": "string",
          "externalSourceName": "string",
          "forLineage": true,
          "forDuplicateProcessing": true,
          "effectiveTime": "2025-06-13T15:13:31.339Z"
        }
        """

        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/designs/"
               f"{design_desc_guid}/implementation-resources/{implementation_guid}/detach")
        await self._async_delete_relationship_request(url, body)
        logger.info(
            f"Detached design from implementation resource: {design_desc_guid} -> {implementation_guid}")

    def detach_implementation_resource(self, design_desc_guid: str, implementation_guid: str,
                                       body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Detach a design object such as a solution component or governance definition from one of its implementation
            resources. Request body is optional.

        Parameters
        ----------
        design_desc_guid: str
            guid of the technical control to link.
        implementation_guid: str
            guid of the implementation definition to unlink.
        body: dict, optional
            The body describing the link between the two segments.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.

        Notes
        ----

        Body structure:
        {
          "class": "MetadataSourceRequestBody",
          "externalSourceGUID": "string",
          "externalSourceName": "string",
          "forLineage": true,
          "forDuplicateProcessing": true,
          "effectiveTime": "2025-06-13T15:13:31.339Z"
        }
        """
        run_sync(self._async_detach_implementation_resource(design_desc_guid, implementation_guid, body))


    @dynamic_catch
    async def _async_link_governance_results(self, gov_metric_guid: str, data_asset_guid: str,
                                                  body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """ Attach a governance metric to a data asset that describes where its measurements are kept.
            Request body is optional. https://egeria-project.org/concepts/governance-definition/

            Async Version.

        Parameters
        ----------
        gov_metric_guid: str
            guid of the governance metric to link.
        data_asset_guid: str
            guid of the data asset to link.
        body: dict, optional
            The body describing the link between the two elements.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaException
        ValidationError

        Notes
        ----

        Body structure:
        {
          "class" : "NewRelationshipRequestBody",
          "properties": {
            "class": "GovernanceResultsProperties",
            "description": "",
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          },
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }
        """

        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/governance-metrics/"
               f"{gov_metric_guid}/measurements/{data_asset_guid}/attach"
               )
        relationship_guid = await self._async_new_relationship_request(url, "GovernanceResultsProperties", body)
        logger.info(f"Linked governance metric to a data asset containing its measurements.: {gov_metric_guid} -> {data_asset_guid}")
        return relationship_guid

    @dynamic_catch
    def link_governance_results(self, gov_metric_guid: str, data_asset_guid: str,
                                                  body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """ Attach a governance metric to a data asset that describes where its measurements are kept.
            Request body is optional. https://egeria-project.org/concepts/governance-definition/


        Parameters
        ----------
        gov_metric_guid: str
            guid of the governance metric to link.
        data_asset_guid: str
            guid of the data asset to link.
        body: dict, optional
            The body describing the link between the two elements.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaException
        ValidationError

        Notes
        ----

        Body structure:
        {
          "class" : "NewRelationshipRequestBody",
          "properties": {
            "class": "GovernanceResultsProperties",
            "description": "",
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          },
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }
        """
        return run_sync(self._async_link_governance_results(gov_metric_guid, data_asset_guid, body))

    @dynamic_catch
    async def _async_detach_governance_results(self, gov_metric_guid: str, data_asset_guid: str, body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Detach an governance metric from its measurements data set. Request body is optional.
            https://egeria-project.org/concepts/governance-definition/ Async version.

        Parameters
        ----------
        gov_metric_guid: str
            guid of the governance metric to link.
        data_asset_guid: str
            guid of the data asset to link.
        body: dict, optional
            The body describing the link between the two elements.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
        ValidationError

        Notes
        ----

        Body structure:
        {
          "class": "MetadataSourceRequestBody",
          "externalSourceGUID": "string",
          "externalSourceName": "string",
          "forLineage": true,
          "forDuplicateProcessing": true,
          "effectiveTime": "2025-06-13T15:13:31.339Z"
        }
        """

        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/governance-metrics/"
               f"{gov_metric_guid}/measurements/{data_asset_guid}/detach")
        await self._async_delete_relationship_request(url, body)
        logger.info(
            f"Detached governance metric from the asset where measurements were stored: {gov_metric_guid} -> {data_asset_guid}")

    def detach_governance_results(self, gov_metric_guid: str, data_asset_guid: str,
                                  body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Detach an governance metric from its measurements data set. Request body is optional.
             https://egeria-project.org/concepts/governance-definition/

         Parameters
         ----------
         gov_metric_guid: str
             guid of the governance metric to link.
         data_asset_guid: str
             guid of the data asset to link.
         body: dict, optional
             The body describing the link between the two elements.

         Returns
         -------
         None

         Raises
         ------
         PyegeriaException
         ValidationError

         Notes
         ----

         Body structure:
         {
           "class": "MetadataSourceRequestBody",
           "externalSourceGUID": "string",
           "externalSourceName": "string",
           "forLineage": true,
           "forDuplicateProcessing": true,
           "effectiveTime": "2025-06-13T15:13:31.339Z"
         }
         """
        run_sync(self._async_detach_governance_results(gov_metric_guid, data_asset_guid, body))
    @dynamic_catch
    async def _async_add_regulator_to_regulation(self, regulation_guid: str, regulator_guid,
                                                  body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """ Attach a regulation to a regulator (usually an organization) using the Regulator relationship.
            Request body is optional. https://egeria-project.org/egeria-solutions/assessing-new-regulation/overview

            Async Version.

        Parameters
        ----------
        regulation_guid: str
            guid of the regulation to link.
        regulator_guid
            guid of the organization to link.
        body: dict, optional
            The body describing the link between the two elements.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaException
        ValidationError

        Notes
        ----

        Body structure:
        {
          "class" : "NewRelationshipRequestBody",
          "properties": {
            "class": "RegulatorProperties",
            "label": "",
            "description": "",
            "scope": "",
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          },
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }

        """

        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/"
               f"regulations/{regulation_guid}/regulators/organizations/{regulator_guid}/attach"
               )
        relationship_guid = await self._async_new_relationship_request(url, "RegulatorProperties", body)
        logger.info(f"Linked regulation to regulator: {regulation_guid} -> {regulator_guid}")
        return relationship_guid

    @dynamic_catch
    def add_regulator_to_regulation(self, regulation_guid: str, regulator_guid,
                                                  body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """ Attach a regulation to a regulator (usually an organization) using the Regulator relationship.
            Request body is optional. https://egeria-project.org/egeria-solutions/assessing-new-regulation/overview


        Parameters
        ----------
        regulation_guid: str
            guid of the regulation to link.
        regulator_guid
            guid of the organization to link.
        body: dict, optional
            The body describing the link between the two elements.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaException
        ValidationError

        Notes
        ----

        Body structure:
        {
          "class" : "NewRelationshipRequestBody",
          "properties": {
            "class": "RegulatorProperties",
            "label": "",
            "description": "",
            "scope": "",
            "effectiveFrom": "{{$isoTimestamp}}",
            "effectiveTo": "{{$isoTimestamp}}"
          },
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }

        """
        return run_sync(self._async_add_regulator_to_regulation(regulation_guid, regulator_guid, body))

    @dynamic_catch
    async def _async_detach_regulator_from_regulation(self, regulation_guid: str, regulator_guid, body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Detach a regulation to a regulator (usually an organization) using the Regulator relationship.
            https://egeria-project.org/egeria-solutions/assessing-new-regulation/overview Async version.

        Parameters
        ----------
        regulation_guid: str
            guid of the regulation to unlink.
        regulator_guid
            guid of the organization to unlink.
        body: dict, optional
            The body describing the link between the two elements.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
        ValidationError

        Notes
        ----

        Body structure:
        {
          "class" : "DeleteRelationshipRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }
        """

        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/"
               f"regulations/{regulation_guid}/regulators/organizations/{regulator_guid}/detach")
        await self._async_delete_relationship_request(url, body)
        logger.info(
            f"Detached regulator from the regulation: {regulation_guid} -> {regulator_guid}")

    def detach_regulator_from_regulation(self, regulation_guid: str, regulator_guid,
                                  body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Detach a regulation to a regulator (usually an organization) using the Regulator relationship. Request body is optional.
            https://egeria-project.org/egeria-solutions/assessing-new-regulation/overview

         Parameters
         ----------
         regulation_guid: str
             guid of the regulation to unlink.
         regulator_guid
             guid of the organization to unlink.
         body: dict, optional
             The body describing the link between the two elements.

         Returns
         -------
         None

         Raises
         ------
         PyegeriaException
         ValidationError

         Notes
         ----

         Body structure:
        {
          "class" : "DeleteRelationshipRequestBody",
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }
         """
        run_sync(self._async_detach_regulator_from_regulation(regulation_guid, regulator_guid, body))




    #
    # Governance point classification maintenance and Exception/
    # RegulationCertificationType relationships - added to close the gap
    # found by scripts/omvs_audit.py against the governance-officer .http
    # ground truth (2026-08-21). Classification pairs follow the same shape
    # as SchemaMaker._async_add_primary_key_classification; relationship
    # pairs follow _async_attach_governed_by_definition /
    # _async_detach_governed_by_definition already in this file.
    #

    @dynamic_catch
    async def _async_link_exception(self, element_guid: str, exception_type_guid: str,
                                     body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach an exception to the element it was raised against (Exception relationship). Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/exceptions/{exception_type_guid}/attach"
        relationship_guid = await self._async_new_relationship_request(url, ["ExceptionProperties"], body)
        logger.info(f"Exception {exception_type_guid} linked to element {element_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_exception(self, element_guid: str, exception_type_guid: str,
                       body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach an exception to the element it was raised against (Exception relationship)."""
        return run_sync(self._async_link_exception(element_guid, exception_type_guid, body))

    @dynamic_catch
    async def _async_update_exception(self, exception_guid: str,
                                       body: Optional[dict | UpdateRelationshipRequestBody] = None) -> None:
        """Update the properties of an Exception relationship. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/exceptions/{exception_guid}/update"
        await self._async_update_relationship_request(url, ["ExceptionProperties"], body)
        logger.info(f"Updated Exception relationship {exception_guid}.")

    @dynamic_catch
    def update_exception(self, exception_guid: str,
                         body: Optional[dict | UpdateRelationshipRequestBody] = None) -> None:
        """Update the properties of an Exception relationship."""
        run_sync(self._async_update_exception(exception_guid, body))

    @dynamic_catch
    async def _async_detach_exception(self, exception_guid: str,
                                       body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """Detach (delete) an Exception relationship. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/exceptions/{exception_guid}/detach"
        await self._async_delete_relationship_request(url, body)
        logger.info(f"Detached Exception relationship {exception_guid}.")

    @dynamic_catch
    def detach_exception(self, exception_guid: str,
                         body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """Detach (delete) an Exception relationship."""
        run_sync(self._async_detach_exception(exception_guid, body))

    @dynamic_catch
    async def _async_link_regulation_certification_type(self, regulation_guid: str, certification_type_guid: str,
                                                          body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a certification type that demonstrates compliance with a regulation (RegulationCertificationType relationship). Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/regulations/{regulation_guid}/regulation-certification-types/{certification_type_guid}/attach"
        relationship_guid = await self._async_new_relationship_request(url, ["RegulationCertificationTypeProperties"], body)
        logger.info(f"Certification type {certification_type_guid} linked to regulation {regulation_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_regulation_certification_type(self, regulation_guid: str, certification_type_guid: str,
                                            body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a certification type that demonstrates compliance with a regulation (RegulationCertificationType relationship)."""
        return run_sync(self._async_link_regulation_certification_type(regulation_guid, certification_type_guid, body))

    @dynamic_catch
    async def _async_detach_regulation_certification_type(self, regulation_guid: str, certification_type_guid: str,
                                                            body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """Detach a certification type from a regulation. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/regulations/{regulation_guid}/regulation-certification-types/{certification_type_guid}/detach"
        await self._async_delete_relationship_request(url, body)
        logger.info(f"Certification type {certification_type_guid} detached from regulation {regulation_guid}.")

    @dynamic_catch
    def detach_regulation_certification_type(self, regulation_guid: str, certification_type_guid: str,
                                              body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """Detach a certification type from a regulation."""
        run_sync(self._async_detach_regulation_certification_type(regulation_guid, certification_type_guid, body))

    @dynamic_catch
    async def _async_set_control_point(self, element_guid: str,
                                 body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a ControlPoint. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/control-point"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "ControlPointProperties"}}
        await self._async_new_classification_request(url, ["ControlPointProperties"], body)
        logger.info(f"Added ControlPoint classification to {element_guid}")

    @dynamic_catch
    def set_control_point(self, element_guid: str,
                    body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a ControlPoint."""
        run_sync(self._async_set_control_point(element_guid, body))

    @dynamic_catch
    async def _async_clear_control_point(self, element_guid: str,
                                   body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the ControlPoint classification from an element. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/control-point/remove"
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed ControlPoint classification from {element_guid}")

    @dynamic_catch
    def clear_control_point(self, element_guid: str,
                      body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the ControlPoint classification from an element."""
        run_sync(self._async_clear_control_point(element_guid, body))

    @dynamic_catch
    async def _async_set_verification_point(self, element_guid: str,
                                 body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a VerificationPoint. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/verification-point"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "VerificationPointProperties"}}
        await self._async_new_classification_request(url, ["VerificationPointProperties"], body)
        logger.info(f"Added VerificationPoint classification to {element_guid}")

    @dynamic_catch
    def set_verification_point(self, element_guid: str,
                    body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a VerificationPoint."""
        run_sync(self._async_set_verification_point(element_guid, body))

    @dynamic_catch
    async def _async_clear_verification_point(self, element_guid: str,
                                   body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the VerificationPoint classification from an element. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/verification-point/remove"
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed VerificationPoint classification from {element_guid}")

    @dynamic_catch
    def clear_verification_point(self, element_guid: str,
                      body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the VerificationPoint classification from an element."""
        run_sync(self._async_clear_verification_point(element_guid, body))

    @dynamic_catch
    async def _async_set_enforcement_point(self, element_guid: str,
                                 body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a EnforcementPoint. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/enforcement-point"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "EnforcementPointProperties"}}
        await self._async_new_classification_request(url, ["EnforcementPointProperties"], body)
        logger.info(f"Added EnforcementPoint classification to {element_guid}")

    @dynamic_catch
    def set_enforcement_point(self, element_guid: str,
                    body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a EnforcementPoint."""
        run_sync(self._async_set_enforcement_point(element_guid, body))

    @dynamic_catch
    async def _async_clear_enforcement_point(self, element_guid: str,
                                   body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the EnforcementPoint classification from an element. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/enforcement-point/remove"
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed EnforcementPoint classification from {element_guid}")

    @dynamic_catch
    def clear_enforcement_point(self, element_guid: str,
                      body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the EnforcementPoint classification from an element."""
        run_sync(self._async_clear_enforcement_point(element_guid, body))

    @dynamic_catch
    async def _async_set_execution_point(self, element_guid: str,
                                 body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a ExecutionPoint. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/execution-point"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "ExecutionPointProperties"}}
        await self._async_new_classification_request(url, ["ExecutionPointProperties"], body)
        logger.info(f"Added ExecutionPoint classification to {element_guid}")

    @dynamic_catch
    def set_execution_point(self, element_guid: str,
                    body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a ExecutionPoint."""
        run_sync(self._async_set_execution_point(element_guid, body))

    @dynamic_catch
    async def _async_clear_execution_point(self, element_guid: str,
                                   body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the ExecutionPoint classification from an element. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/execution-point/remove"
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed ExecutionPoint classification from {element_guid}")

    @dynamic_catch
    def clear_execution_point(self, element_guid: str,
                      body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the ExecutionPoint classification from an element."""
        run_sync(self._async_clear_execution_point(element_guid, body))

    @dynamic_catch
    async def _async_set_policy_administration_point(self, element_guid: str,
                                 body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a PolicyAdministrationPoint. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/policy-administration-point"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "PolicyAdministrationPointProperties"}}
        await self._async_new_classification_request(url, ["PolicyAdministrationPointProperties"], body)
        logger.info(f"Added PolicyAdministrationPoint classification to {element_guid}")

    @dynamic_catch
    def set_policy_administration_point(self, element_guid: str,
                    body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a PolicyAdministrationPoint."""
        run_sync(self._async_set_policy_administration_point(element_guid, body))

    @dynamic_catch
    async def _async_clear_policy_administration_point(self, element_guid: str,
                                   body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the PolicyAdministrationPoint classification from an element. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/policy-administration-point/remove"
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed PolicyAdministrationPoint classification from {element_guid}")

    @dynamic_catch
    def clear_policy_administration_point(self, element_guid: str,
                      body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the PolicyAdministrationPoint classification from an element."""
        run_sync(self._async_clear_policy_administration_point(element_guid, body))

    @dynamic_catch
    async def _async_set_policy_decision_point(self, element_guid: str,
                                 body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a PolicyDecisionPoint. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/policy-decision-point"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "PolicyDecisionPointProperties"}}
        await self._async_new_classification_request(url, ["PolicyDecisionPointProperties"], body)
        logger.info(f"Added PolicyDecisionPoint classification to {element_guid}")

    @dynamic_catch
    def set_policy_decision_point(self, element_guid: str,
                    body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a PolicyDecisionPoint."""
        run_sync(self._async_set_policy_decision_point(element_guid, body))

    @dynamic_catch
    async def _async_clear_policy_decision_point(self, element_guid: str,
                                   body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the PolicyDecisionPoint classification from an element. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/policy-decision-point/remove"
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed PolicyDecisionPoint classification from {element_guid}")

    @dynamic_catch
    def clear_policy_decision_point(self, element_guid: str,
                      body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the PolicyDecisionPoint classification from an element."""
        run_sync(self._async_clear_policy_decision_point(element_guid, body))

    @dynamic_catch
    async def _async_set_policy_enforcement_point(self, element_guid: str,
                                 body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a PolicyEnforcementPoint. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/policy-enforcement-point"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "PolicyEnforcementPointProperties"}}
        await self._async_new_classification_request(url, ["PolicyEnforcementPointProperties"], body)
        logger.info(f"Added PolicyEnforcementPoint classification to {element_guid}")

    @dynamic_catch
    def set_policy_enforcement_point(self, element_guid: str,
                    body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a PolicyEnforcementPoint."""
        run_sync(self._async_set_policy_enforcement_point(element_guid, body))

    @dynamic_catch
    async def _async_clear_policy_enforcement_point(self, element_guid: str,
                                   body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the PolicyEnforcementPoint classification from an element. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/policy-enforcement-point/remove"
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed PolicyEnforcementPoint classification from {element_guid}")

    @dynamic_catch
    def clear_policy_enforcement_point(self, element_guid: str,
                      body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the PolicyEnforcementPoint classification from an element."""
        run_sync(self._async_clear_policy_enforcement_point(element_guid, body))

    @dynamic_catch
    async def _async_set_policy_information_point(self, element_guid: str,
                                 body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a PolicyInformationPoint. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/policy-information-point"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "PolicyInformationPointProperties"}}
        await self._async_new_classification_request(url, ["PolicyInformationPointProperties"], body)
        logger.info(f"Added PolicyInformationPoint classification to {element_guid}")

    @dynamic_catch
    def set_policy_information_point(self, element_guid: str,
                    body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a PolicyInformationPoint."""
        run_sync(self._async_set_policy_information_point(element_guid, body))

    @dynamic_catch
    async def _async_clear_policy_information_point(self, element_guid: str,
                                   body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the PolicyInformationPoint classification from an element. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/policy-information-point/remove"
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed PolicyInformationPoint classification from {element_guid}")

    @dynamic_catch
    def clear_policy_information_point(self, element_guid: str,
                      body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the PolicyInformationPoint classification from an element."""
        run_sync(self._async_clear_policy_information_point(element_guid, body))

    @dynamic_catch
    async def _async_set_policy_management_point(self, element_guid: str,
                                 body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a PolicyManagementPoint. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/policy-management-point"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "PolicyManagementPointProperties"}}
        await self._async_new_classification_request(url, ["PolicyManagementPointProperties"], body)
        logger.info(f"Added PolicyManagementPoint classification to {element_guid}")

    @dynamic_catch
    def set_policy_management_point(self, element_guid: str,
                    body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a PolicyManagementPoint."""
        run_sync(self._async_set_policy_management_point(element_guid, body))

    @dynamic_catch
    async def _async_clear_policy_management_point(self, element_guid: str,
                                   body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the PolicyManagementPoint classification from an element. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/policy-management-point/remove"
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed PolicyManagementPoint classification from {element_guid}")

    @dynamic_catch
    def clear_policy_management_point(self, element_guid: str,
                      body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the PolicyManagementPoint classification from an element."""
        run_sync(self._async_clear_policy_management_point(element_guid, body))

    @dynamic_catch
    async def _async_set_policy_retrieval_point(self, element_guid: str,
                                 body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a PolicyRetrievalPoint. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/policy-retrieval-point"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "PolicyRetrievalPointProperties"}}
        await self._async_new_classification_request(url, ["PolicyRetrievalPointProperties"], body)
        logger.info(f"Added PolicyRetrievalPoint classification to {element_guid}")

    @dynamic_catch
    def set_policy_retrieval_point(self, element_guid: str,
                    body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a PolicyRetrievalPoint."""
        run_sync(self._async_set_policy_retrieval_point(element_guid, body))

    @dynamic_catch
    async def _async_clear_policy_retrieval_point(self, element_guid: str,
                                   body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the PolicyRetrievalPoint classification from an element. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/{self.url_marker}/elements/{element_guid}/policy-retrieval-point/remove"
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed PolicyRetrievalPoint classification from {element_guid}")

    @dynamic_catch
    def clear_policy_retrieval_point(self, element_guid: str,
                      body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the PolicyRetrievalPoint classification from an element."""
        run_sync(self._async_clear_policy_retrieval_point(element_guid, body))

    #
    # Decisions, their outcomes and assessments (0018 Decisions). Needs Egeria 6.4 (odpi/egeria#9463): on an
    # earlier Egeria these requests are not found. Every name and path comes from pyegeria.core.egeria_6_4_names.
    # The sample bodies are the createDecision ... detachAssessment requests in Egeria's
    # Egeria-api-governance-officer.http (a copy is in tests/fixtures/egeria-6.4/).
    # Writes send the caller's body exactly as given, after pyegeria.core.egeria_6_4_bodies.checked_body's
    # checks (request class, properties class, unread keys); reads use the shared helpers.
    #

    @dynamic_catch
    async def _async_create_decision(self, body: dict | NewElementRequestBody) -> str:
        """ Create a Decision. Async version.

        Needs Egeria 6.4 (odpi/egeria#9463).

        Parameters
        ----------
        body: dict | NewElementRequestBody
            A NewElementRequestBody whose properties are DecisionProperties: qualifiedName, displayName,
            description, summary, scope, usage, importance, disposition, implications (list), notes, startTime,
            lastReviewTime, nextReviewTime, expiryTime, authors, contentStatus, userDefinedContentStatus.
            See the createDecision sample.

        Returns
        -------
        str
            The GUID of the new Decision.

        Raises
        ------
        PyegeriaInvalidParameterException
            The properties object names a class other than DecisionProperties (refused before sending).
        PyegeriaException
        """
        json_body = checked_body(body, "create_decision", request_class="NewElementRequestBody",
                                 properties_classes={e64.DECISION_PROPERTIES}, required=True)
        url = e64_url(self.platform_url, self.view_server, e64.DECISIONS_CREATE)
        response = await self._async_make_request("POST", url, json_body)
        return response.json().get("guid", NO_GUID_RETURNED)

    @dynamic_catch
    def create_decision(self, body: dict | NewElementRequestBody) -> str:
        """ Create a Decision.

        Needs Egeria 6.4 (odpi/egeria#9463).

        Parameters
        ----------
        body: dict | NewElementRequestBody
            A NewElementRequestBody whose properties are DecisionProperties. See the createDecision sample.

        Returns
        -------
        str
            The GUID of the new Decision.

        Raises
        ------
        PyegeriaInvalidParameterException
            The properties object names a class other than DecisionProperties (refused before sending).
        PyegeriaException
        """
        return run_sync(self._async_create_decision(body))

    @dynamic_catch
    async def _async_create_decision_from_template(self, body: dict | TemplateRequestBody) -> str:
        """ Create a Decision from an existing element used as a template. Async version.

        Needs Egeria 6.4 (odpi/egeria#9463). The template supplies the classifications and relationships the new
        element is given.

        Parameters
        ----------
        body: dict | TemplateRequestBody
            The templateGUID, replacementProperties and placeholderPropertyValues. See the
            createDecisionFromTemplate sample.

        Returns
        -------
        str
            The GUID of the new Decision.

        Raises
        ------
        PyegeriaException
        """
        json_body = checked_body(body, "create_decision_from_template", request_class="TemplateRequestBody",
                                 required=True)
        url = e64_url(self.platform_url, self.view_server, e64.DECISIONS_FROM_TEMPLATE)
        response = await self._async_make_request("POST", url, json_body)
        return response.json().get("guid", NO_GUID_RETURNED)

    @dynamic_catch
    def create_decision_from_template(self, body: dict | TemplateRequestBody) -> str:
        """ Create a Decision from an existing element used as a template.

        Needs Egeria 6.4 (odpi/egeria#9463).

        Parameters
        ----------
        body: dict | TemplateRequestBody
            See the createDecisionFromTemplate sample.

        Returns
        -------
        str
            The GUID of the new Decision.

        Raises
        ------
        PyegeriaException
        """
        return run_sync(self._async_create_decision_from_template(body))

    @dynamic_catch
    async def _async_update_decision(self, decision_guid: str, body: dict | UpdateElementRequestBody) -> None:
        """ Update the properties of a Decision. Async version.

        Needs Egeria 6.4 (odpi/egeria#9463). A body is required. With mergeUpdate true (the default) only the
        properties sent change; with false the properties sent replace them all.

        Parameters
        ----------
        decision_guid: str
            The GUID of the Decision.
        body: dict | UpdateElementRequestBody
            An UpdateElementRequestBody whose properties are DecisionProperties. See the updateDecision sample.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            No body, or the properties object names a class other than DecisionProperties (refused before
            sending).
        PyegeriaException
        """
        json_body = checked_body(body, "update_decision", request_class="UpdateElementRequestBody",
                                 properties_classes={e64.DECISION_PROPERTIES}, required=True)
        url = e64_url(self.platform_url, self.view_server, e64.DECISIONS_UPDATE, decisionGUID=decision_guid)
        await self._async_make_request("POST", url, json_body)
        logger.info(f"Updated Decision {decision_guid}")

    @dynamic_catch
    def update_decision(self, decision_guid: str, body: dict | UpdateElementRequestBody) -> None:
        """ Update the properties of a Decision.

        Needs Egeria 6.4 (odpi/egeria#9463). A body is required; mergeUpdate is passed through.

        Parameters
        ----------
        decision_guid: str
            The GUID of the Decision.
        body: dict | UpdateElementRequestBody
            See the updateDecision sample.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            No body, or the wrong properties class (refused before sending).
        PyegeriaException
        """
        run_sync(self._async_update_decision(decision_guid, body))

    @dynamic_catch
    async def _async_delete_decision(self, decision_guid: str,
                                     body: Optional[dict | DeleteElementRequestBody] = None,
                                     cascade: bool = False) -> None:
        """ Delete a Decision. Async version.

        Needs Egeria 6.4 (odpi/egeria#9463).

        Parameters
        ----------
        decision_guid: str
            The GUID of the Decision.
        body: dict | DeleteElementRequestBody, optional
            See the deleteDecision sample. Without one, a DeleteElementRequestBody carrying `cascade` is sent.
        cascade: bool, default False
            Cascade the delete; used only when no body is given.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
        """
        json_body = checked_body(body, "delete_decision", request_class="DeleteElementRequestBody",
                                 default_body={"class": "DeleteElementRequestBody", "cascadedDelete": cascade})
        url = e64_url(self.platform_url, self.view_server, e64.DECISIONS_DELETE, decisionGUID=decision_guid)
        await self._async_make_request("POST", url, json_body)
        logger.info(f"Deleted Decision {decision_guid} with cascade {cascade}")

    @dynamic_catch
    def delete_decision(self, decision_guid: str, body: Optional[dict | DeleteElementRequestBody] = None,
                        cascade: bool = False) -> None:
        """ Delete a Decision.

        Needs Egeria 6.4 (odpi/egeria#9463).

        Parameters
        ----------
        decision_guid: str
            The GUID of the Decision.
        body: dict | DeleteElementRequestBody, optional
            See the deleteDecision sample.
        cascade: bool, default False
            Cascade the delete; used only when no body is given.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
        """
        run_sync(self._async_delete_decision(decision_guid, body, cascade))

    @dynamic_catch
    async def _async_get_decisions_by_name(self, name: Optional[str] = None,
                                           body: Optional[dict | FilterRequestBody] = None,
                                           start_from: int = 0, page_size: int = 0,
                                           graph_query_depth: int = 3, output_format: str = "JSON",
                                           report_spec: str | dict = None,
                                           **kwargs: Unpack[ListFilters]) -> list | str:
        """ Return the Decisions with a particular name. Async version.

        Needs Egeria 6.4 (odpi/egeria#9463).

        Parameters
        ----------
        name: str, optional
            The name to match. Ignored when a body is given.
        body: dict | FilterRequestBody, optional
            See the getDecisionsByName sample.
        start_from: int, default 0
        page_size: int, default 0
        graph_query_depth: int, default 3
        output_format: str, default "JSON"
            JSON, DICT, MD, FORM, REPORT, LIST, MERMAID or HTML.
        report_spec: str | dict, optional
        **kwargs
            The list filters (see ListFilters).

        Returns
        -------
        list | str
            The matching Decisions, or NO_ELEMENTS_FOUND.

        Raises
        ------
        PyegeriaException
        """
        url = e64_url(self.platform_url, self.view_server, e64.DECISIONS_BY_NAME)
        params = {"start_from": start_from, "page_size": page_size, "graph_query_depth": graph_query_depth,
                  "output_format": output_format, "report_spec": report_spec, "body": body}
        params.update(kwargs)
        params = {k: v for k, v in params.items() if v is not None}
        return await self._async_get_name_request(url, _type=e64.DECISION,
                                                  _gen_output=self._generate_referenceable_output,
                                                  filter_string=name, **params)

    @dynamic_catch
    def get_decisions_by_name(self, name: Optional[str] = None, body: Optional[dict | FilterRequestBody] = None,
                              start_from: int = 0, page_size: int = 0, graph_query_depth: int = 3,
                              output_format: str = "JSON", report_spec: str | dict = None,
                              **kwargs: Unpack[ListFilters]) -> list | str:
        """ Return the Decisions with a particular name.

        Needs Egeria 6.4 (odpi/egeria#9463). Parameters as for `_async_get_decisions_by_name`.

        Returns
        -------
        list | str
            The matching Decisions, or NO_ELEMENTS_FOUND.

        Raises
        ------
        PyegeriaException
        """
        return run_sync(self._async_get_decisions_by_name(name, body, start_from, page_size, graph_query_depth,
                                                          output_format, report_spec, **kwargs))

    @dynamic_catch
    async def _async_get_decision_by_guid(self, decision_guid: str, body: Optional[dict | GetRequestBody] = None,
                                          graph_query_depth: int = 3, output_format: str = "JSON",
                                          report_spec: str | dict = None,
                                          **kwargs: Unpack[GetFilters]) -> dict | str:
        """ Return a Decision by its GUID. Async version.

        Needs Egeria 6.4 (odpi/egeria#9463). On 6.4 the element carries the decisionOutcomes and
        inputsToDecision lists; inputsToDecision can name one element more than once, once per assessment.

        Parameters
        ----------
        decision_guid: str
            The GUID of the Decision.
        body: dict | GetRequestBody, optional
            See the getDecisionByGUID sample.
        graph_query_depth: int, default 3
        output_format: str, default "JSON"
        report_spec: str | dict, optional
        **kwargs
            The get filters (see GetFilters).

        Returns
        -------
        dict | str
            The Decision, or NO_ELEMENTS_FOUND.

        Raises
        ------
        PyegeriaException
        """
        url = e64_url(self.platform_url, self.view_server, e64.DECISIONS_RETRIEVE, decisionGUID=decision_guid)
        params = {"graph_query_depth": graph_query_depth, "output_format": output_format,
                  "report_spec": report_spec, "body": body}
        params.update(kwargs)
        params = {k: v for k, v in params.items() if v is not None}
        return await self._async_get_guid_request(url, _type=e64.DECISION,
                                                  _gen_output=self._generate_referenceable_output, **params)

    @dynamic_catch
    def get_decision_by_guid(self, decision_guid: str, body: Optional[dict | GetRequestBody] = None,
                             graph_query_depth: int = 3, output_format: str = "JSON",
                             report_spec: str | dict = None, **kwargs: Unpack[GetFilters]) -> dict | str:
        """ Return a Decision by its GUID.

        Needs Egeria 6.4 (odpi/egeria#9463). Parameters as for `_async_get_decision_by_guid`.

        Returns
        -------
        dict | str
            The Decision, or NO_ELEMENTS_FOUND.

        Raises
        ------
        PyegeriaException
        """
        return run_sync(self._async_get_decision_by_guid(decision_guid, body, graph_query_depth, output_format,
                                                         report_spec, **kwargs))

    @dynamic_catch
    async def _async_find_decisions(self, search_string: str = "*",
                                    body: Optional[dict | SearchStringRequestBody] = None,
                                    starts_with: bool = True, ends_with: bool = False, ignore_case: bool = False,
                                    start_from: int = 0, page_size: int = 100, graph_query_depth: int = 3,
                                    output_format: str = "JSON", report_spec: str | dict = None,
                                    **kwargs: Unpack[SearchFilters]) -> list | str:
        """ Return the Decisions that contain the search string. Async version.

        Needs Egeria 6.4 (odpi/egeria#9463).

        Parameters
        ----------
        search_string: str, default "*"
            The string to match; "*" matches every Decision. Ignored when a body is given.
        body: dict | SearchStringRequestBody, optional
            See the findDecisions sample.
        starts_with: bool, default True
        ends_with: bool, default False
        ignore_case: bool, default False
        start_from: int, default 0
        page_size: int, default 100
        graph_query_depth: int, default 3
        output_format: str, default "JSON"
        report_spec: str | dict, optional
        **kwargs
            The search filters (see SearchFilters).

        Returns
        -------
        list | str
            The matching Decisions, or NO_ELEMENTS_FOUND.

        Raises
        ------
        PyegeriaException
        """
        url = e64_url(self.platform_url, self.view_server, e64.DECISIONS_BY_SEARCH_STRING)
        params = {"search_string": search_string, "body": body, "starts_with": starts_with,
                  "ends_with": ends_with, "ignore_case": ignore_case, "start_from": start_from,
                  "page_size": page_size, "graph_query_depth": graph_query_depth,
                  "output_format": output_format, "report_spec": report_spec}
        params.update(kwargs)
        params = {k: v for k, v in params.items() if v is not None or k == "search_string"}
        return await self._async_find_request(url, _type=e64.DECISION,
                                              _gen_output=self._generate_referenceable_output, **params)

    @dynamic_catch
    def find_decisions(self, search_string: str = "*", body: Optional[dict | SearchStringRequestBody] = None,
                       starts_with: bool = True, ends_with: bool = False, ignore_case: bool = False,
                       start_from: int = 0, page_size: int = 100, graph_query_depth: int = 3,
                       output_format: str = "JSON", report_spec: str | dict = None,
                       **kwargs: Unpack[SearchFilters]) -> list | str:
        """ Return the Decisions that contain the search string.

        Needs Egeria 6.4 (odpi/egeria#9463). Parameters as for `_async_find_decisions`.

        Returns
        -------
        list | str
            The matching Decisions, or NO_ELEMENTS_FOUND.

        Raises
        ------
        PyegeriaException
        """
        return run_sync(self._async_find_decisions(search_string, body, starts_with, ends_with, ignore_case,
                                                   start_from, page_size, graph_query_depth, output_format,
                                                   report_spec, **kwargs))

    @dynamic_catch
    async def _async_link_decision_outcome(self, decision_guid: str, outcome_guid: str,
                                           body: Optional[dict | NewRelationshipRequestBody] = None) -> None:
        """ Link a Decision to an element that is an outcome of it (Outcome relationship). Async version.

        Needs Egeria 6.4 (odpi/egeria#9463). Outcome is a uni-link: there is at most one between the two
        elements, so it is detached by the two GUIDs and nothing is returned. With no body, no body is sent.

        Parameters
        ----------
        decision_guid: str
            The GUID of the Decision (end 1).
        outcome_guid: str
            The GUID of the element that is the outcome (end 2, any Referenceable).
        body: dict | NewRelationshipRequestBody, optional
            Properties are OutcomeProperties: label, description, importance, disposition. See the
            linkDecisionOutcome sample.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            The properties object names a class other than OutcomeProperties (refused before sending).
        PyegeriaException
        """
        json_body = checked_body(body, "link_decision_outcome", request_class="NewRelationshipRequestBody",
                                 properties_classes={e64.OUTCOME_PROPERTIES})
        url = e64_url(self.platform_url, self.view_server, e64.OUTCOMES_ATTACH, decisionGUID=decision_guid,
                      outcomeGUID=outcome_guid)
        await self._async_make_request("POST", url, json_body)
        logger.info(f"Linked Decision {decision_guid} to outcome {outcome_guid}")

    @dynamic_catch
    def link_decision_outcome(self, decision_guid: str, outcome_guid: str,
                              body: Optional[dict | NewRelationshipRequestBody] = None) -> None:
        """ Link a Decision to an element that is an outcome of it (Outcome relationship).

        Needs Egeria 6.4 (odpi/egeria#9463). Uni-link: nothing is returned. With no body, no body is sent.

        Parameters
        ----------
        decision_guid: str
            The GUID of the Decision.
        outcome_guid: str
            The GUID of the outcome element.
        body: dict | NewRelationshipRequestBody, optional
            See the linkDecisionOutcome sample.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            The wrong properties class (refused before sending).
        PyegeriaException
        """
        run_sync(self._async_link_decision_outcome(decision_guid, outcome_guid, body))

    @dynamic_catch
    async def _async_detach_decision_outcome(self, decision_guid: str, outcome_guid: str,
                                             body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Remove the Outcome relationship between a Decision and an element. Async version.

        Needs Egeria 6.4 (odpi/egeria#9463). With no body, no body is sent.

        Parameters
        ----------
        decision_guid: str
            The GUID of the Decision.
        outcome_guid: str
            The GUID of the outcome element.
        body: dict | DeleteRelationshipRequestBody, optional
            See the detachDecisionOutcome sample.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
        """
        json_body = checked_body(body, "detach_decision_outcome", request_class="DeleteRelationshipRequestBody")
        url = e64_url(self.platform_url, self.view_server, e64.OUTCOMES_DETACH, decisionGUID=decision_guid,
                      outcomeGUID=outcome_guid)
        await self._async_make_request("POST", url, json_body)
        logger.info(f"Detached Decision {decision_guid} from outcome {outcome_guid}")

    @dynamic_catch
    def detach_decision_outcome(self, decision_guid: str, outcome_guid: str,
                                body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Remove the Outcome relationship between a Decision and an element.

        Needs Egeria 6.4 (odpi/egeria#9463). With no body, no body is sent.

        Parameters
        ----------
        decision_guid: str
            The GUID of the Decision.
        outcome_guid: str
            The GUID of the outcome element.
        body: dict | DeleteRelationshipRequestBody, optional
            See the detachDecisionOutcome sample.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
        """
        run_sync(self._async_detach_decision_outcome(decision_guid, outcome_guid, body))

    @dynamic_catch
    async def _async_link_assessment(self, element_guid: str, decision_guid: str,
                                     body: Optional[dict | NewRelationshipRequestBody] = None) -> str:
        """ Record that an element was assessed for a Decision (Assessment relationship). Async version.

        Needs Egeria 6.4 (odpi/egeria#9463). Assessment is a MULTI-link, as License and Certification are: the
        same element can be assessed for the same Decision many times, and each call creates a new
        relationship. The GUID returned identifies that relationship; `update_assessment` and
        `detach_assessment` take it. With no body, no body is sent.

        Parameters
        ----------
        element_guid: str
            The GUID of the element assessed (end 1, any Referenceable).
        decision_guid: str
            The GUID of the Decision the assessment contributes to (end 2).
        body: dict | NewRelationshipRequestBody, optional
            Properties are AssessmentProperties: label, description, assessor, assessorTypeName,
            assessorPropertyName, assessmentTime, expiryTime, notes, additionalProperties. See the
            linkAssessment sample.

        Returns
        -------
        str
            The GUID of the new Assessment relationship, or NO_GUID_RETURNED if Egeria sent none.

        Raises
        ------
        PyegeriaInvalidParameterException
            The properties object names a class other than AssessmentProperties (refused before sending).
        PyegeriaException
        """
        json_body = checked_body(body, "link_assessment", request_class="NewRelationshipRequestBody",
                                 properties_classes={e64.ASSESSMENT_PROPERTIES})
        url = e64_url(self.platform_url, self.view_server, e64.ASSESSMENTS_ATTACH, elementGUID=element_guid,
                      decisionGUID=decision_guid)
        resp = await self._async_make_request("POST", url, json_body)
        return resp.json().get("guid", NO_GUID_RETURNED)

    @dynamic_catch
    def link_assessment(self, element_guid: str, decision_guid: str,
                        body: Optional[dict | NewRelationshipRequestBody] = None) -> str:
        """ Record that an element was assessed for a Decision (Assessment relationship).

        Needs Egeria 6.4 (odpi/egeria#9463). Multi-link, as License is: each call creates a new relationship
        and returns its GUID, which `update_assessment` and `detach_assessment` take.

        Parameters
        ----------
        element_guid: str
            The GUID of the element assessed.
        decision_guid: str
            The GUID of the Decision.
        body: dict | NewRelationshipRequestBody, optional
            See the linkAssessment sample.

        Returns
        -------
        str
            The GUID of the new Assessment relationship, or NO_GUID_RETURNED if Egeria sent none.

        Raises
        ------
        PyegeriaInvalidParameterException
            The wrong properties class (refused before sending).
        PyegeriaException
        """
        return run_sync(self._async_link_assessment(element_guid, decision_guid, body))

    @dynamic_catch
    async def _async_update_assessment(self, assessment_guid: str, body: dict | UpdateRelationshipRequestBody) -> None:
        """ Update the properties of one Assessment relationship. Async version.

        Needs Egeria 6.4 (odpi/egeria#9463). The relationship is named by its own GUID, as returned by
        `link_assessment` (as `update_license` takes the License GUID). A body is required; mergeUpdate is
        passed through.

        Parameters
        ----------
        assessment_guid: str
            The GUID of the Assessment relationship.
        body: dict | UpdateRelationshipRequestBody
            Properties are AssessmentProperties. See the updateAssessment sample.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            No body, or the properties object names a class other than AssessmentProperties (refused before
            sending).
        PyegeriaException
        """
        json_body = checked_body(body, "update_assessment", request_class="UpdateRelationshipRequestBody",
                                 properties_classes={e64.ASSESSMENT_PROPERTIES}, required=True)
        url = e64_url(self.platform_url, self.view_server, e64.ASSESSMENTS_UPDATE, assessmentGUID=assessment_guid)
        await self._async_make_request("POST", url, json_body)
        logger.info(f"Updated Assessment {assessment_guid}")

    @dynamic_catch
    def update_assessment(self, assessment_guid: str, body: dict | UpdateRelationshipRequestBody) -> None:
        """ Update the properties of one Assessment relationship.

        Needs Egeria 6.4 (odpi/egeria#9463). Named by the relationship GUID `link_assessment` returned. A body
        is required; mergeUpdate is passed through.

        Parameters
        ----------
        assessment_guid: str
            The GUID of the Assessment relationship.
        body: dict | UpdateRelationshipRequestBody
            See the updateAssessment sample.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            No body, or the wrong properties class (refused before sending).
        PyegeriaException
        """
        run_sync(self._async_update_assessment(assessment_guid, body))

    @dynamic_catch
    async def _async_detach_assessment(self, assessment_guid: str,
                                       body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Remove one Assessment relationship. Async version.

        Needs Egeria 6.4 (odpi/egeria#9463). Named by the relationship GUID `link_assessment` returned (as
        `unlicense_element` takes the License GUID); other assessments of the same element stay. With no body,
        no body is sent.

        Parameters
        ----------
        assessment_guid: str
            The GUID of the Assessment relationship.
        body: dict | DeleteRelationshipRequestBody, optional
            See the detachAssessment sample.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
        """
        json_body = checked_body(body, "detach_assessment", request_class="DeleteRelationshipRequestBody")
        url = e64_url(self.platform_url, self.view_server, e64.ASSESSMENTS_DETACH, assessmentGUID=assessment_guid)
        await self._async_make_request("POST", url, json_body)
        logger.info(f"Detached Assessment {assessment_guid}")

    @dynamic_catch
    def detach_assessment(self, assessment_guid: str,
                          body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """ Remove one Assessment relationship.

        Needs Egeria 6.4 (odpi/egeria#9463). Named by the relationship GUID `link_assessment` returned. With no
        body, no body is sent.

        Parameters
        ----------
        assessment_guid: str
            The GUID of the Assessment relationship.
        body: dict | DeleteRelationshipRequestBody, optional
            See the detachAssessment sample.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
        """
        run_sync(self._async_detach_assessment(assessment_guid, body))

    #
    # LayoutStandardRule (a GovernanceRule; see pyegeria.core.egeria_layout_names). Bind it with the existing
    # attach_governed_by_definition (rule -> folder) and link_design_to_implementation (rule -> schema type).
    #

    @dynamic_catch
    async def _async_create_layout_standard_rule(self, qualified_name: str, display_name: Optional[str] = None, *,
                                                 enforcement_mode: Optional[str] = None,
                                                 description: Optional[str] = None,
                                                 version_identifier: Optional[str] = None,
                                                 additional_properties: Optional[dict] = None,
                                                 body: Optional[dict] = None) -> str:
        """Create a LayoutStandardRule: the rule that the files and directories beneath the folders it governs
        follow a layout. Async version.

        Needs an Egeria with the layout types (see pyegeria.core.egeria_layout_gate). The rule is its own anchor.
        Link it to its DirectorySchemaType with `link_design_to_implementation` (ImplementedBy) and to each folder
        it governs with `attach_governed_by_definition` (GovernedBy).

        Parameters
        ----------
        qualified_name : str
            The unique name. Egeria's own adopt action uses ``LayoutStandardRule::<folder qualifiedName>``.
        display_name, description, version_identifier : str, optional
            Sent only when given.
        enforcement_mode : str, optional
            ``enforced`` (each violation a request for action) or ``advisory`` (violations only counted). Sent only
            when given: pyegeria sends no default.
        additional_properties : dict, optional
            Sent exactly as given; pyegeria never fills it.
        body : dict, optional
            A whole NewElementRequestBody instead of the arguments. Its properties must be
            LayoutStandardRuleProperties and carry only keys that class reads.

        Returns
        -------
        str
            The GUID of the new rule, as Egeria returned it.

        Raises
        ------
        PyegeriaInvalidParameterException
            Refused locally, before Egeria: no layout types on the platform; an enforcement mode other than
            enforced or advisory; a properties class other than LayoutStandardRuleProperties; keys that class
            does not read.
        PyegeriaAPIException
            Raised by the server when an issue arises in processing a valid request.
        """
        method = "create_layout_standard_rule"
        check_enforcement_mode(enforcement_mode, method)
        await async_require_layout_types(self, method)
        if body is None:
            props = {"class": layout.LAYOUT_STANDARD_RULE_PROPERTIES, "typeName": layout.LAYOUT_STANDARD_RULE,
                     "qualifiedName": qualified_name, "displayName": display_name, "description": description,
                     "versionIdentifier": version_identifier, "enforcementMode": enforcement_mode,
                     "additionalProperties": additional_properties}
            body = {"class": "NewElementRequestBody", "isOwnAnchor": True,
                    "properties": {k: v for k, v in props.items() if v is not None}}
        else:
            check_enforcement_mode((body.get("properties") or {}).get("enforcementMode"), method)
        payload = checked_body(body, method, request_class="NewElementRequestBody",
                               properties_classes={layout.LAYOUT_STANDARD_RULE_PROPERTIES}, required=True)
        response = await self._async_make_request(
            "POST", e64_url(self.platform_url, self.view_server, layout.GOVERNANCE_DEFINITIONS), payload)
        guid = (response.json() or {}).get("guid")
        if not guid:
            refuse(method, f"{method}: Egeria returned no GUID for the new rule.")
        logger.info(f"Created LayoutStandardRule {guid}.")
        return guid

    @dynamic_catch
    def create_layout_standard_rule(self, qualified_name: str, display_name: Optional[str] = None, *,
                                    enforcement_mode: Optional[str] = None, description: Optional[str] = None,
                                    version_identifier: Optional[str] = None,
                                    additional_properties: Optional[dict] = None, body: Optional[dict] = None) -> str:
        """Create a LayoutStandardRule. See `_async_create_layout_standard_rule`."""
        return run_sync(self._async_create_layout_standard_rule(
            qualified_name, display_name, enforcement_mode=enforcement_mode, description=description,
            version_identifier=version_identifier, additional_properties=additional_properties, body=body))

    @dynamic_catch
    async def _async_update_layout_standard_rule(self, rule_guid: str, *, enforcement_mode: Optional[str] = None,
                                                 display_name: Optional[str] = None,
                                                 description: Optional[str] = None,
                                                 version_identifier: Optional[str] = None,
                                                 additional_properties: Optional[dict] = None,
                                                 merge_update: bool = True, body: Optional[dict] = None) -> None:
        """Update a LayoutStandardRule. Only the arguments given are sent; with merge_update (the default) the
        others keep their values. Async version. Refusals as for create.

        A full ``body`` (an UpdateElementRequestBody) may be given instead of the arguments, as for create: its
        properties must be LayoutStandardRuleProperties and carry only keys that class reads."""
        method = "update_layout_standard_rule"
        check_enforcement_mode(enforcement_mode, method)
        await async_require_layout_types(self, method)
        if body is None:
            props = {"class": layout.LAYOUT_STANDARD_RULE_PROPERTIES, "typeName": layout.LAYOUT_STANDARD_RULE,
                     "displayName": display_name, "description": description,
                     "versionIdentifier": version_identifier, "enforcementMode": enforcement_mode,
                     "additionalProperties": additional_properties}
            body = {"class": "UpdateElementRequestBody", "mergeUpdate": merge_update,
                    "properties": {k: v for k, v in props.items() if v is not None}}
        elif isinstance(body, dict):
            check_enforcement_mode((body.get("properties") or {}).get("enforcementMode"), method)
        payload = checked_body(body, method, request_class="UpdateElementRequestBody",
                               properties_classes={layout.LAYOUT_STANDARD_RULE_PROPERTIES}, required=True)
        await self._async_make_request("POST", e64_url(self.platform_url, self.view_server,
                                                       layout.GOVERNANCE_DEFINITION_UPDATE,
                                                       governanceDefinitionGUID=rule_guid), payload)

    @dynamic_catch
    def update_layout_standard_rule(self, rule_guid: str, *, enforcement_mode: Optional[str] = None,
                                    display_name: Optional[str] = None, description: Optional[str] = None,
                                    version_identifier: Optional[str] = None,
                                    additional_properties: Optional[dict] = None, merge_update: bool = True,
                                    body: Optional[dict] = None) -> None:
        """Update a LayoutStandardRule. See `_async_update_layout_standard_rule`."""
        return run_sync(self._async_update_layout_standard_rule(
            rule_guid, enforcement_mode=enforcement_mode, display_name=display_name, description=description,
            version_identifier=version_identifier, additional_properties=additional_properties,
            merge_update=merge_update, body=body))

    @dynamic_catch
    async def _async_find_layout_standard_rules(self, search_string: str = "*", start_from: int = 0,
                                                page_size: int = 100) -> list[dict]:
        """The LayoutStandardRules whose properties match `search_string`, each as
        ``{"guid", "qualifiedName", "displayName", "enforcementMode", "additionalProperties"}`` (keys Egeria did
        not return are left out). An empty list when none match. Async version."""
        method = "find_layout_standard_rules"
        await async_require_layout_types(self, method)
        body = {"class": "SearchStringRequestBody",
                "searchString": None if search_string in ("*", "") else search_string,
                "metadataElementTypeName": layout.LAYOUT_STANDARD_RULE, "startFrom": start_from,
                "pageSize": page_size}
        body = {k: v for k, v in body.items() if v is not None}
        try:
            response = await self._async_make_request(
                "POST", e64_url(self.platform_url, self.view_server, layout.GOVERNANCE_DEFINITIONS_BY_SEARCH_STRING),
                body)
        except PyegeriaNotFoundException:
            return []
        return [dl.rule_dict(e) for e in (response.json() or {}).get(layout.ROOT_ELEMENTS_LIST_KEY) or []
                if dl.is_type(e, layout.LAYOUT_STANDARD_RULE)]

    @dynamic_catch
    def find_layout_standard_rules(self, search_string: str = "*", start_from: int = 0,
                                   page_size: int = 100) -> list[dict]:
        """The LayoutStandardRules whose properties match `search_string`. See
        `_async_find_layout_standard_rules`."""
        return run_sync(self._async_find_layout_standard_rules(search_string, start_from, page_size))


if __name__ == "__main__":
    print("Main-Metadata Explorer")
