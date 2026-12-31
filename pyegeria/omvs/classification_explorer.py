"""
SPDX-License-Identifier: Apache-2.0
Copyright Contributors to the ODPi Egeria project.

Classification Explorer OMVS Client

This module provides the Python client for the Classification Explorer Open Metadata View Service (OMVS).
It allows for exploring and managing classifications on metadata elements.
"""

import asyncio

from httpx import Response
from loguru import logger
from typing import Any, Optional
from typing import Unpack
from pyegeria.core.request_filters import deprecated_names
from pyegeria.core.request_filters import GetFilters, ListFilters, SearchFilters
from pyegeria.core.request_filters import filter_body_kwargs
from pyegeria.core.request_filters import SearchRefused
from pyegeria.core._exceptions import PyegeriaException, PyegeriaInvalidParameterException
from pyegeria.core._server_client import ServerClient
from pyegeria.core._globals import default_timeout, NO_ELEMENTS_FOUND
from pyegeria.view.base_report_formats import select_report_spec, get_report_spec_match
from pyegeria.models import LevelIdentifierQueryBody, FilterRequestBody, GetRequestBody, NewClassificationRequestBody, \
    DeleteClassificationRequestBody, NewRelationshipRequestBody, DeleteRelationshipRequestBody, \
    UpdateRelationshipRequestBody, SearchStringRequestBody, UpdateClassificationRequestBody, \
    NewAttachmentRequestBody, UpdateElementRequestBody, FindPropertyNamesRequestBody, ResultsRequestBody, \
    FindRequestBody, ContentStatusSearchString, ContentStatusFilterRequestBody
from pyegeria.view.output_formatter import (
    _extract_referenceable_properties,
    populate_columns_from_properties,
    get_required_relationships,
)
from pyegeria.core.utils import body_slimmer, dynamic_catch
from pyegeria.core.async_runner import run_sync





# Types every element has: '*' with one of these lists the whole repository.
_ROOT_TYPES = frozenset({"OpenMetadataRoot", "Referenceable"})
# '*' lists a type page by page: the caller's page_size, 100 when none is given, never more than 100.
STAR_PAGE_MAX = 100


def _string_condition(property_name: str, operator: str, value: str) -> dict:
    """One SearchProperties condition on a string property."""
    return {"property": property_name, "operator": operator,
            "value": {"class": "PrimitiveTypePropertyValue", "typeName": "string", "primitiveValue": value}}


def _match_operator(starts_with: bool, ends_with: bool, ignore_case: bool) -> str:
    """The PropertyComparisonOperator for a search string, mirroring the property-value search options.
    Egeria matches the value literally (it escapes LIKE wildcards), so no regex is needed."""
    if starts_with and ends_with:
        op = "EQ"
    elif starts_with:
        op = "STARTS_WITH"
    elif ends_with:
        op = "ENDS_WITH"
    else:
        op = "LIKE"
    return f"CASE_INSENSITIVE_{op}" if ignore_case else op

class ClassificationExplorer(ServerClient):
    """
    Client for the Classification Explorer OMVS.

    This class provides methods to explore and manage classifications on metadata elements
    and their relationships within the Egeria ecosystem.
    """

    def __init__(
            self,
            view_server: str,
            platform_url: str,
            user_id: Optional[str] = None,
            user_pwd: Optional[str] = None,
            token: Optional[str] = None,
            **kwargs,
    ):
        super().__init__(
            view_server,
            platform_url,
            user_id=user_id,
            user_pwd=user_pwd,
            token=token,
            **kwargs,
        )
        self.view_server = self.server_name
        self.classification_command_root: str = (
            f"{self.platform_url}/servers/{self.server_name}/api/open-metadata/classification-explorer"
        )

        # Default entity label for formatter when not specified
        self.REFERENCEABLE_LABEL = "Referenceable"

    @dynamic_catch
    def _extract_referenceable_output_properties(self, element: dict, columns_struct: dict) -> dict:
        """Populate requested columns from a generic Referenceable element.
        Tolerant of missing values; fills from properties, header, relationships, and mermaid graph.
        """
        col_data = populate_columns_from_properties(element, columns_struct)
        columns_list = col_data.get("formats", {}).get("attributes", [])

        # Header-derived fields (GUID, qualifiedName, displayName, etc.)
        header_props = _extract_referenceable_properties(element)
        for col in columns_list:
            key = col.get("key")
            if key in header_props:
                col["value"] = header_props.get(key)
            elif isinstance(key, str) and key.lower() == "guid":
                col["value"] = header_props.get("GUID")

        # Relationships (generic handler fills requested relationship-driven columns if present in format set)
        col_data = get_required_relationships(element, col_data)

        # Mermaid graph support if present
        mermaid_val = element.get("mermaidGraph", "") or ""
        for col in columns_list:
            if col.get("key") == "mermaid":
                col["value"] = mermaid_val
                break

        return col_data

    @dynamic_catch
    def _generate_referenceable_output(
        self,
        elements: dict | list[dict],
        filter_string: Optional[str] = None,
        element_type_name: Optional[str] = None,
        output_format: str = "DICT",
        report_spec: dict | str | None = None,
        **kwargs,
    ) -> str | list[dict]:
        """Resolve format set and generate output for Referenceable-derived elements."""
        return self._generate_formatted_output(
            elements=elements,
            query_string=filter_string,
            element_type_name=element_type_name or self.REFERENCEABLE_LABEL,
            output_format=output_format,
            report_spec=report_spec,
            extract_properties_func=self._extract_referenceable_output_properties,
            **kwargs,
        )

    #
    #   Get elements
    #
    @dynamic_catch
    async def _async_get_classified_elements_by(
            self,
            classification_name: str,
            body: Optional[dict | LevelIdentifierQueryBody] = None,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs
    ) -> list | str:
        """
        Return information about the elements classified with the specified classification. Async version.

        https://egeria-project.org/types/4/0422-Governed-Data-Classifications/

        Parameters
        ----------
        classification_name: str
            One of Impact, Confidence, Criticality, Confidentiality, Retention
        body: dict | LevelIdentifierQueryBody
            Details of the query. See LevelIdentifierQueryBody for details.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "LevelIdentifierQueryProperties",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT",
            "returnSpecificLevel": true,
            "levelIdentifier": 3
        }

        """
        if classification_name not in ["Confidence", "Criticality", "Confidentiality", "Impact", "Retention"]:
            print("Invalid classification name. Must be one of Confidence, Criticality, Confidentiality, Impact, Retention")
            raise PyegeriaException(context="Invalid classification name")
        url = (f"{self.classification_command_root}/elements/by-{classification_name.lower()}")

        response = await self._async_get_level_identifier_query_body_request(
            url=url, _gen_output=self._generate_referenceable_output, output_format=output_format,
            report_spec=report_spec, body=body, **kwargs
        )
        return response

    @dynamic_catch
    def get_classified_elements_by(
            self,
            classification_name: str,
            body: Optional[dict | LevelIdentifierQueryBody] = None,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs
    ) -> list | str:
        """
        Return information about the elements classified with the specified classification.

        https://egeria-project.org/types/4/0422-Governed-Data-Classifications/

        Parameters
        ----------
        classification_name: str
            One of impact, confidence, criticality, confidentiality, retention
        body: dict | LevelIdentifierQueryBody
            Details of the query. See LevelIdentifierQueryBody for details.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "LevelIdentifierQueryProperties",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT",
            "returnSpecificLevel": true,
            "levelIdentifier": 3
        }

        """

        response = run_sync(
            self._async_get_classified_elements_by(
                classification_name, body, output_format, report_spec, **kwargs
            )
        )
        return response

    @dynamic_catch
    async def _async_get_security_tagged_elements(
            self,
            body: dict,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs
    ) -> list | str:
        """
        Return information about the elements classified with the security tags classification. Async version.
        https://egeria-project.org/types/4/0422-Governed-Data-Classifications/

        Parameters
        ----------
        body: dict
            Details of the query.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class" : "SecurityTagQueryProperties",
            "effectiveTime" : "{{$isoTimestamp}}",
            "asOfTime" : "{{$isoTimestamp}}",
            "forLineage" : false,
            "forDuplicateProcessing" : false,
            "metadataElementTypeName" : "GlossaryTerm",
            "limitResultsByStatus" : ["ACTIVE"],
            "sequencingProperty" : "???",
            "sequencingOrder" : "LAST_UPDATE_RECENT",
            "securityLabels" : [ "???" ],
            "securityProperties" : {
               "propertyName" : "propertyValue"
            },
            "accessGroups" : {
                "groupName" : [ "???" ]
            }
        }

        """

        url = (f"{self.classification_command_root}/elements/by-security-tags")

        response = await self._async_make_request("POST", url, body_slimmer(body), **kwargs)
        elements = response.json().get("elements", None)
        if elements is None:
            elements = response.json().get("element", NO_ELEMENTS_FOUND)

        if type(elements) is str:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format != 'JSON':  # return a simplified markdown representation
            logger.info(f"Found elements, output format: {output_format} and report_spec: {report_spec}")
            return self._generate_referenceable_output(elements, "", "Referenceable",
                                                       output_format, report_spec, **kwargs)
        return elements

    @dynamic_catch
    def get_security_tagged_elements(
            self,
            body: dict,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs
    ) -> list | str:
        """
        Return information about the elements classified with the specified classification.

        https://egeria-project.org/types/4/0422-Governed-Data-Classifications/

        Parameters
        ----------
        body: dict
            Details of the query. See LevelIdentifierQueryBody for details.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class" : "SecurityTagQueryProperties",
            "effectiveTime" : "{{$isoTimestamp}}",
            "asOfTime" : "{{$isoTimestamp}}",
            "forLineage" : false,
            "forDuplicateProcessing" : false,
            "metadataElementTypeName" : "GlossaryTerm",
            "limitResultsByStatus" : ["ACTIVE"],
            "sequencingProperty" : "???",
            "sequencingOrder" : "LAST_UPDATE_RECENT",
            "securityLabels" : [ "???" ],
            "securityProperties" : {
               "propertyName" : "propertyValue"
            },
            "accessGroups" : {
                "groupName" : [ "???" ]
            }
        }
        """

        response = run_sync(
            self._async_get_security_tagged_elements(
                body, output_format, report_spec, **kwargs
            )
        )
        return response

    @dynamic_catch
    async def _async_get_owners_elements(
            self,
            owner_name: str,
            body: Optional[dict | FilterRequestBody] = None,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
        Return information about the elements classified with the ownership classification. Async version.

        https://egeria-project.org/types/4/0422-Governed-Data-Classifications/

        Parameters
        ----------
        owner_name: str
            Name of owner to retrieve elements for.
        body: dict | FilterRequestBody
            Details of the query. See LevelIdentifierQueryBody for details.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "FilterRequestBody",
            "filter": "????",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        url = (f"{self.classification_command_root}/elements/by-ownership")

        response = await self._async_get_name_request(
            url=url,
            _type="Referenceable",
            _gen_output=self._generate_referenceable_output,
            output_format=output_format,
            report_spec=report_spec,
            body=body,
            **{"filter_string": owner_name, **kwargs}
        )
        return response

    @dynamic_catch
    def get_owners_elements(
            self,
            owner_name: str,
            body: Optional[dict | FilterRequestBody] = None,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
        Return information about the elements classified with the ownership classification.

        https://egeria-project.org/types/4/0422-Governed-Data-Classifications/

        Parameters
        ----------
        owner_name: str
            Name of owner to retrieve elements for.
        body: dict | FilterRequestBody
            Details of the query. See LevelIdentifierQueryBody for details.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "FilterRequestBody",
            "filter": "????",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        response = run_sync(
            self._async_get_owners_elements(owner_name, body, output_format, report_spec, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_get_root_elements_by_category(
            self,
            category: str,
            body: Optional[dict | FilterRequestBody] = None,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
        Retrieve elements by a value found in the category property. The value must match exactly. Async version.

        https://egeria-project.org/types/

        Parameters
        ----------
        category: str
            The category value to retrieve elements for. Must match exactly.
        body: dict | FilterRequestBody
            Details of the query.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "FilterRequestBody",
            "filter": "Add category here",
            "startFrom": 0,
            "pageSize": 10,
            "asOfTime": "{{$isoTimestamp}}",
            "effectiveTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false
        }

        """

        url = (f"{self.classification_command_root}/elements/by-category")

        response = await self._async_get_name_request(
            url=url,
            _type="Referenceable",
            _gen_output=self._generate_referenceable_output,
            output_format=output_format,
            report_spec=report_spec,
            body=body,
            **{"filter_string": category, **kwargs}
        )
        return response

    @dynamic_catch
    def get_root_elements_by_category(
            self,
            category: str,
            body: Optional[dict | FilterRequestBody] = None,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
        Retrieve elements by a value found in the category property. The value must match exactly.

        https://egeria-project.org/types/

        Parameters
        ----------
        category: str
            The category value to retrieve elements for. Must match exactly.
        body: dict | FilterRequestBody
            Details of the query.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "FilterRequestBody",
            "filter": "Add category here",
            "startFrom": 0,
            "pageSize": 10,
            "asOfTime": "{{$isoTimestamp}}",
            "effectiveTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false
        }

        """

        response = run_sync(
            self._async_get_root_elements_by_category(category, body, output_format, report_spec, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_get_subject_area_members(
            self,
            subject_area: str,
            body: dict | FilterRequestBody,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
        Return information about the elements classified with the subject area classification. Async version.

        https://egeria-project.org/types/4/0422-Governed-Data-Classifications/

        Parameters
        ----------
        subject_area: str
            Name of subject area to retrieve elements for.
        body: dict | FilterRequestBody
            Details of the query. See LevelIdentifierQueryBody for details.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "FilterRequestBody",
            "filter": "????",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }


        """

        url = (f"{self.classification_command_root}/elements/by-ownership")

        response = await self._async_get_name_request(
            url=url,
            _type="Referenceable",
            _gen_output=self._generate_referenceable_output,
            output_format=output_format,
            report_spec=report_spec,
            body=body,
            **{"filter_string": subject_area, **kwargs}
        )
        return response

    @dynamic_catch
    def get_subject_area_members(
            self,
            subject_area: str,
            body: dict | FilterRequestBody,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
        Return information about the elements classified with the subject area classification.

        https://egeria-project.org/types/4/0422-Governed-Data-Classifications/

        Parameters
        ----------
        subject_area: str
            Name of subject area to retrieve elements for.
        body: dict | FilterRequestBody
            Details of the query. See LevelIdentifierQueryBody for details.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "FilterRequestBody",
            "filter": "????",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }



        """

        response = run_sync(
            self._async_get_subject_area_members(
                subject_area, body, output_format, report_spec, **kwargs
            )
        )
        return response

    @dynamic_catch
    async def _async_get_elements_by_origin(
            self,
            body: dict,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs
    ) -> list | str:
        """
        Return information about the digital resources from a specific origin. Async version.

        https://egeria-project.org/types/4/0440-Organizational-Controls/

        Parameters
        ----------

        body: dict
            Details of the query.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class" : "FindDigitalResourceOriginProperties",
            "effectiveTime" : "{{$isoTimestamp}}",
            "asOfTime" : "{{$isoTimestamp}}",
            "forLineage" : false,
            "forDuplicateProcessing" : false,
            "metadataElementTypeName" : "GlossaryTerm",
            "limitResultsByStatus" : ["ACTIVE"],
            "sequencingProperty" : "???",
            "sequencingOrder" : "LAST_UPDATE_RECENT",
            "organizationGUID" : "????",
            "businessCapabilityGUID" : "????",
            "otherOriginValues" : {
                 "propertyName" : "propertyValue"
            }
        }

        """

        url = (f"{self.classification_command_root}/elements/by-digital-resource-origin")

        response = await self._async_make_request("POST", url, body_slimmer(body), timeout=default_timeout, **kwargs)
        elements = response.json().get("elements", None)
        if elements is None:
            elements = response.json().get("element", NO_ELEMENTS_FOUND)

        if type(elements) is str:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format != 'JSON':  # return a simplified markdown representation
            logger.info(f"Found elements, output format: {output_format} and report_spec: {report_spec}")
            return self._generate_referenceable_output(elements, "", "Referenceable",
                                                       output_format, report_spec, **kwargs)
        return elements

    @dynamic_catch
    def get_elements_by_origin(
            self,
            body: dict,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs
    ) -> list | str:
        """
        Return information about the digital resources from a specific origin.

        https://egeria-project.org/types/4/0440-Organizational-Controls/

        Parameters
        ----------

        body: dict
            Details of the query.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class" : "FindDigitalResourceOriginProperties",
            "effectiveTime" : "{{$isoTimestamp}}",
            "asOfTime" : "{{$isoTimestamp}}",
            "forLineage" : false,
            "forDuplicateProcessing" : false,
            "metadataElementTypeName" : "GlossaryTerm",
            "limitResultsByStatus" : ["ACTIVE"],
            "sequencingProperty" : "???",
            "sequencingOrder" : "LAST_UPDATE_RECENT",
            "organizationGUID" : "????",
            "businessCapabilityGUID" : "????",
            "otherOriginValues" : {
                 "propertyName" : "propertyValue"
            }
        }


        """

        response = run_sync(
            self._async_get_elements_by_origin(body, output_format, report_spec, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_get_meanings(
            self,
            element_guid: str,
            body: dict,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve the glossary terms linked via a "SemanticAssignment" relationship to the requested element. Async version.
        https://egeria-project.org/types/4/0440-Organizational-Controls/

        Parameters
        __________
        element_guid: str
            Element to retrieve information for.
        body: dict
            Details of the query.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class" : "SemanticAssignmentQueryProperties",
            "effectiveTime" : "{{$isoTimestamp}}",
            "asOfTime" : "{{$isoTimestamp}}",
            "forLineage" : false,
            "forDuplicateProcessing" : false,
            "metadataElementTypeName" : "GlossaryTerm",
            "limitResultsByStatus" : ["ACTIVE"],
            "sequencingProperty" : "???",
            "sequencingOrder" : "LAST_UPDATE_RECENT",
            "expression" : "????",
            "description" : "????",
            "status" : "VALIDATED",
            "returnSpecificConfidence" : true,
            "confidence" : 100,
            "createdBy" : "???",
            "steward" : "??",
            "source" : "???"

        }

        """

        url = (f"{self.classification_command_root}/glossaries/terms/by-semantic-assignment/{element_guid}")

        response = await self._async_make_request("POST", url, body_slimmer(body), timeout=default_timeout, **kwargs)
        elements = response.json().get("elements", None)
        if elements is None:
            elements = response.json().get("element", NO_ELEMENTS_FOUND)

        if type(elements) is str:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format != 'JSON':  # return a simplified markdown representation
            logger.info(f"Found elements, output format: {output_format} and report_spec: {report_spec}")
            return self._generate_referenceable_output(elements, "", "Referenceable",
                                                       output_format, report_spec, **kwargs)
        return elements

    @dynamic_catch
    def get_meanings(
            self,
            element_guid: str,
            body: dict,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve the glossary terms linked via a "SemanticAssignment" relationship to the requested element.
        https://egeria-project.org/types/4/0440-Organizational-Controls/

        Parameters
        __________
        element_guid: str
            Element to retrieve information for.
        body: dict
            Details of the query.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class" : "SemanticAssignmentQueryProperties",
            "effectiveTime" : "{{$isoTimestamp}}",
            "asOfTime" : "{{$isoTimestamp}}",
            "forLineage" : false,
            "forDuplicateProcessing" : false,
            "metadataElementTypeName" : "GlossaryTerm",
            "limitResultsByStatus" : ["ACTIVE"],
            "sequencingProperty" : "???",
            "sequencingOrder" : "LAST_UPDATE_RECENT",
            "expression" : "????",
            "description" : "????",
            "status" : "VALIDATED",
            "returnSpecificConfidence" : true,
            "confidence" : 100,
            "createdBy" : "???",
            "steward" : "??",
            "source" : "???"

        }

        """

        response = run_sync(
            self._async_get_meanings(element_guid, body, output_format, report_spec, **kwargs
                                    )
        )
        return response

    @dynamic_catch
    async def _async_get_semantic_assignees(
            self,
            term_guid: str,
            body: dict,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve the elements linked via a "SemanticAssignment" relationship to the requested glossary term. Async version.
        https://egeria-project.org/types/4/0440-Organizational-Controls/

        Parameters
        __________
        term_guid: str
            Element to retrieve information for.
        body: dict
            Details of the query.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class" : "SemanticAssignmentQueryProperties",
            "effectiveTime" : "{{$isoTimestamp}}",
            "asOfTime" : "{{$isoTimestamp}}",
            "forLineage" : false,
            "forDuplicateProcessing" : false,
            "metadataElementTypeName" : "GlossaryTerm",
            "limitResultsByStatus" : ["ACTIVE"],
            "sequencingProperty" : "???",
            "sequencingOrder" : "LAST_UPDATE_RECENT",
            "expression" : "????",
            "description" : "????",
            "status" : "VALIDATED",
            "returnSpecificConfidence" : true,
            "confidence" : 100,
            "createdBy" : "???",
            "steward" : "??",
            "source" : "???"

        }

        """

        url = (f"{self.classification_command_root}/elements/by-semantic-assignment/{term_guid}")

        response = await self._async_make_request("POST", url, body_slimmer(body), timeout=default_timeout, **kwargs)
        elements = response.json().get("elements", None)
        if elements is None:
            elements = response.json().get("element", NO_ELEMENTS_FOUND)

        if type(elements) is str:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format != 'JSON':  # return a simplified markdown representation
            logger.info(f"Found elements, output format: {output_format} and report_spec: {report_spec}")
            return self._generate_referenceable_output(elements, "", "Referenceable",
                                                       output_format, report_spec, **kwargs)
        return elements

    @dynamic_catch
    def get_semantic_assignees(
            self,
            term_guid: str,
            body: dict,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve the elements linked via a "SemanticAssignment" relationship to the requested glossary term.
        https://egeria-project.org/types/4/0440-Organizational-Controls/

        Parameters
        __________
        term_guid: str
            Element to retrieve information for.
        body: dict
            Details of the query.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class" : "SemanticAssignmentQueryProperties",
            "effectiveTime" : "{{$isoTimestamp}}",
            "asOfTime" : "{{$isoTimestamp}}",
            "forLineage" : false,
            "forDuplicateProcessing" : false,
            "metadataElementTypeName" : "GlossaryTerm",
            "limitResultsByStatus" : ["ACTIVE"],
            "sequencingProperty" : "???",
            "sequencingOrder" : "LAST_UPDATE_RECENT",
            "expression" : "????",
            "description" : "????",
            "status" : "VALIDATED",
            "returnSpecificConfidence" : true,
            "confidence" : 100,
            "createdBy" : "???",
            "steward" : "??",
            "source" : "???"

        }

        """

        response = run_sync(
            self._async_get_semantic_assignees(term_guid, body, output_format, report_spec, **kwargs
                                               )
        )
        return response

    @dynamic_catch
    async def _async_get_governed_elements(
            self,
            gov_def_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
        Retrieve the elements linked via a "governed-by" relationship to the requested governance definition. Async version.
        https://egeria-project.org/types/4/0440-Organizational-Controls/

        Parameters
        __________
        gov_def_guid: str
            Governance definition linked by governed-by relationship.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        url = (f"{self.classification_command_root}/elements/governed-by/{gov_def_guid}")

        response = await self._async_get_results_body_request(url, "Referenceable", self._generate_referenceable_output,
                                                              start_from=start_from, page_size=page_size,
                                                              output_format=output_format,
                                                              report_spec=report_spec, body=body, **kwargs)
        return response

    @dynamic_catch
    def get_governed_elements(
            self,
            gov_def_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
        Retrieve the elements linked via a "governed-by" relationship to the requested governance definition.
        https://egeria-project.org/types/4/0440-Organizational-Controls/

        Parameters
        __________
        gov_def_guid: str
            Governance definition linked by governed-by relationship.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        response = run_sync(
            self._async_get_governed_elements(gov_def_guid, start_from, page_size, output_format,
                                             report_spec, body, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_get_governed_by_definitions(
            self,
            element_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
        Retrieve the governance definitions linked via a "governed-by" relationship to the specified element. Async version.
        https://egeria-project.org/types/4/0440-Organizational-Controls/

        Parameters
        __________
        element_guid: str
            Element to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        url = (f"{self.classification_command_root}/elements/{element_guid}/governed-by")

        response = await self._async_get_results_body_request(url, "Referenceable", self._generate_referenceable_output,
                                                              start_from=start_from, page_size=page_size,
                                                              output_format=output_format,
                                                              report_spec=report_spec, body=body, **kwargs)
        return response

    @dynamic_catch
    def get_governed_by_definitions(
            self,
            element_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
        Retrieve the governance definitions linked via a "governed-by" relationship to the specified element.
        https://egeria-project.org/types/4/0440-Organizational-Controls/

        Parameters
        __________
        element_guid: str
            element to retrieve governed-by relationship for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        response = run_sync(
            self._async_get_governed_by_definitions(element_guid, start_from, page_size, output_format,
                                                   report_spec, body, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_get_source_elements(
            self,
            element_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
            Retrieve the elements linked via a SourceFrom relationship to the requested element.
            The elements returned were used to create the requested element.
            Typically only one element is returned.  Async version.

            https://egeria-project.org/types/0/0011-Managing-Referenceables/

        Parameters
        __________
        element_guid: str
            Element to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        url = (f"{self.classification_command_root}/elements/{element_guid}/source")

        response = await self._async_get_results_body_request(url, "Referenceable", self._generate_referenceable_output,
                                                              start_from=start_from, page_size=page_size,
                                                              output_format=output_format,
                                                              report_spec=report_spec, body=body, **kwargs)
        return response

    @dynamic_catch
    def get_source_elements(
            self,
            element_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
            Retrieve the elements linked via a SourceFrom relationship to the requested element.
            The elements returned were used to create the requested element.
            Typically only one element is returned.

            https://egeria-project.org/types/0/0011-Managing-Referenceables/

        Parameters
        __________
        element_guid: str
            Element to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        response = run_sync(
            self._async_get_source_elements(element_guid, start_from, page_size, output_format,
                                              report_spec, body, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_get_elements_sourced_from(
            self,
            element_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
            Retrieve the elements linked via the SourcedFrom relationship to the requested element. The elements
            returned were created using the requested element as a template.  Async version.

            https://egeria-project.org/types/0/0011-Managing-Referenceables/

        Parameters
        __________
        element_guid: str
            Element to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        url = (f"{self.classification_command_root}/elements/{element_guid}/sourced-from")

        response = await self._async_get_results_body_request(url, "Referenceable", self._generate_referenceable_output,
                                                              start_from=start_from, page_size=page_size,
                                                              output_format=output_format,
                                                              report_spec=report_spec, body=body, **kwargs)
        return response

    @dynamic_catch
    def get_elements_sourced_from(
            self,
            element_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
          Retrieve the elements linked via the SourcedFrom relationship to the requested element. The elements
            returned were created using the requested element as a template.

            https://egeria-project.org/types/0/0011-Managing-Referenceables/

        Parameters
        __________
        element_guid: str
            Element to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        response = run_sync(
            self._async_get_elements_sourced_from(element_guid, start_from, page_size, output_format,
                                                 report_spec, body, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_get_scopes(
            self,
            element_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
        Retrieve the scopes linked via the ScopedBy relationship to the requested element. Async version.
        Scopes: https://egeria-project.org/types/1/0120-Assignment-Scopes/

        Parameters
        __________
        element_guid: str
            Element to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        url = (f"{self.classification_command_root}/elements/{element_guid}/scoped-by")

        response = await self._async_get_results_body_request(url, "Referenceable", self._generate_referenceable_output,
                                                              start_from=start_from, page_size=page_size,
                                                              output_format=output_format,
                                                              report_spec=report_spec, body=body, **kwargs)
        return response

    @dynamic_catch
    def get_scopes(
            self,
            element_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
        Retrieve the scopes linked via the ScopedBy relationship to the requested element.
        Scopes: https://egeria-project.org/types/1/0120-Assignment-Scopes/

        Parameters
        __________
        element_guid: str
            Element to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        response = run_sync(
            self._async_get_scopes(element_guid, start_from, page_size, output_format, report_spec,
                                              body, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_get_scoped_elements(
            self,
            scope_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
            Retrieve the elements linked via the ScopedBy relationship to the scope. Async version.
            scopes: https://egeria-project.org/types/1/0120-Assignment-Scopes/

        Parameters
        __________
        scope_guid: str
             Scope to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        # Ground truth: Egeria-api-classification-explorer.http's
        # "Retrieve the elements linked via the ScopedBy relationship to the
        # scope" worked example - no "glossaries/" segment (a stray leftover
        # that 404'd every call regardless of arguments; not glossary-specific
        # despite the erroneous path, ScopedBy works on any Referenceable).
        url = (f"{self.classification_command_root}/elements/scoped-by/{scope_guid}")

        response = await self._async_get_results_body_request(url, "Referenceable", self._generate_referenceable_output,
                                                              start_from=start_from, page_size=page_size,
                                                              output_format=output_format,
                                                              report_spec=report_spec, body=body, **kwargs)
        return response

    @dynamic_catch
    def get_scoped_elements(
            self,
            scope_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
             Retrieve the elements linked via the ScopedBy relationship to the scope.
            scopes: https://egeria-project.org/types/1/0120-Assignment-Scopes/

        Parameters
        __________
        scope_guid: str
            Scope to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        response = run_sync(
            self._async_get_scoped_elements(scope_guid, start_from, page_size, output_format, report_spec, body, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_get_licensed_elements(
            self,
            license_type_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
            Retrieve the elements linked via a License relationship to the requested LicenseType. Async version.
            https://egeria-project.org/types/0/0030-Licenses/
        Parameters
        __________
        license_type_guid: str
            License type to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        url = (f"{self.classification_command_root}/elements/licenses/{license_type_guid}")

        response = await self._async_get_results_body_request(url, "Referenceable", self._generate_referenceable_output,
                                                              start_from=start_from, page_size=page_size,
                                                              output_format=output_format,
                                                              report_spec=report_spec, body=body, **kwargs)
        return response

    @dynamic_catch
    def get_licensed_elements(
            self,
            license_type_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
            Retrieve the elements linked via a License relationship to the requested LicenseType.
            https://egeria-project.org/types/0/0030-Licenses/

        Parameters
        __________
        license_type_guid: str
            License type to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        response = run_sync(
            self._async_get_licensed_elements(license_type_guid, start_from, page_size, output_format,
                                             report_spec, body, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_get_licenses(
            self,
            element_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
            Retrieve the license types linked via a License relationship to the requested element. Async version.
            https://egeria-project.org/types/0/0030-Licenses/

        Parameters
        __________
        element_guid: str
            Element to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        url = (f"{self.classification_command_root}/elements/{element_guid}/licenses")

        response = await self._async_get_results_body_request(url, "Referenceable", self._generate_referenceable_output,
                                                              start_from=start_from, page_size=page_size,
                                                              output_format=output_format,
                                                              report_spec=report_spec, body=body, **kwargs)
        return response

    @dynamic_catch
    def get_licenses(
            self,
            element_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
            Retrieve the license types linked via a License relationship to the requested element.
            https://egeria-project.org/types/0/0030-Licenses/

        Parameters
        __________
        element_guid: str
            Element to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        response = run_sync(
            self._async_get_licenses(element_guid, start_from, page_size, output_format,
                                    report_spec, body, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_get_certified_elements(
            self,
            certification_type_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
            Retrieve the elements linked via a Certification relationship to the requested CertificationType. Async version.
            https://egeria-project.org/types/0/0035-Certifications/

        Parameters
        __________
        certification_type_guid: str
            Certification type to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        url = (f"{self.classification_command_root}/elements/certifications/{certification_type_guid}")

        response = await self._async_get_results_body_request(url, "Referenceable", self._generate_referenceable_output,
                                                              start_from=start_from, page_size=page_size,
                                                              output_format=output_format,
                                                              report_spec=report_spec, body=body, **kwargs)
        return response

    @dynamic_catch
    def get_certified_elements(
            self,
            certification_type_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
            Retrieve the elements linked via a Certification relationship to the requested CertificationType.
            https://egeria-project.org/types/0/0035-Certifications/

        Parameters
        __________
        certification_type_guid: str
            Certification type to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        response = run_sync(
            self._async_get_certified_elements(certification_type_guid, start_from, page_size, output_format,
                                              report_spec, body, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_get_certifications(
            self,
            element_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
            Retrieve the certification types linked via a Certification relationship to the requested element.
            Async version.
            https://egeria-project.org/types/0/0035-Certifications/

        Parameters
        __________
        element_guid: str
            Element to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        url = (f"{self.classification_command_root}/elements/{element_guid}/certifications")

        response = await self._async_get_results_body_request(url, "Referenceable", self._generate_referenceable_output,
                                                              start_from=start_from, page_size=page_size,
                                                              output_format=output_format,
                                                              report_spec=report_spec, body=body, **kwargs)
        return response

    @dynamic_catch
    def get_certifications(
            self,
            element_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
            Retrieve the certification types linked via a Certification relationship to the requested element.
            https://egeria-project.org/types/0/0035-Certifications/

        Parameters
        __________
        element_guid: str
            Element to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "GlossaryTerm",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        response = run_sync(
            self._async_get_certifications(element_guid, start_from, page_size, output_format,
                                          report_spec, body, **kwargs)
        )
        return response

    #
    #
    #
    async def _async_get_elements(
            self,
            metadata_element_type: str="Referenceable",
            start_from: int = 0,
            page_size: int = 10,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve elements of the requested type name. If no type name is specified, then any type of element may
        be returned.

        https://egeria-project.org/types/

        Parameters
        ----------
        metadata_element_type: str
            - type of metadata element to retrieve.
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str, default = None
            - Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody, optional
            - full request specification - if provided, overrides other parameters.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException
        """

        url = f"{self.classification_command_root}/elements/by-type"
        return await self._async_get_results_body_request(
            url,
            metadata_element_type,
            self._generate_referenceable_output,
            start_from=start_from,
            page_size=page_size,
            output_format=output_format,
            report_spec=report_spec,
            body=body,
            **kwargs
        )


    def get_elements(
            self,
            metadata_element_type: str = "Referenceable",
            start_from: int = 0,
            page_size: int = 10,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve elements of the requested type name. If no type name is specified, then any type of element may
        be returned.

        https://egeria-project.org/types/

        Parameters
        ----------
        metadata_element_type: str
            - type of metadata element to retrieve.
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str, default = None
            - Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody, optional
            - full request specification - if provided, overrides other parameters.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException
        """

        response = run_sync(
            self._async_get_elements(
                metadata_element_type,
                start_from,
                page_size,
                output_format,
                report_spec,
                body,
                **kwargs
            )
        )

        return response

    @deprecated_names(metadata_element_name="metadata_element_type")
    async def _async_get_elements_by_property_value(
            self,
            property_value: str = None,
            property_names: Optional[list[str]] = None,
            metadata_element_type: Optional[str] = None,
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = False,
            anchor_domain: Optional[str] = None,
            anchor_scope_guid: Optional[str] = None,
            metadata_element_subtypes: Optional[list[str]] = None,
            skip_relationships: Optional[list[str]] = None,
            include_only_relationships: Optional[list[str]] = None,
            skip_classified_elements: Optional[list[str]] = None,
            include_only_classified_elements: Optional[list[str]] = None,
            graph_query_depth: int = 3,
            governance_zone_filter: Optional[list[str]] = None,
            as_of_time: Optional[str] = None,
            effective_time: Optional[str] = None,
            relationship_page_size: int = 0,
            limit_results_by_status: Optional[list[str]] = None,
            sequencing_order: Optional[str] = None,
            sequencing_property: Optional[str] = None,
            output_format: str = "JSON",
            report_spec: str | dict = None,
            start_from: int = 0,
            page_size: int = 0,
            body: Optional[dict | FindPropertyNamesRequestBody | SearchStringRequestBody] = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve elements by a value found in one of the properties specified.  The value must match exactly.
        An open metadata type name may be supplied to restrict the results. Async version.

        https://egeria-project.org/types/

        Parameters
        ----------
        property_value: str
            - property value to be searched.
        property_names: list[str]
            - property names to search in.
        metadata_element_type : str, default = None
            - open metadata type to be used to restrict the search
        starts_with : bool, default = True
            - Whether to match only at the start.
        ends_with : bool, default = False
            - Whether to match only at the end.
        ignore_case : bool, default = False
            - Whether to ignore case in matching.
        anchor_domain: str, default = None
            - The anchor domain to restrict the search.
        metadata_element_subtypes: list[str], default = None
            - The subtypes of metadata elements to restrict the search.
        skip_relationships: list[str], default = None
            - The relationship types to skip.
        include_only_relationships: list[str], default = None
            - The relationship types to include.
        skip_classified_elements: list[str], default = None
            - The classification types to skip.
        include_only_classified_elements: list[str], default = None
            - The classification types to include.
        graph_query_depth: int, default = 3
            - The graph query depth.
        governance_zone_filter: list[str], default = None
            - The governance zones to filter by.
        as_of_time: str, default = None
           - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        relationship_page_size: int, default = 0
            - The relationship page size.
        limit_results_by_status: list[str], default = None
            - Limit results by status.
        sequencing_order: str, default = None
            - The sequencing order to use.
        sequencing_property: str, default = None
            - The sequencing property to use.
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str, default = None
            - Output format set to use. If None, the default output format set is used.
        body: dict | FindPropertyNamesRequestBody | SearchStringRequestBody, default = None
            - Body of the request. If None, the default body is used.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        [dict] | str
            Returns a string if "No elements found" and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Args:
            report_spec ():
        """
        if property_value in [""] or property_value is None:
            context: dict = {}
            context['method'] = "_async_get_elements_by_property_value"
            context['reason'] = "Invalid property value"
            raise PyegeriaInvalidParameterException(context=context)


        url = f"{self.classification_command_root}/elements/by-exact-property-value"

        return await self._async_find_request(url, "Referenceable", self._generate_referenceable_output, property_value,
                                              starts_with=starts_with, ends_with=ends_with, ignore_case=ignore_case,
                                              anchor_domain=anchor_domain, 
                                              anchor_scope_guid=anchor_scope_guid,
                                              metadata_element_subtypes=metadata_element_subtypes,
                                              skip_relationships=skip_relationships,
                                              include_only_relationships=include_only_relationships,
                                              skip_classified_elements=skip_classified_elements,
                                              include_only_classified_elements=include_only_classified_elements,
                                              graph_query_depth=graph_query_depth,
                                              governance_zone_filter=governance_zone_filter, as_of_time=as_of_time,
                                              effective_time=effective_time,
                                              relationship_page_size=relationship_page_size,
                                              limit_results_by_status=limit_results_by_status,
                                              sequencing_order=sequencing_order,
                                              sequencing_property=sequencing_property, output_format=output_format,
                                              report_spec=report_spec, start_from=start_from, page_size=page_size,
                                              property_names=property_names, body=body, **{"metadata_element_type": metadata_element_type, **kwargs})

    def get_elements_by_property_value(
            self,
            property_value: str = None,
            property_names: Optional[list[str]] = None,
            metadata_element_type: Optional[str] = None,
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = False,
            anchor_domain: Optional[str] = None,
            anchor_scope_guid: Optional[str] = None,
            metadata_element_subtypes: Optional[list[str]] = None,
            skip_relationships: Optional[list[str]] = None,
            include_only_relationships: Optional[list[str]] = None,
            skip_classified_elements: Optional[list[str]] = None,
            include_only_classified_elements: Optional[list[str]] = None,
            graph_query_depth: int = 3,
            governance_zone_filter: Optional[list[str]] = None,
            as_of_time: Optional[str] = None,
            effective_time: Optional[str] = None,
            relationship_page_size: int = 0,
            limit_results_by_status: Optional[list[str]] = None,
            sequencing_order: Optional[str] = None,
            sequencing_property: Optional[str] = None,
            output_format: str = "JSON",
            report_spec: str | dict = None,
            start_from: int = 0,
            page_size: int = 0,
            body: Optional[dict | FindPropertyNamesRequestBody | SearchStringRequestBody] = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve elements by a value found in one of the properties specified.  The value must match exactly.
        An open metadata type name may be supplied to restrict the results.

        https://egeria-project.org/types/

        Parameters
        ----------
        property_value: str
            - property value to be searched.
        property_names: list[str]
            - property names to search in.
        metadata_element_type : str, default = None
            - open metadata type to be used to restrict the search
        starts_with : bool, default = True
            - Whether to match only at the start.
        ends_with : bool, default = False
            - Whether to match only at the end.
        ignore_case : bool, default = False
            - Whether to ignore case in matching.
        anchor_domain: str, default = None
            - The anchor domain to restrict the search.
        metadata_element_subtypes: list[str], default = None
            - The subtypes of metadata elements to restrict the search.
        skip_relationships: list[str], default = None
            - The relationship types to skip.
        include_only_relationships: list[str], default = None
            - The relationship types to include.
        skip_classified_elements: list[str], default = None
            - The classification types to skip.
        include_only_classified_elements: list[str], default = None
            - The classification types to include.
        graph_query_depth: int, default = 3
            - The graph query depth.
        governance_zone_filter: list[str], default = None
            - The governance zones to filter by.
        as_of_time: str, default = None
           - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        relationship_page_size: int, default = 0
            - The relationship page size.
        limit_results_by_status: list[str], default = None
            - Limit results by status.
        sequencing_order: str, default = None
            - The sequencing order to use.
        sequencing_property: str, default = None
            - The sequencing property to use.
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str, default = None
            - Output format set to use. If None, the default output format set is used.
        body: dict | FindPropertyNamesRequestBody | SearchStringRequestBody, default = None
            - Body of the request. If None, the default body is used.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException.
        """

        response = run_sync(
            self._async_get_elements_by_property_value(
                property_value,
                property_names,
                metadata_element_type,
                starts_with,
                ends_with,
                ignore_case,
                anchor_domain,
                anchor_scope_guid,
                metadata_element_subtypes,
                skip_relationships,
                include_only_relationships,
                skip_classified_elements,
                include_only_classified_elements,
                graph_query_depth,
                governance_zone_filter,
                as_of_time,
                effective_time,
                relationship_page_size,
                limit_results_by_status,
                sequencing_order,
                sequencing_property,
                output_format,
                report_spec,
                start_from,
                page_size,
                body,
                **kwargs
            )
        )
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    async def _async_find_elements_by_property_value(
        self,
        property_value: str,
        property_names: list[str],
        metadata_element_type: Optional[str] = None,
        starts_with: bool = True,
        ends_with: bool = False,
        ignore_case: bool = False,
        anchor_domain: Optional[str] = None,
        metadata_element_subtypes: Optional[list[str]] = None,
        skip_relationships: Optional[list[str]] = None,
        include_only_relationships: Optional[list[str]] = None,
        skip_classified_elements: Optional[list[str]] = None,
        include_only_classified_elements: Optional[list[str]] = None,
        graph_query_depth: int = 3,
        governance_zone_filter: Optional[list[str]] = None,
        as_of_time: Optional[str] = None,
        relationship_page_size: int = 0,
        limit_results_by_status: Optional[list[str]] = None,
        sequencing_order: Optional[str] = None,
        sequencing_property: Optional[str] = None,
        output_format: str = "JSON",
        report_spec: dict | str = None,
        start_from: int = 0,
        page_size: int = 0,
        timeout: int = default_timeout,
        body: Optional[dict | FindPropertyNamesRequestBody] = None,
        deployed_implementation_type: Optional[str] = None,
        default_deployed_implementation_type: Optional[str] = None,
        qualified_name_prefix: Optional[str] = None,
        **kwargs,
    ) -> list | str:
        """
        Retrieve elements by a value found in one of the properties specified. The value must only be contained in the
        properties rather than needing to be an exact match. An open metadata type name may be supplied to restrict the
        results. Async version.

        https://egeria-project.org/types/

        Parameters
        ----------
        property_value: str
            - property value to be searched. '*' (or empty) with a metadata_element_type returns every element of that type (via get_elements); '*' without a type is refused.
        deployed_implementation_type: str, optional
            - list only elements of exactly this technology within metadata_element_type: Egeria ANDs deployedImplementationType EQUALS this value (ignoring case) with (for a search string other than '*') property_names matching it, in one complex query, so paging stays exact. "*" means any technology (no technology condition).
        default_deployed_implementation_type: str, optional
            - the technology used when deployed_implementation_type is not given (report specs pin it; a caller's deployed_implementation_type overrides it).
        qualified_name_prefix: str, optional
            - only elements whose qualifiedName starts with this (Egeria ANDs it with the search string in one complex query), for a kind of element that has no deployedImplementationType, e.g. a Unity Catalog catalog ("Unity Catalog Catalog::"). The caller's search string still applies; '*' means every element with the prefix (PY-56).
        property_names: list[str]
            - property names to search in.
        metadata_element_type : str, default = None
            - open metadata type to be used to restrict the search
        starts_with : bool, default = True
            - Whether to match only at the start.
        ends_with : bool, default = False
            - Whether to match only at the end.
        ignore_case : bool, default = False
            - Whether to ignore case in matching.
        anchor_domain: str, default = None
            - The anchor domain to restrict the search.
        metadata_element_subtypes: list[str], default = None
            - The subtypes of metadata elements to restrict the search.
        skip_relationships: list[str], default = None
            - Relationships to skip.
        include_only_relationships: list[str], default = None
            - Relationships to include.
        skip_classified_elements: list[str], default = None
            - Classified elements to skip.
        include_only_classified_elements: list[str], default = None
            - Classified elements to include.
        graph_query_depth: int, default = 3
            - The depth of the graph query.
        governance_zone_filter: list[str], default = None
            - Governance zones to filter by.
        as_of_time: str, default = None
            - The time to retrieve metadata for.
        effective_time: str, default = None
            - The effective time for the metadata.
        relationship_page_size: int, default = 0
            - Page size for relationships.
        limit_results_by_status: list[str], default = None
            - Limit results by status.
        sequencing_order: str, default = None
            - Sequencing order.
        sequencing_property: str, default = None
            - Sequencing property.
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        timeout: int, default = default_timeout
            - http request timeout for this request
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str = None
            - Output format set to use. If None, the default output format set is used.
        body: Optional[dict | FindPropertyNamesRequestBody] = None
            - Full request body - supercedes other parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----

        Sample body:
        {
            "class": "FindPropertyNamesRequestBody",
            "metadataElementTypeName": metadata_element_type,
            "propertyValue": property_value,
            "propertyNames": property_names,
            "effectiveTime": effective_time,
            "startFrom": start_from,
            "pageSize": page_size,
            "forLineage": None,
            "forDuplicateProcessing": None
        }
        """
        # if body is None:
        #     body = {
        #         "class": "FindPropertyNamesProperties",
        #         "metadataElementTypeName": metadata_element_type_name,
        #         "propertyValue": property_value,
        #         "propertyNames": property_names,
        #         "startFrom": start_from,
        #         "pageSize": page_size,
        #         "forLineage": None,
        #         "forDuplicateProcessing": None,
        #         "effectiveTime": effective_time,
        #     }

        star = property_value in (None, "", "*")
        # The technology: the caller's deployed_implementation_type if given, else the report spec's
        # default; "*" means any technology (no technology condition).
        technology = deployed_implementation_type or default_deployed_implementation_type
        if technology == "*":
            technology = None
        if (technology or qualified_name_prefix) and body is None:
            # One technology within a shared supertype (e.g. "PostgreSQL Server" among the
            # SoftwareServers). Both conditions are ANDed by Egeria in one complex query, so paging is
            # exact and no other technology can appear: deployedImplementationType EQUALS the
            # technology, AND (for a search string) one of property_names matches it.
            # exact, ignoring case: "postgresql server" finds the PostgreSQL Server
            conditions = ([_string_condition("deployedImplementationType", "CASE_INSENSITIVE_EQ", technology)]
                          if technology else [])
            if qualified_name_prefix:
                conditions.append(_string_condition("qualifiedName", "STARTS_WITH", qualified_name_prefix))
            if not star:
                operator = _match_operator(starts_with, ends_with, ignore_case)
                conditions.append({"nestedConditions": {
                    "class": "SearchProperties", "matchCriteria": "ANY",
                    "conditions": [_string_condition(name, operator, property_value)
                                   for name in (property_names or ["displayName", "qualifiedName"])]}})
            filters = {
                "anchor_domain": anchor_domain, "metadata_element_subtypes": metadata_element_subtypes,
                "skip_relationships": skip_relationships,
                "include_only_relationships": include_only_relationships,
                "skip_classified_elements": skip_classified_elements,
                "include_only_classified_elements": include_only_classified_elements,
                "governance_zone_filter": governance_zone_filter, "as_of_time": as_of_time,
                "limit_results_by_status": limit_results_by_status, "sequencing_order": sequencing_order,
                "sequencing_property": sequencing_property,
            }
            return await self._async_find_root_elements(
                metadata_element_type=metadata_element_type,
                start_from=start_from,
                page_size=min(page_size or STAR_PAGE_MAX, STAR_PAGE_MAX) if star else page_size,
                graph_query_depth=graph_query_depth, output_format=output_format, report_spec=report_spec,
                timeout=timeout, **{k: v for k, v in filters.items() if v is not None},
                # the technology conditions win over any search_properties a caller passed
                **{**kwargs, "search_properties": {"class": "SearchProperties", "matchCriteria": "ALL",
                                                   "conditions": conditions}})

        if star and body is None:
            # Egeria's property-value search refuses a null value (OPEN-METADATA-400-002), and pyegeria
            # sends '*' as null. '*' with a type therefore means "every element of that type"; without
            # a type there is nothing to ask for.
            if not metadata_element_type or metadata_element_type in _ROOT_TYPES:
                # A root type is no narrower than no type: listing every element of the repository
                # ran the quickstart platform out of heap (2026-11-09), so it is refused like '*'.
                raise SearchRefused("find_elements_by_property_value: give a search string or a narrower type "
                                 "('*' with no metadata_element_type, or with "
                                 f"{'/'.join(sorted(_ROOT_TYPES))}, would list every element)")
            # Never fetch a whole type in one call: one page of at most STAR_PAGE_MAX, paged by start_from.
            page_size = min(page_size or STAR_PAGE_MAX, STAR_PAGE_MAX)
            list_filters = {
                "anchor_domain": anchor_domain, "metadata_element_subtypes": metadata_element_subtypes,
                "skip_relationships": skip_relationships,
                "include_only_relationships": include_only_relationships,
                "skip_classified_elements": skip_classified_elements,
                "include_only_classified_elements": include_only_classified_elements,
                "governance_zone_filter": governance_zone_filter, "as_of_time": as_of_time,
                "limit_results_by_status": limit_results_by_status, "sequencing_order": sequencing_order,
                "sequencing_property": sequencing_property, "graph_query_depth": graph_query_depth,
            }
            return await self._async_get_elements(
                metadata_element_type=metadata_element_type, start_from=start_from, page_size=page_size,
                output_format=output_format, report_spec=report_spec,
                **{k: v for k, v in list_filters.items() if v is not None}, **kwargs)

        url = f"{self.classification_command_root}/elements/by-property-value-search"

        params = {
            'starts_with': starts_with,
            'ends_with': ends_with,
            'ignore_case': ignore_case,
            'anchor_domain': anchor_domain,
            'metadata_element_type': metadata_element_type,
            'metadata_element_subtypes': metadata_element_subtypes,
            'skip_relationships': skip_relationships,
            'include_only_relationships': include_only_relationships,
            'skip_classified_elements': skip_classified_elements,
            'include_only_classified_elements': include_only_classified_elements,
            'graph_query_depth': graph_query_depth,
            'governance_zone_filter': governance_zone_filter,
            'as_of_time': as_of_time,
            'relationship_page_size': relationship_page_size,
            'limit_results_by_status': limit_results_by_status,
            'sequencing_order': sequencing_order,
            'sequencing_property': sequencing_property,
            'output_format': output_format,
            'report_spec': report_spec,
            'start_from': start_from,
            'page_size': page_size,
            'property_names': property_names,
            'body': body
        }
        params.update(kwargs)
        params = {k: v for k, v in params.items() if v is not None}
        return await self._async_find_request(url, _type=metadata_element_type,
                                              _gen_output=self._generate_referenceable_output,
                                              search_string=property_value, **params)

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    def find_elements_by_property_value(
        self,
        property_value: str,
        property_names: list[str],
        metadata_element_type: Optional[str] = None,
        starts_with: bool = True,
        ends_with: bool = False,
        ignore_case: bool = False,
        anchor_domain: Optional[str] = None,
        metadata_element_subtypes: Optional[list[str]] = None,
        skip_relationships: Optional[list[str]] = None,
        include_only_relationships: Optional[list[str]] = None,
        skip_classified_elements: Optional[list[str]] = None,
        include_only_classified_elements: Optional[list[str]] = None,
        graph_query_depth: int = 3,
        governance_zone_filter: Optional[list[str]] = None,
        as_of_time: Optional[str] = None,
        relationship_page_size: int = 0,
        limit_results_by_status: Optional[list[str]] = None,
        sequencing_order: Optional[str] = None,
        sequencing_property: Optional[str] = None,
        output_format: str = "JSON",
        report_spec: dict | str = None,
        start_from: int = 0,
        page_size: int = 0,
        timeout: int = default_timeout,
        body: Optional[dict | FindPropertyNamesRequestBody] = None,
        deployed_implementation_type: Optional[str] = None,
        default_deployed_implementation_type: Optional[str] = None,
        qualified_name_prefix: Optional[str] = None,
        **kwargs,
    ) -> list | str:
        """
        Retrieve elements by a value found in one of the properties specified. The value must only be contained in the
        properties rather than needing to be an exact match. An open metadata type name may be supplied to restrict the
        results.

        https://egeria-project.org/types/

        Parameters
        ----------
        property_value: str
            - property value to be searched. '*' (or empty) with a metadata_element_type returns every element of that type (via get_elements); '*' without a type is refused.
        deployed_implementation_type: str, optional
            - list only elements of exactly this technology within metadata_element_type: Egeria ANDs deployedImplementationType EQUALS this value (ignoring case) with (for a search string other than '*') property_names matching it, in one complex query, so paging stays exact. "*" means any technology (no technology condition).
        default_deployed_implementation_type: str, optional
            - the technology used when deployed_implementation_type is not given (report specs pin it; a caller's deployed_implementation_type overrides it).
        property_names: list[str]
            - property names to search in.
        metadata_element_type : str, default = None
            - open metadata type to be used to restrict the search
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        timeout: int, default = default_timeout
            - http request timeout for this request
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str = None
            - Output format set to use. If None, the default output format set is used.
        body: Optional[dict | FindPropertyNamesRequestBody] = None
           - Full request body - supercedes other parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----

        Sample body:
        {
            "class": "FindPropertyNamesRequestBody",
            "metadataElementTypeName": metadata_element_type,
            "propertyValue": property_value,
            "propertyNames": property_names,
            "effectiveTime": effective_time,
            "startFrom": start_from,
            "pageSize": page_size,
            "forLineage": for_lineage,
            "forDuplicateProcessing": for_duplicate_processing
        }
        """

        response = run_sync(
            self._async_find_elements_by_property_value(
                property_value,
                property_names,
                metadata_element_type,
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
                timeout=timeout,
                body=body,
                deployed_implementation_type=deployed_implementation_type,
                default_deployed_implementation_type=default_deployed_implementation_type,
                qualified_name_prefix=qualified_name_prefix,
                **kwargs
            )
        )
        return response

    async def _async_get_element_by_guid(
            self,
            guid: str = None,
            element_type_name: Optional[str] = None,
            graph_query_depth: int = 3, output_format: str = "JSON",
            report_spec: dict | str = "Referenceable",
            body: Optional[dict | GetRequestBody] = None,
            **kwargs: Unpack[GetFilters],
    ) -> dict | str:
        """
        Retrieve element by its unique identifier.  Async version.

        https://egeria-project.org/types/

        Parameters
        ----------
        element_guid: str
            - unique identifier for the element
        element_type_name : str, default = None
            - type of element to be returned
        output_format: str, default = "JSON"
            - output format to be used
        report_spec: dict | str, default = "Referenceable"
            - output format set to be used
        body: dict | GetRequestBody, default = None
            - full request specification - if provided, overrides other parameters.

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        dict | str
            Returns a string if no elements found; otherwise a dict of the element.

        Raises
        ------
        PyegeriaException
        """
        if guid is None and "element_guid" in kwargs:
            guid = kwargs.pop("element_guid")

        element_type_name = element_type_name if element_type_name else "Referenceable"
        url = (f"{self.classification_command_root}/elements/{guid}")

        params = {
            'graph_query_depth': graph_query_depth,
            'output_format': output_format,
            'report_spec': report_spec,
            'body': body
        }
        params.update(kwargs)
        params = {k: v for k, v in params.items() if v is not None}

        response = await self._async_get_guid_request(url, _type=element_type_name,
                                                      _gen_output=self._generate_referenceable_output,
                                                      **params)
        return response

    def get_element_by_guid(
            self,
            guid: str = None,
            element_type_name: Optional[str] = None,
            graph_query_depth: int = 3, output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | GetRequestBody] = None,
            **kwargs: Unpack[GetFilters],
    ) -> dict | str:
        """
        Retrieve element by its unique identifier.

        https://egeria-project.org/types/

        Parameters
        ----------
        element_guid: str
            - unique identifier for the element
        element_type_name : str, default = None
            - type of element to be returned
        output_format: str, default = "JSON"
            - output format to be used
        report_spec: dict | str, default = "Referenceable"
            - output format set to be used
        body: dict | GetRequestBody, default = None
            - full request specification - if provided, overrides other parameters.

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        dict | str
            Returns a string if no elements found; otherwise a dict of the element.

        Raises
        ------
        PyegeriaException
        """

        response = run_sync(
            self._async_get_element_by_guid(
                guid=guid,
                element_type_name=element_type_name,
                graph_query_depth=graph_query_depth,
                output_format=output_format,
                report_spec=report_spec,
                body=body,
                **kwargs,
            )
        )
        return response

    def get_actor_for_guid(self, guid: str, **kwargs: Unpack[GetFilters]) -> str:
        """Get the name of the actor from the supplied guid.

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).
        """
        details = self.get_element_by_guid(guid, element_type_name="UserIdentity", **kwargs)
        if type(details) is str:
            return details
        if details["elementHeader"]["type"]["typeName"] != "UserIdentity":
            return "GUID does not represent a UserIdentity"
        return details["properties"]["userId"]

    async def _async_get_element_by_unique_name(
            self,
            name: str,
            property_name: Optional[str] = None,
            output_format: str = "JSON",
            report_spec: dict | str = "Referenceable",
            body: dict = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve the metadata element using the suppl
        ied unique element name (typically the qualifiedName,
        but it is possible to specify a different property name in the request body as long as its unique.
        If more than one element returned, an exception is thrown. Async version.

        Parameters
        ----------
        name: str
            - element name to be searched.
        property_name: str, optional
            - optional name of property to search. If not specified, defaults to qualifiedName
        output_format: str, default = "JSON"
            - output format to be used
        report_spec: dict | str, default = "Referenceable"
            - output format set to be used
        body: dict, default = None
            - full request specification - if provided, overrides other parameters.
        Returns
        -------
        str
            Returns the guid of the element.

        Raises
        ------
        PyegeriaException
      """

        property_name = "qualifiedName" if property_name is None else property_name
        if body is None:
            body = {
                "class": "FindPropertyNameProperties",
                "propertyValue": name,
                "propertyName": property_name,
            }

        url = (f"{self.classification_command_root}/elements/by-unique-name")

        response: Response = await self._async_make_request(
            "POST", url, body_slimmer(body), **kwargs
        )
        elements = response.json().get("element", NO_ELEMENTS_FOUND)
        if type(elements) is str:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format != 'JSON':  # return a simplified markdown representation
            logger.info(f"Found element, output format: {output_format} and report_spec: {report_spec}")
            return self._generate_referenceable_output(elements, "GUID", "Referenceable", output_format, report_spec, **kwargs)
        return elements

    def get_element_by_unique_name(
            self,
            name: str,
            property_name: Optional[str] = None,
            output_format: str = "JSON",
            report_spec: dict | str = "Referenceable",
            body: dict = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve the metadata element using the supplied unique element name (typically the qualifiedName,
        but it is possible to specify a different property name in the request body as long as its unique.
        If more than one element returned, an exception is thrown.

        Parameters
        ----------
        name: str
            - element name to be searched.
        property_name: str, optional
            - optional name of property to search. If not specified, defaults to qualifiedName
        output_format: str, default = "JSON"
            - output format to be used
        report_spec: dict | str, default = "Referenceable"
            - output format set to be used
        body: dict, default = None
            - full request specification - if provided, overrides other parameters.

        Returns
        -------
        str
            Returns the guid of the element.

        Raises
        ------
        PyegeriaException
        """

        response = run_sync(
            self._async_get_element_by_unique_name(name, property_name, output_format, report_spec, body, **kwargs)
        )
        return response

    async def _async_get_element_guid_by_unique_name(
            self,
            name: str,
            property_name: Optional[str] = None,
            body: dict = None,
            **kwargs) -> list | str:
        """
        Retrieve the guid associated with the supplied unique element name.
        If more than one element returned, an exception is thrown. Async version.

        Parameters
        ----------
        name: str
            - element name to be searched.
        property_name: str, optional, default = "qualifiedName"
            - optional name of property to search. If not specified, defaults to qualifiedName
        body: dict, default = None
            - full request specification - if provided, overrides other parameters.

        Returns
        -------
        str
            Returns the guid of the element.

        Raises
        ------
        PyegeriaException
        """

        property_name = "qualifiedName" if property_name is None else property_name
        if body is None:
            body = {
                "class": "FindPropertyNameProperties",
                "propertyValue": name,
                "propertyName": property_name,
            }

        url = (f"{self.classification_command_root}/elements/guid-by-unique-name")

        response: Response = await self._async_make_request(
            "POST", url, body_slimmer(body), **kwargs
        )

        return response.json().get("guid", NO_ELEMENTS_FOUND)

    def get_element_guid_by_unique_name(
            self,
            name: str,
            property_name: Optional[str] = None,
            body: dict = None,
            **kwargs) -> list | str:
        """
        Retrieve the guid associated with the supplied unique element name.
        If more than one element returned, an exception is thrown.

        Parameters
        ----------
        name: str
            - element name to be searched.
        property_name: str, optional, default = "qualifiedName"
            - optional name of property to search. If not specified, defaults to qualifiedName
        body: dict, default = None

        Returns
        -------
        str
            Returns the guid of the element.

        Raises
        ------
        PyegeriaException
        """

        response = run_sync(
            self._async_get_element_guid_by_unique_name(
                name,
                property_name,
                body,
                **kwargs
            )
        )
        return response

    async def _async_get_guid_for_name(self, name: str, property_name: list[str] = ["qualifiedName", "displayName"],
                                       type_name: str = None, **kwargs: Unpack[SearchFilters]) -> str:
        """
        Retrieve the guid associated with the supplied element name.
        If more than one element returned, an exception is thrown. Async version.

        Parameters
        ----------
        name: str
            - element name to be searched.
        property_name: list[str], default = ["qualifiedName","displayName"]
            - optional name of property to search. If not specified, defaults to qualifiedName and displayName.
        type_name: str, default = "ValidMetadataValue"
            - metadata element type name to be used to restrict the search

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        str
            Returns the guid of the element.

        Raises
        ------
        PyegeriaException
        """

        elements = await self._async_get_elements_by_property_value(
            name, property_name, type_name,
            **{"starts_with": False, "ends_with": False, "ignore_case": True, **kwargs})

        if type(elements) is list:
            if len(elements) == 0:
                return NO_ELEMENTS_FOUND
            elif len(elements) > 1:
                raise PyegeriaException(context={"output": "Multiple elements found for supplied name!"})
            elif len(elements) == 1:
                return elements[0]["elementHeader"]["guid"]
        return elements

    def get_guid_for_name(
            self, name: str, property_name: list[str] = ["qualifiedName", "displayName"],
            type_name: str = None, **kwargs: Unpack[SearchFilters]
    ) -> str:
        """
        Retrieve the guid associated with the supplied element name.
        If more than one element returned, an exception is thrown.

        Parameters
        ----------
        name: str
            - element name to be searched.
        property_name: list[str], default = ["qualifiedName","displayName"]
            - optional name of property to search. If not specified, defaults to qualifiedName and displayName.
        type_name: str, default = "ValidMetadataValue"
            - metadata element type name to be used to restrict the search

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        str
            Returns the guid of the element.

        Raises
        ------
        PyegeriaExeception
        """

        response = run_sync(
            self._async_get_guid_for_name(name, property_name, type_name, **kwargs)
        )
        return response

    #
    # Elements by classification
    #
    async def _async_get_elements_by_classification(
            self,
            classification_name: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: str | dict = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
         Retrieve elements with the requested classification name. It is also possible to limit the results
        by specifying a type name for the elements that should be returned. If no type name is specified then
        any type of element may be returned. Async version.

        https://egeria-project.org/types/

        Parameters
        ----------
        classification_name: str
            - the classification name to retrieve elements for.
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str, default = None
            - Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody, optional
            - full request specification - if provided, overrides other parameters.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Args:
            output_format ():
            report_spec ():
        """

        url = f"{self.classification_command_root}/elements/by-classification/{classification_name}"

        return await self._async_get_results_body_request(
            url,
            "Referenceable",
            self._generate_referenceable_output,
            start_from=start_from,
            page_size=page_size,
            output_format=output_format,
            report_spec=report_spec,
            body=body,
            **kwargs
        )

    def get_elements_by_classification(
            self,
            classification_name: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
        Retrieve elements with the requested classification name. It is also possible to limit the results
        by specifying a type name for the elements that should be returned. If no type name is specified then
        any type of element may be returned.

        https://egeria-project.org/types/

        Parameters
        ----------
        classification_name: str
            - the classification name to retrieve elements for.
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size: int, default = 0
            - maximum number of elements to return.
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str, default = None
            - Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody, optional
            - full request specification - if provided, overrides other parameters.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException
        """

        response = run_sync(
            self._async_get_elements_by_classification(
                classification_name,
                start_from,
                page_size,
                output_format,
                report_spec,
                body,
                **kwargs
            )
        )
        return response


    @deprecated_names(metadata_element_type_name="metadata_element_type")
    async def _async_get_elements_by_classification_with_property_value(
            self,
            classification_name: str,
            property_value: str,
            property_names: Optional[list[str]] = None,
            metadata_element_type: Optional[str] = None,
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = False,
            anchor_domain: Optional[str] = None,
            metadata_element_subtypes: Optional[list[str]] = None,
            skip_relationships: Optional[list[str]] = None,
            include_only_relationships: Optional[list[str]] = None,
            skip_classified_elements: Optional[list[str]] = None,
            include_only_classified_elements: Optional[list[str]] = None,
            graph_query_depth: int = 3,
            governance_zone_filter: Optional[list[str]] = None,
            as_of_time: Optional[str] = None,
            effective_time: Optional[str] = None,
            relationship_page_size: int = 0,
            limit_results_by_status: Optional[list[str]] = None,
            sequencing_order: Optional[str] = None,
            sequencing_property: Optional[str] = None,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            start_from: int = 0,
            page_size: int = 0,
            body: Optional[dict | FindPropertyNamesRequestBody | SearchStringRequestBody] = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve elements with the requested classification name and with the requested a value found in one of the
        classification's properties specified.  The value must match exactly. An open metadata type name may be supplied
        to restrict the types of elements returned. Async version.

         https://egeria-project.org/types/

         Parameters
         ----------
         classification_name: str
             - the classification name to retrieve elements for.
         property_value: str
             - property value to be searched.
         property_names: list[str]
             - property names to search in.
         metadata_element_type : str, default = None
             - open metadata type to be used to restrict the search
         starts_with : bool, default = True
             - Whether to match only at the start.
         ends_with : bool, default = False
             - Whether to match only at the end.
         ignore_case : bool, default = False
             - Whether to ignore case in matching.
         anchor_domain: str, default = None
             - The anchor domain to restrict the search.
         metadata_element_subtypes: list[str], default = None
             - The subtypes of metadata elements to restrict the search.
         skip_relationships: list[str], default = None
             - The relationship types to skip.
         include_only_relationships: list[str], default = None
             - The relationship types to include.
         skip_classified_elements: list[str], default = None
             - The classification types to skip.
         include_only_classified_elements: list[str], default = None
             - The classification types to include.
         graph_query_depth: int, default = 3
             - The graph query depth.
         governance_zone_filter: list[str], default = None
             - The governance zones to filter by.
         as_of_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
         effective_time: str, default = None
             - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
         relationship_page_size: int, default = 0
             - The relationship page size.
         limit_results_by_status: list[str], default = None
             - Limit results by status.
         sequencing_order: str, default = None
             - The sequencing order to use.
         sequencing_property: str, default = None
             - The sequencing property to use.
         start_from: int, default = 0
             - index of the list to start from (0 for start).
         page_size
             - maximum number of elements to return.
         output_format: str, default = "JSON"
             - Type of output to return.
         report_spec: dict | str, default = None
             - Output format set to use. If None, the default output format set is used.
         body: dict | FindPropertyNamesRequestBody | SearchStringRequestBody, optional
             - full request specification - if provided, overrides other parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

         Returns
         -------
         [dict] | str
             Returns a string if no elements found and a list of dict of elements with the results.

         Raises
         ------
         PyegeriaInvalidParameterException
             one of the parameters is null or invalid or
         PyegeriaAPIException
             There is a problem adding the element properties to the metadata repository or
         PyegeriaUnauthorizedException
             the requesting user is not authorized to issue this request.

        Args:
            output_format ():
            report_spec ():
        """

        url = (
            f"{self.classification_command_root}/elements/by-classification/{classification_name}/"
            f"with-exact-property-value"
        )
        return await self._async_find_request(url, "Referenceable", self._generate_referenceable_output, property_value,
                                              starts_with=starts_with, ends_with=ends_with, ignore_case=ignore_case,
                                              anchor_domain=anchor_domain,
                                              metadata_element_subtypes=metadata_element_subtypes,
                                              skip_relationships=skip_relationships,
                                              include_only_relationships=include_only_relationships,
                                              skip_classified_elements=skip_classified_elements,
                                              include_only_classified_elements=include_only_classified_elements,
                                              graph_query_depth=graph_query_depth,
                                              governance_zone_filter=governance_zone_filter, as_of_time=as_of_time,
                                              effective_time=effective_time,
                                              relationship_page_size=relationship_page_size,
                                              limit_results_by_status=limit_results_by_status,
                                              sequencing_order=sequencing_order,
                                              sequencing_property=sequencing_property, output_format=output_format,
                                              report_spec=report_spec, start_from=start_from, page_size=page_size,
                                              property_names=property_names, body=body, **{"metadata_element_type": metadata_element_type, **kwargs})

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    def get_elements_by_classification_with_property_value(
            self,
            classification_name: str,
            property_value: str,
            property_names: Optional[list[str]] = None,
            metadata_element_type: Optional[str] = None,
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = False,
            anchor_domain: Optional[str] = None,
            metadata_element_subtypes: Optional[list[str]] = None,
            skip_relationships: Optional[list[str]] = None,
            include_only_relationships: Optional[list[str]] = None,
            skip_classified_elements: Optional[list[str]] = None,
            include_only_classified_elements: Optional[list[str]] = None,
            graph_query_depth: int = 3,
            governance_zone_filter: Optional[list[str]] = None,
            as_of_time: Optional[str] = None,
            effective_time: Optional[str] = None,
            relationship_page_size: int = 0,
            limit_results_by_status: Optional[list[str]] = None,
            sequencing_order: Optional[str] = None,
            sequencing_property: Optional[str] = None,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            start_from: int = 0,
            page_size: int = 0,
            body: Optional[dict | FindPropertyNamesRequestBody | SearchStringRequestBody] = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve elements by a value found in one of the properties specified.  The value must match exactly.
        An open metadata type name may be supplied to restrict the results.

        https://egeria-project.org/types/

        Parameters
        ----------
        classification_name: str
            - the classification name to retrieve elements for.
        property_value: str
            - property value to be searched.
        property_names: list[str]
            - property names to search in.
        metadata_element_type : str, default = None
            - open metadata type to be used to restrict the search
        starts_with : bool, default = True
            - Whether to match only at the start.
        ends_with : bool, default = False
            - Whether to match only at the end.
        ignore_case : bool, default = False
            - Whether to ignore case in matching.
        anchor_domain: str, default = None
            - The anchor domain to restrict the search.
        metadata_element_subtypes: list[str], default = None
            - The subtypes of metadata elements to restrict the search.
        skip_relationships: list[str], default = None
            - The relationship types to skip.
        include_only_relationships: list[str], default = None
            - The relationship types to include.
        skip_classified_elements: list[str], default = None
            - The classification types to skip.
        include_only_classified_elements: list[str], default = None
            - The classification types to include.
        graph_query_depth: int, default = 3
            - The graph query depth.
        governance_zone_filter: list[str], default = None
            - The governance zones to filter by.
        as_of_time: str, default = None
           - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        relationship_page_size: int, default = 0
            - The relationship page size.
        limit_results_by_status: list[str], default = None
            - Limit results by status.
        sequencing_order: str, default = None
            - The sequencing order to use.
        sequencing_property: str, default = None
            - The sequencing property to use.
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size: int, default = 0
            - maximum number of elements to return.
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str, default = None
            - Output format set to use. If None, the default output format set is used.
        body: dict | FindPropertyNamesRequestBody | SearchStringRequestBody, optional
            - full request specification - if provided, overrides other parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException
        """

        response = run_sync(
            self._async_get_elements_by_classification_with_property_value(
                classification_name,
                property_value,
                property_names,
                metadata_element_type,
                starts_with,
                ends_with,
                ignore_case,
                anchor_domain,
                metadata_element_subtypes,
                skip_relationships,
                include_only_relationships,
                skip_classified_elements,
                include_only_classified_elements,
                graph_query_depth,
                governance_zone_filter,
                as_of_time,
                effective_time,
                relationship_page_size,
                limit_results_by_status,
                sequencing_order,
                sequencing_property,
                output_format,
                report_spec,
                start_from,
                page_size,
                body,
                **kwargs
            )
        )
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    async def _async_find_elements_by_classification_with_property_value(
        self,
        classification_name: str,
        property_value: str,
        property_names: list[str],
        metadata_element_type: Optional[str] = None,
        starts_with: bool = True,
        ends_with: bool = False,
        ignore_case: bool = False,
        anchor_domain: Optional[str] = None,
        metadata_element_subtypes: Optional[list[str]] = None,
        skip_relationships: Optional[list[str]] = None,
        include_only_relationships: Optional[list[str]] = None,
        skip_classified_elements: Optional[list[str]] = None,
        include_only_classified_elements: Optional[list[str]] = None,
        graph_query_depth: int = 3,
        governance_zone_filter: Optional[list[str]] = None,
        as_of_time: Optional[str] = None,
        relationship_page_size: int = 0,
        limit_results_by_status: Optional[list[str]] = None,
        sequencing_order: Optional[str] = None,
        sequencing_property: Optional[str] = None,
        output_format: str = "JSON",
        report_spec: dict | str = None,
        start_from: int = 0,
        page_size: int = 0,
        timeout: int = default_timeout,
        body: Optional[dict | SearchStringRequestBody] = None,
        **kwargs,
    ) -> list | str:
        """
        Retrieve elements with the requested classification name and with the requested value found in
        one of the classification's properties specified.  The value must only be contained in the
        properties rather than needing to be an exact match.
        An open metadata type name may be supplied to restrict the results.
        Async version.

        https://egeria-project.org/types/

        Parameters
        ----------
        classification_name: str
            - the classification name to retrieve elements for.
        property_value: str
            - property value to be searched.
        property_names: list[str]
            - property names to search in.
        metadata_element_type : str, default = None
            - open metadata type to be used to restrict the search
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size: int, default = 0
            - maximum number of elements to return.
        timeout: int, default = default_timeout
            - http request timeout for this request
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str = None
            - Output format set to use. If None, the default output format set is used.
        body: Optional[dict | SearchStringRequestBody] = None
            - Full request body - supercedes other parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException
        """
        if property_value == "*":
            property_value = None

        # if body is None:
        #     body = {
        #         "class": "FindPropertyNamesProperties",
        #         "metadataElementTypeName": metadata_element_type_name,
        #         "propertyValue": property_value,
        #         "propertyNames": property_names,
        #         "effectiveTime": effective_time,
        #         "forLineage": None,
        #         "forDuplicateProcessing": None,
        #         "startFrom": start_from,
        #         "pageSize": page_size,
        #     }

        url = (
            f"{self.classification_command_root}/elements/by-classification/{classification_name}/"
            f"with-property-value-search"
        )

        params = {
            'starts_with': starts_with,
            'ends_with': ends_with,
            'ignore_case': ignore_case,
            'anchor_domain': anchor_domain,
            'metadata_element_type': metadata_element_type,
            'metadata_element_subtypes': metadata_element_subtypes,
            'skip_relationships': skip_relationships,
            'include_only_relationships': include_only_relationships,
            'skip_classified_elements': skip_classified_elements,
            'include_only_classified_elements': include_only_classified_elements,
            'graph_query_depth': graph_query_depth,
            'governance_zone_filter': governance_zone_filter,
            'as_of_time': as_of_time,
            'relationship_page_size': relationship_page_size,
            'limit_results_by_status': limit_results_by_status,
            'sequencing_order': sequencing_order,
            'sequencing_property': sequencing_property,
            'output_format': output_format,
            'report_spec': report_spec,
            'start_from': start_from,
            'page_size': page_size,
            'property_names': property_names,
            'body': body
        }
        params.update(kwargs)
        params = {k: v for k, v in params.items() if v is not None}
        return await self._async_find_request(url, _type=metadata_element_type,
                                              _gen_output=self._generate_referenceable_output,
                                              search_string=property_value, **params)

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    def find_elements_by_classification_with_property_value(
        self,
        classification_name: str,
        property_value: str,
        property_names: list[str],
        metadata_element_type: Optional[str] = None,
        starts_with: bool = True,
        ends_with: bool = False,
        ignore_case: bool = False,
        anchor_domain: Optional[str] = None,
        metadata_element_subtypes: Optional[list[str]] = None,
        skip_relationships: Optional[list[str]] = None,
        include_only_relationships: Optional[list[str]] = None,
        skip_classified_elements: Optional[list[str]] = None,
        include_only_classified_elements: Optional[list[str]] = None,
        graph_query_depth: int = 3,
        governance_zone_filter: Optional[list[str]] = None,
        as_of_time: Optional[str] = None,
        relationship_page_size: int = 0,
        limit_results_by_status: Optional[list[str]] = None,
        sequencing_order: Optional[str] = None,
        sequencing_property: Optional[str] = None,
        output_format: str = "JSON",
        report_spec: dict | str = None,
        start_from: int = 0,
        page_size: int = 0,
        timeout: int = default_timeout,
        body: Optional[dict | SearchStringRequestBody] = None,
        **kwargs,
    ) -> list | str:
        """
        Retrieve elements with the requested classification name and with the requested value found in
        one of the classification's properties specified.  The value must only be contained in the
        properties rather than needing to be an exact match.
        An open metadata type name may be supplied to restrict the results.

        https://egeria-project.org/types/

        Parameters
        ----------
        classification_name: str
            - the classification name to retrieve elements for.
        property_value: str
            - property value to be searched.
        property_names: list[str]
            - property names to search in.
        metadata_element_type : str, default = None
            - open metadata type to be used to restrict the search
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size: int, default = 0
            - maximum number of elements to return.
        timeout: int, default = default_timeout
            - http request timeout for this request
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str, default = None
            - Output format set to use. If None, the default output format set is used.
        body: Optional[dict | SearchStringRequestBody] = None
            - Full request body - supercedes other parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException
        """

        response = run_sync(
            self._async_find_elements_by_classification_with_property_value(
                classification_name,
                property_value,
                property_names,
                metadata_element_type,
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
                timeout=timeout,
                body=body,
                **kwargs
            )
        )
        return response

    #
    #   related elements
    #

    async def _async_get_related_elements(
            self,
            element_guid: str,
            relationship_type: Optional[str] = None,
            start_at_end: int = 1,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
        Retrieve elements linked by relationship type name. If the relationship type is None, then all related elements
        will be returned. It is also possible to limit the results by specifying a type name for the elements that
        should be returned. If no type name is specified then any type of element may be returned. Async version.

        https://egeria-project.org/types/

        Parameters
        ----------
        element_guid: str
            - the base element to get related elements for
        relationship_type: str, optional, default = None
            - the type of relationship to navigate to related elements.
              If None, then all related elements will be returned.
        start_at_end: int, default = 1
            - The end of the relationship to start from - typically End1
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str, default = None
            - Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody, optional
            - full request specification - if provided, overrides other parameters.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException
        """

        if relationship_type is None:
            url = (
                f"{self.classification_command_root}/elements/{element_guid}/by-relationship?startingAtEnd={start_at_end}"
            )
        else:
            url = (
                f"{self.classification_command_root}/elements/{element_guid}/by-relationship/"
                f"{relationship_type}?startingAtEnd={start_at_end}"
            )

        return await self._async_get_results_body_request(
            url,
            "Referenceable",
            self._generate_referenceable_output,
            start_from=start_from,
            page_size=page_size,
            output_format=output_format,
            report_spec=report_spec,
            body=body,
            **kwargs
        )

    def get_related_elements(
            self,
            element_guid: str,
            relationship_type: Optional[str] = None,
            start_at_end: int = 1,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
        Retrieve elements linked by relationship type name. If the relationship type is None, then all related elements
        will be returned. It is also possible to limit the results by specifying a type name for the elements that
        should be returned. If no type name is specified then any type of element may be returned.

        https://egeria-project.org/types/

        Parameters
        ----------
        element_guid: str
            - the base element to get related elements for
        relationship_type: str
            - the type of relationship to navigate to related elements
        start_at_end: int, default = 1
            - The end of the relationship to start from - typically End1
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size: int, default = 0
            - maximum number of elements to return.
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str, default = None
            - Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody, optional
            - full request specification - if provided, overrides other parameters.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException
        """

        response = run_sync(
            self._async_get_related_elements(
                element_guid,
                relationship_type,
                start_at_end,
                start_from,
                page_size,
                output_format,
                report_spec,
                body,
                **kwargs
            )
        )
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    async def _async_get_related_elements_with_property_value(
            self,
            element_guid: str,
            relationship_type: str,
            property_value: str,
            property_names: Optional[list[str]] = None,
            metadata_element_type: Optional[str] = None,
            start_at_end: int = 1,
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = False,
            anchor_domain: Optional[str] = None,
            metadata_element_subtypes: Optional[list[str]] = None,
            skip_relationships: Optional[list[str]] = None,
            include_only_relationships: Optional[list[str]] = None,
            skip_classified_elements: Optional[list[str]] = None,
            include_only_classified_elements: Optional[list[str]] = None,
            graph_query_depth: int = 3,
            governance_zone_filter: Optional[list[str]] = None,
            as_of_time: Optional[str] = None,
            effective_time: Optional[str] = None,
            relationship_page_size: int = 0,
            limit_results_by_status: Optional[list[str]] = None,
            sequencing_order: Optional[str] = None,
            sequencing_property: Optional[str] = None,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            start_from: int = 0,
            page_size: int = 0,
            body: Optional[dict | FindPropertyNamesRequestBody | SearchStringRequestBody] = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve elements linked via the requested relationship type name and with the requested a value found in one of
        the classification's properties specified.  The value must match exactly. An open metadata type name may be
        supplied to restrict the types of elements returned. Async version.

        https://egeria-project.org/types/

        Parameters
        ----------
        element_guid: str
            - the base element to get related elements for
        relationship_type: str
            - the type of relationship to navigate to related elements
        property_value: str
            - property value to be searched.
        property_names: list[str]
            - property names to search in.
        metadata_element_type : str, default = None
            - restrict search to elements of this open metadata type
        start_at_end: int, default = 1
            - The end of the relationship to start from - typically End1
        starts_with : bool, default = True
            - Whether to match only at the start.
        ends_with : bool, default = False
            - Whether to match only at the end.
        ignore_case : bool, default = False
            - Whether to ignore case in matching.
        anchor_domain: str, default = None
            - The anchor domain to restrict the search.
        metadata_element_subtypes: list[str], default = None
            - The subtypes of metadata elements to restrict the search.
        skip_relationships: list[str], default = None
            - The relationship types to skip.
        include_only_relationships: list[str], default = None
            - The relationship types to include.
        skip_classified_elements: list[str], default = None
            - The classification types to skip.
        include_only_classified_elements: list[str], default = None
            - The classification types to include.
        graph_query_depth: int, default = 3
            - The graph query depth.
        governance_zone_filter: list[str], default = None
            - The governance zones to filter by.
        as_of_time: str, default = None
           - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        relationship_page_size: int, default = 0
            - The relationship page size.
        limit_results_by_status: list[str], default = None
            - Limit results by status.
        sequencing_order: str, default = None
            - The sequencing order to use.
        sequencing_property: str, default = None
            - The sequencing property to use.
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str, default = None
            - Output format set to use. If None, the default output format set is used.
        body: dict | FindPropertyNamesRequestBody | SearchStringRequestBody, optional
            - full request specification - if provided, overrides other parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Args:
            output_format ():
            report_spec ():
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/by-relationship/"
            f"{relationship_type}/with-exact-property-value?startingAtEnd={start_at_end}"
        )

        return await self._async_find_request(url, "Referenceable", self._generate_referenceable_output, property_value,
                                              starts_with=starts_with, ends_with=ends_with, ignore_case=ignore_case,
                                              anchor_domain=anchor_domain,
                                              metadata_element_subtypes=metadata_element_subtypes,
                                              skip_relationships=skip_relationships,
                                              include_only_relationships=include_only_relationships,
                                              skip_classified_elements=skip_classified_elements,
                                              include_only_classified_elements=include_only_classified_elements,
                                              graph_query_depth=graph_query_depth,
                                              governance_zone_filter=governance_zone_filter, as_of_time=as_of_time,
                                              effective_time=effective_time,
                                              relationship_page_size=relationship_page_size,
                                              limit_results_by_status=limit_results_by_status,
                                              sequencing_order=sequencing_order,
                                              sequencing_property=sequencing_property, output_format=output_format,
                                              report_spec=report_spec, start_from=start_from, page_size=page_size,
                                              property_names=property_names, body=body, **{"metadata_element_type": metadata_element_type, **kwargs})

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    def get_related_elements_with_property_value(
            self,
            element_guid: str,
            relationship_type: str,
            property_value: str,
            property_names: Optional[list[str]] = None,
            metadata_element_type: Optional[str] = None,
            start_at_end: int = 1,
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = False,
            anchor_domain: Optional[str] = None,
            metadata_element_subtypes: Optional[list[str]] = None,
            skip_relationships: Optional[list[str]] = None,
            include_only_relationships: Optional[list[str]] = None,
            skip_classified_elements: Optional[list[str]] = None,
            include_only_classified_elements: Optional[list[str]] = None,
            graph_query_depth: int = 3,
            governance_zone_filter: Optional[list[str]] = None,
            as_of_time: Optional[str] = None,
            effective_time: Optional[str] = None,
            relationship_page_size: int = 0,
            limit_results_by_status: Optional[list[str]] = None,
            sequencing_order: Optional[str] = None,
            sequencing_property: Optional[str] = None,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            start_from: int = 0,
            page_size: int = 0,
            body: Optional[dict | FindPropertyNamesRequestBody | SearchStringRequestBody] = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve elements linked via the requested relationship type name and with the requested a value found in one of
        the classification's properties specified.  The value must match exactly. An open metadata type name may be
        supplied to restrict the types of elements returned.

        https://egeria-project.org/types/

        Parameters
        ----------
        element_guid: str
            - the base element to get related elements for
        relationship_type: str
            - the type of relationship to navigate to related elements
        property_value: str
            - property value to be searched.
        property_names: list[str]
            - property names to search in.
        metadata_element_type : str, default = None
            - open metadata type to be used to restrict the search
        start_at_end: int, default = 1
            - The end of the relationship to start from - typically End1
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size: int, default = 0
            - maximum number of elements to return.
        timeout: int, default = default_timeout
            - http request timeout for this request
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str, default = None
            - Output format set to use. If None, the default output format set is used.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException
        """

        response = run_sync(
            self._async_get_related_elements_with_property_value(
                element_guid,
                relationship_type,
                property_value,
                property_names,
                metadata_element_type,
                start_at_end,
                starts_with,
                ends_with,
                ignore_case,
                anchor_domain,
                metadata_element_subtypes,
                skip_relationships,
                include_only_relationships,
                skip_classified_elements,
                include_only_classified_elements,
                graph_query_depth,
                governance_zone_filter,
                as_of_time,
                effective_time,
                relationship_page_size,
                limit_results_by_status,
                sequencing_order,
                sequencing_property,
                output_format,
                report_spec,
                start_from,
                page_size,
                body,
                **kwargs
            )
        )
        return response


    @deprecated_names(metadata_element_type_name="metadata_element_type")
    async def _async_find_related_elements_with_property_value(
        self,
        element_guid: str,
        relationship_type: str,
        property_value: str,
        property_names: list[str],
        metadata_element_type: Optional[str] = None,
        start_at_end: int = 1,
        starts_with: bool = True,
        ends_with: bool = False,
        ignore_case: bool = False,
        anchor_domain: Optional[str] = None,
        metadata_element_subtypes: Optional[list[str]] = None,
        skip_relationships: Optional[list[str]] = None,
        include_only_relationships: Optional[list[str]] = None,
        skip_classified_elements: Optional[list[str]] = None,
        include_only_classified_elements: Optional[list[str]] = None,
        graph_query_depth: int = 3,
        governance_zone_filter: Optional[list[str]] = None,
        as_of_time: Optional[str] = None,
        relationship_page_size: int = 0,
        limit_results_by_status: Optional[list[str]] = None,
        sequencing_order: Optional[str] = None,
        sequencing_property: Optional[str] = None,
        output_format: str = "JSON",
        report_spec: dict | str = None,
        start_from: int = 0,
        page_size: int = 0,
        timeout: int = default_timeout,
        body: Optional[dict | SearchStringRequestBody] = None,
        **kwargs,
    ) -> list | str:
        """
        Retrieve elements linked via the requested relationship type name and with the requested value found in one of
        the classification's properties specified.  The value must only be contained in the properties rather than
        needing to be an exact match An open metadata type name may be supplied to restrict the types of elements
        returned. Async version.

        https://egeria-project.org/types/

        Parameters
        ----------
        element_guid: str
            - the base element to get related elements for
        relationship_type: str
            - the type of relationship to navigate to related elements
        property_value: str
            - property value to be searched.
        property_names: list[str]
            - property names to search in.
        metadata_element_type : str, default = None
            - restrict search to elements of this open metadata type
        start_at_end: int, default = 1
            - The end of the relationship to start from - typically End1
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        timeout: int, default = default_timeout
            - http request timeout for this request
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str = None
            - Output format set to use. If None, the default output format set is used.
        body: Optional[dict | SearchStringRequestBody] = None
            - Full request body - supercedes other parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Args:
            output_format ():
            report_spec ():
        """
        if property_value == "*":
            property_value = None

        if body is None:
            body = {
                "class": "FindPropertyNamesProperties",
                "metadataElementTypeName": metadata_element_type,
                "propertyValue": property_value,
                "propertyNames": property_names,
                "forLineage": None,
                "forDuplicateProcessing": None,
                "startFrom": start_from,
                "pageSize": page_size,
            }

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/by-relationship/"
            f"{relationship_type}/with-property-value-search?startingAtEnd={start_at_end}"
        )

        params = {
            'starts_with': starts_with,
            'ends_with': ends_with,
            'ignore_case': ignore_case,
            'anchor_domain': anchor_domain,
            'metadata_element_type': metadata_element_type,
            'metadata_element_subtypes': metadata_element_subtypes,
            'skip_relationships': skip_relationships,
            'include_only_relationships': include_only_relationships,
            'skip_classified_elements': skip_classified_elements,
            'include_only_classified_elements': include_only_classified_elements,
            'graph_query_depth': graph_query_depth,
            'governance_zone_filter': governance_zone_filter,
            'as_of_time': as_of_time,
            'relationship_page_size': relationship_page_size,
            'limit_results_by_status': limit_results_by_status,
            'sequencing_order': sequencing_order,
            'sequencing_property': sequencing_property,
            'output_format': output_format,
            'report_spec': report_spec,
            'start_from': start_from,
            'page_size': page_size,
            'property_names': property_names,
            'body': body
        }
        params.update(kwargs)
        params = {k: v for k, v in params.items() if v is not None}
        return await self._async_find_request(url, _type=metadata_element_type,
                                              _gen_output=self._generate_referenceable_output,
                                              search_string=property_value, **params)

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    def find_related_elements_with_property_value(
        self,
        element_guid: str,
        relationship_type: str,
        property_value: str,
        property_names: list[str],
        metadata_element_type: Optional[str] = None,
        start_at_end: int = 1,
        starts_with: bool = True,
        ends_with: bool = False,
        ignore_case: bool = False,
        anchor_domain: Optional[str] = None,
        metadata_element_subtypes: Optional[list[str]] = None,
        skip_relationships: Optional[list[str]] = None,
        include_only_relationships: Optional[list[str]] = None,
        skip_classified_elements: Optional[list[str]] = None,
        include_only_classified_elements: Optional[list[str]] = None,
        graph_query_depth: int = 3,
        governance_zone_filter: Optional[list[str]] = None,
        as_of_time: Optional[str] = None,
        relationship_page_size: int = 0,
        limit_results_by_status: Optional[list[str]] = None,
        sequencing_order: Optional[str] = None,
        sequencing_property: Optional[str] = None,
        output_format: str = "JSON",
        report_spec: dict | str = None,
        start_from: int = 0,
        page_size: int = 0,
        timeout: int = default_timeout,
        body: Optional[dict | SearchStringRequestBody] = None,
        **kwargs,
    ) -> list | str:
        """
        Retrieve elements linked via the requested relationship type name and with the requested a value found in one of
        the classification's properties specified.  The value must only be contained in the properties rather than
        needing to be an exact match An open metadata type name may be supplied to restrict the types of elements
        returned.

        https://egeria-project.org/types/

        Parameters
        ----------
        element_guid: str
            - the base element to get related elements for
        relationship_type: str
            - the type of relationship to navigate to related elements
        property_value: str
            - property value to be searched.
        property_names: list[str]
            - property names to search in.
        metadata_element_type : str, default = None
            - restrict search to elements of this open metadata type
        start_at_end: int, default = 1
            - The end of the relationship to start from - typically End1
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size: int, default = 0
            - maximum number of elements to return.
        timeout: int, default = default_timeout
            - http request timeout for this request
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str, default = None
            - Output format set to use. If None, the default output format set is used.
        body: Optional[dict | SearchStringRequestBody] = None
            - Full request body - supercedes other parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException
        """

        response = run_sync(
            self._async_find_related_elements_with_property_value(
                element_guid,
                relationship_type,
                property_value,
                property_names,
                metadata_element_type,
                start_at_end,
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
                timeout=timeout,
                body=body,
                **kwargs
            )
        )
        return response

    #
    #   relationships

    async def _async_get_relationships(
            self,
            relationship_type: Optional[str] = None,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve relationships of the requested relationship type name. Async version.

        Parameters
        ----------
        relationship_type: str, optional
            - the type of relationship to retrieve (None for all types)
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str, default = None
            - Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody, optional
            - full request specification - if provided, overrides other parameters.

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Args:
            output_format ():
            report_spec ():
        """

        if body is None:
            body = {
                "class": "ResultsRequestBody",
                "startFrom": start_from,
                "pageSize": page_size
            }

        if relationship_type is None:
            url = f"{self.classification_command_root}/relationships"
        else:
            url = f"{self.classification_command_root}/relationships/{relationship_type}"

        response: Response = await self._async_make_request(
            "POST", url, body_slimmer(body), **kwargs
        )
        rels = self._elements_noting_page_cap(response, "No relationships found", key="relationships")

        if type(rels) is list and len(rels) == 0:
            return NO_ELEMENTS_FOUND
        if output_format != 'JSON':  # return a simplified markdown representation
            logger.info(f"Found elements, output format: {output_format} and report_spec: {report_spec}")
            return self._generate_referenceable_output(rels, "Referenceable",
                                                       output_format, report_spec, **kwargs)

        return rels

    def get_relationships(
            self,
            relationship_type: Optional[str] = None,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve relationships of the requested relationship type name.

        Parameters
        ----------
        relationship_type: str, optional
            - the type of relationship to retrieve (None for all types)
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str, default = None
            - Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody, optional
            - full request specification - if provided, overrides other parameters.

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Args:
            output_format ():
            report_spec ():
        """

        response = run_sync(
            self._async_get_relationships(
                relationship_type,
                start_from,
                page_size,
                output_format,
                report_spec,
                body,
                **kwargs
            )
        )
        return response

    async def _async_get_relationships_with_property_value(
            self,
            property_value: str,
            property_names: list[str],
            relationship_type: Optional[str] = None,
            effective_time: Optional[str] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            start_from: int = 0,
            page_size: int = 0,
            timeout: int = default_timeout,
            output_format: str = "JSON", report_spec: dict | str = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve relationships of the requested relationship type name and with the requested a value found in
        one of the relationship's properties specified.  The value must match exactly. Async version.

        https://egeria-project.org/types/

        Parameters
        ----------
        property_value: str
            - property value to be searched.
        property_names: list[str]
            - property names to search in.
        relationship_type: str, optional
            - the type of relationship to retrieve (None for all types)
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Args:
            output_format ():
            report_spec ():
        """

        body = {
            "class": "FindPropertyNamesProperties",
            "propertyValue": property_value,
            "propertyNames": property_names,
            "effectiveTime": effective_time,
            "forLineage": for_lineage,
            "forDuplicateProcessing": for_duplicate_processing,
            "startFrom": start_from,
            "pageSize": page_size
        }

        if relationship_type is None:
            url = (
                f"{self.classification_command_root}/relationships/"
                f"with-exact-property-value"
            )
        else:
            url = (
                f"{self.classification_command_root}/relationships/"
                f"{relationship_type}/with-exact-property-value"
            )

        response: Response = await self._async_make_request(
            "POST", url, body_slimmer(body), timeout=timeout, **kwargs
        )
        rels = self._elements_noting_page_cap(response, NO_ELEMENTS_FOUND, key="relationships")
        if type(rels) is list and len(rels) == 0:
            return NO_ELEMENTS_FOUND
        if output_format != 'JSON':  # return a simplified markdown representation
            logger.info(f"Found elements, output format: {output_format} and report_spec: {report_spec}")
            return self._generate_referenceable_output(rels, "Referenceable",
                                                       output_format, report_spec, **kwargs)

        return rels

    def get_relationships_with_property_value(
            self,
            property_value: str,
            property_names: list[str],
            relationship_type: Optional[str] = None,
            effective_time: Optional[str] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            start_from: int = 0,
            page_size: int = 0,
            timeout: int = default_timeout,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs
    ) -> list | str:
        """
        Retrieve relationships of the requested relationship type name and with the requested a value found in
        one of the relationship's properties specified.  The value must match exactly.

        Parameters
        ----------
        property_value: str
            - property value to be searched.
        property_names: list[str]
            - property names to search in.
        relationship_type: str, optional
            - the type of relationship to retrieve (None for all types)
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Args:
            output_format ():
            report_spec ():
        """

        response = run_sync(
            self._async_get_relationships_with_property_value(
                property_value,
                property_names,
                relationship_type,
                effective_time,
                for_lineage,
                for_duplicate_processing,
                start_from,
                page_size,
                timeout,
                output_format,
                report_spec,
                **kwargs
            )
        )
        return response

    async def _async_find_relationships_with_property_value(
            self,
            property_value: str,
            property_names: list[str],
            relationship_type: Optional[str] = None,
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = False,
            anchor_domain: Optional[str] = None,
            metadata_element_subtypes: Optional[list[str]] = None,
            skip_relationships: Optional[list[str]] = None,
            include_only_relationships: Optional[list[str]] = None,
            skip_classified_elements: Optional[list[str]] = None,
            include_only_classified_elements: Optional[list[str]] = None,
            graph_query_depth: int = 3,
            governance_zone_filter: Optional[list[str]] = None,
            as_of_time: Optional[str] = None,
            relationship_page_size: int = 0,
            limit_results_by_status: Optional[list[str]] = None,
            sequencing_order: Optional[str] = None,
            sequencing_property: Optional[str] = None,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            start_from: int = 0,
            page_size: int = 0,
            body: Optional[dict | SearchStringRequestBody] = None,
            **kwargs,
    ) -> list | str:
        """
        Retrieve relationships of the requested relationship type name and with the requested a value found in
        one of the relationship's properties specified.  The value must only be contained in the properties rather than
        needing to be an exact match. Async version.

        https://egeria-project.org/types/

        Parameters
        ----------
        property_value: str
            - property value to be searched.
        property_names: list[str]
            - property names to search in.
        relationship_type: str, optional
            - the type of relationship to retrieve (None for all types)
        starts_with : bool, default = True
            - Whether to match only at the start.
        ends_with : bool, default = False
            - Whether to match only at the end.
        ignore_case : bool, default = False
            - Whether to ignore case in matching.
        anchor_domain: str, default = None
            - The anchor domain to restrict the search.
        metadata_element_subtypes: list[str], default = None
            - The subtypes of metadata elements to restrict the search.
        skip_relationships: list[str], default = None
            - Relationships to skip.
        include_only_relationships: list[str], default = None
            - Relationships to include.
        skip_classified_elements: list[str], default = None
            - Classified elements to skip.
        include_only_classified_elements: list[str], default = None
            - Classified elements to include.
        graph_query_depth: int, default = 3
            - The depth of the graph query.
        governance_zone_filter: list[str], default = None
            - Governance zones to filter by.
        as_of_time: str, default = None
            - The time to retrieve metadata for.
        effective_time: str, default = None
            - The effective time for the metadata.
        relationship_page_size: int, default = 0
            - Page size for relationships.
        limit_results_by_status: list[str], default = None
            - Limit results by status.
        sequencing_order: str, default = None
            - Sequencing order.
        sequencing_property: str, default = None
            - Sequencing property.
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str = None
            - Output format set to use. If None, the default output format set is used.
        body: Optional[dict | SearchStringRequestBody] = None
            - Full request body - supercedes other parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
            "class": "FindPropertyNamesProperties",
            "metadataElementTypeName": "OpenMetadataType",
            "propertyValue": "propertyValue",
            "propertyNames": ["propertyName1", "propertyName2"],
            "effectiveTime": "isoTimestamp",
            "startFrom": 0,
            "pageSize": 0
        }
        """

        if relationship_type is None:
            url = (
                f"{self.classification_command_root}/relationships/"
                f"with-property-value-search"
            )
        else:
            url = (
                f"{self.classification_command_root}/relationships/"
                f"{relationship_type}/with-property-value-search"
            )

        return await self._async_find_request(url, _type=relationship_type or "Relationship",
                                              _gen_output=self._generate_referenceable_output,
                                              starts_with=starts_with,
                                              ends_with=ends_with, ignore_case=ignore_case, anchor_domain=anchor_domain,
                                              metadata_element_subtypes=metadata_element_subtypes,
                                              skip_relationships=skip_relationships,
                                              include_only_relationships=include_only_relationships,
                                              skip_classified_elements=skip_classified_elements,
                                              include_only_classified_elements=include_only_classified_elements,
                                              graph_query_depth=graph_query_depth,
                                              governance_zone_filter=governance_zone_filter, as_of_time=as_of_time,
                                              relationship_page_size=relationship_page_size,
                                              limit_results_by_status=limit_results_by_status,
                                              sequencing_order=sequencing_order,
                                              sequencing_property=sequencing_property, output_format=output_format,
                                              report_spec=report_spec, start_from=start_from, page_size=page_size,
                                              property_names=property_names, body=body, response_key="relationships",
                                              **{"search_string": property_value, "metadata_element_type": None, **kwargs})

    def find_relationships_with_property_value(
            self,
            property_value: str,
            property_names: list[str],
            relationship_type: Optional[str] = None,
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = False,
            anchor_domain: Optional[str] = None,
            metadata_element_subtypes: Optional[list[str]] = None,
            skip_relationships: Optional[list[str]] = None,
            include_only_relationships: Optional[list[str]] = None,
            skip_classified_elements: Optional[list[str]] = None,
            include_only_classified_elements: Optional[list[str]] = None,
            graph_query_depth: int = 3,
            governance_zone_filter: Optional[list[str]] = None,
            as_of_time: Optional[str] = None,
            relationship_page_size: int = 0,
            limit_results_by_status: Optional[list[str]] = None,
            sequencing_order: Optional[str] = None,
            sequencing_property: Optional[str] = None,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            start_from: int = 0,
            page_size: int = 0,
            body: Optional[dict | SearchStringRequestBody] = None,
            **kwargs,
    ) -> list | str:
        """
        Retrieve relationships of the requested relationship type name and with the requested a value found in
        one of the relationship's properties specified.  The value must only be contained in the properties rather than
        needing to be an exact match.

        Parameters
        ----------
        property_value: str
            - property value to be searched.
        property_names: list[str]
            - property names to search in.
        relationship_type: str, optional
            - the type of relationship to retrieve (None for all types)
        starts_with : bool, default = True
            - Whether to match only at the start.
        ends_with : bool, default = False
            - Whether to match only at the end.
        ignore_case : bool, default = False
            - Whether to ignore case in matching.
        anchor_domain: str, default = None
            - The anchor domain to restrict the search.
        metadata_element_subtypes: list[str], default = None
            - The subtypes of metadata elements to restrict the search.
        skip_relationships: list[str], default = None
            - Relationships to skip.
        include_only_relationships: list[str], default = None
            - Relationships to include.
        skip_classified_elements: list[str], default = None
            - Classified elements to skip.
        include_only_classified_elements: list[str], default = None
            - Classified elements to include.
        graph_query_depth: int, default = 3
            - The depth of the graph query.
        governance_zone_filter: list[str], default = None
            - Governance zones to filter by.
        as_of_time: str, default = None
            - The time to retrieve metadata for.
        effective_time: str, default = None
            - The effective time for the metadata.
        relationship_page_size: int, default = 0
            - Page size for relationships.
        limit_results_by_status: list[str], default = None
            - Limit results by status.
        sequencing_order: str, default = None
            - Sequencing order.
        sequencing_property: str, default = None
            - Sequencing property.
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        output_format: str, default = "JSON"
            - Type of output to return.
        report_spec: dict | str = None
            - Output format set to use. If None, the default output format set is used.
        body: Optional[dict | SearchStringRequestBody] = None
            - Full request body - supercedes other parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException
        """

        response = run_sync(
            self._async_find_relationships_with_property_value(
                property_value,
                property_names,
                relationship_type,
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
                body=body,
                **kwargs
            )
        )
        return response

    #
    #  guid
    #

    async def _async_retrieve_instance_for_guid(
            self,
            guid: str,
            effective_time: Optional[str] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            timeout: int = default_timeout,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs

    ) -> list | str:
        """
         Retrieve the header for the instance identified by the supplied unique identifier.
         It may be an element (entity) or a relationship between elements. Async version.

        Parameters
        ----------
        guid: str
            - the identity of the instance to retrieve
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Args:
            output_format ():
            report_spec ():
        """

        body = {
            "class": "FindProperties",
            "effectiveTime": effective_time,
            "forLineage": for_lineage,
            "forDuplicateProcessing": for_duplicate_processing,
        }

        url = f"{self.classification_command_root}/guids/{guid}"
        response: Response = await self._async_make_request(
            "POST", url, body_slimmer(body), timeout=timeout, **kwargs
        )
        element = response.json().get("element", NO_ELEMENTS_FOUND)
        if output_format != 'JSON':  # return a simplified markdown representation
            logger.info(f"Found elements, output format: {output_format} and report_spec: {report_spec}")
            return self._generate_referenceable_output(element, "Referenceable",
                                                       output_format, report_spec, **kwargs)

        return element

    def retrieve_instance_for_guid(
            self,
            guid: str,
            effective_time: Optional[str] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            timeout: int = default_timeout,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs
    ) -> list | str:
        """
         Retrieve the header for the instance identified by the supplied unique identifier.
         It may be an element (entity) or a relationship between elements.

        Parameters
        ----------
        guid: str
            - the identity of the instance to retrieve
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Args:
            output_format ():
            report_spec ():
        """

        response = run_sync(
            self._async_retrieve_instance_for_guid(guid, effective_time, for_lineage, for_duplicate_processing,
                                                   timeout, output_format, report_spec, **kwargs)
        )
        return response

    #
    #   Classification CRUD
    #

    async def _async_set_confidence_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Classify/reclassify the element (typically an asset) to indicate the level of confidence that the organization
        has that the data is complete, accurate and up-to-date.  The level of confidence is expressed by the
        levelIdentifier property. Async version.

         Governance Action Classifications: https://egeria-project.org/types/4/0422-Governance-Action-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "ConfidenceProperties",
               "confidenceLevel" : 0,
               "statusIdentifier" : 0,
               "confidence" : 0,
               "steward" : "Add value here",
               "stewardTypeName" : "Add value here",
               "stewardPropertyName" : "Add value here",
               "source" : "Add value here",
               "notes" : "Add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/confidence"
        )

        await self._async_new_classification_request(
            url, prop=["ConfidenceProperties"], body=body
        )

    def set_confidence_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Classify/reclassify the element (typically an asset) to indicate the level of confidence that the organization
        has that the data is complete, accurate and up-to-date.  The level of confidence is expressed by the
        levelIdentifier property.

         Governance Action Classifications: https://egeria-project.org/types/4/0422-Governance-Action-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "ConfidenceProperties",
               "confidenceLevel" : 0,
               "statusIdentifier" : 0,
               "confidence" : 0,
               "steward" : "Add value here",
               "stewardTypeName" : "Add value here",
               "stewardPropertyName" : "Add value here",
               "source" : "Add value here",
               "notes" : "Add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        run_sync(
            self._async_set_confidence_classification(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_clear_confidence_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the confidence classification from the element.  This normally occurs when the organization has lost
        track of the level of confidence to assign to the element. Async Version.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governance-Action-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/confidence/remove"
            f""
        )
        if body is None:
            body = {
                "class": "DeleteClassificationRequestBody",
                "effectiveTime": effective_time,
                "forLineage": for_lineage,
                "forDuplicateProcessing": for_duplicate_processing,
            }

        await self._async_delete_classification_request(url, body)

    def clear_confidence_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the confidence classification from the element.  This normally occurs when the organization has lost
        track of the level of confidence to assign to the element.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governance-Action-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        run_sync(
            self._async_clear_confidence_classification(
                element_guid,
                body,
                for_lineage,
                for_duplicate_processing,
                effective_time,
                timeout,
            )
        )

    async def _async_set_confidentiality_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Classify the element (typically a data field, schema attribute or glossary term) to indicate the level of
        confidentiality that any data associated with the element should be given. If the classification is attached
        to a glossary term, the level of confidentiality is a suggestion for any element linked to the glossary term via
        the SemanticAssignment classification. The level of confidence is expressed by the levelIdentifier property.
        Async version.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governed-Data-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "ConfidentialityProperties",
               "confidentialityLevel" : 0,
               "statusIdentifier" : 0,
               "confidence" : 0,
               "steward" : "Add value here",
               "stewardTypeName" : "Add value here",
               "stewardPropertyName" : "Add value here",
               "source" : "Add value here",
               "notes" : "Add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/confidentiality"
        )

        await self._async_new_classification_request(
            url, prop=["ConfidentialityProperties"], body=body
        )

    def set_confidentiality_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Classify the element (typically a data field, schema attribute or glossary term) to indicate the level of
        confidentiality that any data associated with the element should be given. If the classification is attached
        to a glossary term, the level of confidentiality is a suggestion for any element linked to the glossary term via
        the SemanticAssignment classification. The level of confidence is expressed by the levelIdentifier property.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governed-Data-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "ConfidentialityProperties",
               "confidentialityLevel" : 0,
               "statusIdentifier" : 0,
               "confidence" : 0,
               "steward" : "Add value here",
               "stewardTypeName" : "Add value here",
               "stewardPropertyName" : "Add value here",
               "source" : "Add value here",
               "notes" : "Add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        run_sync(
            self._async_set_confidentiality_classification(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_clear_confidentiality_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the confidentiality classification from the element.  This normally occurs when the organization has lost
        track of the level of confidentiality to assign to the element. Async Version.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governance-Action-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/confidentiality/remove"
            f""
        )

        if body is None:
            body = {"class": "DeleteClassificationRequestBody", "effectiveTime": effective_time,
                    "forLineage": for_lineage, "forDuplicateProcessing": for_duplicate_processing}

        await self._async_delete_classification_request(url, body)

    def clear_confidentiality_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the confidentiality classification from the element.  This normally occurs when the organization has lost
        track of the level of confidentiality to assign to the element.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governance-Action-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        run_sync(
            self._async_clear_confidentiality_classification(
                element_guid,
                body,
                for_lineage,
                for_duplicate_processing,
                effective_time,
                timeout,
            )
        )

    async def _async_set_impact_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Classify the element (typically a context event, to do or incident report) to indicate the level of impact
        that the event described will have on the organization. The level of impact is expressed by the levelIdentifier
        property. Async version.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governed-Data-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "ImpactProperties",
               "severityLevel" : 0,
               "statusIdentifier" : 0,
               "confidence" : 0,
               "steward" : "Add value here",
               "stewardTypeName" : "Add value here",
               "stewardPropertyName" : "Add value here",
               "source" : "Add value here",
               "notes" : "Add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/impact"
        )

        await self._async_new_classification_request(
            url, prop=["ImpactProperties"], body=body
        )

    def set_impact_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Classify the element (typically a context event, to do or incident report) to indicate the level of impact
        that the event described will have on the organization. The level of impact is expressed by the levelIdentifier
        property.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governed-Data-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "ImpactProperties",
               "severityLevel" : 0,
               "statusIdentifier" : 0,
               "confidence" : 0,
               "steward" : "Add value here",
               "stewardTypeName" : "Add value here",
               "stewardPropertyName" : "Add value here",
               "source" : "Add value here",
               "notes" : "Add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        run_sync(
            self._async_set_impact_classification(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_clear_impact_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the impact classification from the element.  This normally occurs when the organization has lost
        track of the level of impact to assign to the element. Async Version.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governance-Action-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/impact/remove"
            f""
        )

        if body is None:
            body = {"class": "DeleteClassificationRequestBody", "effectiveTime": effective_time,
                    "forLineage": for_lineage, "forDuplicateProcessing": for_duplicate_processing}

        await self._async_delete_classification_request(url, body)

    def clear_impact_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the impact classification from the element.  This normally occurs when the organization has lost
        track of the level of impact to assign to the element.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governance-Action-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        run_sync(
            self._async_clear_impact_classification(
                element_guid,
                body,
                for_lineage,
                for_duplicate_processing,
                effective_time,
                timeout,
            )
        )

    async def _async_set_criticality_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Classify the element (typically an asset) to indicate how critical the element (or associated resource)
        is to the organization. The level of criticality is expressed by the levelIdentifier property.
        Async version.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governed-Data-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "CriticalityProperties",
               "criticalityLevel" : 0,
               "statusIdentifier" : 0,
               "confidence" : 0,
               "steward" : "Add value here",
               "stewardTypeName" : "Add value here",
               "stewardPropertyName" : "Add value here",
               "source" : "Add value here",
               "notes" : "Add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/criticality"
        )

        await self._async_new_classification_request(
            url, prop=["CriticalityProperties"], body=body
        )

    def set_criticality_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Classify the element (typically an asset) to indicate how critical the element (or associated resource)
        is to the organization. The level of criticality is expressed by the levelIdentifier property.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governed-Data-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "CriticalityProperties",
               "criticalityLevel" : 0,
               "statusIdentifier" : 0,
               "confidence" : 0,
               "steward" : "Add value here",
               "stewardTypeName" : "Add value here",
               "stewardPropertyName" : "Add value here",
               "source" : "Add value here",
               "notes" : "Add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        run_sync(
            self._async_set_criticality_classification(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_clear_criticality_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the criticality classification from the element.  This normally occurs when the organization has lost
        track of the level of criticality to assign to the element. Async Version.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governance-Action-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/criticality/remove"
            f""
        )

        if body is None:
            body = {"class": "DeleteClassificationRequestBody", "effectiveTime": effective_time, "forLineage": for_lineage,
                    "forDuplicateProcessing": for_duplicate_processing}

        await self._async_delete_classification_request(url, body)

    def clear_criticality_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the criticality classification from the element.  This normally occurs when the organization has lost
        track of the level of criticality to assign to the element.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governance-Action-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        run_sync(
            self._async_clear_criticality_classification(
                element_guid,
                body,
                for_lineage,
                for_duplicate_processing,
                effective_time,
                timeout,
            )
        )

    async def _async_add_gov_definition_to_element(
            self,
            definition_guid: str,
            element_guid: str,
            body: Optional[dict | NewRelationshipRequestBody] = None,
    ) -> str | None:
        """
        Link a governance definition to an element using the GovernedBy relationship. Async version.

        Governance Definitions: https://egeria-project.org/types/4/0401-Governance-Definitions/

        Parameters
        ----------
        definition_guid: str
            - identity of the governance definition to add
        element_guid: str
            - the identity of the element to update
        body: dict | NewRelationshipRequestBody, optional
            - structure containing governed-by information - see Notes

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:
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
            f"{self.classification_command_root}/elements/{element_guid}/governed-by/definition/{definition_guid}/attach"
            f""
        )

        return await self._async_new_relationship_request(
            url, prop=["GovernedByProperties"], body=body
        )

    def add_gov_definition_to_element(
            self,
            definition_guid: str,
            element_guid: str,
            body: Optional[dict | NewRelationshipRequestBody] = None,
    ) -> str | None:
        """
        Link a governance definition to an element using the GovernedBy relationship.

        Governance Definition: https://egeria-project.org/types/4/0401-Governance-Definitions/

        Parameters
        ----------
        definition_guid: str
            - identity of the governance definition to add
        element_guid: str
            - the identity of the element to update
        body: dict | NewRelationshipRequestBody, optional
            - structure containing governed-by information - see Notes

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:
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
            self._async_add_gov_definition_to_element(
                definition_guid,
                element_guid,
                body,
            )
        )

    async def _async_remove_gov_definition_from_element(
            self,
            definition_guid: str,
            element_guid: str,
            body: Optional[dict | DeleteRelationshipRequestBody] = None,
            cascade_delete: bool = False,
    ) -> None:
        """
        Remove the GovernedBy relationship between a governance definition and an element. Async Version.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governance-Action-Classifications/

        Parameters
        ----------
        definition_guid: str
            - identity of the governance definition to add
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteRelationshipRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        cascade_delete: bool, default = False
            - cascade the deletion through related elements

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/governed-by/definition/"
            f"{definition_guid}/detach"
        )

        await self._async_delete_relationship_request(url, body, cascade_delete=cascade_delete)

    def remove_gov_definition_from_element(
            self,
            definition_guid: str,
            element_guid: str,
            body: Optional[dict | DeleteRelationshipRequestBody] = None,
            cascade_delete: bool = False,
    ) -> None:
        """
        Remove the GovernedBy relationship between a governance definition and an element.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governance-Action-Classifications/

        Parameters
        ----------
        definition_guid: str
            - identity of the governance definition to add
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteRelationshipRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        cascade_delete: bool, default = False
            - cascade the deletion through related elements

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException


        """

        run_sync(
            self._async_remove_gov_definition_from_element(
                definition_guid,
                element_guid,
                body,
                cascade_delete,
            )
        )

    async def _async_add_scope_to_element(
            self,
            scoped_by_guid: str,
            element_guid: str,
            body: Optional[dict | NewRelationshipRequestBody] = None,
    ) -> str | None:
        """
        Link a scope to an element using the ScopedBy relationship. Async version.

        Scopes: https://egeria-project.org/types/1/0120-Assignment-Scopes/

        Parameters
        ----------
        scoped_by_guid: str
            - identity of the governance scope to add
        element_guid: str
            - the identity of the element to update
        body: dict | NewRelationshipRequestBody, optional
            - structure containing scope information - see Notes

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaException

        """

        url = f"{self.classification_command_root}/elements/{element_guid}/scoped-by/{scoped_by_guid}/attach"

        return await self._async_new_relationship_request(url, ['ScopedByProperties'], body)

    def add_scope_to_element(
            self,
            scoped_by_guid: str,
            element_guid: str,
            body: Optional[dict | NewRelationshipRequestBody] = None,
    ) -> str | None:
        """
        Link a scope to an element using the ScopedBy relationship.

        Scopes: https://egeria-project.org/types/1/0120-Assignment-Scopes/

        Parameters
        ----------
        scoped_by_guid: str
            - identity of the governance scope to add
        element_guid: str
            - the identity of the element to update
        body: dict | NewRelationshipRequestBody, optional
            - structure containing scope information - see Notes

        """

        return run_sync(
            self._async_add_scope_to_element(
                scoped_by_guid,
                element_guid,
                body
            )
        )

    async def _async_clear_scope_from_element(
            self,
            scoped_by_guid,
            element_guid: str,
            body: Optional[dict | DeleteRelationshipRequestBody] = None,
    ) -> None:
        """
        Remove the ScopedBy relationship between a scope and an element. Async Version.

        Scopes: https://egeria-project.org/types/1/0120-Assignment-Scopes/

        Parameters
        ----------
        scoped_by_guid: str
            - identity of the governance definition to add
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteRelationshipRequestBody, optional
            - structure request information

        Returns
        -------

        Raises
        ------
        PyegeriaException


        """

        url = f"{self.classification_command_root}/elements/{element_guid}/scoped-by/{scoped_by_guid}/detach"


        await self._async_delete_relationship_request(url, body_slimmer(body))

    def clear_scope_from_element(
            self,
            scoped_by_guid,
            element_guid: str,
            body : dict | DeleteRelationshipRequestBody = None,
    ) -> None:
        """
        Remove the ScopeddBy relationship between a scope and an element.

        Scopes: https://egeria-project.org/types/1/0120-Assignment-Scopes/

        Parameters
        ----------
        scoped_by_guid: str
            - identity of the governance definition to add
        element_guid: str
            - the identity of the element to update

        body: dict | DeleteRelationshipRequestBody, optional
            - structure request information

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        """

        run_sync(
            self._async_clear_scope_from_element(scoped_by_guid, element_guid, body)
        )

    async def _async_add_resource_to_element(
            self,
            resource_guid: str,
            element_guid: str,
            body: Optional[dict | NewRelationshipRequestBody] = None,
    ) -> str | None:
        """
        Link a resource to an element using the ResourceList relationship. Async version.

        NOTE: this endpoint is not yet confirmed against a live server or an .http example --
        the URL path segment ('resource-list') follows the same naming convention as every other
        attach/detach endpoint in this file (e.g. 'scoped-by', 'peer-duplicate'), but has not been
        verified. Verify against a live server before relying on this in production.

        ResourceList: https://egeria-project.org/types/0/0019-More-Information/

        Parameters
        ----------
        resource_guid: str
            - identity of the resource element to add
        element_guid: str
            - the identity of the element to update
        body: dict | NewRelationshipRequestBody, optional
            - structure containing resource-use information - see Notes

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaException

        """

        url = f"{self.classification_command_root}/elements/{element_guid}/resource-list/{resource_guid}/attach"

        return await self._async_new_relationship_request(url, ['ResourceListProperties'], body)

    def add_resource_to_element(
            self,
            resource_guid: str,
            element_guid: str,
            body: Optional[dict | NewRelationshipRequestBody] = None,
    ) -> str | None:
        """
        Link a resource to an element using the ResourceList relationship.

        ResourceList: https://egeria-project.org/types/0/0019-More-Information/

        Parameters
        ----------
        resource_guid: str
            - identity of the resource element to add
        element_guid: str
            - the identity of the element to update
        body: dict | NewRelationshipRequestBody, optional
            - structure containing resource-use information - see Notes

        """

        return run_sync(
            self._async_add_resource_to_element(
                resource_guid,
                element_guid,
                body
            )
        )

    async def _async_remove_resource_from_element(
            self,
            resource_guid: str,
            element_guid: str,
            body: Optional[dict | DeleteRelationshipRequestBody] = None,
    ) -> None:
        """
        Remove the ResourceList relationship between a resource and an element. Async version.

        ResourceList: https://egeria-project.org/types/0/0019-More-Information/

        Parameters
        ----------
        resource_guid: str
            - identity of the resource element to remove
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteRelationshipRequestBody, optional
            - structure request information

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        """

        url = f"{self.classification_command_root}/elements/{element_guid}/resource-list/{resource_guid}/detach"

        await self._async_delete_relationship_request(url, body_slimmer(body))

    def remove_resource_from_element(
            self,
            resource_guid: str,
            element_guid: str,
            body: dict | DeleteRelationshipRequestBody = None,
    ) -> None:
        """
        Remove the ResourceList relationship between a resource and an element.

        ResourceList: https://egeria-project.org/types/0/0019-More-Information/

        Parameters
        ----------
        resource_guid: str
            - identity of the resource element to remove
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteRelationshipRequestBody, optional
            - structure request information

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        """

        run_sync(
            self._async_remove_resource_from_element(resource_guid, element_guid, body)
        )

    @dynamic_catch
    async def _async_get_resource_list(
            self,
            element_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
            Retrieve the resources linked via the ResourceList relationship to the requested element. Async version.

            ResourceList: https://egeria-project.org/types/0/0019-More-Information/

        Parameters
        __________
        element_guid: str
            Element to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "Referenceable",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        url = (f"{self.classification_command_root}/elements/{element_guid}/resource-list")

        response = await self._async_get_results_body_request(url, "Referenceable", self._generate_referenceable_output,
                                                              start_from=start_from, page_size=page_size,
                                                              output_format=output_format,
                                                              report_spec=report_spec, body=body, **kwargs)
        return response

    @dynamic_catch
    def get_resource_list(
            self,
            element_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
            Retrieve the resources linked via the ResourceList relationship to the requested element.

            ResourceList: https://egeria-project.org/types/0/0019-More-Information/

        Parameters
        __________
        element_guid: str
            Element to retrieve information for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "Referenceable",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        response = run_sync(
            self._async_get_resource_list(element_guid, start_from, page_size, output_format,
                                            report_spec, body, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_get_supported_by_resource(
            self,
            resource_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
            Retrieve the elements linked via the ResourceList relationship to the requested resource -- ie the
            elements that this resource supports. Async version.

            ResourceList: https://egeria-project.org/types/0/0019-More-Information/

        Parameters
        __________
        resource_guid: str
            Resource to retrieve the supported elements for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "Referenceable",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        url = (f"{self.classification_command_root}/elements/resource-list/{resource_guid}")

        response = await self._async_get_results_body_request(url, "Referenceable", self._generate_referenceable_output,
                                                              start_from=start_from, page_size=page_size,
                                                              output_format=output_format,
                                                              report_spec=report_spec, body=body, **kwargs)
        return response

    @dynamic_catch
    def get_supported_by_resource(
            self,
            resource_guid: str,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs: Unpack[ListFilters]
    ) -> list | str:
        """
            Retrieve the elements linked via the ResourceList relationship to the requested resource -- ie the
            elements that this resource supports.

            ResourceList: https://egeria-project.org/types/0/0019-More-Information/

        Parameters
        __________
        resource_guid: str
            Resource to retrieve the supported elements for.
        start_from: int, default = 0
            When multiple pages of results are available, the element number to start from.
        page_size: int, default = 0
            The number of elements returned per page.
        output_format: str, default = "JSON"
            Type of output to return.
        report_spec: dict | str, default = None
            Output format set to use. If None, the default output format set is used.
        body: dict | ResultsRequestBody
            Details of the query.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
            "class": "ResultsRequestBody",
            "effectiveTime": "{{$isoTimestamp}}",
            "asOfTime": "{{$isoTimestamp}}",
            "forLineage": false,
            "forDuplicateProcessing": false,
            "metadataElementTypeName": "Referenceable",
            "limitResultsByStatus": ["ACTIVE"],
            "sequencingProperty": "???",
            "sequencingOrder": "LAST_UPDATE_RECENT"
        }

        """

        response = run_sync(
            self._async_get_supported_by_resource(resource_guid, start_from, page_size, output_format,
                                                    report_spec, body, **kwargs)
        )
        return response

    async def _async_add_more_information(
            self,
            more_info_guid: str,
            element_guid: str,
            body: Optional[dict | NewRelationshipRequestBody] = None,
    ) -> str | None:
        """
        Link a more-information resource to an element using the MoreInformation relationship. Async version.

        NOTE: this endpoint is not yet confirmed against a live server or an .http example --
        the URL path segment ('more-information') follows the same naming convention as every other
        attach/detach endpoint in this file. Verify against a live server before relying on this.

        MoreInformation: https://egeria-project.org/types/0/0019-More-Information/

        Parameters
        ----------
        more_info_guid: str
            - identity of the element that provides more information
        element_guid: str
            - the identity of the element to update
        body: dict | NewRelationshipRequestBody, optional
            - structure containing relationship information - see Notes

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaException

        """

        url = f"{self.classification_command_root}/elements/{element_guid}/more-information/{more_info_guid}/attach"

        return await self._async_new_relationship_request(url, ['MoreInformationProperties'], body)

    def add_more_information(
            self,
            more_info_guid: str,
            element_guid: str,
            body: Optional[dict | NewRelationshipRequestBody] = None,
    ) -> str | None:
        """
        Link a more-information resource to an element using the MoreInformation relationship.

        MoreInformation: https://egeria-project.org/types/0/0019-More-Information/

        Parameters
        ----------
        more_info_guid: str
            - identity of the element that provides more information
        element_guid: str
            - the identity of the element to update
        body: dict | NewRelationshipRequestBody, optional
            - structure containing relationship information - see Notes

        """

        return run_sync(
            self._async_add_more_information(
                more_info_guid,
                element_guid,
                body
            )
        )

    async def _async_remove_more_information(
            self,
            more_info_guid: str,
            element_guid: str,
            body: Optional[dict | DeleteRelationshipRequestBody] = None,
    ) -> None:
        """
        Remove the MoreInformation relationship between an element and its more-information resource. Async version.

        MoreInformation: https://egeria-project.org/types/0/0019-More-Information/

        Parameters
        ----------
        more_info_guid: str
            - identity of the element that provides more information
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteRelationshipRequestBody, optional
            - structure request information

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        """

        url = f"{self.classification_command_root}/elements/{element_guid}/more-information/{more_info_guid}/detach"

        await self._async_delete_relationship_request(url, body_slimmer(body))

    def remove_more_information(
            self,
            more_info_guid: str,
            element_guid: str,
            body: dict | DeleteRelationshipRequestBody = None,
    ) -> None:
        """
        Remove the MoreInformation relationship between an element and its more-information resource.

        MoreInformation: https://egeria-project.org/types/0/0019-More-Information/

        Parameters
        ----------
        more_info_guid: str
            - identity of the element that provides more information
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteRelationshipRequestBody, optional
            - structure request information

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        """

        run_sync(
            self._async_remove_more_information(more_info_guid, element_guid, body)
        )

    async def _async_assign_actor_to_element(
            self,
            element_guid: str,
            actor_guid: str,
            body: Optional[dict | NewRelationshipRequestBody] = None,
    ) -> str | None:
        """
        Attach an actor to an element. Async version.

        Assignments: https://egeria-project.org/types/1/0120-Assignment-Scopes/

        Parameters
        ----------
        element_guid: str
            - unique identifier of the element (project, product, etc.)
        actor_guid: str
            - unique identifier of the actor
        body: dict | NewRelationshipRequestBody, optional
            - properties for relationship request - see Notes

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
           "class" : "NewRelationshipRequestBody",
           "properties" : {},
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/assigned-to-actor/{actor_guid}/attach"
        )

        return await self._async_new_relationship_request(url, body=body)

    def assign_actor_to_element(
            self,
            element_guid: str,
            actor_guid: str,
            body: Optional[dict | NewRelationshipRequestBody] = None,
    ) -> str | None:
        """
        Attach an actor to an element.

        Assignments: https://egeria-project.org/types/1/0120-Assignment-Scopes/

        Parameters
        ----------
        element_guid: str
            - unique identifier of the element (project, product, etc.)
        actor_guid: str
            - unique identifier of the actor
        body: dict | NewRelationshipRequestBody, optional
            - properties for relationship request - see Notes

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
           "class" : "NewRelationshipRequestBody",
           "properties" : {},
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}"
        }

        """

        return run_sync(
            self._async_assign_actor_to_element(
                element_guid,
                actor_guid,
                body,
            )
        )

    async def _async_unassign_actor_from_element(
            self,
            element_guid: str,
            actor_guid: str,
            body: Optional[dict | DeleteRelationshipRequestBody] = None,
            cascade_delete: bool = False,
    ) -> None:
        """
        Detach an actor from an element. Async version.

        Assignments: https://egeria-project.org/types/1/0120-Assignment-Scopes/

        Parameters
        ----------
        element_guid: str
            - unique identifier of the element (project, product, etc.)
        actor_guid: str
            - unique identifier of the actor
        body: dict | DeleteRelationshipRequestBody, optional
            - properties for relationship request - see Notes
        cascade_delete: bool, default = False
            - cascade the deletion through related elements

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
           "class" : "DeleteRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/assigned-to-actor/{actor_guid}/detach"
        )

        await self._async_delete_relationship_request(url, body, cascade_delete=cascade_delete)

    def unassign_actor_from_element(
            self,
            element_guid: str,
            actor_guid: str,
            body: Optional[dict | DeleteRelationshipRequestBody] = None,
            cascade_delete: bool = False,
    ) -> None:
        """
        Detach an actor from an element.

        Assignments: https://egeria-project.org/types/1/0120-Assignment-Scopes/

        Parameters
        ----------
        element_guid: str
            - unique identifier of the element (project, product, etc.)
        actor_guid: str
            - unique identifier of the actor
        body: dict | DeleteRelationshipRequestBody, optional
            - properties for relationship request - see Notes
        cascade_delete: bool, default = False
            - cascade the deletion through related elements

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
           "class" : "DeleteRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}"
        }

        """

        run_sync(
            self._async_unassign_actor_from_element(
                element_guid,
                actor_guid,
                body,
                cascade_delete,
            )
        )


    async def _async_add_certification_to_element(
            self,
            certification_type_guid: str,
            element_guid: str,
            body: Optional[dict | NewRelationshipRequestBody] = None,
    ) -> str:
        """
        Link an element to a certification type and include details of the certification in the relationship properties.
        The GUID returned is the identifier of the relationship. Async Version.

        Parameters
        ----------
        certification_type_guid: str
            - identity of the governance certification to add
        element_guid: str
            - the identity of the element to update
        body: dict | NewRelationshipRequestBody, optional
            - structure containing certification information - see Notes

        Returns
        -------
        GUID of the certification.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:
        {
           "class" : "NewRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}",
           "properties": {
              "class" : "LicenseProperties",
              "certificateId" : "",
              "startDate" : "{{$isoTimestamp}}",
              "endDate" : "{{$isoTimestamp}}",
              "conditions" : "",
              "certifiedBy" : "",
              "certifiedByTypeName" : "",
              "certifiedByPropertyName" : "",
              "custodian" : "",
              "custodianTypeName" : "",
              "custodianPropertyName" : "",
              "recipient" : "",
              "recipientTypeName" : "",
              "recipientPropertyName" : "",
              "notes" : ""
           }
        }

        """

        url = f"{self.classification_command_root}/elements/{element_guid}/certification-types/{certification_type_guid}/certify"

        response = await self._async_make_request("POST",url, body_slimmer(body))
        return response.json().get('guid','Relationship was not created')

    def add_certification_to_element(
            self,
            certification_type_guid: str,
            element_guid: str,
            body: Optional[dict | NewRelationshipRequestBody] = None,
    ) -> str:
        """
        Link an element to a certification type and include details of the certification in the relationship properties.
        The GUID returned is the identifier of the relationship. Async Version.

        Parameters
        ----------
        certification_type_guid: str
            - identity of the governance certification to add
        element_guid: str
            - the identity of the element to update
        body: dict | NewRelationshipRequestBody, optional
            - structure containing certification information - see Notes

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:
        {
           "class" : "NewRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}",
           "properties": {
              "class" : "certificationProperties",
              "certificationId" : "",
              "startDate" : "{{$isoTimestamp}}",
              "endDate" : "{{$isoTimestamp}}",
              "conditions" : "",
              "certificationdBy" : "",
              "certificationdByTypeName" : "",
              "certificationdByPropertyName" : "",
              "custodian" : "",
              "custodianTypeName" : "",
              "custodianPropertyName" : "",
              "certificatione" : "",
              "certificationeTypeName" : "",
              "certificationePropertyName" : "",
              "entitlements" : "",
              "restrictions" : "",
              "obligations" : "",
              "notes" : ""
           }
        }

        """

        response = run_sync(
            self._async_add_certification_to_element(certification_type_guid, element_guid, body)
        )
        return response

    async def _async_update_certification(
            self,
            certification_guid: str,
            body: Optional[dict | UpdateRelationshipRequestBody] = None,
    ) -> str:
        """
            Update the properties of a certification.  Remember to include the certificationId in the properties if the element has multiple
            certifications for the same certification type. Async version.

            Parameters
            ----------
            certification_guid: str
                - identity of the certification to update
            body: dict | UpdateRelationshipRequestBody, optional
                - structure containing certification information - see Notes

            Returns
            -------
            None

            Raises
            ------
            PyegeriaException

            Notes
            -----
            Sample body:
            {
               "class" : "UpdateRelationshipRequestBody",
               "externalSourceGUID": "Add guid here",
               "externalSourceName": "Add qualified name here",
               "forLineage": false,
               "forDuplicateProcessing": false,
               "effectiveTime" : "{{$isoTimestamp}}",
               "properties": {
                  "class" : "CertificationProperties",
                  "certificateId" : "",
                  "startDate" : "{{$isoTimestamp}}",
                  "endDate" : "{{$isoTimestamp}}",
                  "conditions" : "",
                  "certifiedBy" : "",
                  "certifiedByTypeName" : "",
                  "certifiedByPropertyName" : "",
                  "custodian" : "",
                  "custodianTypeName" : "",
                  "custodianPropertyName" : "",
                  "recipient" : "",
                  "recipientTypeName" : "",
                  "recipientPropertyName" : "",
                  "notes" : ""
               }
            }
            """

        url = f"{self.classification_command_root}/certifications/{certification_guid}/update"

        await self._async_update_relationship_request(url, None, body_slimmer(body))

    def update_certification(
            self,
            certification_guid: str,
            body: Optional[dict | UpdateRelationshipRequestBody] = None,
    ) -> str:
        """
            Update the properties of a certification.  Remember to include the certificationId in the properties if the element has multiple
            certifications for the same certification type.

            Parameters
            ----------
            certification_guid: str
                - identity of the certification to update
            body: dict | UpdateRelationshipRequestBody, optional
                - structure containing certification information - see Notes

            Returns
            -------
            None

            Raises
            ------
            PyegeriaException

            Notes
            -----
            Sample body:
            {
               "class" : "UpdateRelationshipRequestBody",
               "externalSourceGUID": "Add guid here",
               "externalSourceName": "Add qualified name here",
               "forLineage": false,
               "forDuplicateProcessing": false,
               "effectiveTime" : "{{$isoTimestamp}}",
               "properties": {
                  "class" : "CertificationProperties",
                  "certificateId" : "",
                  "startDate" : "{{$isoTimestamp}}",
                  "endDate" : "{{$isoTimestamp}}",
                  "conditions" : "",
                  "certifiedBy" : "",
                  "certifiedByTypeName" : "",
                  "certifiedByPropertyName" : "",
                  "custodian" : "",
                  "custodianTypeName" : "",
                  "custodianPropertyName" : "",
                  "recipient" : "",
                  "recipientTypeName" : "",
                  "recipientPropertyName" : "",
                  "notes" : ""
               }
            }
            """

        run_sync(
            self._async_update_certification(certification_guid, body)
        )


    async def _async_decertify_element(
            self,
            certification_guid,
            body: Optional[dict | DeleteRelationshipRequestBody] = None,
    ) -> None:
        """
        Remove the certification for an element. Async Version.

        Parameters
        ----------
        certification_guid: str
            - identity of the certification to remove.
        body: dict | DeleteRelationshipRequestBody, optional
            - structure request information

        Returns
        -------

        Raises
        ------
        PyegeriaException

        """

        url = f"{self.classification_command_root}/certifications/{certification_guid}/delete"
        await self._async_delete_relationship_request(url, body_slimmer(body))

    def decertify_element(
            self,
            certification_guid,
            body : dict | DeleteRelationshipRequestBody = None,
    ) -> None:
        """
        Remove the certification for an element.

        Parameters
        ----------
        certification_guid: str
            - identity of the cerrification to remove
        body: dict | DeleteRelationshipRequestBody, optional
            - structure request information

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        """

        run_sync(
            self._async_decertify_element(certification_guid, body)
        )

    async def _async_add_license_to_element(
            self,
            license_type_guid: str,
            element_guid: str,
            body: Optional[dict | NewRelationshipRequestBody] = None,
    ) -> str:
        """
        Link an element to a license type and include details of the license in the relationship properties.
        The GUID returned is the identifier of the relationship. Async Version.

        Parameters
        ----------
        license_type_guid: str
            - identity of the governance license to add
        element_guid: str
            - the identity of the element to update
        body: dict | NewRelationshipRequestBody, optional
            - structure containing license information - see Notes

        Returns
        -------
        Guid of the license.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:
        {
           "class" : "NewRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}",
           "properties": {
              "class" : "LicenseProperties",
              "licenseId" : "",
              "startDate" : "{{$isoTimestamp}}",
              "endDate" : "{{$isoTimestamp}}",
              "conditions" : "",
              "licensedBy" : "",
              "licensedByTypeName" : "",
              "licensedByPropertyName" : "",
              "custodian" : "",
              "custodianTypeName" : "",
              "custodianPropertyName" : "",
              "licensee" : "",
              "licenseeTypeName" : "",
              "licenseePropertyName" : "",
              "entitlements" : "",
              "restrictions" : "",
              "obligations" : "",
              "notes" : ""
           }
        }

        """

        url = f"{self.classification_command_root}/elements/{element_guid}/license-types/{license_type_guid}/license"

        response = await self._async_make_request("POST",url, body_slimmer(body))
        return response.json().get('guid','Relationship was not created')

    def add_license_to_element(
            self,
            license_type_guid: str,
            element_guid: str,
            body: Optional[dict | NewRelationshipRequestBody] = None,
    ) -> str:
        """
        Link an element to a license type and include details of the license in the relationship properties.
        The GUID returned is the identifier of the relationship.

        Parameters
        ----------
        license_type_guid: str
            - identity of the governance license to add
        element_guid: str
            - the identity of the element to update
        body: dict | NewRelationshipRequestBody, optional
            - structure containing license information - see Notes

        Returns
        -------
        GUID of the license.

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:
        {
           "class" : "NewRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}",
           "properties": {
              "class" : "LicenseProperties",
              "licenseId" : "",
              "startDate" : "{{$isoTimestamp}}",
              "endDate" : "{{$isoTimestamp}}",
              "conditions" : "",
              "licensedBy" : "",
              "licensedByTypeName" : "",
              "licensedByPropertyName" : "",
              "custodian" : "",
              "custodianTypeName" : "",
              "custodianPropertyName" : "",
              "licensee" : "",
              "licenseeTypeName" : "",
              "licenseePropertyName" : "",
              "entitlements" : "",
              "restrictions" : "",
              "obligations" : "",
              "notes" : ""
           }
        }

        """

        response = run_sync(
            self._async_add_license_to_element(license_type_guid, element_guid, body)
        )
        return response

    async def _async_update_license(
            self,
            license_guid: str,
            body: Optional[dict | UpdateRelationshipRequestBody] = None,
    ) -> str:
        """
       Update the properties of a license.  Remember to include the licenseId in the properties if the element has multiple
       licenses for the same license type. Async Version.

        Parameters
        ----------
        license_guid: str
            - identity of the license to update
        body: dict | UpdateRelationshipRequestBody, optional
            - structure containing license information - see Notes

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:
        {
           "class" : "UpdateRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}",
           "properties": {
              "class" : "LicenseProperties",
              "licenseId" : "",
              "startDate" : "{{$isoTimestamp}}",
              "endDate" : "{{$isoTimestamp}}",
              "conditions" : "",
              "licensedBy" : "",
              "licensedByTypeName" : "",
              "licensedByPropertyName" : "",
              "custodian" : "",
              "custodianTypeName" : "",
              "custodianPropertyName" : "",
              "licensee" : "",
              "licenseeTypeName" : "",
              "licenseePropertyName" : "",
              "entitlements" : "",
              "restrictions" : "",
              "obligations" : "",
              "notes" : ""
           }
        }

        """

        url = f"{self.classification_command_root}/licenses/{license_guid}/update"

        await self._async_update_relationship_request(url, None, body_slimmer(body))

    def update_license(
            self,
            license_guid: str,
            body: Optional[dict | UpdateRelationshipRequestBody] = None,
    ) -> str:
        """
       Update the properties of a license.  Remember to include the licenseId in the properties if the element has multiple
       licenses for the same license type.

        Parameters
        ----------
        license_guid: str
            - identity of the license to update
        body: dict | UpdateRelationshipRequestBody, optional
            - structure containing license information - see Notes

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:
        {
           "class" : "UpdateRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "{{$isoTimestamp}}",
           "properties": {
              "class" : "LicenseProperties",
              "licenseId" : "",
              "startDate" : "{{$isoTimestamp}}",
              "endDate" : "{{$isoTimestamp}}",
              "conditions" : "",
              "licensedBy" : "",
              "licensedByTypeName" : "",
              "licensedByPropertyName" : "",
              "custodian" : "",
              "custodianTypeName" : "",
              "custodianPropertyName" : "",
              "licensee" : "",
              "licenseeTypeName" : "",
              "licenseePropertyName" : "",
              "entitlements" : "",
              "restrictions" : "",
              "obligations" : "",
              "notes" : ""
           }
        }

        """

        run_sync(
            self._async_update_license(license_guid, body)
        )


    async def _async_unlicense_element(
            self,
            license_guid,
            body: Optional[dict | DeleteRelationshipRequestBody] = None,
    ) -> None:
        """
        Remove the licensed for an element. Async Version.

        licenses: https://egeria-project.org/types/1/0120-Assignment-licenses/

        Parameters
        ----------
        license_guid: str
            - identity of the license to remove.
        body: dict | DeleteRelationshipRequestBody, optional
            - structure request information

        Returns
        -------

        Raises
        ------
        PyegeriaException


        """

        url = f"{self.classification_command_root}/licenses/{license_guid}/delete"
        await self._async_delete_relationship_request(url, body_slimmer(body))

    def unlicense_element(
            self,
            license_guid,
            body : dict | DeleteRelationshipRequestBody = None,
    ) -> None:
        """
        Remove the licensed for an element.

        licenses: https://egeria-project.org/types/1/0120-Assignment-licenses/

        Parameters
        ----------
        license_guid: str
            - identity of the license to remove
        body: dict | DeleteRelationshipRequestBody, optional
            - structure request information

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        """

        run_sync(
            self._async_unlicense_element(license_guid, body)
        )




    async def _async_add_ownership_to_element(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Add the ownership classification for an element. Async version.

        Ownership: https://egeria-project.org/types/4/0445-Governance-Roles/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "OwnershipProperties",
               "owner" : "Add value here",
               "ownerTypeName" : "Add value here",
               "ownerPropertyName" : "Add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/ownership"
        )

        await self._async_new_classification_request(
            url, prop=["OwnershipProperties"], body=body
        )

    def add_ownership_to_element(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Add the ownership classification for an element.

        Ownership: https://egeria-project.org/types/4/0445-Governance-Roles/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "OwnershipProperties",
               "owner" : "Add value here",
               "ownerTypeName" : "Add value here",
               "ownerPropertyName" : "Add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_add_ownership_to_element(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_clear_ownership_from_element(
            self,
            element_guid: str,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
    ) -> None:
        """
        Remove the ownership classification from an element. Async version.

        Ownership: https://egeria-project.org/types/4/0445-Governance-Roles/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request
        body: dict | DeleteClassificationRequestBody, optional
            - the full request. If given, it replaces for_lineage, for_duplicate_processing and effective_time.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException


        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/ownership/remove"
            f""
        )

        if body is None:
            body = {"class": "DeleteClassificationRequestBody", "effectiveTime": effective_time,
                    "forLineage": for_lineage, "forDuplicateProcessing": for_duplicate_processing}

        await self._async_delete_classification_request(url, body)

    def clear_ownership_from_element(
            self,
            element_guid: str,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
    ) -> None:
        """
        Remove the ownership classification from an element.

        Ownership: https://egeria-project.org/types/4/0445-Governance-Roles/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request
        body: dict | DeleteClassificationRequestBody, optional
            - the full request. If given, it replaces for_lineage, for_duplicate_processing and effective_time.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException


        """

        run_sync(
            self._async_clear_ownership_from_element(element_guid, for_lineage, for_duplicate_processing,
                                                     effective_time, timeout, body)
        )

    @dynamic_catch
    async def _async_add_digital_resource_origin(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Add the digital resource origin classification for an element. Async Version.

        Origin: https://egeria-project.org/types/4/0440-Organizational-Controls/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "DigitalResourceOriginProperties",
               "organization" : "Add value here",
               "organizationPropertyName" : "Add value here",
               "businessCapability" : "Add value here",
               "businessCapabilityPropertyName" : "Add value here",
               "otherOriginValues" : {
                 "propertyName1" : "Add value here"
               }
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = f"{self.classification_command_root}/elements/{element_guid}/digital-resource-origin"
        await self._async_new_classification_request(
            url, prop=["DigitalResourceOriginProperties"], body=body
        )

    @dynamic_catch
    def add_digital_resource_origin(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Add the digital resource origin classification for an element.

        Origin: https://egeria-project.org/types/4/0440-Organizational-Controls/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "DigitalResourceOriginProperties",
               "organization" : "Add value here",
               "organizationPropertyName" : "Add value here",
               "businessCapability" : "Add value here",
               "businessCapabilityPropertyName" : "Add value here",
               "otherOriginValues" : {
                 "propertyName1" : "Add value here"
               }
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        run_sync(
            self._async_add_digital_resource_origin(
                element_guid,
                body,
                timeout,
            )
        )

    @dynamic_catch
    async def _async_clear_digital_resource_origin_from_element(
            self,
            element_guid: str,
            body: dict | DeleteClassificationRequestBody
    ) -> None:
        """
        Remove the digital resource classification from an element. Async version.

        Ownership: https://egeria-project.org/types/4/0445-Governance-Roles/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody
        - structure containing digital resource request - see Notes

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException


        """

        url = f"{self.classification_command_root}/elements/{element_guid}/digital-resource-origin/remove"

        await self._async_delete_classification_request(
             url, body
        )

    @dynamic_catch
    def clear_digital_resource_origin_from_element(
            self,
            element_guid: str,
            body: dict | DeleteClassificationRequestBody
    ) -> None:
        """
        Remove the digital resource classification from an element.

        Ownership: https://egeria-project.org/types/4/0445-Governance-Roles/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody
            - structure containing digital resource request - see Notes


        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        """

        run_sync(
            self._async_clear_digital_resource_origin_from_element(element_guid, body)
        )

    @dynamic_catch
    async def _async_add_zone_membership(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Add the zone membership classification for an element. Async version.

        Governance Zones: https://egeria-project.org/types/4/0424-Governance-Zones/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "ZoneMembershipProperties",
               "zoneMembership" : [ "quarantine", "sandbox" ]
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = f"{self.classification_command_root}/elements/{element_guid}/zone-membership"
        await self._async_new_classification_request(
            url, prop=["ZoneMembershipProperties"], body=body
        )

    @dynamic_catch
    def add_zone_membership(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Add the zone membership classification for an element.

        Governance Zones: https://egeria-project.org/types/4/0424-Governance-Zones/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "ZoneMembershipProperties",
               "zoneMembership" : [ "quarantine", "sandbox" ]
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_add_zone_membership(
                element_guid,
                body,
                timeout,
            )
        )

    @dynamic_catch
    async def _async_clear_zone_membership(
            self,
            element_guid: str,
            body: dict | DeleteClassificationRequestBody
    ) -> None:
        """
        Remove the zone membership classification from an element. Async version.

        Ownership: https://egeria-project.org/types/4/0424-Governance-Zones/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody
        - structure containing zone information - see Notes

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException


        """

        url = f"{self.classification_command_root}/elements/{element_guid}/zone-membership/remove"

        await self._async_delete_classification_request(
             url, body
        )

    @dynamic_catch
    def clear_zone_membership(
            self,
            element_guid: str,
            body: dict | DeleteClassificationRequestBody
    ) -> None:
        """
        Remove the zone membership classification from an element.

        Ownership: https://egeria-project.org/types/4/0424-Governance-Zones/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody
            - structure containing zone information - see Notes

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        """

        run_sync(
            self._async_clear_zone_membership(element_guid, body)
        )


    async def _async_set_retention_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Classify the element (typically an asset) to indicate how long the element (or associated resource)
        is to be retained by the organization. The policy to apply to the element/resource is captured by the
        retentionBasis property. The dates after which the element/resource is archived and then deleted are specified
        in the archiveAfter and deleteAfter properties respectively. Async version.

        NOTE (2026-08-02, resolved 2026-08-03): this call was previously rejected server-side
        regardless of what properties were supplied - `OMRS-REPOSITORY-400-028 A property called
        statusIdentifier has been proposed for a metadata instance of category ClassificationDef
        and type Retention; it is not supported for this type` - an Egeria-side Retention
        ClassificationDef registration gap, not a pyegeria bug (see BACKLOG.md in egeria-python
        for the investigation). Confirmed fixed server-side 2026-08-03: a live round-trip now
        persists correctly.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governed-Data-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "RetentionClassificationProperties",
               "retentionBasis" : "Add value here",
               "status" : "ACTIVE",
               "confidence" : 100,
               "associatedGUID" : "Add value here",
               "archiveAfter" : "isoTimestamp",
               "deleteAfter" : "isoTimestamp",
               "steward" : "Add value here",
               "stewardTypeName" : "Add value here",
               "stewardPropertyName" : "Add value here",
               "source" : "Add value here",
               "notes" : "Add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/retention"
        )

        # Egeria renamed the class RetentionProperties (main, 2026-10); it still accepts the old name,
        # which is the only one older servers know, so accept both (ISSUE-154).
        await self._async_new_classification_request(
            url, prop=["RetentionClassificationProperties", "RetentionProperties"], body=body
        )

    def set_retention_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Classify the element (typically an asset) to indicate how long the element (or associated resource)
        is to be retained by the organization. The policy to apply to the element/resource is captured by the
        retentionBasis property. The dates after which the element/resource is archived and then deleted are specified
        in the archiveAfter and deleteAfter properties respectively.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governed-Data-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "RetentionClassificationProperties",
               "retentionBasis" : "Add value here",
               "status" : "ACTIVE",
               "confidence" : 100,
               "associatedGUID" : "Add value here",
               "archiveAfter" : "isoTimestamp",
               "deleteAfter" : "isoTimestamp",
               "steward" : "Add value here",
               "stewardTypeName" : "Add value here",
               "stewardPropertyName" : "Add value here",
               "source" : "Add value here",
               "notes" : "Add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        run_sync(
            self._async_set_retention_classification(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_clear_retention_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the retention classification from the element.  This normally occurs when the organization has lost
        track of the level of retention to assign to the element. Async Version.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governance-Action-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
           - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/retention/remove"
            f""
        )

        if body is None:
            body = {"class": "DeleteClassificationRequestBody", "effectiveTime": effective_time, "forLineage": for_lineage,
                    "forDuplicateProcessing": for_duplicate_processing}

        await self._async_delete_classification_request(url, body)

    def clear_retention_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the retention classification from the element.  This normally occurs when the organization has lost
        track of the level of retention to assign to the element.

        Governance Action Classifications: https://egeria-project.org/types/4/0422-Governance-Action-Classifications/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        run_sync(
            self._async_clear_retention_classification(
                element_guid,
                body,
                for_lineage,
                for_duplicate_processing,
                effective_time,
                timeout,
            )
        )

    async def _async_set_governance_expectation(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Add the governance expectations classification to an element. Async version.

        Governance Rollout: https://egeria-project.org/types/4/0450-Governance-Rollout/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "GovernanceExpectationsProperties",
               "counts" : {
                 "countName1" : 23,
                 "countName2" : 42
               },
               "values" : {
                 "valueName1" : "Add string here",
                 "valueName2" : "Add string here"
               },
               "flags" : {
                 "flagName1" : true,
                 "flagName2" : false
               }
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/governance-expectations"
        )

        await self._async_new_classification_request(
            url, prop=["GovernanceExpectationsProperties"], body=body
        )

    def set_governance_expectation(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Add the governance expectations classification to an element.

        Governance Rollout: https://egeria-project.org/types/4/0450-Governance-Rollout/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "GovernanceExpectationsProperties",
               "counts" : {
                 "countName1" : 23,
                 "countName2" : 42
               },
               "values" : {
                 "valueName1" : "Add string here",
                 "valueName2" : "Add string here"
               },
               "flags" : {
                 "flagName1" : true,
                 "flagName2" : false
               }
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_set_governance_expectation(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_clear_governance_expectation(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the governance expectations classification from an element. Async version

        Governance Rollout: https://egeria-project.org/types/4/0450-Governance-Rollout/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
           - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/governance-expectations/remove"
            f""
        )

        if body is None:
            body = {"class": "DeleteClassificationRequestBody", "effectiveTime": effective_time, "forLineage": for_lineage,
                    "forDuplicateProcessing": for_duplicate_processing}

        await self._async_delete_classification_request(url, body)

    def clear_governance_expectation(
        self,
        element_guid: str,
        body: Optional[dict | DeleteClassificationRequestBody] = None,
        for_lineage: bool = False,
        for_duplicate_processing: bool = False,
        effective_time: Optional[str] = None,
        timeout: int = default_timeout,
    ) -> None:
        """
        Remove the governance expectations classification from an element.

        Governance Rollout: https://egeria-project.org/types/4/0450-Governance-Rollout/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
           - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """
        run_sync(
            self._async_clear_governance_expectation(
                element_guid,
                body,
                for_lineage,
                for_duplicate_processing,
                effective_time,
                timeout,
            )
        )

    async def _async_update_governance_expectation(
            self,
            element_guid: str,
            body: dict | UpdateClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Update the governance expectations classification to an element. Async version.

        Governance Rollout: https://egeria-project.org/types/4/0450-Governance-Rollout/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | UpdateClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "UpdateClassificationRequestBody",
           "mergeUpdate": true,
           "properties" : {
               "class" : "GovernanceExpectationsProperties",
               "counts" : {
                 "countName1" : 23,
                 "countName2" : 42
               },
               "values" : {
                 "valueName1" : "Add string here",
                 "valueName2" : "Add string here"
               },
               "flags" : {
                 "flagName1" : true,
                 "flagName2" : false
               }
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/governance-expectations/update"
        )

        await self._async_update_element_body_request(
            url, prop=["GovernanceExpectationsProperties"], body=body
        )

    def update_governance_expectation(
            self,
            element_guid: str,
            body: dict | UpdateClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Update the governance expectations classification to an element.

        Governance Rollout: https://egeria-project.org/types/4/0450-Governance-Rollout/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | UpdateClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "UpdateClassificationRequestBody",
           "mergeUpdate": true,
           "properties" : {
               "class" : "GovernanceExpectationsProperties",
               "counts" : {
                 "countName1" : 23,
                 "countName2" : 42
               },
               "values" : {
                 "valueName1" : "Add string here",
                 "valueName2" : "Add string here"
               },
               "flags" : {
                 "flagName1" : true,
                 "flagName2" : false
               }
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_update_governance_expectation(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_add_governance_measurements(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Add the governance measurements classification to an element. Async version.

        Governance Rollout: https://egeria-project.org/types/4/0450-Governance-Rollout/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "GovernanceMeasurementsProperties",
               "dataCollectionStartTime" : "isoTimestamp",
               "dataCollectionEndTime" : "isoTimestamp",
               "counts" : {
                 "countName1" : 23,
                 "countName2" : 42
               },
               "values" : {
                 "valueName1" : "Add string here",
                 "valueName2" : "Add string here"
               },
               "flags" : {
                 "flagName1" : true,
                 "flagName2" : false
               }
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/governance-measurements"
        )

        await self._async_new_classification_request(
            url, prop=["GovernanceMeasurementsProperties"], body=body
        )

    def add_governance_measurements(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Add the governance measurements classification to an element.

        Governance Rollout: https://egeria-project.org/types/4/0450-Governance-Rollout/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "GovernanceMeasurementsProperties",
               "dataCollectionStartTime" : "isoTimestamp",
               "dataCollectionEndTime" : "isoTimestamp",
               "counts" : {
                 "countName1" : 23,
                 "countName2" : 42
               },
               "values" : {
                 "valueName1" : "Add string here",
                 "valueName2" : "Add string here"
               },
               "flags" : {
                 "flagName1" : true,
                 "flagName2" : false
               }
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_add_governance_measurements(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_update_governance_measurements(
            self,
            element_guid: str,
            body: dict | UpdateClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Update the governance measurements classification to an element. Async version.

        Governance Rollout: https://egeria-project.org/types/4/0450-Governance-Rollout/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | UpdateClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "UpdateClassificationRequestBody",
           "mergeUpdate" : true,
           "properties" : {
               "class" : "GovernanceMeasurementsProperties",
               "dataCollectionStartTime" : "isoTimestamp",
               "dataCollectionEndTime" : "isoTimestamp",
               "counts" : {
                 "countName1" : 23,
                 "countName2" : 42
               },
               "values" : {
                 "valueName1" : "Add string here",
                 "valueName2" : "Add string here"
               },
               "flags" : {
                 "flagName1" : true,
                 "flagName2" : false
               }
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/governance-measurements/update"
        )

        await self._async_update_element_body_request(
            url, prop=["GovernanceMeasurementsProperties"], body=body
        )

    def update_governance_measurements(
            self,
            element_guid: str,
            body: dict | UpdateClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Update the governance measurements classification to an element.

        Governance Rollout: https://egeria-project.org/types/4/0450-Governance-Rollout/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | UpdateClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "UpdateClassificationRequestBody",
           "mergeUpdate" : true,
           "properties" : {
               "class" : "GovernanceMeasurementsProperties",
               "dataCollectionStartTime" : "isoTimestamp",
               "dataCollectionEndTime" : "isoTimestamp",
               "counts" : {
                 "countName1" : 23,
                 "countName2" : 42
               },
               "values" : {
                 "valueName1" : "Add string here",
                 "valueName2" : "Add string here"
               },
               "flags" : {
                 "flagName1" : true,
                 "flagName2" : false
               }
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_update_governance_measurements(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_clear_governance_measurements(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the governance measurements classification from an element. Async version.

        Governance Rollout: https://egeria-project.org/types/4/0450-Governance-Rollout/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default = False
            - determines if elements classified as Memento should be returned
        for_duplicate_processing: bool, default = False
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
           - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/governance-measurements/remove"
        )

        if body is None:
            body = {
                "class": "DeleteClassificationRequestBody",
                "forLineage": for_lineage,
                "forDuplicateProcessing": for_duplicate_processing,
                "effectiveTime": effective_time
            }

        await self._async_delete_classification_request(url, body)

    def clear_governance_measurements(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the governance measurements classification from an element.

        Governance Rollout: https://egeria-project.org/types/4/0450-Governance-Rollout/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default = False
        for_duplicate_processing: bool, default = False
        effective_time: str, default = None
        timeout: int, default = default_timeout

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        run_sync(
            self._async_clear_governance_measurements(
                element_guid,
                body,
                for_lineage,
                for_duplicate_processing,
                effective_time,
                timeout,
            )
        )

    async def _async_add_data_scope(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Add the data scope classification to an element. Async version.

        Data Scope: https://egeria-project.org/types/2/0210-Data-Stores/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "DataScopeProperties",
               "dataCollectionStartTime" : "isoTimestamp",
               "dataCollectionEndTime" : "isoTimestamp",
               "dataValidityStartTime" : "isoTimestamp",
               "dataValidityEndTime" : "isoTimestamp",
               "dataCoverageStartTime" : "isoTimestamp",
               "dataCoverageEndTime" : "isoTimestamp",
               "minLongitude" : 0,
               "minLatitude" : 0,
               "maxLongitude" : 0,
               "maxLatitude" : 0,
               "minHeight" : 0,
               "maxHeight" : 0,
               "scopeElements" : {},
               "additionalProperties" : {}
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/data-scope"
        )

        await self._async_new_classification_request(
            url, prop=["DataScopeProperties"], body=body
        )

    def add_data_scope(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Add the data scope classification to an element.

        Data Scope: https://egeria-project.org/types/2/0210-Data-Stores/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "DataScopeProperties",
               "dataCollectionStartTime" : "isoTimestamp",
               "dataCollectionEndTime" : "isoTimestamp",
               "dataValidityStartTime" : "isoTimestamp",
               "dataValidityEndTime" : "isoTimestamp",
               "dataCoverageStartTime" : "isoTimestamp",
               "dataCoverageEndTime" : "isoTimestamp",
               "minLongitude" : 0,
               "minLatitude" : 0,
               "maxLongitude" : 0,
               "maxLatitude" : 0,
               "minHeight" : 0,
               "maxHeight" : 0,
               "scopeElements" : {},
               "additionalProperties" : {}
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_add_data_scope(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_update_data_scope(
            self,
            element_guid: str,
            body: dict | UpdateClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Update the data scope classification to an element. Async version.

        Data Scope: https://egeria-project.org/types/2/0210-Data-Stores/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | UpdateClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "UpdateClassificationRequestBody",
           "mergeUpdate" : true,
           "properties" : {
               "class" : "DataScopeProperties",
               "dataCollectionStartTime" : "isoTimestamp",
               "dataCollectionEndTime" : "isoTimestamp",
               "dataValidityStartTime" : "isoTimestamp",
               "dataValidityEndTime" : "isoTimestamp",
               "dataCoverageStartTime" : "isoTimestamp",
               "dataCoverageEndTime" : "isoTimestamp",
               "minLongitude" : 0,
               "minLatitude" : 0,
               "maxLongitude" : 0,
               "maxLatitude" : 0,
               "minHeight" : 0,
               "maxHeight" : 0,
               "scopeElements" : {
                   "add scope element name" : "add scope element GUID"
               },
               "additionalProperties" : {
                   "property1" : "propertyValue1",
                   "property2" : "propertyValue2"
               }
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/data-scope/update"
        )

        await self._async_update_element_body_request(
            url, prop=["DataScopeProperties"], body=body
        )

    def update_data_scope(
            self,
            element_guid: str,
            body: dict | UpdateClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Update the data scope classification to an element.

        Data Scope: https://egeria-project.org/types/2/0210-Data-Stores/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | UpdateClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "UpdateClassificationRequestBody",
           "mergeUpdate" : true,
           "properties" : {
               "class" : "DataScopeProperties",
               "dataCollectionStartTime" : "isoTimestamp",
               "dataCollectionEndTime" : "isoTimestamp",
               "dataValidityStartTime" : "isoTimestamp",
               "dataValidityEndTime" : "isoTimestamp",
               "dataCoverageStartTime" : "isoTimestamp",
               "dataCoverageEndTime" : "isoTimestamp",
               "minLongitude" : 0,
               "minLatitude" : 0,
               "maxLongitude" : 0,
               "maxLatitude" : 0,
               "minHeight" : 0,
               "maxHeight" : 0,
               "scopeElements" : {
                   "add scope element name" : "add scope element GUID"
               },
               "additionalProperties" : {
                   "property1" : "propertyValue1",
                   "property2" : "propertyValue2"
               }
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_update_data_scope(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_clear_data_scope(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the data scope classification from an element. Async version.

        Data Scope: https://egeria-project.org/types/2/0210-Data-Stores/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default = False
            - determines if elements classified as Memento should be returned
        for_duplicate_processing: bool, default = False
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
           - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/data-scope/remove"
        )

        if body is None:
            body = {
                "class": "DeleteClassificationRequestBody",
                "forLineage": for_lineage,
                "forDuplicateProcessing": for_duplicate_processing,
                "effectiveTime": effective_time
            }

        await self._async_delete_classification_request(url, body)

    def clear_data_scope(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the data scope classification from an element.

        Data Scope: https://egeria-project.org/types/2/0210-Data-Stores/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default = False
        for_duplicate_processing: bool, default = False
        effective_time: str, default = None
        timeout: int, default = default_timeout

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        run_sync(
            self._async_clear_data_scope(
                element_guid,
                body,
                for_lineage,
                for_duplicate_processing,
                effective_time,
                timeout,
            )
        )

    async def _async_set_security_tags_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Add or replace the security tags for an element. Async version.

        Security Tags: https://egeria-project.org/types/4/0423-Security-Definitions/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "SecurityTagsProperties",
               "securityLabels" : [ "Label1", "Label2" ],
               "securityProperties" : {
                   "propertyName1" : "add property value here",
                   "propertyName2" : "add property value here"
               },
               "accessGroups" : {
                   "groupName1" : [ "operation1", "operation2" ],
                   "groupName2" : [ "operation1", "operation3" ]
               }
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/security-tags"
        )

        await self._async_new_classification_request(
            url, prop=["SecurityTagsProperties"], body=body
        )

    def set_security_tags_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Add or replace the security tags for an element.

        Security Tags: https://egeria-project.org/types/4/0423-Security-Definitions/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "SecurityTagsProperties",
               "securityLabels" : [ "Label1", "Label2" ],
               "securityProperties" : {
                   "propertyName1" : "add property value here",
                   "propertyName2" : "add property value here"
               },
               "accessGroups" : {
                   "groupName1" : [ "operation1", "operation2" ],
                   "groupName2" : [ "operation1", "operation3" ]
               }
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_set_security_tags_classification(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_clear_security_tags_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the security-tags classification from the element. Async version.

        Security Tags: https://egeria-project.org/types/4/0423-Security-Definitions/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
           None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/security-tags/remove"
            f""
        )

        if body is None:
            body = {"class": "DeleteClassificationRequestBody", "effectiveTime": effective_time, "forLineage": for_lineage,
                    "forDuplicateProcessing": for_duplicate_processing}

        await self._async_delete_classification_request(url, body)

    def clear_security_tags_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the security-tags classification from the element.

        Security Tags: https://egeria-project.org/types/4/0423-Security-Definitions/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
           - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
           None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        run_sync(
            self._async_clear_security_tags_classification(
                element_guid,
                body,
                for_lineage,
                for_duplicate_processing,
                effective_time,
                timeout,
            )
        )

    async def _async_set_accounting_codes_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Add or replace the accounting codes for an element. Async version.

        Accounting Codes: https://egeria-project.org/types/7/0715-Digital-Business/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "AccountingCodesProperties",
               "accountingCode" : "Add accounting code here",
               "description" : "Add description here",
               "accountingCodeList" : [ "Code1", "Code2" ],
               "accountingCodeMap" : {
                   "name1" : "code1",
                   "name2" : "code2"
               }
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/accounting-codes"
        )

        await self._async_new_classification_request(
            url, prop=["AccountingCodesProperties"], body=body
        )

    def set_accounting_codes_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Add or replace the accounting codes for an element.

        Accounting Codes: https://egeria-project.org/types/7/0715-Digital-Business/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "AccountingCodesProperties",
               "accountingCode" : "Add accounting code here",
               "description" : "Add description here",
               "accountingCodeList" : [ "Code1", "Code2" ],
               "accountingCodeMap" : {
                   "name1" : "code1",
                   "name2" : "code2"
               }
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_set_accounting_codes_classification(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_clear_accounting_codes_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the accounting-codes classification from the element. Async version.

        Accounting Codes: https://egeria-project.org/types/7/0715-Digital-Business/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
           None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/accounting-codes/remove"
        )

        if body is None:
            body = {"class": "DeleteClassificationRequestBody", "effectiveTime": effective_time, "forLineage": for_lineage,
                    "forDuplicateProcessing": for_duplicate_processing}

        await self._async_delete_classification_request(url, body)

    def clear_accounting_codes_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the accounting-codes classification from the element.

        Accounting Codes: https://egeria-project.org/types/7/0715-Digital-Business/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
           - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
           None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        run_sync(
            self._async_clear_accounting_codes_classification(
                element_guid,
                body,
                for_lineage,
                for_duplicate_processing,
                effective_time,
                timeout,
            )
        )

    async def _async_add_search_keyword_to_element(
            self,
            element_guid: str,
            body: dict | NewAttachmentRequestBody,
            timeout: int = default_timeout,
    ) -> str:
        """
        Creates a search keyword and attaches it to an element. Async version.

        Search keyword: https://egeria-project.org/concepts/search-keyword/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewAttachmentRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        str
            - the guid of the new search keyword

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
          "class" : "NewAttachmentRequestBody",
          "properties" : {
            "class" : "SearchKeywordProperties",
            "displayName" : "myKeyword",
            "description" : "Add search keyword text here"
          }
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/search-keywords"
        )

        return await self._async_create_attachment_body_request(
            url, prop=["SearchKeywordProperties"], body=body
        )

    def add_search_keyword_to_element(
            self,
            element_guid: str,
            body: dict | NewAttachmentRequestBody,
            timeout: int = default_timeout,
    ) -> str:
        """
        Creates a search keyword and attaches it to an element.

        Search keyword: https://egeria-project.org/concepts/search-keyword/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewAttachmentRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        str
            - the guid of the new search keyword

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
          "class" : "NewAttachmentRequestBody",
          "properties" : {
            "class" : "SearchKeywordProperties",
            "displayName" : "myKeyword",
            "description" : "Add search keyword text here"
          }
        }
        """

        return run_sync(
            self._async_add_search_keyword_to_element(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_update_search_keyword(
            self,
            search_keyword_guid: str,
            body: dict | UpdateElementRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Update an existing search keyword. Async version.

        Search keyword: https://egeria-project.org/concepts/search-keyword/

        Parameters
        ----------
        search_keyword_guid: str
            - the identity of the search keyword to update
        body: dict | UpdateElementRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
          "class" : "UpdateElementRequestBody",
          "mergeUpdate": true,
          "properties" : {
            "class" : "SearchKeywordProperties",
            "displayName" : "myKeyword",
            "description" : "Add search keyword text here"
          }
        }
        """

        url = (
            f"{self.classification_command_root}/search-keywords/{search_keyword_guid}/update"
        )

        await self._async_update_element_body_request(
            url, prop=["SearchKeywordProperties"], body=body
        )

    def update_search_keyword(
            self,
            search_keyword_guid: str,
            body: dict | UpdateElementRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Update an existing search keyword.

        Search keyword: https://egeria-project.org/concepts/search-keyword/

        Parameters
        ----------
        search_keyword_guid: str
            - the identity of the search keyword to update
        body: dict | UpdateElementRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
          "class" : "UpdateElementRequestBody",
          "mergeUpdate": true,
          "properties" : {
            "class" : "SearchKeywordProperties",
            "displayName" : "myKeyword",
            "description" : "Add search keyword text here"
          }
        }
        """

        run_sync(
            self._async_update_search_keyword(
                search_keyword_guid,
                body,
                timeout,
            )
        )

    async def _async_remove_search_keyword_from_element(
            self,
            search_keyword_guid: str,
            timeout: int = default_timeout,
    ) -> None:
        """
        Removes a search keyword added to the element by this user.
        This deletes the link to the search keyword and the search keyword itself.
        Async version.

        Search keyword: https://egeria-project.org/concepts/search-keyword/

        Parameters
        ----------
        search_keyword_guid: str
            - the identity of the search keyword to remove

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
        """

        url = (
            f"{self.classification_command_root}/search-keywords/{search_keyword_guid}/remove"
        )

        await self._async_delete_element_request(url)

    def remove_search_keyword_from_element(
            self,
            search_keyword_guid: str,
            timeout: int = default_timeout,
    ) -> None:
        """
        Removes a search keyword added to the element by this user.
        This deletes the link to the search keyword and the search keyword itself.

        Search keyword: https://egeria-project.org/concepts/search-keyword/

        Parameters
        ----------
        search_keyword_guid: str
            - the identity of the search keyword to remove

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
        """

        run_sync(
            self._async_remove_search_keyword_from_element(
                search_keyword_guid,
                timeout,
            )
        )

    async def _async_set_known_duplicate_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Classify the element to indicate that is has one or more duplicate in the open metadata ecosystem.
        Async version.

        Duplicate Management: https://egeria-project.org/features/duplicate-management/overview

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "KnownDuplicateProperties"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/known-duplicate"
        )

        await self._async_new_classification_request(
            url, prop=["KnownDuplicateProperties"], body=body
        )

    def set_known_duplicate_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Classify the element to indicate that is has one or more duplicate in the open metadata ecosystem.

        Duplicate Management: https://egeria-project.org/features/duplicate-management/overview

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "KnownDuplicateProperties"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_set_known_duplicate_classification(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_clear_known_duplicate_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the KnownDuplicate classification from the element. Async version.

        Duplicate Management: https://egeria-project.org/features/duplicate-management/overview

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default = False
        for_duplicate_processing: bool, default = False
        effective_time: str, default = None
        timeout: int, default = default_timeout

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/known-duplicate/remove"
        )

        if body is None:
            body = {
                "class": "DeleteClassificationRequestBody",
                "forLineage": for_lineage,
                "forDuplicateProcessing": for_duplicate_processing,
                "effectiveTime": effective_time
            }

        await self._async_delete_classification_request(url, body)

    def clear_known_duplicate_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the KnownDuplicate classification from the element.

        Duplicate Management: https://egeria-project.org/features/duplicate-management/overview

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default = False
        for_duplicate_processing: bool, default = False
        effective_time: str, default = None
        timeout: int, default = default_timeout

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }

        """

        run_sync(
            self._async_clear_known_duplicate_classification(
                element_guid,
                body,
                for_lineage,
                for_duplicate_processing,
                effective_time,
                timeout,
            )
        )

    async def _async_link_elements_as_peer_duplicates(
            self,
            element_guid: str,
            peer_duplicate_guid: str,
            body: dict | NewRelationshipRequestBody,
            timeout: int = default_timeout,
    ) -> str:
        """
        Create a PeerDuplicateLink relationship between two elements that shows they represent the same 'thing'.
        Async version.

        Duplicate Management: https://egeria-project.org/features/duplicate-management/overview

        Parameters
        ----------
        element_guid: str
            - the identity of the first element
        peer_duplicate_guid: str
            - the identity of the peer duplicate element
        body: dict | NewRelationshipRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        str
            - the guid of the new relationship

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewRelationshipRequestBody",
           "properties" : {
             "class": "PeerDuplicateLinkProperties",
             "statusIdentifier" : 0,
             "steward" : "Add value here",
             "stewardTypeName" : "Add value here",
             "stewardPropertyName" : "Add value here",
             "source" : "Add value here",
             "notes" : "Add value here"
          },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/related-elements/{element_guid}/peer-duplicate/{peer_duplicate_guid}/attach"
        )

        return await self._async_new_relationship_request(
            url, prop=["PeerDuplicateLinkProperties"], body=body
        )

    def link_elements_as_peer_duplicates(
            self,
            element_guid: str,
            peer_duplicate_guid: str,
            body: dict | NewRelationshipRequestBody,
            timeout: int = default_timeout,
    ) -> str:
        """
        Create a PeerDuplicateLink relationship between two elements that shows they represent the same 'thing'.

        Duplicate Management: https://egeria-project.org/features/duplicate-management/overview

        Parameters
        ----------
        element_guid: str
            - the identity of the first element
        peer_duplicate_guid: str
            - the identity of the peer duplicate element
        body: dict | NewRelationshipRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        str
            - the guid of the new relationship

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewRelationshipRequestBody",
           "properties" : {
             "class": "PeerDuplicateLinkProperties",
             "statusIdentifier" : 0,
             "steward" : "Add value here",
             "stewardTypeName" : "Add value here",
             "stewardPropertyName" : "Add value here",
             "source" : "Add value here",
             "notes" : "Add value here"
          },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        return run_sync(
            self._async_link_elements_as_peer_duplicates(
                element_guid,
                peer_duplicate_guid,
                body,
                timeout,
            )
        )

    async def _async_unlink_elements_as_peer_duplicates(
            self,
            element_guid: str,
            peer_duplicate_guid: str,
            body: dict | DeleteRelationshipRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the PeerDuplicateLink a relationship between two elements that showed they represent the same 'thing'.
        Async version.

        Duplicate Management: https://egeria-project.org/features/duplicate-management/overview

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        peer_duplicate_guid: str
            - the identity of the peer duplicate element
        body: dict | DeleteRelationshipRequestBody
            - a dictionary or Pydantic model containing the properties for the request - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/related-elements/{element_guid}/peer-duplicate/{peer_duplicate_guid}/detach"
        )

        await self._async_delete_relationship_request(url, body)

    def unlink_elements_as_peer_duplicates(
            self,
            element_guid: str,
            peer_duplicate_guid: str,
            body: dict | DeleteRelationshipRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the PeerDuplicateLink a relationship between two elements that showed they represent the same 'thing'.

        Duplicate Management: https://egeria-project.org/features/duplicate-management/overview

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        peer_duplicate_guid: str
            - the identity of the peer duplicate element
        body: dict | DeleteRelationshipRequestBody
            - a dictionary or Pydantic model containing the properties for the request - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_unlink_elements_as_peer_duplicates(
                element_guid,
                peer_duplicate_guid,
                body,
                timeout,
            )
        )

    async def _async_set_consolidated_duplicate_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Classify the element to indicate that it is derived from one or more duplicates in the open metadata ecosystem.
        Async version.

        Duplicate Management: https://egeria-project.org/features/duplicate-management/overview

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "ConsolidatedDuplicateProperties",
               "statusIdentifier" : 0,
               "steward" : "Add value here",
               "stewardTypeName" : "Add value here",
               "stewardPropertyName" : "Add value here",
               "source" : "Add value here",
               "notes" : "Add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/consolidated-duplicate"
        )

        await self._async_new_classification_request(
            url, prop=["ConsolidatedDuplicateProperties"], body=body
        )

    def set_consolidated_duplicate_classification(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Classify the element to indicate that it is derived from one or more duplicates in the open metadata ecosystem.

        Duplicate Management: https://egeria-project.org/features/duplicate-management/overview

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "ConsolidatedDuplicateProperties",
               "statusIdentifier" : 0,
               "steward" : "Add value here",
               "stewardTypeName" : "Add value here",
               "stewardPropertyName" : "Add value here",
               "source" : "Add value here",
               "notes" : "Add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_set_consolidated_duplicate_classification(
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_clear_consolidated_duplicate_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the ConsolidatedDuplicate classification from the element. Async version.

        Duplicate Management: https://egeria-project.org/features/duplicate-management/overview

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default = False
        for_duplicate_processing: bool, default = False
        effective_time: str, default = None
        timeout: int, default = default_timeout

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/consolidated-duplicate/remove"
        )

        if body is None:
            body = {
                "class": "DeleteClassificationRequestBody",
                "forLineage": for_lineage,
                "forDuplicateProcessing": for_duplicate_processing,
                "effectiveTime": effective_time
            }

        await self._async_delete_classification_request(url, body)

    def clear_consolidated_duplicate_classification(
            self,
            element_guid: str,
            body: Optional[dict | DeleteClassificationRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the ConsolidatedDuplicate classification from the element.

        Duplicate Management: https://egeria-project.org/features/duplicate-management/overview

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | DeleteClassificationRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default = False
        for_duplicate_processing: bool, default = False
        effective_time: str, default = None
        timeout: int, default = default_timeout

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteClassificationRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_clear_consolidated_duplicate_classification(
                element_guid,
                body,
                for_lineage,
                for_duplicate_processing,
                effective_time,
                timeout,
            )
        )

    async def _async_link_consolidated_duplicate_to_source(
            self,
            element_guid: str,
            source_element_guid: str,
            body: dict | NewRelationshipRequestBody,
            timeout: int = default_timeout,
    ) -> str:
        """
        Create a relationship between two elements that shows that one is a combination of
        a number of duplicates, and it should be used instead. Async version.

        Duplicate Management: https://egeria-project.org/features/duplicate-management/overview

        Parameters
        ----------
        element_guid: str
            - the identity of the consolidated duplicate element
        source_element_guid: str
            - the identity of the source element
        body: dict | NewRelationshipRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        str
            - the guid of the new relationship

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewRelationshipRequestBody",
           "properties" : {
             "class": "ConsolidatedDuplicateLinkProperties"
          },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/related-elements/{element_guid}/consolidated-duplicate-source/{source_element_guid}/attach"
        )

        return await self._async_new_relationship_request(
            url, prop=["ConsolidatedDuplicateLinkProperties"], body=body
        )

    def link_consolidated_duplicate_to_source(
            self,
            element_guid: str,
            source_element_guid: str,
            body: dict | NewRelationshipRequestBody,
            timeout: int = default_timeout,
    ) -> str:
        """
        Create a relationship between two elements that shows that one is a combination of
        a number of duplicates, and it should be used instead.

        Duplicate Management: https://egeria-project.org/features/duplicate-management/overview

        Parameters
        ----------
        element_guid: str
            - the identity of the consolidated duplicate element
        source_element_guid: str
            - the identity of the source element
        body: dict | NewRelationshipRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        str
            - the guid of the new relationship

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewRelationshipRequestBody",
           "properties" : {
             "class": "ConsolidatedDuplicateLinkProperties"
          },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        return run_sync(
            self._async_link_consolidated_duplicate_to_source(
                element_guid,
                source_element_guid,
                body,
                timeout,
            )
        )

    async def _async_unlink_consolidated_duplicate_from_source_element(
            self,
            element_guid: str,
            source_element_guid: str,
            body: dict | DeleteRelationshipRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the ConsolidatedDuplicateLink relationship between two elements that showed they represent
        the same "thing". Async version.

        Duplicate Management: https://egeria-project.org/features/duplicate-management/overview

        Parameters
        ----------
        element_guid: str
            - the identity of the source element
        source_element_guid: str
            - the identity of the source element
        body: dict | DeleteRelationshipRequestBody
            - a dictionary or Pydantic model containing the properties for the request - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/related-elements/{element_guid}/consolidated-duplicate-source/{source_element_guid}/detach"
        )

        await self._async_delete_relationship_request(url, body)

    def unlink_consolidated_duplicate_from_source_element(
            self,
            element_guid: str,
            source_element_guid: str,
            body: dict | DeleteRelationshipRequestBody,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the ConsolidatedDuplicateLink relationship between two elements that showed they represent the same "thing".

        Duplicate Management: https://egeria-project.org/features/duplicate-management/overview

        Parameters
        ----------
        element_guid: str
            - the identity of the consolidated duplicate element
        source_element_guid: str
            - the identity of the source element
        body: dict | DeleteRelationshipRequestBody
            - a dictionary or Pydantic model containing the properties for the request - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_unlink_consolidated_duplicate_from_source_element(
                element_guid,
                source_element_guid,
                body,
                timeout,
            )
        )


    async def _async_setup_semantic_assignment(
            self,
            glossary_term_guid: str,
            element_guid: str,
            body: dict | NewRelationshipRequestBody,
            timeout: int = default_timeout,
    ) -> str:
        """
        Create a semantic assignment relationship between a glossary term and an element (normally a schema attribute,
        data field or asset). This relationship indicates that the data associated with the element meaning matches
        the description in the glossary term. Async version.

        Semantic Assignments: https://egeria-project.org/types/3/0370-Semantic-Assignment/

        Parameters
        ----------
        glossary_term_guid: str
            - the identity of the glossary term
        element_guid: str
            - the identity of the element to be linked
        body: dict | NewRelationshipRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        str
            - the guid of the new relationship

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewRelationshipRequestBody",
           "properties" : {
             "class": "SemanticAssignmentProperties",
             "expression" : "add value here",
             "description" : "add value here",
             "termAssignmentStatus" : "VALIDATED",
             "confidence" : 100,
             "steward" : "add value here",
             "source" : "add value here"
          },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/semantic-assignment/terms/{glossary_term_guid}/attach"
        )

        return await self._async_new_relationship_request(
            url, prop=["SemanticAssignmentProperties"], body=body
        )

    def setup_semantic_assignment(
            self,
            glossary_term_guid: str,
            element_guid: str,
            body: dict | NewRelationshipRequestBody,
            timeout: int = default_timeout,
    ) -> str:
        """
        Create a semantic assignment relationship between a glossary term and an element (normally a schema attribute,
        data field or asset). This relationship indicates that the data associated with the element meaning matches
        the description in the glossary term.

        Semantic Assignments: https://egeria-project.org/types/3/0370-Semantic-Assignment/

        Parameters
        ----------
        glossary_term_guid: str
            - the identity of the glossary term
        element_guid: str
            - the identity of the element to be linked
        body: dict | NewRelationshipRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        str
            - the guid of the new relationship

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewRelationshipRequestBody",
           "properties" : {
             "class": "SemanticAssignmentProperties",
             "expression" : "add value here",
             "description" : "add value here",
             "termAssignmentStatus" : "VALIDATED",
             "confidence" : 100,
             "steward" : "add value here",
             "source" : "add value here"
          },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        return run_sync(
            self._async_setup_semantic_assignment(
                glossary_term_guid,
                element_guid,
                body,
                timeout,
            )
        )

    async def _async_clear_semantic_assignment_classification(
            self,
            glossary_term_guid: str,
            element_guid: str,
            body: Optional[dict | DeleteRelationshipRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove a semantic assignment relationship between an element and its glossary term. Async version.

        Semantic Assignments: https://egeria-project.org/types/3/0370-Semantic-Assignment/

        Parameters
        ----------
        glossary_term_guid: str
            - the identity of the glossary term
        element_guid: str
            - the identity of the element
        body: dict | DeleteRelationshipRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
           - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}/semantic-assignment/terms/{glossary_term_guid}/detach"
            f""
        )

        if body is None:
            body = {"class": "DeleteRelationshipRequestBody", "effectiveTime": effective_time,
                    "forLineage": for_lineage, "forDuplicateProcessing": for_duplicate_processing}

        await self._async_delete_relationship_request(url, body)

    def clear_semantic_assignment_classification(
            self,
            glossary_term_guid: str,
            element_guid: str,
            body: Optional[dict | DeleteRelationshipRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove a semantic assignment relationship between an element and its glossary term.

        Semantic Assignments: https://egeria-project.org/types/3/0370-Semantic-Assignment/

        Parameters
        ----------
        glossary_term_guid: str
            - the identity of the glossary term
        element_guid: str
            - the identity of the element
        body: dict | DeleteRelationshipRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default is set by server
            - determines if elements classified as Memento should be returned - normally false
        for_duplicate_processing: bool, default is set by server
            - Normally false. Set true when the caller is part of a deduplication function
        effective_time: str, default = None
           - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "DeleteRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_clear_semantic_assignment_classification(
                glossary_term_guid,
                element_guid,
                body,
                for_lineage,
                for_duplicate_processing,
                effective_time,
                timeout,
            )
        )

    # Egeria removed elements/{guid}/subject-area-member when SubjectArea became a Collection
    # (Egeria 6a49a3e23f; ISSUE-165): membership is now the CollectionMembership relationship, which
    # needs the subject area's GUID. These methods are deprecated; pass subject_area_guid to have
    # them delegate, or call CollectionManager.add_to_collection / remove_from_collection directly.

    def _collection_client(self):
        from pyegeria.omvs.collection_manager import CollectionManager
        client = getattr(self, "_collection_mgr", None)
        if client is None:
            from pyegeria.core._helper_client import helper_client
            client = helper_client(CollectionManager, self, timeout=getattr(self, "timeout", None))
            self._collection_mgr = client
        return client

    @staticmethod
    def _subject_area_moved(name: str, use: str, subject_area_guid: Optional[str]) -> None:
        import warnings
        warnings.warn(f"ClassificationExplorer.{name} is deprecated; subject-area membership is now collection "
                      f"membership - use CollectionManager.{use}(subject_area_guid, element_guid).",
                      DeprecationWarning, stacklevel=3)
        if not subject_area_guid:
            raise PyegeriaInvalidParameterException(additional_info={
                "reason": f"{name}: Egeria no longer has a subject-area-member classification. Pass "
                          f"subject_area_guid (membership is CollectionMembership on the subject area) or call "
                          f"CollectionManager.{use}(subject_area_guid, element_guid)."})

    async def _async_add_element_to_subject_area(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
            subject_area_guid: Optional[str] = None,
    ) -> None:
        """
        Classify the element to assert that the definitions it represents are part of a subject area definition.
        Async version.

        Subject Areas: https://egeria-project.org/types/4/0425-Subject-Areas/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "SubjectAreaMemberProperties",
               "subjectAreaName" : "Add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        self._subject_area_moved("add_element_to_subject_area", "add_to_collection", subject_area_guid)
        # The old body carried SubjectAreaMemberProperties (gone); membership takes no properties here.
        rel_body = None
        if isinstance(body, dict):
            rel_body = {k: v for k, v in body.items() if k not in ("class", "properties")}
            rel_body["class"] = "NewRelationshipRequestBody"
        await self._collection_client()._async_add_to_collection(subject_area_guid, element_guid, rel_body)

    def add_element_to_subject_area(
            self,
            element_guid: str,
            body: dict | NewClassificationRequestBody,
            timeout: int = default_timeout,
            subject_area_guid: Optional[str] = None,
    ) -> None:
        """
        Classify the element to assert that the definitions it represents are part of a subject area definition.

        Subject Areas: https://egeria-project.org/types/4/0425-Subject-Areas/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        body: dict | NewClassificationRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Note:
        -----
        Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "SubjectAreaMemberProperties",
               "subjectAreaName" : "Add value here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_add_element_to_subject_area(
                element_guid,
                body,
                timeout,
                subject_area_guid,
            )
        )

    async def _async_remove_element_from_subject_area(
            self,
            element_guid: str,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
            subject_area_guid: Optional[str] = None,
    ) -> None:
        """
        Remove the subject area designation from the identified element. Async version.

        Subject Areas: https://egeria-project.org/types/4/0425-Subject-Areas/

         Parameters
         ----------
         element_guid: str
             - the identity of the element to update
         for_lineage: bool, default is set by server
             - determines if elements classified as Memento should be returned - normally false
         for_duplicate_processing: bool, default is set by server
             - Normally false. Set true when the caller is part of a deduplication function
         effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
         timeout: int, default = default_timeout
             - http request timeout for this request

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


        """

        self._subject_area_moved("remove_element_from_subject_area", "remove_from_collection", subject_area_guid)
        body = {"class": "DeleteRelationshipRequestBody", "effectiveTime": effective_time, "forLineage": for_lineage,
                "forDuplicateProcessing": for_duplicate_processing}
        await self._collection_client()._async_remove_from_collection(subject_area_guid, element_guid, body)

    def remove_element_from_subject_area(
            self,
            element_guid: str,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
            subject_area_guid: Optional[str] = None,
    ) -> None:
        """
        Remove the subject area designation from the identified element.

        Subject Areas: https://egeria-project.org/types/4/0425-Subject-Areas/

         Parameters
         ----------
         element_guid: str
             - the identity of the element to update
         for_lineage: bool, default is set by server
             - determines if elements classified as Memento should be returned - normally false
         for_duplicate_processing: bool, default is set by server
             - Normally false. Set true when the caller is part of a deduplication function
         effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)


         timeout: int, default = default_timeout
             - http request timeout for this request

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


        """

        run_sync(
            self._async_remove_element_from_subject_area(
                element_guid,
                for_lineage,
                for_duplicate_processing,
                effective_time,
                timeout,
                subject_area_guid,
            )
        )


    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    async def _async_find_root_elements(
        self,
        metadata_element_type: str = None,
        search_properties: dict = None,
        match_classifications: dict = None,
        start_from: int = 0,
        page_size: int = 0,
        graph_query_depth: int = 3, output_format: str = "JSON",
        report_spec: str | dict = None,
        timeout: int = default_timeout,
        body: dict | FindRequestBody = None,
        **kwargs,
    ) -> list | str:
        """Return a list of metadata elements that match the supplied criteria.
        The results can be returned over many pages. Async version.

        Parameters
        ----------
        metadata_element_type: str, optional
            - name of the type of element to return.
        search_properties: dict, optional
            - structure containing the search criteria for the properties.
        match_classifications: dict, optional
            - structure containing the search criteria for the classifications.
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size: int, default = 0
            - maximum number of elements to return.
        output_format: str, default = "JSON"
            - one of "MD", "LIST", "FORM", "REPORT", "DICT", "MERMAID" or "JSON"
        report_spec: str | dict, optional
            - the desired output columns/fields to include.
        timeout: int, default = default_timeout
            - http request timeout for this request
        body: dict | FindRequestBody, optional
            - if specified, this takes precedence over other parameters.

        Accepts the standard find filters as keyword arguments (see ``FindFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        list | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Notes:
        ------
        Sample body:
        {
          "class" : "FindRequestBody",
          "metadataElementTypeName": "ValidValueDefinition",
          "metadataElementSubtypeNames": [],
          "skipSubtypes": false,
          "searchProperties": {
            "class" : "SearchProperties",
            "conditions": [ {
              "property" : "identifier",
              "operator": "LIKE",
              "value": {
                "class" : "PrimitiveTypePropertyValue",
                "typeName" : "string",
                "primitiveValue" : "deployedImplementationType"
              }
            }],
            "matchCriteria": "ANY"
          }
        }
        """
        url = (
            f"{self.classification_command_root}/elements/by-complex-query"
        )

        if isinstance(body, FindRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._find_request_adapter.validate_python(body)
        else:
            body_dict = {
                'graphQueryDepth': graph_query_depth,
                "class": "FindRequestBody",
                "metadataElementTypeName": metadata_element_type,
                "searchProperties": search_properties,
                "matchClassifications": match_classifications,
                "startFrom": start_from,
                "pageSize": page_size,
                **filter_body_kwargs("find", kwargs),
            }
            validated_body = FindRequestBody.model_validate(body_dict)

        json_body = validated_body.model_dump_json(indent=2, exclude_none=True, by_alias=True)

        response = await self._async_make_request("POST", url, json_body, timeout=timeout)
        elements = self._elements_noting_page_cap(response, NO_ELEMENTS_FOUND)

        if type(elements) is str or len(elements) == 0:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format.upper() != "JSON":
            return self._generate_referenceable_output(
                elements, None, metadata_element_type, output_format, report_spec
            )
        return elements

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    def find_root_elements(
        self,
        metadata_element_type: str = None,
        search_properties: dict = None,
        match_classifications: dict = None,
        start_from: int = 0,
        page_size: int = 0,
        graph_query_depth: int = 3, output_format: str = "JSON",
        report_spec: str | dict = None,
        timeout: int = default_timeout,
        body: dict | FindRequestBody = None,
        **kwargs,
    ) -> list | str:
        """Return a list of metadata elements that match the supplied criteria.
        The results can be returned over many pages.

        Parameters
        ----------
        metadata_element_type: str, optional
            - name of the type of element to return.
        search_properties: dict, optional
            - structure containing the search criteria for the properties.
        match_classifications: dict, optional
            - structure containing the search criteria for the classifications.
        start_from: int, default = 0
            - index of the list to start from (0 for start).
        page_size: int, default = 0
            - maximum number of elements to return.
        output_format: str, default = "JSON"
            - one of "MD", "LIST", "FORM", "REPORT", "DICT", "MERMAID" or "JSON"
        report_spec: str | dict, optional
            - the desired output columns/fields to include.
        timeout: int, default = default_timeout
            - http request timeout for this request
        body: dict | FindRequestBody, optional
            - if specified, this takes precedence over other parameters.

        Accepts the standard find filters as keyword arguments (see ``FindFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        list | str
            Returns a string if no elements found and a list of dict of elements with the results.
        """
        # NOTE: must be called with keyword arguments only. A previous all-positional call
        # here omitted graph_query_depth from the argument list, silently shifting every
        # subsequent positional argument one slot to the left (output_format landing in
        # graph_query_depth, report_spec in output_format, timeout in report_spec, body in
        # timeout, and body itself dropped) — the same bug shape as ISSUE-21
        # (get_scoped_elements/get_scopes).
        return run_sync(
            self._async_find_root_elements(
                metadata_element_type=metadata_element_type,
                search_properties=search_properties,
                match_classifications=match_classifications,
                start_from=start_from,
                page_size=page_size,
                graph_query_depth=graph_query_depth,
                output_format=output_format,
                report_spec=report_spec,
                timeout=timeout,
                body=body,
                **kwargs
            )
        )

    @dynamic_catch
    async def _async_find_authored_elements(
        self,
        search_string: str = "*",
        content_status_list: Optional[list[str]] = None,
        starts_with: bool = True,
        ends_with: bool = False,
        ignore_case: bool = False,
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
        limit_results_by_status: Optional[list[str]] = None,
        sequencing_order: Optional[str] = None,
        sequencing_property: Optional[str] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: str | dict = None,
        body: dict | ContentStatusSearchString = None,
        **kwargs,
    ) -> list | str:
        """Returns the list of authored elements matching the search string and optional content status.
        Async version.

        Parameters
        ----------
        search_string: str, default = "*"
            - the search string to use to find matching authored elements
        content_status_list: list[str], default = None
            - optional content status list to filter by. Default: any content status (Egeria treats a null
              filter as any; elements created without a status store null). Pass ["ACTIVE"] to limit to active ones.
        starts_with: bool, default = True
            - if True, the search string must match the start of the property value
        ends_with: bool, default = False
            - if True, the search string must match the end of the property value
        ignore_case: bool, default = False
            - if True, the search is case-insensitive
        start_from: int, default = 0
            - the starting point in the results list
        page_size: int, default = 0
            - the maximum number of results to return
        output_format: str, default = "JSON"
            - the format of the output (JSON, DICT, etc.)
        report_spec: str | dict, optional
            - the report specification to use for the output
        body: dict | ContentStatusSearchString, optional
            - the request body to use for the request. If specified, this takes precedence over other parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        list | str
            - a list of authored elements or a string message if no elements are found

        Notes:
        ------
        Sample body:
        {
          "class" : "ContentStatusSearchString",
          "searchString" : "xxx",
          "contentStatusList" : ["ACTIVE"],
          "startsWith" : false,
          "endsWith" : false,
          "ignoreCase" : true,
          "startFrom" : 0,
          "pageSize": 0
        }
        """
        url = (
            f"{self.classification_command_root}/authored-elements/by-search-string"
        )

        params = {
            'content_status_list': content_status_list,
            'starts_with': starts_with,
            'ends_with': ends_with,
            'ignore_case': ignore_case,
            'anchor_domain': anchor_domain,
            'metadata_element_type': metadata_element_type,
            'metadata_element_subtypes': metadata_element_subtypes,
            'skip_relationships': skip_relationships,
            'include_only_relationships': include_only_relationships,
            'skip_classified_elements': skip_classified_elements,
            'include_only_classified_elements': include_only_classified_elements,
            'graph_query_depth': graph_query_depth,
            'governance_zone_filter': governance_zone_filter,
            'as_of_time': as_of_time,
            'relationship_page_size': relationship_page_size,
            'limit_results_by_status': limit_results_by_status,
            'sequencing_order': sequencing_order,
            'sequencing_property': sequencing_property,
            'output_format': output_format,
            'report_spec': report_spec,
            'start_from': start_from,
            'page_size': page_size,
            'body': body
        }
        params.update(kwargs)
        params = {k: v for k, v in params.items() if v is not None}
        return await self._async_content_status_search_request(url, "Referenceable",
                                                               self._generate_referenceable_output, search_string,
                                                               **params)

    @dynamic_catch
    def find_authored_elements(
        self,
        search_string: str = "*",
        content_status_list: Optional[list[str]] = None,
        starts_with: bool = True,
        ends_with: bool = False,
        ignore_case: bool = False,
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
        limit_results_by_status: Optional[list[str]] = None,
        sequencing_order: Optional[str] = None,
        sequencing_property: Optional[str] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: str | dict = None,
        body: dict | ContentStatusSearchString = None,
        **kwargs,
    ) -> list | str:
        """Returns the list of authored elements matching the search string and optional content status.

        Parameters
        ----------
        search_string: str, default = "*"
            - the search string to use to find matching authored elements
        content_status_list: list[str], default = None
            - optional content status list to filter by. Default: any content status (Egeria treats a null
              filter as any; elements created without a status store null). Pass ["ACTIVE"] to limit to active ones.
        starts_with: bool, default = True
            - if True, the search string must match the start of the property value
        ends_with: bool, default = False
            - if True, the search string must match the end of the property value
        ignore_case: bool, default = False
            - if True, the search is case-insensitive
        start_from: int, default = 0
            - the starting point in the results list
        page_size: int, default = 0
            - the maximum number of results to return
        output_format: str, default = "JSON"
            - the format of the output (JSON, DICT, etc.)
        report_spec: str | dict, optional
            - the report specification to use for the output
        body: dict | ContentStatusSearchString, optional
            - the request body to use for the request. If specified, this takes precedence over other parameters.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        list | str
            - a list of authored elements or a string message if no elements are found
        """
        return run_sync(
            self._async_find_authored_elements(
                search_string=search_string,
                content_status_list=content_status_list,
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
                start_from=start_from,
                page_size=page_size,
                output_format=output_format,
                report_spec=report_spec,
                body=body,
                **kwargs,
            )
        )

    @dynamic_catch
    async def _async_find_authored_elements_by_category(
        self,
        search_string: str = "*",
        content_status_list: Optional[list[str]] = None,
        start_from: int = 0,
        page_size: int = 0,
        graph_query_depth: int = 3, output_format: str = "JSON",
        report_spec: str | dict = None,
        body: dict | ContentStatusFilterRequestBody = None,
        **kwargs: Unpack[ListFilters],
    ) -> list | str:
        """Returns the list of authored elements matching the category and optional content status.
        Async version.

        Parameters
        ----------
        filter_string: str, default = "*"
            - the category value to use to find matching authored elements
        content_status_list: list[str], default = None
            - optional content status list to filter by. Default: any content status (Egeria treats a null
              filter as any; elements created without a status store null). Pass ["ACTIVE"] to limit to active ones.
        start_from: int, default = 0
            - the starting point in the results list
        page_size: int, default = 0
            - the maximum number of results to return
        output_format: str, default = "JSON"
            - the format of the output (JSON, DICT, etc.)
        report_spec: str | dict, optional
            - the report specification to use for the output
        body: dict | ContentStatusFilterRequestBody, optional
            - the request body to use for the request. If specified, this takes precedence over other parameters.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        list | str
            - a list of authored elements or a string message if no elements are found

        Notes:
        ------
        Sample body:
        {
          "class" : "ContentStatusFilterRequestBody",
          "filter" : "xxx",
          "contentStatusList" : ["ACTIVE"],
          "startFrom" : 0,
          "pageSize": 0
        }
        """
        url = (
            f"{self.classification_command_root}/authored-elements/by-category"
        )

        if "filter_string" in kwargs:
            search_string = kwargs.pop("filter_string")
        params = {
            'graph_query_depth': graph_query_depth,
            'content_status_list': content_status_list,
            'start_from': start_from,
            'page_size': page_size,
            'output_format': output_format,
            'report_spec': report_spec,
            'body': body
        }
        params.update(kwargs)
        params = {k: v for k, v in params.items() if v is not None}
        return await self._async_content_status_filter_request(
            url,
            "Referenceable",
            self._generate_referenceable_output,
            filter_string=search_string,
            **params,
        )

    @dynamic_catch
    def find_authored_elements_by_category(
        self,
        search_string: str = "*",
        content_status_list: Optional[list[str]] = None,
        start_from: int = 0,
        page_size: int = 0,
        graph_query_depth: int = 3, output_format: str = "JSON",
        report_spec: str | dict = None,
        body: dict | ContentStatusFilterRequestBody = None,
        **kwargs: Unpack[ListFilters],
    ) -> list | str:
        """Returns the list of authored elements matching the category and optional content status.

        Parameters
        ----------
        filter_string: str, default = "*"
            - the category value to use to find matching authored elements
        content_status_list: list[str], default = None
            - optional content status list to filter by. Default: any content status (Egeria treats a null
              filter as any; elements created without a status store null). Pass ["ACTIVE"] to limit to active ones.
        start_from: int, default = 0
            - the starting point in the results list
        page_size: int, default = 0
            - the maximum number of results to return
        output_format: str, default = "JSON"
            - the format of the output (JSON, DICT, etc.)
        report_spec: str | dict, optional
            - the report specification to use for the output
        body: dict | ContentStatusFilterRequestBody, optional
            - the request body to use for the request. If specified, this takes precedence over other parameters.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        list | str
            - a list of authored elements or a string message if no elements are found
        """
        return run_sync(
            self._async_find_authored_elements_by_category(
                search_string,
                content_status_list,
                start_from,
                page_size,
                graph_query_depth,
                output_format,
                report_spec,
                body,
                **kwargs
            )
        )


    @dynamic_catch
    async def _async_set_translation(self, element_guid: str, body: dict, timeout: int = default_timeout) -> None:
        """Set a translation (a TranslationDetail) for an element. Async version.

        Egeria's generic multi-language view service (MultiLanguageResource.java:32, odpi/egeria origin/main
        0b7ee0fb, `POST .../elements/{elementGUID}/translations` with a NewElementRequestBody), mounted under
        every view service's URL marker.

        Sample body:
        {
          "class": "NewElementRequestBody",
          "properties": {
            "class": "TranslationDetailProperties",
            "language": "French", "languageCode": "fr", "locale": "fr-FR",
            "displayName": "...", "description": "...", "additionalTranslations": {"key": "value"}
          }
        }
        """
        url = f"{self.classification_command_root}/elements/{element_guid}/translations"
        await self._async_make_request("POST", url, body, timeout=timeout)

    @dynamic_catch
    def set_translation(self, element_guid: str, body: dict, timeout: int = default_timeout) -> None:
        """Set a translation (a TranslationDetail) for an element."""
        return run_sync(self._async_set_translation(element_guid, body, timeout))

    async def _async_add_supplementary_properties_to_element(
            self,
            element_guid: str,
            glossary_term_guid: str,
            body: dict | NewRelationshipRequestBody,
            timeout: int = default_timeout,
    ) -> str:
        """
        Link a glossary term to an element using the SupplementaryProperties relationship. Async version.

        Supplementary Properties: https://egeria-project.org/types/0/0011-Managing-Reference-Values/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to link
        glossary_term_guid: str
            - the identity of the glossary term to link
        body: dict | NewRelationshipRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        str
            - the guid of the new relationship

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
           "class" : "NewRelationshipRequestBody",
           "properties": {
              "class" : "SupplementaryPropertiesProperties",
              "label" : "Add label here",
              "description" : "Add description here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}"
            f"/supplementary-properties/{glossary_term_guid}/attach"
        )

        return await self._async_new_relationship_request(
            url, prop=["SupplementaryPropertiesProperties"], body=body
        )

    def add_supplementary_properties_to_element(
            self,
            element_guid: str,
            glossary_term_guid: str,
            body: dict | NewRelationshipRequestBody,
            timeout: int = default_timeout,
    ) -> str:
        """
        Link a glossary term to an element using the SupplementaryProperties relationship.

        Supplementary Properties: https://egeria-project.org/types/0/0011-Managing-Reference-Values/

        Parameters
        ----------
        element_guid: str
            - the identity of the element to link
        glossary_term_guid: str
            - the identity of the glossary term to link
        body: dict | NewRelationshipRequestBody
            - a dictionary or Pydantic model containing the properties to set - see note below

        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        str
            - the guid of the new relationship

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
           "class" : "NewRelationshipRequestBody",
           "properties": {
              "class" : "SupplementaryPropertiesProperties",
              "label" : "Add label here",
              "description" : "Add description here"
           },
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        return run_sync(
            self._async_add_supplementary_properties_to_element(
                element_guid,
                glossary_term_guid,
                body,
                timeout,
            )
        )

    async def _async_remove_supplementary_properties_from_element(
            self,
            element_guid: str,
            glossary_term_guid: str,
            body: Optional[dict | DeleteRelationshipRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the SupplementaryProperties relationship between a glossary term and an element. Async version.

        Supplementary Properties: https://egeria-project.org/types/0/0011-Managing-Reference-Values/

        Parameters
        ----------
        element_guid: str
            - the identity of the element
        glossary_term_guid: str
            - the identity of the glossary term
        body: dict | DeleteRelationshipRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default = False
            - determines if elements classified as Memento should be returned
        for_duplicate_processing: bool, default = False
            - set true when the caller is part of a deduplication function
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
           "class" : "DeleteRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        url = (
            f"{self.classification_command_root}/elements/{element_guid}"
            f"/supplementary-properties/{glossary_term_guid}/detach"
        )

        if body is None:
            body = {"class": "DeleteRelationshipRequestBody", "effectiveTime": effective_time,
                    "forLineage": for_lineage, "forDuplicateProcessing": for_duplicate_processing}

        await self._async_delete_relationship_request(url, body)

    def remove_supplementary_properties_from_element(
            self,
            element_guid: str,
            glossary_term_guid: str,
            body: Optional[dict | DeleteRelationshipRequestBody] = None,
            for_lineage: bool = False,
            for_duplicate_processing: bool = False,
            effective_time: Optional[str] = None,
            timeout: int = default_timeout,
    ) -> None:
        """
        Remove the SupplementaryProperties relationship between a glossary term and an element.

        Supplementary Properties: https://egeria-project.org/types/0/0011-Managing-Reference-Values/

        Parameters
        ----------
        element_guid: str
            - the identity of the element
        glossary_term_guid: str
            - the identity of the glossary term
        body: dict | DeleteRelationshipRequestBody, default = None
            - a dictionary or Pydantic model containing the properties for the request - see note below
        for_lineage: bool, default = False
            - determines if elements classified as Memento should be returned
        for_duplicate_processing: bool, default = False
            - set true when the caller is part of a deduplication function
        effective_time: str, default = None
            - Time format is "YYYY-MM-DDTHH:MM:SS" (ISO 8601)
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Notes
        -----
        Sample body:

        {
           "class" : "DeleteRelationshipRequestBody",
           "externalSourceGUID": "Add guid here",
           "externalSourceName": "Add qualified name here",
           "forLineage": false,
           "forDuplicateProcessing": false,
           "effectiveTime" : "isoTimestamp"
        }
        """

        run_sync(
            self._async_remove_supplementary_properties_from_element(
                element_guid,
                glossary_term_guid,
                body,
                for_lineage,
                for_duplicate_processing,
                effective_time,
                timeout,
            )
        )


    #
    # Element-level classification maintenance - added to close the gap
    # found by scripts/omvs_audit.py against the classification-explorer
    # .http ground truth (2026-08-21). Same shape as
    # _async_add_ownership_to_element / _async_clear_ownership_from_element.
    #

    @dynamic_catch
    async def _async_set_element_as_incomplete(self, element_guid: str,
                                                body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as incomplete (still being assembled). Async version."""
        url = f"{self.classification_command_root}/elements/{element_guid}/incomplete"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "IncompleteProperties"}}
        await self._async_new_classification_request(url, prop=["IncompleteProperties"], body=body)
        logger.info(f"Added Incomplete classification to {element_guid}")

    @dynamic_catch
    def set_element_as_incomplete(self, element_guid: str,
                                  body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as incomplete (still being assembled)."""
        run_sync(self._async_set_element_as_incomplete(element_guid, body))

    @dynamic_catch
    async def _async_clear_element_as_incomplete(self, element_guid: str,
                                                  body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the Incomplete classification from an element. Async version."""
        url = f"{self.classification_command_root}/elements/{element_guid}/incomplete/remove"
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed Incomplete classification from {element_guid}")

    @dynamic_catch
    def clear_element_as_incomplete(self, element_guid: str,
                                    body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the Incomplete classification from an element."""
        run_sync(self._async_clear_element_as_incomplete(element_guid, body))

    @dynamic_catch
    async def _async_set_element_as_object_identifier(self, element_guid: str,
                                                       body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as an object identifier. Async version."""
        url = f"{self.classification_command_root}/elements/{element_guid}/object-identifier"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "ObjectIdentifierProperties"}}
        await self._async_new_classification_request(url, prop=["ObjectIdentifierProperties"], body=body)
        logger.info(f"Added ObjectIdentifier classification to {element_guid}")

    @dynamic_catch
    def set_element_as_object_identifier(self, element_guid: str,
                                         body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as an object identifier."""
        run_sync(self._async_set_element_as_object_identifier(element_guid, body))

    @dynamic_catch
    async def _async_clear_element_as_object_identifier(self, element_guid: str,
                                                         body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the ObjectIdentifier classification from an element. Async version."""
        url = f"{self.classification_command_root}/elements/{element_guid}/object-identifier/remove"
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed ObjectIdentifier classification from {element_guid}")

    @dynamic_catch
    def clear_element_as_object_identifier(self, element_guid: str,
                                           body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the ObjectIdentifier classification from an element."""
        run_sync(self._async_clear_element_as_object_identifier(element_guid, body))

    @dynamic_catch
    async def _async_set_element_as_reference_data(self, element_guid: str,
                                                    body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as reference data. Async version."""
        url = f"{self.classification_command_root}/elements/{element_guid}/reference-data"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "ReferenceDataProperties"}}
        await self._async_new_classification_request(url, prop=["ReferenceDataProperties"], body=body)
        logger.info(f"Added ReferenceData classification to {element_guid}")

    @dynamic_catch
    def set_element_as_reference_data(self, element_guid: str,
                                      body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as reference data."""
        run_sync(self._async_set_element_as_reference_data(element_guid, body))

    @dynamic_catch
    async def _async_clear_element_as_reference_data(self, element_guid: str,
                                                      body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the ReferenceData classification from an element. Async version."""
        url = f"{self.classification_command_root}/elements/{element_guid}/reference-data/remove"
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed ReferenceData classification from {element_guid}")

    @dynamic_catch
    def clear_element_as_reference_data(self, element_guid: str,
                                        body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the ReferenceData classification from an element."""
        run_sync(self._async_clear_element_as_reference_data(element_guid, body))

    @dynamic_catch
    async def _async_set_element_as_mobile_resource(self, element_guid: str,
                                                     body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a mobile resource. Async version."""
        url = f"{self.classification_command_root}/elements/{element_guid}/mobile-resource"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "MobileResourceProperties"}}
        await self._async_new_classification_request(url, prop=["MobileResourceProperties"], body=body)
        logger.info(f"Added MobileResource classification to {element_guid}")

    @dynamic_catch
    def set_element_as_mobile_resource(self, element_guid: str,
                                       body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a mobile resource."""
        run_sync(self._async_set_element_as_mobile_resource(element_guid, body))

    @dynamic_catch
    async def _async_clear_element_as_mobile_resource(self, element_guid: str,
                                                       body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the MobileResource classification from an element. Async version."""
        url = f"{self.classification_command_root}/elements/{element_guid}/mobile-resource/remove"
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed MobileResource classification from {element_guid}")

    @dynamic_catch
    def clear_element_as_mobile_resource(self, element_guid: str,
                                         body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the MobileResource classification from an element."""
        run_sync(self._async_clear_element_as_mobile_resource(element_guid, body))

    @dynamic_catch
    async def _async_set_element_as_instance_metadata(self, element_guid: str,
                                                       body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as instance metadata. Async version."""
        url = f"{self.classification_command_root}/elements/{element_guid}/instance-metadata"
        await self._async_new_classification_request(url, prop=["InstanceMetadataProperties"], body=body)
        logger.info(f"Added InstanceMetadata classification to {element_guid}")

    @dynamic_catch
    def set_element_as_instance_metadata(self, element_guid: str,
                                         body: dict | NewClassificationRequestBody) -> None:
        """Classify an element as instance metadata."""
        run_sync(self._async_set_element_as_instance_metadata(element_guid, body))

    @dynamic_catch
    async def _async_clear_element_as_instance_metadata(self, element_guid: str,
                                                         body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the InstanceMetadata classification from an element. Async version."""
        url = f"{self.classification_command_root}/elements/{element_guid}/instance-metadata/remove"
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed InstanceMetadata classification from {element_guid}")

    @dynamic_catch
    def clear_element_as_instance_metadata(self, element_guid: str,
                                           body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the InstanceMetadata classification from an element."""
        run_sync(self._async_clear_element_as_instance_metadata(element_guid, body))

    @dynamic_catch
    async def _async_set_element_as_metamodel_instance(self, element_guid: str,
                                                        body: Optional[dict | NewClassificationRequestBody] = None,
                                                        metamodel_element_guid: Optional[str] = None) -> None:
        """Classify an element as an instance in a metamodel, referencing the metamodel element it instantiates. Async version.

        `body` is the 2nd positional parameter (matching every other set_*
        classification method's `(element_guid, body)` shape, e.g. for
        CurationClassifyProcessor's generic 2-arg classification dispatch).
        `metamodel_element_guid` is optional and only used to build a
        default `body` when one isn't supplied; a caller passing a
        fully-built `body` should set `metamodelElementGUID` directly in
        `body["properties"]` instead.
        """
        url = f"{self.classification_command_root}/elements/{element_guid}/metamodel-instance"
        if body is None:
            body = {"class": "NewClassificationRequestBody",
                    "properties": {"class": "MetamodelInstanceProperties", "metamodelElementGUID": metamodel_element_guid}}
        await self._async_new_classification_request(url, prop=["MetamodelInstanceProperties"], body=body)
        logger.info(f"Added MetamodelInstance classification to {element_guid}")

    @dynamic_catch
    def set_element_as_metamodel_instance(self, element_guid: str,
                                          body: Optional[dict | NewClassificationRequestBody] = None,
                                          metamodel_element_guid: Optional[str] = None) -> None:
        """Classify an element as an instance in a metamodel, referencing the metamodel element it instantiates."""
        run_sync(self._async_set_element_as_metamodel_instance(element_guid, body, metamodel_element_guid))

    @dynamic_catch
    async def _async_clear_element_as_metamodel_instance(self, element_guid: str,
                                                          body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the MetamodelInstance classification from an element. Async version."""
        url = f"{self.classification_command_root}/elements/{element_guid}/metamodel-instance/remove"
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed MetamodelInstance classification from {element_guid}")

    @dynamic_catch
    def clear_element_as_metamodel_instance(self, element_guid: str,
                                            body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the MetamodelInstance classification from an element."""
        run_sync(self._async_clear_element_as_metamodel_instance(element_guid, body))

    @dynamic_catch
    async def _async_set_element_as_promise(self, element_guid: str,
                                            body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a Promise - a placeholder for a real-world digital resource/artifact that has
        not yet been delivered. Once classified, the element is only returned to lineage requests
        (forLineage=true). Async version.

        https://egeria-project.org/types/0/0010-Base-Model/#promise-classification

        Sample body:

        {
          "class" : "NewClassificationRequestBody",
          "properties": {
            "class": "PromiseProperties",
            "deploymentStatus": "UNDER_DEVELOPMENT",
            "userDefinedDeploymentStatus": "add status here",
            "startTime": "isoTimestamp",
            "dueTime": "isoTimestamp",
            "lastReviewTime": "isoTimestamp",
            "completionTime": "isoTimestamp",
            "additionalProperties": {"property1Name" : "property1Value"},
            "effectiveFrom": "isoTimestamp",
            "effectiveTo": "isoTimestamp"
          },
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "isoTimestamp",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }
        """
        url = f"{self.classification_command_root}/elements/{element_guid}/promise"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "PromiseProperties"}}
        await self._async_new_classification_request(url, prop=["PromiseProperties"], body=body)
        logger.info(f"Added Promise classification to {element_guid}")

    @dynamic_catch
    def set_element_as_promise(self, element_guid: str,
                               body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify an element as a Promise - a placeholder for a real-world digital resource/artifact that has
        not yet been delivered. Once classified, the element is only returned to lineage requests (forLineage=true).
        See _async_set_element_as_promise for a sample body."""
        run_sync(self._async_set_element_as_promise(element_guid, body))

    @dynamic_catch
    async def _async_clear_element_as_promise(self, element_guid: str,
                                              body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the Promise classification from an element - typically because the promised resource has now
        been delivered. Egeria requires forLineage=true on this request (the promised element is otherwise
        invisible), so the default body sets it; a caller-supplied body must set it too. Async version."""
        url = f"{self.classification_command_root}/elements/{element_guid}/promise/remove"
        if body is None:
            body = {"class": "DeleteClassificationRequestBody", "forLineage": True}
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed Promise classification from {element_guid}")

    @dynamic_catch
    def clear_element_as_promise(self, element_guid: str,
                                 body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the Promise classification from an element - typically because the promised resource has now
        been delivered. The default body sets forLineage=true, which Egeria requires for this request."""
        run_sync(self._async_clear_element_as_promise(element_guid, body))

    #
    #   UsageActivity
    #

    @dynamic_catch
    async def _async_add_usage_activity(self, element_guid: str,
                                        body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Add the UsageActivity classification to an element.
        It records how often the element has been read, found, updated and had attachments or
        feedback changed or deleted. Async version.

        With no body, the classification is added with no counts set. Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "UsageActivityProperties",
               "explicitGetCount" : 0,
               "findCount" : 0,
               "updatePropertyCount" : 0,
               "updateAttachmentCount" : 0,
               "updateFeedbackCount" : 0,
               "deleteAttachmentCount" : 0,
               "deleteFeedbackCount" : 0
           }
        }
        """
        url = f"{self.classification_command_root}/elements/{element_guid}/usage-activity"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "UsageActivityProperties"}}
        await self._async_new_classification_request(url, prop=["UsageActivityProperties"], body=body)
        logger.info(f"Added UsageActivity classification to {element_guid}")

    @dynamic_catch
    def add_usage_activity(self, element_guid: str, body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Add the UsageActivity classification to an element.
        It records how often the element has been read, found, updated and had attachments or
        feedback changed or deleted.
        See _async_add_usage_activity for the body."""
        run_sync(self._async_add_usage_activity(element_guid, body))

    @dynamic_catch
    async def _async_update_usage_activity(self, element_guid: str,
                                           body: dict | UpdateClassificationRequestBody) -> None:
        """Update the properties of an element's UsageActivity classification. Async version.

        With "mergeUpdate": true, omitted counts and profile maps keep their stored values. Before
        Egeria 6.3 (odpi/egeria#9389) an omitted count was reset to 0, so send every count to older servers. Sample body:

        {
           "class" : "UpdateClassificationRequestBody",
           "mergeUpdate" : true,
           "properties" : {
               "class" : "UsageActivityProperties",
               "explicitGetCount" : 0,
               "findCount" : 0,
               "updatePropertyCount" : 0,
               "updateAttachmentCount" : 0,
               "updateFeedbackCount" : 0,
               "deleteAttachmentCount" : 0,
               "deleteFeedbackCount" : 0
           }
        }
        """
        url = f"{self.classification_command_root}/elements/{element_guid}/usage-activity/update"
        await self._async_update_element_body_request(url, prop=["UsageActivityProperties"], body=body)
        logger.info(f"Updated UsageActivity classification on {element_guid}")

    @dynamic_catch
    def update_usage_activity(self, element_guid: str, body: dict | UpdateClassificationRequestBody) -> None:
        """Update the properties of an element's UsageActivity classification.
        See _async_update_usage_activity for the body."""
        run_sync(self._async_update_usage_activity(element_guid, body))

    @dynamic_catch
    async def _async_clear_usage_activity(self, element_guid: str,
                                          body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the UsageActivity classification from an element. Async version."""
        url = f"{self.classification_command_root}/elements/{element_guid}/usage-activity/remove"
        if body is None:
            body = {"class": "DeleteClassificationRequestBody"}
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed UsageActivity classification from {element_guid}")

    @dynamic_catch
    def clear_usage_activity(self, element_guid: str, body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the UsageActivity classification from an element."""
        run_sync(self._async_clear_usage_activity(element_guid, body))

    #
    #   MemberPopularityProfile
    #

    @dynamic_catch
    async def _async_add_member_popularity_profile(self, element_guid: str,
                                                   body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Add the MemberPopularityProfile classification to an element.
        It holds the same activity counts as UsageActivity for a collection, as a total plus a
        per-member map of member GUID to count. Async version.

        With no body, the classification is added with no counts set. Sample body:

        {
           "class" : "NewClassificationRequestBody",
           "properties" : {
               "class" : "MemberPopularityProfileProperties",
               "explicitGetCountTotal" : 0,
               "explicitGetCountProfile" : {"add member GUID" : 0},
               "findCountTotal" : 0,
               "findCountProfile" : {},
               "updatePropertyCountTotal" : 0,
               "updatePropertyCountProfile" : {},
               "updateAttachmentCountTotal" : 0,
               "updateAttachmentCountProfile" : {},
               "updateFeedbackCountTotal" : 0,
               "updateFeedbackCountProfile" : {},
               "deleteAttachmentCountTotal" : 0,
               "deleteAttachmentCountProfile" : {},
               "deleteFeedbackCountTotal" : 0,
               "deleteFeedbackCountProfile" : {}
           }
        }
        """
        url = f"{self.classification_command_root}/elements/{element_guid}/member-popularity-profile"
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "MemberPopularityProfileProperties"}}
        await self._async_new_classification_request(url, prop=["MemberPopularityProfileProperties"], body=body)
        logger.info(f"Added MemberPopularityProfile classification to {element_guid}")

    @dynamic_catch
    def add_member_popularity_profile(self, element_guid: str, body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Add the MemberPopularityProfile classification to an element.
        It holds the same activity counts as UsageActivity for a collection, as a total plus a
        per-member map of member GUID to count.
        See _async_add_member_popularity_profile for the body."""
        run_sync(self._async_add_member_popularity_profile(element_guid, body))

    @dynamic_catch
    async def _async_update_member_popularity_profile(self, element_guid: str,
                                                      body: dict | UpdateClassificationRequestBody) -> None:
        """Update the properties of an element's MemberPopularityProfile classification. Async version.

        With "mergeUpdate": true, omitted counts and profile maps keep their stored values. Before
        Egeria 6.3 (odpi/egeria#9389) an omitted count was reset to 0, so send every count to older servers. Sample body:

        {
           "class" : "UpdateClassificationRequestBody",
           "mergeUpdate" : true,
           "properties" : {
               "class" : "MemberPopularityProfileProperties",
               "explicitGetCountTotal" : 0,
               "explicitGetCountProfile" : {"add member GUID" : 0},
               "findCountTotal" : 0,
               "findCountProfile" : {},
               "updatePropertyCountTotal" : 0,
               "updatePropertyCountProfile" : {},
               "updateAttachmentCountTotal" : 0,
               "updateAttachmentCountProfile" : {},
               "updateFeedbackCountTotal" : 0,
               "updateFeedbackCountProfile" : {},
               "deleteAttachmentCountTotal" : 0,
               "deleteAttachmentCountProfile" : {},
               "deleteFeedbackCountTotal" : 0,
               "deleteFeedbackCountProfile" : {}
           }
        }
        """
        url = f"{self.classification_command_root}/elements/{element_guid}/member-popularity-profile/update"
        await self._async_update_element_body_request(url, prop=["MemberPopularityProfileProperties"], body=body)
        logger.info(f"Updated MemberPopularityProfile classification on {element_guid}")

    @dynamic_catch
    def update_member_popularity_profile(self, element_guid: str, body: dict | UpdateClassificationRequestBody) -> None:
        """Update the properties of an element's MemberPopularityProfile classification.
        See _async_update_member_popularity_profile for the body."""
        run_sync(self._async_update_member_popularity_profile(element_guid, body))

    @dynamic_catch
    async def _async_clear_member_popularity_profile(self, element_guid: str,
                                                     body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the MemberPopularityProfile classification from an element. Async version."""
        url = f"{self.classification_command_root}/elements/{element_guid}/member-popularity-profile/remove"
        if body is None:
            body = {"class": "DeleteClassificationRequestBody"}
        await self._async_delete_classification_request(url, body)
        logger.info(f"Removed MemberPopularityProfile classification from {element_guid}")

    @dynamic_catch
    def clear_member_popularity_profile(self, element_guid: str, body: Optional[dict | DeleteClassificationRequestBody] = None) -> None:
        """Remove the MemberPopularityProfile classification from an element."""
        run_sync(self._async_clear_member_popularity_profile(element_guid, body))


if __name__ == "__main__":
    print("Main-Classification Manager")
