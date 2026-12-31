"""
This file contains display-related constants and formatting functions for Egeria Markdown processing
"""
import importlib.resources
import json
import os

import inflect
from loguru import logger
from rich.markdown import Markdown

from pyegeria.core._globals import DEBUG_LEVEL
from pyegeria.core.logging_configuration import config_logging

inflect_engine = inflect.engine()

EGERIA_ROOT_PATH = os.environ.get("EGERIA_ROOT_PATH", "/home/jovyan")
EGERIA_INBOX_PATH = os.environ.get("EGERIA_INBOX_PATH", "loading-bay/dr_egeria_inbox")

# Constants for compact resource loading
USE_COMPACT_RESOURCES = True
COMPACT_RESOURCE_DIR = str(importlib.resources.files("md_processing") / "data" / "compact_commands")
COMPACT_FAMILIES = []  # Empty list means all families are loaded

# Constants for element labels
GLOSSARY_NAME_LABELS = ["Glossary Name", "Glossary", "Glossaries", "Owning Glossary", "In Glossary"]

TERM_NAME_LABELS = ["Glossary Term Name", "Glossary Term", "Glossary Terms", "Term Name", "Term", "Terms", "Term Names"]
PROJECT_NAME_LABELS = ["Project Name", "Project", "Project Names", "Projects"]
BLUEPRINT_NAME_LABELS = ["Solution Blueprint Name", "Solution Blueprint", "Solution Blueprints", "Blueprint Name",
                         "Blueprint", "Blueprints"]
COMPONENT_NAME_LABELS = ["Solution Component Name", "Solution Component", "Solution Components", "Component Name",
                         "Component", "Components", "Parent Components", "Parent Component"]
SOLUTION_ROLE_LABELS = ["Solution Role Name", "Solution Role", "Solution Roles", "Role Name", "Role", "Roles"]
SOLUTION_ACTOR_ROLE_LABELS = ["Solution Actor Role Name", "Solution Actor Role Names", "Solution Actor Role",
                              "Solution Actor Roles", "Actor Role Name", "Actor Role", "Actor Roles",
                              "Actor Role Names"]
SOLUTION_LINKING_ROLE_LABELS = ["Solution Linking Role Name", "Solution Linking Role Names", "Solution Linking Role",
                                "Solution Linking Roles", "Linking Role Name", "Linking Role", "Linking Roles",
                                "Linking Role Names"]
OUTPUT_LABELS = ["Output", "Output Format"]
SEARCH_LABELS = ['Search String', 'Filter']
GUID_LABELS = ['GUID', 'guid']

# Constants for output formats
ELEMENT_OUTPUT_FORMATS = ["LIST", "DICT", "MD", "FORM", "REPORT"]

# Constants for term relationships
TERM_RELATIONSHPS = ["Synonym", "Translation", "PreferredTerm", "TermISATYPEOFRelationship", "TermTYPEDBYRelationship",
                     "Antonym", "ReplacementTerm", "ValidValue", "TermHASARelationship", "RelatedTerm",
                     "ISARelationship"]

# List of supported md_commands
GOV_LINK_LIST = ["Link Governance Drivers", "Link Drivers", "Detach Governance Drivers", "Detach Drivers",
                 "Link Governance Policies", "Link Policies", "Detach Governance Policies", "Detach Policies",
                 "Link Governance Controls", "Link Controls", "Detach Governance Controls", "Detach Controls",
                 "Link Regulator", "Detach Regulator",
                 "Link Regulation", "Detach Regulation",
                 ]

GOV_COM_LIST = ["Create Business Imperative", "Update Business Imperative",
                "Create Regulation Article Definition", "Update Regulation Article Definition",
                "Create Threat Definition", "Update Threat Definition",
                "Create Governance Principle", "Update Governance Principle",
                "Create Governance Obligation", "Update Governance Obligation",
                "Create Governance Approach", "Update Governance Approach",
                "Create Governance Strategy", "Update Governance Strategy",
                "Create Regulation", "Create Regulation Definition", "Update Regulation",
                "Update Regulation Definition",
                "Create Governance Control:", "Update Governance Control",
                "Create Governance Rule:", "Update Governance Rule",
                "Create Service Level Objective", "Update Service Level Objective",
                "Create Governance Process", "Update Governance Process",
                "Create Governance Responsibility", "Update Governance Responsibility",
                "Create Governance Procedure", "Update Governance Procedure",
                "Create Security Access Control", "Update Security Access Control",
                "Create Naming Standard Rule", "Update Naming Standard Rule",
                "Create Certification Type", "Update Certification Type",
                "Create License Type", "Update License Type",

                ]

COLLECTION_SUBTYPES = [
    "Collection", "Root Collection", "Home Collection", "Collection Folder",
    "Namespace", "Results Set", "Recent Access", "Work Item List", "Folio",
    "Data Sharing Hub", "DataSharingRequest",
    "Digital Product", "Digital Product Catalog", "Digital Product Family",
    "Agreement", "Digital Subscription", "Data Sharing Agreement", "Data Dictionary", "Data Spec",
    "Glossary", "Security Group", "Security List", "Security Role",
    "Skill Set", "Reference List", "Report Type", "Report Spec", "Question Spec", "Working Set",
    "Event Set", "Context Event Collection", "IT Subsystem", "Naming Standard Rule Set", "Software Archive",
    "Concept Model", "Business Capability",
    # SubjectAreaProperties extends CollectionProperties (odpi/egeria origin/main 0b7ee0fb); the compact
    # spec has had Create Subject Area all along but nothing registered it.
    "Subject Area",
]

SIMPLE_BASE_COLLECTIONS: set = set(COLLECTION_SUBTYPES) | {
    "Reference List", "namespacePath", "Subscription", "Folder",
    "Context Event Collection", "Name Space Collection",
    "Event Set Collection", "Naming Standard Ruleset"
}
LIST_COMMANDS = {"Run Report"}

SIMPLE_COLLECTIONS: set = set()
for element in SIMPLE_BASE_COLLECTIONS:
    SIMPLE_COLLECTIONS.add(f"Create {element}")
    SIMPLE_COLLECTIONS.add(f"Update {element}")
    plural = inflect_engine.plural_noun(element)
    SIMPLE_COLLECTIONS.add(f"Create {plural}")
    SIMPLE_COLLECTIONS.add(f"Update {plural}")

COLLECTIONS_LIST = []

PROJECT_SUBTYPES = ["Project", "Campaign", "Task", "Study Project", "Personal Project",
                    "Experiment", "Glossary Project", "Governance Project"]
PROJECT_COMMANDS = []
for proj_type in PROJECT_SUBTYPES:
    PROJECT_COMMANDS.append(f"Create {proj_type}")
    PROJECT_COMMANDS.append(f"Update {proj_type}")

LINK_EXT_REF = ["Link External Reference", "Link Referenceable->External Reference", "Attach External Reference",
                "Detach External Reference", "Detach External Reference Link", "Link External Data Source",
                "Link External Model Source", "Detach External Data Source", "Detach External Model Source", ]

LINK_MEDIA = ["Link Related Media", "Link Referenceable->Related Media", "Attach Related Media",
              "Attach Media Reference Link",
              "Detach Related Media", "Detach Related Media Link", "Detach Media Reference Link"]

LINK_CITED_DOC = ["Link Cited Document", "Link Referenceable->Cited Document", "Attach Cited Document",
                  "Attach Cited Document Link",
                  "Detach Cited Document", "Detach Cited Document Link", ]

EXT_REF_UPSERT = ["Create External Reference", "Update External Reference",
                  "Create Related Media", "Update Related Media",
                  "Create Cited Document", "Update Cited Document",
                  "Create External Data Source", "Update External Data Source", "Create External Model Source",
                  "Update External Model Source", ]
EXT_REF_COMMANDS = EXT_REF_UPSERT + LINK_EXT_REF + LINK_MEDIA + LINK_CITED_DOC

COLLECTION_CREATE = ["Create Collection", "Update Collection", "Create Digital Product Catalog",
                     "Update Digital Product Catalog",
                     "Create Root Collection", "Update Root Collection", "Create Folder", "Update Folder",
                     ]
FEEDBACK_COMMANDS = ["Create Comment", "Update Comment", "Create Journal Entry",
                     "Create Informal Tag", "Update Informal Tag", "Link Tag->Element", "Link Tag", "Detach Tag"]

LINK_VERBS = ("Link", "Attach", "Add", "Detach", "Unlink", "Remove")
CREATION_LINK_VERBS = {"Link", "Attach", "Add"}
REMOVAL_LINK_VERBS = {"Detach", "Unlink", "Remove"}
CREATE_VERBS = ("Create", "Update")
VIEW_VERBS = ("View", "List", "Run")
# Classify/Declassify/Reclassify verbs with their synonyms (Set/Unset).
# Reclassify has no synonyms — only used when a classification has properties to change.
CLASSIFY_VERBS = {"Classify", "Set", "Declassify", "Unset", "Reclassify"}
APPLY_CLASSIFICATION_VERBS = {"Classify", "Set"}
REMOVE_CLASSIFICATION_VERBS = {"Declassify", "Unset"}
UPDATE_CLASSIFICATION_VERBS = {"Reclassify"}
ALL_VERBS = set(LINK_VERBS + CREATE_VERBS + VIEW_VERBS) | CLASSIFY_VERBS

command_list = ["Provenance"]
pre_command = "\n---\n==> Processing object_action:"
command_seperator = Markdown("\n---\n")
EXISTS_REQUIRED = "Exists Required"
COMMAND_DEFINITIONS = {}

def _normalize_command(text: str) -> str:
    return " ".join(text.split())


def _split_command(command: str) -> tuple[str, str]:
    normalized = _normalize_command(command)
    parts = normalized.split(maxsplit=1)
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], parts[1]


def _parse_alternate_names(spec: dict) -> list[str]:
    alt = spec.get("alternate_names", "")
    if not alt:
        return []
    if isinstance(alt, list):
        return [_normalize_command(item) for item in alt if item.strip()]
    return [_normalize_command(item) for item in alt.split(";") if item.strip()]


def listed_name_owner(command: str) -> str | None:
    """The command whose alternate names list exactly this name, verb and all, or None."""
    name = _normalize_command(command)
    if _split_command(name)[0] not in ALL_VERBS or name in COMMAND_DEFINITIONS.get("Command Specifications", {}):
        return None
    noun = name.split()[-1]     # a quick test first: this runs for every name when the commands are registered
    return next((key for key, spec in COMMAND_DEFINITIONS.get("Command Specifications", {}).items()
                 if isinstance(spec, dict) and noun in str(spec.get("alternate_names", ""))
                 and name in _parse_alternate_names(spec)), None)


def _expand_command_phrase(verb: str, noun: str, allow_update: bool) -> set[str]:
    if verb in LINK_VERBS:
        phrases = set()
        for v in LINK_VERBS:
            target_noun = noun
            # If we're moving from creation to removal, swap 'to' -> 'from'
            if v in REMOVAL_LINK_VERBS and verb in CREATION_LINK_VERBS:
                if " to " in noun:
                    target_noun = noun.replace(" to ", " from ")
            # If we're moving from removal to creation, swap 'from' -> 'to'
            elif v in CREATION_LINK_VERBS and verb in REMOVAL_LINK_VERBS:
                if " from " in noun:
                    target_noun = noun.replace(" from ", " to ")

            phrases.add(f"{v} {target_noun}".strip())
        return phrases
    if verb in VIEW_VERBS:
        if noun == "Report":
            return {"View Report", "Run Report"}
        return set()
    if verb in CREATE_VERBS:
        if allow_update:
            return {f"{v} {noun}".strip() for v in CREATE_VERBS}
        return {f"{verb} {noun}".strip()}
    return {f"{verb} {noun}".strip()}


def build_command_variants(spec_name: str, spec: dict) -> set[str]:
    variants = set()
    if not spec_name:
        return variants

    base_verb, base_noun = _split_command(spec_name)
    allow_update = bool(spec.get("upsert"))

    def add_phrase(phrase: str) -> None:
        verb, noun = _split_command(phrase)
        if not noun:
            return
        variants.update(_expand_command_phrase(verb, noun, allow_update))

    add_phrase(spec_name)

    for alt in _parse_alternate_names(spec):
        alt_verb, _ = _split_command(alt)
        if alt_verb in ALL_VERBS:
            add_phrase(alt)
        else:
            add_phrase(f"{base_verb} {alt}")

    return {cmd for cmd in variants if cmd}


def build_command_list_from_specs(specs: dict, include_provenance: bool = True) -> list[str]:
    commands = set()
    for name, spec in specs.items():
        if not isinstance(spec, dict):
            continue
        commands.update(build_command_variants(name, spec))
    if include_provenance:
        commands.add("Provenance")
    return sorted(commands)


def get_command_variants_for_specs(spec_names: set[str]) -> set[str]:
    specs = COMMAND_DEFINITIONS.get("Command Specifications", {})
    commands = set()
    for name in spec_names:
        spec = specs.get(name)
        if isinstance(spec, dict):
            commands.update(build_command_variants(name, spec))
    return commands

generic_bodies = {

}

config_logging()
logger.enable("pyegeria")
debug_level = DEBUG_LEVEL


# def load_commands(filename: str) -> None:
#     global COMMAND_DEFINITIONS
#
#     try:
#         config_path = importlib.resources.files("md_processing") / "data" / filename
#         config_str = config_path.read_text(encoding="utf-8")
#         COMMAND_DEFINITIONS = json.loads(config_str)
#
#     except FileNotFoundError:
#         msg = f"ERROR: File {filename} not found."
#         print(ERROR, msg, debug_level)

def load_commands(filename: str = "commands.json") -> None:
    """Read the command specifications and put them in place of the current ones.

    The new list is built complete before it replaces COMMAND_DEFINITIONS, so documents running in other threads
    always see a whole list. Don't change COMMAND_DEFINITIONS in place here.
    """
    global COMMAND_DEFINITIONS, command_list

    definitions = {"Command Specifications": {}}

    # Try loading the provided filename (e.g. commands.json)
    try:
        config_path = importlib.resources.files("md_processing") / "data" / filename
        if config_path.is_file():
            config_str = config_path.read_text(encoding="utf-8")
            try:
                base_data = json.loads(config_str)
                definitions.update(base_data)
                logger.debug(f"Loaded base commands from {filename}")
            except json.JSONDecodeError as json_err:
                logger.error(f"Invalid JSON in {filename}: {json_err.msg}")
                # Don't raise, we might still load compact specs
        else:
            logger.debug(f"Base command file {filename} not found, proceeding with defaults.")
    except Exception as e:
        logger.debug(f"Base command file loading skipped: {e}")

    # Optionally merge compact specs from a separate directory
    if USE_COMPACT_RESOURCES:
        try:
            from md_processing.md_processing_utils.compact_loader import load_compact_specs_from_dir

            if os.path.isdir(COMPACT_RESOURCE_DIR):
                overlay_specs = load_compact_specs_from_dir(
                    COMPACT_RESOURCE_DIR, COMPACT_FAMILIES if COMPACT_FAMILIES else None
                )
                if overlay_specs:
                    # Merge/overlay into base specs
                    definitions["Command Specifications"].update(overlay_specs)
                    logger.debug(
                        f"Loaded {len(overlay_specs)} compact commands from {COMPACT_RESOURCE_DIR}"
                    )
        except Exception as merge_err:
            logger.warning(f"Compact commands merge skipped due to error: {merge_err}")

    new_list = build_command_list_from_specs(definitions.get("Command Specifications", {}))
    COMMAND_DEFINITIONS, command_list = definitions, new_list
    msg = f"Command loading complete. Total commands: {len(command_list)}"
    logger.debug(msg)


def validate_json_file(filename: str) -> tuple[bool, str]:
    """
    Validate a JSON file and return status with error details.

    Returns:
        tuple: (is_valid: bool, message: str)
    """
    try:
        config_path = importlib.resources.files("md_processing") / "data" / filename
        config_str = config_path.read_text(encoding="utf-8")
        json.loads(config_str)
        return True, f"JSON file {filename} is valid"
    except json.JSONDecodeError as e:
        error_msg = (
            f"Invalid JSON at line {e.lineno}, column {e.colno}: {e.msg}\n"
            f"Character position: {e.pos}"
        )
        return False, error_msg
    except Exception as e:
        return False, f"Error reading file: {str(e)}"


def find_json_errors(filename: str, max_errors: int = 10) -> list[str]:
    """
    Attempt to find multiple JSON errors in a file.

    This function tries to parse the JSON and collect error information.
    """
    errors = []
    try:
        config_path = importlib.resources.files("md_processing") / "data" / filename
        config_str = config_path.read_text(encoding="utf-8")

        # Try to parse
        json.loads(config_str)
        return ["No errors found - JSON is valid"]

    except json.JSONDecodeError as e:
        lines = config_str.split('\n')
        error_line = e.lineno - 1  # Convert to 0-indexed

        # Get context
        start = max(0, error_line - 2)
        end = min(len(lines), error_line + 3)

        error_context = []
        for i in range(start, end):
            prefix = ">>> " if i == error_line else "    "
            error_context.append(f"{prefix}Line {i + 1}: {lines[i]}")

        error_msg = (
                f"Error at line {e.lineno}, column {e.colno}: {e.msg}\n" +
                "\n".join(error_context)
        )
        errors.append(error_msg)

    except Exception as e:
        errors.append(f"Unexpected error: {str(e)}")

    return errors


def get_command_spec(command: str, body_type: str = None) -> dict | None:
    global COMMAND_DEFINITIONS

    _canonical_name, spec = resolve_command_spec(command)
    return spec


def resolve_command_spec(command: str) -> tuple[str | None, dict | None]:
    """Resolve a user command (including aliases) to canonical command name + spec."""
    global COMMAND_DEFINITIONS

    normalized_command = " ".join((command or "").split())
    if not normalized_command:
        return None, None

    specs = COMMAND_DEFINITIONS.get('Command Specifications', {})
    direct = specs.get(normalized_command)
    if isinstance(direct, dict):
        return normalized_command, direct

    canonical_name = find_alternate_names(normalized_command)
    if canonical_name:
        resolved = specs.get(canonical_name)
        if isinstance(resolved, dict):
            return canonical_name, resolved

    return None, None


def does_command_match(command: str, alt_names: list[str]) -> bool:
    command_parts = command.split(maxsplit=1)
    if len(command_parts) < 2:
        return False
    verb, _ = command_parts

    if verb in LINK_VERBS:
        synonyms = LINK_VERBS
    elif verb in VIEW_VERBS:
        synonyms = VIEW_VERBS
    elif verb in CREATE_VERBS:
        synonyms = CREATE_VERBS
    else:
        synonyms = (verb,)

    for alt_name in alt_names:
        alt_name = alt_name.strip()
        if not alt_name:
            continue
        alt_verb, alt_terms = _split_command(alt_name)
        if alt_verb in ALL_VERBS and alt_terms:
            alt_name = alt_terms
        for synonym in synonyms:
            tst = f"{synonym} {alt_name}".strip()
            if tst == command:
                return True
    return False


def find_alternate_names(command: str) -> str | None:
    global COMMAND_DEFINITIONS

    comm_spec = COMMAND_DEFINITIONS.get('Command Specifications', {})
    normalized_command = " ".join(command.split())
    if not normalized_command:
        return None
    
    parts = normalized_command.split(maxsplit=1)
    command_verb = parts[0]
    
    # Identify command verb family
    def get_verb_family(verb):
        if verb in LINK_VERBS:
            return "LINK"
        if verb in CREATE_VERBS:
            return "CREATE"
        if verb in VIEW_VERBS:
            return "VIEW"
        return None

    cmd_family = get_verb_family(command_verb)

    # A name that a command lists, verb and all, is that command, whatever its verb: "Add Comment" is Create Comment.
    owner = listed_name_owner(normalized_command)
    if owner:
        return owner

    # Pass 1 & 2: Match alternate names, respecting verb family
    for key, value in comm_spec.items():
        if not isinstance(value, dict):
            continue
        
        spec_verb = value.get('verb', key.split(maxsplit=1)[0])
        spec_family = get_verb_family(spec_verb)
        
        # If verbs families are both known and different, skip
        if cmd_family and spec_family and cmd_family != spec_family:
            continue

        v_str = value.get('alternate_names', "")
        v_list = [item.strip() for item in v_str.split(';') if item.strip()] if v_str else []
        
        # Exact match
        if normalized_command in v_list:
            return key
            
        # Synonym-aware match
        if does_command_match(normalized_command, v_list):
            return key

    # Pass 3: Noun-based fallback, respecting verb family
    for key, value in comm_spec.items():
        if not isinstance(value, dict):
            continue
        
        spec_verb = value.get('verb', key.split(maxsplit=1)[0])
        spec_family = get_verb_family(spec_verb)
        
        if cmd_family and spec_family and cmd_family != spec_family:
            continue
        elif not cmd_family and command_verb != spec_verb:
            # If family is unknown, at least require verb to match exactly if they differ
            continue

        key_parts = key.split(maxsplit=1)
        noun = key_parts[1] if len(key_parts) == 2 else key_parts[0]
        if does_command_match(normalized_command, [noun]):
            return key

    return None


def get_alternate_names(command: str) -> list | None:
    global COMMAND_DEFINITIONS
    return get_command_spec(command).get('alternate_names', None)


def get_attribute(command: str, attrib_name: str) -> dict | None:
    attr = get_command_spec(command)['Attributes']
    if attr:
        for attribute_dict in attr:
            if "Display Name" in attribute_dict:
                return attribute_dict["Display Name"]
    else:
        print("Key not found in the dictionary.")


def get_attribute_labels(command: str, attrib_name: str) -> list | None:
    label_str = get_attribute(command, attrib_name).get('attr_labels', None)
    if label_str:
        return label_str.split(';')
    else:
        print("Key not found in the dictionary.")
        return None


def add_default_upsert_attributes(attributes: list[dict]) -> list[dict]:
    new_attributes = attributes
    # Track existing attribute names to avoid duplicates
    existing_keys = set()
    for attr in attributes:
        if not isinstance(attr, dict):
            continue
        # Support both old {Label: {props}} and new {name: Label, props} structures
        if "name" in attr:
            existing_keys.add(attr["name"])
        else:
            existing_keys.update(attr.keys())

    default_upsert_attributes = [
        {
            "name": "Status",
            "variable_name": "element_status",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "APPROVED",
            "default_value": "ACTIVE",
            "valid_values": "",
            "property_name": "status",
            "existing_element": "",
            "description": "The status of the digital product. There is a list of valid values that this conforms to.",
            "generated": False,
            "style": "Valid Value",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 1,
            "max_cardinality": 1,
            "level": "Advanced",
        },
        {
            "name": "User Defined Status",
            "variable_name": "user_defined_status",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "Pink",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "Only valid if  Status is set to OTHER. User defined & managed status values.",
            "generated": False,
            "style": "Simple",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": 1,
            "level": "Advanced",
        },
        {
            "name": "Category",
            "variable_name": "category",
            "inUpdate": True,
            "attr_labels": "Category Name",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "A user specified category name that can be used for example, to define product types or agreement types.",
            "generated": False,
            "style": "Simple",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": 1,
            "level": "Common",
        },
        {
            "name": "Version Identifier",
            "variable_name": "current_version",
            "inUpdate": True,
            "attr_labels": "Version",
            "examples": "V1.01",
            "default_value": "1.0",
            "valid_values": "",
            "existing_element": "",
            "description": "Published product version identifier.",
            "generated": False,
            "style": "Simple",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": 1,
            "level": "Basic",
        },
        {
            "name": "Identifier",
            "variable_name": "identifier",
            "inUpdate": True,
            "attr_labels": "ID",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "role identifier",
            "generated": False,
            "style": "Simple",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 1,
            "max_cardinality": 1,
            "level": "Basic",
        },
        {
            "name": "Classifications",
            "variable_name": "classifications",
            "inUpdate": True,
            "attr_labels": "classification",
            "examples": "Folder;  RootCollection; ReferenceList; HomeCollection; ResultSet; RecentAccess; WorkItemList; NameSpace ",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "Optionally specify the initial classifications for a collection. Multiple classifications can be specified. ",
            "generated": False,
            "style": "Named DICT",
            "min_cardinality": 0,
            "max_cardinality": 1,
            "level": "Advanced"
        },
        {
            "name": "Is Own Anchor",
            "variable_name": "is_own_anchor",
            "inUpdate": True,
            "attr_labels": "Own Anchor",
            "examples": "",
            "default_value": "True",
            "valid_values": "",
            "existing_element": "",
            "description": "Generally True. ",
            "generated": False,
            "style": "Bool",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 1,
            "max_cardinality": 1,
            "level": "Advanced",
        },
        {
            "name": "Anchor ID",
            "variable_name": "anchor_id",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "Anchor identity for the collection. Typically a qualified name but if display name is unique then it could be used (not recommended)",
            "generated": False,
            "style": "Reference Name",
            "user_specified": True,
            "unique": True,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": 1,
            "level": "Advanced",
        },
        {
            "name": "Parent ID",
            "variable_name": "parent_id",
            "inUpdate": True,
            "attr_labels": "Parent;",
            "examples": "DataDict::MyParent",
            "default_value": "",
            "valid_values": "",
            "existing_element": "DataDicti",
            "description": "Unique name of the parent element.",
            "generated": False,
            "style": "Reference Name",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": 1,
            "level": "Advanced",
            "Journal Entry": "Should the parent be anything or just a collection?"
        },
        {
            "name": "Parent Relationship Type Name",
            "variable_name": "parent_rel_type_name",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "The kind of the relationship to the parent element.",
            "generated": False,
            "style": "Simple",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": 1,
            "level": "Advanced",
            "Journal Entry": "Any restrictions?"
        },
        {
            "name": "Anchor Scope Name",
            "variable_name": "anchor_scope_guid",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "DataDict",
            "description": "Optional qualified name of an anchor scope.",
            "generated": False,
            "style": "Reference Name",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": 1,
            "level": "Advanced",
        },
        {
            "name": "Parent at End1",
            "variable_name": "parent_end1",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "True",
            "valid_values": "",
            "existing_element": "",
            "description": "Is the parent at end1 of the relationship?",
            "generated": False,
            "style": "Bool",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": 1,
            "level": "Advanced",
        },
        {
            "name": "Qualified Name",
            "variable_name": "qualified_name",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "dataField::a data field",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "A unique qualified name for the element. Generated using the qualified name pattern  if not user specified.",
            "qualified_name_pattern": "local_qualifier::namespace::DataDictionary::display_name::version_id",
            "generated": True,
            "style": "QN",
            "user_specified": True,
            "unique": True,
            "input_required": False,
            "min_cardinality": 1,
            "max_cardinality": 1,
            "level": "Common",
        },
        {
            "name": "GUID",
            "variable_name": "guid",
            "inUpdate": True,
            "attr_labels": "Guid; guid",
            "examples": "00585a82-0f7d-45ef-9b87-7078665917a9",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "A system generated unique identifier.",
            "generated": True,
            "style": "GUID",
            "user_specified": False,
            "unique": True,
            "input_required": False,
            "min_cardinality": 1,
            "max_cardinality": 1,
            "level": "Basic",
        },
        {
            "name": "Effective Time",
            "variable_name": "effective_time",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "An ISO-8601 string representing the time to use for evaluating effectivity of the elements related to this one.",
            "generated": False,
            "style": "Simple",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 1,
            "max_cardinality": 1,
            "level": "Advanced",
        },
        {
            "name": "Effective From",
            "variable_name": "effective_from",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "A string in ISO-8601 format that defines the when an element becomes effective (visible).",
            "generated": False,
            "style": "Simple",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": 1,
            "level": "Advanced",
        },
        {
            "name": "Effective To",
            "variable_name": "effective_to",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "A string in ISO-8601 format that defines the when an element is no longer effective (visible).",
            "generated": False,
            "style": "Simple",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 1,
            "max_cardinality": 1,
            "level": "Advanced",
        },
        {
            "name": "Merge Update",
            "variable_name": "merge_update",
            "inUpdate": True,
            "attr_labels": "Merge",
            "examples": "",
            "default_value": "True",
            "valid_values": "",
            "existing_element": "",
            "description": "If True, only those attributes specified in the update will be updated; If False, any attributes not provided during the update will be set to None.",
            "generated": False,
            "style": "Bool",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": 1,
            "level": "Advanced",
        },
        {
            "name": "Additional Properties",
            "variable_name": "additional_properties",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "Additional user defined values organized as name value pairs in a dictionary.",
            "generated": False,
            "style": "Dictionary",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": -1,
            "level": "Advanced",
        },
        {
            "name": "Extended Properties",
            "variable_name": "additional_properties",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "Additional user defined values organized as name value pairs in a dictionary.",
            "generated": False,
            "style": "Named DICT",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": -1,
            "level": "Invisible",
        },
        {
            "name": "External Source GUID",
            "variable_name": "external_source_guid",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "Identifier of an external source that is associated with this element.",
            "generated": False,
            "style": "Simple",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": 1,
            "level": "Advanced",
        },
        {
            "name": "External Source Name",
            "variable_name": "external_source_name",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "Name of an external element that is associated with this element.",
            "generated": False,
            "style": "Simple",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": 1,
            "level": "Advanced",
        },
        {
            "name": "Journal Entry",
            "variable_name": "journal_entry",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "",
            "generated": False,
            "style": "Simple",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": 1,
            "level": "Common",
        },
        {
            "name": "URL",
            "variable_name": "url",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "Link to supporting information",
            "generated": False,
            "style": "Simple",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": 1,
            "level": "Basic",
        },
        {
            "name": "Search Keywords",
            "variable_name": "search_keywords",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "Keywords to facilitate finding the element",
            "generated": False,
            "style": "Simple List",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": 20,
            "level": "Basic",
        },
        {
            "name": "Translation Details",
            "variable_name": "translation_details",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "Allow translation information for the element to be provided.",
            "generated": False,
            "style": "Named DICT",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": -1,
            "level": "Invisible",
        },
        {
            "name": "Supplementary Properties",
            "variable_name": "supplementary_properties",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "Provide supplementary information to the element using the structure of a glossary term",
            "generated": False,
            "style": "Named DICT",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": -1,
            "level": "Advanced",
        },
    ]

    for default_vals in default_upsert_attributes:
        attr_name = default_vals["name"]
        if attr_name in existing_keys:
            # Find the existing attr and update its values IF they are empty or missing
            for attr_dict in attributes:
                # Support both flat and nested structures in the incoming list
                is_match = False
                candidate_vals = {}
                if "name" in attr_dict and attr_dict["name"] == attr_name:
                    is_match = True
                    candidate_vals = attr_dict
                elif attr_name in attr_dict:
                    is_match = True
                    if not isinstance(attr_dict[attr_name], dict):
                        attr_dict[attr_name] = {}
                    candidate_vals = attr_dict[attr_name]
                
                if is_match and isinstance(candidate_vals, dict):
                    for k, v in default_vals.items():
                        # If existing value is missing, empty string, or empty list, use default
                        if k not in candidate_vals or candidate_vals[k] == "" or candidate_vals[k] == []:
                            if v != "" and v != []:
                                candidate_vals[k] = v
                    break
        else:
            new_attributes.append(default_vals)
            existing_keys.add(attr_name)

    return new_attributes


def add_default_link_attributes(attributes: list[dict]) -> list[dict]:
    new_attributes = attributes
    # Track existing attribute names to avoid duplicates
    existing_keys = set()
    for attr in attributes:
        if not isinstance(attr, dict):
            continue
        # Support both old {Label: {props}} and new {name: Label, props} structures
        if "name" in attr:
            existing_keys.add(attr["name"])
        else:
            existing_keys.update(attr.keys())

    default_link_attributes = [
        {
            "name": "Effective Time",
            "variable_name": "effective_time",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "An ISO-8601 string representing the time to use for evaluating effectivity of the elements related to this one.",
            "generated": False,
            "style": "Simple",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 1,
            "max_cardinality": 1,
            "level": "Advanced",
        },
        {
            "name": "Effective From",
            "variable_name": "effective_from",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "A string in ISO-8601 format that defines the when an element becomes effective (visible).",
            "generated": False,
            "style": "Simple",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": 1,
            "level": "Advanced",
        },
        {
            "name": "Effective To",
            "variable_name": "effective_to",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "A string in ISO-8601 format that defines the when an element is no longer effective (visible).",
            "generated": False,
            "style": "Simple",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 1,
            "max_cardinality": 1,
            "level": "Advanced",
        },
        {
            "name": "Extended Properties",
            "variable_name": "additional_properties",
            "inUpdate": True,
            "attr_labels": "",
            "examples": "",
            "default_value": "",
            "valid_values": "",
            "existing_element": "",
            "description": "Additional user defined values organized as name value pairs in a dictionary.",
            "generated": False,
            "style": "Dictionary",
            "user_specified": True,
            "unique": False,
            "input_required": False,
            "min_cardinality": 0,
            "max_cardinality": -1,
            "level": "Invisible",
        }
    ]

    for default_vals in default_link_attributes:
        attr_name = default_vals["name"]
        if attr_name in existing_keys:
            # Find the existing attr and update its values IF they are empty or missing
            for attr_dict in attributes:
                # Support both flat and nested structures in the incoming list
                is_match = False
                candidate_vals = {}
                if "name" in attr_dict and attr_dict["name"] == attr_name:
                    is_match = True
                    candidate_vals = attr_dict
                elif attr_name in attr_dict:
                    is_match = True
                    if not isinstance(attr_dict[attr_name], dict):
                        attr_dict[attr_name] = {}
                    candidate_vals = attr_dict[attr_name]

                if is_match and isinstance(candidate_vals, dict):
                    for k, v in default_vals.items():
                        # If existing value is missing, empty string, or empty list, use default
                        if k not in candidate_vals or candidate_vals[k] == "" or candidate_vals[k] == []:
                            if v != "" and v != []:
                                candidate_vals[k] = v
                    break
        else:
            new_attributes.append(default_vals)
            existing_keys.add(attr_name)

    return new_attributes
