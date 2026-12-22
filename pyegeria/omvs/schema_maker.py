"""
PDX-License-Identifier: Apache-2.0
Copyright Contributors to the ODPi Egeria project.

This module contains the Schema Maker View Service client.
"""

from pyegeria.core._route_all import routes_all_to
from pyegeria.core._no_password import NO_PASSWORD, carried_password, password_as_given, resolve_password
import asyncio
import re
from typing import Annotated, Literal, Optional

from pydantic import Field
from pyegeria.models.models import renamed_field

from loguru import logger

from typing import Unpack
from pyegeria.core.request_filters import GetFilters, ListFilters, SearchFilters
from pyegeria.core._server_client import ServerClient
from pyegeria.models import (
    NewElementRequestBody,
    DeleteElementRequestBody,
    UpdateElementRequestBody,
    TemplateRequestBody,
    FilterRequestBody,
    SearchStringRequestBody,
    GetRequestBody,
    ReferenceableProperties,
    NewRelationshipRequestBody,
    DeleteRelationshipRequestBody,
    NewClassificationRequestBody,
    DeleteClassificationRequestBody,
)
from pyegeria.view.output_formatter import (
    populate_common_columns,
    overlay_additional_values,
)
from pyegeria.core.utils import dynamic_catch
from pyegeria.core.async_runner import run_sync
from pyegeria.core import egeria_6_4_names as e64
from pyegeria.core.egeria_6_4_bodies import checked_body, e64_url, refuse  # the shared Egeria 6.4 body check
from pyegeria.core import directory_layout as dl
from pyegeria.core import egeria_layout_names as layout
from pyegeria.core._exceptions import PyegeriaNotFoundException
from pyegeria.core.egeria_layout_gate import async_refuse_template_layout, async_require_layout_types
from pyegeria.core.directory_layout import check_name_pattern, check_position, check_segment_type
from pyegeria.core.utils import is_guid_reference

_UUID_TAIL = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def _plain_guid(guid: str) -> str:
    """A GUID without Egeria's type-name prefix ("PathSegmentAttribute-<uuid>" and "<uuid>" are one element)."""
    found = _UUID_TAIL.search(guid.strip())
    return found.group(0).lower() if found else guid.strip()


class SchemaTypeProperties(ReferenceableProperties):
    class_: Annotated[Literal["SchemaTypeProperties"], Field(alias="class")]
    usage: Optional[str] = None
    encoding_standard: Optional[str] = None
    namespace_path: Optional[str] = renamed_field("namespace_path", "namespace")


class SchemaAttributeProperties(ReferenceableProperties):
    class_: Annotated[Literal["SchemaAttributeProperties"], Field(alias="class")]
    allows_duplicate_values: Optional[bool] = None
    ordered_values: Optional[bool] = renamed_field("ordered_values", "is_ordered_values")
    default_value_override: Optional[str] = None


class DisplayDataContainerProperties(SchemaAttributeProperties):
    """A DisplayDataContainer: one formatter of a report spec, or a sheet (or nested sheet) of a dashboard.
    renderer, placementKind, span, presentationStyle and markdownContent are new in Egeria 6.3. Their allowed
    values are Egeria valid metadata values keyed by property name. Create with create_schema_attribute."""
    class_: Annotated[Literal["DisplayDataContainerProperties"], Field(alias="class")]
    renderer: Optional[str] = None
    placement_kind: Optional[str] = None
    span: Optional[str] = None
    presentation_style: Optional[str] = None
    markdown_content: Optional[str] = None


class DisplayDataFieldProperties(SchemaAttributeProperties):
    """A DisplayDataField: one column of a formatter, or a leaf placement on a dashboard sheet.
    inputField marks a form input. placementKind, span, presentationStyle and markdownContent are new in
    Egeria 6.3. Create with create_schema_attribute."""
    class_: Annotated[Literal["DisplayDataFieldProperties"], Field(alias="class")]
    input_field: Optional[bool] = None
    placement_kind: Optional[str] = None
    span: Optional[str] = None
    presentation_style: Optional[str] = None
    markdown_content: Optional[str] = None


class SchemaMaker(ServerClient):
    """
    Client for the Schema Maker View Service.

    The Schema Maker View Service provides methods to manage schema types and schema attributes.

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
        timeout: int = None):
        super().__init__(view_server, platform_url, user_id, user_pwd, token, timeout=timeout)
        self.view_server = view_server
        self.platform_url = platform_url
        self.user_id = user_id
        self.user_pwd = password_as_given(user_pwd)
        self.url_marker = "schema-maker"

    def _extract_schema_properties(self, element: dict, columns_struct: dict) -> dict:
        col_data = populate_common_columns(element, columns_struct)
        props = element.get("properties", {})
        overlay_additional_values(col_data, props)
        return col_data

    def _generate_schema_output(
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
            element_type_name=element_type_name or "SchemaType",
            output_format=output_format,
            report_spec=report_spec,
            extract_properties_func=self._extract_schema_properties,
            **kwargs,
        )

    # Schema Types

    @dynamic_catch
    async def _async_create_schema_type(self, body: dict | NewElementRequestBody) -> str:
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/schema-types"
        return await self._async_create_element_body_request(url, "SchemaTypeProperties", body)

    def create_schema_type(self, body: dict | NewElementRequestBody) -> str:
        return run_sync(self._async_create_schema_type(body))

    @dynamic_catch
    async def _async_update_schema_type(
        self, schema_type_guid: str, body: dict | UpdateElementRequestBody
    ) -> None:
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/schema-types/{schema_type_guid}/update"
        await self._async_update_element_body_request(url, body=body)

    def update_schema_type(self, schema_type_guid: str, body: dict | UpdateElementRequestBody) -> None:
        run_sync(self._async_update_schema_type(schema_type_guid, body))

    @dynamic_catch
    async def _async_delete_schema_type(
        self, schema_type_guid: str, body: Optional[dict | DeleteElementRequestBody] = None,
        cascade_delete: bool = False
    ) -> None:
        # Confirmed live 2026-09-11: the deployed server's schema-maker delete
        # endpoints reject "MetadataSourceRequestBody" -- Jackson's
        # InvalidTypeIdException reports the only known subtypes as
        # DeleteClassificationRequestBody/DeleteElementRequestBody/
        # DeleteRelationshipRequestBody. The ground-truth
        # Egeria-api-schema-maker.http file documents MetadataSourceRequestBody,
        # which is out of date against this server; using DeleteElementRequestBody
        # (matching every other _async_delete_* in this codebase) instead.
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/schema-types/{schema_type_guid}/delete"
        await self._async_delete_element_request(url, body, cascade_delete)

    def delete_schema_type(self, schema_type_guid: str, body: Optional[dict | DeleteElementRequestBody] = None,
                           cascade_delete: bool = False) -> None:
        run_sync(self._async_delete_schema_type(schema_type_guid, body, cascade_delete))

    # Schema Attributes

    @dynamic_catch
    async def _async_create_schema_attribute(self, body: dict | NewElementRequestBody) -> str:
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/schema-attributes"
        return await self._async_create_element_body_request(url, "SchemaAttributeProperties", body)

    def create_schema_attribute(self, body: dict | NewElementRequestBody) -> str:
        return run_sync(self._async_create_schema_attribute(body))

    @dynamic_catch
    async def _async_update_schema_attribute(
        self, schema_attribute_guid: str, body: dict | UpdateElementRequestBody
    ) -> None:
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/schema-attributes/{schema_attribute_guid}/update"
        await self._async_update_element_body_request(url, body=body)

    def update_schema_attribute(
        self, schema_attribute_guid: str, body: dict | UpdateElementRequestBody
    ) -> None:
        run_sync(self._async_update_schema_attribute(schema_attribute_guid, body))

    @dynamic_catch
    async def _async_delete_schema_attribute(
        self, schema_attribute_guid: str, body: Optional[dict | DeleteElementRequestBody] = None,
        cascade_delete: bool = False
    ) -> None:
        # See _async_delete_schema_type's note: this server rejects
        # MetadataSourceRequestBody for schema-maker delete endpoints.
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/schema-attributes/{schema_attribute_guid}/delete"
        await self._async_delete_element_request(url, body, cascade_delete)

    def delete_schema_attribute(
        self, schema_attribute_guid: str, body: Optional[dict | DeleteElementRequestBody] = None,
        cascade_delete: bool = False
    ) -> None:
        run_sync(self._async_delete_schema_attribute(schema_attribute_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_find_schema_types(
        self,
        search_string: str = "*",
        body: Optional[dict | SearchStringRequestBody] = None,
        starts_with: bool = True,
        ends_with: bool = False,
        ignore_case: bool = False,
        start_from: int = 0,
        page_size: int = 100,
        graph_query_depth: int = 3, output_format: str = "JSON",
        report_spec: str | dict = "Referenceable",
        **kwargs: Unpack[SearchFilters]
    ) -> list | str:
        """ Retrieve the list of schema type metadata elements that contain the search string. Async Version.

        Parameters
        ----------
        search_string: str
            Search string to match against - None or '*' indicate match against all schema types.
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
        report_spec: str | dict , optional, default = "Referenceable"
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
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/schema-types/by-search-string"
        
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
        
        response = await self._async_find_request(url, _type="SchemaType", _gen_output=self._generate_schema_output,
                                                  **params)

        return response

    @dynamic_catch
    def find_schema_types(
        self,
        search_string: str = "*",
        body: Optional[dict | SearchStringRequestBody] = None,
        starts_with: bool = True,
        ends_with: bool = False,
        ignore_case: bool = False,
        start_from: int = 0,
        page_size: int = 100,
        graph_query_depth: int = 3, output_format: str = "JSON",
        report_spec: str | dict = "Referenceable",
        **kwargs: Unpack[SearchFilters]
    ) -> list | str:
        """ Retrieve the list of schema type metadata elements that contain the search string.

        Parameters
        ----------
        search_string: str
            Search string to match against - None or '*' indicate match against all schema types.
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
        report_spec: str | dict , optional, default = "Referenceable"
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
            self._async_find_schema_types(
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
    @dynamic_catch
    async def _async_get_schema_type_by_guid(
        self,
        guid: str,
        element_type: str = "SchemaType",
        body: Optional[dict | GetRequestBody] = None,
        graph_query_depth: int = 3, output_format: str = "JSON",
        report_spec: str | dict = "SchemaTypes",
        **kwargs: Unpack[GetFilters],
    ) -> dict | str:
        if guid is None and "schema_type_guid" in kwargs:
            guid = kwargs.pop("schema_type_guid")

        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/schema-types/{guid}/retrieve"
        
        params = {
            'graph_query_depth': graph_query_depth,
            'output_format': output_format,
            'report_spec': report_spec,
            'body': body
        }
        params.update(kwargs)
        params = {k: v for k, v in params.items() if v is not None}

        return await self._async_get_guid_request(
            url,
            _type=element_type,
            _gen_output=self._generate_schema_output,
            **params,
        )

    def get_schema_type_by_guid(
        self,
        guid: str,
        element_type: str = "SchemaType",
        body: Optional[dict | GetRequestBody] = None,
        graph_query_depth: int = 3, output_format: str = "JSON",
        report_spec: str | dict = "SchemaTypes",
        **kwargs: Unpack[GetFilters],
    ) -> dict | str:
        return run_sync(
            self._async_get_schema_type_by_guid(
                graph_query_depth=graph_query_depth,
                guid=guid, element_type=element_type, body=body, output_format=output_format, report_spec=report_spec,
                **kwargs,
            )
        )

    @dynamic_catch
    async def _async_create_schema_type_from_template(self, body: dict | TemplateRequestBody) -> str:
        """Create a schema type from a template. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/schema-types/from-template"
        return await self._async_create_element_from_template(url, body)

    def create_schema_type_from_template(self, body: dict | TemplateRequestBody) -> str:
        """Create a schema type from a template."""
        return run_sync(self._async_create_schema_type_from_template(body))

    @dynamic_catch
    async def _async_create_schema_attribute_from_template(self, body: dict | TemplateRequestBody) -> str:
        """Create a schema attribute from a template. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/schema-attributes/from-template"
        return await self._async_create_element_from_template(url, body)

    def create_schema_attribute_from_template(self, body: dict | TemplateRequestBody) -> str:
        """Create a schema attribute from a template."""
        return run_sync(self._async_create_schema_attribute_from_template(body))

    @dynamic_catch
    async def _async_get_schema_types_by_name(self, name: str | None = None, start_from: int = 0, page_size: int = 100, **kwargs: Unpack[ListFilters]) -> list | str:
        """Get schema types by name. Async version.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/schema-types/by-name"
        return await self._async_get_name_request(url, _type="SchemaType", _gen_output=self._generate_schema_output, start_from=start_from, page_size=page_size, **{"filter_string": name, **kwargs})

    def get_schema_types_by_name(self, name: str | None = None, start_from: int = 0, page_size: int = 100, **kwargs: Unpack[ListFilters]) -> list | str:
        """Get schema types by name.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).
        """
        return run_sync(self._async_get_schema_types_by_name(name, start_from, page_size, **kwargs))

    @dynamic_catch
    @routes_all_to("_async_find_schema_attributes")
    async def _async_get_schema_attributes_by_name(self, name: str | None = None, start_from: int = 0, page_size: int = 100, **kwargs: Unpack[ListFilters]) -> list | str:
        """Get schema attributes by name. Async version.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/schema-attributes/by-name"
        return await self._async_get_name_request(url, _type="SchemaAttribute", _gen_output=self._generate_schema_output, start_from=start_from, page_size=page_size, **{"filter_string": name, **kwargs})

    def get_schema_attributes_by_name(self, name: str | None = None, start_from: int = 0, page_size: int = 100, **kwargs: Unpack[ListFilters]) -> list | str:
        """Get schema attributes by name.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).
        """
        return run_sync(self._async_get_schema_attributes_by_name(name, start_from, page_size, **kwargs))

    @dynamic_catch
    async def _async_find_schema_attributes(self, search_string: str = "*", start_from: int = 0, page_size: int = 100, **kwargs: Unpack[SearchFilters]) -> list | str:
        """Find schema attributes. Async version.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/schema-attributes/by-search-string"
        return await self._async_find_request(url, _type="SchemaAttribute", _gen_output=self._generate_schema_output, search_string=search_string, start_from=start_from, page_size=page_size, **kwargs)

    def find_schema_attributes(self, search_string: str = "*", start_from: int = 0, page_size: int = 100, **kwargs: Unpack[SearchFilters]) -> list | str:
        """Find schema attributes.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.
        """
        return run_sync(self._async_find_schema_attributes(search_string, start_from, page_size, **kwargs))

    @dynamic_catch
    async def _async_get_schema_attribute_by_guid(self, guid: str, **kwargs: Unpack[GetFilters]) -> dict | str:
        """Get schema attribute by GUID. Async version.

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/schema-attributes/{guid}/retrieve"
        return await self._async_get_guid_request(url, _type="SchemaAttribute", _gen_output=self._generate_schema_output, **kwargs)

    def get_schema_attribute_by_guid(self, guid: str, **kwargs: Unpack[GetFilters]) -> dict | str:
        """Get schema attribute by GUID.

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).
        """
        return run_sync(self._async_get_schema_attribute_by_guid(guid, **kwargs))

    #
    # Relationship and classification maintenance - added to close the gap
    # found by scripts/omvs_audit.py against the schema-maker .http ground
    # truth (2026-08-21). Every pair below follows the same shape as
    # DataDesigner._async_link_nested_data_field/_async_detach_nested_data_field.
    #

    @dynamic_catch
    async def _async_link_nested_schema_attribute(self, schema_attribute_guid: str, nested_schema_attribute_guid: str,
                                                   body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a nested schema attribute to its parent schema attribute (NestedSchemaAttribute relationship). Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-attributes/{schema_attribute_guid}/nested-schema-attributes/{nested_schema_attribute_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, ["NestedSchemaAttributeProperties"], body)
        logger.info(f"Nested schema attribute {nested_schema_attribute_guid} linked to parent {schema_attribute_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_nested_schema_attribute(self, schema_attribute_guid: str, nested_schema_attribute_guid: str,
                                     body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a nested schema attribute to its parent schema attribute (NestedSchemaAttribute relationship)."""
        return run_sync(self._async_link_nested_schema_attribute(schema_attribute_guid, nested_schema_attribute_guid, body))

    @dynamic_catch
    async def _async_detach_nested_schema_attribute(self, schema_attribute_guid: str, nested_schema_attribute_guid: str,
                                                     body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                                     cascade_delete: bool = False) -> None:
        """Detach a nested schema attribute from its parent schema attribute. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-attributes/{schema_attribute_guid}/nested-schema-attributes/{nested_schema_attribute_guid}/detach")
        await self._async_delete_relationship_request(url, body, cascade_delete)
        logger.info(f"Nested schema attribute {nested_schema_attribute_guid} detached from parent {schema_attribute_guid}.")

    @dynamic_catch
    def detach_nested_schema_attribute(self, schema_attribute_guid: str, nested_schema_attribute_guid: str,
                                       body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                       cascade_delete: bool = False) -> None:
        """Detach a nested schema attribute from its parent schema attribute."""
        run_sync(self._async_detach_nested_schema_attribute(
            schema_attribute_guid, nested_schema_attribute_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_link_attribute_for_schema(self, schema_type_guid: str, schema_attribute_guid: str,
                                               body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a schema attribute to the schema type that it belongs to (AttributeForSchema relationship). Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-types/{schema_type_guid}/attribute-for-schema/{schema_attribute_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, ["AttributeForSchemaProperties"], body)
        logger.info(f"Schema attribute {schema_attribute_guid} linked to schema type {schema_type_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_attribute_for_schema(self, schema_type_guid: str, schema_attribute_guid: str,
                                  body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a schema attribute to the schema type that it belongs to (AttributeForSchema relationship)."""
        return run_sync(self._async_link_attribute_for_schema(schema_type_guid, schema_attribute_guid, body))

    @dynamic_catch
    async def _async_detach_attribute_for_schema(self, schema_type_guid: str, schema_attribute_guid: str,
                                                 body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                                 cascade_delete: bool = False) -> None:
        """Detach a schema attribute from the schema type that it belongs to. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-types/{schema_type_guid}/attribute-for-schema/{schema_attribute_guid}/detach")
        await self._async_delete_relationship_request(url, body, cascade_delete)
        logger.info(f"Schema attribute {schema_attribute_guid} detached from schema type {schema_type_guid}.")

    @dynamic_catch
    def detach_attribute_for_schema(self, schema_type_guid: str, schema_attribute_guid: str,
                                    body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                    cascade_delete: bool = False) -> None:
        """Detach a schema attribute from the schema type that it belongs to."""
        run_sync(self._async_detach_attribute_for_schema(
            schema_type_guid, schema_attribute_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_link_foreign_key(self, primary_key_column_guid: str, foreign_key_column_guid: str,
                                      body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a foreign key column to the primary key column that it refers to (ForeignKey relationship). Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-attributes/{primary_key_column_guid}/foreign-keys/{foreign_key_column_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, ["ForeignKeyProperties"], body)
        logger.info(f"Foreign key column {foreign_key_column_guid} linked to primary key column {primary_key_column_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_foreign_key(self, primary_key_column_guid: str, foreign_key_column_guid: str,
                         body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a foreign key column to the primary key column that it refers to (ForeignKey relationship)."""
        return run_sync(self._async_link_foreign_key(primary_key_column_guid, foreign_key_column_guid, body))

    @dynamic_catch
    async def _async_detach_foreign_key(self, primary_key_column_guid: str, foreign_key_column_guid: str,
                                        body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                        cascade_delete: bool = False) -> None:
        """Detach a foreign key column from the primary key column that it refers to. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-attributes/{primary_key_column_guid}/foreign-keys/{foreign_key_column_guid}/detach")
        await self._async_delete_relationship_request(url, body, cascade_delete)
        logger.info(f"Foreign key column {foreign_key_column_guid} detached from primary key column {primary_key_column_guid}.")

    @dynamic_catch
    def detach_foreign_key(self, primary_key_column_guid: str, foreign_key_column_guid: str,
                           body: Optional[dict | DeleteRelationshipRequestBody] = None,
                           cascade_delete: bool = False) -> None:
        """Detach a foreign key column from the primary key column that it refers to."""
        run_sync(self._async_detach_foreign_key(
            primary_key_column_guid, foreign_key_column_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_link_external_schema_type(self, schema_element_guid: str, schema_type_guid: str,
                                                body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a schema element to a reusable, externally-defined schema type (LinkedExternalSchemaType relationship). Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-elements/{schema_element_guid}/linked-external-schema-types/{schema_type_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, ["LinkedExternalSchemaTypeProperties"], body)
        logger.info(f"External schema type {schema_type_guid} linked to schema element {schema_element_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_external_schema_type(self, schema_element_guid: str, schema_type_guid: str,
                                  body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a schema element to a reusable, externally-defined schema type (LinkedExternalSchemaType relationship)."""
        return run_sync(self._async_link_external_schema_type(schema_element_guid, schema_type_guid, body))

    @dynamic_catch
    async def _async_detach_external_schema_type(self, schema_element_guid: str, schema_type_guid: str,
                                                  body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                                  cascade_delete: bool = False) -> None:
        """Detach a schema element from a reusable, externally-defined schema type. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-elements/{schema_element_guid}/linked-external-schema-types/{schema_type_guid}/detach")
        await self._async_delete_relationship_request(url, body, cascade_delete)
        logger.info(f"External schema type {schema_type_guid} detached from schema element {schema_element_guid}.")

    @dynamic_catch
    def detach_external_schema_type(self, schema_element_guid: str, schema_type_guid: str,
                                    body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                    cascade_delete: bool = False) -> None:
        """Detach a schema element from a reusable, externally-defined schema type."""
        run_sync(self._async_detach_external_schema_type(
            schema_element_guid, schema_type_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_link_map_from_schema_type(self, schema_element_guid: str, schema_type_guid: str,
                                                body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach the 'from' end of a map schema type (MapFromElementType relationship). Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-elements/{schema_element_guid}/map-from-element-types/{schema_type_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, ["MapFromElementTypeProperties"], body)
        logger.info(f"Map-from schema type {schema_type_guid} linked to schema element {schema_element_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_map_from_schema_type(self, schema_element_guid: str, schema_type_guid: str,
                                  body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach the 'from' end of a map schema type (MapFromElementType relationship)."""
        return run_sync(self._async_link_map_from_schema_type(schema_element_guid, schema_type_guid, body))

    @dynamic_catch
    async def _async_detach_map_from_schema_type(self, schema_element_guid: str, schema_type_guid: str,
                                                  body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                                  cascade_delete: bool = False) -> None:
        """Detach the 'from' end of a map schema type. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-elements/{schema_element_guid}/map-from-element-types/{schema_type_guid}/detach")
        await self._async_delete_relationship_request(url, body, cascade_delete)
        logger.info(f"Map-from schema type {schema_type_guid} detached from schema element {schema_element_guid}.")

    @dynamic_catch
    def detach_map_from_schema_type(self, schema_element_guid: str, schema_type_guid: str,
                                    body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                    cascade_delete: bool = False) -> None:
        """Detach the 'from' end of a map schema type."""
        run_sync(self._async_detach_map_from_schema_type(
            schema_element_guid, schema_type_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_link_map_to_schema_type(self, schema_element_guid: str, schema_type_guid: str,
                                              body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach the 'to' end of a map schema type (MapToElementType relationship). Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-elements/{schema_element_guid}/map-to-element-types/{schema_type_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, ["MapToElementTypeProperties"], body)
        logger.info(f"Map-to schema type {schema_type_guid} linked to schema element {schema_element_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_map_to_schema_type(self, schema_element_guid: str, schema_type_guid: str,
                                body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach the 'to' end of a map schema type (MapToElementType relationship)."""
        return run_sync(self._async_link_map_to_schema_type(schema_element_guid, schema_type_guid, body))

    @dynamic_catch
    async def _async_detach_map_to_schema_type(self, schema_element_guid: str, schema_type_guid: str,
                                                body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                                cascade_delete: bool = False) -> None:
        """Detach the 'to' end of a map schema type. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-elements/{schema_element_guid}/map-to-element-types/{schema_type_guid}/detach")
        await self._async_delete_relationship_request(url, body, cascade_delete)
        logger.info(f"Map-to schema type {schema_type_guid} detached from schema element {schema_element_guid}.")

    @dynamic_catch
    def detach_map_to_schema_type(self, schema_element_guid: str, schema_type_guid: str,
                                  body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                  cascade_delete: bool = False) -> None:
        """Detach the 'to' end of a map schema type."""
        run_sync(self._async_detach_map_to_schema_type(
            schema_element_guid, schema_type_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_link_graph_edge(self, graph_edge_guid: str, graph_vertex_guid: str,
                                     body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a graph edge to one of the vertices it connects (GraphEdgeLink relationship). Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"graph-edges/{graph_edge_guid}/graph-vertices/{graph_vertex_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, ["GraphEdgeLinkProperties"], body)
        logger.info(f"Graph edge {graph_edge_guid} linked to graph vertex {graph_vertex_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_graph_edge(self, graph_edge_guid: str, graph_vertex_guid: str,
                        body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a graph edge to one of the vertices it connects (GraphEdgeLink relationship)."""
        return run_sync(self._async_link_graph_edge(graph_edge_guid, graph_vertex_guid, body))

    @dynamic_catch
    async def _async_detach_graph_edge(self, graph_edge_guid: str, graph_vertex_guid: str,
                                       body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                       cascade_delete: bool = False) -> None:
        """Detach a graph edge from one of the vertices it connects. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"graph-edges/{graph_edge_guid}/graph-vertices/{graph_vertex_guid}/detach")
        await self._async_delete_relationship_request(url, body, cascade_delete)
        logger.info(f"Graph edge {graph_edge_guid} detached from graph vertex {graph_vertex_guid}.")

    @dynamic_catch
    def detach_graph_edge(self, graph_edge_guid: str, graph_vertex_guid: str,
                          body: Optional[dict | DeleteRelationshipRequestBody] = None,
                          cascade_delete: bool = False) -> None:
        """Detach a graph edge from one of the vertices it connects."""
        run_sync(self._async_detach_graph_edge(
            graph_edge_guid, graph_vertex_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_link_query_target(self, schema_element_guid: str, query_target_schema_element_guid: str,
                                       body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a query target to a derived schema element (DerivedSchemaTypeQueryTarget relationship). Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-elements/{schema_element_guid}/query-targets/{query_target_schema_element_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, ["DerivedSchemaTypeQueryTargetProperties"], body)
        logger.info(f"Query target {query_target_schema_element_guid} linked to schema element {schema_element_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_query_target(self, schema_element_guid: str, query_target_schema_element_guid: str,
                          body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a query target to a derived schema element (DerivedSchemaTypeQueryTarget relationship)."""
        return run_sync(self._async_link_query_target(schema_element_guid, query_target_schema_element_guid, body))

    @dynamic_catch
    async def _async_detach_query_target(self, schema_element_guid: str, query_target_schema_element_guid: str,
                                         body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                         cascade_delete: bool = False) -> None:
        """Detach a query target from a derived schema element. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-elements/{schema_element_guid}/query-targets/{query_target_schema_element_guid}/detach")
        await self._async_delete_relationship_request(url, body, cascade_delete)
        logger.info(f"Query target {query_target_schema_element_guid} detached from schema element {schema_element_guid}.")

    @dynamic_catch
    def detach_query_target(self, schema_element_guid: str, query_target_schema_element_guid: str,
                            body: Optional[dict | DeleteRelationshipRequestBody] = None,
                            cascade_delete: bool = False) -> None:
        """Detach a query target from a derived schema element."""
        run_sync(self._async_detach_query_target(
            schema_element_guid, query_target_schema_element_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_link_schema(self, element_guid: str, schema_type_guid: str,
                                 body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a schema type to the element it describes (SchemaTypeAssociation relationship). Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"elements/{element_guid}/schema-types/{schema_type_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, ["SchemaProperties"], body)
        logger.info(f"Schema type {schema_type_guid} linked to element {element_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_schema(self, element_guid: str, schema_type_guid: str,
                    body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a schema type to the element it describes (SchemaTypeAssociation relationship)."""
        return run_sync(self._async_link_schema(element_guid, schema_type_guid, body))

    @dynamic_catch
    async def _async_detach_schema(self, element_guid: str, schema_type_guid: str,
                                   body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                   cascade_delete: bool = False) -> None:
        """Detach a schema type from the element it describes. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"elements/{element_guid}/schema-types/{schema_type_guid}/detach")
        await self._async_delete_relationship_request(url, body, cascade_delete)
        logger.info(f"Schema type {schema_type_guid} detached from element {element_guid}.")

    @dynamic_catch
    def detach_schema(self, element_guid: str, schema_type_guid: str,
                      body: Optional[dict | DeleteRelationshipRequestBody] = None,
                      cascade_delete: bool = False) -> None:
        """Detach a schema type from the element it describes."""
        run_sync(self._async_detach_schema(
            element_guid, schema_type_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_link_relational_db_schema(self, database_schema_type_list_guid: str, relational_db_schema_type_guid: str,
                                               body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a relational database schema to the schema type list it belongs to (RelationalDBSchema relationship). Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"relational-db-schema-type-lists/{database_schema_type_list_guid}/relational-db-schemas/{relational_db_schema_type_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, ["RelationalDBSchemaProperties"], body)
        logger.info(f"Relational DB schema {relational_db_schema_type_guid} linked to schema type list {database_schema_type_list_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_relational_db_schema(self, database_schema_type_list_guid: str, relational_db_schema_type_guid: str,
                                  body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a relational database schema to the schema type list it belongs to (RelationalDBSchema relationship)."""
        return run_sync(self._async_link_relational_db_schema(
            database_schema_type_list_guid, relational_db_schema_type_guid, body))

    @dynamic_catch
    async def _async_detach_relational_db_schema(self, database_schema_type_list_guid: str, relational_db_schema_type_guid: str,
                                                  body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                                  cascade_delete: bool = False) -> None:
        """Detach a relational database schema from the schema type list it belongs to. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"relational-db-schema-type-lists/{database_schema_type_list_guid}/relational-db-schemas/{relational_db_schema_type_guid}/detach")
        await self._async_delete_relationship_request(url, body, cascade_delete)
        logger.info(f"Relational DB schema {relational_db_schema_type_guid} detached from schema type list {database_schema_type_list_guid}.")

    @dynamic_catch
    def detach_relational_db_schema(self, database_schema_type_list_guid: str, relational_db_schema_type_guid: str,
                                    body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                    cascade_delete: bool = False) -> None:
        """Detach a relational database schema from the schema type list it belongs to."""
        run_sync(self._async_detach_relational_db_schema(
            database_schema_type_list_guid, relational_db_schema_type_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_link_api_operations(self, api_schema_type_guid: str, api_operation_guid: str,
                                         body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach an API operation to the API schema type it belongs to (APIOperations relationship). Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"api-schema-types/{api_schema_type_guid}/api-operations/{api_operation_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, ["APIOperationsProperties"], body)
        logger.info(f"API operation {api_operation_guid} linked to API schema type {api_schema_type_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_api_operations(self, api_schema_type_guid: str, api_operation_guid: str,
                            body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach an API operation to the API schema type it belongs to (APIOperations relationship)."""
        return run_sync(self._async_link_api_operations(api_schema_type_guid, api_operation_guid, body))

    @dynamic_catch
    async def _async_detach_api_operations(self, api_schema_type_guid: str, api_operation_guid: str,
                                           body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                           cascade_delete: bool = False) -> None:
        """Detach an API operation from the API schema type it belongs to. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"api-schema-types/{api_schema_type_guid}/api-operations/{api_operation_guid}/detach")
        await self._async_delete_relationship_request(url, body, cascade_delete)
        logger.info(f"API operation {api_operation_guid} detached from API schema type {api_schema_type_guid}.")

    @dynamic_catch
    def detach_api_operations(self, api_schema_type_guid: str, api_operation_guid: str,
                              body: Optional[dict | DeleteRelationshipRequestBody] = None,
                              cascade_delete: bool = False) -> None:
        """Detach an API operation from the API schema type it belongs to."""
        run_sync(self._async_detach_api_operations(
            api_schema_type_guid, api_operation_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_link_api_header(self, api_operation_guid: str, schema_type_guid: str,
                                     body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a schema type as the header for an API operation (APIHeader relationship). Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"api-operations/{api_operation_guid}/api-headers/{schema_type_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, ["APIHeaderProperties"], body)
        logger.info(f"API header schema type {schema_type_guid} linked to API operation {api_operation_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_api_header(self, api_operation_guid: str, schema_type_guid: str,
                        body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a schema type as the header for an API operation (APIHeader relationship)."""
        return run_sync(self._async_link_api_header(api_operation_guid, schema_type_guid, body))

    @dynamic_catch
    async def _async_detach_api_header(self, api_operation_guid: str, schema_type_guid: str,
                                       body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                       cascade_delete: bool = False) -> None:
        """Detach a schema type as the header for an API operation. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"api-operations/{api_operation_guid}/api-headers/{schema_type_guid}/detach")
        await self._async_delete_relationship_request(url, body, cascade_delete)
        logger.info(f"API header schema type {schema_type_guid} detached from API operation {api_operation_guid}.")

    @dynamic_catch
    def detach_api_header(self, api_operation_guid: str, schema_type_guid: str,
                          body: Optional[dict | DeleteRelationshipRequestBody] = None,
                          cascade_delete: bool = False) -> None:
        """Detach a schema type as the header for an API operation."""
        run_sync(self._async_detach_api_header(
            api_operation_guid, schema_type_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_link_api_request(self, api_operation_guid: str, schema_type_guid: str,
                                      body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a schema type as the request for an API operation (APIRequest relationship). Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"api-operations/{api_operation_guid}/api-requests/{schema_type_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, ["APIRequestProperties"], body)
        logger.info(f"API request schema type {schema_type_guid} linked to API operation {api_operation_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_api_request(self, api_operation_guid: str, schema_type_guid: str,
                         body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a schema type as the request for an API operation (APIRequest relationship)."""
        return run_sync(self._async_link_api_request(api_operation_guid, schema_type_guid, body))

    @dynamic_catch
    async def _async_detach_api_request(self, api_operation_guid: str, schema_type_guid: str,
                                        body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                        cascade_delete: bool = False) -> None:
        """Detach a schema type as the request for an API operation. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"api-operations/{api_operation_guid}/api-requests/{schema_type_guid}/detach")
        await self._async_delete_relationship_request(url, body, cascade_delete)
        logger.info(f"API request schema type {schema_type_guid} detached from API operation {api_operation_guid}.")

    @dynamic_catch
    def detach_api_request(self, api_operation_guid: str, schema_type_guid: str,
                           body: Optional[dict | DeleteRelationshipRequestBody] = None,
                           cascade_delete: bool = False) -> None:
        """Detach a schema type as the request for an API operation."""
        run_sync(self._async_detach_api_request(
            api_operation_guid, schema_type_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_link_api_response(self, api_operation_guid: str, schema_type_guid: str,
                                       body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a schema type as the response for an API operation (APIResponse relationship). Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"api-operations/{api_operation_guid}/api-responses/{schema_type_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, ["APIResponseProperties"], body)
        logger.info(f"API response schema type {schema_type_guid} linked to API operation {api_operation_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_api_response(self, api_operation_guid: str, schema_type_guid: str,
                          body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach a schema type as the response for an API operation (APIResponse relationship)."""
        return run_sync(self._async_link_api_response(api_operation_guid, schema_type_guid, body))

    @dynamic_catch
    async def _async_detach_api_response(self, api_operation_guid: str, schema_type_guid: str,
                                         body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                         cascade_delete: bool = False) -> None:
        """Detach a schema type as the response for an API operation. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"api-operations/{api_operation_guid}/api-responses/{schema_type_guid}/detach")
        await self._async_delete_relationship_request(url, body, cascade_delete)
        logger.info(f"API response schema type {schema_type_guid} detached from API operation {api_operation_guid}.")

    @dynamic_catch
    def detach_api_response(self, api_operation_guid: str, schema_type_guid: str,
                            body: Optional[dict | DeleteRelationshipRequestBody] = None,
                            cascade_delete: bool = False) -> None:
        """Detach a schema type as the response for an API operation."""
        run_sync(self._async_detach_api_response(
            api_operation_guid, schema_type_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_link_schema_type_option(self, schema_element_guid: str, schema_type_guid: str,
                                             body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach an optional schema type to a schema element (SchemaTypeOption relationship). Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-elements/{schema_element_guid}/schema-type-options/{schema_type_guid}/attach")
        relationship_guid = await self._async_new_relationship_request(url, ["SchemaTypeOptionProperties"], body)
        logger.info(f"Schema type option {schema_type_guid} linked to schema element {schema_element_guid}.")
        return relationship_guid

    @dynamic_catch
    def link_schema_type_option(self, schema_element_guid: str, schema_type_guid: str,
                                body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Attach an optional schema type to a schema element (SchemaTypeOption relationship)."""
        return run_sync(self._async_link_schema_type_option(schema_element_guid, schema_type_guid, body))

    @dynamic_catch
    async def _async_detach_schema_type_option(self, schema_element_guid: str, schema_type_guid: str,
                                               body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                               cascade_delete: bool = False) -> None:
        """Detach an optional schema type from a schema element. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-elements/{schema_element_guid}/schema-type-options/{schema_type_guid}/detach")
        await self._async_delete_relationship_request(url, body, cascade_delete)
        logger.info(f"Schema type option {schema_type_guid} detached from schema element {schema_element_guid}.")

    @dynamic_catch
    def detach_schema_type_option(self, schema_element_guid: str, schema_type_guid: str,
                                  body: Optional[dict | DeleteRelationshipRequestBody] = None,
                                  cascade_delete: bool = False) -> None:
        """Detach an optional schema type from a schema element."""
        run_sync(self._async_detach_schema_type_option(
            schema_element_guid, schema_type_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_add_primary_key_classification(self, relational_column_guid: str,
                                                     body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify a relational column as a primary key. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"relational-columns/{relational_column_guid}/primary-key")
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "PrimaryKeyProperties"}}
        await self._async_new_classification_request(url, ["PrimaryKeyProperties"], body)
        logger.info(f"Added PrimaryKey classification to {relational_column_guid}.")

    @dynamic_catch
    def add_primary_key_classification(self, relational_column_guid: str,
                                       body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify a relational column as a primary key."""
        run_sync(self._async_add_primary_key_classification(relational_column_guid, body))

    @dynamic_catch
    async def _async_remove_primary_key_classification(self, relational_column_guid: str,
                                                        body: Optional[dict | DeleteClassificationRequestBody] = None,
                                                        cascade_delete: bool = False) -> None:
        """Remove the PrimaryKey classification from a relational column. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"relational-columns/{relational_column_guid}/primary-key/remove")
        await self._async_delete_classification_request(url, body, cascade_delete)
        logger.info(f"Removed PrimaryKey classification from {relational_column_guid}.")

    @dynamic_catch
    def remove_primary_key_classification(self, relational_column_guid: str,
                                          body: Optional[dict | DeleteClassificationRequestBody] = None,
                                          cascade_delete: bool = False) -> None:
        """Remove the PrimaryKey classification from a relational column."""
        run_sync(self._async_remove_primary_key_classification(
            relational_column_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_add_type_embedded_attribute(self, schema_attribute_guid: str,
                                                  body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify a schema attribute as having its type embedded rather than linked (TypeEmbeddedAttribute). Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-attributes/{schema_attribute_guid}/type-embedded-attribute")
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "TypeEmbeddedAttributeProperties"}}
        await self._async_new_classification_request(url, ["TypeEmbeddedAttributeProperties"], body)
        logger.info(f"Added TypeEmbeddedAttribute classification to {schema_attribute_guid}.")

    @dynamic_catch
    def add_type_embedded_attribute(self, schema_attribute_guid: str,
                                    body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify a schema attribute as having its type embedded rather than linked (TypeEmbeddedAttribute)."""
        run_sync(self._async_add_type_embedded_attribute(schema_attribute_guid, body))

    @dynamic_catch
    async def _async_remove_type_embedded_attribute(self, schema_attribute_guid: str,
                                                     body: Optional[dict | DeleteClassificationRequestBody] = None,
                                                     cascade_delete: bool = False) -> None:
        """Remove the TypeEmbeddedAttribute classification from a schema attribute. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-attributes/{schema_attribute_guid}/type-embedded-attribute/remove")
        await self._async_delete_classification_request(url, body, cascade_delete)
        logger.info(f"Removed TypeEmbeddedAttribute classification from {schema_attribute_guid}.")

    @dynamic_catch
    def remove_type_embedded_attribute(self, schema_attribute_guid: str,
                                       body: Optional[dict | DeleteClassificationRequestBody] = None,
                                       cascade_delete: bool = False) -> None:
        """Remove the TypeEmbeddedAttribute classification from a schema attribute."""
        run_sync(self._async_remove_type_embedded_attribute(
            schema_attribute_guid, body, cascade_delete))

    @dynamic_catch
    async def _async_add_calculated_value(self, schema_attribute_guid: str,
                                          body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify a schema attribute as holding a calculated (derived) value. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-attributes/{schema_attribute_guid}/calculated-value")
        if body is None:
            body = {"class": "NewClassificationRequestBody", "properties": {"class": "CalculatedValueProperties"}}
        await self._async_new_classification_request(url, ["CalculatedValueProperties"], body)
        logger.info(f"Added CalculatedValue classification to {schema_attribute_guid}.")

    @dynamic_catch
    def add_calculated_value(self, schema_attribute_guid: str,
                             body: Optional[dict | NewClassificationRequestBody] = None) -> None:
        """Classify a schema attribute as holding a calculated (derived) value."""
        run_sync(self._async_add_calculated_value(schema_attribute_guid, body))

    @dynamic_catch
    async def _async_remove_calculated_value(self, schema_attribute_guid: str,
                                             body: Optional[dict | DeleteClassificationRequestBody] = None,
                                             cascade_delete: bool = False) -> None:
        """Remove the CalculatedValue classification from a schema attribute. Async version."""
        url = (f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/schema-maker/"
               f"schema-attributes/{schema_attribute_guid}/calculated-value/remove")
        await self._async_delete_classification_request(url, body, cascade_delete)
        logger.info(f"Removed CalculatedValue classification from {schema_attribute_guid}.")

    @dynamic_catch
    def remove_calculated_value(self, schema_attribute_guid: str,
                                body: Optional[dict | DeleteClassificationRequestBody] = None,
                                cascade_delete: bool = False) -> None:
        """Remove the CalculatedValue classification from a schema attribute."""
        run_sync(self._async_remove_calculated_value(
            schema_attribute_guid, body, cascade_delete))


    #
    # SupportedVariableType relationship (Egeria 6.4, model 0520)
    #

    @dynamic_catch
    async def _async_link_supported_variable_type(self, element_guid: str, schema_type_guid: str,
                                                  body: Optional[dict | NewRelationshipRequestBody] = None) -> None:
        """Attach an element, such as a process, to a schema type describing a type of data value used to
        initialize or configure it (SupportedVariableType relationship). Async version.

        Needs Egeria 6.4 (odpi/egeria#9463); an older Egeria does not have this request. SupportedVariableType
        is a uni-link relationship, so it is addressed by its two ends and the attach returns nothing.

        Parameters
        ----------
        element_guid: str
            The element (end 1), any Referenceable.
        schema_type_guid: str
            The schema type (end 2).
        body: dict | NewRelationshipRequestBody, optional
            A NewRelationshipRequestBody whose properties are SupportedVariableTypeProperties: label,
            description, position, minCardinality, maxCardinality, effectiveFrom, effectiveTo. Left out, the
            request is sent with no body.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            Refused locally, before Egeria: a body class other than NewRelationshipRequestBody; properties
            of a class other than SupportedVariableTypeProperties, or with no class; keys the class does not
            read.
        PyegeriaAPIException
            Raised by the server when an issue arises in processing a valid request.
        PyegeriaNotAuthorizedException
            The principal does not have authorization for the requested action.
        """
        payload = checked_body(body, "link_supported_variable_type", request_class="NewRelationshipRequestBody",
                               properties_classes={e64.SUPPORTED_VARIABLE_TYPE_PROPERTIES}, int_keys=("position",))
        url = e64_url(self.platform_url, self.view_server, e64.SUPPORTED_VARIABLE_TYPES_ATTACH,
                      elementGUID=element_guid, schemaTypeGUID=schema_type_guid)
        await self._async_make_request("POST", url, payload)
        logger.info(f"Linked {element_guid} to supported variable type {schema_type_guid}.")

    @dynamic_catch
    def link_supported_variable_type(self, element_guid: str, schema_type_guid: str,
                                     body: Optional[dict | NewRelationshipRequestBody] = None) -> None:
        """Attach an element, such as a process, to a schema type describing a type of data value used to
        initialize or configure it (SupportedVariableType relationship).

        Needs Egeria 6.4 (odpi/egeria#9463). See `_async_link_supported_variable_type`; the body, if any,
        carries SupportedVariableTypeProperties (position, minCardinality, maxCardinality, label,
        description).
        """
        return run_sync(self._async_link_supported_variable_type(element_guid, schema_type_guid, body))

    @dynamic_catch
    async def _async_detach_supported_variable_type(self, element_guid: str, schema_type_guid: str,
                                                    body: Optional[dict | DeleteRelationshipRequestBody] = None
                                                    ) -> None:
        """Detach an element from a schema type describing a type of data value used to initialize or
        configure it (SupportedVariableType relationship). Async version.

        Needs Egeria 6.4 (odpi/egeria#9463); an older Egeria does not have this request.

        Parameters
        ----------
        element_guid: str
            The element (end 1).
        schema_type_guid: str
            The schema type (end 2).
        body: dict | DeleteRelationshipRequestBody, optional
            A DeleteRelationshipRequestBody. Left out, the request is sent with no body.

        Returns
        -------
        None

        Raises
        ------
        PyegeriaInvalidParameterException
            A body class other than DeleteRelationshipRequestBody, refused locally.
        PyegeriaAPIException
            Raised by the server when an issue arises in processing a valid request.
        PyegeriaNotAuthorizedException
            The principal does not have authorization for the requested action.
        """
        payload = checked_body(body, "detach_supported_variable_type", request_class="DeleteRelationshipRequestBody")
        url = e64_url(self.platform_url, self.view_server, e64.SUPPORTED_VARIABLE_TYPES_DETACH,
                      elementGUID=element_guid, schemaTypeGUID=schema_type_guid)
        await self._async_make_request("POST", url, payload)
        logger.info(f"Detached {element_guid} from supported variable type {schema_type_guid}.")

    @dynamic_catch
    def detach_supported_variable_type(self, element_guid: str, schema_type_guid: str,
                                       body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """Detach an element from a schema type describing a type of data value used to initialize or
        configure it (SupportedVariableType relationship).

        Needs Egeria 6.4 (odpi/egeria#9463). See `_async_detach_supported_variable_type`.
        """
        return run_sync(self._async_detach_supported_variable_type(element_guid, schema_type_guid, body))

    #
    # Directory layouts (DirectorySchemaType and PathSegmentAttribute; see pyegeria.core.egeria_layout_names)
    #

    async def _layout_create(self, path: str, body: dict, method: str, properties_class: str) -> str:
        payload = checked_body(body, method, request_class="NewElementRequestBody",
                               properties_classes={properties_class}, required=True)
        response = await self._async_make_request("POST", e64_url(self.platform_url, self.view_server, path),
                                                  payload)
        guid = (response.json() or {}).get("guid")
        if not guid:
            refuse(method, f"{method}: Egeria returned no GUID for the new element.")
        return guid

    async def _layout_link_segment(self, parent_guid: str, segment_guid: str, position: int,
                                   parent_is_schema_type: bool, method: str) -> None:
        if parent_is_schema_type:
            path, props_class, guids = (layout.ATTRIBUTE_FOR_SCHEMA_ATTACH, layout.ATTRIBUTE_FOR_SCHEMA_PROPERTIES,
                                        {"schemaTypeGUID": parent_guid, "nestedSchemaAttributeGUID": segment_guid})
        else:
            path, props_class, guids = (layout.NESTED_SCHEMA_ATTRIBUTE_ATTACH,
                                        layout.NESTED_SCHEMA_ATTRIBUTE_PROPERTIES,
                                        {"schemaAttributeGUID": parent_guid, "nestedSchemaAttributeGUID": segment_guid})
        body = {"class": "NewRelationshipRequestBody", "properties": {"class": props_class, "position": position}}
        payload = checked_body(body, method, request_class="NewRelationshipRequestBody",
                               properties_classes={props_class}, int_keys=("position",))
        await self._async_make_request("POST", e64_url(self.platform_url, self.view_server, path, **guids), payload)

    async def _layout_resolve_schema_type(self, schema_type: str, method: str) -> dict:
        """The DirectorySchemaType element named by a GUID (plain or type-prefixed) or a qualifiedName."""
        if is_guid_reference(schema_type):
            element = await dl.async_retrieve(self, layout.SCHEMA_TYPE_RETRIEVE, graph_query_depth=0,
                                              schemaTypeGUID=schema_type.strip())
        else:
            body = {"class": "FilterRequestBody", "filter": schema_type,
                    "metadataElementTypeName": layout.DIRECTORY_SCHEMA_TYPE, "startFrom": 0, "pageSize": 10}
            try:
                response = await self._async_make_request(
                    "POST", e64_url(self.platform_url, self.view_server, layout.SCHEMA_TYPES_BY_NAME), body)
                found = [e for e in (response.json() or {}).get(layout.ROOT_ELEMENTS_LIST_KEY) or []
                         if dl.element_properties(e).get("qualifiedName") == schema_type]
            except PyegeriaNotFoundException:
                found = []
            if len(found) > 1:
                refuse(method, f"{method}: {len(found)} schema types have the qualifiedName {schema_type!r}; "
                               f"name one by GUID.")
            element = found[0] if found else None
        if element is None:
            refuse(method, f"{method}: no DirectorySchemaType {schema_type!r} was found.")
        if not dl.is_type(element, layout.DIRECTORY_SCHEMA_TYPE):
            refuse(method, f"{method}: {schema_type!r} is a {dl.element_type(element) or 'element'}, "
                           f"not a {layout.DIRECTORY_SCHEMA_TYPE}.")
        return element

    @dynamic_catch
    async def _async_create_directory_schema_type(self, qualified_name: str, display_name: Optional[str] = None,
                                                  *, description: Optional[str] = None,
                                                  version_identifier: Optional[str] = None,
                                                  additional_properties: Optional[dict] = None,
                                                  folder_guid: Optional[str] = None,
                                                  body: Optional[dict] = None) -> str:
        """Create a DirectorySchemaType: one directory layout. Async version.

        Needs an Egeria with the layout types (see pyegeria.core.egeria_layout_gate).

        Parameters
        ----------
        qualified_name : str
            The unique name. Egeria's own adopt action uses ``DirectorySchemaType::<folder qualifiedName>``.
        display_name, description, version_identifier : str, optional
            Sent only when given.
        additional_properties : dict, optional
            Sent exactly as given; pyegeria never fills it.
        folder_guid : str, optional
            A folder (any Referenceable) for a layout private to it: the schema type is anchored to the folder and
            linked to it by Schema. Schema allows one schema type per element, so a folder that already has one
            can only be given a layout through a LayoutStandardRule. Left out, the schema type is its own anchor,
            to be shared through a rule (ImplementedBy).
        body : dict, optional
            A whole NewElementRequestBody instead of the arguments. Its properties must be
            DirectorySchemaTypeProperties and carry only keys that class reads.

        Returns
        -------
        str
            The GUID of the new schema type, as Egeria returned it.

        Raises
        ------
        PyegeriaInvalidParameterException
            Refused locally, before Egeria: no layout types on the platform, or a platform with the specification
            model (0583), whose survey ignores a template layout; a properties class other than
            DirectorySchemaTypeProperties; keys that class does not read.
        PyegeriaAPIException
            Raised by the server when an issue arises in processing a valid request.
        """
        method = "create_directory_schema_type"
        await async_refuse_template_layout(self, method)
        if body is None:
            props = {"class": layout.DIRECTORY_SCHEMA_TYPE_PROPERTIES, "typeName": layout.DIRECTORY_SCHEMA_TYPE,
                     "qualifiedName": qualified_name, "displayName": display_name, "description": description,
                     "versionIdentifier": version_identifier, "additionalProperties": additional_properties}
            body = {"class": "NewElementRequestBody", "isOwnAnchor": folder_guid is None,
                    "properties": {k: v for k, v in props.items() if v is not None}}
            if folder_guid is not None:
                body.update({"anchorGUID": folder_guid, "parentGUID": folder_guid,
                             "parentRelationshipTypeName": layout.SCHEMA, "parentAtEnd1": True})
        guid = await self._layout_create(layout.SCHEMA_TYPES, body, method, layout.DIRECTORY_SCHEMA_TYPE_PROPERTIES)
        logger.info(f"Created DirectorySchemaType {guid}.")
        return guid

    @dynamic_catch
    def create_directory_schema_type(self, qualified_name: str, display_name: Optional[str] = None, *,
                                     description: Optional[str] = None, version_identifier: Optional[str] = None,
                                     additional_properties: Optional[dict] = None, folder_guid: Optional[str] = None,
                                     body: Optional[dict] = None) -> str:
        """Create a DirectorySchemaType: one directory layout. See `_async_create_directory_schema_type`."""
        return run_sync(self._async_create_directory_schema_type(
            qualified_name, display_name, description=description, version_identifier=version_identifier,
            additional_properties=additional_properties, folder_guid=folder_guid, body=body))

    @dynamic_catch
    async def _async_update_directory_schema_type(self, schema_type_guid: str, *, display_name: Optional[str] = None,
                                                  description: Optional[str] = None,
                                                  version_identifier: Optional[str] = None,
                                                  additional_properties: Optional[dict] = None,
                                                  merge_update: bool = True, body: Optional[dict] = None) -> None:
        """Update a DirectorySchemaType. Only the arguments given are sent; with merge_update (the default) the
        others keep their values. Async version. Refusals as for create."""
        method = "update_directory_schema_type"
        await async_refuse_template_layout(self, method)
        if body is None:
            props = {"class": layout.DIRECTORY_SCHEMA_TYPE_PROPERTIES, "typeName": layout.DIRECTORY_SCHEMA_TYPE,
                     "displayName": display_name, "description": description,
                     "versionIdentifier": version_identifier, "additionalProperties": additional_properties}
            body = {"class": "UpdateElementRequestBody", "mergeUpdate": merge_update,
                    "properties": {k: v for k, v in props.items() if v is not None}}
        payload = checked_body(body, method, request_class="UpdateElementRequestBody",
                               properties_classes={layout.DIRECTORY_SCHEMA_TYPE_PROPERTIES}, required=True)
        await self._async_make_request("POST", e64_url(self.platform_url, self.view_server, layout.SCHEMA_TYPE_UPDATE,
                                                       schemaTypeGUID=schema_type_guid), payload)

    @dynamic_catch
    def update_directory_schema_type(self, schema_type_guid: str, *, display_name: Optional[str] = None,
                                     description: Optional[str] = None, version_identifier: Optional[str] = None,
                                     additional_properties: Optional[dict] = None, merge_update: bool = True,
                                     body: Optional[dict] = None) -> None:
        """Update a DirectorySchemaType. See `_async_update_directory_schema_type`."""
        return run_sync(self._async_update_directory_schema_type(
            schema_type_guid, display_name=display_name, description=description,
            version_identifier=version_identifier, additional_properties=additional_properties,
            merge_update=merge_update, body=body))

    @dynamic_catch
    async def _async_create_path_segment(self, parent_guid: str, position: int, segment_type: str,
                                         name_pattern: str, *, parent_is_schema_type: bool, qualified_name: str,
                                         display_name: Optional[str] = None, required: Optional[bool] = None,
                                         multiple: Optional[bool] = None, artifact_role: Optional[str] = None,
                                         anchor_guid: Optional[str] = None,
                                         additional_properties: Optional[dict] = None) -> str:
        """Create a PathSegmentAttribute and link it to its parent at `position`. Async version.

        The segment is created, then linked: to a DirectorySchemaType with AttributeForSchema
        (``parent_is_schema_type=True``), or to a directory segment with NestedSchemaAttribute. The link carries
        `position`, which orders the segments of one parent (Egeria's folder survey reads them in that order).
        If the link fails the segment exists unlinked; the error says so.

        Parameters
        ----------
        parent_guid : str
            The schema type or the parent directory segment.
        position : int
            1 or more.
        segment_type : str
            ``directory`` or ``file``.
        name_pattern : str
            Literal text with optional ``{name}`` or ``{name:regex}`` variables; one name, no ``/``.
        parent_is_schema_type : bool
            Which link to make (see above).
        qualified_name : str
            The unique name. Egeria's adopt action uses ``<schema type qualifiedName>::<path>``.
        display_name : str, optional
            Egeria's adopt action uses the name pattern.
        required, multiple, artifact_role, additional_properties : optional
            Sent only when given; Egeria reads a missing required as true and a missing multiple as false.
        anchor_guid : str, optional
            The element the segment is anchored to. Egeria's adopt action anchors every segment of a layout to its
            schema type (or, for a private layout, to the folder); pass that. Left out, the parent is the anchor.

        Returns
        -------
        str
            The GUID of the new segment.

        Raises
        ------
        PyegeriaInvalidParameterException
            Refused locally, before Egeria: no layout types on the platform, or a platform with the specification
            model (0583), whose survey ignores a template layout; a segment type other than directory
            or file; a position below 1; a name pattern with a '/' or an unclosed variable.
        PyegeriaAPIException
            Raised by the server when an issue arises in processing a valid request.
        """
        method = "create_path_segment"
        check_position(position, method)
        check_segment_type(segment_type, method)
        check_name_pattern(name_pattern, method)
        await async_refuse_template_layout(self, method)
        props = {"class": layout.PATH_SEGMENT_ATTRIBUTE_PROPERTIES, "typeName": layout.PATH_SEGMENT_ATTRIBUTE,
                 "qualifiedName": qualified_name, "displayName": display_name, "segmentType": segment_type,
                 "namePattern": name_pattern, "required": required, "multiple": multiple,
                 "artifactRole": artifact_role, "additionalProperties": additional_properties}
        body = {"class": "NewElementRequestBody", "isOwnAnchor": False,
                "anchorGUID": anchor_guid or parent_guid,
                "properties": {k: v for k, v in props.items() if v is not None}}
        guid = await self._layout_create(layout.SCHEMA_ATTRIBUTES, body, method,
                                         layout.PATH_SEGMENT_ATTRIBUTE_PROPERTIES)
        try:
            await self._layout_link_segment(parent_guid, guid, position, parent_is_schema_type, method)
        except Exception as error:
            logger.error(f"{method}: segment {guid} ({qualified_name}) was created but not linked to "
                         f"{parent_guid}: {error}")
            raise
        logger.info(f"Created PathSegmentAttribute {guid} at position {position} under {parent_guid}.")
        return guid

    @dynamic_catch
    def create_path_segment(self, parent_guid: str, position: int, segment_type: str, name_pattern: str, *,
                            parent_is_schema_type: bool, qualified_name: str, display_name: Optional[str] = None,
                            required: Optional[bool] = None, multiple: Optional[bool] = None,
                            artifact_role: Optional[str] = None, anchor_guid: Optional[str] = None,
                            additional_properties: Optional[dict] = None) -> str:
        """Create a PathSegmentAttribute and link it to its parent at `position`. See `_async_create_path_segment`."""
        return run_sync(self._async_create_path_segment(
            parent_guid, position, segment_type, name_pattern, parent_is_schema_type=parent_is_schema_type,
            qualified_name=qualified_name, display_name=display_name, required=required, multiple=multiple,
            artifact_role=artifact_role, anchor_guid=anchor_guid, additional_properties=additional_properties))

    @dynamic_catch
    async def _async_update_path_segment(self, segment_guid: str, *, segment_type: Optional[str] = None,
                                         name_pattern: Optional[str] = None, required: Optional[bool] = None,
                                         multiple: Optional[bool] = None, artifact_role: Optional[str] = None,
                                         display_name: Optional[str] = None,
                                         additional_properties: Optional[dict] = None,
                                         merge_update: bool = True) -> None:
        """Update a PathSegmentAttribute. Only the arguments given are sent. Async version. The position is on
        the link: change it with `set_segment_position`."""
        method = "update_path_segment"
        if segment_type is not None:
            check_segment_type(segment_type, method)
        if name_pattern is not None:
            check_name_pattern(name_pattern, method)
        await async_refuse_template_layout(self, method)
        props = {"class": layout.PATH_SEGMENT_ATTRIBUTE_PROPERTIES, "typeName": layout.PATH_SEGMENT_ATTRIBUTE,
                 "displayName": display_name, "segmentType": segment_type, "namePattern": name_pattern,
                 "required": required, "multiple": multiple, "artifactRole": artifact_role,
                 "additionalProperties": additional_properties}
        body = {"class": "UpdateElementRequestBody", "mergeUpdate": merge_update,
                "properties": {k: v for k, v in props.items() if v is not None}}
        payload = checked_body(body, method, request_class="UpdateElementRequestBody",
                               properties_classes={layout.PATH_SEGMENT_ATTRIBUTE_PROPERTIES}, required=True)
        await self._async_make_request("POST", e64_url(self.platform_url, self.view_server,
                                                       layout.SCHEMA_ATTRIBUTE_UPDATE,
                                                       schemaAttributeGUID=segment_guid), payload)

    @dynamic_catch
    def update_path_segment(self, segment_guid: str, *, segment_type: Optional[str] = None,
                            name_pattern: Optional[str] = None, required: Optional[bool] = None,
                            multiple: Optional[bool] = None, artifact_role: Optional[str] = None,
                            display_name: Optional[str] = None, additional_properties: Optional[dict] = None,
                            merge_update: bool = True) -> None:
        """Update a PathSegmentAttribute. See `_async_update_path_segment`."""
        return run_sync(self._async_update_path_segment(
            segment_guid, segment_type=segment_type, name_pattern=name_pattern, required=required,
            multiple=multiple, artifact_role=artifact_role, display_name=display_name,
            additional_properties=additional_properties, merge_update=merge_update))

    @dynamic_catch
    async def _async_set_segment_position(self, parent_guid: str, segment_guid: str, position: int, *,
                                          parent_is_schema_type: bool) -> None:
        """Move a segment to `position` among its parent's segments: the link is detached and made again with
        the new position (Schema Maker has no update for these links). Async version."""
        method = "set_segment_position"
        check_position(position, method)
        await async_refuse_template_layout(self, method)
        if parent_is_schema_type:
            path, guids = layout.ATTRIBUTE_FOR_SCHEMA_DETACH, {"schemaTypeGUID": parent_guid,
                                                               "nestedSchemaAttributeGUID": segment_guid}
        else:
            path, guids = layout.NESTED_SCHEMA_ATTRIBUTE_DETACH, {"schemaAttributeGUID": parent_guid,
                                                                  "nestedSchemaAttributeGUID": segment_guid}
        await self._async_make_request("POST", e64_url(self.platform_url, self.view_server, path, **guids), None)
        await self._layout_link_segment(parent_guid, segment_guid, position, parent_is_schema_type, method)

    @dynamic_catch
    def set_segment_position(self, parent_guid: str, segment_guid: str, position: int, *,
                             parent_is_schema_type: bool) -> None:
        """Move a segment to `position` among its parent's segments. See `_async_set_segment_position`."""
        return run_sync(self._async_set_segment_position(parent_guid, segment_guid, position,
                                                         parent_is_schema_type=parent_is_schema_type))

    @dynamic_catch
    async def _async_link_path_segment(self, parent_guid: str, segment_guid: str, position: int, *,
                                       parent_is_schema_type: bool) -> bool:
        """Link an EXISTING PathSegmentAttribute under its parent at `position`, once only. Async version.

        The link is the one `create_path_segment` makes: AttributeForSchema to a DirectorySchemaType
        (``parent_is_schema_type=True``), or NestedSchemaAttribute to a directory segment. Use it to finish a
        segment that was created but never linked (`create_path_segment` reports that case and leaves the segment).

        Once only: if the segment is already linked to this parent by that relationship, nothing is sent and the
        existing link keeps its position (move it with `set_segment_position`). A segment already linked to ANOTHER
        parent (by AttributeForSchema or NestedSchemaAttribute) is refused: a segment has one parent in a layout.

        The check and the link are two requests, not one atomic step: two callers linking the same segment at the
        same time can both find it unlinked. The caller serialises its own calls (one writer per layout).

        Parameters
        ----------
        parent_guid : str
            The DirectorySchemaType, or the parent directory segment (a PathSegmentAttribute).
        segment_guid : str
            The PathSegmentAttribute to link.
        position : int
            1 or more.
        parent_is_schema_type : bool
            Which link to make (see above).

        Returns
        -------
        bool
            True when the link was made; False when it was already there.

        Raises
        ------
        PyegeriaInvalidParameterException
            Refused before anything is written: no layout types on the platform; a position below 1; a blank GUID
            or the same GUID twice; a parent or segment that Egeria does not have, or that is not of the type the
            link needs (a DirectorySchemaType or a PathSegmentAttribute parent, a PathSegmentAttribute segment); a
            segment already linked under another parent.
        PyegeriaAPIException
            Raised by the server when an issue arises in processing a valid request.
        """
        method = "link_path_segment"
        check_position(position, method)
        for label, value in (("parent_guid", parent_guid), ("segment_guid", segment_guid)):
            if not isinstance(value, str) or not value.strip():
                refuse(method, f"{method}: {label} must be a GUID, not {value!r}.")
        if _plain_guid(parent_guid) == _plain_guid(segment_guid):
            refuse(method, f"{method}: a segment cannot be linked under itself ({segment_guid}).")
        await async_refuse_template_layout(self, method)
        if parent_is_schema_type:
            parent_type, parent_path, parent_key = (layout.DIRECTORY_SCHEMA_TYPE, layout.SCHEMA_TYPE_RETRIEVE,
                                                    "schemaTypeGUID")
            relationship = layout.ATTRIBUTE_FOR_SCHEMA
        else:
            parent_type, parent_path, parent_key = (layout.PATH_SEGMENT_ATTRIBUTE, layout.SCHEMA_ATTRIBUTE_RETRIEVE,
                                                    "schemaAttributeGUID")
            relationship = layout.NESTED_SCHEMA_ATTRIBUTE
        for role, guid, wanted, path, key in (("parent", parent_guid, parent_type, parent_path, parent_key),
                                              ("segment", segment_guid, layout.PATH_SEGMENT_ATTRIBUTE,
                                               layout.SCHEMA_ATTRIBUTE_RETRIEVE, "schemaAttributeGUID")):
            element = await dl.async_retrieve(self, path, graph_query_depth=0, **{key: guid})
            if element is None:
                refuse(method, f"{method}: the {role} {guid} was not found.")
            if not dl.is_type(element, wanted):
                refuse(method, f"{method}: the {role} {guid} is a {dl.element_type(element) or 'element of no type'}, "
                               f"not a {wanted}.")
        here, elsewhere = False, []                # the segment's own parent links: end 1 of either relationship
        for rel in (layout.ATTRIBUTE_FOR_SCHEMA, layout.NESTED_SCHEMA_ATTRIBUTE):
            for parent in await dl.async_related(self, segment_guid, rel, start_at_end=2):
                same = rel == relationship and _plain_guid(dl.element_guid(parent) or "") == _plain_guid(parent_guid)
                if same:
                    here = True
                else:
                    elsewhere.append(f"{dl.element_guid(parent)} ({rel})")
        if elsewhere:
            refuse(method, f"{method}: segment {segment_guid} is already linked under {', '.join(elsewhere)}; a "
                           f"segment has one parent. Nothing was sent.")
        if here:
            logger.info(f"{method}: segment {segment_guid} is already linked to {parent_guid} by {relationship}; "
                        f"nothing was sent.")
            return False
        await self._layout_link_segment(parent_guid, segment_guid, position, parent_is_schema_type, method)
        logger.info(f"Linked PathSegmentAttribute {segment_guid} at position {position} under {parent_guid}.")
        return True

    @dynamic_catch
    def link_path_segment(self, parent_guid: str, segment_guid: str, position: int, *,
                          parent_is_schema_type: bool) -> bool:
        """Link an existing PathSegmentAttribute under its parent, once only. See `_async_link_path_segment`."""
        return run_sync(self._async_link_path_segment(parent_guid, segment_guid, position,
                                                      parent_is_schema_type=parent_is_schema_type))

    @dynamic_catch
    async def _async_get_directory_layout(self, schema_type: str, *, include_guids: bool = True) -> dict:
        """A directory layout as a plain ordered dict (see pyegeria.core.directory_layout). Async version.

        Parameters
        ----------
        schema_type : str
            The DirectorySchemaType's GUID (plain or type-prefixed) or its qualifiedName.
        include_guids : bool, default True
            False leaves every GUID out, for an export that does not depend on the platform.

        Returns
        -------
        dict
            ``{"schemaType", "rule", "segments"}``. "rule" is the LayoutStandardRule that is ImplementedBy this
            schema type (the first by qualifiedName if there are several), or None.
        """
        method = "get_directory_layout"
        await async_require_layout_types(self, method)
        element = await self._layout_resolve_schema_type(schema_type, method)
        guid = dl.element_guid(element)
        rules = [e for e in await dl.async_related(self, guid, layout.IMPLEMENTED_BY, start_at_end=2)
                 if dl.is_type(e, layout.LAYOUT_STANDARD_RULE)]
        rules.sort(key=lambda e: dl.element_properties(e).get("qualifiedName") or "")
        segments = await dl.async_segment_tree(self, guid, layout.ATTRIBUTE_FOR_SCHEMA, include_guids)
        return dl.layout_dict(element, segments, rules[0] if rules else None, include_guids=include_guids)

    @dynamic_catch
    def get_directory_layout(self, schema_type: str, *, include_guids: bool = True) -> dict:
        """A directory layout as a plain ordered dict. See `_async_get_directory_layout`."""
        return run_sync(self._async_get_directory_layout(schema_type, include_guids=include_guids))

    @dynamic_catch
    async def _async_get_folder_layout(self, folder_guid: str, *, include_guids: bool = True) -> Optional[dict]:
        """The layout a folder is bound to, with the binding, as Egeria's folder survey finds it: the folder's own
        DirectorySchemaType (Schema) first, otherwise the one its LayoutStandardRule (GovernedBy) is ImplementedBy.
        None when the folder has neither. Async version.

        Returns
        -------
        dict | None
            ``{"schemaType", "rule", "binding", "segments"}``; "binding" lists the links found, each
            ``{"folderGuid", "folderQualifiedName", "via"}``.
        """
        method = "get_folder_layout"
        await async_require_layout_types(self, method)
        own = [e for e in await dl.async_related(self, folder_guid, layout.SCHEMA)
               if dl.is_type(e, layout.DIRECTORY_SCHEMA_TYPE)]
        rules = [e for e in await dl.async_related(self, folder_guid, layout.GOVERNED_BY, start_at_end=0)
                 if dl.is_type(e, layout.LAYOUT_STANDARD_RULE)]
        rules.sort(key=lambda e: dl.element_properties(e).get("qualifiedName") or "")
        rule = rules[0] if rules else None
        schema_type = own[0] if own else None
        if schema_type is None and rule is not None:
            shared = [e for e in await dl.async_related(self, dl.element_guid(rule), layout.IMPLEMENTED_BY)
                      if dl.is_type(e, layout.DIRECTORY_SCHEMA_TYPE)]
            schema_type = shared[0] if shared else None
        if schema_type is None:
            return None
        folder = await dl.async_retrieve(self, layout.ELEMENT_BY_GUID, graph_query_depth=0,
                                         elementGUID=folder_guid)
        folder_qn = dl.element_properties(folder).get("qualifiedName") if folder else None
        binding = []
        for via, present in ((layout.SCHEMA, bool(own)), (layout.GOVERNED_BY, rule is not None)):
            if present:
                entry = {"folderGuid": folder_guid, "folderQualifiedName": folder_qn, "via": via}
                binding.append({k: v for k, v in entry.items() if v is not None})
        segments = await dl.async_segment_tree(self, dl.element_guid(schema_type), layout.ATTRIBUTE_FOR_SCHEMA,
                                               include_guids)
        return dl.layout_dict(schema_type, segments, rule, binding, include_guids=include_guids)

    @dynamic_catch
    def get_folder_layout(self, folder_guid: str, *, include_guids: bool = True) -> Optional[dict]:
        """The layout a folder is bound to, with the binding. See `_async_get_folder_layout`."""
        return run_sync(self._async_get_folder_layout(folder_guid, include_guids=include_guids))

    @dynamic_catch
    async def _async_find_directory_layouts(self, search_string: str = "*", start_from: int = 0,
                                            page_size: int = 100) -> list[dict]:
        """The DirectorySchemaTypes whose properties match `search_string`, each as the "schemaType" part of the
        layout dict (without segments). An empty list when none match. Async version."""
        method = "find_directory_layouts"
        await async_require_layout_types(self, method)
        body = {"class": "SearchStringRequestBody", "searchString": None if search_string in ("*", "") else search_string,
                "metadataElementTypeName": layout.DIRECTORY_SCHEMA_TYPE, "startFrom": start_from,
                "pageSize": page_size}
        body = {k: v for k, v in body.items() if v is not None}
        try:
            response = await self._async_make_request(
                "POST", e64_url(self.platform_url, self.view_server, layout.SCHEMA_TYPES_BY_SEARCH_STRING), body)
        except PyegeriaNotFoundException:
            return []
        return [dl.schema_type_dict(e) for e in (response.json() or {}).get(layout.ROOT_ELEMENTS_LIST_KEY) or []
                if dl.is_type(e, layout.DIRECTORY_SCHEMA_TYPE)]

    @dynamic_catch
    def find_directory_layouts(self, search_string: str = "*", start_from: int = 0,
                               page_size: int = 100) -> list[dict]:
        """The DirectorySchemaTypes whose properties match `search_string`. See `_async_find_directory_layouts`."""
        return run_sync(self._async_find_directory_layouts(search_string, start_from, page_size))
