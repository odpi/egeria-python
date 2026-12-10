"""

SPDX-License-Identifier: Apache-2.0
Copyright Contributors to the ODPi Egeria project.

Pydantic Models representing common request and response bodies.

"""
from datetime import datetime
from enum import Enum, StrEnum
from typing import Literal, Annotated, Any, Optional, Dict

from pydantic import BaseModel, Field, ConfigDict, root_validator, model_validator, AliasChoices, model_serializer, field_validator

from pyegeria.models.element_status import check_element_statuses





class SequencingOrder(StrEnum):
    """
    Defines different types of sequencing orders for data handling and processing.

    This enumeration represents various possible orders for sequencing data. It
    can be used to determine how a set of data should be sorted or processed
    based on the specified order. The specific orders include universal identifiers
    (GUID), creation metadata (recent or oldest), update metadata (recent or oldest),
    and property-based sorting (ascending or descending).

    Attributes:
        ANY (str): Represents any sequencing order, providing no specific sorting.
        GUID (str): Sorts based on globally unique identifiers.
        CREATION_DATE_RECENT (str): Sorts by most recent creation date first.
        CREATION_DATE_OLDEST (str): Sorts by oldest creation date first.
        LAST_UPDATE_RECENT (str): Sorts by the most recent update date first.
        LAST_UPDATE_OLDEST (str): Sorts by the oldest update date first.
        PROPERTY_ASCENDING (str): Sorts by properties in ascending order.
        PROPERTY_DESCENDING (str): Sorts by properties in descending order.
    """
    ANY = "ANY"
    GUID = "GUID"
    CREATION_DATE_RECENT = "CREATION_DATE_RECENT"
    CREATION_DATE_OLDEST = "CREATION_DATE_OLDEST"
    LAST_UPDATE_RECENT = "LAST_UPDATE_RECENT"
    LAST_UPDATE_OLDEST = "LAST_UPDATE_OLDEST"
    PROPERTY_ASCENDING = "PROPERTY_ASCENDING"
    PROPERTY_DESCENDING = "PROPERTY_DESCENDING"


class DeleteMethod(StrEnum):
    LOOK_FOR_LINEAGE        = "LOOK_FOR_LINEAGE"
    ARCHIVE                 = "ARCHIVE"
    SOFT_DELETE             = "SOFT_DELETE"
    PURGE                   = "PURGE"


class ControlImplementationStatus(StrEnum):
    """How far a control assessed in a statement of applicability has been implemented."""
    NOT_STARTED             = "NOT_STARTED"
    PLANNED                 = "PLANNED"
    PARTIALLY_IMPLEMENTED   = "PARTIALLY_IMPLEMENTED"
    IMPLEMENTED             = "IMPLEMENTED"
    OTHER                   = "OTHER"



# Define the camelCase conversion function
def to_camel_case(snake_str: str) -> str:
    """
    Converts a snake_case string to camelCase, with a special rule
    to keep 'guid' (case-insensitive) as 'GUID' (all uppercase).
    """
    components = snake_str.split('_')
    # Use a list comprehension to process each component
    # The first component remains as is (lowercase)
    # Subsequent components are capitalized, unless they are 'guid'
    camel_case_components = []
    for i, word in enumerate(components):
        if word.lower() == 'guid':
            camel_case_components.append('GUID')  # Special case: always uppercase GUID
        elif i == 0:
            camel_case_components.append(word)  # First word remains lowercase
        else:
            camel_case_components.append(word.capitalize())  # Subsequent words are capitalized
    return ''.join(camel_case_components)


class PyegeriaModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel_case,
        serialize_by_alias=True,
        use_enum_values=True,
        populate_by_name=True,  # Allow input by either field name or alias
        extra='ignore',  
        str_strip_whitespace=True
        )


class OpenMetadataRootProperties(PyegeriaModel):
    effective_from: datetime| None = None
    effective_to: datetime | None = None
    type_name: str | None = None
    extended_properties: dict | None = None

    @model_validator(mode='before')
    @classmethod
    def preprocess_data(cls, values):
        """
        This model validator performs pre-processing on the entire
        input dictionary before field validation.
        It converts any empty tuples to None and ensures a metadata key exists.

        This is the modern equivalent of @root_validator(pre=True).
        """
        # Ensure the 'data' key exists before trying to access it.
        if 'data' in values and isinstance(values['data'], dict):
            # Convert empty tuples to None
            processed_data = {}
            for key, value in values['data'].items():
                if isinstance(value, tuple) and not value:
                    processed_data[key] = None
                else:
                    processed_data[key] = value
            values['data'] = processed_data

        # Ensure a 'metadata' key is always a dictionary.
        if 'metadata' not in values:
            values['metadata'] = {}

        return values


class RelationshipBeanProperties(PyegeriaModel):
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    type_name: str = None
    extended_properties: dict | None = None


class ClassificationBeanProperties(PyegeriaModel):
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    type_name: str = None
    extended_properties: dict | None = None


def renamed_field(new: str, *old: str, default=None):
    """A model field renamed to the property Egeria declares (strict property validation, Egeria 298e4ec1).

    The old names are still accepted on input (deprecated) so existing callers' values reach the right Egeria
    property; only the Egeria name (`to_camel_case(new)`, via the model's alias generator) is serialized.
    """
    names = [new, to_camel_case(new)]
    for o in old:
        names += [o, to_camel_case(o)]
    return Field(default=default, validation_alias=AliasChoices(*dict.fromkeys(names)))


class ReferenceableCoreProperties(OpenMetadataRootProperties):
    """The properties Egeria's ReferenceableProperties declares.

    Egeria rejects a property its class doesn't declare (OPEN-METADATA-400-028, strict by default since 298e4ec1),
    even when the value is null. Models for classes that extend Referenceable without AuthoredReferenceable
    (Connection, ConnectorType, Endpoint, ContextEvent) extend this class; the rest extend ReferenceableProperties.
    """
    class_: str| None =  Field(alias="class"),
    qualified_name: str
    display_name: str
    version_identifier: str | None = None
    description: str | None = None
    category: str | None = None
    url: str | None = None
    additional_properties: dict | None = None


class ReferenceableProperties(ReferenceableCoreProperties):
    """ReferenceableCoreProperties plus `authors` and `content_status`, which Egeria declares on AuthoredReferenceable.

    `usage` is not here: Egeria declares it only on some classes (Glossary, GlossaryTerm, GovernanceDefinition,
    GovernanceControl, SchemaType, SubjectArea, DesignPattern), so those models declare it themselves.
    """
    authors: list[str] | None = None
    content_status: str | None = None


class GovernanceControlProperties(ReferenceableProperties):
    class_: Annotated[Literal["GovernanceControlProperties"], Field(alias="class")]
    domain_identifier: int | None = None
    summary: str | None = None
    usage: str | None = None
    scope: str | None = None
    importance: str | None = None
    outcomes: list[str] | None = None
    results: list[str] | None = None
    implications: list[str] | None = None
    implementation_description: str | None = None


class MonitoredResourceProperties(PyegeriaModel):
    class_: Annotated[Literal["MonitoredResourceProperties"], Field(alias="class")]
    label: str | None = None
    description: str | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class PermittedProcessingProperties(PyegeriaModel):
    class_: Annotated[Literal["PermittedProcessingProperties"], Field(alias="class")]
    label: str | None = None
    description: str | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class DataProcessingTargetProperties(PyegeriaModel):
    class_: Annotated[Literal["DataProcessingTargetProperties"], Field(alias="class")]
    label: str | None = None
    description: str | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class DesignPatternProperties(ReferenceableProperties):
    class_: Annotated[Literal["DesignPatternProperties"], Field(alias="class")]
    identifier: str | None = None
    usage: str | None = None
    legal: str | None = None
    context: str | None = None
    problem_statement: str | None = None
    problem_example: str | None = None
    solution_description: str | None = None
    solution_example: str | None = None
    forces: list[str] | None = None
    benefits: list[str] | None = None
    liabilities: list[str] | None = None


class AuthoredReferenceableProperties(ReferenceableProperties):
    class_: Annotated[Literal["AuthoredReferenceableProperties"], Field(alias="class")]


class SolutionBlueprintProperties(AuthoredReferenceableProperties):
    class_: Annotated[Literal["SolutionBlueprintProperties"], Field(alias="class")]


class DesignModelBoundaryProperties(AuthoredReferenceableProperties):
    """A design model boundary organizes the content of a design model into a hierarchy (Egeria model 0565, odpi/egeria#9465).

    The Java class (DesignModelBoundaryProperties extends CollectionProperties) adds no property of its own, so neither does this one;
    it is a collection like SolutionBlueprintProperties. The solution-architect view service has no request for this type itself,
    only for SolutionBoundary.
    """
    class_: Annotated[Literal["DesignModelBoundaryProperties"], Field(alias="class")]


class SolutionBoundaryProperties(DesignModelBoundaryProperties):
    """A solution boundary organizes the components and roles of a solution blueprint into a hierarchy (model 0740, #9465).
    Members are solution components, roles, and other solution boundaries (added with the collection membership relationship)."""
    class_: Annotated[Literal["SolutionBoundaryProperties"], Field(alias="class")]


class StatementOfApplicabilityProperties(AuthoredReferenceableProperties):
    class_: Annotated[Literal["StatementOfApplicabilityProperties"], Field(alias="class")]
    scope: str | None = None
    review_date: datetime | None = None


class AnnotationProperties(AuthoredReferenceableProperties):
    class_: Annotated[Literal["AnnotationProperties"], Field(alias="class")]
    annotation_type: str | None = None
    summary: str | None = None
    sample_size: int | None = None
    sample_percent: int | None = None
    sampling_method: str | None = None
    confidence: int | None = None
    units: str | None = None
    absolute_uncertainty: int | None = None
    relative_uncertainty: int | None = None
    expression: str | None = None
    explanation: str | None = None
    analysis_step: str | None = None
    json_properties: str | None = None
    user_defined_content_status: str | None = None
    # odpi/egeria #9500 (b66fa79c, Egeria 6.4): what the annotation is about and how it was measured. Egeria finds an
    # annotation to update by its type, annotationType and annotationSubject. measurementState is free text here:
    # Egeria's MeasurementState lists the usual values (egeria_layout_names.MEASUREMENT_STATES) and defaults it to
    # "measured"; measurementTime defaults to now.
    annotation_subject: str | None = None
    measurement_scope: str | None = None
    measurement_state: str | None = None
    measurement_time: datetime | None = None


class ResourceMeasureAnnotationProperties(AnnotationProperties):
    class_: Annotated[Literal["ResourceMeasureAnnotationProperties"], Field(alias="class")]
    resource_properties: dict[str, str] | None = None


class SecurityFindingAnnotationProperties(AnnotationProperties):
    """A security finding (Egeria 6.3, model 0665). Severity uses the CVSS ratings."""
    class_: Annotated[Literal["SecurityFindingAnnotationProperties"], Field(alias="class")]
    severity: Literal["None", "Low", "Medium", "High", "Critical"] | None = None
    cvss_score: float | None = Field(default=None, ge=0.0, le=10.0)
    cvss_vector: str | None = None
    vulnerability_identifiers: list[str] | None = None
    weakness_identifiers: list[str] | None = None
    affected_location: str | None = None
    evidence: str | None = None
    remediation: str | None = None
    exploit_available: bool | None = None


class VulnerabilityAnnotationProperties(SecurityFindingAnnotationProperties):
    """A known vulnerability in the software a resource uses, typically from a scan."""
    class_: Annotated[Literal["VulnerabilityAnnotationProperties"], Field(alias="class")]
    package_url: str | None = Field(default=None, alias="packageURL")
    installed_version: str | None = None
    fixed_version: str | None = None
    patch_available: bool | None = None


class PenetrationTestFindingAnnotationProperties(SecurityFindingAnnotationProperties):
    """A weakness a penetration test was able to exploit."""
    class_: Annotated[Literal["PenetrationTestFindingAnnotationProperties"], Field(alias="class")]
    attack_vector: str | None = None
    attack_techniques: list[str] | None = None
    privileges_gained: str | None = None
    compromised_resources: list[str] | None = None
    reproduction_steps: str | None = None


class SecurityPostureAnnotationProperties(ResourceMeasureAnnotationProperties):
    """The summary of one security test run."""
    class_: Annotated[Literal["SecurityPostureAnnotationProperties"], Field(alias="class")]
    finding_counts_by_severity: dict[str, int] | None = None
    resources_in_scope_count: int | None = None
    resources_tested_count: int | None = None
    new_finding_count: int | None = None
    resolved_finding_count: int | None = None


class ControlApplicabilityProperties(PyegeriaModel):
    class_: Annotated[Literal["ControlApplicabilityProperties"], Field(alias="class")]
    # Egeria treats a control as applicable unless this is false.
    is_applicable: bool | None = None
    justification: str | None = None
    inclusion_reasons: list[str] | None = None
    implementation_status: ControlImplementationStatus | None = None
    implementation_description: str | None = None
    review_date: datetime | None = None
    label: str | None = None
    description: str | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class NestedDesignPatternProperties(PyegeriaModel):
    class_: Annotated[Literal["NestedDesignPatternProperties"], Field(alias="class")]
    label: str | None = None
    description: str | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class SpecializedDesignPatternProperties(PyegeriaModel):
    class_: Annotated[Literal["SpecializedDesignPatternProperties"], Field(alias="class")]
    label: str | None = None
    description: str | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class RelatedDesignPatternProperties(PyegeriaModel):
    class_: Annotated[Literal["RelatedDesignPatternProperties"], Field(alias="class")]
    label: str | None = None
    description: str | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class SolutionDesignProperties(PyegeriaModel):
    class_: Annotated[Literal["SolutionDesignProperties"], Field(alias="class")]
    label: str | None = None
    description: str | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class SolutionComponentActorProperties(PyegeriaModel):
    class_: Annotated[Literal["SolutionComponentActorProperties"], Field(alias="class")]
    role: str | None = None
    description: str | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class SolutionLinkingWireProperties(PyegeriaModel):
    class_: Annotated[Literal["SolutionLinkingWireProperties"], Field(alias="class")]
    label: str | None = None
    description: str | None = None
    isc_qualified_names: list[str] | None = None


class NotificationSubscriberProperties(PyegeriaModel):
    class_: Annotated[Literal["NotificationSubscriberProperties"], Field(alias="class")]
    label: str | None = None
    description: str | None = None
    activity_status: str | None = None
    zone_membership: list[str] | None = None
    last_notification: str | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None


#
# Report specifications, measurements and dashboards (Egeria 6.3, odpi/egeria#9432, area 0582).
# Each `class_` is the Java bean name exactly: Egeria resolves the polymorphic "class" against its
# known `*Properties` subtypes, so sending a type name ("Dashboard") is an HTTP 400
# "Could not resolve type id" (the ScopedBy lesson, pyegeria #537).
#

class DataValueSpecificationProperties(AuthoredReferenceableProperties):
    """Properties of a DataValueSpecification (and the base of DataClass, DataGrain, MeasurementSpecification)."""
    class_: Annotated[Literal["DataValueSpecificationProperties"], Field(alias="class")]
    match_property_names: list[str] | None = None
    namespace_path: str | None = None
    match_threshold: int | None = None
    specification: str | None = None
    specification_details: dict[str, str] | None = None
    data_type: str | None = None
    units: str | None = None
    absolute_uncertainty: int | None = None
    relative_uncertainty: int | None = None


class MeasurementSpecificationProperties(DataValueSpecificationProperties):
    """How a measured value is to be read: completeness, confidence form, uncertainty form and the sentences
    to show in place of a value when there isn't one. Created through DataDesigner.create_data_value_specification.

    completenessDeclared: complete | lower_bound | unknown
    confidenceForm:       measured | estimated | inferred | judged | generated
    uncertaintyForm:      plus_minus | low_high | band
    absenceSentences:     map keyed by absence state (nothing_found, not_measured, not_permitted, not_applicable)

    The state set is not a property: it is a ValidValuesAssignment from the specification. The basis and
    as-of fields are the BasisDataField / AsOfDataField relationships, not strings.
    """
    class_: Annotated[Literal["MeasurementSpecificationProperties"], Field(alias="class")]
    completeness_declared: str | None = None
    confidence_form: str | None = None
    uncertainty_form: str | None = None
    absence_sentences: dict[str, str] | None = None


class DataSetProperties(ReferenceableProperties):
    """Partial model of Egeria's DataSetProperties (a DataAsset). Only the DataSet-level fields are declared;
    other Asset fields a caller supplies are kept (extra='allow') rather than silently dropped."""
    model_config = ConfigDict(extra='allow')
    class_: Annotated[Literal["DataSetProperties"], Field(alias="class")]
    formula: str | None = None
    formula_type: str | None = None

    @model_validator(mode='after')
    def _drop_injected_metadata(self):
        # OpenMetadataRootProperties.preprocess_data adds an empty 'metadata' key; with extra='allow' it
        # would otherwise be serialized and sent to Egeria.
        if self.__pydantic_extra__ and self.__pydantic_extra__.get('metadata') == {}:
            self.__pydantic_extra__.pop('metadata')
        return self


class ReportProperties(DataSetProperties):
    """A Report asset. outputFormat and reportParameters (a JSON string) are new in Egeria 6.3."""
    class_: Annotated[Literal["ReportProperties"], Field(alias="class")]
    purpose: str | None = None
    start_time: datetime | None = None
    completion_time: datetime | None = None
    completion_message: str | None = None
    created_time: datetime | None = None
    last_modified_time: datetime | None = None
    last_modifier: str | None = None
    output_format: str | None = None
    report_parameters: str | None = None


class DashboardProperties(DataSetProperties):
    """A Dashboard asset (a DataSet, sibling of Report). refreshTimeInterval is a long, in minutes
    (Egeria's existing REFRESH_TIME_INTERVAL property: "how frequently the processing should run - in minutes")."""
    class_: Annotated[Literal["DashboardProperties"], Field(alias="class")]
    aliases: list[str] | None = None
    refresh_time_interval: int | None = None
    layout_style: str | None = None


class LabeledRelationshipProperties(PyegeriaModel):
    """Egeria's LabeledRelationshipProperties: the base of the relationship properties below."""
    class_: Annotated[Literal["LabeledRelationshipProperties"], Field(alias="class")]
    label: str | None = None
    description: str | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class BasisDataFieldProperties(LabeledRelationshipProperties):
    """BasisDataField: MeasurementSpecification (end 1) -> the DataField giving the measurement's basis."""
    class_: Annotated[Literal["BasisDataFieldProperties"], Field(alias="class")]


class AsOfDataFieldProperties(LabeledRelationshipProperties):
    """AsOfDataField: MeasurementSpecification (end 1) -> the DataField giving the time of the measurement."""
    class_: Annotated[Literal["AsOfDataFieldProperties"], Field(alias="class")]


class ReportTypeInstanceProperties(LabeledRelationshipProperties):
    """ReportTypeInstance: ReportType (end 1, e.g. a ReportSpec) -> a Report generated from it."""
    class_: Annotated[Literal["ReportTypeInstanceProperties"], Field(alias="class")]


class ReportRunOfProperties(LabeledRelationshipProperties):
    """ReportRunOf: ResultsSet (end 1) -> the Report it is a run of, with the run's result state."""
    class_: Annotated[Literal["ReportRunOfProperties"], Field(alias="class")]
    result_state: str | None = None
    result_state_reason: str | None = None
    result_location: str | None = None


class RequestBody(PyegeriaModel):
    external_source_guid: str | None = None
    external_source_name: str | None = None
    effective_time: datetime | None = None
    for_lineage: bool | None = False
    for_duplicate_processing: bool | None = False
    request_id: str | None = None


class NewRelationshipRequestBody(RequestBody):
    class_: Annotated[Literal["NewRelationshipRequestBody"], Field(alias="class")]
    make_anchor: bool | None = False # do I make element at end2 an anchor to end1
    anchor_scope_guids: list[str] | None = Field(
        # Egeria's MakeAnchorOptions reads "anchorScopeGUIDs"; the camel-case
        # generator produced "anchorScopeGuids", which Egeria dropped (and the
        # documented "anchorScopeGUIDs" was dropped here by extra='ignore'), so
        # anchor scope could never be set (ISSUE-164). Old spellings still read.
        # (in the anchor classification for end2)
        default=None,
        validation_alias=AliasChoices("anchorScopeGUIDs", "anchorScopeGuids", "anchor_scope_guids"),
        serialization_alias="anchorScopeGUIDs",
    )
    properties: dict | None = None


class DeleteRequestBody(RequestBody):
    class_: Annotated[Literal["DeleteRequestBody"], Field(alias="class")]
    cascaded_delete: bool | None = False
    delete_method: DeleteMethod = DeleteMethod.LOOK_FOR_LINEAGE
    archive_date: datetime | None = None
    archive_process: str | None = None
    archive_properties: dict | None = None

class DeleteElementRequestBody(RequestBody):
    class_: Annotated[Literal["DeleteElementRequestBody"], Field(alias="class")]
    # Both fields were previously missing entirely -- PyegeriaModel's
    # extra='ignore' meant a caller-supplied dict with "cascadeDelete"/
    # "deleteMethod" validated successfully but silently dropped both values
    # before serialization (confirmed directly via model_validate + dump,
    # no live server needed: DataDesigner.delete_data_structure(guid,
    # cascade_delete=True) -- and every other _async_delete_X wrapper that
    # threads cascade_delete through _async_delete_element_request's
    # no-body-provided path -- has never actually sent cascadeDelete in the
    # outgoing request body). See PYEGERIA_ISSUES.md ISSUE-62.
    #
    # deleteMethod: confirmed via ground-truth .http reference files
    # (Egeria-api-actor-manager.http and others) that real
    # DeleteElementRequestBody bodies carry "deleteMethod" consistently --
    # no spelling ambiguity found for this field.
    delete_method: Optional[DeleteMethod] = None
    # cascadedDelete is Egeria's field (DeleteOptions.java). pyegeria sent "cascadeDelete" from the
    # .http files until 6.2.15; Egeria ignored it until odpi/egeria#9365 added it as a @JsonAlias, so
    # no cascade reached an older server (ISSUE-132). Sending cascadedDelete works on old and new
    # servers (ISSUE-154 item 1). Both spellings are accepted on input.
    cascade_delete: Optional[bool] = Field(
        default=None,
        validation_alias=AliasChoices("cascadeDelete", "cascadedDelete"),
        serialization_alias="cascadedDelete",
    )
    archive_date: datetime | None = None
    archive_process: str | None = None
    archive_properties: dict | None = None


class DeleteRelationshipRequestBody(RequestBody):
    class_: Annotated[Literal["DeleteRelationshipRequestBody"], Field(alias="class")]
    # No deleteMethod field previously -- when omitted, the Egeria server's
    # deleteRelationshipInStore operation applies its own default of
    # LookForLineage, which that specific operation's own validation then
    # rejects as invalid (confirmed live 2026-08-17 against a real DataFlow
    # relationship -- OMAG-COMMON-400-032, "The value DeleteMethod{...
    # LookForLineage...} passed on the deleteMethod parameter... is
    # invalid"). LookForLineage's semantics ("if the ELEMENT has lineage
    # relationships then archive; otherwise soft-delete") don't apply to
    # deleting a relationship in the first place, so the server-side default
    # is simply the wrong one for this operation -- callers need to be able
    # to override it explicitly. delete_method left optional/None by default
    # (not defaulted to SOFT_DELETE here) since that changes existing
    # callers' behavior invisibly; explicit callers (e.g.
    # LineageLinker.detach_lineage) should pass one of the values the
    # server's relationship-delete path actually accepts (SoftDelete/Purge/
    # Archive have been reported as generally valid; LookForLineage/Other
    # are not for this operation).
    delete_method: Optional[DeleteMethod] = None


class DeleteClassificationRequestBody(RequestBody):
    class_: Annotated[Literal["DeleteClassificationRequestBody"], Field(alias="class")]


class OpenMetadataUserAccount(PyegeriaModel):
    class_: Annotated[Literal["OpenMetadataUserAccount"], Field(alias="class")]
    user_id: str
    user_name: str | None = None
    user_account_type: str | None = None
    employee_number: str | None = None
    employee_type: str | None = None
    given_name: str | None = None
    surname: str | None = None
    email: str | None = None
    manager: str | None = None
    distinguished_name: str | None = None
    security_roles: list[str] | None = None
    security_groups: list[str] | None = None
    zone_access: dict[str, list[str]] | None = None
    other_properties: dict[str, str] | None = None
    user_account_status: str | None = None
    secrets: dict[str, str] | None = None


class ConnectionProperties(ReferenceableCoreProperties):
    class_: Annotated[Literal["ConnectionProperties"], Field(alias="class")]
    user_id: str | None = Field(default=None, alias="userId")
    configuration_properties: dict | None = Field(default=None, alias="configurationProperties")


class ConnectorTypeProperties(ReferenceableCoreProperties):
    class_: Annotated[Literal["ConnectorTypeProperties"], Field(alias="class")]
    connector_provider_class_name: str | None = Field(default=None, alias="connectorProviderClassName")
    supported_asset_type_name: str | None = renamed_field("supported_asset_type_name", "supported_asset_type")
    supported_deployed_implementation_type: str | None = Field(default=None, alias="supportedDeployedImplementationType")


class EndpointProperties(ReferenceableCoreProperties):
    class_: Annotated[Literal["EndpointProperties"], Field(alias="class")]
    network_address: str | None = Field(default=None, alias="networkAddress")
    protocol: str | None = None
    encryption_method: str | None = Field(default=None, alias="encryptionMethod")


class ConnectionConnectorTypeProperties(PyegeriaModel):
    class_: Annotated[Literal["ConnectionConnectorTypeProperties"], Field(alias="class")]
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class ConnectionEndpointProperties(PyegeriaModel):
    class_: Annotated[Literal["ConnectionEndpointProperties"], Field(alias="class")]
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class EmbeddedConnectionProperties(PyegeriaModel):
    class_: Annotated[Literal["EmbeddedConnectionProperties"], Field(alias="class")]
    position: int | None = None
    display_name: str | None = None
    arguments: dict | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class AssetConnectionProperties(PyegeriaModel):
    class_: Annotated[Literal["AssetConnectionProperties"], Field(alias="class")]
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class ServerEndpointProperties(PyegeriaModel):
    class_: Annotated[Literal["ServerEndpointProperties"], Field(alias="class")]
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class UserAccountRequestBody(PyegeriaModel):
    class_: Annotated[Literal["UserAccountRequestBody"], Field(alias="class")]
    user_account: OpenMetadataUserAccount


class ZoneHierarchy(PyegeriaModel):
    class_: Annotated[Literal["ZoneHierarchy"], Field(alias="class")]
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class InitialClassifications(PyegeriaModel):
    class_: str = Field(alias="class")
    other_props: Dict[str, Any] | None = None

    @model_validator(mode="before")
    @classmethod
    def capture_other_props(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        captured_props = data.copy()

        class_value = captured_props.pop("class", None)
        other_props_dict = captured_props if captured_props else None
        return {
            "class_": class_value,
            "other_props": other_props_dict
            }

    @model_serializer(mode="wrap")
    def serialize_model(self, handler):
        result = handler(self)
        # When dumped with by_alias=True (the pattern used everywhere in
        # this codebase), the handler's own output already uses the
        # aliased key "otherProps" (PyegeriaModel's alias_generator=
        # to_camel_case), not the field's Python name "other_props" -- a
        # pop keyed on "other_props" alone silently never matched, so
        # classification properties beyond "class" (e.g. Taxonomy's
        # organizingPrinciple, CanonicalVocabulary's scope) were nested
        # under a stray "otherProps"/"other_props" key the real Egeria DTO
        # doesn't expect, and got silently dropped server-side. Confirmed
        # live 2026-09-18 while fixing PYEGERIA_ISSUES.md's Glossary
        # classification bug (Cluster B).
        other_props = result.pop("otherProps", None) or result.pop("other_props", None)
        if other_props:
            result.update(other_props)
        return result


class NewAttachmentRequestBody(RequestBody):
    class_: Annotated[Literal["NewAttachmentRequestBody"], Field(alias="class")]
    initial_classifications:  Dict[str, InitialClassifications] | None = None
    parent_relationship_properties: dict | None = None
    properties: dict | None = None


class NewElementRequestBody(RequestBody):
    class_: Annotated[Literal["NewElementRequestBody"], Field(alias="class")]
    anchor_guid: str | None = None
    is_own_anchor: bool | None = True
    anchor_scope_guids: list[str] | None = Field(
        # Egeria's MakeAnchorOptions reads "anchorScopeGUIDs"; the camel-case
        # generator produced "anchorScopeGuids", which Egeria dropped (and the
        # documented "anchorScopeGUIDs" was dropped here by extra='ignore'), so
        # anchor scope could never be set (ISSUE-164). Old spellings still read.
        default=None,
        validation_alias=AliasChoices("anchorScopeGUIDs", "anchorScopeGuids", "anchor_scope_guids"),
        serialization_alias="anchorScopeGUIDs",
    )
    initial_classifications:  Dict[str, InitialClassifications] | None = None
    parent_relationship_properties: dict | None = None
    properties: dict | None = None
    parent_guid: str | None = None
    parent_relationship_type_name: str | None = None
    parent_at_end_1: bool | None = None


class NewAnnotationRequestBody(NewElementRequestBody):
    """The body Data Discovery's create-annotation endpoint reads (Egeria 6.4, odpi/egeria #9499).

    A NewElementRequestBody plus describedElementGUID: the element the annotation describes, for example a column
    inside the table a survey report describes. A platform without #9499 reads the endpoint's body as a
    NewElementRequestBody and drops describedElementGUID.
    """
    class_: Annotated[Literal["NewAnnotationRequestBody"], Field(alias="class")]
    described_element_guid: str | None = Field(
        default=None,
        validation_alias=AliasChoices("describedElementGUID", "describedElementGuid", "described_element_guid"),
        serialization_alias="describedElementGUID",
    )


class NewExternalIdRequestBody(RequestBody):
    class_: Annotated[Literal["NewExternalIdRequestBody"], Field(alias="class")]
    properties: dict | None = None
    parent_relationship_properties: dict | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class NewClassificationRequestBody(RequestBody):
    class_: Annotated[Literal["NewClassificationRequestBody"], Field(alias="class")]
    properties: dict | None = None


class UpdateClassificationRequestBody(RequestBody):
    class_: Annotated[Literal["UpdateClassificationRequestBody"], Field(alias="class")]
    properties: dict | None = None
    merge_update: bool | None = True


class UpdateRelationshipRequestBody(RequestBody):
    class_: Annotated[Literal["UpdateRelationshipRequestBody"], Field(alias="class")]
    properties: dict | None = None
    merge_update: bool | None = True


class TemplateRequestBody(RequestBody):
    class_: Annotated[Literal["TemplateRequestBody"], Field(alias="class")]
    anchor_guid: str | None = None
    is_own_anchor: bool | None = True
    anchor_scope_guids: list[str] | None = Field(
        # Egeria's MakeAnchorOptions reads "anchorScopeGUIDs"; the camel-case
        # generator produced "anchorScopeGuids", which Egeria dropped (and the
        # documented "anchorScopeGUIDs" was dropped here by extra='ignore'), so
        # anchor scope could never be set (ISSUE-164). Old spellings still read.
        default=None,
        validation_alias=AliasChoices("anchorScopeGUIDs", "anchorScopeGuids", "anchor_scope_guids"),
        serialization_alias="anchorScopeGUIDs",
    )
    # Egeria's TemplateRequestBody calls this replacementClassifications ("classifications
    # to include in the entity creation request"); initialClassifications was dropped by
    # the server (ISSUE-164). The old key is still read.
    initial_classifications: dict | None = Field(
        default=None,
        validation_alias=AliasChoices("replacementClassifications", "initialClassifications",
                                      "initial_classifications"),
        serialization_alias="replacementClassifications",
    )
    parent_guid: str | None = None
    parent_relationship_type_name: str | None = None
    parent_relationship_properties: dict | None = None
    parent_at_end_1: bool | None = True
    template_guid: str
    replacement_properties: dict[str, Any] | None = None
    placeholder_property_values: dict[str, Any] = {}
    # None (not False): omitted from the JSON so Egeria's own default (TemplateOptions.deepCopy = true)
    # applies. False made every create-from-template skip the template's anchored attachments.
    deep_copy: bool | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    # Egeria's TemplateOptions binds this as "isTemplateSubstitute" (setIsTemplateSubstitute); "templateSubstitute"
    # was dropped by the server. Both old spellings are still read. Default False, as in Egeria.
    template_substitute: bool | None = Field(
        default=False,
        validation_alias=AliasChoices("isTemplateSubstitute", "templateSubstitute", "template_substitute"),
        serialization_alias="isTemplateSubstitute",
    )
    allow_retrieve: bool | None = True
    # TemplateOptions.metadataElementSubtypeName: create the new element as this subtype of the template's type.
    metadata_element_subtype_name: str | None = None


class UpdateElementRequestBody(RequestBody):
    class_: Annotated[Literal["UpdateElementRequestBody"], Field(alias="class")]
    properties: dict[str, Any] = {}
    merge_update: bool | None = True


class UpdateWithTemplateRequestBody(RequestBody):
    class_: Annotated[Literal["UpdateWithTemplateRequestBody"], Field(alias="class")]
    merge_update: bool | None = True
    merge_classifications: bool | None = True
    properties: dict[str, Any] | None = None
    # UpdateWithTemplateOptions.placeholderPropertyValues (odpi/egeria #9498, Egeria 6.4+). A placeholder left out
    # keeps the element's value; one sent as null removes the property the template sets from it.
    placeholder_property_values: dict[str, Any] | None = None


class UpdatePropertiesRequestBody(RequestBody):
    """Body for the Metadata Expert update-properties calls (element, classification and relationship).

    ``merge_update`` is the field Egeria reads (``mergeUpdate``, from ``UpdateOptions``): True merges the supplied
    properties into the existing ones, False replaces them all. Unset, it isn't sent and Egeria merges.

    ``replace_properties`` is accepted on input for existing callers and mapped to ``merge_update``
    (``replace_properties=True`` is ``merge_update=False``). It is never sent: Egeria doesn't read
    ``replaceProperties`` and ignored it, so a replace used to merge. A contradicting pair is refused.
    """
    class_: Annotated[Literal["UpdatePropertiesRequestBody"], Field(alias="class")]
    properties: dict | None = None
    merge_update: bool | None = None
    replace_properties: bool | None = Field(default=None, exclude=True)

    @model_validator(mode="after")
    def _replace_properties_to_merge_update(self):
        if self.replace_properties is not None:
            merge = not self.replace_properties
            if self.merge_update is None:
                self.merge_update = merge
            elif self.merge_update != merge:
                raise ValueError(f"replaceProperties={self.replace_properties} contradicts "
                                 f"mergeUpdate={self.merge_update}; send mergeUpdate only")
        return self


class MetadataSourceRequestBody(RequestBody):
    class_: Annotated[Literal["MetadataSourceRequestBody"], Field(alias="class")]


class ReIdentifyRequestBody(RequestBody):
    class_: Annotated[Literal["ReIdentifyRequestBody"], Field(alias="class")]
    new_guid: str | None = None


class ReTypeRequestBody(RequestBody):
    class_: Annotated[Literal["ReTypeRequestBody"], Field(alias="class")]
    new_type_name: str | None = None


class ReHomeRequestBody(RequestBody):
    class_: Annotated[Literal["ReHomeRequestBody"], Field(alias="class")]
    new_home_metadata_collection_id: str | None = None
    new_home_metadata_collection_name: str | None = None


class UpdateEffectivityDatesRequestBody(RequestBody):
    class_: Annotated[Literal["UpdateEffectivityDatesRequestBody"], Field(alias="class")]
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class OpenMetadataDeleteRequestBody(RequestBody):
    class_: Annotated[Literal["OpenMetadataDeleteRequestBody"], Field(alias="class")]




class NewOpenMetadataElementRequestBody(RequestBody):
    class_: Annotated[Literal["NewOpenMetadataElementRequestBody"], Field(alias="class")]
    type_name: str | None = None
    initial_classifications: Dict[str, InitialClassifications] | None = None
    anchor_guid: str | None = None
    # None: omitted so Egeria's AnchorOptions default (isOwnAnchor=true) applies.
    is_own_anchor: bool | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    properties: dict | None = None
    parent_guid: str | None = None
    parent_relationship_type_name: str | None = None
    parent_relationship_properties: dict | None = None
    parent_at_end_1: bool | None = True


class NewRelatedElementsRequestBody(RequestBody):
    # Field names/aliases match the real Java DTO
    # (frameworkservices/omf/rest/NewRelatedElementsRequestBody.java):
    # typeName, metadataElement1GUID, metadataElement2GUID, properties -
    # previously named relationship_type_name/end_1_guid/end_2_guid, which
    # don't exist on the server-side class at all (silently ignored, causing
    # e.g. "the name passed on the relationshipTypeName parameter ... is null").
    class_: Annotated[Literal["NewRelatedElementsRequestBody"], Field(alias="class")]
    type_name: str | None = None
    metadata_element_1_guid: str | None = None
    metadata_element_2_guid: str | None = None
    properties: dict | None = None


# class UpdateStatusRequestBody(PyegeriaModel):
#     class_: Annotated[Literal["UpdateStatusRequestBody"], Field(alias="class")]
#     new_status: str
#     external_source_guid: str | None = None
#     external_source_name: str | None = None
#     effective_time: datetime | None = None
#     for_lineage: bool | None = False
#     for_duplicate_processing: bool | None = False


class GetRequestBody(RequestBody):
    # ISSUE-298: not a Literal. Egeria has no dedicated Pydantic model for
    # every legitimate subclass of this body shape -- callers (including
    # this SDK's own docstrings, e.g. SolutionArchitect.get_solution_
    # component_by_guid's "AnyTimeRequestBody", ProjectManager.
    # get_linked_projects's "RelationshipRequestBody") send the real Egeria-
    # side polymorphism tag for a dict-shaped body that's otherwise
    # identical to this model. Locking "class" to the literal
    # "GetRequestBody" rejected every one of those before the request ever
    # reached the server. Nothing downstream branches on the exact string,
    # so a plain str preserves the "class must be present" requirement
    # without blocking legitimate subclass names pyegeria hasn't (and can't
    # exhaustively) modeled.
    class_: Annotated[str, Field(alias="class")]
    metadata_element_type_name: str | None = None
    # ISSUE-55 note: Egeria PR #9215 moved metadataElementSubtypeNames off the
    # server-side GetOptions class (this model's real counterpart) onto
    # QueryOptions instead -- it has no effect on a plain get-by-guid style
    # request anymore. Left here rather than removed since the server
    # ignores unknown/inapplicable body fields rather than rejecting them
    # (no live breakage either way), but don't rely on it for a GetRequestBody
    # call; see FindRequestBody.metadata_element_subtype_names/skip_subtypes
    # for the fields that are actually honored.
    metadata_element_subtype_names: list[str] | None = None
    skip_relationships: list[str] | None = None
    include_only_relationships: list[str] | None = None
    skip_classified_elements: list[str] | None = None
    include_only_classified_elements: list[str] | None = None
    graph_query_depth: int | None = None
    max_mermaid_node_count: int | None = None
    governance_zone_filter: list[str]  | None= None
    as_of_time: datetime | None = None
    relationships_page_size: int = 0

class ResultsRequestBody(GetRequestBody):
    # ISSUE-298: same reasoning as GetRequestBody.class_ above.
    class_: Annotated[str, Field(alias="class")]
    anchor_guid: str | None = None
    anchor_domain_name: str | None = None
    anchor_scope_guid: str | None = None
    limit_results_by_status: list[str] | None = None  # header status (Egeria's ElementStatus)
    sequencing_order: SequencingOrder | None = None
    sequencing_property: str | None = None
    start_from: int = 0
    page_size: int = 0

    @field_validator("limit_results_by_status", mode="before")
    @classmethod
    def _element_statuses_only(cls, value):
        """Refuse a value that isn't an element status (e.g. DRAFT, a content status) before Egeria 400s on it."""
        return check_element_statuses(value)

class LevelIdentifierQueryBody(ResultsRequestBody):
    class_: Annotated[Literal["LevelIdentifierQueryProperties"], Field(alias="class")]
    return_specific_level: bool = True
    level_identifier: int

class FilterRequestBody(ResultsRequestBody):
    class_: Annotated[Literal["FilterRequestBody"], Field(alias="class")]
    filter_string: Annotated[str | None, Field(alias="filter")] = None


class SearchStringRequestBody(ResultsRequestBody):
    class_: Annotated[Literal["SearchStringRequestBody"], Field(alias="class")]
    search_string: str | None = None
    # None: omitted from the JSON so Egeria's SearchOptions defaults apply
    # (startsWith=false, ignoreCase=true). Callers that want prefix or
    # case-sensitive matching pass the value explicitly.
    starts_with: bool | None = None
    ends_with: bool = False
    ignore_case: bool | None = None


class FindRequestBody(ResultsRequestBody):
    class_: Annotated[Literal["FindRequestBody"], Field(alias="class")]
    metadata_element_type_name: str | None = Field(None, alias="metadataElementTypeName")
    metadata_element_subtype_names: list[str] | None = Field(
        None, alias="metadataElementSubtypeNames"
    )
    # ISSUE-55: Egeria PR #9215 (odpi/egeria) added exclude-list semantics for
    # metadata_element_subtype_names -- when skip_subtypes is true, the listed
    # subtypes are excluded from the results instead of being the only
    # subtypes included (the pre-existing default, skip_subtypes=False/absent).
    # Lives on QueryOptions server-side (the class this model's field set is
    # otherwise mirroring); without this field, any caller going through the
    # validated `FindRequestBody.model_validate(...)`/TypeAdapter path (e.g.
    # classification_explorer.py's _async_find_root_elements) would have it
    # silently dropped by PyegeriaModel's extra='ignore', same bug class as
    # ISSUE-62/63. Callers using the raw-dict pass-through path (e.g.
    # MetadataExpert._async_find_metadata_elements, which sends the body
    # as-is with no validation) could already set "skipSubtypes": true
    # without this field existing -- confirmed live, both before and after
    # this field was added -- but it's needed here for the validated path
    # and so the typed model matches the real wire contract.
    skip_subtypes: bool | None = Field(None, alias="skipSubtypes")
    search_properties: dict | None = Field(None, alias="searchProperties")
    match_classifications: dict | None = Field(None, alias="matchClassifications")
    as_of_time: datetime | None = Field(None, alias="asOfTime")
    effective_time: datetime | None = Field(None, alias="effectiveTime")


class FindPropertyNamesRequestBody(ResultsRequestBody):
    class_: Annotated[Literal["FindPropertyNamesProperties"], Field(alias="class")]
    property_value: str | None = None
    property_names: list[str] | None = None
    starts_with: bool | None = Field(None, alias="startsWith")
    ends_with: bool | None = Field(None, alias="endsWith")
    ignore_case: bool | None = Field(None, alias="ignoreCase")


class DeploymentStatusSearchString(SearchStringRequestBody):
    class_: Annotated[Literal["DeploymentStatusSearchString"], Field(alias="class")]
    deployment_status: Optional[str] = Field(None, alias="deploymentStatus")
    deployment_status_list: Optional[list[str]] = Field(None, alias="deploymentStatusList")


class DeploymentStatusFilterRequestBody(FilterRequestBody):
    class_: Annotated[Literal["DeploymentStatusFilterRequestBody"], Field(alias="class")]
    deployment_status: Optional[str] = Field(None, alias="deploymentStatus")
    deployment_status_list: Optional[list[str]] = Field(None, alias="deploymentStatusList")


class ContentStatusSearchString(SearchStringRequestBody):
    class_: Annotated[Literal["ContentStatusSearchString"], Field(alias="class")]
    content_status: Optional[str] = Field(None, alias="contentStatus")
    content_status_list: Optional[list[str]] = Field(None, alias="contentStatusList")


class ContentStatusFilterRequestBody(FilterRequestBody):
    class_: Annotated[Literal["ContentStatusFilterRequestBody"], Field(alias="class")]
    content_status: Optional[str] = Field(None, alias="contentStatus")
    content_status_list: Optional[list[str]] = Field(None, alias="contentStatusList")


class ActivityStatusSearchString(SearchStringRequestBody):
    class_: Annotated[Literal["ActivityStatusSearchString"], Field(alias="class")]
    activity_status: Optional[str] = Field(None, alias="activityStatus")
    activity_status_list: Optional[list[str]] = Field(None, alias="activityStatusList")


class ActivityStatusFilterRequestBody(FilterRequestBody):
    class_: Annotated[Literal["ActivityStatusFilterRequestBody"], Field(alias="class")]
    activity_status: Optional[str] = Field(None, alias="activityStatus")
    activity_status_list: Optional[list[str]] = Field(None, alias="activityStatusList")


class ActivityStatusRequestBody(ResultsRequestBody):
    class_: Annotated[Literal["ActivityStatusRequestBody"], Field(alias="class")]
    activity_status: Optional[str] = Field(None, alias="activityStatus")
    activity_status_list: Optional[list[str]] = Field(None, alias="activityStatusList")


class ActionRequestBody(RequestBody):
    class_: Annotated[Literal["ActionRequestBody"], Field(alias="class")]
    properties: Optional[dict] = None
    action_sponsor_guid: Optional[str] = Field(None, alias="actionSponsorGUID")
    originator_guid: Optional[str] = Field(None, alias="originatorGUID")
    assign_to_actor_guid: Optional[str] = Field(None, alias="assignToActorGUID")
    # Egeria's ActionRequestBody (via AnchorOptions/MakeAnchorOptions) also takes these; the
    # model lacked them, so e.g. My Profile's "isOwnAnchor" was dropped client-side (ISSUE-164).
    anchor_guid: Optional[str] = Field(None, alias="anchorGUID")
    is_own_anchor: Optional[bool] = None
    anchor_scope_guids: Optional[list[str]] = Field(
        default=None,
        validation_alias=AliasChoices("anchorScopeGUIDs", "anchorScopeGuids", "anchor_scope_guids"),
        serialization_alias="anchorScopeGUIDs",
    )
    initial_classifications: Optional[dict] = None
    # [{"actionTargetName": ..., "actionTargetGUID": ...}]; Egeria calls it newActionTargets.
    new_action_targets: Optional[list[dict[str, str]]] = Field(
        default=None,
        validation_alias=AliasChoices("newActionTargets", "actionTargetGUIDs", "action_target_guids"),
        serialization_alias="newActionTargets",
    )



#######
# This gets only the fields in the most specific model
def get_defined_fields(model):
    return {
        field_name: field
        for field_name, field in model.model_fields.items()
        if field_name in model.__annotations__  # Only fields defined in the current model
    }

def get_defined_field_values(model_instance):
    # Extract the subset of the model's fields
    defined_fields = get_defined_fields(model_instance.__class__).keys()
    # Return only the defined fields with their values
    return {field: getattr(model_instance, field) for field in defined_fields}



#######

# --- Custom Base Model for JSON Key Conversion ---


# --- Innermost Models ---

class TypeInfo(PyegeriaModel):
    """Represents the 'type' subsection."""
    type_id: str
    type_name: str
    supertype__names: list[str] = None
    type_version: int
    type_description: str
    type_category: str

class OriginInfo(PyegeriaModel):
    """Represents the 'origin' subsection."""
    source_server: str
    origin_category: str
    home_metadata_collection_id: str
    home_metadata_collection_name: str
    license: list[str] = None # 'license' is optional in some origins

class VersionInfo(PyegeriaModel):
    """Represents the 'versions' subsection."""
    created_by: str
    updated_by: str
    create_time: datetime
    update_time: datetime
    version: int

class AnchorClassificationProperties(PyegeriaModel):
    """Represents 'classificationProperties' for Anchor."""
    anchortype__name: str
    anchor_domain_name: str
    anchor_scope_guid: str | None = None # Varies between anchor and anchorScopeGUID
    anchor_guid: str | None = None


class SubjectAreaClassificationProperties(PyegeriaModel):
    """Represents 'classificationProperties' for SubjectArea."""
    display_name: list[str] = None
    subject_area_name: list[str] = None

class CanonicalVocabularyClassificationProperties(PyegeriaModel):
    """Represents 'classificationProperties' for CanonicalVocabulary."""
    scope: list[str] = None

# Using Any for classificationProperties due to varying schemas, or a Union if all types are known
class ElementClassification(PyegeriaModel):
    """Represents 'ElementClassification' (used for anchor, subjectArea, otherClassifications)."""
    class_: str = Field(alias="class") # Alias 'class' as it's a Python keyword
    header_version: int
    status: str
    type_: TypeInfo = Field(alias="type") # Alias 'type' as it's a Python keyword
    origin: OriginInfo
    versions: VersionInfo
    classification_origin: str
    classification_name: str
    # Use Any or a Union of specific property models if all types are known
    classification_properties: Optional[Any] = None

class CollectionProperties(PyegeriaModel):
    """Represents the 'properties' subsection for GlossaryCategory."""
    class_: str = Field(alias="class")
    type_name: str
    extended_properties: Optional[dict[str, Any]] = None
    qualified_name: str
    display_name: str
    description: list[str] = None

class GlossaryProperties(PyegeriaModel):
    """Represents the 'properties' subsection for Glossary."""
    display_name: str
    qualified_name: str
    usage: list[str] = None
    description: list[str] = None
    language: list[str] = None

# --- Intermediate Models ---

class ElementHeader(PyegeriaModel):
    """Represents the 'elementHeader' and 'relationshipHeader' subsections."""
    class_: str = Field(alias="class")
    header_version: int
    status: str
    type_: TypeInfo = Field(alias="type")
    origin: OriginInfo
    versions: VersionInfo
    guid: str
    anchor: Optional[ElementClassification] = None
    subject_area: Optional[ElementClassification] = Field(alias="subjectArea")
    otherclass_ifications: list[ElementClassification] = Field(alias="otherClassifications")

class RelatedElement(PyegeriaModel):
    """Represents the 'relatedElement' subsection."""
    element_header: ElementHeader = Field(alias="elementHeader")
    properties: GlossaryProperties

class AssociatedGlossaryItem(PyegeriaModel):
    """Represents an item within the 'associatedGlossaries' list."""
    relationship_header: ElementHeader = Field(alias="relationshipHeader")
    related_element: RelatedElement = Field(alias="relatedElement")
    related_element_at_end1: Optional[bool] = Field(alias="relatedElementAtEnd1")

# --- Root Model ---

class OpenMetadataRootElement(PyegeriaModel):
    """Represents the main object in the JSON array."""
    class_: str = Field(alias="class")
    element_header: ElementHeader = Field(alias="elementHeader")
    associated_glossaries: list[AssociatedGlossaryItem] = Field(alias="associatedGlossaries")
    mermaid_graph: list[str] = Field(alias="mermaidGraph")
    properties: CollectionProperties

# --- Overall Payload Type ---
# The entire JSON is a list of OpenMetadataRootElement
OpenMetadataPayload = list[OpenMetadataRootElement]


class NewSubscriptionTypeRequestBody(RequestBody):
    """Optional body for ProductManager's create_*_subscription methods. Every field is optional:
    the server defaults the subscription manager to the Baudot one from the content pack, the
    identifier per subscription kind, and the licence type / service level objective to those the
    digital product is governed by."""
    class_: Annotated[Literal["NewSubscriptionTypeRequestBody"], Field(alias="class")]
    subscription_manager_guid: str | None = None
    identifier: str | None = None
    display_name: str | None = None
    description: str | None = None
    license_type_guid: str | None = None
    service_level_objective_guid: str | None = None
    # Minutes: the delivery interval of a PERIODIC type, the minimum interval of an ONGOING_UPDATE one.
    minimum_notification_interval: int | None = None
    # TRANSITIONAL -- remove with the validator below once Egeria's oak2026 change lands. That change renames
    # this request field notificationInterval -> minimumNotificationInterval; a server on either side of it
    # reads only its own name and treats the other as interval 0, so both are sent until it merges.
    notification_interval: int | None = None
    monitored_resource_guids: list[str] | None = Field(None, alias="monitoredResourceGUIDs")

    @model_validator(mode="after")
    def _send_both_interval_names(self) -> "NewSubscriptionTypeRequestBody":
        # TRANSITIONAL (see notification_interval above): mirror whichever name the caller set.
        if (self.minimum_notification_interval is not None and self.notification_interval is not None
                and self.minimum_notification_interval != self.notification_interval):
            # A pre-rename platform would use one value and a post-rename platform the other.
            raise ValueError(
                f"minimumNotificationInterval ({self.minimum_notification_interval}) and notificationInterval "
                f"({self.notification_interval}) differ; set only minimumNotificationInterval.")
        if self.minimum_notification_interval is None:
            self.minimum_notification_interval = self.notification_interval
        elif self.notification_interval is None:
            self.notification_interval = self.minimum_notification_interval
        return self


# ---------------------------------------------------------------------------
# Open metadata type definitions (MetadataExpert add/update/delete type defs).
#
# These mirror Egeria's OpenMetadataEnumDef / OpenMetadataTypeDef / OpenMetadataTypeDefPatch
# beans, which are deep graphs (attribute definitions, relationship ends, enum elements,
# links to other types by name). Only the fields the .http ground truth documents are
# declared; extra="allow" lets everything else in the bean (relationshipAttributes, endDefs,
# propagationRule, validEntityDefs, ...) pass through unchanged rather than being silently
# dropped by PyegeriaModel's extra="ignore" -- see the CLAUDE.md gotcha on request models.
# ---------------------------------------------------------------------------
class OpenMetadataEnumDef(PyegeriaModel):
    model_config = ConfigDict(extra='allow')
    class_: Annotated[Literal["OpenMetadataEnumDef"], Field(alias="class")]
    name: str
    description: str | None = None
    element_defs: list[dict[str, Any]] | None = None
    default_value: dict[str, Any] | None = None


class OpenMetadataTypeDef(PyegeriaModel):
    """An entity, relationship or classification type definition (the bean's concrete subclass is
    chosen by `class`). Links to other types - supertype, attribute types, relationship ends -
    only need the name of the type."""
    model_config = ConfigDict(extra='allow')
    class_: Annotated[Literal["OpenMetadataEntityDef", "OpenMetadataRelationshipDef",
                              "OpenMetadataClassificationDef"], Field(alias="class")]
    name: str
    description: str | None = None
    super_type: dict[str, Any] | None = None
    attribute_definitions: list[dict[str, Any]] | None = None


class OpenMetadataTypeDefPatch(PyegeriaModel):
    """Carries only what changes in a type definition that was added through the API."""
    model_config = ConfigDict(extra='allow')
    class_: Annotated[Literal["OpenMetadataTypeDefPatch"], Field(alias="class")]
    type_def_guid: str
    type_def_name: str
    apply_to_version: int
    description: str | None = None
    attribute_definitions: list[dict[str, Any]] | None = None
