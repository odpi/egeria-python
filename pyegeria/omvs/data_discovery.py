"""
PDX-License-Identifier: Apache-2.0
Copyright Contributors to the ODPi Egeria project.

This module contains the Data Discovery View Service client.
"""

from pyegeria.core._no_password import NO_PASSWORD, carried_password, password_as_given, resolve_password
import asyncio
from typing import Optional

from typing import Unpack
from pyegeria.core.request_filters import GetFilters, ListFilters, SearchFilters
from pyegeria.core._server_client import ServerClient
from pyegeria.core._globals import NO_ELEMENTS_FOUND
from pyegeria.models import (
    NewElementRequestBody,
    NewAnnotationRequestBody,
    DeleteElementRequestBody,
    UpdateElementRequestBody,
    TemplateRequestBody,
    FilterRequestBody,
    ResultsRequestBody,
    SearchStringRequestBody,
    GetRequestBody,
    NewRelationshipRequestBody,
    DeleteRelationshipRequestBody,
    AnnotationProperties,
)
from pyegeria.view.output_formatter import (
    generate_output,
    populate_common_columns,
    overlay_additional_values,
)
from pyegeria.core.utils import dynamic_catch, is_guid_reference
from pyegeria.core.egeria_6_4_bodies import e64_url, refuse, check_unbound_request_keys
from pyegeria.core import directory_layout as dl
from pyegeria.core import egeria_layout_names as layout
from pyegeria.core._exceptions import PyegeriaNotFoundException
from pyegeria.core.egeria_layout_gate import async_require_layout_types
from pyegeria.core.async_runner import run_sync




class DataDiscovery(ServerClient):
    """
    Client for the Data Discovery View Service.

    The Data Discovery View Service provides methods to manage annotations and analysis reports.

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
        self.url_marker = "data-discovery"

    def _extract_annotation_properties(self, element: dict, columns_struct: dict) -> dict:
        col_data = populate_common_columns(element, columns_struct)
        props = element.get("properties", {})
        overlay_additional_values(col_data, props)
        return col_data

    def _generate_annotation_output(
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
            element_type_name=element_type_name or "Annotation",
            output_format=output_format,
            report_spec=report_spec,
            extract_properties_func=self._extract_annotation_properties,
            **kwargs,
        )

    def _annotation_request_body(self, body: dict | NewElementRequestBody,
                                 described_element_guid: Optional[str]) -> NewElementRequestBody:
        """The validated body for create_annotation (see its docstring)."""
        method = "create_annotation"
        if described_element_guid is not None and not (isinstance(described_element_guid, str)
                                                         and described_element_guid.strip()):
            refuse(method, f"{method}: described_element_guid must be a non-blank GUID string.")
        if isinstance(body, NewElementRequestBody):
            data = body.model_dump(mode="json", by_alias=True, exclude_none=True)
        elif isinstance(body, dict):
            data = dict(body)
        else:
            refuse(method, f"{method} takes a dict, a NewElementRequestBody or a NewAnnotationRequestBody, "
                           f"not a {type(body).__name__}.")
        if described_element_guid is not None:
            held = data.get("describedElementGUID")
            if held is not None and held != described_element_guid:
                refuse(method, f"{method}: the body describes element {held} but described_element_guid is "
                               f"{described_element_guid}; give one of them.")
            data["describedElementGUID"] = described_element_guid
            if data.get("class") in (None, "NewElementRequestBody"):
                data["class"] = "NewAnnotationRequestBody"
        request_class = data.get("class")
        if request_class not in ("NewElementRequestBody", "NewAnnotationRequestBody"):
            refuse(method, f"{method} sends a NewElementRequestBody or a NewAnnotationRequestBody, "
                           f"not a {request_class!r}.")
        check_unbound_request_keys(data, request_class, method)
        model = NewAnnotationRequestBody if request_class == "NewAnnotationRequestBody" else NewElementRequestBody
        return self._validate_body(model.model_validate, data)

    @dynamic_catch
    async def _async_create_annotation(self, body: dict | NewElementRequestBody,
                                       described_element_guid: Optional[str] = None) -> str:
        """Create an annotation. Async version.

        Parameters
        ----------
        body : dict | NewElementRequestBody | NewAnnotationRequestBody
            The properties for the annotation, and where it goes.
        described_element_guid : str, optional
            The element the annotation describes, for example a column inside the table a survey report
            describes. When given, the body is sent as a NewAnnotationRequestBody carrying it as
            describedElementGUID. A body may also carry describedElementGUID itself, as a
            NewAnnotationRequestBody.

        Returns
        -------
        str
            The unique identifier of the annotation: a new one, or, on Egeria 6.4 with odpi/egeria #9499, an
            existing one that was reused (see Notes).

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors. A dict body with a key its
            class does not read (for example describedElementGUID in a NewElementRequestBody) is refused before
            anything is sent, and so is a described_element_guid that differs from the body's own.

        Notes
        -----
        On Egeria 6.4 with odpi/egeria #9499, an annotation added to a survey report (parentGUID is the
        report and parentRelationshipTypeName is ReportedAnnotation) follows the survey framework's rules
        (AnnotationHandler.createOrReuseAnnotation, line 195 on at odpi/egeria b66fa79c, #9500):

        - An existing annotation that describes the same element, of the same type, with the same annotationType
          and annotationSubject, is updated with the properties given (merged; it keeps its qualifiedName), linked
          to the report, and its GUID is returned.
        - If none matches and the new annotation has an annotationSubject, the oldest annotation of the same type
          and annotationType that has no annotationSubject is adopted the same way (it was written before
          annotations recorded their subject).
        - measurementTime defaults to now and measurementState to "measured".
        - Before #9500 (odpi/egeria #9499 to #9500) the match was the same properties class and the same
          properties instead.
        - A new annotation is anchored to the element the report describes, not to anchorGUID. anchorGUID is
          used only when the report describes no element.
        - describedElementGUID defaults to that element.
        - A parent that is not a SurveyReport is refused by Egeria.

        An older platform reads the body as a NewElementRequestBody and ignores describedElementGUID.

        Sample JSON body:
        ```json
        {
          "class" : "NewAnnotationRequestBody",
          "parentGUID": "add survey report guid here",
          "parentRelationshipTypeName": "ReportedAnnotation",
          "describedElementGUID": "add guid of the element the annotation describes here",
          "properties": {
            "class" : "AnnotationProperties",
            "typeName" : "Annotation",
            "qualifiedName": "add unique name here",
            "displayName": "add short name here",
            "description": "add description here"
          }
        }
        ```
        """
        validated = self._annotation_request_body(body, described_element_guid)
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations"
        return await self._async_create_element_body_request(url, "AnnotationProperties", validated)

    def create_annotation(self, body: dict | NewElementRequestBody,
                          described_element_guid: Optional[str] = None) -> str:
        """Create an annotation.

        Parameters
        ----------
        body : dict | NewElementRequestBody | NewAnnotationRequestBody
            The properties for the annotation, and where it goes.
        described_element_guid : str, optional
            The element the annotation describes, for example a column inside the table a survey report
            describes. When given, the body is sent as a NewAnnotationRequestBody carrying it as
            describedElementGUID. A body may also carry describedElementGUID itself, as a
            NewAnnotationRequestBody.

        Returns
        -------
        str
            The unique identifier of the annotation: a new one, or, on Egeria 6.4 with odpi/egeria #9499, an
            existing one that was reused (see Notes).

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors. A dict body with a key its
            class does not read (for example describedElementGUID in a NewElementRequestBody) is refused before
            anything is sent, and so is a described_element_guid that differs from the body's own.

        Notes
        -----
        On Egeria 6.4 with odpi/egeria #9499, an annotation added to a survey report (parentGUID is the
        report and parentRelationshipTypeName is ReportedAnnotation) follows the survey framework's rules
        (AnnotationHandler.createOrReuseAnnotation, line 195 on at odpi/egeria b66fa79c, #9500):

        - An existing annotation that describes the same element, of the same type, with the same annotationType
          and annotationSubject, is updated with the properties given (merged; it keeps its qualifiedName), linked
          to the report, and its GUID is returned.
        - If none matches and the new annotation has an annotationSubject, the oldest annotation of the same type
          and annotationType that has no annotationSubject is adopted the same way (it was written before
          annotations recorded their subject).
        - measurementTime defaults to now and measurementState to "measured".
        - Before #9500 (odpi/egeria #9499 to #9500) the match was the same properties class and the same
          properties instead.
        - A new annotation is anchored to the element the report describes, not to anchorGUID. anchorGUID is
          used only when the report describes no element.
        - describedElementGUID defaults to that element.
        - A parent that is not a SurveyReport is refused by Egeria.

        An older platform reads the body as a NewElementRequestBody and ignores describedElementGUID.

        Sample JSON body:
        ```json
        {
          "class" : "NewAnnotationRequestBody",
          "parentGUID": "add survey report guid here",
          "parentRelationshipTypeName": "ReportedAnnotation",
          "describedElementGUID": "add guid of the element the annotation describes here",
          "properties": {
            "class" : "AnnotationProperties",
            "typeName" : "Annotation",
            "qualifiedName": "add unique name here",
            "displayName": "add short name here",
            "description": "add description here"
          }
        }
        ```
        """
        return run_sync(self._async_create_annotation(body, described_element_guid))

    @dynamic_catch
    async def _async_create_annotation_from_template(self, body: dict | TemplateRequestBody) -> str:
        """Create an annotation from a template. Async version.

        Parameters
        ----------
        body : dict | TemplateRequestBody
            The properties for the new annotation, including the template GUID.

        Returns
        -------
        str
            The unique identifier of the newly created annotation.

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        Sample JSON body:
        ```json
        {
          "class" : "TemplateRequestBody",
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
          }
        }
        ```
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/from-template"
        return await self._async_create_element_from_template(url, body)

    def create_annotation_from_template(self, body: dict | TemplateRequestBody) -> str:
        """Create an annotation from a template.

        Parameters
        ----------
        body : dict | TemplateRequestBody
            The properties for the new annotation, including the template GUID.

        Returns
        -------
        str
            The unique identifier of the newly created annotation.

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        Sample JSON body:
        ```json
        {
          "class" : "TemplateRequestBody",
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
          }
        }
        ```
        """
        return run_sync(self._async_create_annotation_from_template(body))

    @dynamic_catch
    async def _async_update_annotation(
        self, annotation_guid: str, body: dict | UpdateElementRequestBody
    ) -> None:
        """Update an annotation. Async version.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        body : dict | UpdateElementRequestBody
            The properties to update.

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
          "class" : "UpdateElementRequestBody",
          "mergeUpdate": true,
          "properties": {
            "class" : "AnnotationProperties",
            "displayName": "Updated Name"
          }
        }
        ```
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/{annotation_guid}/update"
        await self._async_update_element_body_request(url, body=body)

    def update_annotation(self, annotation_guid: str, body: dict | UpdateElementRequestBody) -> None:
        """Update an annotation.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        body : dict | UpdateElementRequestBody
            The properties to update.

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
          "class" : "UpdateElementRequestBody",
          "mergeUpdate": true,
          "properties": {
            "class" : "AnnotationProperties",
            "displayName": "Updated Name"
          }
        }
        ```
        """
        run_sync(self._async_update_annotation(annotation_guid, body))

    async def _async_attach_annotation_to_report(
        self,
        survey_report_guid: str,
        annotation_guid: str,
        body: dict | NewRelationshipRequestBody,
    ) -> str | None:
        """Link an annotation to its survey report. Async version.

        Parameters
        ----------
        survey_report_guid : str
            The unique identifier of the survey report.
        annotation_guid : str
            The unique identifier of the annotation.
        body : dict | NewRelationshipRequestBody
            The properties for the relationship.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/survey-reports/{survey_report_guid}/new-annotations/{annotation_guid}/attach"
        return await self._async_new_relationship_request(url, ["ReportedAnnotationProperties"], body)

    def attach_annotation_to_report(
        self,
        survey_report_guid: str,
        annotation_guid: str,
        body: dict | NewRelationshipRequestBody,
    ) -> str | None:
        """Link an annotation to its survey report.

        Parameters
        ----------
        survey_report_guid : str
            The unique identifier of the survey report.
        annotation_guid : str
            The unique identifier of the annotation.
        body : dict | NewRelationshipRequestBody
            The properties for the relationship.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.
        """
        return run_sync(
            self._async_attach_annotation_to_report(survey_report_guid, annotation_guid, body)
        )

    async def _async_detach_annotation_from_report(
        self,
        survey_report_guid: str,
        annotation_guid: str,
        body: dict | DeleteRelationshipRequestBody,
    ) -> None:
        """Detach an annotation from its survey report. Async version.

        Parameters
        ----------
        survey_report_guid : str
            The unique identifier of the survey report.
        annotation_guid : str
            The unique identifier of the annotation.
        body : dict | DeleteRelationshipRequestBody
            The properties for the relationship deletion.

        Returns
        -------
        None
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/survey-reports/{survey_report_guid}/new-annotations/{annotation_guid}/detach"
        await self._async_delete_relationship_request(url, body)

    def detach_annotation_from_report(
        self,
        survey_report_guid: str,
        annotation_guid: str,
        body: dict | DeleteRelationshipRequestBody,
    ) -> None:
        """Detach an annotation from its survey report.

        Parameters
        ----------
        survey_report_guid : str
            The unique identifier of the survey report.
        annotation_guid : str
            The unique identifier of the annotation.
        body : dict | DeleteRelationshipRequestBody
            The properties for the relationship deletion.

        Returns
        -------
        None
        """
        run_sync(
            self._async_detach_annotation_from_report(survey_report_guid, annotation_guid, body)
        )

    async def _async_link_annotation_to_described_element(
        self,
        annotation_guid: str,
        element_guid: str,
        body: dict | NewRelationshipRequestBody,
    ) -> str | None:
        """Link an annotation to the element it describes. Async version.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        element_guid : str
            The unique identifier of the described element.
        body : dict | NewRelationshipRequestBody
            The properties for the relationship.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/elements/{element_guid}/associated-annotations/{annotation_guid}/attach"
        return await self._async_new_relationship_request(url, ["AssociatedAnnotationProperties"], body)

    def link_annotation_to_described_element(
        self,
        annotation_guid: str,
        element_guid: str,
        body: dict | NewRelationshipRequestBody,
    ) -> str | None:
        """Link an annotation to the element it describes.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        element_guid : str
            The unique identifier of the described element.
        body : dict | NewRelationshipRequestBody
            The properties for the relationship.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.
        """
        return run_sync(
            self._async_link_annotation_to_described_element(annotation_guid, element_guid, body)
        )

    @dynamic_catch
    async def _async_detach_annotation_from_described_element(
        self,
        annotation_guid: str,
        element_guid: str,
        body: dict | DeleteRelationshipRequestBody,
    ) -> None:
        """Detach an annotation from the element it describes. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/elements/{element_guid}/associated-annotations/{annotation_guid}/detach"
        await self._async_delete_relationship_request(url, body)

    def detach_annotation_from_described_element(
        self,
        annotation_guid: str,
        element_guid: str,
        body: dict | DeleteRelationshipRequestBody,
    ) -> None:
        """Detach an annotation from the element it describes."""
        run_sync(
            self._async_detach_annotation_from_described_element(annotation_guid, element_guid, body)
        )

    async def _async_link_annotation_to_its_predecessor(
        self,
        annotation_guid: str,
        predecessor_guid: str,
        body: dict | NewRelationshipRequestBody,
    ) -> str | None:
        """Link an annotation to its predecessor. Async version.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        predecessor_guid : str
            The unique identifier of the predecessor annotation.
        body : dict | NewRelationshipRequestBody
            The properties for the relationship.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/{predecessor_guid}/later-annotations/{annotation_guid}/attach"
        return await self._async_new_relationship_request(url, ["AnnotationExtensionProperties"], body)

    def link_annotation_to_its_predecessor(
        self,
        annotation_guid: str,
        predecessor_guid: str,
        body: dict | NewRelationshipRequestBody,
    ) -> str | None:
        """Link an annotation to its predecessor.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        predecessor_guid : str
            The unique identifier of the predecessor annotation.
        body : dict | NewRelationshipRequestBody
            The properties for the relationship.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.
        """
        return run_sync(
            self._async_link_annotation_to_its_predecessor(annotation_guid, predecessor_guid, body)
        )

    async def _async_detach_annotation_from_its_predecessor(
        self,
        annotation_guid: str,
        predecessor_guid: str,
        body: dict | DeleteRelationshipRequestBody,
    ) -> None:
        """Detach an annotation from its predecessor. Async version.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        predecessor_guid : str
            The unique identifier of the predecessor annotation.
        body : dict | DeleteRelationshipRequestBody
            The properties for the relationship deletion.

        Returns
        -------
        None
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/{predecessor_guid}/later-annotations/{annotation_guid}/detach"
        await self._async_delete_relationship_request(url, body)

    def detach_annotation_from_its_predecessor(
        self,
        annotation_guid: str,
        predecessor_guid: str,
        body: dict | DeleteRelationshipRequestBody,
    ) -> None:
        """Detach an annotation from its predecessor.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        predecessor_guid : str
            The unique identifier of the predecessor annotation.
        body : dict | DeleteRelationshipRequestBody
            The properties for the relationship deletion.

        Returns
        -------
        None
        """
        run_sync(
            self._async_detach_annotation_from_its_predecessor(annotation_guid, predecessor_guid, body)
        )

    async def _async_link_resource_profile_data(
        self,
        annotation_guid: str,
        element_guid: str,
        body: dict | NewRelationshipRequestBody,
    ) -> str | None:
        """Link resource profile data to an annotation. Async version.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        element_guid : str
            The unique identifier of the resource profile data element.
        body : dict | NewRelationshipRequestBody
            The properties for the relationship.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/{annotation_guid}/resource-profile-data-assets/{element_guid}/attach"
        return await self._async_new_relationship_request(url, ["ResourceProfileDataProperties"], body)

    def link_resource_profile_data(
        self,
        annotation_guid: str,
        element_guid: str,
        body: dict | NewRelationshipRequestBody,
    ) -> str | None:
        """Link resource profile data to an annotation.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        element_guid : str
            The unique identifier of the resource profile data element.
        body : dict | NewRelationshipRequestBody
            The properties for the relationship.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.
        """
        return run_sync(
            self._async_link_resource_profile_data(annotation_guid, element_guid, body)
        )

    async def _async_detach_resource_profile_data(
        self,
        annotation_guid: str,
        element_guid: str,
        body: dict | DeleteRelationshipRequestBody,
    ) -> None:
        """Detach resource profile data from an annotation. Async version.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        element_guid : str
            The unique identifier of the resource profile data element.
        body : dict | DeleteRelationshipRequestBody
            The properties for the relationship deletion.

        Returns
        -------
        None
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/{annotation_guid}/resource-profile-data-assets/{element_guid}/detach"
        await self._async_delete_relationship_request(url, body)

    def detach_resource_profile_data(
        self,
        annotation_guid: str,
        element_guid: str,
        body: dict | DeleteRelationshipRequestBody,
    ) -> None:
        """Detach resource profile data from an annotation.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        element_guid : str
            The unique identifier of the resource profile data element.
        body : dict | DeleteRelationshipRequestBody
            The properties for the relationship deletion.

        Returns
        -------
        None
        """
        run_sync(
            self._async_detach_resource_profile_data(annotation_guid, element_guid, body)
        )

    async def _async_link_annotation_match(
        self,
        annotation_guid: str,
        element_guid: str,
        body: dict | NewRelationshipRequestBody,
    ) -> str | None:
        """Link an annotation match. Async version.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        element_guid : str
            The unique identifier of the matched element.
        body : dict | NewRelationshipRequestBody
            The properties for the relationship.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/{annotation_guid}/matched-elements/{element_guid}/attach"
        return await self._async_new_relationship_request(url, ["AnnotationMatchProperties"], body)

    def link_annotation_match(
        self,
        annotation_guid: str,
        element_guid: str,
        body: dict | NewRelationshipRequestBody,
    ) -> str | None:
        """Link an annotation match.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        element_guid : str
            The unique identifier of the matched element.
        body : dict | NewRelationshipRequestBody
            The properties for the relationship.

        Returns
        -------
        str | None
            The GUID of the new relationship, or None if the server did not return one.
        """
        return run_sync(
            self._async_link_annotation_match(annotation_guid, element_guid, body)
        )

    async def _async_detach_annotation_match(
        self,
        annotation_guid: str,
        element_guid: str,
        body: dict | DeleteRelationshipRequestBody,
    ) -> None:
        """Detach an annotation match. Async version.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        element_guid : str
            The unique identifier of the matched element.
        body : dict | DeleteRelationshipRequestBody
            The properties for the relationship deletion.

        Returns
        -------
        None
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/{annotation_guid}/matched-elements/{element_guid}/detach"
        await self._async_delete_relationship_request(url, body)

    def detach_annotation_match(
        self,
        annotation_guid: str,
        element_guid: str,
        body: dict | DeleteRelationshipRequestBody,
    ) -> None:
        """Detach an annotation match.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        element_guid : str
            The unique identifier of the matched element.
        body : dict | DeleteRelationshipRequestBody
            The properties for the relationship deletion.

        Returns
        -------
        None
        """
        run_sync(
            self._async_detach_annotation_match(annotation_guid, element_guid, body)
        )

    @dynamic_catch
    async def _async_delete_annotation(
        self, annotation_guid: str, body: Optional[dict | DeleteElementRequestBody] = None
    ) -> None:
        """Delete an annotation. Async version.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        body : dict | DeleteElementRequestBody, optional
            The request body for the delete operation.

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
          "class" : "DeleteElementRequestBody",
          "cascadedDelete" : false
        }
        ```
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/{annotation_guid}/delete"
        await self._async_delete_element_request(url, body)

    def delete_annotation(self, annotation_guid: str, body: Optional[dict | DeleteElementRequestBody] = None) -> None:
        """Delete an annotation.

        Parameters
        ----------
        annotation_guid : str
            The unique identifier of the annotation.
        body : dict | DeleteElementRequestBody, optional
            The request body for the delete operation.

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
          "class" : "DeleteElementRequestBody",
          "cascadedDelete" : false
        }
        ```
        """
        run_sync(self._async_delete_annotation(annotation_guid, body))

    @dynamic_catch
    async def _async_get_annotations_by_name(
        self,
        name: Optional[str] = None,
        classification_names: Optional[list[str]] = None,
        body: Optional[dict | FilterRequestBody] = None,
        start_from: int = 0,
        page_size: int = 0,
        graph_query_depth: int = 3, output_format: str = "JSON",
        report_spec: str | dict = "Annotations",
        **kwargs: Unpack[ListFilters],
    ) -> list | str:
        """Get annotations by name. Async version.

        Parameters
        ----------
        name : str, optional
            The string to find in the properties.
        classification_names : list[str], optional
            The list of classification names to filter by.
        body : dict | FilterRequestBody, optional
            The request body for the search.
        start_from : int, optional
            The starting index for paged results.
        page_size : int, optional
            The maximum number of results to return.
        output_format : str, optional
            The desired output format.
        report_spec : str | dict, optional
            The desired output columns/fields to include.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        list | str
            The list of matching annotations or a message if none found.

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        Sample JSON body:
        ```json
        {
          "class" : "FilterRequestBody",
          "filter" : "AnnotationName",
          "startFrom": 0,
          "pageSize": 10
        }
        ```
        """
        if name is None and "filter_string" in kwargs:
            name = kwargs.pop("filter_string")

        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/by-name"
        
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

        return await self._async_get_name_request(url, _type="Annotation", _gen_output=self._generate_annotation_output,
                                                   filter_string=name, **params)

    def get_annotations_by_name(
        self,
        name: Optional[str] = None,
        classification_names: Optional[list[str]] = None,
        body: Optional[dict | FilterRequestBody] = None,
        start_from: int = 0,
        page_size: int = 0,
        graph_query_depth: int = 3, output_format: str = "JSON",
        report_spec: str | dict = "Annotations",
        **kwargs: Unpack[ListFilters],
    ) -> list | str:
        """Get annotations by name.

        Parameters
        ----------
        name : str, optional
            The string to find in the properties.
        classification_names : list[str], optional
            The list of classification names to filter by.
        body : dict | FilterRequestBody, optional
            The request body for the search.
        start_from : int, optional
            The starting index for paged results.
        page_size : int, optional
            The maximum number of results to return.
        output_format : str, optional
            The desired output format.
        report_spec : str | dict, optional
            The desired output columns/fields to include.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        list | str
            The list of matching annotations or a message if none found.

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        Sample JSON body:
        ```json
        {
          "class" : "FilterRequestBody",
          "filter" : "AnnotationName",
          "startFrom": 0,
          "pageSize": 10
        }
        ```
        """
        return run_sync(
            self._async_get_annotations_by_name(
                name=name,
                classification_names=classification_names,
                body=body,
                start_from=start_from,
                page_size=page_size,
                graph_query_depth=graph_query_depth,
                output_format=output_format,
                report_spec=report_spec,
                **kwargs,
            )
        )

    @dynamic_catch
    async def _async_get_annotations_by_analysis_step(
        self,
        analysis_step: str,
        body: Optional[dict | FilterRequestBody] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: str | dict = "Annotations",
        **kwargs: Unpack[ListFilters],
    ) -> str | list[dict]:
        """Get annotations by analysis step. Async version.

        Notes
        -----
        Sample JSON body:
        ```json
        {
          "class" : "FilterRequestBody",
          "filter" : "AnalysisStepName",
          "startFrom": 0,
          "pageSize": 10
        }
        ```

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/by-analysis-step"
        return await self._async_get_name_request(
            url,
            _type="Annotation",
            _gen_output=self._generate_annotation_output,
            start_from=start_from,
            page_size=page_size,
            output_format=output_format,
            report_spec=report_spec,
            body=body,
            **{"filter_string": analysis_step, **kwargs},
        )

    def get_annotations_by_analysis_step(
        self,
        analysis_step: str,
        body: Optional[dict | FilterRequestBody] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: str | dict = "Annotations",
        **kwargs: Unpack[ListFilters],
    ) -> str | list[dict]:
        """Get annotations by analysis step.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).
        """
        return run_sync(
            self._async_get_annotations_by_analysis_step(
                analysis_step, body, start_from, page_size, output_format, report_spec, **kwargs
            )
        )

    @dynamic_catch
    async def _async_get_annotations_by_annotation_type(
        self,
        annotation_type: str,
        body: Optional[dict | FilterRequestBody] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: str | dict = "Annotations",
        **kwargs: Unpack[ListFilters],
    ) -> str | list[dict]:
        """Get annotations by annotation type. Async version.

        Notes
        -----
        Sample JSON body:
        ```json
        {
          "class" : "FilterRequestBody",
          "filter" : "AnnotationTypeName",
          "startFrom": 0,
          "pageSize": 10
        }
        ```

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/by-annotation-type"
        return await self._async_get_name_request(
            url,
            _type="Annotation",
            _gen_output=self._generate_annotation_output,
            start_from=start_from,
            page_size=page_size,
            output_format=output_format,
            report_spec=report_spec,
            body=body,
            **{"filter_string": annotation_type, **kwargs},
        )

    def get_annotations_by_annotation_type(
        self,
        annotation_type: str,
        body: Optional[dict | FilterRequestBody] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: str | dict = "Annotations",
        **kwargs: Unpack[ListFilters],
    ) -> str | list[dict]:
        """Get annotations by annotation type.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).
        """
        return run_sync(
            self._async_get_annotations_by_annotation_type(
                annotation_type, body, start_from, page_size, output_format, report_spec, **kwargs
            )
        )

    @dynamic_catch
    async def _async_get_annotations_for_element(
        self,
        element_guid: str,
        body: Optional[dict | ResultsRequestBody] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: str | dict = "Annotations",
        **kwargs: Unpack[ListFilters],
    ) -> str | list[dict]:
        """Get the annotations associated with an element. Async version.

        Notes
        -----
        Sample JSON body:
        ```json
        {
          "class" : "ResultsRequestBody",
          "startFrom": 0,
          "pageSize": 10
        }
        ```

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/elements/{element_guid}/associated-annotations"
        return await self._async_get_results_body_request(
            url,
            _type="Annotation",
            _gen_output=self._generate_annotation_output,
            start_from=start_from,
            page_size=page_size,
            output_format=output_format,
            report_spec=report_spec,
            body=body,
            **kwargs,
        )

    def get_annotations_for_element(
        self,
        element_guid: str,
        body: Optional[dict | ResultsRequestBody] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: str | dict = "Annotations",
        **kwargs: Unpack[ListFilters],
    ) -> str | list[dict]:
        """Get the annotations associated with an element.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).
        """
        return run_sync(
            self._async_get_annotations_for_element(
                element_guid, body, start_from, page_size, output_format, report_spec, **kwargs
            )
        )

    @dynamic_catch
    async def _async_get_new_annotations(
        self,
        survey_report_guid: str,
        body: Optional[dict | ResultsRequestBody] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: str | dict = "Annotations",
        **kwargs: Unpack[ListFilters],
    ) -> str | list[dict]:
        """Get the new annotations for a survey report. Async version.

        Notes
        -----
        Sample JSON body:
        ```json
        {
          "class" : "ResultsRequestBody",
          "startFrom": 0,
          "pageSize": 10
        }
        ```

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/survey-reports/{survey_report_guid}/new-annotations"
        return await self._async_get_results_body_request(
            url,
            _type="Annotation",
            _gen_output=self._generate_annotation_output,
            start_from=start_from,
            page_size=page_size,
            output_format=output_format,
            report_spec=report_spec,
            body=body,
            **kwargs,
        )

    def get_new_annotations(
        self,
        survey_report_guid: str,
        body: Optional[dict | ResultsRequestBody] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: str | dict = "Annotations",
        **kwargs: Unpack[ListFilters],
    ) -> str | list[dict]:
        """Get the new annotations for a survey report.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).
        """
        return run_sync(
            self._async_get_new_annotations(
                survey_report_guid, body, start_from, page_size, output_format, report_spec, **kwargs
            )
        )

    @dynamic_catch
    async def _async_get_annotation_extensions(
        self,
        annotation_guid: str,
        body: Optional[dict | ResultsRequestBody] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: str | dict = "Annotations",
        **kwargs: Unpack[ListFilters],
    ) -> str | list[dict]:
        """Get the annotations that extend an annotation. Async version.

        Notes
        -----
        Sample JSON body:
        ```json
        {
          "class" : "ResultsRequestBody",
          "startFrom": 0,
          "pageSize": 10
        }
        ```

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/{annotation_guid}/annotation-extensions"
        return await self._async_get_results_body_request(
            url,
            _type="Annotation",
            _gen_output=self._generate_annotation_output,
            start_from=start_from,
            page_size=page_size,
            output_format=output_format,
            report_spec=report_spec,
            body=body,
            **kwargs,
        )

    def get_annotation_extensions(
        self,
        annotation_guid: str,
        body: Optional[dict | ResultsRequestBody] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: str | dict = "Annotations",
        **kwargs: Unpack[ListFilters],
    ) -> str | list[dict]:
        """Get the annotations that extend an annotation.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).
        """
        return run_sync(
            self._async_get_annotation_extensions(
                annotation_guid, body, start_from, page_size, output_format, report_spec, **kwargs
            )
        )

    @dynamic_catch
    async def _async_get_previous_annotations(
        self,
        annotation_guid: str,
        body: Optional[dict | ResultsRequestBody] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: str | dict = "Annotations",
        **kwargs: Unpack[ListFilters],
    ) -> str | list[dict]:
        """Get the annotations that precede an annotation. Async version.

        Notes
        -----
        Sample JSON body:
        ```json
        {
          "class" : "ResultsRequestBody",
          "startFrom": 0,
          "pageSize": 10
        }
        ```

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).
        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/{annotation_guid}/previous-annotations"
        return await self._async_get_results_body_request(
            url,
            _type="Annotation",
            _gen_output=self._generate_annotation_output,
            start_from=start_from,
            page_size=page_size,
            output_format=output_format,
            report_spec=report_spec,
            body=body,
            **kwargs,
        )

    def get_previous_annotations(
        self,
        annotation_guid: str,
        body: Optional[dict | ResultsRequestBody] = None,
        start_from: int = 0,
        page_size: int = 0,
        output_format: str = "JSON",
        report_spec: str | dict = "Annotations",
        **kwargs: Unpack[ListFilters],
    ) -> str | list[dict]:
        """Get the annotations that precede an annotation.

        Accepts the standard list filters as keyword arguments (see ``ListFilters``
        in ``pyegeria.core.request_filters``).
        """
        return run_sync(
            self._async_get_previous_annotations(
                annotation_guid, body, start_from, page_size, output_format, report_spec, **kwargs
            )
        )

    @dynamic_catch
    async def _async_find_annotations(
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
        """ Retrieve the list of annotation metadata elements that contain the search string. Async Version.

        Parameters
        ----------
        search_string: str
            Search string to match against - None or '*' indicate match against all annotations.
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
        ------

        ValidationError
          If the client passes incorrect parameters on the request that don't conform to the data model.
        PyegeriaException
          Issues raised in communicating or server side processing.
        NotAuthorizedException
          The principle specified by the user_id does not have authorization for the requested action

        """
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/by-search-string"
        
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
        
        response = await self._async_find_request(url, _type="Annotation", _gen_output=self._generate_annotation_output,
                                                  **params)
        return response

    @dynamic_catch
    def find_annotations(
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
        """ Retrieve the list of annotation metadata elements that contain the search string.

        Parameters
        ----------
        search_string: str
            Search string to match against - None or '*' indicate match against all annotations.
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
            self._async_find_annotations(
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
    async def _async_get_annotation_by_guid(
        self,
        guid: str,
        element_type: str = "Annotation",
        body: Optional[dict | GetRequestBody] = None,
        graph_query_depth: int = 3, output_format: str = "JSON",
        report_spec: str | dict = "Annotations",
        **kwargs: Unpack[GetFilters],
    ) -> dict | str:
        """Get annotation by GUID. Async version.

        Parameters
        ----------
        guid : str
            The unique identifier of the required element.
        element_type : str, optional
            The type of metadata element.
        body : dict | GetRequestBody, optional
            The request body for the search.
        output_format : str, optional
            The desired output format.
        report_spec : str | dict, optional
            The desired output columns/fields to include.

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        dict | str
            The requested annotation or a message if not found.

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        Sample JSON body:
        ```json
        {
          "class" : "GetRequestBody",
          "forLineage" : false
        }
        ```
        """
        if guid is None and "annotation_guid" in kwargs:
            guid = kwargs.pop("annotation_guid")

        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/{guid}/retrieve"
        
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
            _gen_output=self._generate_annotation_output,
            **params,
        )

    def get_annotation_by_guid(
        self,
        guid: str,
        element_type: str = "Annotation",
        body: Optional[dict | GetRequestBody] = None,
        graph_query_depth: int = 3, output_format: str = "JSON",
        report_spec: str | dict = "Annotations",
        **kwargs: Unpack[GetFilters],
    ) -> dict | str:
        """Get annotation by GUID.

        Parameters
        ----------
        guid : str
            The unique identifier of the required element.
        element_type : str, optional
            The type of metadata element.
        body : dict | GetRequestBody, optional
            The request body for the search.
        output_format : str, optional
            The desired output format.
        report_spec : str | dict, optional
            The desired output columns/fields to include.

        Accepts the standard get filters as keyword arguments (see ``GetFilters``
        in ``pyegeria.core.request_filters``).

        Returns
        -------
        dict | str
            The requested annotation or a message if not found.

        Raises
        ------
        PyegeriaException
            If there are issues in communications, message format, or Egeria errors.

        Notes
        -----
        Sample JSON body:
        ```json
        {
          "class" : "GetRequestBody",
          "forLineage" : false
        }
        ```
        """
        return run_sync(
            self._async_get_annotation_by_guid(
                guid=guid,
                element_type=element_type,
                body=body,
                graph_query_depth=graph_query_depth,
                output_format=output_format,
                report_spec=report_spec,
                **kwargs,
            )
        )

    #
    # Security findings and posture (Egeria 6.3, model 0665).  A security test run is a SurveyReport;
    # each finding is a SecurityFindingAnnotation (or its Vulnerability / PenetrationTestFinding subtypes)
    # and the run's summary is a SecurityPostureAnnotation, all linked to the report with ReportedAnnotation.
    #

    SECURITY_FINDING_TYPES = ("SecurityFindingAnnotation", "VulnerabilityAnnotation",
                              "PenetrationTestFindingAnnotation")
    SEVERITY_RANK = {"None": 0, "Low": 1, "Medium": 2, "High": 3, "Critical": 4}

    @staticmethod
    def _report_of(annotation: dict) -> dict:
        """Header and properties of the survey report an annotation is reported in, or {} if none is linked."""
        for rel in annotation.get("fromSurveyReports") or []:
            related = rel.get("relatedElement") or {}
            return {"guid": (related.get("elementHeader") or {}).get("guid"), **(related.get("properties") or {})}
        return {}

    @classmethod
    def _security_row(cls, annotation: dict) -> dict:
        """One display row for a security finding or posture annotation.

        From Egeria 6.3 (odpi/egeria#9389) an unset cvssScore, exploitAvailable, patchAvailable or
        posture count is left out of the response, so it shows blank, and a 0 or false that comes
        back is a real answer. Annotations written by earlier servers may still hold a stored 0 or
        false that nobody set (ISSUE-166).

        Counts by severity are read from findingCountsBySeverity: a severity missing from a recorded
        map is 0, and with no map at all every severity count is blank.
        """
        props = dict(annotation.get("properties") or {})
        type_name = ((annotation.get("elementHeader") or {}).get("type") or {}).get("typeName")
        props["findingType"] = (type_name or "").removesuffix("Annotation")

        if type_name == "SecurityPostureAnnotation":
            counts = props.get("findingCountsBySeverity")
            for severity in cls.SEVERITY_RANK:
                props[f"{severity.lower()}Findings"] = (counts.get(severity, 0) if isinstance(counts, dict)
                                                        else None)

        # Column keys are snake_case mapped to camelCase, which cannot produce packageURL.
        if "packageURL" in props:
            props["packageUrl"] = props["packageURL"]

        report = cls._report_of(annotation)
        props["reportName"] = report.get("displayName") or report.get("qualifiedName")
        props["reportCompletionTime"] = report.get("completionTime")
        props["reportStartTime"] = report.get("startTime")
        return {"elementHeader": annotation.get("elementHeader", {}), "properties": props}

    async def _async_resolve_guid(self, name_or_guid: str, type_name: str) -> str:
        """`name_or_guid` itself if it is a GUID (plain or type-prefixed), otherwise the GUID of the element with that
        name."""
        if is_guid_reference(name_or_guid):
            return name_or_guid
        return await self._async_get_guid_for_name(name_or_guid, type_name=type_name)

    def _generate_security_output(self, elements: list[dict], output_format: str,
                                  report_spec: str | dict, **kwargs) -> list | str:
        rows = [self._security_row(e) for e in elements]
        return self._generate_formatted_output(
            elements=rows,
            entity_type="Annotation",
            output_format=output_format,
            extract_properties_func=self._extract_annotation_properties,
            report_spec=report_spec,
            **kwargs,
        )

    @dynamic_catch
    async def _async_get_security_findings(
        self,
        report_guid: Optional[str] = None,
        element_guid: Optional[str] = None,
        min_severity: Optional[str] = None,
        finding_types: Optional[list[str]] = None,
        output_format: str = "JSON",
        report_spec: str | dict | None = None,
        **kwargs: Unpack[SearchFilters],
    ) -> list | str:
        """Return the security findings in one survey report, or about one element, most severe first. Async version.

        Parameters
        ----------
        report_guid : str, optional
            The survey report (GUID or qualified name) whose findings to return.
        element_guid : str, optional
            The element (GUID or qualified name) whose findings to return, through AssociatedAnnotation.
            Give exactly one of report_guid and element_guid.
        min_severity : str, optional
            Only findings at least this severe: None, Low, Medium, High or Critical.
        finding_types : list[str], optional
            Annotation types to include. Defaults to SecurityFindingAnnotation and its Vulnerability and
            PenetrationTestFinding subtypes.
        output_format : str, default "JSON"
            JSON returns the annotations as Egeria returned them; other formats use the report spec.
        report_spec : str | dict, optional
            Defaults to "Security-Findings".

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        list | str
            The findings sorted by CVSS score, highest first (findings with no recorded score after
            those with one, by severity), or NO_ELEMENTS_FOUND.
        """
        if bool(report_guid) == bool(element_guid):
            raise ValueError("Give exactly one of report_guid and element_guid.")
        if min_severity is not None and min_severity not in self.SEVERITY_RANK:
            raise ValueError(f"min_severity must be one of {', '.join(self.SEVERITY_RANK)}")

        if report_guid:
            guid = await self._async_resolve_guid(report_guid, "SurveyReport")
            annotations = await self._async_get_new_annotations(guid, output_format="JSON")
        else:
            guid = await self._async_resolve_guid(element_guid, None)
            annotations = await self._async_get_annotations_for_element(guid, output_format="JSON")
        if not isinstance(annotations, list):
            return NO_ELEMENTS_FOUND

        wanted = set(finding_types or self.SECURITY_FINDING_TYPES)
        floor = self.SEVERITY_RANK.get(min_severity, 0)
        findings = [
            a for a in annotations
            if ((a.get("elementHeader") or {}).get("type") or {}).get("typeName") in wanted
            and (min_severity is None
                 or self.SEVERITY_RANK.get((a.get("properties") or {}).get("severity"), -1) >= floor)
        ]
        if not findings:
            return NO_ELEMENTS_FOUND

        def sort_key(a: dict):
            props = self._security_row(a)["properties"]
            score = props.get("cvssScore")
            return (score is None, -(score or 0), -self.SEVERITY_RANK.get(props.get("severity"), -1))

        findings.sort(key=sort_key)
        if output_format.upper() == "JSON":
            return findings
        return self._generate_security_output(findings, output_format, report_spec or "Security-Findings", **kwargs)

    @dynamic_catch
    def get_security_findings(
        self,
        report_guid: Optional[str] = None,
        element_guid: Optional[str] = None,
        min_severity: Optional[str] = None,
        finding_types: Optional[list[str]] = None,
        output_format: str = "JSON",
        report_spec: str | dict | None = None,
        **kwargs: Unpack[SearchFilters],
    ) -> list | str:
        """Return the security findings in one survey report, or about one element, most severe first.

        See _async_get_security_findings.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.
        """
        return run_sync(
            self._async_get_security_findings(report_guid, element_guid, min_severity, finding_types,
                                              output_format, report_spec, **kwargs)
        )

    @dynamic_catch
    async def _async_get_security_posture_history(
        self,
        report_qualified_name_prefix: Optional[str] = None,
        output_format: str = "JSON",
        report_spec: str | dict | None = None,
        **kwargs: Unpack[SearchFilters],
    ) -> list | str:
        """Return the security posture summaries, one per test run, oldest first. Async version.

        Parameters
        ----------
        report_qualified_name_prefix : str, optional
            Only runs whose survey report's qualified name starts with this - for example
            "SurveyReport::Supplier Portal::" for one system's series of tests. All runs when omitted.
        output_format : str, default "JSON"
            JSON returns the posture annotations as Egeria returned them; other formats use the report spec.
        report_spec : str | dict, optional
            Defaults to "Security-Posture".

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.

        Returns
        -------
        list | str
            Sorted by the report's completion time (then start time, then the annotation's creation
            time), or NO_ELEMENTS_FOUND.
        """
        annotations = await self._async_find_annotations(
            "*", metadata_element_type="SecurityPostureAnnotation", output_format="JSON", page_size=0)
        if not isinstance(annotations, list):
            return NO_ELEMENTS_FOUND
        postures = [
            a for a in annotations
            if ((a.get("elementHeader") or {}).get("type") or {}).get("typeName") == "SecurityPostureAnnotation"
            and (not report_qualified_name_prefix
                 or str(self._report_of(a).get("qualifiedName") or "").startswith(report_qualified_name_prefix))
        ]
        if not postures:
            return NO_ELEMENTS_FOUND

        def run_time(a: dict) -> str:
            report = self._report_of(a)
            created = (((a.get("elementHeader") or {}).get("versions") or {}).get("createTime")) or ""
            return str(report.get("completionTime") or report.get("startTime") or created)

        postures.sort(key=run_time)
        if output_format.upper() == "JSON":
            return postures
        return self._generate_security_output(postures, output_format, report_spec or "Security-Posture", **kwargs)

    @dynamic_catch
    def get_security_posture_history(
        self,
        report_qualified_name_prefix: Optional[str] = None,
        output_format: str = "JSON",
        report_spec: str | dict | None = None,
        **kwargs: Unpack[SearchFilters],
    ) -> list | str:
        """Return the security posture summaries, one per test run, oldest first.

        See _async_get_security_posture_history.

        Accepts the standard search filters as keyword arguments (see ``SearchFilters``
        in ``pyegeria.core.request_filters``), e.g. ``metadata_element_subtypes=[...]``.
        """
        return run_sync(
            self._async_get_security_posture_history(report_qualified_name_prefix, output_format,
                                                     report_spec, **kwargs)
        )

    #
    # Analysis Reports (deprecated)
    #
    # Egeria removed the data-discovery/analysis-reports endpoints when SurveyReport became a Report, and
    # so an Asset (Egeria e17cc09d44; ISSUE-165). These wrappers are deprecated for one release: they
    # delegate to AssetMaker's asset calls for type SurveyReport, and to the ReportSubject relationship
    # for linking a report to the asset it describes.

    def _asset_maker_client(self):
        from pyegeria.omvs.asset_maker import AssetMaker
        client = getattr(self, "_asset_maker", None)
        if client is None:
            from pyegeria.core._helper_client import helper_client
            client = helper_client(AssetMaker, self, timeout=getattr(self, "timeout", None))
            self._asset_maker = client
        return client

    @staticmethod
    def _warn_analysis_report(name: str, use: str) -> None:
        import warnings
        warnings.warn(f"DataDiscovery.{name} is deprecated; Egeria no longer has analysis-report endpoints "
                      f"(a SurveyReport is now a Report asset) - use {use}.", DeprecationWarning, stacklevel=3)

    @staticmethod
    def _as_survey_report(body):
        # AnalysisReportProperties no longer exists in Egeria; the type is SurveyReport.
        if isinstance(body, dict) and isinstance(body.get("properties"), dict) \
                and body["properties"].get("class") in (None, "AnalysisReportProperties"):
            body = {**body, "properties": {**body["properties"], "class": "SurveyReportProperties"}}
        return body

    @dynamic_catch
    async def _async_create_analysis_report(self, body: dict | NewElementRequestBody) -> str:
        """Deprecated - use AssetMaker.create_asset(["SurveyReportProperties"], body). Async version."""
        self._warn_analysis_report("create_analysis_report", 'AssetMaker.create_asset(["SurveyReportProperties"], body)')
        return await self._asset_maker_client()._async_create_asset(["SurveyReportProperties"],
                                                                    self._as_survey_report(body))

    def create_analysis_report(self, body: dict | NewElementRequestBody) -> str:
        """Deprecated - use AssetMaker.create_asset(["SurveyReportProperties"], body)."""
        return run_sync(self._async_create_analysis_report(body))

    @dynamic_catch
    async def _async_update_analysis_report(self, report_guid: str, body: dict | UpdateElementRequestBody) -> None:
        """Deprecated - use AssetMaker.update_asset. Async version."""
        self._warn_analysis_report("update_analysis_report", "AssetMaker.update_asset")
        await self._asset_maker_client()._async_update_asset(report_guid, self._as_survey_report(body))

    def update_analysis_report(self, report_guid: str, body: dict | UpdateElementRequestBody) -> None:
        """Deprecated - use AssetMaker.update_asset."""
        run_sync(self._async_update_analysis_report(report_guid, body))

    @dynamic_catch
    async def _async_delete_analysis_report(self, report_guid: str, body: Optional[dict | DeleteElementRequestBody] = None) -> None:
        """Deprecated - use AssetMaker.delete_asset. Async version."""
        self._warn_analysis_report("delete_analysis_report", "AssetMaker.delete_asset")
        await self._asset_maker_client()._async_delete_asset(report_guid, body)

    def delete_analysis_report(self, report_guid: str, body: Optional[dict | DeleteElementRequestBody] = None) -> None:
        """Deprecated - use AssetMaker.delete_asset."""
        run_sync(self._async_delete_analysis_report(report_guid, body))

    @dynamic_catch
    async def _async_get_analysis_reports_by_name(self, name: str | None = None, start_from: int = 0, page_size: int = 100, **kwargs) -> list | str:
        """Deprecated - use AssetMaker.get_assets_by_name(name, metadata_element_type="SurveyReport"). Async version."""
        self._warn_analysis_report("get_analysis_reports_by_name",
                                   'AssetMaker.get_assets_by_name(name, metadata_element_type="SurveyReport")')
        return await self._asset_maker_client()._async_get_assets_by_name(
            filter_string=name, metadata_element_type="SurveyReport", start_from=start_from,
            page_size=page_size, **kwargs)

    def get_analysis_reports_by_name(self, name: str | None = None, start_from: int = 0, page_size: int = 100, **kwargs) -> list | str:
        """Deprecated - use AssetMaker.get_assets_by_name(name, metadata_element_type="SurveyReport")."""
        return run_sync(self._async_get_analysis_reports_by_name(name, start_from, page_size, **kwargs))

    @dynamic_catch
    async def _async_find_analysis_reports(self, search_string: str = "*", start_from: int = 0, page_size: int = 100, **kwargs) -> list | str:
        """Deprecated - use AssetMaker.find_assets(search_string, metadata_element_type="SurveyReport"). Async version."""
        self._warn_analysis_report("find_analysis_reports",
                                   'AssetMaker.find_assets(search_string, metadata_element_type="SurveyReport")')
        return await self._asset_maker_client()._async_find_assets(
            search_string=search_string, metadata_element_type="SurveyReport", start_from=start_from,
            page_size=page_size, **kwargs)

    def find_analysis_reports(self, search_string: str = "*", start_from: int = 0, page_size: int = 100, **kwargs) -> list | str:
        """Deprecated - use AssetMaker.find_assets(search_string, metadata_element_type="SurveyReport")."""
        return run_sync(self._async_find_analysis_reports(search_string, start_from, page_size, **kwargs))

    @dynamic_catch
    async def _async_get_analysis_report_by_guid(self, guid: str, **kwargs) -> dict | str:
        """Deprecated - use AssetMaker.get_asset_by_guid. Async version."""
        self._warn_analysis_report("get_analysis_report_by_guid", "AssetMaker.get_asset_by_guid")
        return await self._asset_maker_client()._async_get_asset_by_guid(guid, **kwargs)

    def get_analysis_report_by_guid(self, guid: str, **kwargs) -> dict | str:
        """Deprecated - use AssetMaker.get_asset_by_guid."""
        return run_sync(self._async_get_analysis_report_by_guid(guid, **kwargs))

    #
    # Linking (deprecated): a report is linked to its subject with the ReportSubject relationship.
    #

    @dynamic_catch
    async def _async_link_analysis_report_to_asset(self, analysis_report_guid: str, asset_guid: str, body: Optional[dict | NewRelationshipRequestBody] = None) -> None:
        """Deprecated - use AssetMaker.link_report_subject(asset_guid, report_guid). Async version."""
        self._warn_analysis_report("link_analysis_report_to_asset", "AssetMaker.link_report_subject(asset_guid, report_guid)")
        await self._asset_maker_client()._async_link_report_subject(asset_guid, analysis_report_guid, body)

    def link_analysis_report_to_asset(self, analysis_report_guid: str, asset_guid: str, body: Optional[dict | NewRelationshipRequestBody] = None) -> None:
        """Deprecated - use AssetMaker.link_report_subject(asset_guid, report_guid)."""
        run_sync(self._async_link_analysis_report_to_asset(analysis_report_guid, asset_guid, body))

    @dynamic_catch
    async def _async_detach_analysis_report_from_asset(self, analysis_report_guid: str, asset_guid: str, body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """Deprecated - use AssetMaker.unlink_report_subject(asset_guid, report_guid). Async version."""
        self._warn_analysis_report("detach_analysis_report_from_asset", "AssetMaker.unlink_report_subject(asset_guid, report_guid)")
        await self._asset_maker_client()._async_unlink_report_subject(asset_guid, analysis_report_guid, body)

    def detach_analysis_report_from_asset(self, analysis_report_guid: str, asset_guid: str, body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """Deprecated - use AssetMaker.unlink_report_subject(asset_guid, report_guid)."""
        run_sync(self._async_detach_analysis_report_from_asset(analysis_report_guid, asset_guid, body))


    @dynamic_catch
    async def _async_link_request_for_action_target(self, annotation_guid: str, element_guid: str, body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Link a request for action target. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/{annotation_guid}/request-for-action-targets/{element_guid}/attach"
        return await self._async_new_relationship_request(url, ["RequestForActionTargetProperties"], body)

    def link_request_for_action_target(self, annotation_guid: str, element_guid: str, body: Optional[dict | NewRelationshipRequestBody] = None) -> str | None:
        """Link a request for action target."""
        return run_sync(self._async_link_request_for_action_target(annotation_guid, element_guid, body))

    @dynamic_catch
    async def _async_detach_request_for_action_target(self, annotation_guid: str, element_guid: str, body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """Detach a request for action target. Async version."""
        url = f"{self.platform_url}/servers/{self.view_server}/api/open-metadata/data-discovery/annotations/{annotation_guid}/request-for-action-targets/{element_guid}/detach"
        await self._async_delete_relationship_request(url, body)

    def detach_request_for_action_target(self, annotation_guid: str, element_guid: str, body: Optional[dict | DeleteRelationshipRequestBody] = None) -> None:
        """Detach a request for action target."""
        run_sync(self._async_detach_request_for_action_target(annotation_guid, element_guid, body))

    #
    # Directory layout results (see pyegeria.core.egeria_layout_names). A folder survey writes them; pyegeria only
    # reads them, and returns each annotation's properties as Egeria returned them.
    #

    async def _layout_annotations(self, type_name: str, method: str, folder_guid: Optional[str],
                                  survey_report_guid: Optional[str], start_from: int, page_size: int) -> list[dict]:
        if (folder_guid is None) == (survey_report_guid is None):
            refuse(method, f"{method}: give a folder_guid or a survey_report_guid, not both or neither.")
        await async_require_layout_types(self, method)
        if folder_guid is not None:
            url = e64_url(self.platform_url, self.view_server, layout.ASSOCIATED_ANNOTATIONS, elementGUID=folder_guid)
        else:
            url = e64_url(self.platform_url, self.view_server, layout.NEW_ANNOTATIONS,
                          surveyReportGUID=survey_report_guid)
        body = {"class": "ResultsRequestBody", "metadataElementTypeName": type_name, "startFrom": start_from,
                "pageSize": page_size}
        try:
            response = await self._async_make_request("POST", url, body)
        except PyegeriaNotFoundException:
            return []
        out = []
        for element in (response.json() or {}).get(layout.ROOT_ELEMENTS_LIST_KEY) or []:
            if dl.is_type(element, type_name):
                # The header is kept as Egeria returned it: its versions say when the survey wrote the
                # annotation and as whom (createTime, createdBy, ...).
                out.append({"guid": dl.element_guid(element), "typeName": dl.element_type(element),
                            "properties": dl.element_properties(element),
                            "elementHeader": element.get("elementHeader")})
        return out

    @dynamic_catch
    async def _async_get_layout_conformance(self, folder_guid: Optional[str] = None, *,
                                            survey_report_guid: Optional[str] = None, start_from: int = 0,
                                            page_size: int = 100) -> list[dict]:
        """The DirectoryStructureAnnotations a folder survey wrote: a conformance score for a folder with a layout,
        or a proposed layout for one without. Async version.

        Give the surveyed folder or one survey report. Each result is ``{"guid", "typeName", "properties",
        "elementHeader"}``, the properties and the header as Egeria returned them; the header's ``versions`` carry
        createTime and createdBy. The properties are conformanceScore, proposedTemplate, homogeneity, annotationType,
        jsonProperties and so on. An empty list when there are none. pyegeria.layout.survey_results reads the
        governing layout out of one (``layoutSpecification``, or ``layoutStandard`` before 0583).
        """
        return await self._layout_annotations(layout.DIRECTORY_STRUCTURE_ANNOTATION, "get_layout_conformance",
                                              folder_guid, survey_report_guid, start_from, page_size)

    @dynamic_catch
    def get_layout_conformance(self, folder_guid: Optional[str] = None, *, survey_report_guid: Optional[str] = None,
                               start_from: int = 0, page_size: int = 100) -> list[dict]:
        """The DirectoryStructureAnnotations a folder survey wrote. See `_async_get_layout_conformance`."""
        return run_sync(self._async_get_layout_conformance(folder_guid, survey_report_guid=survey_report_guid,
                                                           start_from=start_from, page_size=page_size))

    @dynamic_catch
    async def _async_get_path_violations(self, folder_guid: Optional[str] = None, *,
                                         survey_report_guid: Optional[str] = None, start_from: int = 0,
                                         page_size: int = 100) -> list[dict]:
        """The PathViolationAnnotations a folder survey wrote for a folder whose layout standard is enforced.
        Async version.

        Give the surveyed folder or one survey report. Each result is ``{"guid", "typeName", "properties",
        "elementHeader"}``, the properties and the header as Egeria returned them (the header's ``versions`` carry
        createTime and createdBy). The properties are ruleViolated, offendingPath, expectedPattern, actionRequested and
        actionProperties, untouched. pyegeria.layout.survey_results reads the violation type (one of the eight of
        the specification model) and the broken rule's label out of one.
        """
        return await self._layout_annotations(layout.PATH_VIOLATION_ANNOTATION, "get_path_violations",
                                              folder_guid, survey_report_guid, start_from, page_size)

    @dynamic_catch
    def get_path_violations(self, folder_guid: Optional[str] = None, *, survey_report_guid: Optional[str] = None,
                            start_from: int = 0, page_size: int = 100) -> list[dict]:
        """The PathViolationAnnotations a folder survey wrote. See `_async_get_path_violations`."""
        return run_sync(self._async_get_path_violations(folder_guid, survey_report_guid=survey_report_guid,
                                                        start_from=start_from, page_size=page_size))
