# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Every name the Egeria directory layout types introduce, kept here and only here.

The layout types describe the expected layout of the files and directories beneath a directory:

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
IMPLEMENTED_BY = "ImplementedBy"              # Referenceable -> Referenceable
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
REQUIRED = "required"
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
