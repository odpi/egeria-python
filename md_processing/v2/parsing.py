"""
Standardized parsing logic for Dr.Egeria v2 commands.
Implements the Attribute-First (Spec-Agnostic) parsing strategy.
"""
import asyncio
import re
from difflib import get_close_matches
from typing import Any, Dict, List, Optional
from loguru import logger

import pyegeria.core._globals as pyeg_globals
from md_processing.md_processing_utils.md_processing_constants import get_command_spec, load_commands
import md_processing.md_processing_utils.md_processing_constants as md_constants
from md_processing.md_processing_utils.common_md_utils import normalize_value, split_list_value
from md_processing.md_processing_utils.element_status import EXPLICIT_STATUS_ATTRIBUTES, VALID_STATUS_VALUES
from .extraction import DrECommand
from .utils import parse_key_value, parse_line_list, parse_table

# Valid values our specs used to misspell, by variable_name: normalized old value -> Egeria's (StarRating,
# SequencingOrder). Egeria never had the old ones, so an older document gets the value it meant.
CORRECTED_VALUES = {
    "stars": {normalize_value("NO_RECOMMENDATION"): "NOT_RECOMMENDED"},
    "sort_order": {normalize_value("CREATION_DATA_OLDEST"): "CREATION_DATE_OLDEST"},
}

# Attribute styles whose value names an element in Egeria.
REFERENCE_STYLES = {"Reference Name", "Reference Name List", "GUID"}

# Relationship types with more than one link allowed between two elements, that Detach can name by the link's own GUID.
DETACHED_BY_LINK_GUID = {"AgreementActor", "AgreementItem", "CitedDocumentLink", "DigitalProductDependency",
                         "ExternalReferenceLink", "MediaReference"}


class AttributeFirstParser:
    """
    Parses a DrECommand by mapping its raw attributes to the canonical command specification.
    """
    _valid_values_cache = {}  # key: (prop_name, type_name) -> list[dict]
    
    def __init__(self, command: DrECommand, client: Optional[Any] = None, directive: str = "process"):
        self.command = command
        self.client = client
        self.directive = directive
        self.spec = get_command_spec(f"{command.verb} {command.object_type}")
        self.parsed_attributes = {}
        self.errors = []
        self.warnings = []
        self._label_map: Dict[str, Any] = {}

    async def parse(self) -> Dict[str, Any]:
        if not self.spec:
            logger.error(f"No specification found for command: {self.command.verb} {self.command.object_type}")
            self.errors.append(f"No specification found for command: {self.command.verb} {self.command.object_type}")
            return {
                "attributes": {},
                "valid": False,
                "errors": self.errors,
                "warnings": self.warnings,
                "qualified_name": None
            }

        # Spec can use "Attributes" or "attributes"
        spec_attrs = self.spec.get("Attributes", self.spec.get("attributes", []))
        logger.debug(f"Found {len(spec_attrs)} spec attributes for {self.command.verb} {self.command.object_type}")
        
        # Create a mapping of Label -> Spec Object
        label_map = {}
        for attr_obj in spec_attrs:
            if not isinstance(attr_obj, dict):
                continue
            
            # Check for flattened structure first (common in compact specs)
            if "name" in attr_obj and isinstance(attr_obj.get("variable_name"), str):
                self._add_to_label_map(label_map, attr_obj["name"], attr_obj)
            else:
                # Handle nested structure: {"canonical_name": {details}}
                for canonical_name, details in attr_obj.items():
                    if isinstance(details, dict):
                        self._add_to_label_map(label_map, canonical_name, details)

        logger.debug(f"Label map keys: {list(label_map.keys())}")
        self._label_map = label_map

        # Map provided attributes
        for raw_label, raw_value in self.command.attributes.items():
            match = label_map.get(raw_label.lower())
            if not match:
                # Fallback: if it's not in the spec but contains a GUID or is a link command, preserve it anyway
                # This is useful for link commands with flexible attributes like "Blueprint Parent".
                is_link_cmd = self.command.verb.lower() in {"link", "attach", "add", "unlink", "detach", "remove"}
                
                close_keys = get_close_matches(raw_label.lower(), list(label_map.keys()), n=3, cutoff=0.72)
                
                # Check if it's a common non-ref name (copied from processors.py non_ref_names)
                non_ref_labels = {
                    "display name", "qualified name", "description", "label",
                    "reference abstract", "reference title", "reference description",
                    "abstract", "title", "category", "organization", "url", "license", "copyright",
                    "identifier", "domain", "summary"
                }
                
                if not close_keys and (is_link_cmd or "(guid:" in raw_value or re.search(r'[0-9a-f]{8}-[0-9a-f]{4}', raw_value, re.I)):
                    if raw_label.lower() in non_ref_labels:
                        details = {"style": "Simple", "variable_name": raw_label.lower().replace(" ", "_")}
                    else:
                        details = {"style": "ID", "variable_name": raw_label.lower().replace(" ", "_")}
                    canonical_name = raw_label
                else:
                    suggestions = []
                    for key in close_keys:
                        canonical = label_map[key][0]
                        if canonical not in suggestions:
                            suggestions.append(canonical)
                    if suggestions:
                        msg = f"Unknown attribute label: '{raw_label}'. Did you mean: {', '.join(suggestions)}?"
                    else:
                        msg = f"Unknown attribute label: '{raw_label}'"
                    logger.warning(msg)
                    self.warnings.append(msg)
                    continue
            else:
                canonical_name, details = match
            # print(f"DEBUG: Processing {canonical_name}, style={details.get('style')}, value={raw_value}")
            pre_warnings = len(self.warnings)
            parsed_value = await self._process_attribute_value(raw_value, details)
            if parsed_value is not None:
                # Use canonical_name for compatibility with legacy helpers (e.g. 'Description')
                self.parsed_attributes[canonical_name] = {
                    "value": parsed_value,
                    "raw_value": raw_value,
                    "valid": True,
                    "exists": True,
                    "style": details.get("style", "Simple"),
                    "existing_element": details.get("existing_element", ""),
                    "status": "INFO" if len(self.warnings) == pre_warnings else "WARNING"
                }

        # Check for required attributes and apply defaults
        verb_lower = self.command.verb.lower()
        is_update = verb_lower in {"update", "modify", "patch"}
        
        # Only apply defaults for "creation-like" or "establishment" verbs
        # We skip for updates (to keep them sparse) and for read/delete operations.
        skip_defaults_verbs = {
            "update", "modify", "patch", 
            "delete", "remove", "detach", "unlink",
            "view", "list", "search", "find", "display", "run", "provenance"
        }
        apply_defaults = verb_lower not in skip_defaults_verbs
        
        # Templates have every heading, so a blank one is a value not filled in. These need a value: a required attribute
        # that names an element, and the command's own `required_attributes` (link ends). Without it the request would go
        # out with "None" in its path, or not at all. Other required attributes only need to be there, as before.
        needs_value = set(self.spec.get("required_attributes") or [])
        by_link_guid = self._detaches_by_link_guid()

        for attr_obj in spec_attrs:
            if not isinstance(attr_obj, dict):
                continue
            
            # Identify the canonical name and details
            if "name" in attr_obj and "variable_name" in attr_obj:
                # Flattened structure
                canonical_name = attr_obj["name"]
                details = attr_obj
            else:
                # Nested structure: {"canonical_name": {details}}
                canonical_items = list(attr_obj.items())
                if not canonical_items:
                    continue
                canonical_name, details = canonical_items[0]
                if not isinstance(details, dict):
                    continue

            # If it's an update operation, check if the attribute should even be in an update.
            # If inUpdate is false, then we shouldn't require it during update.
            input_required = details.get("input_required", False)
            if is_update:
                if not details.get("inUpdate", True):
                    input_required = False
                    # If the user provided it, we might want to skip it from parsed_attributes too
                    # but it's already in there from the first loop.
                    # We should probably remove it if it's not allowed in update.
                    if canonical_name in self.parsed_attributes:
                        del self.parsed_attributes[canonical_name]
                    continue
            
            names_element = details.get("style") in REFERENCE_STYLES or bool(details.get("existing_element"))
            if by_link_guid and names_element:
                pass        # the relationship's GUID says which link; its ends may be blank or left out
            elif input_required and canonical_name not in self.parsed_attributes:
                provided_labels = list(self.command.attributes.keys())
                msg = f"Missing required attribute: '{canonical_name}'"
                if provided_labels:
                    msg += f". Provided attributes: {', '.join(provided_labels)}"
                    close_labels = get_close_matches(canonical_name.lower(), [lbl.lower() for lbl in provided_labels], n=2, cutoff=0.72)
                    if close_labels:
                        original = [lbl for lbl in provided_labels if lbl.lower() in set(close_labels)]
                        if original:
                            msg += f". Check label spelling/casing near: {', '.join(original)}"
                self.errors.append(msg)
            elif canonical_name in self.parsed_attributes and (
                    canonical_name in needs_value or (input_required and names_element)):
                value = self.parsed_attributes[canonical_name].get("value")
                if value is None or (isinstance(value, (str, list)) and not value):
                    self.errors.append(f"Required attribute '{canonical_name}' is blank")
            
            # Apply default value if missing or empty and we are in a creation-like operation
            existing = self.parsed_attributes.get(canonical_name)
            is_empty = False
            if existing:
                val = existing.get("value")
                if val is None or (isinstance(val, (str, list)) and not val):
                    is_empty = True

            if (canonical_name not in self.parsed_attributes or is_empty) and apply_defaults:
                default_value = details.get("default_value")
                if default_value is not None and str(default_value).strip() != "" and apply_defaults:
                    logger.debug(f"Applying default value '{default_value}' for {canonical_name}")
                    parsed_default = await self._process_attribute_value(str(default_value), details)
                    if parsed_default is not None:
                         self.parsed_attributes[canonical_name] = {
                            "value": parsed_default,
                            "raw_value": str(default_value),
                            "valid": True,
                            "exists": canonical_name in self.parsed_attributes,
                            "style": details.get("style", "Simple"),
                            "existing_element": details.get("existing_element", ""),
                            "status": "INFO",
                            "is_default": True
                        }

        qn_obj = self.parsed_attributes.get("Qualified Name", self.parsed_attributes.get("qualified_name"))
        qn_value = qn_obj.get("value") if isinstance(qn_obj, dict) else qn_obj

        return {
            "attributes": self.parsed_attributes,
            "valid": len(self.errors) == 0,
            "errors": self.errors,
            "warnings": self.warnings,
            "qualified_name": qn_value
        }

    def _detaches_by_link_guid(self) -> bool:
        """True for a Detach that gives the relationship's own GUID, for a type of link that Dr.Egeria detaches by it."""
        guid = (self.parsed_attributes.get("GUID") or {}).get("value")
        return bool(guid) and self.command.verb.lower() in ("detach", "unlink", "remove") \
            and self.spec.get("OM_TYPE") in DETACHED_BY_LINK_GUID

    def _add_to_label_map(self, label_map: Dict[str, Any], canonical_name: str, details: Dict[str, Any]):
        """Helper to index an attribute by its canonical name and all alternate labels."""
        # Ensure variable_name and name are present so _process_attribute_value can inspect them
        if "variable_name" not in details:
            details["variable_name"] = canonical_name.lower().replace(" ", "_")
        if "name" not in details:
            details["name"] = canonical_name

        label_map[canonical_name.lower()] = (canonical_name, details)
        # Also register snake_case version of canonical_name
        label_map[canonical_name.lower().replace(" ", "_")] = (canonical_name, details)
        alt_labels = details.get("attr_labels", "")
        if alt_labels:
            if isinstance(alt_labels, str):
                # Labels can be comma or semicolon separated
                labels = re.split(r'[,;]', alt_labels)
            elif isinstance(alt_labels, list):
                labels = alt_labels
            else:
                labels = [str(alt_labels)]

            for label in labels:
                l = str(label).strip().lower()
                if l:
                    label_map[l] = (canonical_name, details)

    async def _process_attribute_value(self, value: str, details: dict) -> Any:
        if value is None:
            return None
        value = value.strip()
        style = details.get("style", "Simple")
        value = CORRECTED_VALUES.get(details.get("variable_name"), {}).get(normalize_value(value), value)
        
        if style == "Simple" or style == "ID" or style == "Reference Name":
            val = value
            if not val:
                # If it's a date-like attribute, return None to satisfy Pydantic/SDK
                name = details.get("name", "")
                if any(x in name for x in ["Time", "Date", "From", "To"]):
                    return None
            return val
            
        elif style in {"Boolean", "Bool"}:
            v = str(value).lower()
            return v in {"true", "yes", "1", "on"}
            
        elif style == "Dictionary" or style == "KeyValue":
            return parse_key_value(value)

        elif style == "Table":
            rows = parse_table(value)
            if value and not rows:
                msg = f"'{details.get('name', 'attribute')}' expects a markdown table with a header row; none found"
                if msg not in self.warnings:
                    self.warnings.append(msg)
            return rows

        elif style == "Line List":
            return parse_line_list(value)
            
        elif style in {"Enum", "Enumeration"}:
            v = value
            if not v:
                return v

            enum_type_name = details.get("enum_type")
            if not enum_type_name and details.get("name") == "Domain Identifier":
                enum_type_name = "GovernanceDomains"

            resolved_val = None
            if enum_type_name:
                # Look up in _globals or md_constants
                enum_obj = getattr(pyeg_globals, enum_type_name, None)
                if enum_obj is None:
                    enum_obj = getattr(md_constants, enum_type_name, None)

                if enum_obj is not None:
                    if isinstance(enum_obj, type) and issubclass(enum_obj, pyeg_globals.Enum):
                        resolved_val = pyeg_globals.resolve_enum(enum_obj, v)
                    elif isinstance(enum_obj, (list, set, tuple)):
                        v_norm = normalize_value(v)
                        for item in enum_obj:
                            if normalize_value(str(item)) == v_norm:
                                resolved_val = item
                                break

            if resolved_val is not None:
                return resolved_val

            # Fallback to hardcoded list in spec
            valid_values = details.get("valid_values", [])
            v_norm = normalize_value(v)
            for vv in valid_values:
                if normalize_value(vv) == v_norm:
                    return vv

            # Mismatch handling
            msg = f"Value '{v}' is not a valid enum value for '{enum_type_name or details.get('name', 'attribute')}'"
            if self.directive == "validate":
                self.warnings.append(msg)
            else:
                self.errors.append(msg)
            return v

        elif style in {"Valid Value", "ValidValue"}:
            v = value
            if not v:
                return v

            # Some properties migrated from a hardcoded Egeria enum to a live
            # Valid Metadata Value set (e.g. GovernanceDomain -> the domainIdentifier
            # valid value list, so deployments can extend it without rebuilding
            # Egeria). Old-style enum names (ALL_CAPS_WITH_UNDERSCORES) still need
            # to resolve -- and since the enum's ordinals equal the new set's
            # preferredValue for every value it originally defined, resolving via
            # the old enum directly is more robust than trying to reconstruct the
            # new display-name text algorithmically (e.g. "ALL" -> "All Domains"
            # isn't a mechanical transform). Only new-style names and any
            # deployment-added custom values fall through to the live lookup below.
            legacy_enum_type = details.get("legacy_enum_type")
            if legacy_enum_type:
                enum_obj = getattr(pyeg_globals, legacy_enum_type, None)
                if enum_obj is None:
                    enum_obj = getattr(md_constants, legacy_enum_type, None)
                if enum_obj is not None and isinstance(enum_obj, type) and issubclass(enum_obj, pyeg_globals.Enum):
                    legacy_resolved = pyeg_globals.resolve_enum(enum_obj, v)
                    if legacy_resolved is not None:
                        return legacy_resolved

            if self.client:
                # Resolve property name (e.g., "Resource Use" -> "resourceUse")
                prop_name = details.get("property_name") or details.get("name")
                if not details.get("property_name") and prop_name:
                    parts = re.split(r'[\s_]+', str(prop_name))
                    prop_name = parts[0].lower() + ''.join(x.capitalize() for x in parts[1:])
                
                type_name = details.get("type_name")
                if not type_name:
                    type_name = None
                map_name = details.get("map_name")

                try:
                    vm_client = getattr(self.client, "valid_metadata", self.client)
                    valid = None
                    
                    # 1. Attempt direct validation call
                    if map_name and hasattr(vm_client, "_async_validate_metadata_map_value"):
                        valid = await vm_client._async_validate_metadata_map_value(prop_name, type_name, map_name, v)
                    elif hasattr(vm_client, "_async_validate_metadata_value"):
                        valid = await vm_client._async_validate_metadata_value(prop_name, type_name, v)
                    
                    if valid is True:
                        return v
                    elif valid is False:
                        # Egeria is the source of truth - failure here might just mean it's a DisplayName
                        # Or it might truly be invalid. We check the list as a fallback.
                        pass
                    
                    # 2. Check Cache for the list (to handle DisplayName -> PreferredValue mapping)
                    cache_key = (prop_name, type_name)
                    if cache_key not in self._valid_values_cache:
                        if hasattr(vm_client, "_async_get_valid_metadata_values"):
                            self._valid_values_cache[cache_key] = await vm_client._async_get_valid_metadata_values(prop_name, type_name)
                        else:
                            self._valid_values_cache[cache_key] = []
                    
                    valid_elements = self._valid_values_cache[cache_key]
                    if isinstance(valid_elements, list) and len(valid_elements) > 0:
                        v_norm = normalize_value(v)
                        for el in valid_elements:
                            pref_val = el.get("preferredValue")
                            disp_name = el.get("displayName")
                            if (pref_val and normalize_value(pref_val) == v_norm) or \
                               (disp_name and normalize_value(disp_name) == v_norm):
                                # Return the preferred value (with correct type)
                                data_type = el.get("dataType", "string").lower()
                                if data_type in ["int", "integer"] and pref_val is not None:
                                    try:
                                        return int(pref_val)
                                    except (ValueError, TypeError):
                                        return pref_val
                                return pref_val
                        
                        # Not in the Egeria list - fatal error
                        self.errors.append(f"Value '{v}' is not a valid metadata value for '{details.get('name')}' (Validated by Egeria)"
                                           + self._element_status_hint(v, details))
                        return v

                except Exception as e:
                    logger.debug(f"Dynamic validation failed for {prop_name}: {e}. Falling back to spec.")

            # 3. Fallback to Specification if offline or server check failed
            valid_values = details.get("valid_values", [])
            v_norm = normalize_value(v)
            for vv in valid_values:
                if normalize_value(vv) == v_norm:
                    return vv

            # Mismatch handling - make it a warning unless it's strictly required
            msg = f"Value '{v}' is not a valid metadata value for '{details.get('name', 'attribute')}'"
            if self.directive == "validate" or not details.get("input_required", False):
                if msg not in self.warnings:
                    self.warnings.append(msg)
            else:
                if msg not in self.errors:
                    self.errors.append(msg)
            return v
            
        elif style in {"List", "NameList", "Simple List", "Reference Name List"}:
            # 6.2.39: a bulleted or multi-line value is one item per bullet, verbatim (a comma inside a
            # bullet stays in it); only a single-line value is split on commas and semicolons.
            if details.get("valid_values"):
                return self._local_enum_list(value, details)
            return split_list_value(value)

        return value

    def _element_status_hint(self, value: Any, details: dict) -> str:
        """Point a value Egeria refuses as the element status to the command's own status attribute.

        The `Status` that `add_default_upsert_attributes` adds (variable `element_status`) is checked against
        Egeria's element statuses (ACTIVE, DELETED, ...). A lifecycle value such as DRAFT belongs in the command's
        Content / Activity / Deployment Status, if it has one that accepts the value.
        """
        if details.get("variable_name") != "element_status":
            return ""
        upper = str(value).strip().upper().replace(" ", "_")
        names = [attr for attr, field in EXPLICIT_STATUS_ATTRIBUTES.items()
                 if upper in VALID_STATUS_VALUES[field] and attr.lower() in self._label_map]
        if not names:
            return ""
        use = " or ".join(f"'{n}'" for n in names)
        return f". '{details.get('name')}' here is the element status; to set {upper}, use {use} instead"

    def _local_enum_list(self, value: str, details: dict) -> list:
        """A list attribute with spec valid_values, checked locally -- Egeria is never asked.

        Used by the report status filters (Limit Result by Status / Content / Deployment / Activity
        Status). Accepts `A, B`, a bulleted list, and the legacy Python/JSON list forms `['A']` /
        `["A", "B"]` (outer brackets and quotes stripped); values are upper-cased with spaces and hyphens
        as underscores. A value not in valid_values is dropped with a WARNING, never an error.
        """
        text = value.strip()
        if text.startswith("[") and text.endswith("]"):
            text = text[1:-1]
        valid = [str(v) for v in details.get("valid_values") or []]
        by_norm = {v.upper(): v for v in valid}
        name = details.get("name", "attribute")
        hint = _LOCAL_LIST_HINTS.get(details.get("variable_name", ""))
        out: list = []
        for item in split_list_value(text) or []:
            item = item.strip().strip("\"'").strip()
            if not item:
                continue
            norm = re.sub(r"[\s\-]+", "_", item).upper()
            if norm in by_norm:
                if by_norm[norm] not in out:
                    out.append(by_norm[norm])
                continue
            msg = (f"'{item}' is not a valid value for '{name}' and was ignored "
                   f"(valid: {', '.join(valid)}).")
            if hint:
                msg += " " + hint.format(value=norm)
            if msg not in self.warnings:
                self.warnings.append(msg)
        return out


# Extra guidance when a value is rejected, keyed by the attribute's variable_name.
_LOCAL_LIST_HINTS = {
    "limit_result_by_status": (
        "{value} is no longer an element status; use Content Status / Deployment Status / Activity Status "
        "(Limit Result by Content Status, Limit Result by Deployment Status, Limit Result by Activity Status) "
        "for lifecycle."),
}

async def parse_dr_egeria_content(text: str) -> List[Dict[str, Any]]:
    """Helper to extract and parse all commands in one go."""
    from .extraction import UniversalExtractor
    extractor = UniversalExtractor(text)
    commands = extractor.extract_commands()
    
    results = []
    for cmd in commands:
        if not cmd.is_command:
            continue
            
        parser = AttributeFirstParser(cmd)
        ir = await parser.parse()
        results.append({
            "verb": cmd.verb,
            "object_type": cmd.object_type,
            "attributes": ir["attributes"],
            "errors": ir["errors"],
            "warnings": ir["warnings"],
            "raw_block": cmd.raw_block
        })
    return results
