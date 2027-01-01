"""
SPDX-License-Identifier: Apache-2.0
Copyright Contributors to the ODPi Egeria project.

This is a simple class to create and manage a connection to an Egeria backend. It is the Superclass for the
different client capabilities. It also provides the common methods used to make restful self.session to Egeria.

"""

import asyncio
import json
from contextlib import contextmanager
from contextvars import ContextVar
import os
import re
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any, Optional

from httpx import Response
from loguru import logger
from pydantic import TypeAdapter, ValidationError

from pyegeria.core._route_all import routes_all_to
from pyegeria.core.request_filters import deprecated_names
from pyegeria.core._base_server_client import BaseServerClient
from pyegeria.core._exceptions import (
    PyegeriaConnectionException, PyegeriaInvalidParameterException, PyegeriaException, PyegeriaErrorCode,
    PyegeriaNotFoundException,
)
from pyegeria.core._globals import max_paging_size, NO_ELEMENTS_FOUND, default_timeout, COMMENT_TYPES
from pyegeria.view.base_report_formats import get_report_spec_match
from pyegeria.view.base_report_formats import select_report_spec
from pyegeria.models import (SearchStringRequestBody, FilterRequestBody, GetRequestBody, NewElementRequestBody,
                             TemplateRequestBody, UpdateElementRequestBody, NewAttachmentRequestBody,
                             NewRelationshipRequestBody,
                             UpdateRelationshipRequestBody, ResultsRequestBody,
                             DeploymentStatusSearchString, DeploymentStatusFilterRequestBody,
                             NewClassificationRequestBody,
                             NewExternalIdRequestBody,
                             DeleteElementRequestBody, DeleteRelationshipRequestBody, DeleteClassificationRequestBody,
                             LevelIdentifierQueryBody, UpdatePropertiesRequestBody, MetadataSourceRequestBody,
                             ReIdentifyRequestBody, ReTypeRequestBody, ReHomeRequestBody,
                             UpdateEffectivityDatesRequestBody, OpenMetadataDeleteRequestBody,
                             NewOpenMetadataElementRequestBody, NewRelatedElementsRequestBody,
                             FindPropertyNamesRequestBody, FindRequestBody,
                             ContentStatusSearchString, ContentStatusFilterRequestBody,
                             ActivityStatusSearchString, ActivityStatusFilterRequestBody,
                             ActivityStatusRequestBody, ActionRequestBody)
from pyegeria.core.utils import body_slimmer, dynamic_catch
from pyegeria.view.output_formatter import populate_common_columns, resolve_output_formats, generate_output, \
    overlay_additional_values, _generate_default_output

# Main Client Imports
from pyegeria.models.models import (
    DeleteMethod,
    NewElementRequestBody,
    NewAttachmentRequestBody,
    UpdateElementRequestBody,
    UpdateRelationshipRequestBody,
    UpdateClassificationRequestBody,
    DeleteElementRequestBody,
    NewRelationshipRequestBody,
    DeleteRelationshipRequestBody,
    NewClassificationRequestBody,
    NewExternalIdRequestBody,
    DeleteClassificationRequestBody,
    DeploymentStatusSearchString,
    DeploymentStatusFilterRequestBody,
    SearchStringRequestBody,
    FilterRequestBody,
    GetRequestBody,
    TemplateRequestBody,
    ResultsRequestBody,
    LevelIdentifierQueryBody,
    UpdatePropertiesRequestBody,
    MetadataSourceRequestBody,
    ReIdentifyRequestBody,
    ReTypeRequestBody,
    ReHomeRequestBody,
    UpdateEffectivityDatesRequestBody,
    OpenMetadataDeleteRequestBody,
    NewOpenMetadataElementRequestBody,
    NewRelatedElementsRequestBody,
    FindPropertyNamesRequestBody,
    FindRequestBody,
    ContentStatusSearchString,
    ContentStatusFilterRequestBody,
    ActivityStatusSearchString,
    ActivityStatusFilterRequestBody,
    ActivityStatusRequestBody,
    ActionRequestBody
)
from pyegeria.core.async_runner import run_sync
from pyegeria.core.request_filters import filter_body_kwargs

__all__ = [
    # Models
    "NewElementRequestBody",
    "UpdateElementRequestBody",
    "UpdateRelationshipRequestBody",
    "UpdateClassificationRequestBody",
    "DeleteElementRequestBody",
    "NewRelationshipRequestBody",
    "DeleteRelationshipRequestBody",
    "NewClassificationRequestBody",
    "NewExternalIdRequestBody",
    "DeleteClassificationRequestBody",
    "SearchStringRequestBody",
    "FilterRequestBody",
    "GetRequestBody",
    "TemplateRequestBody",
    "ResultsRequestBody",
    "LevelIdentifierQueryBody",
    "UpdatePropertiesRequestBody",
    "MetadataSourceRequestBody",
    "UpdateEffectivityDatesRequestBody",
    "OpenMetadataDeleteRequestBody",
    "NewOpenMetadataElementRequestBody",
    "NewRelatedElementsRequestBody",
    "FindPropertyNamesRequestBody"
]

    # Exceptions



def _with_paging(body: dict, start_from: int, page_size: int) -> dict:
    """A caller's body, with the call's own paging when the body sets none (6.2.36). Paging given as arguments was
    dropped whenever a body was passed, so a loop that pages with start_from/page_size and a body re-read page 1."""
    if not (start_from or page_size):
        return body
    out = dict(body)
    if start_from and not ({"startFrom", "start_from"} & body.keys()):
        out["startFrom"] = start_from
    if page_size and not ({"pageSize", "page_size"} & body.keys()):
        out["pageSize"] = page_size
    return out


#: The record of the list requests made in the current call, when a caller asked for one
#: (`recording_list_requests`): a per-call dict, so concurrent runs never share it (read-back C1).
LIST_REQUEST_RECORD: "ContextVar[Optional[dict]]" = ContextVar("pyegeria_list_request_record", default=None)


@contextmanager
def recording_list_requests():
    """Record, for the calls made inside this block, what the last list request sent and got back:
    yields the caller's own dict (keys `cap`, `graph_query_depth`, `include_only_relationships`,
    `skip_relationships`). A coroutine run inside the block (sync wrappers run it in a task that copies
    this context) writes into the same dict, which the caller reads after the call.

    The record keeps the LAST list request of the call: a find method that made a second list request
    internally would report that request's depth and cap. Today's report-spec finds make one."""
    record: dict = {}
    token = LIST_REQUEST_RECORD.set(record)
    try:
        yield record
    finally:
        LIST_REQUEST_RECORD.reset(token)

class ServerClient(BaseServerClient):
    """
    An abstract class used to establish connectivity for an Egeria Client
    for a particular server, platform and user.

    Attributes
    ----------
        server_name : str (required)
            Name of the OMAG server to use
        platform_url : str (required)
            URL of the server platform to connect to
        user_id : str
            The identity of the user calling the method - this sets a default optionally used by the methods
            when the user doesn't pass the user_id on a method call.
        user_pwd : str
            The password used to authenticate the server identity

    Methods
    -------
        create_egeria_bearer_token(user_Id: str, password: Optional[str] = None) -> str
           Create a bearer token using the simple Egeria token service - store the bearer token in the object instance.

        refresh_egeria_bearer_token()-> None
            Refresh the bearer token using the attributes of the object instance.

        set_bearer_token(token: str) -> None
            Set the bearer token attribute in the object instance - used when the token is generated
            by an external service.

        get_token() -> str
            Retrieve the bearer token.

        make_request(request_type: str, endpoint: str, payload: str | dict = None,
                    timeout: int = 30) -> Response
            Make an HTTP Restful request and handle potential errors and exceptions.

    """

    json_header = {"Content-Type": "application/json"}

    def __init__(
            self,
            server_name: str = None,
            platform_url: str = None,
            user_id: Optional[str] = None,
            user_pwd: Optional[str] = None,
            token: Optional[str] = None,
            token_src: Optional[str] = None,
            api_key: Optional[str] = None,
            page_size: int = None,
            local_qualifier: str = None,
            organization_name: str = None,
            timeout: int = None,
            **kwargs
    ):

        super().__init__(server_name, platform_url, user_id, user_pwd, token,
                         token_src, api_key, page_size, local_qualifier, organization_name, timeout=timeout, **kwargs)

        self.command_root: str = f"{self.platform_url}/servers/{self.server_name}/api/open-metadata/"
        self._search_string_request_adapter = TypeAdapter(SearchStringRequestBody)
        self._filter_request_adapter = TypeAdapter(FilterRequestBody)
        self._get_request_adapter = TypeAdapter(GetRequestBody)
        self._new_element_request_adapter = TypeAdapter(NewElementRequestBody)
        self._new_attachment_request_adapter = TypeAdapter(NewAttachmentRequestBody)
        self._update_element_request_adapter = TypeAdapter(UpdateElementRequestBody)
        # self._update_status_request_adapter = TypeAdapter(UpdateStatusRequestBody)
        self._new_relationship_request_adapter = TypeAdapter(NewRelationshipRequestBody)
        self._new_classification_request_adapter = TypeAdapter(NewClassificationRequestBody)
        self._new_external_id_request_adapter = TypeAdapter(NewExternalIdRequestBody)
        self._delete_element_request_adapter = TypeAdapter(DeleteElementRequestBody)
        self._delete_relationship_request_adapter = TypeAdapter(DeleteRelationshipRequestBody)
        self._delete_classification_request_adapter = TypeAdapter(DeleteClassificationRequestBody)
        self._template_request_adapter = TypeAdapter(TemplateRequestBody)
        self._update_relationship_request_adapter = TypeAdapter(UpdateRelationshipRequestBody)
        self._results_request_adapter = TypeAdapter(ResultsRequestBody)
        self._level_identifier_query_body = TypeAdapter(LevelIdentifierQueryBody)
        self._update_properties_request_adapter = TypeAdapter(UpdatePropertiesRequestBody)
        self._metadata_source_request_adapter = TypeAdapter(MetadataSourceRequestBody)
        self._re_identify_request_adapter = TypeAdapter(ReIdentifyRequestBody)
        self._re_type_request_adapter = TypeAdapter(ReTypeRequestBody)
        self._re_home_request_adapter = TypeAdapter(ReHomeRequestBody)
        self._update_effectivity_dates_request_adapter = TypeAdapter(UpdateEffectivityDatesRequestBody)
        self._open_metadata_delete_request_adapter = TypeAdapter(OpenMetadataDeleteRequestBody)
        self._new_open_metadata_element_request_adapter = TypeAdapter(NewOpenMetadataElementRequestBody)
        self._new_related_elements_request_adapter = TypeAdapter(NewRelatedElementsRequestBody)
        self._find_property_names_request_adapter = TypeAdapter(FindPropertyNamesRequestBody)
        self._find_request_adapter = TypeAdapter(FindRequestBody)
        self._deployment_status_search_request_adapter = TypeAdapter(DeploymentStatusSearchString)
        self._deployment_status_filter_request_adapter = TypeAdapter(DeploymentStatusFilterRequestBody)
        self._content_status_search_request_adapter = TypeAdapter(ContentStatusSearchString)
        self._content_status_filter_request_adapter = TypeAdapter(ContentStatusFilterRequestBody)
        self._activity_status_search_request_adapter = TypeAdapter(ActivityStatusSearchString)
        self._activity_status_filter_request_adapter = TypeAdapter(ActivityStatusFilterRequestBody)
        self._activity_status_request_adapter = TypeAdapter(ActivityStatusRequestBody)
        self._action_request_adapter = TypeAdapter(ActionRequestBody)
        self._request_id: str = None

        try:
            result = self.check_connection()
            logger.debug(f"client initialized, platform origin is: {result}")
        except PyegeriaConnectionException as e:
            raise PyegeriaConnectionException(e)

    # @logger.catch
    async def __async_get_guid__(
            self,
            guid: Optional[str] = None,
            display_name: Optional[str] = None,
            property_name: str = "qualifiedName",
            qualified_name: Optional[str] = None,
            tech_type: Optional[str] = None,
            organization_name: Optional[str] = None,
            for_lineage: bool = False,
            strict_errors: bool = False,
    ) -> str:
        """Helper function to return a server_guid - one of server_guid, qualified_name or display_name should
        contain information. If all are None, an exception will be thrown. If all contain
        values, server_guid will be used first, followed by qualified_name.  If the tech_type is supplied and the
        property_name is qualifiedName then the display_name will be pre-pended with the tech_type name to form a
        qualifiedName.

        When property_name is "resourceName", the display_name is prefixed with <organization_name>. to form the
        Egeria resource name convention. The organization_name falls back to self.organization_name if not supplied.

        An InvalidParameter Exception is thrown if multiple matches
        are found for the given property name. If this occurs, use a qualified name for the property name.

        Set for_lineage=True to also find elements only visible to lineage requests (e.g. ones classified
        as Promise or Memento).
        Async version.
        """
        try:
            view_server = self.server_name
        except AttributeError:
            view_server = os.environ.get("EGERIA_VIEW_SERVER", "view-server")

        if guid:
            return guid

        if qualified_name:
            body = {
                "class": "FindPropertyNameProperties",
                "propertyValue": qualified_name,
                "propertyName": "qualifiedName",
                "forLineage": for_lineage,
                "forDuplicateProcessing": False,
                "effectiveTime": None,
            }
            url = (
                f"{self.platform_url}/servers/{self.server_name}/api/open-metadata/classification-explorer/"
                f"elements/guid-by-unique-name"
            )

            try:
                result = await self._async_make_request("POST", url, body_slimmer(body))
                guid_found = result.json().get("guid", NO_ELEMENTS_FOUND)
                if guid_found != NO_ELEMENTS_FOUND:
                    return guid_found
            except PyegeriaNotFoundException:
                pass   # not held under that qualifiedName: try the display name
            except Exception:
                # strict_errors (pager step 5): a transport/auth/timeout error is not "not found", so it is raised,
                # never folded into a fallback that may answer "not found" (and a Create-or-Update create).
                if strict_errors:
                    raise

        if display_name:
            if property_name == "resourceName":
                org = organization_name or self.organization_name
                if org and not display_name.startswith(f"{org}."):
                    display_name = f"{org}.{display_name}"

            if tech_type and property_name == "qualifiedName":
                name = f"{tech_type}::{display_name}"
                body = {
                    "class": "FindPropertyNameProperties",
                    "propertyValue": name,
                    "propertyName": property_name,
                    "forLineage": for_lineage,
                    "forDuplicateProcessing": False,
                    "effectiveTime": None,
                }
                url = (
                    f"{self.platform_url}/servers/{view_server}/api/open-metadata/classification-explorer/"
                    f"elements/guid-by-unique-name"
                )

                result = await self._async_make_request("POST", url, body_slimmer(body))
                return result.json().get("guid", NO_ELEMENTS_FOUND)
            else:
                body = {
                    "class": "FindPropertyNameProperties",
                    "propertyValue": display_name,
                    "propertyName": property_name,
                    "forLineage": for_lineage,
                    "forDuplicateProcessing": False,
                    "effectiveTime": None,
                }
                url = (
                    f"{self.platform_url}/servers/{view_server}/api/open-metadata/classification-explorer/"
                    f"elements/guid-by-unique-name"
                )

                result = await self._async_make_request("POST", url, body_slimmer(body))
                return result.json().get("guid", NO_ELEMENTS_FOUND)
        else:
            additional_info = {
                "reason": "Neither server_guid nor server_name were provided - please provide.",
                "parameters": (f"GUID={guid}, display_name={display_name}, property_name={property_name},"
                               f"qualified_name={qualified_name}, tech_type={tech_type}")
            }
            raise PyegeriaInvalidParameterException(None, None, additional_info)

    #
    # Include basic functions for finding elements and relationships.
    #

    def __get_guid__(
            self,
            guid: Optional[str] = None,
            display_name: Optional[str] = None,
            property_name: str = "qualifiedName",
            qualified_name: Optional[str] = None,
            tech_type: Optional[str] = None,
            organization_name: Optional[str] = None,
    ) -> str:
        """Helper function to return a server_guid - one of server_guid, qualified_name or display_name should
        contain information. If all are None, an exception will be thrown. If all contain
        values, server_guid will be used first, followed by qualified_name.  If the tech_type is supplied and the
        property_name is qualifiedName then the display_name will be pre-pended with the tech_type name to form a
        qualifiedName.

        When property_name is "resourceName", the display_name is prefixed with <organization_name>. to form the
        Egeria resource name convention. The organization_name falls back to self.organization_name if not supplied.
        Sync version.
        """
        result = run_sync(
            self.__async_get_guid__(
                guid, display_name, property_name, qualified_name, tech_type, organization_name
            )
        )
        return result

    def _resolved_server_guid(
            self,
            server_guid: Optional[str] = None,
            display_name: Optional[str] = None,
            property_name: str = "resourceName",
            qualified_name: Optional[str] = None,
            tech_type: Optional[str] = None,
            organization_name: Optional[str] = None,
    ) -> str:
        """The GUID of the server to act on, found as `__get_guid__` does. Raises PyegeriaInvalidParameterException
        when nothing matches, so a server command never goes to Egeria with "No elements found" in place of a GUID."""
        guid = self.__get_guid__(server_guid, display_name, property_name, qualified_name, tech_type, organization_name)
        if not guid or guid == NO_ELEMENTS_FOUND:
            looked_up = f"{property_name} {display_name!r}"
            org = organization_name or self.organization_name
            if property_name == "resourceName" and org and not (display_name or "").startswith(f"{org}."):
                looked_up = f"resourceName '{org}.{display_name}'"
            raise PyegeriaInvalidParameterException(additional_info={
                "reason": f"No server found for display_name={display_name!r}, qualified_name={qualified_name!r} "
                          f"(looked up as {looked_up})."})
        return guid

    async def _async_get_valid_metadata_values(
        self,
        property_name: str,
        type_name: Optional[str] = None,
    ) -> list:
        """
        Fetch valid values for a property. If found in cache, return from cache.
        Otherwise, fetch from Egeria and cache the result.
        Async version.

        Returns the valid values: [] means Egeria answered and holds none. A failed lookup (timeout, connection,
        HTTP or Egeria error) RAISES, and is not cached; it used to return [] and read as "no valid values" (PY-67).
        """
        cache_key = f"{property_name}:{type_name}"
        if cache_key in self._valid_value_cache:
            return self._valid_value_cache[cache_key]

        url = (
            f"{self.platform_url}/servers/{self.server_name}/api/open-metadata/valid-metadata"
            f"/get-valid-metadata-values/{property_name}"
        )
        if type_name:
            url += f"?typeName={type_name}"
        else:
            url += "?typeName="

        try:
            resp = await self._async_make_request("GET", url)
            elements = resp.json().get("elements", [])
        except Exception as e:
            logger.error(f"Error fetching valid values for {property_name}: {e}")
            raise
        self._valid_value_cache[cache_key] = elements
        return elements

    def get_valid_metadata_values(
        self,
        property_name: str,
        type_name: Optional[str] = None,
    ) -> list:
        """
        Synchronous version of _async_get_valid_metadata_values.
        """
        return run_sync(
            self._async_get_valid_metadata_values(property_name, type_name)
        )

    def __create_qualified_name__(self, type_name: str, display_name: str, local_qualifier: Optional[str] = None,
                                  version_identifier: Optional[str] = None) -> str:
        """Helper function to create a qualified name for a given type and display name.
           If present, the local qualifier will be prepended to the qualified name."""
        effective_local_qualifier = local_qualifier or self.local_qualifier or os.environ.get("EGERIA_LOCAL_QUALIFIER")

        if display_name is None:
            additional_info = {"reason": "Display name is missing - please provide.", }
            raise PyegeriaInvalidParameterException(additional_info=additional_info)
        display_name = re.sub(r'\s', '-', display_name.strip())  # This changes spaces between words to -; removing
        q_name = f"{type_name}::{display_name}"
        if effective_local_qualifier:
            q_name = f"{effective_local_qualifier}::{q_name}"
        if version_identifier:
            q_name = f"{q_name}::{version_identifier}"
        return q_name

#
# Basic Asset commands
#






    async def _async_get_relationships_with_property_value(
            self,
            relationship_type: str,
            property_value: str,
            property_names: list[str],
            effective_time: Optional[str] = None,
            for_lineage: Optional[bool] = None,
            for_duplicate_processing: Optional[bool] = None,
            start_from: int = 0,
            page_size: int = max_paging_size,
            timeout: int = default_timeout,
    ) -> list | str:
        """
        Retrieve relationships of the requested relationship type name and with the requested a value found in
        one of the relationship's properties specified.  The value must match exactly. Async version.

        https://egeria-project.org/types/

        Parameters
        ----------
        relationship_type: str
            - the type of relationship to navigate to related elements
        property_value: str
            - property value to be searched.
        property_names: [str]
            - property names to search in.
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
        PyegeriaInvalidParameterException
            One of the parameters is null or invalid (for example, bad URL or invalid values).
        PyegeriaAPIException
            The server reported an error while processing a valid request.
        PyegeriaUnauthorizedException
            The requesting user is not authorized to issue this request.
        """

        body = {
            "class": "FindPropertyNamesProperties",
            "metadataElementTypeName": relationship_type,
            "propertyValue": property_value,
            "propertyNames": property_names,
            "effectiveTime": effective_time,
            "forLineage": for_lineage,
            "forDuplicateProcessing": for_duplicate_processing,
            "startFrom": start_from,
            "pageSize": page_size,
        }

        url = (
            f"{self.platform_url}/servers/{self.server_name}/api/open-metadata/classification-explorer/relationships/"
            f"with-exact-property-value"
        )

        response: Response = await self._async_make_request(
            "POST", url, body_slimmer(body), timeout=timeout
        )
        rels = self._elements_noting_page_cap(response, NO_ELEMENTS_FOUND, key="relationships")
        if type(rels) is list:
            if len(rels) == 0:
                return NO_ELEMENTS_FOUND
        return rels

    def get_relationships_with_property_value(
            self,
            relationship_type: str,
            property_value: str,
            property_names: list[str],
            effective_time: Optional[str] = None,
            for_lineage: Optional[bool] = None,
            for_duplicate_processing: Optional[bool] = None,
            start_from: int = 0,
            page_size: int = max_paging_size,
            timeout: int = default_timeout,
    ) -> list | str:
        """
        Retrieve relationships of the requested relationship type name and with the requested a value found in
        one of the relationship's properties specified.  The value must match exactly.

        Parameters
        ----------
        relationship_type: str
            - the type of relationship to navigate to related elements
        property_value: str
            - property value to be searched.
        property_names: [str]
            - property names to search in.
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
        PyegeriaInvalidParameterException
            One of the parameters is null or invalid (for example, bad URL or invalid values).
        PyegeriaAPIException
            The server reported an error while processing a valid request.
        PyegeriaUnauthorizedException
            The requesting user is not authorized to issue this request.
        """

        response = run_sync(
            self._async_get_relationships_with_property_value(
                relationship_type,
                property_value,
                property_names,
                effective_time,
                for_lineage,
                for_duplicate_processing,
                start_from,
                page_size,
                timeout,
            )
        )
        return response

    @dynamic_catch
    async def _async_get_elements_by_property_value(
            self,
            property_value: str,
            property_names: list[str],
            metadata_element_type: Optional[str] = None,
            effective_time: Optional[str] = None,
            for_lineage: Optional[bool] = None,
            for_duplicate_processing: Optional[bool] = None,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: str | dict | None = None,
            timeout: int = default_timeout,
            **kwargs
    ) -> list | dict | str:
        """
        Retrieve elements by a value found in one of the properties specified.  The value must match exactly.
        An open metadata type name may be supplied to restrict the results. Async version.

        https://egeria-project.org/types/

        Parameters
        ----------
        property_value: str
            - property value to be searched.
        property_names: [str]
            - property names to search in.
        metadata_element_type : str, default = None
            - open metadata type to be used to restrict the search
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
        output_format: str, default = "JSON"
            - output type - JSON, MD, MERMAID, REPORT, LIST...
        report_spec: str, optional = None
            - Report specification for the returned output
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException

        """

        body = {
            "class": "FindPropertyNamesProperties",
            "metadataElementTypeName": metadata_element_type,
            "propertyValue": property_value,
            "propertyNames": property_names,
            "effectiveTime": effective_time,
            "startFrom": start_from,
            "pageSize": page_size,
            "forLineage": for_lineage,
            "forDuplicateProcessing": for_duplicate_processing,
            **kwargs
        }
        validated_body = self._validate_body(FindPropertyNamesRequestBody.model_validate, body)

        url = f"{self.platform_url}/servers/{self.server_name}/api/open-metadata/classification-explorer/elements/by-exact-property-value"

        response: Response = await self._async_make_request(
            "POST", url, validated_body.model_dump_json(exclude_none=True), timeout=timeout
        )

        elements = self._elements_noting_page_cap(response, NO_ELEMENTS_FOUND)
        if type(elements) is list:
            if len(elements) == 0:
                elements = NO_ELEMENTS_FOUND
        
        if elements == NO_ELEMENTS_FOUND:
            return NO_ELEMENTS_FOUND

        if output_format.upper() != 'JSON':
            return self._generate_referenceable_output(elements=elements, search_string=property_value,
                                                       element_type_name=metadata_element_type,
                                                       output_format=output_format, report_spec=report_spec, **kwargs)
        return elements

    @dynamic_catch
    def get_elements_by_property_value(
            self,
            property_value: str,
            property_names: list[str],
            metadata_element_type: Optional[str] = None,
            effective_time: Optional[str] = None,
            for_lineage: Optional[bool] = None,
            for_duplicate_processing: Optional[bool] = None,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: str | dict | None = None,
            timeout: int = default_timeout,
            **kwargs
    ) -> list | dict | str:
        """
        Retrieve elements by a value found in one of the properties specified.  The value must match exactly.
        An open metadata type name may be supplied to restrict the results.

        https://egeria-project.org/types/

        Parameters
        ----------
        property_value: str
            - property value to be searched.
        property_names: [str]
            - property names to search in.
        metadata_element_type : str, default = None
            - open metadata type to be used to restrict the search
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
        output_format: str, default = "JSON"
            - output type - JSON, MD, MERMAID, REPORT, LIST...
        report_spec: str, optional = None
            - Report specification for the returned output
        timeout: int, default = default_timeout
            - http request timeout for this request

        Returns
        -------
        [dict] | str
            Returns a string if no elements found and a list of dict of elements with the results.

        Raises
        ------
        PyegeriaException.
        """

        response = run_sync(
            self._async_get_elements_by_property_value(property_value, property_names, metadata_element_type,
                                                       effective_time, for_lineage, for_duplicate_processing,
                                                       start_from, page_size, output_format, report_spec, timeout,
                                                       **{"starts_with": False, "ends_with": False, "ignore_case": True, **kwargs})
        )
        return response

    async def _async_get_guid_for_name(
            self, name: str, property_name: list[str] = ["qualifiedName", "displayName", "resourceName","identifier"],
            type_name: str = None

    ) -> list | str:
        """
        Retrieve the guid associated with the supplied element name.
        If more than one element returned, an exception is thrown. Async version.

        Parameters
        ----------
        name: str
            - element name to be searched.
        property_name: [str], default = ["qualifiedName","displayName"]
            - properties to search in.
        type_name: str, default = "ValidMetadataValue"
            - metadata element type name to be used to restrict the search
        Returns
        -------
        str
            Returns the guid of the element.

        Raises
        ------
        PyegeriaException
        """

        elements = await self._async_get_elements_by_property_value(name, property_name, type_name,
                                                                     starts_with=False, ends_with=False, ignore_case=True)

        if isinstance(elements, list|dict):
            if len(elements) == 0:
                return NO_ELEMENTS_FOUND
            elif len(elements) > 1:
                raise PyegeriaException(context={"issue": "Multiple elements found for supplied name!"})
            elif len(elements) == 1:
                return elements[0]["elementHeader"]["guid"]
        else:
            return NO_ELEMENTS_FOUND
        return elements

    def get_guid_for_name(
            self, name: str, property_name: list[str] = ["qualifiedName", "displayName","resourceName","identifier"],
            type_name: str = None
    ) -> list | str:
        """
        Retrieve the guid associated with the supplied element name.
        If more than one element returned, an exception is thrown.

        Parameters
        ----------
        name: str
            - element name to be searched.
        property_name: [str], default = ["qualifiedName","displayName"]
            - properties to search in.
        type_name: str, default = "ValidMetadataValue"
            - metadata element type name to be used to restrict the search
        Returns
        -------
        str
            Returns the guid of the element.

        Raises
        ------
        PyegeriaException
        """

        response = run_sync(
            self._async_get_guid_for_name(name, property_name, type_name)
        )
        return response

    async def _async_lookup_guid_for_name(
            self, name: str, property_name: list[str] = ["qualifiedName", "displayName", "resourceName", "identifier"],
            type_name: str = None, max_pages: int = 10):
        """The three-way form of `_async_get_guid_for_name` (pager step 5, the exists-lookups ruling): a
        `pyegeria.core.paging.Exists` -- "found" (an element whose `property_name` equals `name` exactly was
        read; `matches` holds them), "absent" (the read reached the end) or "unknown". The by-property-value
        read is NULL_NOT_END, so it is never "absent" before Egeria returns [] for a filtered page: a write
        guard must treat "unknown" as "don't create; say so". It stops at the first page with a match, so it
        never proves the name unique; more than one match read raises, as `_async_get_guid_for_name` does.
        `_async_get_guid_for_name`'s own return is unchanged."""
        from pyegeria.core.paging import async_exists

        async def fetch(start, size):
            return await self._async_get_elements_by_property_value(name, property_name, type_name,
                                                                    start_from=start, page_size=size,
                                                                    starts_with=False, ends_with=False, ignore_case=True)

        def match(el):
            props = (el.get("properties") or {}) if isinstance(el, dict) else {}
            return any(props.get(p) == name for p in property_name)

        found = await async_exists(fetch, match, method="_async_get_elements_by_property_value",
                                   max_pages=max_pages, client=self)   # trusted on a #9453 platform (step 6)
        if len(found.matches) > 1:
            raise PyegeriaException(context={"issue": "Multiple elements found for supplied name!"})
        return found

    async def _async_get_element_by_guid_(self, element_guid: str) -> dict | str:
        """
            Simplified, internal version of get_element_by_guid found in Classification Manager.
            Retrieve an element by its guid.  Async version.

        Parameters
        ----------
        element_guid: str
            - unique identifier for the element

        Returns
        -------
        dict | str
            Returns a string if no element found; otherwise a dict of the element.

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.
        """

        body = {
            "class": "EffectiveTimeQueryRequestBody",
            "effectiveTime": None,
        }

        url = (f"{self.platform_url}/servers/{self.server_name}/api/open-metadata/classification-explorer/elements/"
               f"{element_guid}?forLineage=false&forDuplicateProcessing=false")

        response: Response = await self._async_make_request("POST", url, body_slimmer(body))

        elements = response.json().get("element", NO_ELEMENTS_FOUND)

        return elements

    def _get_element_by_guid_(self, element_guid: str) -> dict | str:
        """
            Simplified, internal version of get_element_by_guid found in Classification Manager.
            Retrieve an element by its guid.

        Parameters
        ----------
        element_guid: str
            - unique identifier for the element

        Returns
        -------
        dict | str
            Returns a string if no element found; otherwise a dict of the element.

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.
        """
        result = run_sync(
            self._async_get_element_by_guid_(
                element_guid
            )
        )
        return result


    @deprecated_names(metadata_element_type_name="metadata_element_type")
    async def _async_get_related_elements_with_property_value(
            self,
            element_guid: str,
            relationship_type: str,
            property_value: str,
            property_names: list[str],
            metadata_element_type: Optional[str] = None,
            start_at_end: int = 1,
            effective_time: Optional[str] = None,
            for_lineage: Optional[bool] = None,
            for_duplicate_processing: Optional[bool] = None,
            start_from: int = 0,
            page_size: int = 0,
            timeout: int = default_timeout,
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
        property_names: [str]
            - property names to search in.
        metadata_element_type : str, default = None
            - restrict search to elements of this open metadata type
        start_at_end: int, default = 1
            - The end of the relationship to start from - typically End1
            - open metadata type to be used to restrict the search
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
        """

        body = {
            "class": "FindPropertyNamesProperties",
            "metadataElementTypeName": metadata_element_type,
            "propertyValue": property_value,
            "propertyNames": property_names,
            "effectiveTime": effective_time,
            "forLineage": for_lineage,
            "forDuplicateProcessing": for_duplicate_processing,
            "startFrom": start_from,
            "pageSize": page_size
        }

        url = (
            f"{self.platform_url}/servers/{self.server_name}/api/open-metadata/classification-explorer/elements/{element_guid}"
            f"/by-relationship/{relationship_type}/with-exact-property-value?startingAtEnd={start_at_end}"
        )

        response: Response = await self._async_make_request(
            "POST", url, body_slimmer(body), timeout=timeout
        )
        elements = self._elements_noting_page_cap(response, NO_ELEMENTS_FOUND)
        if type(elements) is list:
            if len(elements) == 0:
                return NO_ELEMENTS_FOUND
        return elements

    async def _async_get_connector_guid(self, connector_name: str) -> str:
        """Get the guid of a connector. Async version.
            Parameters:
                connector_name (str): The name of the connector to retrieve the guid for.
            Returns:
                str: The guid of the connector.
        """
        rel = await self._async_get_relationships_with_property_value(
            relationship_type="RegisteredIntegrationConnector",
            property_names=["connectorName"],
            property_value=connector_name,
        )
        if rel == "No elements found":
            logger.error(f"\n\n===> No connector found with name '{connector_name}'\n\n")
            return "No connector found"
        connector_guid = rel[0]['end2']['guid']

        if connector_guid is None:
            logger.error(f"\n\n===> No connector found with name '{connector_name}'\n\n")
            return "No connector found"

        return connector_guid

    def get_connector_guid(self, connector_name: str) -> str:
        """Get the guid of a connector.
            Parameters:
                connector_name (str): The name of the connector to retrieve the guid for.
            Returns:
                str: The guid of the connector.
        """

        result = run_sync(
            self._async_get_connector_guid(
                connector_name
            )
        )
        return result

    async def _async_add_archive_file(
            self,
            archive_file: str,
            server_guid: Optional[str] = None,
            display_name: Optional[str] = None,
            qualified_name: Optional[str] = None,
            timeout: int = 120,
            organization_name: Optional[str] = None,
    ) -> None:
        """Add a new open metadata archive to running OMAG Server's repository.
            An open metadata archive contains metadata types and instances.  This operation loads an open metadata archive
            that is stored in the named file.  It can be used with OMAG servers that are of type Open Metadata Store.
            Async version.

            https://egeria-project.org/concepts/open-metadata-archives/

        Parameters
        ----------
        archive_file: str
            Open metadata archive file to load.
        server_guid : str, default = None
            Identity of the server to act on. If not specified, qualified_name or server_name must be.
        display_name: str, default = None
            Name of server to act on. If not specified, server_guid or qualified_name must be.
        qualified_name: str, default = None
            Unique name of server to act on. If not specified, server_guid or server_name must be.
        timeout: int, optional
           Time out for the rest call.

        Returns
        -------
        Response
          None

        Raises
        ------
        PyegeriaInvalidParameterException
        PyegeriaAPIException
        PyegeriaUnauthorizedException

        """
        server_guid = self._resolved_server_guid(
            server_guid,
            display_name,
            "resourceName",
            qualified_name,
            "Metadata Access Server",
            organization_name=organization_name,
        )

        url = f"{self.command_root}runtime-manager/omag-servers/{server_guid}/instance/load/open-metadata-archives/file"

        await self._async_make_request(
            "POST-DATA", url, archive_file, timeout=timeout
        )


    def add_archive_file(
            self,
            archive_file: str,
            server_guid: Optional[str] = None,
            display_name: Optional[str] = None,
            qualified_name: Optional[str] = None,
            timeout: int = 120,
            organization_name: Optional[str] = None,
    ) -> None:
        """Add a new open metadata archive to running OMAG Server's repository.
            An open metadata archive contains metadata types and instances.  This operation loads an open metadata archive
            that is stored in the named file.  It can be used with OMAG servers that are of type Open Metadata Store.

            https://egeria-project.org/concepts/open-metadata-archives/

        Parameters
        ----------
        archive_file: str
            Open metadata archive file to load.
        server_guid : str, default = None
            Identity of the server to act on. If not specified, qualified_name or server_name must be.
        display_name: str, default = None
            Name of server to act on. If not specified, server_guid or qualified_name must be.
        qualified_name: str, default = None
            Unique name of server to act on. If not specified, server_guid or server_name must be.
        timeout: int, optional, default = 60 seconds

        Returns
        -------
        Response
           None

        Raises
        ------
        PyegeriaInvalidParameterException
        PyegeriaAPIException
        PyegeriaUnauthorizedException

        """

        run_sync(
            self._async_add_archive_file(
                archive_file, server_guid, display_name, qualified_name, timeout, organization_name
            )
        )
        return

    #
    #   Common feedback commands
    #

    def make_feedback_qn(self, feedback_type, src_guid, display_name=None) -> str:
        timestamp = int(time.time())
        if display_name is None:
            return f"{feedback_type}::{src_guid}::{self.user_id}::{timestamp}"
        else:
            return f"{feedback_type}::{src_guid}::{self.user_id}::{display_name}::{timestamp}"


    async def _async_add_comment_to_element(
            self,
            element_guid: str,
            comment: Optional[str] = None,
            comment_type: str = "STANDARD_COMMENT",
            body: dict = None,
    ) -> dict | str:
        """
        Creates a comment and attaches it to an element.

        Parameters
        ----------

        element_guid: str
            - unique id for the element.
        comment: str
            - The text of the comment.

        comment_type: str
            - the type of comment, default is STANDARD_COMMENT.
        body
            - containing type of comment enum and the text of the comment. Body overrides other parameters if present.
        Returns
        -------
        ElementGUID

        Raises
        ------
        PyEgeriaException

        """
        if body is None:
            if comment_type not in COMMENT_TYPES:
                context = {"issue": "Invalid comment type"}
                raise PyegeriaInvalidParameterException(context=context)
            body = {
                "class": "NewAttachmentRequestBody",
                "properties": {
                    "class": "CommentProperties",
                    "qualifiedName": self.make_feedback_qn("Comment", element_guid),
                    "description": comment,
                    "commentType": comment_type
                }
            }
        elif body is None and comment is None:
            context = {"issue": "Invalid comment and body not provided"}
            raise PyegeriaInvalidParameterException(context=context)

        url = f"{self.command_root}feedback-manager/elements/{element_guid}/comments"
        response = await self._async_make_request("POST", url, body)
        return response.json()

    def add_comment_to_element(
            self,
            element_guid: str,
            comment: Optional[str] = None,
            comment_type: str = "STANDARD_COMMENT",
            body: dict = None,
    ) -> dict | str:
        """
        Creates a comment and attaches it to an element.

        Parameters
        ----------

        element_guid
            - String - unique id for the element.
        comment: str
            - The text of the comment.
        comment_type
            - String - the type of comment, default is STANDARD_COMMENT.
        body
            - containing type of comment enum and the text of the comment. Body overrides other parameters if present.

        Returns
        -------
        ElementGUID

        Raises
        ------
        PyEgeriaException
        """

        response = run_sync(
            self._async_add_comment_to_element(element_guid, comment, comment_type, body)
        )
        return response

    async def _async_update_comment(
            self,
            comment_guid: str,
            comment: Optional[str] = None,
            comment_type: str = "STANDARD_COMMENT",
            body: Optional[dict | UpdateElementRequestBody] = None,
            merge_update: bool = True,
    ) -> None:
        """
        Updates a comment.

        Parameters
        ----------

        comment_guid: str
            - unique id for the comment.
        comment: str
            - The text of the comment.

        comment_type: str
            - the type of comment, default is STANDARD_COMMENT.
        body: dict | UpdateElementRequestBody
            - containing type of comment enum and the text of the comment. Body overrides other parameters if present.
        merge_update: bool
        - Whether to merge the updated attributes or replace them.

        Returns
        -------
        None

        Raises
        ------
        PyEgeriaException

        """
        if body is None and comment:
            if comment_type not in COMMENT_TYPES:
                context = {"issue": "Invalid comment type"}
                raise PyegeriaInvalidParameterException(context=context)
            body = {
                "class": "UpdateElementRequestBody",
                "mergeUpdate": merge_update,
                "properties": {
                    "class": "CommentProperties",
                    "description": comment,
                    "commentType": comment_type
                }
            }
        elif body is None and comment is None:
            context = {"issue": "Invalid comment and body not provided"}
            raise PyegeriaInvalidParameterException(context=context)

        # Workaround for ISSUE-14: fetch qualifiedName if missing from body properties
        if isinstance(body, UpdateElementRequestBody):
            props = body.properties
        else:
            if "properties" not in body:
                body["properties"] = {}
            props = body["properties"]

        if not props.get("qualifiedName"):
            try:
                current_comment = await self._async_get_comment_by_guid(comment_guid)
                if isinstance(current_comment, dict):
                    # Check for qualifiedName in properties or header
                    qn = current_comment.get("properties", {}).get("qualifiedName")
                    if not qn:
                        qn = current_comment.get("elementHeader", {}).get("qualifiedName")

                    if qn:
                        props["qualifiedName"] = qn
            except Exception as e:
                logger.warning(f"Failed to fetch existing comment {comment_guid} for qualifiedName workaround: {e}")

        url = f"{self.command_root}feedback-manager/comments/{comment_guid}/update"
        await self._async_update_element_body_request(url, ["Comment"], body)

    def update_comment(
            self,
            comment_guid: str,
            comment: Optional[str] = None,
            comment_type: str = "STANDARD_COMMENT",
            body: Optional[dict | UpdateElementRequestBody] = None,
            merge_update: bool = True,
    ) -> None:
        """
        Creates a comment and attaches it to an element.

        Parameters
        ----------

        comment_guid
            - String - unique id for the comment.
        comment: str
            - The text of the comment.
        comment_type
            - String - the type of comment, default is STANDARD_COMMENT.
        body
            - containing type of comment enum and the text of the comment. Body overrides other parameters if present.
        merge_update: bool
            - Whether to merge the updated attributes or replace them.
        Returns
        -------
        ElementGUID

        Raises
        ------
        PyEgeriaException

        """

        run_sync(
            self._async_update_comment(comment_guid, comment, comment_type, body, merge_update)
        )

    async def _async_setup_accepted_answer(
            self,
            question_comment_guid: str,
            answer_comment_guid: str,

    ) -> None:
        """
        Link a comment that contains the best answer to a question posed in another comment. Async version.

        Parameters
        ----------

        question_comment_guid: str
            - unique id for the question comment.
        answer_comment_guid: str
            - unique id for the answer comment.

        Returns
        -------
        None

        Raises
        ------
        PyEgeriaException

        """

        url = f"{self.command_root}feedback-manager/comments/questions/{question_comment_guid}/answers/{answer_comment_guid}"
        await self._async_make_request("POST", url)

    def setup_accepted_answer(
            self,
            question_comment_guid: str,
            answer_comment_guid: str,

    ) -> None:
        """
        Link a comment that contains the best answer to a question posed in another comment.

        Parameters
        ----------

        question_comment_guid: str
            - unique id for the question comment.
        answer_comment_guid: str
            - unique id for the answer comment.

        Returns
        -------
        None

        Raises
        ------
        PyEgeriaException

        """

        run_sync(
            self._async_setup_accepted_answer(question_comment_guid, answer_comment_guid)
        )

    async def _async_clear_accepted_answer(
            self,
            question_comment_guid: str,
            answer_comment_guid: str,

    ) -> None:
        """
        Remove the accepted-answer link between a question comment and its answer. Async version.

        Parameters
        ----------
        question_comment_guid: str
            - unique id for the question comment.
        answer_comment_guid: str
            - unique id for the answer comment.

        Returns
        -------
        None

        Raises
        ------
        PyEgeriaException
        """

        url = f"{self.command_root}feedback-manager/comments/questions/{question_comment_guid}/answers/{answer_comment_guid}/remove"
        await self._async_make_request("POST", url)

    def setup_clear_answer(
            self,
            question_comment_guid: str,
            answer_comment_guid: str,

    ) -> None:
        """
        Remove the accepted-answer link between a question comment and its answer.

        Parameters
        ----------
        question_comment_guid: str
            - unique id for the question comment.
        answer_comment_guid: str
            - unique id for the answer comment.

        Returns
        -------
        None

        Raises
        ------
        PyEgeriaException
        """

        run_sync(
            self._async_clear_accepted_answer(question_comment_guid, answer_comment_guid)
        )

    async def _async_remove_comment_from_element(
            self,
            comment_guid: str,
            body: Optional[dict | DeleteElementRequestBody] = None,
            cascade_delete: bool = False,
    ) -> None:
        """
        Removes a comment added to the element by this user.

        This deletes the link to the comment, the comment itself and any comment replies attached to it.

        Parameters
        ----------
        comment_guid
            - String - unique id for the comment object
        server_name
            - name of the server instances for this request

        body
            - containing type of comment enum and the text of the comment.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Args:
            cascade_delete ():
        """

        url = f"{self.command_root}feedback-manager/comments/{comment_guid}/remove"
        await self._async_delete_element_request(url, body, cascade_delete)

    def remove_comment_from_element(
            self,
            comment_guid: str,
            body: Optional[dict | DeleteElementRequestBody] = None,
            cascade_delete: bool = False,

    ) -> None:
        """
        Remove a comment from an element added by this user.

        This deletes the link to the comment, the comment itself and any comment replies attached to it.

        Parameters
        ----------
        comment_guid: str
            - unique id for the comment object
        body: dict | DeleteElementRequestBody, optional
            - contains comment type and text
        cascade_delete: bool, default = False
            - whether to cascade delete

        Returns
        -------
        None

        Raises
        ------
        PyEgeriaException
        """
        run_sync(
            self._async_remove_comment_from_element(comment_guid, body, cascade_delete=cascade_delete)
        )

    @dynamic_catch
    async def _async_get_comment_by_guid(
            self,
            guid: str,
            graph_query_depth: int = 3,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | GetRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the requested comment. Async Version.

        Parameters
        ----------
        guid: str
            - unique identifier for the comment object.
        body
            - optional effective time

        Returns
        -------
        comment properties

        Raises
        ------
        PyegeriaException

        """

        url = f"{self.command_root}feedback-manager/comments/{guid}/retrieve"
        response = await self._async_get_guid_request(url, _type="Comment",
                                                      _gen_output=self._generate_comment_output,
                                                      graph_query_depth=graph_query_depth,
                                                      output_format=output_format, report_spec=report_spec,
                                                      body=body, **kwargs)

        return response

    @dynamic_catch
    def get_comment_by_guid(
            self,
            guid: str,
            graph_query_depth: int = 3,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | GetRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the requested comment.

        Parameters
        ----------
        guid: str
            - unique identifier for the comment object.
        body
            - optional effective time

        Returns
        -------
        comment properties

        Raises
        ------
        PyegeriaException
        """
        response = run_sync(
            self._async_get_comment_by_guid(guid, graph_query_depth, output_format, report_spec, body, **kwargs)
        )
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    async def _async_get_attached_comments(
            self,
            element_guid: str,
            metadata_element_type: str | None = "Comment",
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the comments attached to an element. Async Version.

        Parameters
        ----------
        element_guid: str
            - unique identifier for the element that the comments are connected to.
        body
            - optional effective time
        start_from
            - index of the list to start from (0 for start)
        page_size
            - maximum number of elements to return.

        Returns
        -------
        list of comments

        Raises
        ------
        PyegeriaException

        """

        url = f"{self.command_root}feedback-manager/elements/{element_guid}/comments/retrieve"
        return await self._async_get_results_body_request(url, _type=metadata_element_type,
                                                         _gen_output=self._generate_comment_output,
                                                         graph_query_depth=graph_query_depth,
                                                         start_from=start_from,
                                                         page_size=page_size, output_format=output_format,
                                                         report_spec=report_spec,
                                                         body=body, **kwargs)

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    def get_attached_comments(
            self, element_guid: str,
            metadata_element_type: str | None = "Comment",
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the comments attached to an element.

        Parameters
        ----------
        element_guid: str
            - unique identifier for the element that the comments are connected to.
        body
            - optional effective time
        start_from
            - index of the list to start from (0 for start)
        page_size
            - maximum number of elements to return.

        Returns
        -------
        list of comments

        Raises
        ------
        PyegeriaException
        """
        response = run_sync(
            self._async_get_attached_comments(element_guid, metadata_element_type, graph_query_depth,
                                              start_from, page_size, output_format, report_spec, body, **kwargs)
        )
        return response

    async def _async_find_comments(
            self,
            search_string: str = "*",
            classification_names: Optional[list[str]] = None,
            metadata_element_subtypes: list[str] = ["Comment"],
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = True,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | SearchStringRequestBody] = None,
            **kwargs
    ) -> dict | str:

        """
        Return the list of comments containing the supplied string. Async Version.

        Parameters
        ----------
        search_string : str, optional
            Search string to find in comments.
        classification_names : list[str], optional
            List of classification names to filter by.
        metadata_element_subtypes : list[str], default ["Comment"]
            List of metadata element subtypes to search.
        starts_with : bool, optional
            Does the value start with the supplied string?
        ends_with : bool, optional
            Does the value end with the supplied string?
        ignore_case : bool, optional
            Should the search ignore case?
        start_from : int, default 0
            Index of the list to start from (0 for start).
        page_size : int, default max_paging_size
            Maximum number of elements to return.
        output_format : str, default "JSON"
            Output format for the response.
        report_spec : str | dict, optional
            Output format set for the response.
        body : dict | SearchStringRequestBody, optional
            Body of the request. Details of the body override other parameters if present.
        **kwargs : dict, optional
            Additional parameters supported by the underlying find request:
            
            - anchor_domain : str - Domain to anchor the search
            - metadata_element_type : str - Specific metadata element type
            - skip_relationships : list[str] - Relationship types to skip
            - include_only_relationships : list[str] - Only include these relationship types
            - skip_classified_elements : list[str] - Skip elements with these classifications
            - include_only_classified_elements : list[str] - Only include elements with these classifications
            - graph_query_depth : int - Depth of graph traversal (default 3)
            - governance_zone_filter : list[str] - Filter by governance zones
            - as_of_time : str - Historical query time
            - effective_time : str - Effective time for the query
            - relationship_page_size : int - Page size for relationships
            - limit_results_by_status : list[str] - Element status: ACTIVE (default) and/or DELETED
            - sequencing_order : str - Order of results
            - sequencing_property : str - Property to sequence by
            - property_names : list[str] - Specific properties to search

        Returns
        -------
        dict | str
            List of comment objects in the requested format.

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        The **kwargs parameter allows advanced users to access all parameters supported by the
        underlying _async_find_request helper method. Common parameters are explicitly listed
        in the signature for discoverability, while advanced parameters can be passed via kwargs.

        Examples
        --------
        Basic usage:
            >>> comments = await client._async_find_comments("test", starts_with=True)
        
        Advanced usage with kwargs:
            >>> comments = await client._async_find_comments(
            ...     "test",
            ...     starts_with=True,
            ...     graph_query_depth=5,
            ...     governance_zone_filter=["zone1"]
            ... )
        """

        url = f"{self.command_root}feedback-manager/comments/by-search-string"
        
        # Build params dict with explicit parameters
        params = {
            'search_string': search_string,
            'classification_names': classification_names,
            'metadata_element_subtypes': metadata_element_subtypes,
            'starts_with': starts_with,
            'ends_with': ends_with,
            'ignore_case': ignore_case,
            'start_from': start_from,
            'page_size': page_size,
            'output_format': output_format,
            'report_spec': report_spec,
            'body': body
        }
        # Merge with any additional kwargs, removing None values
        params.update(kwargs)
        # Filter out None values, but keep search_string even if None (it's required)
        params = {k: v for k, v in params.items() if v is not None or k == 'search_string'}
        
        response = await self._async_find_request(url, _type="Comment", _gen_output=self._generate_comment_output,
                                                  **params)

        return response

    def find_comments(
            self,
            search_string: str = "*",
            classification_names: Optional[list[str]] = None, metadata_element_subtypes: list[str] = ["Comment"],
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = True,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | SearchStringRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the list of comments containing the supplied string. Async Version.

        Parameters
        ----------
        search_string
            - search string and effective time.

        starts_with
            - does the value start with the supplied string?
        ends_with
            - does the value end with the supplied string?
        ignore_case
            - should the search ignore case?
        start_from
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        output_format
            - output format for the response
        report_spec
            - output format set for the response
        body
            - body of the request. Details of the body overrides other parameters if present.

        Returns
        -------
        list of comment objects

        Raises
        ------
        PyegeriaException

        Args:
            classification_names ():
            metadata_element_subtypes ():


        """
        resp = run_sync(
            self._async_find_comments(search_string, classification_names, metadata_element_subtypes, starts_with,
                                      ends_with, ignore_case, start_from, page_size, output_format, report_spec, body, **kwargs)
        )

        return resp

    async def _async_refresh_report_spec(self, report_spec: Any, kwargs: dict) -> Any:
        """Fetch-on-call (RS-EGERIA-TIER, §7a): pop `refresh_spec` from a request's kwargs and, when it
        is true, fetch the named report spec from Egeria for this call. Returns the name the call should
        use (an in-process "egeria:<label>@v<N>" for a fetched spec). A failed fetch raises with words;
        it never falls back to the cached copy."""
        if not kwargs.pop("refresh_spec", False):
            return report_spec
        if not isinstance(report_spec, str) or not report_spec:
            raise ValueError("refresh_spec=True needs report_spec to name a report spec")
        from pyegeria.view.egeria_spec_cache import async_fetch_spec_for_call
        return await async_fetch_spec_for_call(self, report_spec)

    def _generate_formatted_output(
            self,
            elements: dict | list[dict],
            query_string: Optional[str] = None,
            entity_type: str = "Referenceable",
            output_format: str = "DICT",
            extract_properties_func: Optional[Callable] = None,
            report_spec: Optional[dict | str] = None,
            **kwargs
    ) -> str | list[dict]:
        """Centralized output generation logic for OMVS managers.

        Args:
            elements: Raw elements to format.
            query_string: Search or filter string. If None, derived from kwargs.
            entity_type: Type of the entity for reporting.
            output_format: Desired format (DICT, MD, etc.).
            extract_properties_func: Callback to extract properties from a single element.
            report_spec: Optional specification (by label or dict).
            **kwargs: Passed through to resolve_output_formats and generate_output.
        """
        if output_format.upper() == "JSON":
            return elements
        # The EGERIA tier is read for this client's credential, not the process fallback (spec-cache T2).
        from pyegeria.view.egeria_spec_cache import as_client
        with as_client(self):
            return ServerClient._generate_formatted_output_as_client(
                self, elements, query_string, entity_type, output_format, extract_properties_func, report_spec, **kwargs)

    def _spec_identity(self):
        """A context in which EGERIA-tier reads are for this client's credential (spec-cache T2)."""
        from pyegeria.view.egeria_spec_cache import as_client
        return as_client(self)

    def _generate_formatted_output_as_client(self, elements, query_string, entity_type, output_format,
                                             extract_properties_func, report_spec, **kwargs):
        # Resolve output formats structure
        output_formats = resolve_output_formats(
            entity_type,
            output_format,
            report_spec,
            default_label=entity_type,
            **kwargs
        )

        # Dynamic discovery of additional properties function
        get_additional_props_func = None
        if output_formats:
            get_additional_props_name = output_formats.get("get_additional_props", {}).get("function", None)
            if isinstance(get_additional_props_name, str):
                # Expecting something like "ClassName.method_name" or just "method_name"
                method_name = get_additional_props_name.split(".")[-1]
                if hasattr(self, method_name):
                    get_additional_props_func = getattr(self, method_name)

        # Priority: explicit query_string -> search_string -> filter_string
        if query_string is None:
            query_string = kwargs.get('search_string') or kwargs.get('filter_string')

        # Clean up kwargs to avoid multiple values for arguments we pass explicitly to generate_output
        for key in ['elements', 'search_string', 'filter_string', 'entity_type', 
                    'output_format', 'extract_properties_func', 
                    'get_additional_props_func', 'columns_struct']:
            kwargs.pop(key, None)

        result = generate_output(
            elements=elements,
            search_string=query_string,
            entity_type=entity_type,
            output_format=output_format,
            extract_properties_func=extract_properties_func,
            get_additional_props_func=get_additional_props_func,
            columns_struct=output_formats,
            **kwargs
        )
        if isinstance(report_spec, str) and isinstance(result, str):
            # Provenance footer for an Egeria-held spec on REPORT/MD/HTML (RS-EGERIA-TIER §7a).
            from pyegeria.view.base_report_formats import add_spec_footer
            result = add_spec_footer(result, report_spec, output_format)
        return result

    def _generate_comment_output(self, elements: dict | list[dict], search_string: Optional[str] = None,
                                 element_type_name: Optional[str] = None,
                                 output_format: str = 'DICT',
                                 report_spec: dict | str = None,
                                 **kwargs) -> str | list[dict]:
        return self._generate_formatted_output(
            elements=elements,
            query_string=search_string,
            entity_type=element_type_name or 'Comment',
            output_format=output_format,
            extract_properties_func=self._extract_comment_properties,
            report_spec=report_spec,
            **kwargs
        )

    #
    # Note log
    #

    @dynamic_catch
    async def _async_create_note_log(
            self,
            element_guid: Optional[str] = None,
            display_name: Optional[str] = None,
            description: Optional[str] = None,
            body: dict = None,
    ) -> str:
        """
        Creates a new noteLog and returns the unique identifier for it. Async Version.

        Parameters
        ----------
        element_guid: str, optional
            - unique identifier of the element where the note log is attached
        display_name: str, optional
            - name of the note log
        description: str, optional
            - text of the note log
        body
            - contains the name of the log and text. If present, the contents overrides
              the supplied parameters. If no element is provided, the property class must be "NewElementRequestBody".

        Returns
        -------
        ElementGUID

        Raises
        ------
        PyegeriaException
        Notes:
        ------
        Sample Body (simple version attaching to an associated element):

        {
            "class" : "NewAttachmentRequestBody",
            "initialClassifications": {
              "ZoneMembership" : {
                "class" : "ZoneMembershipProperties",
                "zoneMembership" : [ "erinoverview", "peterprofile" ]
              }
            },
            "properties": {
              "class": "NoteLogProperties",
              "qualifiedName": "Add unique name here",
              "displayName": "Add name here",
              "description": "Add description here",
              "additionalProperties": {
                "propertyName 1": "property value 1",
                "propertyName 2": "property value 2"
              }
            }
        }

        Full feature version allowing optional standalone use or attachment to an additional element:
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
            "class": "NoteLogProperties",
            "qualifiedName": "Add unique name here",
            "displayName": "Add name here",
            "description": "Add description here",
            "additionalProperties": {
              "propertyName 1": "property value 1",
              "propertyName 2": "property value 2"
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
        if body is None:
            if element_guid:
                body = {
                    "class": "NewAttachmentRequestBody",
                    "properties": {
                        "class": "NoteLogProperties",
                        "typeName": "NoteLog",
                        "displayName": display_name,
                        "qualifiedName": self.make_feedback_qn("NoteLog", element_guid, display_name),
                        "description": description,
                    }
                }
            else:
                body = {
                    "class": "NewElementRequestBody",
                    "properties": {
                        "class": "NoteLogProperties",
                        "typeName": "NoteLog",
                        "displayName": display_name,
                        "qualifiedName": self.make_feedback_qn("NoteLog", None, display_name),
                        "description": description,
                    }
                }

        elif body is not None and body.get("class") not in ["NewAttachmentRequestBody", "NewElementRequestBody"]:
            # Wrap properties in a request body if they aren't already
            if element_guid:
                body = {
                    "class": "NewAttachmentRequestBody",
                    "properties": body
                }
            else:
                body = {
                    "class": "NewElementRequestBody",
                    "properties": body
                }

        elif body is None and display_name is None:
            context = {"issue": "Invalid display name and body not provided"}
            raise PyegeriaInvalidParameterException(context=context)

        if element_guid:
            url = f"{self.command_root}feedback-manager/elements/{element_guid}/note-logs"
            return await self._async_create_attachment_body_request(url, ["NoteLogProperties"], body)
        else:
            url = f"{self.command_root}feedback-manager/assets"
            return await self._async_create_element_body_request(url, ["NoteLogProperties"], body)

    @dynamic_catch
    def create_note_log(
            self,
            element_guid: Optional[str] = None,
            display_name: Optional[str] = None,
            description: Optional[str] = None,
            body: dict = None,
    ) -> str:
        """
        Creates a new noteLog and returns the unique identifier for it.

        Parameters
        ----------
        element_guid, str, optional
            - unique identifier of the element where the note log is attached
        display_name: str, optional
            - name of the note log
        description: str, optional
            - text of the note log
        body
            - contains the name of the tag and (optional) description of the tag. If present, the contents overridee
              the supplied parameters.

        Returns
        -------
        ElementGUID

        Raises
        ------
        PyegeriaException
        Notes:
        ------
        Sample Body:

        {
            "class" : "NewAttachmentRequestBody",
            "initialClassifications": {
              "ZoneMembership" : {
                "class" : "ZoneMembershipProperties",
                "zoneMembership" : [ "erinoverview", "peterprofile" ]
              }
            },
            "properties": {
              "class": "NoteLogProperties",
              "qualifiedName": "Add unique name here",
              "displayName": "Add name here",
              "description": "Add description here",
              "additionalProperties": {
                "propertyName 1": "property value 1",
                "propertyName 2": "property value 2"
              }
            }
        }

        Full feature version allowing optional standalone use or attachment to an additional element:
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
            "class": "NoteLogProperties",
            "qualifiedName": "Add unique name here",
            "displayName": "Add name here",
            "description": "Add description here",
            "additionalProperties": {
              "propertyName 1": "property value 1",
              "propertyName 2": "property value 2"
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
        response = run_sync(
            self._async_create_note_log(element_guid, display_name, description, body)
        )
        return response

    @dynamic_catch
    async def _async_update_note_log(
            self,
            note_log_guid: str,
            display_name: Optional[str] = None,
            description: Optional[str] = None,
            body: dict = None,
            merge_update: bool = True,
    ) -> None:
        """
        Update an existing note log. Async Version.

        Parameters
        ----------
        note_log_guid
            - a unique identifier for the note log to change.
        display_name: str, optional
            - name of the note log
        description: str, optional
            - text of the note log
        body: dict, optional
            - details of the update - supersedes the other parameters.
        merge_update: bool, optional
            - whether to merge the new attributes with the existing note log attributes.

        Returns
        -------
        Void

        Raises
        ------
        PyegeriaExecption

        Notes:
        ______
        Sample body:

        {
          "class" : "UpdateElementRequestBody",
          "mergeUpdate": true,
          "properties" : {
            "class" : "NoteLogProperties",
            "qualifiedName" : "Add unique name here",
            "displayName" : "Add name here",
            "description" : "Add description here",
            "additionalProperties" : {
              "propertyName 1" : "property value 1",
              "propertyName 2" : "property value 2"
            }
          }
        }

        Args:
            display_name ():
            description ():

        """
        if body is None:
            body = {
                "class": "UpdateElementRequestBody",
                "mergeUpdate": merge_update,
                "properties": {
                    "class": "NoteLogProperties",
                    "description": description,
                    "displayName": display_name
                }
            }
        elif body is None and display_name is None:
            context = {"issue": "Invalid display name and body not provided"}
            raise PyegeriaInvalidParameterException(context=context)

        url = f"{self.command_root}feedback-manager/note-logs/{note_log_guid}"
        await self._async_update_element_body_request(url, ["NoteLogProperties"], body)

    @dynamic_catch
    def update_note_log(
            self,
            note_log_guid: str,
            display_name: Optional[str] = None,
            description: Optional[str] = None,
            body: dict = None,
            merge_update: bool = True,
    ) -> None:
        """
        Update an existing note log.

        Parameters
        ----------
        note_log_guid
            - a unique identifier for the note log to change.
        display_name: str, optional
            - name of the note log
        description: str, optional
            - text of the note log
        body: dict, optional
            - details of the update - supersedes the other parameters.
        merge_update: bool, optional
            - whether to merge the new attributes with the existing note log attributes.
        Returns
        -------
        Void

        Raises
        ------
        PyegeriaExecption

        Notes:
        ______
        Sample body:

        {
          "class" : "UpdateElementRequestBody",
          "mergeUpdate": true,
          "properties" : {
            "class" : "NoteLogProperties",
            "qualifiedName" : "Add unique name here",
            "displayName" : "Add name here",
            "description" : "Add description here",
            "additionalProperties" : {
              "propertyName 1" : "property value 1",
              "propertyName 2" : "property value 2"
            }
          }
        }

        Args:
            display_name ():
            description ():

        """
        response = run_sync(
            self._async_update_note_log(note_log_guid, display_name, description, body, merge_update)
        )
        return response

    @dynamic_catch
    async def _async_remove_note_log(
            self,
            note_log_guid: str,
            body: Optional[dict | DeleteElementRequestBody] = None,
            cascade_delete: bool = False,
    ) -> None:
        """
        Removes a Note Log from the repository. All the relationships to referenceables are lost. Async Version..

        Parameters
        ----------
        note_log_guid: str
            - String - unique id for the note log.
        body: dict | DeleteElementRequestBody, optional
            - containing type of comment enum and the text of the comment.
        cascade_delete: bool, optional
            - If True, deletes all comments and replies associated with the note log.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        """

        url = f"{self.command_root}feedback-manager/note-logs/{note_log_guid}/remove"
        await self._async_delete_element_request(url, body, cascade_delete)

    @dynamic_catch
    def remove_note_log(
            self,
            note_log_guid: str,
            body: Optional[dict | DeleteElementRequestBody] = None,
            cascade_delete: bool = False,

    ) -> None:
        """
        Remove a note log from the repository. All relationships to referenceables are lost.

        Parameters
        ----------
        note_log_guid: str
            - unique id for the note log
        body: dict | DeleteElementRequestBody, optional
            - request body details (if provided, supersedes other parameters)
        cascade_delete: bool, default = False
            - if True, deletes all comments and replies associated with the note log

        Returns
        -------
        None

        Raises
        ------
        PyEgeriaException
        """
        run_sync(
            self._async_remove_note_log(note_log_guid, body, cascade_delete)
        )

    @dynamic_catch
    async def _async_find_note_logs(
            self,
            search_string: str = "*",
            classification_names: Optional[list[str]] = None,
            metadata_element_subtypes: list[str] = ["NoteLog"],
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = True,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | SearchStringRequestBody] = None,
            graph_query_depth: int = 3,
            **kwargs
    ) -> dict | str:

        """
        Return the list of note logs containing the supplied string. Async Version.

        Parameters
        ----------
        search_string : str
            Search string to find in note logs.
        classification_names : list[str], optional
            List of classification names to filter by.
        metadata_element_subtypes : list[str], default ["NoteLog"]
            List of metadata element subtypes to search.
        starts_with : bool, optional
            Does the value start with the supplied string?
        ends_with : bool, optional
            Does the value end with the supplied string?
        ignore_case : bool, optional
            Should the search ignore case?
        start_from : int, default 0
            Index of the list to start from (0 for start).
        page_size : int, default max_paging_size
            Maximum number of elements to return.
        output_format : str, default "JSON"
            Output format for the response.
        report_spec : str | dict, optional
            Output format set for the response.
        body : dict | SearchStringRequestBody, optional
            Body of the request. Details of the body override other parameters if present.
        graph_query_depth : int, default 3
            How far to follow relationships from each log. At the default, each log's
            entries (noteLogEntries) are inlined, and page_size bounds logs, not entries,
            so a log with many entries makes the call slow. Pass 0 to list logs only.
        **kwargs : dict, optional
            Additional parameters supported by the underlying find request:
            
            - anchor_domain : str - Domain to anchor the search
            - metadata_element_type : str - Specific metadata element type
            - skip_relationships : list[str] - Relationship types to skip
            - include_only_relationships : list[str] - Only include these relationship types
            - skip_classified_elements : list[str] - Skip elements with these classifications
            - include_only_classified_elements : list[str] - Only include elements with these classifications
            - graph_query_depth : int - Depth of graph traversal (default 3)
            - governance_zone_filter : list[str] - Filter by governance zones
            - as_of_time : str - Historical query time
            - effective_time : str - Effective time for the query
            - relationship_page_size : int - Page size for relationships
            - limit_results_by_status : list[str] - Element status: ACTIVE (default) and/or DELETED
            - sequencing_order : str - Order of results
            - sequencing_property : str - Property to sequence by
            - property_names : list[str] - Specific properties to search

        Returns
        -------
        dict | str
            List of note log objects in the requested format.

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        The **kwargs parameter allows advanced users to access all parameters supported by the
        underlying _async_find_request helper method. Common parameters are explicitly listed
        in the signature for discoverability, while advanced parameters can be passed via kwargs.

        Sample body structure:
        {
          "class" : "SearchStringRequestBody",
          "searchString" : "Add value here",
          "startsWith" : false,
          "endsWith" : false,
          "ignoreCase" : true,
          "startFrom" : 0,
          "pageSize": 10,
          "asOfTime" : "{{$isoTimestamp}}",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false,
          "limitResultsByStatus" : ["ACTIVE"],
          "sequencingOrder" : "PROPERTY_ASCENDING",
          "sequencingProperty" : "qualifiedName"
        }

        Examples
        --------
        Basic usage:
            >>> note_logs = await client._async_find_note_logs("project", starts_with=True)
        
        Advanced usage with kwargs:
            >>> note_logs = await client._async_find_note_logs(
            ...     "project",
            ...     starts_with=True,
            ...     graph_query_depth=5,
            ...     limit_results_by_status=["ACTIVE"]
            ... )
        """

        url = f"{self.command_root}feedback-manager/note-logs/by-search-string"
        
        # Build params dict with explicit parameters
        params = {
            'search_string': search_string,
            'metadata_element_subtypes': metadata_element_subtypes,
            'include_only_classified_elements': classification_names,
            'starts_with': starts_with,
            'ends_with': ends_with,
            'ignore_case': ignore_case,
            'start_from': start_from,
            'page_size': page_size,
            'output_format': output_format,
            'report_spec': report_spec,
            'body': body,
            'graph_query_depth': graph_query_depth,
        }
        # Merge with any additional kwargs, removing None values
        params.update(kwargs)
        # Filter out None values, but keep search_string even if None (it's required)
        params = {k: v for k, v in params.items() if v is not None or k == 'search_string'}
        
        response = await self._async_find_request(url, _type="NoteLog", _gen_output=self._generate_feedback_output,
                                                  **params)

        return response

    @dynamic_catch
    def find_note_logs(
            self,
            search_string: str = "*",
            classification_names: Optional[list[str]] = None, metadata_element_subtypes: list[str] = ["NoteLog"],
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = True,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON", report_spec: Optional[str | dict] = None,
            body: Optional[dict | SearchStringRequestBody] = None,
            graph_query_depth: int = 3,
            **kwargs
    ) -> dict | str:
        """
        Return the list of note logs containing the supplied string.

        Parameters
        ----------
        search_string
            - search string and effective time.

        starts_with
            - does the value start with the supplied string?
        ends_with
            - does the value end with the supplied string?
        ignore_case
            - should the search ignore case?
        start_from
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        output_format
            - output format for the response
        report_spec
            - output format set for the response
        body
            - body of the request. Details of the body overrides other parameters if present.

        Returns
        -------
        list of comment objects

        Raises
        ------
        PyegeriaException

        Args:
            classification_names ():
            metadata_element_subtypes ():


        """
        resp = run_sync(
            self._async_find_note_logs(search_string, classification_names, metadata_element_subtypes, starts_with,
                                       ends_with, ignore_case, start_from, page_size, output_format, report_spec, body,
                                       graph_query_depth=graph_query_depth, **kwargs)
        )

        return resp

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    @routes_all_to("_async_find_note_logs")
    async def _async_get_note_logs_by_name(
            self, name: str = "*",
            metadata_element_type: str | None = "NoteLog",
            metadata_element_subtypes: list[str] | None = None,
            graph_query_depth: int = 3,
            start_from: int = 0, page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | FilterRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Retrieve the list of note log metadata elements with an exact matching qualifiedName or name. Asymc Version.

        Parameters
        ----------
        name : str
            - the name to filter on.
        metadata_element_type: str
            - NoteLog element type.
        body: dict | FilterRequestBody
            - optional effective time. If present, values supercede other parameters.

        Returns
        -------
        Note logproperties

        Raises
        ------
        PyegeriaException

        """

        url = f"{self.command_root}feedback-manager/note-logs/by-name"
        response = await self._async_get_name_request(url, _type="NoteLog",
                                                      _gen_output=self._generate_feedback_output,
                                                      filter_string=name,
                                                      metadata_element_type=metadata_element_type,
                                                      metadata_element_subtypes=metadata_element_subtypes,
                                                      graph_query_depth=graph_query_depth,
                                                      start_from=start_from,
                                                      page_size=page_size, output_format=output_format,
                                                      report_spec=report_spec,
                                                      body=body, **kwargs)

        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    def get_note_logs_by_name(
            self, name: str = "*",
            metadata_element_type: str | None = "NoteLog",
            metadata_element_subtypes: list[str] | None = None,
            graph_query_depth: int = 3,
            start_from: int = 0, page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | FilterRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Retrieve the list of note log metadata elements with an exact matching qualifiedName or name.

        Parameters
        ----------
        name : str
            - the name to filter on.
        metadata_element_type: str
            - NoteLog element type.
        body: dict | FilterRequestBody
            - optional effective time. If present, values supercede other parameters.

        Returns
        -------
        Note logproperties

        Raises
        ------
        PyegeriaException

        """
        response = run_sync(
            self._async_get_note_logs_by_name(name, metadata_element_type, metadata_element_subtypes,
                                             graph_query_depth, start_from, page_size, output_format,
                                             report_spec, body, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_get_note_log_by_guid(
            self,
            guid: str,
            graph_query_depth: int = 3,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | GetRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the requested note log. Async Version.

        Parameters
        ----------
        guid: str
            - unique identifier for the note log object.
        body
            - optional effective time

        Returns
        -------
        note log properties

        Raises
        ------
        PyegeriaException

        """

        url = f"{self.command_root}feedback-manager/note-logs/{guid}/retrieve"
        response = await self._async_get_guid_request(url, _type="NoteLog",
                                                      _gen_output=self._generate_feedback_output,
                                                      graph_query_depth=graph_query_depth,
                                                      output_format=output_format, report_spec=report_spec,
                                                      body=body, **kwargs)

        return response

    @dynamic_catch
    def get_note_log_by_guid(
            self,
            guid: str,
            graph_query_depth: int = 3,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | GetRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the requested note log.

        Parameters
        ----------
        guid: str
            - unique identifier for the note log object.
        body
            - optional effective time

        Returns
        -------
        note log properties

        Raises
        ------
        PyegeriaException
        """
        response = run_sync(
            self._async_get_note_log_by_guid(guid, graph_query_depth, output_format, report_spec, body, **kwargs)
        )
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    async def _async_get_attached_note_logs(
            self,
            element_guid: str,
            metadata_element_type: str | None = "NoteLog",
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the note logs attached to an element. Async version.

        Parameters
        ----------
        element_guid: str
            - a unique identifier for the element that the note logs are connected to.
        body
            - optional effective time
        start_from
            - index of the list to start from (0 for start)
        page_size
            - maximum number of elements to return.

        Returns
        -------
        list of note logs

        Raises
        ------
        PyegeriaException

        """

        url = f"{self.command_root}feedback-manager/elements/{element_guid}/note-logs/retrieve"
        return await self._async_get_results_body_request(url, _type=metadata_element_type,
                                                         _gen_output=self._generate_feedback_output,
                                                         graph_query_depth=graph_query_depth,
                                                         start_from=start_from,
                                                         page_size=page_size, output_format=output_format,
                                                         report_spec=report_spec,
                                                         body=body, **kwargs)

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    def get_attached_note_logs(
            self, element_guid: str,
            metadata_element_type: str | None = "NoteLog",
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the Note Logs attached to an element.

        Parameters
        ----------
        element_guid: str
            - a unique identifier for the element that the note logs are connected to.
        body
            - optional effective time
        start_from
            - index of the list to start from (0 for start)
        page_size
            - maximum number of elements to return.

        Returns
        -------
        list of note logs

        Raises
        ------
        PyegeriaException
        """
        response = run_sync(
            self._async_get_attached_note_logs(element_guid, metadata_element_type, graph_query_depth,
                                               start_from, page_size, output_format, report_spec, body, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_create_note(self, note_log_guid: str, display_name: Optional[str] = None, description: Optional[str] = None,
                                 associated_element: Optional[str] = None, body: Optional[dict | NewElementRequestBody] = None) -> str:
        """
        Creates a new note for a note log and returns the unique identifier for it. Async version.

        Parameters
        ----------
        note_log_guid
            - unique identifier of the note log
        display_name
            - optional display name for the note
        description
            - optional description for the note
        associated_element: str, default is None
            - guid of the element to associate with the note - if provided, the note will be anchored to this element.
        body
            - optional body for the note

        Returns
        -------
        Guid for the note

        Raises
        ------
        PyegeriaException

        Notes
        _____

        Sample body (a note is an asset)
        {
          "class" : "NewElementRequestBody",
          "anchorGUID" : "{{noteLogGUID}}",
          "isOwnAnchor": false,
          "parentGUID": "{{noteLogGUID}}",
          "parentRelationshipTypeName": "AttachedNoteLogEntry",
          "parentAtEnd1": true,
          "properties": {
            "class" : "NoteProperties",
            "typeName" : "Note",
            "qualifiedName": "add unique name here",
            "displayName": "add short name here",
            "description": "add description here",
            "systemAction" : "add optional system action that occurred as part of this notification processing",
            "userResponse" : "add optional action that the reader should take",
            "priority" : 1,
            "activityStatus" : "FOR_INFO",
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
          },
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }

        """

        if body is None:
            body = {
                "class": "NewElementRequestBody",
                "anchorGUID": associated_element if associated_element else note_log_guid,
                "isOwnAnchor": False,
                "parentGUID": note_log_guid,
                "parentRelationshipTypeName": "AttachedNoteLogEntry",
                "parentAtEnd1": True,
                "properties": {
                    "class": "NoteProperties",
                    "typeName": "Note",
                    "qualifiedName": self.make_feedback_qn("Note", note_log_guid, display_name),
                    "displayName": display_name,
                    "description": description,
                },
                "forLineage": False,
                "forDuplicateProcessing": False
            }

        elif body is not None and body.get("class") != "NewElementRequestBody":
            # Wrap properties in a request body if they aren't already
            body = {
                "class": "NewElementRequestBody",
                "anchorGUID": associated_element if associated_element else note_log_guid,
                "isOwnAnchor": False,
                "parentGUID": note_log_guid,
                "parentRelationshipTypeName": "AttachedNoteLogEntry",
                "parentAtEnd1": True,
                "properties": body,
                "forLineage": False,
                "forDuplicateProcessing": False
            }

        elif body is None and display_name is None:
            context = {"issue": "Invalid display name and body not provided"}
            raise PyegeriaInvalidParameterException(context=context)

        url = f"{self.command_root}feedback-manager/assets"
        return await self._async_create_element_body_request(url, ['NoteProperties'], body)

    @dynamic_catch
    def create_note(
            self, note_log_guid: str,
            display_name: Optional[str] = None,
            description: Optional[str] = None,
            associated_element: Optional[str] = None,
            body: Optional[dict | NewElementRequestBody] = None) -> str:
        """
        Creates a new note for a note log and returns the unique identifier for it.

        Parameters
        ----------
        note_log_guid
            - unique identifier of the note log
        display_name
            - optional display name for the note
        description
            - optional description for the note
        associated_element: str, default is None
            - guid of the element to associate with the note - if provided, the note will be anchored to this element.
        body
            - optional body for the note

        Returns
        -------
        Guid for the note

        Raises
        ------
        PyegeriaException

        Notes
        _____

        Sample body (a note is an asset)
        {
          "class" : "NewElementRequestBody",
          "anchorGUID" : "{{noteLogGUID}}",
          "isOwnAnchor": false,
          "parentGUID": "{{noteLogGUID}}",
          "parentRelationshipTypeName": "AttachedNoteLogEntry",
          "parentAtEnd1": true,
          "properties": {
            "class" : "NoteProperties",
            "typeName" : "Note",
            "qualifiedName": "add unique name here",
            "displayName": "add short name here",
            "description": "add description here",
            "systemAction" : "add optional system action that occurred as part of this notification processing",
            "userResponse" : "add optional action that the reader should take",
            "priority" : 1,
            "activityStatus" : "FOR_INFO",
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
          },
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }

        """
        response = run_sync(
            self._async_create_note(note_log_guid, display_name, description, associated_element, body)
        )
        return response

    @dynamic_catch
    async def _async_add_journal_entry(self, note_log_qn: Optional[str] = None, element_qn: str =  None,
                                       note_log_display_name: Optional[str] = None, journal_entry_display_name: Optional[str] = None,
                                       note_entry: Optional[str] = None,
                                       body: Optional[dict | NewElementRequestBody] = None) -> str:
        """
        Creates a new journal entry for a note log and returns the unique identifier for it. The note_log will be
        created if it does not exist. Async version.

        Parameters
        ----------
        note_log_qn: str = None
            - If provided, the journal entry will be attached to this note log. If not provided, a new note_log will be created.
        element_qn: str = None
            - If provided, and note log needs to be created, this will be used to define the new note log and attach it
             to the specified element.
        note_log_display_name: str = None
            - optional note log display name
        journal_entry_display_name: str = None
            - optional journal entry display name
        note_entry: str = None
            - the journal entry text

        body
            - optional body for the note - if provided, details here will supercede other parameters.

        Returns
        -------
        GUID for the journal entry (note).

        Raises
        ------
        PyegeriaException

        Notes
        _____

        Sample body (a note is an asset)
        {
          "class" : "NewElementRequestBody",
          "anchorGUID" : "{{noteLogGUID}}",
          "isOwnAnchor": false,
          "parentGUID": "{{noteLogGUID}}",
          "parentRelationshipTypeName": "AttachedNoteLogEntry",
          "parentAtEnd1": true,
          "properties": {
            "class" : "NoteProperties",
            "typeName" : "Note",
            "qualifiedName": "add unique name here",
            "displayName": "add short name here",
            "description": "add description here",
            "systemAction" : "add optional system action that occurred as part of this notification processing",
            "userResponse" : "add optional action that the reader should take",
            "priority" : 1,
            "activityStatus" : "FOR_INFO",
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
          },
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }

        """
        note_log_guid = None
        element_guid = None
        # If a note_log_qn has been provided, look up its GUID. Pager step 5: a write guard (not found -> a new
        # NoteLog is created), so it uses the three-way lookup: "unknown" never creates a second NoteLog.
        if note_log_qn:
            found = await self._async_lookup_guid_for_name(note_log_qn, ["qualifiedName"], 'NoteLog')
            if found.answer == "unknown":
                context = {"reason": f"{found.words(f'NoteLog {note_log_qn!r}')}; no new NoteLog was created"}
                raise PyegeriaException(error_code=PyegeriaErrorCode.VALIDATION_ERROR, context=context)
            note_log_guid = found.matches[0]["elementHeader"]["guid"] if found.found else None

        # If we need to create a new note_log, then use the qualified name from the element_qn parameter, if provided.
        if note_log_guid is None or note_log_guid == NO_ELEMENTS_FOUND:
            if element_qn is None:
                if note_log_display_name is None:
                    note_log_display_name = f"NoteLog-{datetime.now().strftime('%Y-%m-%d %H:%M')}"

            else:
                found = await self._async_lookup_guid_for_name(element_qn, ["qualifiedName"])
                if not found.found:
                    reason = ("The specified associated element was not found" if found.answer == "absent"
                              else found.words(f"the associated element {element_qn!r}"))
                    context = {"reason": reason}
                    raise PyegeriaException(error_code = PyegeriaErrorCode.VALIDATION_ERROR, context = context)
                element_guid = found.matches[0]["elementHeader"]["guid"]

            note_log = await self._async_create_note_log(element_guid = element_guid, display_name = note_log_display_name)
            note_log_guid = note_log

        # Create the Journal Entry (Note)
        if journal_entry_display_name is None:
            journal_entry_display_name = f"Note-{datetime.now().strftime('%Y-%m-%d %H:%M')}"
        journal_entry_guid = await self._async_create_note(note_log_guid, journal_entry_display_name,
                                                           note_entry, body)

        return journal_entry_guid

    @dynamic_catch
    def add_journal_entry(self, note_log_qn: Optional[str] = None, element_qn: Optional[str] = None,
                           note_log_display_name: Optional[str] = None, journal_entry_display_name: Optional[str] = None,
                          note_entry: Optional[str] = None,
                           body: Optional[dict | NewElementRequestBody] = None) -> str:
        """
        Creates a new journal entry for a note log and returns the unique identifier for it. The note_log will be
        created if it does not exist.

        Parameters
        ----------
        note_log_qn: str = None
            - If provided, the journal entry will be attached to this note log. If not provided, a new note_log will be created.
        element_qn: str = None
            - If provided, and note log needs to be created, this will be used to define the new note log and attach it
             to the specified element.
        note_log_display_name: str = None
            - optional note log display name
        journal_entry_display_name: str = None
            - optional journal entry display name
        note_entry: str = None
            - the journal entry text

        body
            - optional body for the note - if provided, details here will supercede other parameters.

        Returns
        -------
        GUID for the journal entry (note).

        Raises
        ------
        PyegeriaException

        Notes
        _____

        Sample body (a note is an asset)
        {
          "class" : "NewElementRequestBody",
          "anchorGUID" : "{{noteLogGUID}}",
          "isOwnAnchor": false,
          "parentGUID": "{{noteLogGUID}}",
          "parentRelationshipTypeName": "AttachedNoteLogEntry",
          "parentAtEnd1": true,
          "properties": {
            "class" : "NoteProperties",
            "typeName" : "Note",
            "qualifiedName": "add unique name here",
            "displayName": "add short name here",
            "description": "add description here",
            "systemAction" : "add optional system action that occurred as part of this notification processing",
            "userResponse" : "add optional action that the reader should take",
            "priority" : 1,
            "activityStatus" : "FOR_INFO",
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
          },
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }

        """
        response = run_sync(
            self._async_add_journal_entry(note_log_qn, element_qn, note_log_display_name, journal_entry_display_name, note_entry, body)
        )
        return response


    @dynamic_catch
    async def _async_update_note(self, note_guid: str, display_name: Optional[str] = None, description: Optional[str] = None,
                                 body: Optional[dict | UpdateElementRequestBody] = None, merge_update: bool = True) -> None:
        """
        Update a note for a note log and returns the unique identifier for it. Async Version.

        Parameters
        ----------
        note_guid
            - unique identifier of the note log
        display_name
            - optional display name for the note
        description
            - optional description for the note
        body
            - optional body for the note. If provided, supercedes other parameters.
        merge_update
            - optional flag to merge the update with existing properties. Default is True.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Notes
        _____

        Sample body (a note is an asset)
        {
          "class" : "UpdateElementRequestBody",
          "mergeUpdate": true,
          "properties": {
            "class" : "NoteProperties",
            "typeName" : "Note",
            "qualifiedName": "add unique name here",
            "displayName": "add short name here",
            "description": "add description here",
            "systemAction" : "add optional system action that occurred as part of this notification processing",
            "userResponse" : "add optional action that the reader should take",
            "priority" : 1,
            "activityStatus" : "FOR_INFO",
            "additionalProperties": {
              "property1" : "propertyValue1",
              "property2" : "propertyValue2"
            },
            "extendedProperties": {
              "property1" : "propertyValue1",
              "property2" : "propertyValue2"
            }
          },
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }

        Args:
            merge_update ():

        """
        if body is None and display_name:
            body = {
                "class": "UpdateElementRequestBody",
                "mergeUpdate": merge_update,
                "properties": {
                    "class": "NoteProperties",
                    "typeName": "Note",
                    "displayName": display_name,
                    "description": description,
                }
            }

        elif body is None and display_name is None:
            context = {"issue": "Invalid display name and body not provided"}
            raise PyegeriaInvalidParameterException(context=context)

        url = f"{self.command_root}feedback-manager/assets/{note_guid}/update"
        await self._async_update_element_body_request(url, ['Note'], body)

    @dynamic_catch
    def update_note(
            self, note_guid: str, display_name: Optional[str] = None, description: Optional[str] = None,
            body: Optional[dict | UpdateElementRequestBody] = None, merge_update: bool = True) -> None:
        """
        Update a note for a note log and returns the unique identifier for it. Async Version.

        Parameters
        ----------
        note_guid
            - unique identifier of the note log
        display_name
            - optional display name for the note
        description
            - optional description for the note
        body
            - optional body for the note. If provided, supercedes other parameters.
        merge_update
            - optional flag to merge the update with existing properties. Default is True.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Notes
        _____

        Sample body (a note is an asset)
        {
          "class" : "UpdateElementRequestBody",
          "mergeUpdate": true,
          "properties": {
            "class" : "NoteProperties",
            "typeName" : "Note",
            "qualifiedName": "add unique name here",
            "displayName": "add short name here",
            "description": "add description here",
            "systemAction" : "add optional system action that occurred as part of this notification processing",
            "userResponse" : "add optional action that the reader should take",
            "priority" : 1,
            "activityStatus" : "FOR_INFO",
            "additionalProperties": {
              "property1" : "propertyValue1",
              "property2" : "propertyValue2"
            },
            "extendedProperties": {
              "property1" : "propertyValue1",
              "property2" : "propertyValue2"
            }
          },
          "externalSourceGUID": "add guid here",
          "externalSourceName": "add qualified name here",
          "effectiveTime" : "{{$isoTimestamp}}",
          "forLineage" : false,
          "forDuplicateProcessing" : false
        }

        Args:
            merge_update ():

        """
        run_sync(
            self._async_update_note(note_guid, display_name, description, body, merge_update)
        )

    @dynamic_catch
    async def _async_remove_note(
            self,
            note_guid: str,
            body: Optional[dict | DeleteElementRequestBody] = None,

    ) -> None:
        """
        Removes a note from the repository.

        All the relationships to referenceables are lost.

        In Egeria 6.2 notes (including journal entries) are Actions, and no note
        delete endpoint exists, so this uses the generic Metadata Expert element
        delete until Egeria adds one (ISSUE-146). The URL is built from the
        platform root because MetadataExpert overrides command_root.

        Parameters
        ----------

        note_guid
            - unique id for the note.

        body: dict | DeleteElementRequestBody
           - optional body for the note deletion.

        Returns
        -------
        VoidResponse

        Raises
        ------
        PyegeriaException
        """
        url = (f"{self.platform_url}/servers/{self.server_name}/api/open-metadata/"
               f"metadata-expert/metadata-elements/{note_guid}/delete")
        await self._async_delete_element_request(url, body)

    @dynamic_catch
    def remove_note(
            self,
            note_guid: str,
            body: dict = None,
    ) -> None:
        """
        Removes a note from the repository.

        All the relationships to referenceables are lost.

        Parameters
        ----------
        note_guid
            - unique id for the note .

        body: dict | DeleteElementRequestBody
           - optional body for the note deletion.

        Returns
        -------
        VoidResponse

        Raises
        ------
        PyegeriaException
        """
        run_sync(
            self._async_remove_note(
                note_guid,
                body
            )
        )

    @dynamic_catch
    async def _async_find_notes(
            self, search_string: str = "*",
            starts_with: bool = True, ends_with: bool = False,
            ignore_case: bool = True,
            anchor_domain: Optional[str] = None,
            metadata_element_type: Optional[str] = "Note",
            metadata_element_subtypes: Optional[list[str]] = None,
            skip_relationships: Optional[list[str]] = None,
            include_only_relationships: Optional[list[str]] = None,
            skip_classified_elements: Optional[list[str]] = None,
            include_only_classified_elements: Optional[list[str]] = None,
            graph_query_depth: int = 3,
            governance_zone_filter: Optional[list[str]] = None, as_of_time: Optional[str] = None,
            effective_time: Optional[str] = None, relationship_page_size: int = 0,
            limit_results_by_status: Optional[list[str]] = None,
            sequencing_order: Optional[str] = None,
            sequencing_property: Optional[str] = None,
            output_format: str = "JSON",
            report_spec: str | dict = None,
            start_from: int = 0, page_size: int = 0,
            property_names: Optional[list[str]] = None,
            body: Optional[dict | SearchStringRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Retrieve the list of note metadata elements that contain the search string. Async version.

        Parameters
        ----------
        search_string : str, default "*"
            Search string to find in notes. If "*", all elements are returned.
        starts_with : bool, default True
            Does the value start with the supplied string?
        ends_with : bool, default False
            Does the value end with the supplied string?
        ignore_case : bool, default False
            Should the search ignore case?
        anchor_domain : str, optional
            Domain to anchor the search.
        metadata_element_type : str, optional
            Specific metadata element type to search.
        metadata_element_subtypes : list[str], optional
            List of metadata element subtypes to search.
        skip_relationships : list[str], optional
            Relationship types to skip in the query.
        include_only_relationships : list[str], optional
            Only include these relationship types.
        skip_classified_elements : list[str], optional
            Skip elements with these classifications.
        include_only_classified_elements : list[str], optional
            Only include elements with these classifications.
        graph_query_depth : int, default 3
            Depth of graph traversal for related elements.
        governance_zone_filter : list[str], optional
            Filter results by governance zones.
        as_of_time : str, optional
            Historical query time (ISO 8601 format).
        effective_time : str, optional
            Effective time for the query (ISO 8601 format).
        relationship_page_size : int, default 0
            Page size for relationship queries.
        limit_results_by_status : list[str], optional
            Element status: ACTIVE (the default when empty) and/or DELETED, e.g. ["ACTIVE", "DELETED"].
        sequencing_order : str, optional
            Order of results (e.g., "PROPERTY_ASCENDING").
        sequencing_property : str, optional
            Property to sequence results by.
        output_format : str, default "JSON"
            Format of the returned output (JSON, MD, MERMAID, REPORT, LIST, etc.).
        report_spec : str | dict, optional
            Report specification for the returned output.
        start_from : int, default 0
            Index of the list to start from (0 for start).
        page_size : int, default 100
            Maximum number of elements to return.
        property_names : list[str], optional
            Specific properties to search within.
        body : dict | SearchStringRequestBody, optional
            Request body that overrides other parameters if present.
        **kwargs : dict, optional
            Additional parameters supported by the underlying find request.
            Since this method already exposes most parameters, kwargs is provided
            for future extensibility.

        Returns
        -------
        dict | str
            List of matching note metadata elements in the requested format.

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        This method exposes most of the advanced parameters directly in its signature,
        making them easily discoverable. The **kwargs parameter is included for future
        extensibility and to maintain consistency with other find methods.

        Examples
        --------
        Basic usage:
            >>> notes = await client._async_find_notes("meeting", starts_with=True)
        
        Advanced usage with graph traversal:
            >>> notes = await client._async_find_notes(
            ...     "project",
            ...     graph_query_depth=5,
            ...     governance_zone_filter=["internal"],
            ...     limit_results_by_status=["ACTIVE"]
            ... )
        """

        url = f"{self.command_root}feedback-manager/assets/by-search-string"
        
        # Build params dict with explicit parameters
        params = {
            'search_string': search_string,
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
            'effective_time': effective_time,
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
        # Merge with any additional kwargs, removing None values
        params.update(kwargs)
        # Filter out None values, but keep search_string even if None (it's required)
        params = {k: v for k, v in params.items() if v is not None or k == 'search_string'}
        
        response = await self._async_find_request(url, _type=metadata_element_type or "Note", _gen_output=self._generate_feedback_output,
                                                  **params)
        return response

    @dynamic_catch
    def find_notes(
            self, search_string: str = "*",
            body: Optional[dict | SearchStringRequestBody] = None,
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = True,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: str | dict = None,
            **kwargs
    ) -> dict | str:
        """
        Retrieve the list of note metadata elements that contain the search string.

        Parameters
        ----------
        search_string: str
            - optional search string to search for. If "*", all elements are returned.
        body
            - search string and effective time.

        starts_with
            - Does the value start with the supplied string?
        ends_with
            - Does the value end with the supplied string?
        ignore_case
            - Should the search ignore case?
        start_from
            - Index of the list to start from (0 for start).
        page_size
            - Maximum number of elements to return.

        Returns
        -------
        list of matching metadata elements

        Raises
        ------
        PyegeriaException
        """
        response = run_sync(
            self._async_find_notes(search_string=search_string, body=body, starts_with=starts_with,
                                   ends_with=ends_with, ignore_case=ignore_case, start_from=start_from,
                                   page_size=page_size, output_format=output_format,
                                   report_spec=report_spec, **kwargs)
        )
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    async def _async_get_note_by_guid(
            self,
            guid: str,
            metadata_element_type: str | None = "Note",
            graph_query_depth: int = 3,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | GetRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the requested note. Async Version.

        Parameters
        ----------
        guid: str
            - unique identifier for the note object.
        metadata_element_type : str, optional
            - type name for the note object (default is "Note").
        body
            - optional effective time

        Returns
        -------
        note properties

        Raises
        ------
        PyegeriaException

        """

        url = f"{self.command_root}feedback-manager/assets/{guid}/retrieve"
        response = await self._async_get_guid_request(url, _type=metadata_element_type,
                                                      _gen_output=self._generate_feedback_output,
                                                      graph_query_depth=graph_query_depth,
                                                      output_format=output_format, report_spec=report_spec,
                                                      body=body, **kwargs)

        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    def get_note_by_guid(
            self,
            guid: str,
            metadata_element_type: str | None = "Note",
            graph_query_depth: int = 3,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | GetRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Retrieve the note metadata element with the supplied unique identifier.

        Parameters
        ----------
        guid: str
             - unique identifier of the requested metadata element
        metadata_element_type : str, optional
            - type name for the note object (default is "Note").
        body: dict | GetRequestBody
            - optional details of the request.
        output_format: str, default = "JSON"
            - output type - JSON, MD, MERMAID, REPORT, LIST...
        report_spec: str, optional = None
            - Report specification for the returned output
         Returns
         -------
         matching metadata element

         Raises
         ------
         PyegeriaException
        """
        response = run_sync(
            self._async_get_note_by_guid(guid, metadata_element_type, graph_query_depth, output_format, report_spec, body, **kwargs)
        )
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    async def _async_get_notes_for_note_log(
            self,
            note_log_guid: str,
            metadata_element_type: str | None = "Note",
            graph_query_depth: int = 3,
            start_from: int = 0, page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Retrieve the notes for the note_log. Async Version.

        Parameters
        ----------
        note_log_guid: str
             - id of the note log to retrieve notes for.
        metadata_element_type : str, optional
            - type of log entry to return (default is "Note"). A note log can also hold other
              Notification entries; pass "Notification" to get every entry.
        body: dict | ResultsRequestBody
            - optional details of the request.
        output_format: str, default = "JSON"
            - output type - JSON, MD, MERMAID, REPORT, LIST...
        report_spec: str, optional = None
            - Report specification for the returned output

        Returns
        -------
        matching metadata element

        Raises
        ------
        PyegeriaException

        """

        url = f"{self.command_root}feedback-manager/note-logs/{note_log_guid}/notes/retrieve"
        response = await self._async_get_results_body_request(url, _type=metadata_element_type,
                                                             _gen_output=self._generate_feedback_output,
                                                             graph_query_depth=graph_query_depth,
                                                             start_from=start_from,
                                                             page_size=page_size, output_format=output_format,
                                                             report_spec=report_spec,
                                                             body=body, **kwargs)
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    def get_notes_for_note_log(
            self,
            note_log_guid: str,
            metadata_element_type: str | None = "Note",
            graph_query_depth: int = 3,
            start_from: int = 0, page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
         Retrieve the notes for the note_log.

         Parameters
         ----------
         note_log_guid: str
              - note_log id to find notes for.
         metadata_element_type : str, optional
             - type of log entry to return (default is "Note"). A note log can also hold other
               Notification entries; pass "Notification" to get every entry.
         body: dict | ResultsRequestBody
             - optional details of the request.
         output_format: str, default = "JSON"
             - output type - JSON, MD, MERMAID, REPORT, LIST...
         report_spec: str, optional = None
             - Report specification for the returned output

          Returns
          -------
          matching metadata element

          Raises
          ------
          PyegeriaException

         """
        response = run_sync(
            self._async_get_notes_for_note_log(note_log_guid, metadata_element_type, graph_query_depth,
                                              start_from, page_size, output_format, report_spec, body, **kwargs)
        )
        return response

    #
    # Tags
    #
    @dynamic_catch
    async def _async_create_informal_tag(
            self,
            display_name: str = None,
            description: str = None,
            qualified_name: str = None,
            body: dict = None,
    ) -> str:
        """
        Creates a new informal tag and returns the unique identifier for it. Async Version.

        Parameters
        ----------

        display_name: str
            - The name of the informal tag.
        description: str
            - The description of the informal tag.
        qualified_name: str, optional
            - The qualified name of the informal tag. If not provided, it will be generated.
        body: dict, optional
            - Body of the request. Overrides other parameters if present.

        Returns
        -------
        new element_guid

        Raises
        ------
        PyegeriaException
        """
        url = f"{self.command_root}feedback-manager/tags"
       

        if body is None:
            if display_name is None:
                raise PyegeriaInvalidParameterException(context={"reason": "display_name is required"})
            if qualified_name is None:
                qualified_name = self.make_feedback_qn("InformalTag", None, display_name)
            body = {
                "class": "NewElementRequestBody",
                "properties": {
                    "class": "InformalTagProperties",
                    "displayName": display_name,
                    "qualifiedName" : qualified_name,
                    "description": description
                }
            }
        response = await self._async_create_element_body_request(url, ["InformalTagProperties"], body)
        return response

    @dynamic_catch
    def create_informal_tag(
            self,
            display_name: str = None,
            description: str = None,
            qualified_name: str = None,
            body: dict = None,
    ) -> str:
        """
        Creates a new informal tag and returns the unique identifier for it.

        Parameters
        ----------

        display_name: str
            - The name of the informal tag.
        description: str
            - The description of the informal tag.
        qualified_name: str, optional
            - The qualified name of the informal tag. If not provided, it will be created automatically.
        body: dict, optional
            - Body of the request. Overrides other parameters if present.

        Returns
        -------
        new element_guid

        Raises
        ------
        PyegeriaException
        """
        response = run_sync(
            self._async_create_informal_tag(display_name, description, qualified_name, body)
        )
        return response

    @dynamic_catch
    async def _async_update_tag_description(
            self,
            tag_guid: str,
            description: str,
            body: Optional[dict | UpdateElementRequestBody] = None,

    ) -> None:
        """
        Updates the description of an existing tag. Async version.

        Parameters
        ----------

        tag_guid
            - unique id for the tag
        description: str
            - description of the tag

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Args:
            body ():
        """
        body = {
            "class": "UpdateElementRequestBody",
            "mergeUpdate": True,
            "properties": {
                "class": "InformalTagProperties",
                "description": description
            }
        } if body is None else body

        url = f"{self.command_root}feedback-manager/tags/{tag_guid}/update"

        await self._async_make_request("POST", url, body)

    @dynamic_catch
    def update_tag_description(
            self,
            tag_guid: str,
            description: str,
            body: Optional[dict | UpdateElementRequestBody] = None,

    ) -> None:
        """
        Update the description of an existing tag.

        Parameters
        ----------
        tag_guid: str
            - unique id for the tag
        description: str
            - description of the tag

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        Args:
            body ():
        """
        response = run_sync(
            self._async_update_tag_description(tag_guid, description)
        )
        return response

    @dynamic_catch
    async def _async_delete_tag(
            self,
            tag_guid: str

    ) -> None:
        """
        Removes an informal tag from the repository.

        All the tagging relationships to this informal tag are lost. A
        private tag can be deleted by its creator and all the
        references are lost; a public tag can be deleted by anyone,
        but only if it is not attached to any referenceable.

        Parameters
        ----------

        tag_guid
            - String - unique id for the tag.
        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
        """

        url = f"{self.command_root}feedback-manager/tags/{tag_guid}/remove"
        await self._async_make_request("POST", url)

    @dynamic_catch
    def delete_tag(
            self,
            tag_guid: str
    ) -> None:
        """
         Removes an informal tag from the repository.

         All the tagging relationships to this informal tag are lost. A
         private tag can be deleted by its creator and all the
         references are lost; a public tag can be deleted by anyone,
         but only if it is not attached to any referenceable.

         Parameters
         ----------

         tag_guid
             - String - unique id for the tag.
         Returns
         -------
         VOIDResponse

         Raises
         ------
         PyegeriaException
         """
        run_sync(
            self._async_delete_tag(tag_guid)
        )

    @dynamic_catch
    async def _async_get_tag_by_guid(
            self,
            guid: str,
            graph_query_depth: int = 3,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | GetRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the informal tag for the supplied unique identifier (guid). Async Version.

        Parameters
        ----------
        guid: str
            - unique identifier of the meaning.
        body: dict | GetRequestBody, Optional
            - details of the request.
        output_format: str, Optional, default = "JSON"
            - format of the response
        report_spec: str, Optional
            - specification for the report

        Returns
        -------
        list of tag objects

        Raises
        ------
        PyegeriaException
        """

        url = f"{self.command_root}feedback-manager/tags/{guid}/retrieve"

        response = await self._async_get_guid_request(url, "InformalTag", self._generate_feedback_output,
                                                      graph_query_depth=graph_query_depth,
                                                      output_format=output_format, report_spec=report_spec,
                                                      body=body, **kwargs)
        return response
        """
        Return the informal tag for the supplied unique identifier (tag_guid).

        Parameters
        ----------

        tag_guid
            - unique identifier of the meaning.
        body: dict | GetRequestBody, Optional
            - details of the request.
        output_format: str, Optional, default = "JSON"
            - format of the response
        report_spec: str, Optional
            - specification for the report

        Returns
        -------
        list of tag objects

        Raises
        ------
        PyegeriaException

        Args:
            body ():
            output_format ():
            report_spec ():
        """

        url = f"{self.command_root}feedback-manager/tags/{tag_guid}/retrieve"

        response = await self._async_get_guid_request(url, "InformalTag", self._generate_feedback_output,
                                                      output_format, report_spec, body)
        return response

    @dynamic_catch
    def get_tag_by_guid(
            self,
            guid: str,
            graph_query_depth: int = 3,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | GetRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the informal tag for the supplied unique identifier (guid).

        Parameters
        ----------
        guid: str
            - unique identifier of the meaning.
        body: dict | GetRequestBody, Optional
            - details of the request.
        output_format: str, Optional, default = "JSON"
            - format of the response
        report_spec: str, Optional
            - specification for the report

        Returns
        -------
        list of tag objects

        Raises
        ------
        PyegeriaException
        """
        response = run_sync(
            self._async_get_tag_by_guid(guid, graph_query_depth, output_format, report_spec, body, **kwargs)
        )
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    async def _async_get_tags_by_name(
            self,
            name: str = "*",
            metadata_element_type: str | None = "InformalTag",
            metadata_element_subtypes: list[str] | None = None,
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | FilterRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the tags exactly matching the supplied name. Async Version.

        Parameters
        ----------
        name: str
            - name of the informal tag to filter on.
        body
            - name of tag.
        start_from
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.

        Returns
        -------
        list of tag objects

        Raises
        ------
        PyegeriaException
        """

        url = f"{self.command_root}feedback-manager/tags/by-name"

        response = await self._async_get_name_request(url, _type="InformalTag",
                                                      _gen_output=self._generate_feedback_output,
                                                      filter_string=name,
                                                      metadata_element_type=metadata_element_type,
                                                      metadata_element_subtypes=metadata_element_subtypes,
                                                      graph_query_depth=graph_query_depth,
                                                      start_from=start_from,
                                                      page_size=page_size, output_format=output_format,
                                                      report_spec=report_spec,
                                                      body=body, **kwargs)
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    def get_tags_by_name(
            self,
            name: str = "*",
            metadata_element_type: str | None = "InformalTag",
            metadata_element_subtypes: list[str] | None = None,
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | FilterRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the tags exactly matching the supplied name.

        Parameters
        ----------
        name: str
            - name of the informal tag to filter on.
        body
            - name of tag.
        start_from
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.

        Returns
        -------
        list of tag objects

        Raises
        ------
        PyegeriaException
        """
        response = run_sync(
            self._async_get_tags_by_name(name, metadata_element_type, metadata_element_subtypes,
                                         graph_query_depth, start_from, page_size, output_format,
                                         report_spec, body, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_find_tags(
            self,
            search_string: str = "*",
            body: Optional[dict | SearchStringRequestBody] = None,
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = True,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the list of informal tags containing the supplied string in their name or description. Async version.

        The search string is located in the request body and is interpreted as a plain string. The request parameters
        startsWith, endsWith and ignoreCase can be used to allow a fuzzy search. The request body also supports the
        specification of an effective time to restrict the search to elements that are/were effective at a particular time.

        Parameters
        ----------
        search_string : str, optional
            String to search for in tag names or descriptions.
        body : dict | SearchStringRequestBody, optional
            Details of the request. If provided, overrides other parameters.
        starts_with : bool, default True
            Does the value start with the supplied string?
        ends_with : bool, default False
            Does the value end with the supplied string?
        ignore_case : bool, default False
            Should the search ignore case?
        start_from : int, default 0
            Index of the list to start from (0 for start).
        page_size : int, default max_paging_size
            Maximum number of elements to return.
        output_format : str, default "json"
            Format of the returned output.
        report_spec : str, optional
            Report specification for the returned output.
        **kwargs : dict, optional
            Additional parameters supported by the underlying find request:
            
            - anchor_domain : str - Domain to anchor the search
            - metadata_element_type : str - Specific metadata element type
            - metadata_element_subtypes : list[str] - List of metadata element subtypes
            - skip_relationships : list[str] - Relationship types to skip
            - include_only_relationships : list[str] - Only include these relationship types
            - skip_classified_elements : list[str] - Skip elements with these classifications
            - include_only_classified_elements : list[str] - Only include elements with these classifications
            - graph_query_depth : int - Depth of graph traversal (default 3)
            - governance_zone_filter : list[str] - Filter by governance zones
            - as_of_time : str - Historical query time
            - effective_time : str - Effective time for the query
            - relationship_page_size : int - Page size for relationships
            - limit_results_by_status : list[str] - Element status: ACTIVE (default) and/or DELETED
            - sequencing_order : str - Order of results
            - sequencing_property : str - Property to sequence by
            - property_names : list[str] - Specific properties to search

        Returns
        -------
        dict | str
            List of tag objects in the requested format.

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        The **kwargs parameter allows advanced users to access all parameters supported by the
        underlying _async_find_request helper method. Common parameters are explicitly listed
        in the signature for discoverability, while advanced parameters can be passed via kwargs.

        Examples
        --------
        Basic usage:
            >>> tags = await client._async_find_tags("project", starts_with=True)
        
        Advanced usage with kwargs:
            >>> tags = await client._async_find_tags(
            ...     "project",
            ...     starts_with=True,
            ...     governance_zone_filter=["internal"],
            ...     limit_results_by_status=["ACTIVE"]
            ... )
        """

        url = f"{self.command_root}feedback-manager/tags/by-search-string"
        
        # Build params dict with explicit parameters
        params = {
            'search_string': search_string,
            'starts_with': starts_with,
            'ends_with': ends_with,
            'ignore_case': ignore_case,
            'start_from': start_from,
            'page_size': page_size,
            'output_format': output_format,
            'report_spec': report_spec,
            'body': body
        }
        # Merge with any additional kwargs, removing None values
        params.update(kwargs)
        # Filter out None values, but keep search_string even if None (it's required)
        params = {k: v for k, v in params.items() if v is not None or k == 'search_string'}
        
        response = await self._async_find_request(url, _type="InformalTag", _gen_output=self._generate_feedback_output,
                                                  **params)
        return response

    @dynamic_catch
    def find_tags(
            self,
            search_string: str = "*",
            body: Optional[dict | SearchStringRequestBody] = None,
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = True,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the list of informal tags containing the supplied string.

        Parameters
        ----------
        search_string: str
            - string to search for.
        body: dict | SearchStringRequestBody
            - details of the request.
        starts_with
            - does the value start with the supplied string?
        ends_with
            - does the value end with the supplied string?
        ignore_case
            - should the search ignore case?
        start_from
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.

        Returns
        -------
        list of tag objects

        Raises
        ------
        PyegeriaException
        """
        response = run_sync(
            self._async_find_tags(search_string, body, starts_with, ends_with, ignore_case,
                                  start_from, page_size, output_format, report_spec, **kwargs)
        )
        return response

    async def _async_find_my_tags(
            self,
            search_string: str = "*",
            body: Optional[dict | SearchStringRequestBody] = None,
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = True,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the list of the calling user's private tags containing the supplied string in either the name or description.

        Parameters
        ----------
        search_string: str
            - string to search for.
        body: dict | SearchStringRequestBody
            - details of the request. Supersedes other parameters if present.
        starts_with
            - does the value start with the supplied string?
        ends_with
            - does the value end with the supplied string?
        ignore_case
            - should the search ignore case?
        start_from
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        output_format : str, default "JSON"
            - format of the returned output.
        report_spec : str | dict, optional
            - report specification for the returned output.

        Returns
        -------
        list of tag objects

        Raises
        ------
        PyegeriaException
        """

        url = f"{self.command_root}feedback-manager/tags/private/by-search-string"

        # Build params dict with explicit parameters
        params = {
            'search_string': search_string,
            'starts_with': starts_with,
            'ends_with': ends_with,
            'ignore_case': ignore_case,
            'start_from': start_from,
            'page_size': page_size,
            'output_format': output_format,
            'report_spec': report_spec,
            'body': body
        }
        # Merge with any additional kwargs, removing None values
        params.update(kwargs)
        # Filter out None values, but keep search_string even if None (it's required)
        params = {k: v for k, v in params.items() if v is not None or k == 'search_string'}

        response = await self._async_find_request(url, _type="InformalTag", _gen_output=self._generate_feedback_output,
                                                  **params)
        return response

    @dynamic_catch
    def find_my_tags(
            self,
            search_string: str = "*",
            body: Optional[dict | SearchStringRequestBody] = None,
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = True,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the list of the calling user's private tags containing the supplied string.

        Parameters
        ----------
        search_string: str
        body: dict | SearchStringRequestBody
            - detailed request - supersedes other parameters.
        starts_with
            - does the value start with the supplied string?
        ends_with
            - does the value end with the supplied string?
        ignore_case
            - should the search ignore case?
        start_from
            - index of the list to start from (0 for start).
        page_size
            - maximum number of elements to return.
        output_format : str, default "JSON"
            - format of the returned output.
        report_spec : str | dict, optional
            - report specification for the returned output.

        Returns
        -------
        list of tag objects

        Raises
        ------
        PyegeriaException
        """
        response = run_sync(
            self._async_find_my_tags(
                search_string,
                body,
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
        return response

    @dynamic_catch
    async def _async_add_tag_to_element(
            self,
            element_guid: str,
            tag_guid: str,
            is_public: bool = False,
            body: Optional[dict | NewRelationshipRequestBody] = None,

    ) -> None:
        """
        Adds an informal tag (either private of public) to an element. Async Version.

        Parameters
        ----------

        element_guid
            - unique id for the element.
        tag_guid
            - unique id of the tag.

        body: dict | NewRelationshipRequestBody
            - optional detailed information for the request.

        Returns
        -------
        Void

        Raises
        ------
        PyegeriaException
        """
        is_public_s = str(is_public).lower()

        url = f"{self.command_root}feedback-manager/elements/{element_guid}/tags/{tag_guid}?isPublic={is_public_s}"
        await self._async_new_relationship_request(url, 'InformalTag', body)

    @dynamic_catch
    def add_tag_to_element(
            self,
            element_guid: str,
            tag_guid: str,
            is_public: bool = False,
            body: Optional[dict | NewRelationshipRequestBody] = None,

    ) -> dict | str:
        """
        Adds an informal tag (either private of public) to an element. Async Version.

        Parameters
        ----------

        element_guid
            - unique id for the element.
        tag_guid
            - unique id of the tag.

        body: dict | NewRelationshipRequestBody
            - optional detailed information for the request.

        Returns
        -------
        Void

        Raises
        ------
        PyegeriaException
        """
        run_sync(
            self._async_add_tag_to_element(
                element_guid,
                tag_guid,
                is_public,
                body
            )
        )

    @dynamic_catch
    async def _async_get_elements_by_tag(
            self,
            tag_guid: str,
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the list of unique identifiers for elements that are linked to a specific tag. Async Version.

        Parameters
        ----------
        tag_guid: str
            - unique identifier of tag.
        body
            - optional effective time
        start_from
            - index of the list to start from (0 for start)
        page_size
            - maximum number of elements to return.

        Returns
        -------
        element stubs list

        Raises
        ------
        PyegeriaException
        """
        url = f"{self.command_root}feedback-manager/elements/by-tag/{tag_guid}/retrieve"
        return await self._async_get_results_body_request(url, _type="Referenceable",
                                                         _gen_output=self._generate_feedback_output,
                                                         graph_query_depth=graph_query_depth,
                                                         start_from=start_from,
                                                         page_size=page_size, output_format=output_format,
                                                         report_spec=report_spec,
                                                         body=body, **kwargs)

    @dynamic_catch
    def get_elements_by_tag(
            self,
            tag_guid: str,
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the list of unique identifiers for elements that are linked to a specific tag.

        Parameters
        ----------
        tag_guid: str
            - unique identifier of tag.
        body
            - optional effective time
        start_from
            - index of the list to start from (0 for start)
        page_size
            - maximum number of elements to return.

        Returns
        -------
        element stubs list

        Raises
        ------
        PyegeriaException
        """
        response = run_sync(
            self._async_get_elements_by_tag(tag_guid, graph_query_depth, start_from, page_size,
                                           output_format, report_spec, body, **kwargs)
        )
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    async def _async_get_attached_tags(
            self,
            element_guid: str,
            metadata_element_type: str | None = "InformalTag",
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the informal tags attached to an element. Async Version.

        Parameters
        ----------
        element_guid: str
            - unique identifier for the element that the ratings are connected to

        body
            - optional effective time
        start_from
            - index of the list to start from (0 for start)
        page_size
            - maximum number of elements to return.

        Returns
        -------
        List of InformalTags (InformalTagsResponse)

        Raises
        ------
        PyegeriaException
        """
        url = f"{self.command_root}feedback-manager/elements/{element_guid}/tags/retrieve"
        return await self._async_get_results_body_request(url, _type=metadata_element_type,
                                                         _gen_output=self._generate_feedback_output,
                                                         graph_query_depth=graph_query_depth,
                                                         start_from=start_from,
                                                         page_size=page_size, output_format=output_format,
                                                         report_spec=report_spec,
                                                         body=body, **kwargs)

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    def get_attached_tags(
            self,
            element_guid: str,
            metadata_element_type: str | None = "InformalTag",
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the informal tags attached to an element.

        Parameters
        ----------
        element_guid: str
            - unique identifier for the element that the ratings are connected to

        body
            - optional effective time
        start_from
            - index of the list to start from (0 for start)
        page_size
            - maximum number of elements to return.

        Returns
        -------
        List of InformalTags (InformalTagsResponse)

        Raises
        ------
        PyegeriaException
        """
        response = run_sync(
            self._async_get_attached_tags(element_guid, metadata_element_type, graph_query_depth,
                                          start_from, page_size, output_format, report_spec, body, **kwargs)
        )
        return response

    async def _async_remove_tag_from_element(
            self,
            element_guid: str,
            tag_guid: str,
            body: dict = None,

    ) -> dict | str:
        """
        Removes a link between a tag and an element that was added by this user.


        Parameters
        ----------

        element_guid
            - unique id for the element.
        tag_guid
            - unique id of the tag.

        body
            - null request body needed for correct protocol exchange.

        Returns
        -------
        Void

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.
        """

        url = f"{self.command_root}feedback-manager/elements/{element_guid}/tags/{tag_guid}/remove"
        await self._async_make_request("POST", url, body)

    def remove_tag_from_element(
            self,
            element_guid: str,
            tag_guid: str,
            body: dict = None,

    ) -> dict | str:
        """
        Removes a link between a tag and an element that was added by this user.


        Parameters
        ----------
        element_guid
            - unique id for the element.
        tag_guid
            - unique id of the tag.

       body
            - null request body needed for correct protocol exchange.

        Returns
        -------
        Void

        Raises
        ------
        PyegeriaInvalidParameterException
            one of the parameters is null or invalid or
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository or
        PyegeriaUnauthorizedException
            the requesting user is not authorized to issue this request.
        """
        response = run_sync(
            self._async_remove_tag_from_element(
                element_guid,
                tag_guid,
                body
            )
        )
        return response
    #
    # Likes
    #
    @dynamic_catch
    async def _async_add_like_to_element(
            self,
            element_guid: str,
            emoji: str = None,
            body: Optional[dict] = None
    ) -> dict | str:
        """
        Creates a "like" object and attaches it to an element. Async version.

        Parameters
        ----------
        element_guid : str
            Unique identifier for the element.
        emoji :str, default None
            an optional emoji string
        body : dict, optional
            Optional effective time.

        Returns
        -------
        dict | str
            Response from the server.

        Raises
        ------
        PyegeriaInvalidParameterException
            One of the parameters is null or invalid.
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository.
        PyegeriaUnauthorizedException
            The requesting user is not authorized to issue this request.

        Notes:
        {
          "class" : "NewAttachmentRequestBody",
          "initialClassifications" : {
            "ZoneMembership" : {
              "class" : "ZoneMembershipProperties",
              "zoneMembership" : "erinoverview"
            }
          "properties" : {
            "class" : "LikeProperties",
            "emoji" : "Add characters here as text"
          }
        }

        """

        if body is None and emoji:
            # The like carries the caller's emoji. No zone is set: Egeria anchors a Like to the liked element,
            # so it is exactly as visible as that element (this endpoint ignores initialClassifications).
            body = {
              "class" : "UpdateElementRequestBody",
              "properties" : {
                "class" : "LikeProperties",
                "emoji" : emoji
                }
            }
        url = f"{self.command_root}feedback-manager/elements/{element_guid}/likes"
        if body:
            response = await self._async_make_request("POST", url, body)
        else:
            response = await self._async_make_request("POST", url)
        return response.json()

    def add_like_to_element(
            self,
            element_guid: str,
            emoji: str = None,
            body: Optional[dict] = None
    ) -> dict | str:
        """
        Creates a "like" object and attaches it to an element.

        Parameters
        ----------
        element_guid : str
            Unique identifier for the element.
        emoji :str, default None
            an optional emoji string
        body : dict, optional
            Optional effective time.

        Returns
        -------
        dict | str
            Response from the server.

        Raises
        ------
        PyegeriaInvalidParameterException
            One of the parameters is null or invalid.
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository.
        PyegeriaUnauthorizedException
            The requesting user is not authorized to issue this request.

        Notes
        _____
        {
          "class" : "NewAttachmentRequestBody",
          "initialClassifications" : {
            "ZoneMembership" : {
              "class" : "ZoneMembershipProperties",
              "zoneMembership" : "erinoverview"
            }
          },
          "properties" : {
            "class" : "LikeProperties",
            "emoji" : "Add characters here as text"
          }
        }
        """
        response = run_sync(
            self._async_add_like_to_element(element_guid, emoji, body)
        )
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    async def _async_get_attached_likes(
            self,
            element_guid: str,
            metadata_element_type: str | None = "Like",
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the likes attached to an element. Async version.

        Parameters
        ----------
        element_guid : str
            Unique identifier for the element that the likes are connected to.
        body : dict, optional
            Optional effective time.
        start_from : int, default 0
            Index of the list to start from (0 for start).
        page_size : int, default 0
            Maximum number of elements to return.
        output_format : str, default "JSON"
            Format of the returned output.
        report_spec : str, optional
            Report specification for the returned output.

        Returns
        -------
        dict | str
            List of likes in the requested format.

        Raises
        ------
        PyegeriaException
        """
        url = f"{self.command_root}feedback-manager/elements/{element_guid}/likes/retrieve"
        return await self._async_get_results_body_request(url, _type=metadata_element_type,
                                                         _gen_output=self._generate_feedback_output,
                                                         graph_query_depth=graph_query_depth,
                                                         start_from=start_from,
                                                         page_size=page_size, output_format=output_format,
                                                         report_spec=report_spec,
                                                         body=body, **kwargs)

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    def get_attached_likes(
            self,
            element_guid: str,
            metadata_element_type: str | None = "Like",
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the likes attached to an element.

        Parameters
        ----------
        element_guid : str
            Unique identifier for the element that the likes are connected to.
        body : dict, optional
            Optional effective time.
        start_from : int, default 0
            Index of the list to start from (0 for start).
        page_size : int, default 0
            Maximum number of elements to return.
        output_format : str, default "JSON"
            Format of the returned output.
        report_spec : str, optional
            Report specification for the returned output.

        Returns
        -------
        dict | str
            List of likes in the requested format.

        Raises
        ------
        PyegeriaException
        """
        response = run_sync(
            self._async_get_attached_likes(element_guid, metadata_element_type, graph_query_depth,
                                           start_from, page_size, output_format, report_spec, body, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_remove_like_from_element(
            self,
            element_guid: str,
            body: Optional[dict] = None
    ) -> dict | str:
        """
        Removes a "Like" added to the element by this user. Async version.

        Parameters
        ----------
        element_guid : str
            Unique identifier for the element where the like is attached.
        body : dict, optional
            Optional effective time.

        Returns
        -------
        dict | str
            Response from the server.

        Raises
        ------
        PyegeriaInvalidParameterException
            One of the parameters is null or invalid.
        PyegeriaAPIException
            There is a problem removing the like from the metadata repository.
        PyegeriaUnauthorizedException
            The requesting user is not authorized to issue this request.
        """
        url = f"{self.command_root}feedback-manager/elements/{element_guid}/likes/remove"
        
        response = await self._async_make_request("POST", url, body)
        return response.json()

    def remove_like_from_element(
            self,
            element_guid: str,
            body: Optional[dict] = None
    ) -> dict | str:
        """
        Removes a "Like" added to the element by this user.

        Parameters
        ----------
        element_guid : str
            Unique identifier for the element where the like is attached.
        body : dict, optional
            Optional effective time.

        Returns
        -------
        dict | str
            Response from the server.

        Raises
        ------
        PyegeriaInvalidParameterException
            One of the parameters is null or invalid.
        PyegeriaAPIException
            There is a problem removing the like from the metadata repository.
        PyegeriaUnauthorizedException
            The requesting user is not authorized to issue this request.
        """
        response = run_sync(
            self._async_remove_like_from_element(element_guid, body)
        )
        return response

    #
    # Ratings
    #
    @dynamic_catch
    async def _async_add_rating_to_element(
            self,
            element_guid: str,
            is_public: bool = True,
            body: Optional[dict] = None
    ) -> dict | str:
        """
        Adds a star rating and optional review text to the element. Async version.

        Parameters
        ----------
        element_guid : str
            Unique identifier for the element.
        is_public : bool, default True
            Is this visible to other people?
        body : dict, optional
            Contains the StarRating and user review of element.

        Returns
        -------
        dict | str
            Element GUID of the rating.

        Raises
        ------
        PyegeriaInvalidParameterException
            One of the parameters is null or invalid.
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository.
        PyegeriaUnauthorizedException
            The requesting user is not authorized to issue this request.

        Notes
        _____
        rating_body = {
            "class": "NewAttachmentRequestBody",
            "properties": {
                "class": "RatingProperties",
                "starRating": 5,
                "review": "Excellent test element!"
            }
        }
        """
        if body is None:
            body = {}
        
        url = (f"{self.command_root}feedback-manager/elements/{element_guid}/ratings"
               f"?isPublic={is_public}")
        
        response = await self._async_make_request("POST", url, body)
        return response.json()

    def add_rating_to_element(
            self,
            element_guid: str,
            is_public: bool = True,
            body: Optional[dict] = None
    ) -> dict | str:
        """
        Adds a star rating and optional review text to the element.

        Parameters
        ----------
        element_guid : str
            Unique identifier for the element.
        is_public : bool, default True
            Is this visible to other people?
        body : dict, optional
            Contains the StarRating and user review of element.

        Returns
        -------
        dict | str
            Element GUID of the rating.

        Raises
        ------
        PyegeriaInvalidParameterException
            One of the parameters is null or invalid.
        PyegeriaAPIException
            There is a problem adding the element properties to the metadata repository.
        PyegeriaUnauthorizedException
            The requesting user is not authorized to issue this request.

        Notes
        _____
        rating_body = {
            "class": "NewAttachmentRequestBody",
            "properties": {
                "class": "RatingProperties",
                "starRating": 5,
                "review": "Excellent test element!"
            }
        }
        """
        response = run_sync(
            self._async_add_rating_to_element(element_guid, is_public, body)
        )
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    async def _async_get_attached_ratings(
            self,
            element_guid: str,
            metadata_element_type: str | None = "Rating",
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the ratings attached to an element. Async version.

        Parameters
        ----------
        element_guid : str
            Unique identifier for the element that the ratings are connected to.
        body : dict, optional
            Optional effective time.
        start_from : int, default 0
            Index of the list to start from (0 for start).
        page_size : int, default 0
            Maximum number of elements to return.
        output_format : str, default "JSON"
            Format of the returned output.
        report_spec : str, optional
            Report specification for the returned output.

        Returns
        -------
        dict | str
            List of ratings in the requested format.

        Raises
        ------
        PyegeriaException
        """
        url = f"{self.command_root}feedback-manager/elements/{element_guid}/ratings/retrieve"
        return await self._async_get_results_body_request(url, _type=metadata_element_type,
                                                         _gen_output=self._generate_feedback_output,
                                                         graph_query_depth=graph_query_depth,
                                                         start_from=start_from,
                                                         page_size=page_size, output_format=output_format,
                                                         report_spec=report_spec,
                                                         body=body, **kwargs)

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    def get_attached_ratings(
            self,
            element_guid: str,
            metadata_element_type: str | None = "Rating",
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: Optional[str | dict] = None,
            body: Optional[dict | ResultsRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the ratings attached to an element.

        Parameters
        ----------
        element_guid : str
            Unique identifier for the element that the ratings are connected to.
        body : dict, optional
            Optional effective time.
        start_from : int, default 0
            Index of the list to start from (0 for start).
        page_size : int, default 0
            Maximum number of elements to return.
        output_format : str, default "JSON"
            Format of the returned output.
        report_spec : str, optional
            Report specification for the returned output.

        Returns
        -------
        dict | str
            List of ratings in the requested format.

        Raises
        ------
        PyegeriaException
        """
        response = run_sync(
            self._async_get_attached_ratings(element_guid, metadata_element_type, graph_query_depth,
                                             start_from, page_size, output_format, report_spec, body, **kwargs)
        )
        return response

    @dynamic_catch
    async def _async_remove_rating_from_element(
            self,
            element_guid: str,
            body: Optional[dict] = None
    ) -> dict | str:
        """
        Removes a star rating/review that was added to the element by this user. Async version.

        Parameters
        ----------
        element_guid : str
            Unique identifier for the element where the rating is attached.
        body : dict, optional
            Optional effective time.

        Returns
        -------
        dict | str
            Response from the server.

        Raises
        ------
        PyegeriaInvalidParameterException
            One of the parameters is null or invalid.
        PyegeriaAPIException
            There is a problem removing the rating from the metadata repository.
        PyegeriaUnauthorizedException
            The requesting user is not authorized to issue this request.
        """
        url = f"{self.command_root}feedback-manager/elements/{element_guid}/ratings/remove"
        
        response = await self._async_make_request("POST", url, body)
        return response.json()

    def remove_rating_from_element(
            self,
            element_guid: str,
            body: Optional[dict] = None
    ) -> dict | str:
        """
        Removes a star rating/review that was added to the element by this user.

        Parameters
        ----------
        element_guid : str
            Unique identifier for the element where the rating is attached.
        body : dict, optional
            Optional effective time.

        Returns
        -------
        dict | str
            Response from the server.

        Raises
        ------
        PyegeriaInvalidParameterException
            One of the parameters is null or invalid.
        PyegeriaAPIException
            There is a problem removing the rating from the metadata repository.
        PyegeriaUnauthorizedException
            The requesting user is not authorized to issue this request.
        """
        response = run_sync(
            self._async_remove_rating_from_element(element_guid, body)
        )
        return response


    #
    # Search Tags
    #
    @dynamic_catch
    async def _async_add_search_keyword_to_element(
            self,
            element_guid: str,
            keyword: Optional[str] = None,
            body: dict = None,
            description: Optional[str] = None,
    ) -> str:
        """
        Creates a search keyword and attaches it to an element.
        The GUID returned is the identifier of the relationship. Async Version.

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        keyword: str = None
            - the name of the search keyword to add; sent as the keyword's displayName
        body: dict, optional
            - structure containing search string information - see Notes
        description: str = None
            - optional description of the keyword; ignored when body is given

        Returns
        -------
        Guid of the search keyword.

        Raises
        ------
        PyegeriaException

        Notes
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
        if body is None and keyword:
            body = {
                "class": "NewAttachmentRequestBody",
                "properties": {
                    "class": "SearchKeywordProperties",
                    "displayName": keyword,
                    "description": description,
                }
            }
        elif body is None:
            raise PyegeriaInvalidParameterException(context={"reason": "keyword or body is required"})

        url = f"{self.command_root}classification-explorer/elements/{element_guid}/search-keywords"

        response = await self._async_make_request("POST", url, body_slimmer(body))
        return response.json().get('guid', 'Search keyword was not created')

    @dynamic_catch
    def add_search_keyword_to_element(
            self,
            element_guid: str,
            keyword: Optional[str] = None,
            body: dict = None,
            description: Optional[str] = None,
    ) -> str:
        """
        Creates a search keyword and attaches it to an element.
        The GUID returned is the identifier of the relationship.

        Parameters
        ----------
        element_guid: str
            - the identity of the element to update
        keyword: str = None
            - the name of the search keyword to add; sent as the keyword's displayName
        body: dict, optional
            - structure containing search string information - see Notes
        description: str = None
            - optional description of the keyword; ignored when body is given

        Returns
        -------
        Guid of the search keyword.

        Raises
        ------
        PyegeriaException

        Notes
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

        response = run_sync(
            self._async_add_search_keyword_to_element(element_guid, keyword, body, description)
        )
        return response


    @dynamic_catch
    async def _async_update_search_keyword(
            self,
            keyword_guid: str,
            body: Optional[dict | UpdateElementRequestBody] = None,
    ) -> str:
        """
       Update the properties of a search keyword. Async Version.

        Parameters
        ----------
        keyword_guid: str
            - identity of the keyword to update
        body: dict | UpdateElementRequestBody, optional
            - structure containing keyword information - see Notes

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
          "class" : "UpdateElementRequestBody",
          "mergeUpdate": true,
          "properties" : {
            "class" : "SearchKeywordProperties",
            "displayName" : "myKeyword",
            "description" : "Add search keyword text here"
          }
        }

        """

        url = f"{self.command_root}classification-explorer/search-keywords/{keyword_guid}/update"
        await self._async_update_relationship_request(url, None, body_slimmer(body))

    @dynamic_catch
    def update_search_keyword(
            self,
            keyword_guid: str,
            body: Optional[dict | UpdateElementRequestBody] = None,
    ) -> None:
        """
        Update the properties of a search keyword.

         Parameters
         ----------
         keyword_guid: str
             - identity of the keyword to update
         body: dict | UpdateElementRequestBody, optional
             - structure containing keyword information - see Notes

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
            self._async_update_search_keyword(keyword_guid, body)
        )

    @dynamic_catch
    async def _async_remove_search_keyword(
            self,
            keyword_guid: str
    ) -> None:
        """
        Remove the search keyword for an element. Async Version.

        Parameters
        ----------
        keyword_guid: str
            - identity of the search keyword to remove.

        Returns
        -------

        Raises
        ------
        PyegeriaException


        """

        url = f"{self.command_root}classification-explorer/search-keywords/{keyword_guid}/remove"
        await self._async_delete_element_request(url = url, body = None, cascade_delete = False)

    @dynamic_catch
    def remove_search_keyword(
            self,
            keyword_guid,
    ) -> None:
        """
        Remove the search keyword for an element.

        Parameters
        ----------
        license_guid: str
            - identity of the license to remove

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException

        """

        run_sync(
            self._async_remove_search_keyword(keyword_guid )
        )

    @dynamic_catch
    async def _async_get_search_keyword_by_guid(
            self,
            guid: str,
            graph_query_depth: int = 3,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | GetRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return information about the specified search keyword. Async Version.

        Parameters
        ----------
        guid: str
            - unique identifier of tag.
        output_format: str, default "JSON"
            - output format for the response
        report_spec: str | dict, default None
            - report specification

        Returns
        -------
        Details of the search keyword in the requested format.

        Raises
        ------
        PyegeriaException

        """

        url = f"{self.command_root}classification-explorer/search-keywords/{guid}/retrieve"
        response = await self._async_get_guid_request(url, "SearchKeyword", self._generate_feedback_output,
                                                      graph_query_depth=graph_query_depth,
                                                      output_format=output_format, report_spec=report_spec,
                                                      body=body, **kwargs)
        return response

    @dynamic_catch
    def get_search_keyword_by_guid(
            self,
            guid: str,
            graph_query_depth: int = 3,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | GetRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return information about the specified search keyword.

        Parameters
        ----------
        guid: str
            - unique identifier of tag.
        output_format: str, default "JSON"
            - output format for the response
        report_spec: str | dict, default None
            - report specification

        Returns
        -------
        Details of the search keyword in the requested format.

        Raises
        ------
        PyegeriaException

        """
        response = run_sync(
            self._async_get_search_keyword_by_guid(guid, graph_query_depth, output_format, report_spec, body, **kwargs)
        )
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    @routes_all_to("_async_find_search_keywords")
    async def _async_get_search_keyword_by_keyword(
            self,
            name: str,
            metadata_element_type: str | None = "SearchKeyword",
            metadata_element_subtypes: list[str] | None = None,
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | FilterRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return information about the specified search keyword. Async Version.

        Parameters
        ----------
        name : str
            - keyword to search for.
        start_from: int, default 0
            - start index of the search keyword
        page size
            - output_format: str, default "JSON
        output_format: str, default "JSON"
            - output format for the response
        report_spec: str | dict, default None
            - report specification
        body: dict | FilterRequestBody, optional
            - structure containing detailed request information.

        Returns
        -------
        Details of the search keyword in the requested format.

        Raises
        ------
        PyegeriaException

        """
        url = f"{self.command_root}classification-explorer/search-keywords/by-keyword"
        response = await self._async_get_name_request(url, _type="SearchKeyword",
                                                      _gen_output=self._generate_feedback_output,
                                                      filter_string=name,
                                                      metadata_element_type=metadata_element_type,
                                                      metadata_element_subtypes=metadata_element_subtypes,
                                                      graph_query_depth=graph_query_depth,
                                                      start_from=start_from,
                                                      page_size=page_size, output_format=output_format,
                                                      report_spec=report_spec,
                                                      body=body, **kwargs)
        return response

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    def get_search_keyword_by_keyword(
            self,
            name: str = "*",
            metadata_element_type: str | None = "SearchKeyword",
            metadata_element_subtypes: list[str] | None = None,
            graph_query_depth: int = 3,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | FilterRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return information about the specified search keyword.

        Parameters
        ----------
        name : str
            - keyword to search for.
        start_from: int, default 0
            - start index of the search keyword
        output_format: str, default "JSON"
            - output format for the response
        report_spec: str | dict, default None
            - report specification
        body: dict | FilterRequestBody, optional
            - structure containing detailed request information.

        Returns
        -------
        Details of the search keyword in the requested format.

        Raises
        ------
        PyegeriaException

        """
        response = run_sync(
            self._async_get_search_keyword_by_keyword(name, metadata_element_type, metadata_element_subtypes,
                                                     graph_query_depth, start_from, page_size,
                                                     output_format, report_spec, body, **kwargs)
        )
        return response

    async def _async_find_search_keywords(
            self,
            search_string: str = "*",
            body: Optional[dict | SearchStringRequestBody] = None,
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = True,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            **kwargs
    ) -> dict | str:
        """
        Return the list of search keywords containing the supplied string. Async version.

        The search string is located in the request body and is interpreted as a plain string. The request parameters
        startsWith, endsWith and ignoreCase can be used to allow a fuzzy search. The request body also supports the
        specification of an effective time to restrict the search to elements that are/were effective at a particular time.

        Parameters
        ----------
        search_string : str
            String to search for in search keyword names or descriptions.
        body : dict | SearchStringRequestBody, optional
            Details of the request. If provided, overrides other parameters.
        starts_with : bool, default False
            Does the value start with the supplied string?
        ends_with : bool, default False
            Does the value end with the supplied string?
        ignore_case : bool, default True
            Should the search ignore case?
        start_from : int, default 0
            Index of the list to start from (0 for start).
        page_size : int, default 0
            Maximum number of elements to return (0 for server default).
        output_format : str, default "JSON"
            Format of the returned output.
        report_spec : str | dict, optional
            Report specification for the returned output.
        **kwargs : dict, optional
            Additional parameters supported by the underlying find request:
            
            - anchor_domain : str - Domain to anchor the search
            - metadata_element_type : str - Specific metadata element type
            - metadata_element_subtypes : list[str] - List of metadata element subtypes
            - skip_relationships : list[str] - Relationship types to skip
            - include_only_relationships : list[str] - Only include these relationship types
            - skip_classified_elements : list[str] - Skip elements with these classifications
            - include_only_classified_elements : list[str] - Only include elements with these classifications
            - graph_query_depth : int - Depth of graph traversal (default 3)
            - governance_zone_filter : list[str] - Filter by governance zones
            - as_of_time : str - Historical query time
            - effective_time : str - Effective time for the query
            - relationship_page_size : int - Page size for relationships
            - limit_results_by_status : list[str] - Element status: ACTIVE (default) and/or DELETED
            - sequencing_order : str - Order of results
            - sequencing_property : str - Property to sequence by
            - property_names : list[str] - Specific properties to search

        Returns
        -------
        dict | str
            List of search keyword objects in the requested format.

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        The **kwargs parameter allows advanced users to access all parameters supported by the
        underlying _async_find_request helper method. Common parameters are explicitly listed
        in the signature for discoverability, while advanced parameters can be passed via kwargs.

        Examples
        --------
        Basic usage:
            >>> keywords = await client._async_find_search_keywords("data", starts_with=True)
        
        Advanced usage with kwargs:
            >>> keywords = await client._async_find_search_keywords(
            ...     "data",
            ...     starts_with=True,
            ...     governance_zone_filter=["internal"],
            ...     limit_results_by_status=["ACTIVE"]
            ... )
        """
        # if body is None and search_string:
        #     body = {
        #         "class": "SearchStringRequestBody",
        #         "searchString": search_string if search_string != "*" else None,
        #         "startFrom": start_from,
        #         "pageSize": page_size
        #     }
        url = f"{self.command_root}classification-explorer/search-keywords/by-search-string"
        # Build params dict with explicit parameters
        params = {
            'search_string': search_string,
            'starts_with': starts_with,
            'ends_with': ends_with,
            'ignore_case': ignore_case,
            'start_from': start_from,
            'page_size': page_size,
            'output_format': output_format,
            'report_spec': report_spec,
            'body': body
        }
        # Merge with any additional kwargs, removing None values
        params.update(kwargs)
        # Filter out None values, but keep search_string even if None (it's required)
        params = {k: v for k, v in params.items() if v is not None or k == 'search_string'}
        
        response = await self._async_find_request(url, _type="SearchKeyword",
                                                  _gen_output=self._generate_feedback_output, **params)
        return response

    @dynamic_catch
    def find_search_keywords(
            self,
            search_string: str = "*",
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str = None,
            body: Optional[dict | SearchStringRequestBody] = None,
            **kwargs
    ) -> dict | str:
        """
        Return the list of search keywords containing the supplied string.

        Parameters
        ----------
        search_string : str
            - keyword to search for.
        start_from: int, default 0
            - start index of the search keyword
        output_format: str, default "JSON"
            - output format for the response
        report_spec: str | dict, default None
            - report specification
        body: dict | SearchStringRequestBody, optional
            - structure containing detailed request information.

        Returns
        -------
        Details of the search keyword in the requested format.

        Raises
        ------
        PyegeriaException

        """
        response = run_sync(
            self._async_find_search_keywords(search_string, body, start_from=start_from, page_size=page_size,
                                             output_format=output_format, report_spec=report_spec, **kwargs)
        )
        return response

    @dynamic_catch
    def _extract_comment_properties(self, element: dict, columns_struct: dict) -> dict:
        props = element.get('properties', {}) or {}
        normalized = {
            'properties': props,
            'elementHeader': element.get('elementHeader', {}),
        }
        # Common population pipeline
        col_data = populate_common_columns(element, columns_struct)
        columns_list = col_data.get('formats', {}).get('attributes', [])
        # Overlay extras (project roles) only where empty
        # extra = self._extract_additional_project_properties(element, columns_struct)
        # col_data = overlay_additional_values(col_data, extra)
        return col_data

    @dynamic_catch
    def _extract_feedback_properties(self, element: dict, columns_struct: dict) -> dict:
        props = element.get('properties', {}) or {}
        normalized = {
            'properties': props,
            'elementHeader': element.get('elementHeader', {}),
        }
        # Common population pipeline
        col_data = populate_common_columns(element, columns_struct)
        columns_list = col_data.get('formats', {}).get('attributes', [])
        # Overlay extras (project roles) only where empty
        keyword_elements = element.get("keywordElements", [])

        if keyword_elements != [] and isinstance(element['keywordElements'], list):
            extra = self._extract_element_properties_for_keyword(element, columns_struct)
            col_data = overlay_additional_values(col_data, extra)

        note_logs = element.get("presentInNoteLogs", [])
        if note_logs != []:
            extra = self._extract_element_properties_for_notes( element, columns_struct)
            col_data = overlay_additional_values(col_data, extra)

        return col_data

    @dynamic_catch
    def _generate_feedback_output(self, elements: dict | list[dict], search_string: Optional[str] = None,
                                  element_type_name: Optional[str] = None,
                                  output_format: str = 'DICT',
                                  report_spec: dict | str = None,
                                  **kwargs) -> str | list[dict]:
        return self._generate_formatted_output(
            elements=elements,
            query_string=search_string,
            entity_type=element_type_name,
            output_format=output_format,
            extract_properties_func=self._extract_feedback_properties,
            report_spec=report_spec,
            **kwargs
        )


    #
    # Helper functions for requests
    #

    @staticmethod
    def _validate_body(validator: Callable[[dict], Any], body: dict) -> Any:
        """Run a body validator (a TypeAdapter.validate_python or Model.model_validate
        bound method) and convert a raw pydantic ValidationError into a clear
        PyegeriaInvalidParameterException naming the offending field(s), instead of
        letting it propagate raw out of the many request-body construction sites in
        this class (e.g. a malformed as_of_time string reaching a datetime-typed
        field). Both call styles (`self._xxx_adapter.validate_python` and
        `SomeModel.model_validate`) are plain callables taking the raw dict, so one
        helper covers both uniformly.
        """
        try:
            return validator(body)
        except ValidationError as e:
            additional_info = {
                "reason": "Request body failed validation",
                "validation_errors": e.errors(include_url=False),
            }
            raise PyegeriaInvalidParameterException(None, None, additional_info, e) from e

    @dynamic_catch
    def validate_new_attachment_request(self, body: dict | NewAttachmentRequestBody,
                                        prop: Optional[list[str]] = None) -> NewAttachmentRequestBody | None:
        if isinstance(body, NewAttachmentRequestBody):
            validated_body = body

        elif isinstance(body, dict):
            validated_body = self._validate_body(self._new_attachment_request_adapter.validate_python, body)
        else:
            return None
        return validated_body

    @dynamic_catch
    def validate_new_element_request(self, body: dict | NewElementRequestBody,
                                     prop: Optional[list[str]] = None) -> NewElementRequestBody | None:
        if isinstance(body, NewElementRequestBody):
            # if body.properties.class_ in prop:
            validated_body = body
            # else:
            #     raise PyegeriaInvalidParameterException(additional_info=
            #                                             {"reason": "unexpected property class name"})

        elif isinstance(body, dict):
            # if body.get("properties", {}).get("class", "") == prop:
            validated_body = self._validate_body(self._new_element_request_adapter.validate_python, body)
            # else:
            #     raise PyegeriaInvalidParameterException(additional_info=
            #                                             {"reason": "unexpected property class name"})
        else:
            return None
        return validated_body

    @dynamic_catch
    def validate_add_external_id_request(self, body: dict | NewExternalIdRequestBody,
                                         prop: Optional[list[str]] = None) -> NewExternalIdRequestBody | None:
        if isinstance(body, NewExternalIdRequestBody):
            validated_body = body

        elif isinstance(body, dict):
            validated_body = self._validate_body(self._new_external_id_request_adapter.validate_python, body)
        else:
            return None
        return validated_body

    @dynamic_catch
    def validate_new_element_from_template_request(self, body: dict | TemplateRequestBody
                                                   ) -> NewElementRequestBody | None:
        if isinstance(body, TemplateRequestBody):
            validated_body = body

        elif isinstance(body, dict):
            # if body.get("properties", {}).get("class", "") == prop:
            validated_body = self._validate_body(self._template_request_adapter.validate_python, body)
        else:
            return None
        return validated_body

    @dynamic_catch
    def validate_new_relationship_request(self, body: dict | NewRelationshipRequestBody,
                                          prop: Optional[list[str]] = None) -> NewRelationshipRequestBody | None:
        if isinstance(body, NewRelationshipRequestBody):
            # If a NewRelationshipRequestBody object is passed, we trust it,
            # but still check if prop is provided and matches.
            # To be more permissive, we allow it if prop is None or it matches.
            if prop is None or body.properties.get("class") in prop:
                validated_body = body
            else:
                # If it doesn't match the specific prop class, we still allow it
                # if it's a valid object, but log a warning if needed.
                # For now, let's just return it as is.
                validated_body = body
        elif isinstance(body, dict):
            if prop is None or body.get("properties", {}).get("class", "") in prop:
                validated_body = self._validate_body(self._new_relationship_request_adapter.validate_python, body)
            else:
                # Fallback: try to validate even if prop doesn't match
                validated_body = self._validate_body(self._new_relationship_request_adapter.validate_python, body)
        else:
            return None
        return validated_body

    @dynamic_catch
    def validate_new_classification_request(self, body: dict | NewClassificationRequestBody,
                                            prop: str | list[str] = None) -> NewClassificationRequestBody | None:
        if isinstance(body, NewClassificationRequestBody):
            if (prop and body.properties.get("class") in prop) or (prop is None):
                validated_body = body
            else:
                raise PyegeriaInvalidParameterException(additional_info=
                                                        {"reason": "unexpected property class name"})

        elif isinstance(body, dict):
            if prop is None or body.get("properties", {}).get("class", "") in prop:
                validated_body = self._validate_body(self._new_classification_request_adapter.validate_python, body)
            else:
                raise PyegeriaInvalidParameterException(additional_info=
                                                        {"reason": "unexpected property class name"})
        else:
            return None

        return validated_body

    @staticmethod
    def _archive_delete_body(body: Optional[dict | DeleteElementRequestBody] = None) -> dict | DeleteElementRequestBody:
        """Return a copy of a delete request body with deleteMethod ARCHIVE (ISSUE-159). Egeria routes an
        ARCHIVE delete to its archive operation: the element is classified Memento and its qualifiedName
        gets an `_archivedOn_<date>` suffix, and MetadataExpert.restore_metadata_element reverses it."""
        if isinstance(body, DeleteElementRequestBody):
            return body.model_copy(update={"delete_method": DeleteMethod.ARCHIVE})
        body = dict(body or {})
        body.setdefault("class", "DeleteElementRequestBody")
        body["deleteMethod"] = DeleteMethod.ARCHIVE.value
        return body

    @dynamic_catch
    def validate_delete_element_request(self, body: Optional[dict | DeleteElementRequestBody] = None,
                                        cascade_delete: bool = False) -> DeleteElementRequestBody | None:
        if isinstance(body, DeleteElementRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._delete_element_request_adapter.validate_python, body)
        else:  # handle case where body not provided
            body = {
                "class": "DeleteElementRequestBody",
                "cascadedDelete": cascade_delete
            }
            validated_body = self._validate_body(DeleteElementRequestBody.model_validate, body)
        return validated_body

    @dynamic_catch
    def validate_delete_relationship_request(self, body: dict | DeleteRelationshipRequestBody,
                                             cascade_delete: bool = False) -> DeleteRelationshipRequestBody | None:
        if isinstance(body, DeleteRelationshipRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._delete_relationship_request_adapter.validate_python, body)
        else:  # handle case where body not provided
            # body = {
            #     "class": "DeleteRelationshipRequestBody",
            #     "cascadedDelete": cascade_delete
            # }
            # validated_body = self._validate_body(DeleteRelationshipRequestBody.model_validate, body)
            return None
        return validated_body

    @dynamic_catch
    def validate_delete_classification_request(self, body: dict | DeleteClassificationRequestBody,
                                               cascade_delete: bool = False) -> DeleteClassificationRequestBody | None:
        if isinstance(body, DeleteClassificationRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._delete_classification_request_adapter.validate_python, body)
        else:  # handle case where body not provided
            body = {
                "class": "DeleteClassificationRequestBody",
                "cascadedDelete": cascade_delete
            }
            validated_body = self._validate_body(DeleteClassificationRequestBody.model_validate, body)
        return validated_body

    @dynamic_catch
    def validate_update_element_request(self, body: dict | UpdateElementRequestBody | UpdateClassificationRequestBody,
                                        prop: Optional[list[str]] = None) -> UpdateElementRequestBody | None:
        if isinstance(body, UpdateElementRequestBody | UpdateClassificationRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            if prop is None or (isinstance(body['properties'], dict) and body['properties'].get("class") in prop):
                validated_body = body
            else:
                raise PyegeriaInvalidParameterException(additional_info=
                                                        {"reason": "unexpected property class name"})

        elif isinstance(body, dict):
            # if body.get("properties", {}).get("class", "") in prop:
            validated_body = self._validate_body(self._update_element_request_adapter.validate_python, body)
            # else:
            #     raise PyegeriaInvalidParameterException(additional_info=
            #                                             {"reason": "unexpected property class name"})
        else:
            validated_body = None
        return validated_body

    @dynamic_catch
    def validate_update_properties_request(self, body: Optional[dict | UpdatePropertiesRequestBody] = None) -> UpdatePropertiesRequestBody | None:
        if isinstance(body, UpdatePropertiesRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._update_properties_request_adapter.validate_python, body)
        else:
            body = {"class": "UpdatePropertiesRequestBody"}
            validated_body = self._validate_body(UpdatePropertiesRequestBody.model_validate, body)
        return validated_body

    @dynamic_catch
    def validate_metadata_source_request(self, body: Optional[dict | MetadataSourceRequestBody] = None) -> MetadataSourceRequestBody | None:
        if isinstance(body, MetadataSourceRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._metadata_source_request_adapter.validate_python, body)
        else:
            body = {"class": "MetadataSourceRequestBody"}
            validated_body = self._validate_body(MetadataSourceRequestBody.model_validate, body)
        return validated_body

    @dynamic_catch
    def validate_re_identify_request(self, body: Optional[dict | ReIdentifyRequestBody] = None) -> ReIdentifyRequestBody | None:
        if isinstance(body, ReIdentifyRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._re_identify_request_adapter.validate_python, body)
        else:
            body = {"class": "ReIdentifyRequestBody"}
            validated_body = self._validate_body(ReIdentifyRequestBody.model_validate, body)
        return validated_body

    @dynamic_catch
    def validate_re_type_request(self, body: Optional[dict | ReTypeRequestBody] = None) -> ReTypeRequestBody | None:
        if isinstance(body, ReTypeRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._re_type_request_adapter.validate_python, body)
        else:
            body = {"class": "ReTypeRequestBody"}
            validated_body = self._validate_body(ReTypeRequestBody.model_validate, body)
        return validated_body

    @dynamic_catch
    def validate_re_home_request(self, body: Optional[dict | ReHomeRequestBody] = None) -> ReHomeRequestBody | None:
        if isinstance(body, ReHomeRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._re_home_request_adapter.validate_python, body)
        else:
            body = {"class": "ReHomeRequestBody"}
            validated_body = self._validate_body(ReHomeRequestBody.model_validate, body)
        return validated_body

    @dynamic_catch
    def validate_update_effectivity_dates_request(self, body: Optional[dict | UpdateEffectivityDatesRequestBody] = None) -> UpdateEffectivityDatesRequestBody | None:
        if isinstance(body, UpdateEffectivityDatesRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._update_effectivity_dates_request_adapter.validate_python, body)
        else:
            body = {"class": "UpdateEffectivityDatesRequestBody"}
            validated_body = self._validate_body(UpdateEffectivityDatesRequestBody.model_validate, body)
        return validated_body

    @dynamic_catch
    def validate_open_metadata_delete_request(self, body: Optional[dict | OpenMetadataDeleteRequestBody] = None) -> OpenMetadataDeleteRequestBody | None:
        if isinstance(body, OpenMetadataDeleteRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._open_metadata_delete_request_adapter.validate_python, body)
        else:  # handle case where body not provided
            body = {"class": "OpenMetadataDeleteRequestBody"}
            validated_body = self._validate_body(OpenMetadataDeleteRequestBody.model_validate, body)
        return validated_body

    @dynamic_catch
    def validate_archive_request(self, body: Optional[dict | DeleteElementRequestBody] = None) -> DeleteElementRequestBody | None:
        if isinstance(body, DeleteElementRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._delete_element_request_adapter.validate_python, body)
        else:
            body = {"class": "DeleteElementRequestBody"}
            validated_body = self._validate_body(DeleteElementRequestBody.model_validate, body)
        return validated_body

    @dynamic_catch
    def validate_new_open_metadata_element_request(self, body: Optional[dict | NewOpenMetadataElementRequestBody] = None) -> NewOpenMetadataElementRequestBody | None:
        if isinstance(body, NewOpenMetadataElementRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._new_open_metadata_element_request_adapter.validate_python, body)
        else:
            body = {"class": "NewOpenMetadataElementRequestBody"}
            validated_body = self._validate_body(NewOpenMetadataElementRequestBody.model_validate, body)
        return validated_body

    @dynamic_catch
    def validate_new_related_elements_request(self, body: Optional[dict | NewRelatedElementsRequestBody] = None) -> NewRelatedElementsRequestBody | None:
        if isinstance(body, NewRelatedElementsRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._new_related_elements_request_adapter.validate_python, body)
        else:
            body = {"class": "NewRelatedElementsRequestBody"}
            validated_body = self._validate_body(NewRelatedElementsRequestBody.model_validate, body)
        return validated_body

    @dynamic_catch
    async def _async_create_open_metadata_element_body_request(self, url: str, body: Optional[dict | NewOpenMetadataElementRequestBody] = None) -> str:
        validated_body = self.validate_new_open_metadata_element_request(body)
        response = await self._async_make_request("POST", url, validated_body.model_dump(by_alias=True, exclude_none=True))
        return response.json().get("guid")

    @dynamic_catch
    async def _async_update_properties_body_request(self, url: str, body: Optional[dict | UpdatePropertiesRequestBody] = None) -> None:
        validated_body = self.validate_update_properties_request(body)
        await self._async_make_request("POST", url, validated_body.model_dump(by_alias=True, exclude_none=True))

    @dynamic_catch
    async def _async_metadata_source_body_request(self, url: str, body: Optional[dict | MetadataSourceRequestBody] = None) -> None:
        validated_body = self.validate_metadata_source_request(body)
        await self._async_make_request("POST", url, validated_body.model_dump(by_alias=True, exclude_none=True))

    @dynamic_catch
    async def _async_re_identify_body_request(self, url: str, body: Optional[dict | ReIdentifyRequestBody] = None) -> None:
        validated_body = self.validate_re_identify_request(body)
        await self._async_make_request("POST", url, validated_body.model_dump(by_alias=True, exclude_none=True))

    @dynamic_catch
    async def _async_re_type_body_request(self, url: str, body: Optional[dict | ReTypeRequestBody] = None) -> None:
        validated_body = self.validate_re_type_request(body)
        await self._async_make_request("POST", url, validated_body.model_dump(by_alias=True, exclude_none=True))

    @dynamic_catch
    async def _async_re_home_body_request(self, url: str, body: Optional[dict | ReHomeRequestBody] = None) -> None:
        validated_body = self.validate_re_home_request(body)
        await self._async_make_request("POST", url, validated_body.model_dump(by_alias=True, exclude_none=True))

    @dynamic_catch
    async def _async_update_effectivity_dates_body_request(self, url: str, body: Optional[dict | UpdateEffectivityDatesRequestBody] = None) -> None:
        validated_body = self.validate_update_effectivity_dates_request(body)
        await self._async_make_request("POST", url, validated_body.model_dump(by_alias=True, exclude_none=True))

    @dynamic_catch
    async def _async_open_metadata_delete_body_request(self, url: str, body: Optional[dict | OpenMetadataDeleteRequestBody] = None) -> None:
        validated_body = self.validate_open_metadata_delete_request(body)
        await self._async_make_request("POST", url, validated_body.model_dump(by_alias=True, exclude_none=True))

    @dynamic_catch
    async def _async_archive_body_request(self, url: str, body: Optional[dict | DeleteElementRequestBody] = None) -> None:
        validated_body = self.validate_archive_request(body)
        await self._async_make_request("POST", url, validated_body.model_dump(by_alias=True, exclude_none=True))

    @dynamic_catch
    async def _async_create_related_elements_body_request(self, url: str, body: Optional[dict | NewRelatedElementsRequestBody] = None) -> str:
        validated_body = self.validate_new_related_elements_request(body)
        response = await self._async_make_request("POST", url, validated_body.model_dump(by_alias=True, exclude_none=True))
        return response.json().get("guid")

    # @dynamic_catch
    # def validate_update_status_request(self, status: Optional[str] = None, body: Optional[dict | UpdateStatusRequestBody] = None,
    #                                    prop: Optional[list[str]] = None) -> UpdateStatusRequestBody | None:
    #     if isinstance(body, UpdateStatusRequestBody):
    #         validated_body = body
    #
    #     elif isinstance(body, dict):
    #         validated_body = self._validate_body(self._update_element_request_adapter.validate_python, body)
    #
    #     elif status:
    #         body = {
    #             "class": "UpdateStatusRequestBody",
    #             "newStatus": status
    #         }
    #         validated_body = self._validate_body(UpdateStatusRequestBody.model_validate, body)
    #     else:
    #         raise PyegeriaInvalidParameterException
    #
    #     return validated_body

    @dynamic_catch
    def validate_update_relationship_request(self, body: dict | UpdateRelationshipRequestBody,
                                             prop: [str] = None) -> UpdateRelationshipRequestBody | None:
        if isinstance(body, UpdateRelationshipRequestBody):
            # if body.properties.class_ == prop:
            validated_body = body
            # else:
            #     raise PyegeriaInvalidParameterException(additional_info=
            #                                             {"reason": "unexpected property class name"})

        elif isinstance(body, dict):
            # if body.get("properties", {}).get("class", "") == prop:
            validated_body = self._validate_body(self._update_relationship_request_adapter.validate_python, body)
            # else:
            #     raise PyegeriaInvalidParameterException(additional_info=
            #                                             {"reason": "unexpected property class name"})
        else:
            validated_body = None
        return validated_body

    def _elements_noting_page_cap(self, response, default, key: str = "elements"):
        """The `elements` (or `key`, e.g. "relationships") of a list answer. When a caller is recording
        (`recording_list_requests`), the answer's facts go into the caller's own record, read back from the
        request that was sent, so every list helper is covered: `cap` = (shown, page_size, start_from) when
        the answer filled the page size, plus the graph depth and relationship filters sent. Nothing is kept
        on the client: a client shared by concurrent runs (dashboard tiles) never mixes one run's cap with
        another's (fix-now F8, read-back C1).

        `page` records what Egeria actually sent, before any method collapses it into "No elements found":
        "null" (the key absent or null: Egeria's "no more"), "empty" (`[]`: filtering emptied this page, so a
        pager carries on) or "rows". The return value is unchanged by recording (pager step 2)."""
        raw = response.json()
        elements = raw.get(key, default)
        record = LIST_REQUEST_RECORD.get()
        if record is None:
            return elements
        sent_value = raw.get(key)
        record["page"] = ("null" if sent_value is None
                          else "empty" if isinstance(sent_value, list) and not sent_value else "rows")
        try:
            sent = json.loads(response.request.content or b"{}")
        except Exception:  # noqa: BLE001 -- no request body (a GET) or not JSON: nothing to record
            return elements
        if not isinstance(sent, dict):
            return elements
        page_size = sent.get("pageSize")
        record["cap"] = ((len(elements), page_size, sent.get("startFrom") or 0)
                         if isinstance(elements, list) and isinstance(page_size, int) and page_size > 0
                         and len(elements) >= page_size else None)
        record["graph_query_depth"] = sent.get("graphQueryDepth")
        record["include_only_relationships"] = sent.get("includeOnlyRelationships")
        record["skip_relationships"] = sent.get("skipRelationships")
        return elements

    @dynamic_catch
    async def _async_find_request(self, url: str, _type: str, _gen_output: Callable[..., Any], search_string: str = "*",
                                  starts_with: bool = True, ends_with: bool = False, ignore_case: bool = True,
                                  anchor_domain: Optional[str] = None, anchor_type_name: Optional[str] = None,
                                  anchor_guid: Optional[str] = None,
                                  anchor_scope_guid=None, metadata_element_type: Optional[str] = None,
                                  metadata_element_subtypes: Optional[list[str]] = None,
                                  skip_relationships: Optional[list[str]] = None,
                                  include_only_relationships: Optional[list[str]] = None,
                                  skip_classified_elements: Optional[list[str]] = None,
                                  include_only_classified_elements: Optional[list[str]] = None,
                                  graph_query_depth: int = 3, max_mermaid_node_count: int = 10,
                                  governance_zone_filter: Optional[list[str]] = None, as_of_time: Optional[str] = None,
                                  effective_time: Optional[str] = None, relationship_page_size: int = 0,
                                  limit_results_by_status: Optional[list[str]] = None,
                                  sequencing_order: Optional[str] = None, sequencing_property: Optional[str] = None,
                                  output_format: str = "JSON", report_spec: Optional[str | dict] = None,
                                  start_from: int = 0, page_size: int | None = 0,
                                  property_names: Optional[list[str]] = None,
                                  body: dict | SearchStringRequestBody | FindPropertyNamesRequestBody = None,
                                  response_key: str = "elements",
                                  **kwargs) -> Any:
        """`response_key` names the field of the answer that holds the list: `elements` for the element searches,
        `relationships` for the relationship searches."""
        report_spec = await self._async_refresh_report_spec(report_spec, kwargs)  # refresh_spec=True (RS-EGERIA-TIER)
        _filters = filter_body_kwargs("search", kwargs)  # check names; map to wire names

        effective_search_string = None if search_string == '*' else search_string

        if isinstance(body, (SearchStringRequestBody, FindPropertyNamesRequestBody)):
            validated_body = body
        elif isinstance(body, dict):
            if body.get("class") == "FindPropertyNamesProperties":
                validated_body = self._validate_body(self._find_property_names_request_adapter.validate_python, body)
            else:
                validated_body = self._validate_body(self._search_string_request_adapter.validate_python, body)
        else:
            # Treat a lone '*' as a wildcard for any content: map to '.*' regex understood by Egeria
            search_string = None if search_string == "*" else search_string
            if page_size is None:
                page_size = 0

            if property_names:
                body = {
                    "class": "FindPropertyNamesProperties",
                    "metadataElementTypeName": metadata_element_type,
                    "propertyValue": search_string,
                    "propertyNames": property_names,
                    "startsWith": starts_with,
                    "endsWith": ends_with,
                    "ignoreCase": ignore_case,
                    "asOfTime": as_of_time,
                    "effectiveTime": effective_time,
                    "limitResultsByStatus": limit_results_by_status,
                    "sequencingOrder": sequencing_order,
                    "sequencingProperty": sequencing_property,
                    "startFrom": start_from,
                    "pageSize": page_size,
                    "metadataElementSubtypeNames": metadata_element_subtypes,
                    "skipRelationships": skip_relationships,
                    "includeOnlyRelationships": include_only_relationships,
                    "relationshipsPageSize": relationship_page_size,
                    "skipClassifiedElements": skip_classified_elements,
                    "includeOnlyClassifiedElements": include_only_classified_elements,
                    "graphQueryDepth": graph_query_depth,
                    "maxMermaidNodeCount": max_mermaid_node_count,
                    "anchorGUID": anchor_guid,
                    "anchorDomainName": anchor_domain,
                    "anchorScopeGUID": anchor_scope_guid,
                    "governanceZoneFilter": governance_zone_filter,
                    **_filters
                }
                if not body.get("metadataElementTypeName"):
                    body.pop("metadataElementTypeName", None)
                validated_body = self._validate_body(FindPropertyNamesRequestBody.model_validate, body)
            else:
                body = {
                    "class": "SearchStringRequestBody",
                    "searchString": effective_search_string,
                    "startsWith": starts_with,
                    "endsWith": ends_with,
                    "ignoreCase": ignore_case,
                    "anchorGUID": anchor_guid,
                    "anchorDomainName": anchor_domain,
                    "anchorScopeGUID": anchor_scope_guid,
                    "governanceZoneFilter": governance_zone_filter,
                    "metadataElementTypeName": metadata_element_type,
                    "metadataElementSubtypeNames": metadata_element_subtypes,
                    "skipRelationships": skip_relationships,
                    "includeOnlyRelationships": include_only_relationships,
                    "relationshipsPageSize": relationship_page_size,
                    "skipClassifiedElements": skip_classified_elements,
                    "includeOnlyClassifiedElements": include_only_classified_elements,
                    "graphQueryDepth": graph_query_depth,
                    "maxMermaidNodeCount": max_mermaid_node_count,
                    "asOfTime": as_of_time,
                    "effectiveTime": effective_time,
                    "limitResultsByStatus": limit_results_by_status,
                    "sequencingOrder": sequencing_order,
                    "sequencingProperty": sequencing_property,
                    "startFrom": start_from,
                    "pageSize": page_size,
                    **_filters
                }
                if not body.get("metadataElementTypeName"):
                    body.pop("metadataElementTypeName", None)
                validated_body = self._validate_body(SearchStringRequestBody.model_validate, body)

        json_body = validated_body.model_dump_json(indent=2, exclude_none=True, by_alias=True)

        response = await self._async_make_request("POST", url, json_body, timeout = 90)
        elements = self._elements_noting_page_cap(response, NO_ELEMENTS_FOUND, key=response_key)
        if type(elements) is str:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format and output_format.upper() != 'JSON':  # return a simplified markdown representation
            # logger.info(f"Found elements, output format: {output_format} and report_spec: {report_spec}")
            return _gen_output(elements=elements, search_string=search_string, element_type_name=_type,
                               output_format=output_format, report_spec=report_spec, **kwargs)
        return elements


    #: PY-63: what each by-name style helper's key is called in the refusal, from the suffix of its name
    _NAME_KEY_LABELS = {
        "name": "name", "keyword": "keyword", "category": "category", "network_address": "network address",
        "connector_provider_class_name": "connector provider class name",
        "deployed_implementation_type": "deployed implementation type", "dep_impl_type": "deployed implementation type",
        "type": "type", "analysis_step": "analysis step", "annotation_type": "annotation type",
    }

    def _name_request_refusal(self, helper: str) -> str:
        """The words of PY-63's refusal: "<helper> needs a <key>; use <find> to list all"."""
        import re as _re
        bare = helper[len("_async_"):] if helper.startswith("_async_") else helper
        suffix = bare.split("_by_", 1)[1] if "_by_" in bare else "name"
        label = self._NAME_KEY_LABELS.get(suffix, suffix.replace("_", " "))
        noun = _re.sub(r"^get_", "", bare.split("_by_", 1)[0])
        finds = sorted(n for n in dir(type(self)) if n.startswith("find_") and not n.startswith("find__")
                       and n[len("find_"):].startswith(noun.rstrip("s")[:6]))
        use = f"; use {finds[0]} to list all" if finds else ""
        return f"{bare} needs a {label}{use}. A null, empty or \"*\" {label} is refused by Egeria (HTTP 400)."

    def _refuse_missing_name(self, filter_value: Any) -> None:
        """PY-63: no Egeria by-name or by-type endpoint accepts a null name, and "*" is an exact match there, so a
        None, "" or "*" is refused here, after the helper's own default, before anything is sent."""
        if filter_value is not None and str(filter_value).strip() not in ("", "*"):
            return
        import sys as _sys
        frame, helper = _sys._getframe(1), "the by-name call"
        while frame is not None:
            name = frame.f_code.co_name
            if name.startswith("_async_get_") and name != "_async_get_name_request":
                helper = name
                break
            frame = frame.f_back
        raise PyegeriaInvalidParameterException(None, {"caller": helper},
                                                {"reason": self._name_request_refusal(helper)})

    @deprecated_names(metadata_element_type_name="metadata_element_type")
    @dynamic_catch
    async def _async_get_name_request(self, url: str, _type: str, _gen_output: Callable[..., Any],
                                      filter_string: str = "*",
                                      metadata_element_type: str | None = None,
                                      metadata_element_subtypes: list[str] | None = None,
                                      classification_names: list[str] | None = None,
                                      include_only_relationships: list[str] | None = None,
                                      skip_relationships: list[str] | None = None,
                                      graph_query_depth: int = 3,
                                      start_from: int = 0, page_size: int = 0, output_format: str = "JSON",
                                      report_spec: Optional[str | dict] = None,
                                      body: Optional[dict | FilterRequestBody] = None,
                                      max_mermaid_node_count=10, name_required: bool = True, **kwargs) -> Any:
        report_spec = await self._async_refresh_report_spec(report_spec, kwargs)  # refresh_spec=True (RS-EGERIA-TIER)

        if name_required:  # PY-63: `name_required=False` is for a helper whose key is in the URL path, not the filter
            if isinstance(body, FilterRequestBody):
                self._refuse_missing_name(body.filter_string)
            elif isinstance(body, dict):
                self._refuse_missing_name(body.get("filter", body.get("filter_string")))
            else:
                self._refuse_missing_name(filter_string)

        # ISSUE-131: this argument is spelt `metadata_element_type`, as in _async_find_request (6.2.28:
        # one name everywhere). The old `metadata_element_type_name` still works via @deprecated_names.
        _filters = filter_body_kwargs("name", kwargs)  # check names; map to wire names

        if isinstance(body, FilterRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._filter_request_adapter.validate_python,
                                                 _with_paging(body, start_from, page_size))
        else:
            filter_string = None if filter_string == "*" else filter_string
            classification_names = None if classification_names == [] else classification_names
            body = {
                "class": "FilterRequestBody",
                "filter": filter_string,
                "metadataElementTypeName": metadata_element_type,
                "metadataElementSubtypeNames": metadata_element_subtypes,
                "includeOnlyRelationships": include_only_relationships,
                "skipRelationships": skip_relationships,
                "graphQueryDepth": graph_query_depth,
                "startFrom": start_from,
                "pageSize": page_size,
                "includeOnlyClassifiedElements": classification_names,
                "maxMermaidNodeCount": max_mermaid_node_count,
                **_filters
            }
            validated_body = self._validate_body(FilterRequestBody.model_validate, body)

        # classification_names = validated_body.include_only_classified_elements
        # element_type_name = classification_names[0] if classification_names else _type

        json_body = validated_body.model_dump_json(indent=2, exclude_none=True)

        response = await self._async_make_request("POST", url, json_body)
        elements = self._elements_noting_page_cap(response, NO_ELEMENTS_FOUND)
        if type(elements) is str or len(elements) == 0:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format and output_format.upper() != 'JSON':  # return a simplified markdown representation
            logger.info(f"Found elements, output format: {output_format} and report_spec: {report_spec}")
            return _gen_output(elements=elements, filter_string=filter_string, element_type_name=_type,
                               output_format=output_format, report_spec=report_spec, **kwargs)
        return elements

    @dynamic_catch
    async def _async_get_guid_request(self, url: str, _type: str, _gen_output: Callable[..., Any],
                                      include_only_relationships: list[str] | None = None,
                                      skip_relationships: list[str] | None = None,
                                      graph_query_depth: int = 3,
                                      output_format: str = 'JSON', report_spec: Optional[str | dict] = None,
                                      body: Optional[dict | GetRequestBody | ResultsRequestBody] = None,
                                      max_mermaid_node_count=10,
                                      body_model: type[GetRequestBody | ResultsRequestBody] = GetRequestBody,
                                      filter_results_by_type: bool = True,
                                      **kwargs) -> Any:
        """Retrieve an element by GUID.

        Set `filter_results_by_type=False` when `_type` is only a rendering hint (or names a
        relationship type, which the server rejects as a metadataElementTypeName), so it is
        not sent in the default request body.

        `body_model` selects the request-body class to send. It defaults to
        GetRequestBody, which is what nearly every endpoint reached through
        this helper documents. A few endpoints document ResultsRequestBody
        instead (e.g. governance-officer's .../graph); they pass it explicitly
        rather than switching to _async_get_results_body_request, because only
        this helper understands the singular "elementGraph" response key.
        """
        report_spec = await self._async_refresh_report_spec(report_spec, kwargs)  # refresh_spec=True (RS-EGERIA-TIER)
        _filters = filter_body_kwargs("get", kwargs)  # check names; map to wire names
        if isinstance(body, (GetRequestBody, ResultsRequestBody)):
            validated_body = body
        elif isinstance(body, dict):
            adapter = (self._get_request_adapter.validate_python
                       if body_model is GetRequestBody
                       else self._results_request_adapter.validate_python)
            validated_body = self._validate_body(adapter, body)
        else:
            _type = _type.replace(" ", "")
            body = {
                "class": body_model.__name__,
                "metadataElementTypeName": _type if filter_results_by_type else None,
                "includeOnlyRelationships": include_only_relationships,
                "skipRelationships": skip_relationships,
                "graphQueryDepth": graph_query_depth,
                "maxMermaidNodeCount": max_mermaid_node_count,
                **_filters
            }
            validated_body = self._validate_body(body_model.model_validate, body)

        json_body = validated_body.model_dump_json(indent=2, exclude_none=True)

        response = await self._async_make_request("POST", url, json_body)
        resp_json = response.json()
        elements = resp_json.get("element", NO_ELEMENTS_FOUND)
        if type(elements) is str:
            elements = resp_json.get("elementGraph", NO_ELEMENTS_FOUND)
            if type(elements) is str:
                # ISSUE-42 (PY-22): some endpoints reached through this shared
                # helper return a LIST under the plural "elements" key rather
                # than the singular "element"/"elementGraph" checked above --
                # e.g. ProjectManager.get_linked_projects's .../projects
                # endpoint. Confirmed live: that method always returned
                # NO_ELEMENTS_FOUND even when the raw response body genuinely
                # had elements: [...] (verified via a request-spy). Checked
                # last (not first) so callers whose endpoint really does use
                # "element"/"elementGraph" are unaffected -- this fallback is
                # only reached once both of those have already failed.
                elements = resp_json.get("elements", NO_ELEMENTS_FOUND)
                if type(elements) is str:
                    logger.info(NO_ELEMENTS_FOUND)
                    return NO_ELEMENTS_FOUND

        if output_format and output_format.upper() != 'JSON':  # return a simplified markdown representation
            logger.info(f"Found elements, output format: {output_format} and report_spec: {report_spec}")
            return _gen_output(elements=elements, filter_string="GUID", element_type_name=_type, 
                               output_format=output_format, report_spec=report_spec, **kwargs)
        return elements

    @dynamic_catch
    async def _async_get_request_body_request(self, url: str, _type: str, _gen_output: Callable[..., Any],
                                              output_format: str = 'JSON',
                                              report_spec: Optional[str | dict] = None,
                                              body: Optional[dict | GetRequestBody] = None,
                                              max_mermaid_node_count=10, graph_query_depth=5,
                                              **kwargs) -> Any:
        """Handles request; returns elements or formatted output

        Args:
            max_mermaid_node_count ():
            graph_query_depth ():
        """
        report_spec = await self._async_refresh_report_spec(report_spec, kwargs)  # refresh_spec=True (RS-EGERIA-TIER)
        _filters = filter_body_kwargs("get", kwargs)  # check names; map to wire names
        if isinstance(body, GetRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._get_request_adapter.validate_python, body)
        else:
            body = {
                "class": "GetRequestBody",
                "metadataElementTypeName": _type,
                "maxMermaidNodeCount": max_mermaid_node_count,
                "graphQueryDepth": graph_query_depth,
                **_filters
            }
            validated_body = self._validate_body(GetRequestBody.model_validate, body)

        json_body = validated_body.model_dump_json(indent=2, exclude_none=True)

        response = await self._async_make_request("POST", url, json_body)
        elements = self._elements_noting_page_cap(response, None)
        if elements is None:
            elements = response.json().get("element", NO_ELEMENTS_FOUND)

        if type(elements) is str:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format.upper() != 'JSON':  # return a simplified markdown representation
            logger.info(f"Found elements, output format: {output_format} and report_spec: {report_spec}")
            return _gen_output(elements, "Members", _type, output_format, report_spec)
        return elements

    @dynamic_catch
    async def _async_activity_status_search_request(
        self,
        url: str,
        _type: str,
        _gen_output: Callable[..., Any],
        search_string: str = "*",
        activity_status_list: Optional[list[str]] = None,
        starts_with: bool = True,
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
        max_mermaid_node_count: int = 10,
        governance_zone_filter: Optional[list[str]] = None,
        as_of_time: Optional[str] = None,
        effective_time: Optional[str] = None,
        relationship_page_size: int = 0,
        limit_results_by_status: Optional[list[str]] = None,
        sequencing_order: Optional[str] = None,
        sequencing_property: Optional[str] = None,
        output_format: str = "JSON",
        report_spec: Optional[str | dict] = None,
        start_from: int = 0,
        page_size: int | None = 0,
        body: dict | ActivityStatusSearchString | None = None,
        **kwargs
    ) -> Any:
        _filters = filter_body_kwargs("activity_search", kwargs)  # check names; map to wire names
        if isinstance(body, ActivityStatusSearchString):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._activity_status_search_request_adapter.validate_python, body)
        else:
            search_string = None if search_string == "*" else search_string
            if page_size is None:
                page_size = 0
            body = {
                "class": "ActivityStatusSearchString",
                "searchString": search_string,
                "activityStatusList": activity_status_list,
                "starstWith": starts_with,
                "endsWith": ends_with,
                "ignoreCase": ignore_case,
                "anchorDomain": anchor_domain,
                "zoneFilter": governance_zone_filter,
                "metadataElementTypeName": metadata_element_type,
                "metadataElementSubtypeNames": metadata_element_subtypes,
                "skipRelationships": skip_relationships,
                "includeOnlyRelationships": include_only_relationships,
                "relationshipPageSize": relationship_page_size,
                "skipClassifiedElements": skip_classified_elements,
                "includeOnlyClassifiedElements": include_only_classified_elements,
                "graphQueryDepth": graph_query_depth,
                "maxMermaidNodeCount": max_mermaid_node_count,
                "asOfTime": as_of_time,
                "effectiveTime": effective_time,
                "limitResultsByStatus": limit_results_by_status,
                "sequencingOrder": sequencing_order,
                "sequencingProperty": sequencing_property,
                "start_from": start_from,
                "page_size": page_size,
                **_filters
            }
            validated_body = self._validate_body(ActivityStatusSearchString.model_validate, body)

        json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
        response = await self._async_make_request("POST", url, json_body, timeout=90)
        elements = self._elements_noting_page_cap(response, NO_ELEMENTS_FOUND)
        if type(elements) is str:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format.upper() != "JSON":
            return _gen_output(elements=elements, search_string=search_string, element_type_name=_type,
                               output_format=output_format, report_spec=report_spec, **kwargs)
        return elements

    @dynamic_catch
    async def _async_activity_status_filter_request(
        self,
        url: str,
        _type: str,
        _gen_output: Callable[..., Any],
        filter_string: str = "*",
        activity_status_list: Optional[list[str]] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: Optional[str | dict] = None,
        body: Optional[dict | ActivityStatusFilterRequestBody] = None,
        **kwargs
    ) -> Any:
        _filters = filter_body_kwargs("activity_filter", kwargs)  # check names; map to wire names
        if isinstance(body, ActivityStatusFilterRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._activity_status_filter_request_adapter.validate_python, body)
        else:
            filter_string = None if filter_string == "*" else filter_string
            body = {
                "class": "ActivityStatusFilterRequestBody",
                "filter": filter_string,
                "activityStatusList": activity_status_list,
                "start_from": start_from,
                "page_size": page_size,
                **_filters
            }
            validated_body = self._validate_body(ActivityStatusFilterRequestBody.model_validate, body)

        json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
        response = await self._async_make_request("POST", url, json_body)
        elements = self._elements_noting_page_cap(response, NO_ELEMENTS_FOUND)
        if type(elements) is str or len(elements) == 0:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format.upper() != "JSON":
            return _gen_output(elements=elements, filter_string=filter_string, element_type_name=_type,
                               output_format=output_format, report_spec=report_spec, **kwargs)
        return elements

    @dynamic_catch
    async def _async_activity_status_request(
        self,
        url: str,
        _type: str,
        _gen_output: Callable[..., Any],
        activity_status_list: Optional[list[str]] = None,
        start_from: int = 0,
        page_size: int = 0,
        limit_results_by_status: Optional[list[str]] = None,
        sequencing_order: Optional[str] = None,
        sequencing_property: Optional[str] = None,
        output_format: str = "JSON",
        report_spec: Optional[str | dict] = None,
        body: Optional[dict | ActivityStatusRequestBody] = None,
        **kwargs
    ) -> Any:
        _filters = filter_body_kwargs("activity", kwargs)  # check names; map to wire names
        if isinstance(body, ActivityStatusRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._activity_status_request_adapter.validate_python, body)
        else:
            body = {
                "class": "ActivityStatusRequestBody",
                "activityStatusList": activity_status_list,
                "start_from": start_from,
                "page_size": page_size,
                "limitResultsByStatus": limit_results_by_status,
                "sequencingOrder": sequencing_order,
                "sequencingProperty": sequencing_property,
                **_filters
            }
            validated_body = self._validate_body(ActivityStatusRequestBody.model_validate, body)

        json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
        response = await self._async_make_request("POST", url, json_body)
        elements = self._elements_noting_page_cap(response, NO_ELEMENTS_FOUND)
        if type(elements) is str:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format.upper() != "JSON":
            return _gen_output(elements=elements, filter_string="Status", element_type_name=_type,
                               output_format=output_format, report_spec=report_spec, **kwargs)
        return elements

    @dynamic_catch
    async def _async_content_status_search_request(
        self,
        url: str,
        _type: str,
        _gen_output: Callable[..., Any],
        search_string: str = "*",
        content_status_list: Optional[list[str]] = None,
        starts_with: bool = True,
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
        max_mermaid_node_count: int = 10,
        governance_zone_filter: Optional[list[str]] = None,
        as_of_time: Optional[str] = None,
        effective_time: Optional[str] = None,
        relationship_page_size: int = 0,
        limit_results_by_status: Optional[list[str]] = None,
        sequencing_order: Optional[str] = None,
        sequencing_property: Optional[str] = None,
        output_format: str = "JSON",
        report_spec: Optional[str | dict] = None,
        start_from: int = 0,
        page_size: int | None = 0,
        body: dict | ContentStatusSearchString | None = None,
        **kwargs
    ) -> Any:
        _filters = filter_body_kwargs("content_search", kwargs)  # check names; map to wire names
        if isinstance(body, ContentStatusSearchString):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._content_status_search_request_adapter.validate_python, body)
        else:
            search_string = None if search_string == "*" else search_string
            if page_size is None:
                page_size = 0
            body = {
                "class": "ContentStatusSearchString",
                "searchString": search_string,
                "contentStatusList": content_status_list,
                "startsWith": starts_with,
                "endsWith": ends_with,
                "ignoreCase": ignore_case,
                "anchorDomain": anchor_domain,
                "zoneFilter": governance_zone_filter,
                "metadataElementTypeName": metadata_element_type,
                "metadataElementSubtypeNames": metadata_element_subtypes,
                "skipRelationships": skip_relationships,
                "includeOnlyRelationships": include_only_relationships,
                "relationshipPageSize": relationship_page_size,
                "skipClassifiedElements": skip_classified_elements,
                "includeOnlyClassifiedElements": include_only_classified_elements,
                "graphQueryDepth": graph_query_depth,
                "maxMermaidNodeCount": max_mermaid_node_count,
                "asOfTime": as_of_time,
                "effectiveTime": effective_time,
                "limitResultsByStatus": limit_results_by_status,
                "sequencingOrder": sequencing_order,
                "sequencingProperty": sequencing_property,
                "start_from": start_from,
                "page_size": page_size,
                **_filters
            }
            validated_body = self._validate_body(ContentStatusSearchString.model_validate, body)

        json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
        response = await self._async_make_request("POST", url, json_body, timeout=90)
        elements = self._elements_noting_page_cap(response, NO_ELEMENTS_FOUND)
        if type(elements) is str:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format.upper() != "JSON":
            return _gen_output(elements=elements, search_string=search_string, element_type_name=_type,
                               output_format=output_format, report_spec=report_spec, **kwargs)
        return elements

    @dynamic_catch
    async def _async_content_status_filter_request(
        self,
        url: str,
        _type: str,
        _gen_output: Callable[..., Any],
        filter_string: str = "*",
        content_status_list: Optional[list[str]] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: Optional[str | dict] = None,
        body: Optional[dict | ContentStatusFilterRequestBody] = None,
        **kwargs
    ) -> Any:
        _filters = filter_body_kwargs("content_filter", kwargs)  # check names; map to wire names
        if isinstance(body, ContentStatusFilterRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._content_status_filter_request_adapter.validate_python, body)
        else:
            filter_string = None if filter_string == "*" else filter_string
            body = {
                "class": "ContentStatusFilterRequestBody",
                "filter": filter_string,
                "contentStatusList": content_status_list,
                "start_from": start_from,
                "page_size": page_size,
                **_filters
            }
            validated_body = self._validate_body(ContentStatusFilterRequestBody.model_validate, body)

        json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
        response = await self._async_make_request("POST", url, json_body)
        elements = self._elements_noting_page_cap(response, NO_ELEMENTS_FOUND)
        if type(elements) is str or len(elements) == 0:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format.upper() != "JSON":
            return _gen_output(elements=elements, filter_string=filter_string, element_type_name=_type,
                               output_format=output_format, report_spec=report_spec, **kwargs)
        return elements

    @dynamic_catch
    async def _async_deployment_status_search_request(
        self,
        url: str,
        _type: str,
        _gen_output: Callable[..., Any],
        search_string: str = "*",
        deployment_status_list: Optional[list[str]] = None,
        starts_with: bool = True,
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
        max_mermaid_node_count: int = 10,
        governance_zone_filter: Optional[list[str]] = None,
        as_of_time: Optional[str] = None,
        effective_time: Optional[str] = None,
        relationship_page_size: int = 0,
        limit_results_by_status: Optional[list[str]] = None,
        sequencing_order: Optional[str] = None,
        sequencing_property: Optional[str] = None,
        output_format: str = "JSON",
        report_spec: Optional[str | dict] = None,
        start_from: int = 0,
        page_size: int | None = 0,
        body: dict | DeploymentStatusSearchString | None = None,
        **kwargs
    ) -> Any:
        _filters = filter_body_kwargs("deployment_search", kwargs)  # check names; map to wire names
        if isinstance(body, DeploymentStatusSearchString):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._deployment_status_search_request_adapter.validate_python, body)
        else:
            search_string = None if search_string == "*" else search_string
            if page_size is None:
                page_size = 0
            body = {
                "class": "DeploymentStatusSearchString",
                "searchString": search_string,
                "deploymentStatusList": deployment_status_list,
                "startsWith": starts_with,
                "endsWith": ends_with,
                "ignoreCase": ignore_case,
                "anchorDomain": anchor_domain,
                "zoneFilter": governance_zone_filter,
                "metadataElementTypeName": metadata_element_type,
                "metadataElementSubtypeNames": metadata_element_subtypes,
                "skipRelationships": skip_relationships,
                "includeOnlyRelationships": include_only_relationships,
                "relationshipPageSize": relationship_page_size,
                "skipClassifiedElements": skip_classified_elements,
                "includeOnlyClassifiedElements": include_only_classified_elements,
                "graphQueryDepth": graph_query_depth,
                "maxMermaidNodeCount": max_mermaid_node_count,
                "asOfTime": as_of_time,
                "effectiveTime": effective_time,
                "limitResultsByStatus": limit_results_by_status,
                "sequencingOrder": sequencing_order,
                "sequencingProperty": sequencing_property,
                "startFrom": start_from,
                "pageSize": page_size,
                **_filters
            }
            validated_body = self._validate_body(DeploymentStatusSearchString.model_validate, body)

        json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
        response = await self._async_make_request("POST", url, json_body, timeout=90)
        elements = self._elements_noting_page_cap(response, NO_ELEMENTS_FOUND)
        if type(elements) is str:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format.upper() != "JSON":
            return _gen_output(elements=elements, search_string=search_string, element_type_name=_type,
                               output_format=output_format, report_spec=report_spec, **kwargs)
        return elements

    @dynamic_catch
    async def _async_deployment_status_filter_request(
        self,
        url: str,
        _type: str,
        _gen_output: Callable[..., Any],
        filter_string: str = "*",
        deployment_status_list: Optional[list[str]] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: Optional[str | dict] = None,
        body: Optional[dict | DeploymentStatusFilterRequestBody] = None,
        **kwargs
    ) -> Any:
        _filters = filter_body_kwargs("deployment_filter", kwargs)  # check names; map to wire names
        if isinstance(body, DeploymentStatusFilterRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._deployment_status_filter_request_adapter.validate_python, body)
        else:
            filter_string = None if filter_string == "*" else filter_string
            body = {
                "class": "DeploymentStatusFilterRequestBody",
                "filter": filter_string,
                "deploymentStatusList": deployment_status_list,
                "start_from": start_from,
                "page_size": page_size,
                **_filters
            }
            validated_body = self._validate_body(DeploymentStatusFilterRequestBody.model_validate, body)

        json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
        response = await self._async_make_request("POST", url, json_body)
        elements = self._elements_noting_page_cap(response, NO_ELEMENTS_FOUND)
        if type(elements) is str or len(elements) == 0:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format.upper() != "JSON":
            return _gen_output(elements=elements, filter_string=filter_string, element_type_name=_type,
                               output_format=output_format, report_spec=report_spec, **kwargs)
        return elements

    @dynamic_catch
    async def _async_get_results_body_request(self, url: str, _type: str, _gen_output: Callable[..., Any],
                                              graph_query_depth: int = 3,
                                              start_from: int = 0, page_size: int = 0, output_format: str = 'JSON',
                                              report_spec: Optional[str | dict] = None,
                                              body: Optional[dict | ResultsRequestBody] = None,
                                              filter_results_by_type: bool = True,
                                              **kwargs) -> Any:
        """Handles request; returns elements or formatted output

        Note on `_type` vs `filter_results_by_type`: `_type` is reused by callers for
        two different purposes - as the actual results filter (e.g. "only Comment
        elements") AND, in some callers, purely as an output-rendering hint (e.g.
        `_generate_collection_output` needing to know the calling context is
        "Collection", even though the *members returned* aren't guaranteed to be
        Collections themselves - see `_async_get_collection_members`). Set
        `filter_results_by_type=False` when `_type` is only a rendering hint, so the
        default request body doesn't wrongly filter results by it.
        """
        report_spec = await self._async_refresh_report_spec(report_spec, kwargs)  # refresh_spec=True (RS-EGERIA-TIER)
        _filters = filter_body_kwargs("list", kwargs)  # check names; map to wire names
        if isinstance(body, ResultsRequestBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._results_request_adapter.validate_python,
                                                 _with_paging(body, start_from, page_size))
        else:
            body = {
                "class": "ResultsRequestBody",
                "graphQueryDepth": graph_query_depth,
                "start_from": start_from,
                "page_size": page_size,
                **_filters
            }
            if filter_results_by_type:
                body.setdefault("metadataElementTypeName", _type)
            validated_body = self._validate_body(ResultsRequestBody.model_validate, body)

        json_body = validated_body.model_dump_json(indent=2, exclude_none=True)

        response = await self._async_make_request("POST", url, json_body)
        elements = self._elements_noting_page_cap(response, None)
        if elements is None:
            elements = response.json().get("element", NO_ELEMENTS_FOUND)

        if type(elements) is str:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format.upper() != 'JSON':  # return a simplified markdown representation
            logger.info(f"Found elements, output format: {output_format} and report_spec: {report_spec}")
            return _gen_output(elements=elements, filter_string="Members", element_type_name=_type,
                               output_format=output_format, report_spec=report_spec, **kwargs)
        return elements

    @dynamic_catch
    async def _async_get_level_identifier_query_body_request(self, url: str, _gen_output: Callable[..., Any],
                                                             output_format: str = 'JSON',
                                                             report_spec: Optional[str | dict] = None,
                                                             body: Optional[dict | ResultsRequestBody] = None,
                                                             **kwargs) -> Any:
        if isinstance(body, LevelIdentifierQueryBody):
            validated_body = body
        elif isinstance(body, dict):
            validated_body = self._validate_body(self._level_identifier_query_body.validate_python, body)
        else:
            return None

        json_body = validated_body.model_dump_json(indent=2, exclude_none=True)

        response = await self._async_make_request("POST", url, json_body)
        elements = self._elements_noting_page_cap(response, None)
        if elements is None:
            elements = response.json().get("element", NO_ELEMENTS_FOUND)

        if type(elements) is str:
            logger.info(NO_ELEMENTS_FOUND)
            return NO_ELEMENTS_FOUND

        if output_format.upper() != 'JSON':  # return a simplified markdown representation
            logger.info(f"Found elements, output format: {output_format} and report_spec: {report_spec}")
            return _gen_output(elements=elements, query_string="", entity_type="Referenceable",
                               output_format=output_format, report_spec=report_spec, **kwargs)
        return elements

    @dynamic_catch
    async def _async_create_attachment_body_request(self, url: str, prop: Optional[list[str]] = None,
                                                    body: Optional[dict | NewAttachmentRequestBody] = None) -> str:
        validated_body = self.validate_new_attachment_request(body, prop)
        json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
        logger.info(json_body)
        response = await self._async_make_request("POST", url, json_body)
        logger.info(response.json())
        return response.json().get("guid")

    @dynamic_catch
    async def _async_create_element_body_request(self, url: str, prop: Optional[list[str]] = None,
                                                 body: Optional[dict | NewElementRequestBody] = None) -> str:
        validated_body = self.validate_new_element_request(body, prop)
        json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
        logger.info(json_body)
        response = await self._async_make_request("POST", url, json_body, is_json=True)
        logger.info(response.json())
        return response.json().get("guid")

    @dynamic_catch
    async def _async_add_external_id_body_request(self, url: str, prop: Optional[list[str]] = None,
                                                  body: Optional[dict | NewExternalIdRequestBody] = None) -> str:
        validated_body = self.validate_add_external_id_request(body, prop)
        json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
        logger.info(json_body)
        response = await self._async_make_request("POST", url, json_body, is_json=True)
        resp_json = response.json()
        logger.info(resp_json)
        guid = resp_json.get("guid")
        if guid is None:
             logger.error(f"No GUID in response: {resp_json}")
        return guid

    @dynamic_catch
    async def _async_create_element_from_template(self, url: str, body: Optional[dict | TemplateRequestBody] = None) -> str:
        validated_body = self.validate_new_element_from_template_request(body)
        json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
        logger.info(json_body)
        response = await self._async_make_request("POST", url, json_body, is_json=True)
        logger.info(response.json())
        return response.json().get("guid")

    @dynamic_catch
    async def _async_update_element_body_request(self, url: str, prop: Optional[list[str]] = None,
                                                 body: Optional[dict | UpdateElementRequestBody | UpdateClassificationRequestBody] = None) -> None:
        if isinstance(body,dict):
            json_body = body_slimmer(body)
        else:
            validated_body = self.validate_update_element_request(body, prop)
            json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
        logger.info(json_body)
        response = await self._async_make_request("POST", url, json_body, is_json=True)
        logger.info(response.json())

    # @dynamic_catch
    # async def _async_update_status_request(self, url: str, status: Optional[str] = None,
    #                                        body: Optional[dict | UpdateStatusRequestBody] = None) -> None:
    #     validated_body = self.validate_update_status_request(status, body)
    #     json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
    #     logger.info(json_body)
    #     response = await self._async_make_request("POST", url, json_body)
    #     logger.info(response.json())

    @dynamic_catch
    async def _async_new_relationship_request(self, url: str, prop: Optional[list[str]] = None,
                                              body: Optional[dict | NewRelationshipRequestBody] = None) -> Optional[str]:
        """Create a new relationship. Async version.

        Returns
        -------
        str | None
            The GUID of the newly created relationship, if the server returned one
            (confirmed live: Egeria's relationship-create endpoints return
            {"class": "GUIDResponse", "guid": "..."}). Previously discarded entirely
            here -- every _async_link_X wrapper built on this shared helper was
            silently unable to report the new relationship's own identity, which
            matters most for MULTI_LINK relationship types (see
            ValidMetadataManager.get_all_relationship_defs()'s relationshipCategory
            field) where a caller needs that GUID to target this specific instance
            later via Update/Detach, since there can be more than one relationship
            of the same type between the same pair of elements. Existing callers
            that ignore the return value are unaffected -- this is purely additive.
            None if the server response had no "guid" key (e.g. some relationship-
            create endpoints may not return one) or no body was ultimately sent.
        """
        validated_body = self.validate_new_relationship_request(body, prop)
        if validated_body:
            json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
            logger.info(json_body)
            response = await self._async_make_request("POST", url, json_body)
            return response.json().get("guid")
        else:
            if prop:
                prop_class = prop[0] if isinstance(prop, list) else prop
                body = {
                    "class": "NewRelationshipRequestBody",
                    "properties": {
                        "class": prop_class
                    }
                }
                response = await self._async_make_request("POST", url, body)
                return response.json().get("guid")
            else:
                response = await self._async_make_request("POST", url)
                return response.json().get("guid")

    @dynamic_catch
    async def _async_new_classification_request(self, url: str, prop: Optional[list[str]] = None,
                                                body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        validated_body = self.validate_new_classification_request(body, prop)
        if validated_body:
            json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
            logger.info(json_body)
            await self._async_make_request("POST", url, json_body)
        else:
            await self._async_make_request("POST", url)

    @dynamic_catch
    async def _async_delete_element_request(self, url: str, body: Optional[dict | DeleteElementRequestBody] = None,
                                            cascade_delete: bool = False) -> None:
        validated_body = self.validate_delete_element_request(body, cascade_delete)
        if validated_body:
            json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
            logger.info(json_body)
            await self._async_make_request("POST", url, json_body)
        else:
            await self._async_make_request("POST", url)

    @dynamic_catch
    async def _async_delete_relationship_request(self, url: str, body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                                 cascade_delete: bool = False) -> None:
        if body:
            validated_body = self.validate_delete_relationship_request(body, cascade_delete)
            if validated_body:
                json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
                logger.info(json_body)
                await self._async_make_request("POST", url, json_body)
        else:
            await self._async_make_request("POST", url)

    @dynamic_catch
    async def _async_delete_classification_request(self, url: str, body: Optional[dict | DeleteClassificationRequestBody] = None,
                                                   cascade_delete: bool = False) -> None:
        validated_body = self.validate_delete_classification_request(body, cascade_delete)
        if validated_body:
            json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
            logger.info(json_body)
            await self._async_make_request("POST", url, json_body)
        else:
            await self._async_make_request("POST", url)

    @dynamic_catch
    async def _async_update_relationship_request(self, url: str, prop: Optional[list[str]] = None,
                                                 body: Optional[dict | UpdateRelationshipRequestBody] = None) -> None:
        validated_body = self.validate_update_relationship_request(body, prop)
        if validated_body:
            json_body = validated_body.model_dump_json(indent=2, exclude_none=True)
            logger.info(json_body)
            await self._async_make_request("POST", url, json_body)
        else:
            await self._async_make_request("POST", url)

    # @dynamic_catch
    # async def _async_update_element_status(self, guid: str, status: Optional[str] = None,
    #                                        body: Optional[dict | UpdateStatusRequestBody] = None) -> None:
    #     """ Update the status of an element. Async version.
    #
    #        Parameters
    #        ----------
    #        guid: str
    #            The guid of the element to update.
    #        status: str, optional
    #            The new lifecycle status for the element. Ignored, if the body is provided.
    #        body: dict | UpdateStatusRequestBody, optional
    #            A structure representing the details of the element status to update. If supplied, these details
    #            supersede the status parameter provided.
    #
    #        Returns
    #        -------
    #        Nothing
    #
    #        Raises
    #        ------
    #        PyegeriaException
    #        ValidationError
    #
    #        Notes
    #        -----
    #        JSON Structure looks like:
    #         {
    #          "class": "UpdateStatusRequestBody",
    #          "newStatus": "APPROVED",
    #          "externalSourceGUID": "add guid here",
    #          "externalSourceName": "add qualified name here",
    #          "effectiveTime": "{{$isoTimestamp}}",
    #          "forLineage": false,
    #          "forDuplicateProcessing": false
    #        }
    #        """
    #
    #     url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/"
    #            f"{self.url_marker}/metadata-elements/{guid}/update-status")
    #     await self._async_update_status_request(url, status, body)
    #
    # @dynamic_catch
    # def update_element_status(self, guid: str, status: Optional[str] = None,
    #                           body: Optional[dict | UpdateStatusRequestBody] = None) -> None:
    #     """ Update the status of an element. Async version.
    #
    #        Parameters
    #        ----------
    #        guid: str
    #            The guid of the element to update.
    #        status: str, optional
    #            The new lifecycle status for the element. Ignored, if the body is provided.
    #        body: dict | UpdateStatusRequestBody, optional
    #            A structure representing the details of the element status to update. If supplied, these details
    #            supersede the status parameter provided.
    #
    #        Returns
    #        -------
    #        Nothing
    #
    #        Raises
    #        ------
    #        PyegeriaException
    #        ValidationError
    #
    #        Notes
    #        -----
    #        JSON Structure looks like:
    #         {
    #          "class": "UpdateStatusRequestBody",
    #          "newStatus": "APPROVED",
    #          "externalSourceGUID": "add guid here",
    #          "externalSourceName": "add qualified name here",
    #          "effectiveTime": "{{$isoTimestamp}}",
    #          "forLineage": false,
    #          "forDuplicateProcessing": false
    #        }
    #        """
    #     loop = asyncio.get_event_loop()
    #     loop.run_until_complete(self._async_update_element_status(guid, status, body))

    @dynamic_catch
    async def _async_update_element_effectivity(self, guid: str, effectivity_time: Optional[str] = None,
                                                body: dict = None) -> None:
        """ Update the status of an element. Async version.

           Parameters
           ----------
           guid: str
               The guid of the element to update.
           effectivity_time: str, optional
               The new effectivity time for the element.
           body: dict, optional
               A structure representing the details of the effectivity time to update. If supplied, these details
                supersede the effectivity time parameter provided.

           Returns
           -------
           Nothing

           Raises
           ------
           PyegeriaException
           ValidationError

           Notes
           -----
           JSON Structure looks like:
            {
              "class" : "UpdateEffectivityDatesRequestBody",
              "externalSourceGUID" :  "",
              "externalSourceName" : "",
              "effectiveFrom" : "{{$isoTimestamp}}",
              "effectiveTo": "{{$isoTimestamp}}",
              "forLineage" : false,
              "forDuplicateProcessing" : false,
              "effectiveTime" : "{{$isoTimestamp}}"
            }
           """

        url = f"{self.command_root}metadata-expert/metadata-elements/{guid}/update-effectivity"
        if body is None:
            body = {
                "class": "UpdateEffectivityDatesRequestBody",
                "effectiveTime": effectivity_time
            }
        logger.info(body)
        await self._async_make_request("POST", url, body)

    @dynamic_catch
    def update_element_effectivity(self, guid: str, status: Optional[str] = None,
                                   body: dict = None) -> None:
        """ Update the status of an element. Async version.

           Parameters
           ----------
           guid: str
               The guid of the element to update.
           effectivity_time: str, optional
               The new effectivity time for the element.
           body: dict, optional
               A structure representing the details of the effectivity time to update. If supplied, these details
                supersede the effectivity time parameter provided.

           Returns
           -------
           Nothing

           Raises
           ------
           PyegeriaException
           ValidationError

           Notes
           -----
           JSON Structure looks like:
            {
              "class" : "UpdateEffectivityDatesRequestBody",
              "externalSourceGUID" :  "",
              "externalSourceName" : "",
              "effectiveFrom" : "{{$isoTimestamp}}",
              "effectiveTo": "{{$isoTimestamp}}",
              "forLineage" : false,
              "forDuplicateProcessing" : false,
              "effectiveTime" : "{{$isoTimestamp}}"
            }
           """
        run_sync(self._async_update_element_status(guid, status, body))


    @dynamic_catch
    async def _async_create_asset(self, asset_type:list[str] = None, body: dict | NewElementRequestBody | None = None) -> str:
        """Create an asset. Async version.

        Parameters
        ----------
        asset_type: [str], optional
            The type of asset to create. If not provided, a generic asset type will be used.
        body: dict | NewElementRequestBody, optional
            A dict or NewElementRequestBody representing the details of the asset to create.

        Returns
        -------
        str - the guid of the created asset

        Raises
        ------
        PyegeriaException
            One of the pyegeria exceptions will be raised if there are issues in communications, message format, or
            Egeria errors.
        ValidationError
            Pydantic validation errors are raised if the body does not conform to the NewElementRequestBody.

        Notes
        -----
        See: https://egeria-project.org/concepts/asset
        """
        if asset_type is None:
            asset_type = ["AssetProperties"]
        url = f"{self.command_root}asset-maker/assets"
        return await self._async_create_element_body_request(url, asset_type, body)

    @dynamic_catch
    def create_asset(self, asset_type: Optional[list[str]] = None, body: dict | NewElementRequestBody | None = None) -> str:
        """Create an asset.

        Parameters
        ----------
        asset_type: [str], optional
            The type of asset to create. If not provided, a generic asset type will be used.
        body: dict | NewElementRequestBody, optional
            A dict or NewElementRequestBody representing the details of the asset to create.

        Returns
        -------
        str - the guid of the created asset

        Raises
        ------
        PyegeriaException
            One of the pyegeria exceptions will be raised if there are issues in communications, message format, or
            Egeria errors.
        ValidationError
            Pydantic validation errors are raised if the body does not conform to the NewElementRequestBody.

        Notes
        -----
        See: https://egeria-project.org/concepts/asset
        """
        return run_sync(self._async_create_asset(asset_type, body))

    @dynamic_catch
    async def _async_create_asset_from_template(
        self, body: dict | TemplateRequestBody | None = None
    ) -> str:
        """Create a new metadata element to represent an asset using an existing metadata element as a template.
        The template defines additional classifications and relationships that should be added to the new element.
        Async version.

        Parameters
        ----------
        body: dict | TemplateRequestBody
            A dict or TemplateRequestBody representing the template details.

        Returns
        -------
        str - the guid of the created asset

        Raises
        ------
        PyegeriaException
            One of the pyegeria exceptions will be raised if there are issues in communications, message format, or
            Egeria errors.
        ValidationError
            Pydantic validation errors are raised if the body does not conform to the TemplateRequestBody.
        """
        url = f"{self.command_root}asset-maker/assets/from-template"
        return await self._async_create_element_from_template(url, body)

    @dynamic_catch
    def create_asset_from_template(self, body: dict | TemplateRequestBody | None = None) -> str:
        """Create a new metadata element to represent an asset using an existing metadata element as a template.
        The template defines additional classifications and relationships that should be added to the new element.

        Parameters
        ----------
        body: dict | TemplateRequestBody
            A dict or TemplateRequestBody representing the template details.

        Returns
        -------
        str - the guid of the created asset

        Raises
        ------
        PyegeriaException
            One of the pyegeria exceptions will be raised if there are issues in communications, message format, or
            Egeria errors.
        ValidationError
            Pydantic validation errors are raised if the body does not conform to the TemplateRequestBody.
        """
        return run_sync(self._async_create_asset_from_template(body))

    @dynamic_catch
    async def _async_update_asset(
        self, asset_guid: str, body: dict | UpdateElementRequestBody | None = None
    ) -> None:
        """Update the properties of an asset. Async version.

        Parameters
        ----------
        asset_guid: str
            Unique identifier of the asset to update.
        body: dict | UpdateElementRequestBody
            A dict or UpdateElementRequestBody with the properties to update.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
            One of the pyegeria exceptions will be raised if there are issues in communications, message format, or
            Egeria errors.
        ValidationError
            Pydantic validation errors are raised if the body does not conform to the UpdateElementRequestBody.
        """
        url = f"{self.command_root}asset-maker/assets/{asset_guid}/update"
        await self._async_update_element_body_request(url, ["AssetProperties"], body)

    @dynamic_catch
    def update_asset(
        self, asset_guid: str, body: dict | UpdateElementRequestBody | None = None
    ) -> None:
        """Update the properties of an asset.

        Parameters
        ----------
        asset_guid: str
            Unique identifier of the asset to update.
        body: dict | UpdateElementRequestBody
            A dict or UpdateElementRequestBody with the properties to update.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
            One of the pyegeria exceptions will be raised if there are issues in communications, message format, or
            Egeria errors.
        ValidationError
            Pydantic validation errors are raised if the body does not conform to the UpdateElementRequestBody.
        """
        run_sync(self._async_update_asset(asset_guid, body))

    @dynamic_catch
    async def _async_delete_asset(
        self, asset_guid: str, body: dict | DeleteElementRequestBody | None = None
    ) -> None:
        """Delete an asset. Async version.

        Parameters
        ----------
        asset_guid: str
            Unique identifier of the asset to delete.
        body: dict | DeleteElementRequestBody, optional
            Additional parameters for the delete operation.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
            One of the pyegeria exceptions will be raised if there are issues in communications, message format, or
            Egeria errors.
        """
        url = f"{self.command_root}asset-maker/assets/{asset_guid}/delete"
        await self._async_delete_element_request(url, body)

    @dynamic_catch
    def delete_asset(
        self, asset_guid: str, body: dict | DeleteElementRequestBody | None = None
    ) -> None:
        """Delete an asset.

        Parameters
        ----------
        asset_guid: str
            Unique identifier of the asset to delete.
        body: dict | DeleteElementRequestBody, optional
            Additional parameters for the delete operation.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaException
            One of the pyegeria exceptions will be raised if there are issues in communications, message format, or
            Egeria errors.
        """
        run_sync(self._async_delete_asset(asset_guid, body))

    @dynamic_catch
    async def _async_find_assets(
            self,
            search_string: str = "*",
            body: dict | SearchStringRequestBody | None = None,
            starts_with: bool = True,
            ends_with: bool = False,
            ignore_case: bool = True,
            start_from: int = 0,
            page_size: int = 0,
            output_format: str = "JSON",
            report_spec: dict | str | None = None,
            **kwargs
    ) -> list | dict | str:
        """
        Retrieve the list of asset metadata elements that contain the search string. Async version.

        The search string is located in the request body and is interpreted as a plain string. The request parameters
        startsWith, endsWith and ignoreCase can be used to allow a fuzzy search. The request body also supports the
        specification of an effective time to restrict the search to elements that are/were effective at a particular time.

        Parameters
        ----------
        search_string : str, default "*"
            String to search for in asset properties.
        body : dict | SearchStringRequestBody, optional
            Details of the request. If provided, overrides other parameters.
        starts_with : bool, default False
            Whether to match only at the start of the string.
        ends_with : bool, default False
            Whether to match only at the end of the string.
        ignore_case : bool, default True
            Whether to ignore case in matching.
        start_from : int, default 0
            Index of the first result to return.
        page_size : int, default 0
            Maximum number of results to return (0 for server default).
        output_format : str, default "DICT"
            Format of the output.
        report_spec : dict | str, optional
            Specification for report formatting.
        **kwargs : dict, optional
            Additional parameters supported by the underlying find request:
            
            - anchor_domain : str - Domain to anchor the search
            - metadata_element_type : str - Specific metadata element type (e.g., "Asset")
            - metadata_element_subtypes : list[str] - List of metadata element subtypes
            - skip_relationships : list[str] - Relationship types to skip in graph traversal
            - include_only_relationships : list[str] - Only include these relationship types
            - skip_classified_elements : list[str] - Skip elements with these classifications
            - include_only_classified_elements : list[str] - Only include elements with these classifications
            - graph_query_depth : int - Depth of graph traversal (default 3)
            - governance_zone_filter : list[str] - Filter by governance zones
            - as_of_time : str - Historical query time (ISO 8601 format)
            - effective_time : str - Effective time for the query (ISO 8601 format)
            - relationship_page_size : int - Page size for relationships
            - limit_results_by_status : list[str] - Element status: ACTIVE (default) and/or DELETED
            - sequencing_order : str - Order of results (e.g., "PROPERTY_ASCENDING")
            - sequencing_property : str - Property to sequence by
            - property_names : list[str] - Specific properties to search

        Returns
        -------
        list | dict | str
            List of matching assets in the specified format.

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        The **kwargs parameter allows advanced users to access all parameters supported by the
        underlying _async_find_request helper method. Common parameters are explicitly listed
        in the signature for discoverability, while advanced parameters can be passed via kwargs.
        
        This method is particularly useful for finding assets across the metadata repository.
        The graph_query_depth parameter controls how deep the relationship traversal goes,
        which can significantly impact performance and the amount of data returned.

        Examples
        --------
        Basic usage:
            >>> assets = await client._async_find_assets("customer", starts_with=True)
        
        Advanced usage with filtering:
            >>> assets = await client._async_find_assets(
            ...     "customer",
            ...     starts_with=True,
            ...     metadata_element_type="DataSet",
            ...     governance_zone_filter=["production"],
            ...     limit_results_by_status=["ACTIVE"],
            ...     graph_query_depth=2
            ... )
        
        Using effective time:
            >>> assets = await client._async_find_assets(
            ...     "customer",
            ...     effective_time="2024-01-01T00:00:00Z",
            ...     governance_zone_filter=["production"]
            ... )
        """
        url = f"{self.command_root}asset-maker/assets/by-search-string"

        # Build params dict with explicit parameters
        params = {
            'search_string': search_string,
            'starts_with': starts_with,
            'ends_with': ends_with,
            'ignore_case': ignore_case,
            'start_from': start_from,
            'page_size': page_size,
            'output_format': output_format,
            'report_spec': report_spec,
            'body': body
        }
        # Merge with any additional kwargs, removing None values
        params.update(kwargs)
        params = {k: v for k, v in params.items() if v is not None}
        
        return await self._async_find_request(url, _type="Asset", _gen_output=_generate_default_output, **params)

    @dynamic_catch
    def find_assets(self, search_string: str = "*", starts_with: bool = True, ends_with: bool = False,
                    ignore_case: bool = True, anchor_domain: Optional[str] = None, metadata_element_type: Optional[str] = None,
                    metadata_element_subtypes: Optional[list[str]] = None, skip_relationships: Optional[list[str]] = None,
                    include_only_relationships: Optional[list[str]] = None, skip_classified_elements: Optional[list[str]] = None,
                    include_only_classified_elements: Optional[list[str]] = None, graph_query_depth: int = 3,
                    governance_zone_filter: Optional[list[str]] = None, as_of_time: Optional[str] = None, effective_time: Optional[str] = None,
                    relationship_page_size: int = 0, limit_results_by_status: Optional[list[str]] = None,
                    sequencing_order: Optional[str] = None, sequencing_property: Optional[str] = None, output_format: str = "JSON",
                    report_spec: dict | str | None = None, start_from: int = 0, page_size: int = 0,
                    body: dict | SearchStringRequestBody | None = None, **kwargs) -> list | dict | str:
        """Retrieve the list of asset metadata elements that contain the search string.

        Parameters
        ----------
        search_string: str, optional
            String to search for in asset properties. Default is "*".
        starts_with: bool, optional
            Whether to match only at the start. Default is True.
        ends_with: bool, optional
            Whether to match only at the end. Default is False.
        ignore_case: bool, optional
            Whether to ignore case in matching. Default is True.
        start_from: int, optional
            Index of the first result to return. Default is 0.
        page_size: int, optional
            Maximum number of results to return. Default is 0 (server default).
        output_format: str, optional
            Format of the output. Default is "JSON".
        report_spec: dict | str, optional
            Specification for report formatting.
        body: dict | SearchStringRequestBody, optional
            Additional search parameters.

        Returns
        -------
        list | dict | str
            List of matching assets in the specified format.

        Raises
        ------
        PyegeriaException
            One of the pyegeria exceptions will be raised if there are issues in communications, message format, or
            Egeria errors.

        """
        return run_sync(
            self._async_find_assets(search_string=search_string, starts_with=starts_with, ends_with=ends_with,
                                    ignore_case=ignore_case, anchor_domain=anchor_domain,
                                    metadata_element_type=metadata_element_type,
                                    metadata_element_subtypes=metadata_element_subtypes,
                                    skip_relationships=skip_relationships,
                                    include_only_relationships=include_only_relationships,
                                    skip_classified_elements=skip_classified_elements,
                                    include_only_classified_elements=include_only_classified_elements,
                                    graph_query_depth=graph_query_depth, governance_zone_filter=governance_zone_filter,
                                    as_of_time=as_of_time, effective_time=effective_time,
                                    relationship_page_size=relationship_page_size,
                                    limit_results_by_status=limit_results_by_status, sequencing_order=sequencing_order,
                                    sequencing_property=sequencing_property, output_format=output_format,
                                    report_spec=report_spec, start_from=start_from, page_size=page_size, body=body, **kwargs)
        )


    def _extract_referenceable_properties(self, element: dict, columns_struct: dict) -> dict:
        """Populate default Referenceable columns for output using common population pipeline."""
        return populate_common_columns(element, columns_struct)

    @dynamic_catch
    def _generate_referenceable_output(self, elements: dict | list[dict], search_string: Optional[str] = None,
                                       element_type_name: Optional[str] = None,
                                       output_format: str = "JSON",
                                       report_spec: dict | str = None,
                                       **kwargs) -> str | list[dict]:
        """Generate formatted output for generic Referenceable elements.

        If output_format is 'JSON', returns elements unchanged. Otherwise, resolves an
        output format set and delegates to generate_output with a standard extractor.
        """
        return self._generate_formatted_output(
            elements=elements,
            query_string=search_string,
            entity_type=element_type_name or "Referenceable",
            output_format=output_format,
            extract_properties_func=self._extract_referenceable_properties,
            report_spec=report_spec,
            **kwargs
        )

    def _extract_element_properties_for_keyword(self, element: dict, columns_struct: dict) -> dict:
        keyword_elements = None
        keyword_elements = element["keywordElements"]
        out_body = {}
        keyword = element["properties"].get('keyword', '')
        for el in keyword_elements:
            element = el.get("relatedElement", {})
            element_guid = element['elementHeader']['guid']
            element_type = element['elementHeader']['type']['typeName']
            element_display_name = element['properties'].get('displayName',"")
            element_description = element['properties'].get('description',"")
            element_category = element['properties'].get('category',"")
            out_body = {
                "element_display_name": element_display_name,
                "element_description": element_description,
                "element_category": element_category,
                "element_type": element_type,
                "element_guid": element_guid,
                "keyword": keyword
            }
        return out_body

    def _extract_element_properties_for_notes(self, element: dict, columns_struct: dict):
        note_log_qualified_name = None
        note_log_guid = None
        note_log_display_name = None
        note_log_description = None

        note_log_el = element.get("presentInNoteLogs",{})[0].get("relatedElement",None)
        if note_log_el:
            note_log_guid = note_log_el['elementHeader']['guid']
            note_log_display_name = note_log_el['properties'].get('displayName',"")
            note_log_qualified_name = note_log_el['properties']['qualifiedName']
            note_log_description = note_log_el['properties'].get('description',"")

        return {
            "note_log_name": note_log_display_name,
            "note_log_description": note_log_description,
            "note_log_qualified_name": note_log_qualified_name,
            "note_log_guid": note_log_guid,
        }

    def _extract_element_properties_for_note_logs(self, element: dict, columns_struct: dict):
        note_log_qualified_name = None
        note_log_guid = None
        note_log_display_name = None
        note_log_description = None

        note_log_el = element.get("presentInNoteLogs",{})[0].get("relatedElement",None)
        if note_log_el:
            note_log_guid = note_log_el['elementHeader']['guid']
            note_log_display_name = note_log_el['properties'].get('displayName',"")
            note_log_qualified_name = note_log_el['properties']['qualifiedName']
            note_log_description = note_log_el['properties'].get('description',"")

        return {
            "note_log_name": note_log_display_name,
            "note_log_description": note_log_description,
            "note_log_qualified_name": note_log_qualified_name,
            "note_log_guid": note_log_guid,
        }
