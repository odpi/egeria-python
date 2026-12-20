# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Every name the Egeria directory layout types introduce, kept here and only here.

Two models are named here.

**The specification model (0583, Folder Layout Semantics)**, from Egeria 6.4: a layout's rules are a
DataFolderLayoutSpecification with PathSegmentSpecifications, joined by one relationship per kind of rule::

    LayoutStandardRule --DataFolderLayoutDefinition--> DataFolderLayoutSpecification
    DataFolderLayoutSpecification --PathGrammar--> PathSegmentSpecification          (each segment, declared once)
    folder --AllowedPathSegment | RequiredPathSegment | UncheckedPathSegment--> PathSegmentSpecification
    PathSegmentSpecification --PathSegmentToken--> DataField --DataValueDefinition--> DataClass
    PathSegmentSpecification --PathSegmentContent--> DataStructure --MemberDataField--> DataField
    DataFolderLayoutSpecification --DataFolderLayoutExtension--> DataFolderLayoutSpecification (its base)

"The folder" is the specification itself for the top-level folder, or a directory PathSegmentSpecification. A
folder with at least one AllowedPathSegment is closed; one with none is open (only its RequiredPathSegments are
checked). A DirectorySchemaType then records only what a survey FOUND in a folder; it is no longer checked as a
layout. Source: the model's documentation and the notes of its author for the pyegeria team (2026-12-18), checked
against the open pull request odpi/egeria #9518 at b6da65e9b0. It is NOT yet merged: names may change in review, so
every one is here (``LAYOUT_SPECIFICATION_SOURCE_SHA`` stays pending until it merges).

**The template model** (below the specification section), Egeria's directory layout types before 0583. A
platform with 0583 ignores layouts written this way. They are kept for the old reader, the local checker
(pyegeria.layout.egeria_check) and the translator's template output, until those move.

The template-model types describe the expected layout of the files and directories beneath a directory:

    LayoutStandardRule      a GovernanceRule (a peer of NamingStandardRule) with an enforcementMode
    DirectorySchemaType     a RootSchemaType describing one layout
    PathSegmentAttribute    a SchemaAttribute for one file or directory at one level of a layout
    DirectoryStructureAnnotation, PathViolationAnnotation
                            annotations a folder survey writes (pyegeria reads them; it never creates them)

There is no classification for a governed directory. A layout is bound to a folder by existing relationships:

    folder  --Schema-->         DirectorySchemaType       (a layout private to that folder)
    folder  --GovernedBy-->     LayoutStandardRule  --ImplementedBy-->  DirectorySchemaType   (a shared layout)

and the segments hang from the schema type, ordered by the ``position`` property of their link:

    DirectorySchemaType --AttributeForSchema(position)--> PathSegmentAttribute
    PathSegmentAttribute --NestedSchemaAttribute(position)--> PathSegmentAttribute

Source: odpi/egeria main at c1bea4b08b (2026-12-04): the types archive, the properties classes, the Schema Maker,
Governance Officer and Data Discovery view services, and the folder survey. URL paths are relative to
``/servers/{server}/api/open-metadata/`` and use single-brace placeholders. Every request is a POST except the
type lookup, which is a GET.
"""

LAYOUT_TYPES_SOURCE_SHA = "c1bea4b08baf9ba3b9a16ba0a621f03a0745ca5b"

# =========================================================================================================
# The specification model (0583)
# =========================================================================================================

#: The Egeria commit the 0583 names were checked against: pending until the model merges (checked against the open
#: pull request #9518 at b6da65e9b0).
LAYOUT_SPECIFICATION_SOURCE_SHA = "pending: 0583 is not merged on odpi/egeria"

# --- Types ------------------------------------------------------------------------------------------------
DATA_FOLDER_LAYOUT_SPECIFICATION = "DataFolderLayoutSpecification"   # entity, AuthoredReferenceable
PATH_SEGMENT_SPECIFICATION = "PathSegmentSpecification"              # entity
DATA_FIELD = "DataField"
DATA_CLASS = "DataClass"
DATA_STRUCTURE = "DataStructure"

#: The type whose definition shows that a platform has the specification model (see egeria_layout_gate).
SPECIFICATION_CAPABILITY_TYPE = DATA_FOLDER_LAYOUT_SPECIFICATION

# --- Relationships ----------------------------------------------------------------------------------------
DATA_FOLDER_LAYOUT_DEFINITION = "DataFolderLayoutDefinition"   # LayoutStandardRule -> specification
PATH_GRAMMAR = "PathGrammar"                                   # specification -> segment (declares it)
ALLOWED_PATH_SEGMENT = "AllowedPathSegment"                    # folder -> segment
REQUIRED_PATH_SEGMENT = "RequiredPathSegment"                  # folder -> segment
UNCHECKED_PATH_SEGMENT = "UncheckedPathSegment"                # folder -> segment
PATH_SEGMENT_TOKEN = "PathSegmentToken"                        # segment -> DataField
PATH_SEGMENT_CONTENT = "PathSegmentContent"                    # segment -> DataStructure
DATA_FOLDER_LAYOUT_EXTENSION = "DataFolderLayoutExtension"     # extending specification -> base
DIRECTORY_SCHEMA_TYPE_DEFINITION = "DirectorySchemaTypeDefinition"   # found schema type -> specification
PATH_SEGMENT_DEFINITION = "PathSegmentDefinition"              # found PathSegmentAttribute -> segment
DATA_VALUE_DEFINITION = "DataValueDefinition"                  # DataField -> DataClass
MEMBER_DATA_FIELD = "MemberDataField"                          # DataStructure -> DataField
FOLDER_RULE_RELATIONSHIPS = (ALLOWED_PATH_SEGMENT, REQUIRED_PATH_SEGMENT, UNCHECKED_PATH_SEGMENT)

# --- Properties classes -----------------------------------------------------------------------------------
DATA_FOLDER_LAYOUT_SPECIFICATION_PROPERTIES = "DataFolderLayoutSpecificationProperties"
PATH_SEGMENT_SPECIFICATION_PROPERTIES = "PathSegmentSpecificationProperties"
ALLOWED_PATH_SEGMENT_PROPERTIES = "AllowedPathSegmentProperties"
REQUIRED_PATH_SEGMENT_PROPERTIES = "RequiredPathSegmentProperties"
UNCHECKED_PATH_SEGMENT_PROPERTIES = "UncheckedPathSegmentProperties"
PATH_SEGMENT_TOKEN_PROPERTIES = "PathSegmentTokenProperties"
PATH_SEGMENT_CONTENT_PROPERTIES = "PathSegmentContentProperties"
DATA_FOLDER_LAYOUT_EXTENSION_PROPERTIES = "DataFolderLayoutExtensionProperties"
DATA_FOLDER_LAYOUT_DEFINITION_PROPERTIES = "DataFolderLayoutDefinitionProperties"
DATA_FIELD_PROPERTIES = "DataFieldProperties"
DATA_CLASS_PROPERTIES = "DataClassProperties"
DATA_STRUCTURE_PROPERTIES = "DataStructureProperties"
MEMBER_DATA_FIELD_PROPERTIES = "MemberDataFieldProperties"
DATA_VALUE_DEFINITION_PROPERTIES = "DataValueDefinitionProperties"
#: The classification (and its properties class) the publisher sets, when given zones, on each element it creates.
ZONE_MEMBERSHIP = "ZoneMembership"
ZONE_MEMBERSHIP_PROPERTIES = "ZoneMembershipProperties"
PROPERTIES_CLASS_BY_RULE = {ALLOWED_PATH_SEGMENT: ALLOWED_PATH_SEGMENT_PROPERTIES,
                            REQUIRED_PATH_SEGMENT: REQUIRED_PATH_SEGMENT_PROPERTIES,
                            UNCHECKED_PATH_SEGMENT: UNCHECKED_PATH_SEGMENT_PROPERTIES}

# --- Property names ---------------------------------------------------------------------------------------
# The specification (an AuthoredReferenceable)
QUALIFIED_NAME = "qualifiedName"
DISPLAY_NAME = "displayName"
DESCRIPTION = "description"
VERSION_IDENTIFIER = "versionIdentifier"
ADDITIONAL_PROPERTIES = "additionalProperties"
APPLIES_TO = "appliesTo"
CATEGORY = "category"
# A path segment (segmentType, namePattern and artifactRole are named in the template section)
TOKEN_SEPARATOR = "tokenSeparator"
KEY_SEPARATOR = "keySeparator"
# The folder rules
LABEL = "label"
# MULTIPLE (template section): on AllowedPathSegment; unset means more than one may match
WHEN_ABSENT = "whenAbsent"
WHEN_PRESENT = "whenPresent"
FOR_EACH_TOKENS = "forEachTokens"
# A token
TOKEN_NAME = "tokenName"
# POSITION (template section)
TOKEN_KEY = "tokenKey"
OPTIONAL = "optional"
WHEN_TOKEN_NAME = "whenTokenName"
WHEN_VALUES = "whenValues"
REQUIRED_WHEN_TOKEN_NAME = "requiredWhenTokenName"
REQUIRED_WHEN_VALUES = "requiredWhenValues"
RECORD_VALUE = "recordValue"
# A data field and its data class
IS_NULLABLE = "isNullable"
DATA_PATTERNS = "dataPatterns"
VALUE_LIST = "valueList"

#: The qualifiedName of a specification is ``DataFolderLayoutSpecification::<profile id>::<version>``: several versions
#: of one profile can be active at once. A segment's is the specification's, ``::``, then its path (directories end
#: in ``/``), the convention Egeria's own Adopt Directory Layout action follows.
SPECIFICATION_QN_PREFIX = f"{DATA_FOLDER_LAYOUT_SPECIFICATION}::"
#: The specification itself stands for the top-level folder in a rule.
TOP_FOLDER = "."

# --- Survey results ---------------------------------------------------------------------------------------
#: The key of the governing specification's qualified name in a conformance annotation's jsonProperties.
LAYOUT_SPECIFICATION_KEY = "layoutSpecification"
#: The same key before 0583; older surveys' annotations still carry it.
LAYOUT_STANDARD_KEY = "layoutStandard"
#: The key of the broken rule's label in a violation.
RULE_ID = "ruleId"
#: The four violation types the specification model adds (the other four are below, VIOLATION_MISSING_REQUIRED ...);
#: SPECIFICATION_VIOLATION_TYPES lists all eight.
VIOLATION_MISNAMED = "MISNAMED"
VIOLATION_MISSING_CONTENT_FIELD = "MISSING_CONTENT_FIELD"
VIOLATION_INVALID_CONTENT_VALUE = "INVALID_CONTENT_VALUE"
VIOLATION_UNREADABLE_CONTENT = "UNREADABLE_CONTENT"

# --- Data Designer requests (relative to /servers/{server}/api/open-metadata/) ----------------------------
DATA_DESIGNER = "data-designer"
SPECIFICATIONS = f"{DATA_DESIGNER}/data-folder-layout-specifications"
SPECIFICATION_UPDATE = f"{DATA_DESIGNER}/data-folder-layout-specifications/{{specificationGUID}}/update"
SPECIFICATION_RETRIEVE = f"{DATA_DESIGNER}/data-folder-layout-specifications/{{specificationGUID}}/retrieve"
SEGMENTS = f"{DATA_DESIGNER}/path-segment-specifications"
SEGMENT_UPDATE = f"{DATA_DESIGNER}/path-segment-specifications/{{segmentGUID}}/update"
FOLDER_RULE_PATHS = {
    ALLOWED_PATH_SEGMENT: f"{DATA_DESIGNER}/data-folder-layouts/folders/{{folderGUID}}/allowed-path-segments/"
                          f"{{segmentGUID}}/{{verb}}",
    REQUIRED_PATH_SEGMENT: f"{DATA_DESIGNER}/data-folder-layouts/folders/{{folderGUID}}/required-path-segments/"
                           f"{{segmentGUID}}/{{verb}}",
    UNCHECKED_PATH_SEGMENT: f"{DATA_DESIGNER}/data-folder-layouts/folders/{{folderGUID}}/unchecked-path-segments/"
                            f"{{segmentGUID}}/{{verb}}",
}
PATH_SEGMENT_TOKEN_LINK = (f"{DATA_DESIGNER}/path-segment-specifications/{{segmentGUID}}/path-segment-tokens/"
                           f"{{dataFieldGUID}}/{{verb}}")
PATH_SEGMENT_CONTENT_LINK = (f"{DATA_DESIGNER}/path-segment-specifications/{{segmentGUID}}/path-segment-contents/"
                             f"{{dataStructureGUID}}/{{verb}}")
EXTENSION_LINK = (f"{DATA_DESIGNER}/data-folder-layout-specifications/{{extensionGUID}}/extended-data-folder-layouts/"
                  f"{{baseGUID}}/{{verb}}")
LAYOUT_DEFINITION_LINK = (f"{DATA_DESIGNER}/governance-definitions/{{ruleGUID}}/data-folder-layout-definitions/"
                          f"{{specificationGUID}}/{{verb}}")
DATA_FIELDS = f"{DATA_DESIGNER}/data-fields"
DATA_FIELD_UPDATE = f"{DATA_DESIGNER}/data-fields/{{dataFieldGUID}}/update"
DATA_CLASSES = f"{DATA_DESIGNER}/data-value-specifications"          # a DataClass is a data value specification
DATA_CLASS_UPDATE = f"{DATA_DESIGNER}/data-value-specifications/{{dataClassGUID}}/update"
DATA_STRUCTURES = f"{DATA_DESIGNER}/data-structures"
DATA_STRUCTURE_UPDATE = f"{DATA_DESIGNER}/data-structures/{{dataStructureGUID}}/update"
DATA_CLASS_DEFINITION_LINK = (f"{DATA_DESIGNER}/data-definitions/{{dataDefinitionGUID}}/"
                              f"data-value-specification-definition/{{dataClassGUID}}/{{verb}}")
MEMBER_DATA_FIELD_LINK = (f"{DATA_DESIGNER}/data-structures/{{dataStructureGUID}}/member-data-fields/"
                          f"{{dataFieldGUID}}/{{verb}}")
#: Any element's GUID from its qualifiedName (a type-free lookup).
GUID_BY_UNIQUE_NAME = "classification-explorer/elements/guid-by-unique-name"

# =========================================================================================================
# The template model (before 0583)
# =========================================================================================================

# --- Type names -------------------------------------------------------------------------------------------
LAYOUT_STANDARD_RULE = "LayoutStandardRule"                       # entity, GovernanceRule
DIRECTORY_SCHEMA_TYPE = "DirectorySchemaType"                     # entity, RootSchemaType
PATH_SEGMENT_ATTRIBUTE = "PathSegmentAttribute"                   # entity, SchemaAttribute
DIRECTORY_STRUCTURE_ANNOTATION = "DirectoryStructureAnnotation"   # entity, Annotation
PATH_VIOLATION_ANNOTATION = "PathViolationAnnotation"             # entity, RequestForAction annotation

TYPE_NAMES = (LAYOUT_STANDARD_RULE, DIRECTORY_SCHEMA_TYPE, PATH_SEGMENT_ATTRIBUTE, DIRECTORY_STRUCTURE_ANNOTATION,
              PATH_VIOLATION_ANNOTATION)

#: The type whose definition shows that a platform has the layout types (see egeria_layout_gate).
CAPABILITY_TYPE = LAYOUT_STANDARD_RULE

# --- Relationships used by a layout (all existed before the layout types) ---------------------------------
GOVERNED_BY = "GovernedBy"                    # GovernanceDefinition <-> Referenceable
SCHEMA = "Schema"                             # Referenceable -> SchemaType, at most one at each end
#: rule -> DirectorySchemaType: the template model only (0583 uses DATA_FOLDER_LAYOUT_DEFINITION)
IMPLEMENTED_BY = "ImplementedBy"
ATTRIBUTE_FOR_SCHEMA = "AttributeForSchema"   # ComplexSchemaType -> SchemaAttribute, with position
NESTED_SCHEMA_ATTRIBUTE = "NestedSchemaAttribute"   # SchemaAttribute -> SchemaAttribute, with position

# --- Properties classes -----------------------------------------------------------------------------------
LAYOUT_STANDARD_RULE_PROPERTIES = "LayoutStandardRuleProperties"
DIRECTORY_SCHEMA_TYPE_PROPERTIES = "DirectorySchemaTypeProperties"
PATH_SEGMENT_ATTRIBUTE_PROPERTIES = "PathSegmentAttributeProperties"
DIRECTORY_STRUCTURE_ANNOTATION_PROPERTIES = "DirectoryStructureAnnotationProperties"
PATH_VIOLATION_ANNOTATION_PROPERTIES = "PathViolationAnnotationProperties"
ATTRIBUTE_FOR_SCHEMA_PROPERTIES = "AttributeForSchemaProperties"
NESTED_SCHEMA_ATTRIBUTE_PROPERTIES = "NestedSchemaAttributeProperties"

# --- Property names and values ----------------------------------------------------------------------------
ENFORCEMENT_MODE = "enforcementMode"
ENFORCEMENT_MODES = ("enforced", "advisory")
SEGMENT_TYPE = "segmentType"
SEGMENT_TYPE_DIRECTORY = "directory"
SEGMENT_TYPE_FILE = "file"
SEGMENT_TYPES = (SEGMENT_TYPE_DIRECTORY, SEGMENT_TYPE_FILE)
NAME_PATTERN = "namePattern"
#: On a template-model PathSegmentAttribute only: 0583 removes it (a RequiredPathSegment relationship says it).
LEGACY_SEGMENT_REQUIRED = "required"
MULTIPLE = "multiple"
ARTIFACT_ROLE = "artifactRole"
POSITION = "position"
PROPOSED_TEMPLATE = "proposedTemplate"
HOMOGENEITY = "homogeneity"
CONFORMANCE_SCORE = "conformanceScore"
RULE_VIOLATED = "ruleViolated"
OFFENDING_PATH = "offendingPath"
EXPECTED_PATTERN = "expectedPattern"

#: The qualifiedName prefix Egeria's own adopt action gives a schema type (``DirectorySchemaType::<name>``).
DIRECTORY_SCHEMA_TYPE_QN_PREFIX = f"{DIRECTORY_SCHEMA_TYPE}::"
#: The qualifiedName prefix Egeria's own adopt action gives a rule (``LayoutStandardRule::<name>``).
LAYOUT_STANDARD_RULE_QN_PREFIX = f"{LAYOUT_STANDARD_RULE}::"

# --- The folder survey and the adopt action (names only; run with AutomatedCuration) ----------------------
FOLDER_SURVEY = "FileSurvey::survey-folder"
LAYOUT_ANALYSIS = "layoutAnalysis"                       # folder survey request parameter
LAYOUT_ANALYSIS_VALUES = ("NONE", "VALIDATE", "VALIDATE_OR_PROPOSE")
MAX_PATH_VIOLATIONS = "maxPathViolations"                # folder survey request parameter

#: The annotationType values of a PathViolationAnnotation, one per kind of violation (odpi/egeria #9500, b66fa79c:
#: SurveyFolderAnnotationType, which replaced the single "Path Violation").
MISSING_REQUIRED_PATH = "Missing Required Path"
UNEXPECTED_FILE = "Unexpected File"
UNEXPECTED_DIRECTORY = "Unexpected Directory"
TOO_MANY_PATH_MATCHES = "Too Many Path Matches"
PATH_VIOLATION_ANNOTATION_TYPES = (MISSING_REQUIRED_PATH, UNEXPECTED_FILE, UNEXPECTED_DIRECTORY, TOO_MANY_PATH_MATCHES)
#: The annotationType a PathViolationAnnotation had before #9500; older surveys' annotations still carry it.
PATH_VIOLATION_LEGACY_ANNOTATION_TYPE = "Path Violation"

#: The folder survey's own violation types (PathViolationType in file-survey-connectors, read at 9df0ebe131), and the
#: annotationType FolderSurveyService gives each one's PathViolationAnnotation.
VIOLATION_MISSING_REQUIRED = "MISSING_REQUIRED"
VIOLATION_UNEXPECTED_FILE = "UNEXPECTED_FILE"
VIOLATION_UNEXPECTED_DIRECTORY = "UNEXPECTED_DIRECTORY"
VIOLATION_TOO_MANY = "TOO_MANY"
ANNOTATION_TYPE_BY_VIOLATION_TYPE = {
    VIOLATION_MISSING_REQUIRED: MISSING_REQUIRED_PATH,
    VIOLATION_UNEXPECTED_FILE: UNEXPECTED_FILE,
    VIOLATION_UNEXPECTED_DIRECTORY: UNEXPECTED_DIRECTORY,
    VIOLATION_TOO_MANY: TOO_MANY_PATH_MATCHES,
}
#: The annotationType of the four violation types the specification model adds (SurveyFolderAnnotationType,
#: odpi/egeria #9518).
MISNAMED_PATH = "Misnamed Path"
MISSING_FILE_FIELD = "Missing File Field"
INVALID_FILE_FIELD = "Invalid File Field"
UNREADABLE_FILE_CONTENT = "Unreadable File Content"
SPECIFICATION_ANNOTATION_TYPE_BY_VIOLATION_TYPE = {
    **ANNOTATION_TYPE_BY_VIOLATION_TYPE,
    VIOLATION_MISNAMED: MISNAMED_PATH,
    VIOLATION_MISSING_CONTENT_FIELD: MISSING_FILE_FIELD,
    VIOLATION_INVALID_CONTENT_VALUE: INVALID_FILE_FIELD,
    VIOLATION_UNREADABLE_CONTENT: UNREADABLE_FILE_CONTENT,
}
#: The keys of a PathViolationAnnotation's actionProperties where the folder survey puts violationType, ruleId and
#: layoutSpecification (FolderSurveyService, #9518).
ACTION_PROPERTIES = "actionProperties"
#: The eight violation types of the specification model, each with its own annotationType on the
#: PathViolationAnnotation (pyegeria.layout.survey_results reads them).
SPECIFICATION_VIOLATION_TYPES = (VIOLATION_MISSING_REQUIRED, VIOLATION_UNEXPECTED_FILE, VIOLATION_UNEXPECTED_DIRECTORY,
                                 VIOLATION_MISNAMED, VIOLATION_TOO_MANY, VIOLATION_MISSING_CONTENT_FIELD,
                                 VIOLATION_INVALID_CONTENT_VALUE, VIOLATION_UNREADABLE_CONTENT)

#: Keys of one violation and of the survey's layout results (FolderSurveyService's jsonProperties).
ANNOTATION_TYPE = "annotationType"
VIOLATION_TYPE = "violationType"
CHECKED_COUNT = "checkedCount"
VIOLATION_COUNT = "violationCount"

#: Annotation properties every annotation has since #9500 (AnnotationProperties).
ANNOTATION_SUBJECT = "annotationSubject"
MEASUREMENT_SCOPE = "measurementScope"
MEASUREMENT_STATE = "measurementState"
MEASUREMENT_TIME = "measurementTime"
#: Egeria's MeasurementState values (b66fa79c). The list may grow, so measurementState is free text, not checked.
MEASUREMENT_STATES = ("measured", "nothing found", "not measured", "not applicable", "failed")

#: The adopt action's governance action type: ``<engine>::<request type>``, as the folder surveys are named.
ADOPT_DIRECTORY_LAYOUT = "FileGovernance::adopt-directory-layout"
ADOPT_LAYOUT_TEMPLATE = "layoutTemplate"                 # request parameters
ADOPT_ENFORCEMENT_MODE = "enforcementMode"
ADOPT_MINIMUM_HOMOGENEITY = "minimumHomogeneity"
ADOPT_DIRECTORY = "directory"                            # action targets
ADOPT_PROPOSED_LAYOUT = "proposedLayout"
ADOPT_DIRECTORY_LAYOUT_TARGET = "directoryLayout"
ADOPT_LAYOUT_STANDARD_RULE_TARGET = "layoutStandardRule"

# --- View services ----------------------------------------------------------------------------------------
GOVERNANCE_OFFICER = "governance-officer"
SCHEMA_MAKER = "schema-maker"
DATA_DISCOVERY = "data-discovery"
VALID_METADATA = "valid-metadata"

# --- URL paths --------------------------------------------------------------------------------------------
GOVERNANCE_DEFINITIONS = f"{GOVERNANCE_OFFICER}/governance-definitions"
GOVERNANCE_DEFINITION_UPDATE = f"{GOVERNANCE_OFFICER}/governance-definitions/{{governanceDefinitionGUID}}/update"
GOVERNANCE_DEFINITIONS_BY_SEARCH_STRING = f"{GOVERNANCE_OFFICER}/governance-definitions/by-search-string"

SCHEMA_TYPES = f"{SCHEMA_MAKER}/schema-types"
SCHEMA_TYPE_UPDATE = f"{SCHEMA_MAKER}/schema-types/{{schemaTypeGUID}}/update"
SCHEMA_TYPE_RETRIEVE = f"{SCHEMA_MAKER}/schema-types/{{schemaTypeGUID}}/retrieve"
SCHEMA_TYPES_BY_NAME = f"{SCHEMA_MAKER}/schema-types/by-name"
SCHEMA_TYPES_BY_SEARCH_STRING = f"{SCHEMA_MAKER}/schema-types/by-search-string"
SCHEMA_ATTRIBUTES = f"{SCHEMA_MAKER}/schema-attributes"
SCHEMA_ATTRIBUTE_UPDATE = f"{SCHEMA_MAKER}/schema-attributes/{{schemaAttributeGUID}}/update"
SCHEMA_ATTRIBUTE_RETRIEVE = f"{SCHEMA_MAKER}/schema-attributes/{{schemaAttributeGUID}}/retrieve"
ATTRIBUTE_FOR_SCHEMA_ATTACH = (f"{SCHEMA_MAKER}/schema-types/{{schemaTypeGUID}}/attribute-for-schema/"
                               f"{{nestedSchemaAttributeGUID}}/attach")
ATTRIBUTE_FOR_SCHEMA_DETACH = (f"{SCHEMA_MAKER}/schema-types/{{schemaTypeGUID}}/attribute-for-schema/"
                               f"{{nestedSchemaAttributeGUID}}/detach")
NESTED_SCHEMA_ATTRIBUTE_ATTACH = (f"{SCHEMA_MAKER}/schema-attributes/{{schemaAttributeGUID}}/nested-schema-attributes/"
                                  f"{{nestedSchemaAttributeGUID}}/attach")
NESTED_SCHEMA_ATTRIBUTE_DETACH = (f"{SCHEMA_MAKER}/schema-attributes/{{schemaAttributeGUID}}/nested-schema-attributes/"
                                  f"{{nestedSchemaAttributeGUID}}/detach")
SCHEMA_ATTACH = f"{SCHEMA_MAKER}/elements/{{elementGUID}}/schema-types/{{schemaTypeGUID}}/attach"

ASSOCIATED_ANNOTATIONS = f"{DATA_DISCOVERY}/elements/{{elementGUID}}/associated-annotations"
NEW_ANNOTATIONS = f"{DATA_DISCOVERY}/survey-reports/{{surveyReportGUID}}/new-annotations"

ELEMENT_BY_GUID = "classification-explorer/elements/{elementGUID}"
RELATED_ELEMENTS = ("classification-explorer/elements/{elementGUID}/by-relationship/{relationshipTypeName}"
                    "?startingAtEnd={startingAtEnd}")

TYPE_DEF_BY_NAME = f"{VALID_METADATA}/open-metadata-types/name/{{typeName}}"

# --- Response keys --------------------------------------------------------------------------------------------
ROOT_ELEMENTS_LIST_KEY = "elements"
"""The list field of Egeria's OpenMetadataRootElementsResponse. The by-name and by-search-string requests of Schema
Maker and Governance Officer, Classification Explorer's by-relationship request, and Data Discovery's
associated-annotations and new-annotations requests all answer with that class. The key is left out when nothing
matches. Other responses may name their list differently: use this key only where the answer is that class."""
