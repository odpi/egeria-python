"""
SPDX-License-Identifier: Apache-2.0
Copyright Contributors to the ODPi Egeria project.

Utilities for rendering Egeria elements into various output formats
such as DICT, LIST, Markdown (including Mermaid), and basic HTML.

Exceptions
----------
Functions in this module may raise the following exceptions:
- ValueError: Unsupported or inconsistent output format requests (e.g., LIST/TABLE
  without the required columns); invalid option combinations.
- KeyError: Missing expected keys from provided elements or report specifications.
- TypeError: Incorrect input types (e.g., non-list where a list of dicts is required).
- RuntimeError: Failures in Markdown/HTML conversion or Mermaid rendering helpers.
"""

import copy
from datetime import datetime
import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

from pyegeria.core._globals import MERMAID_GRAPH_TITLES, MERMAID_GRAPHS
from contextlib import contextmanager
from contextvars import ContextVar

from pyegeria.core.utils import (camel_to_title_case, get_item_display_name)
from pyegeria.core.config import settings
from markdown_it import MarkdownIt
from rich.console import Console
from loguru import logger

from pyegeria.view.mermaid_utilities import construct_mermaid_web
from pyegeria.view.base_report_formats import select_report_format, MD_SEPARATOR, get_report_spec_match
from pyegeria.models import to_camel_case

# Flag to control whether Mermaid graphs are normalized for broad compatibility (e.g. Obsidian, PyCharm).
# Egeria often produces Mermaid output using newer syntax features (like @{ shape: ... })
# or with YAML frontmatter that some Markdown renderers do not yet support.
#
# Rules applied when NORMALIZE_MERMAID = True:
# 1. Line Endings: Standardize on \n.
# 2. Frontmatter: Remove leading --- blocks (YAML frontmatter) which can break older parsers.
# 3. Label Escaping: Literal newlines within double-quoted labels are escaped to \n to prevent
#    parsing errors in environments like Obsidian.
# 4. Shape Syntax: Converts @{ shape: type, label: "text" } syntax to standard Mermaid shapes:
#    - 'rounded' or 'stadium' -> (text)
#    - 'diamond' or 'decision' -> {text}
#    - 'circle' -> ((text))
#    - 'hexagon' -> {{text}}
#    - Others (e.g. 'doc') -> [text] (standard square box)
#
# Set to False to preserve native Egeria output for modern Mermaid renderers.
# Control order: env var -> pyegeria config (Environment.egeria_normalize_mermaid) -> default.
def _resolve_normalize_mermaid_flag(default: bool = True) -> bool:
    raw = os.environ.get("PYEGERIA_NORMALIZE_MERMAID")
    if raw is None:
        raw = os.environ.get("EGERIA_NORMALIZE_MERMAID")
    if raw is not None:
        val = str(raw).strip().lower()
        if val in {"1", "true", "yes", "y", "on"}:
            return True
        if val in {"0", "false", "no", "n", "off"}:
            return False

    try:
        from pyegeria.core.config import get_app_config

        cfg = get_app_config()
        cfg_val = getattr(getattr(cfg, "Environment", None), "egeria_normalize_mermaid", None)
        if isinstance(cfg_val, bool):
            return cfg_val
    except Exception:
        pass

    return default


NORMALIZE_MERMAID = _resolve_normalize_mermaid_flag(default=True)

"""
Note on select_report_spec function:

This function and related data structures have been moved back to _output_formats.py.
Please import select_report_spec from pyegeria._output_formats instead of from this module.
"""
# Todo - put this back after testing
console = Console(width=settings.Environment.egeria_width)


MERMAID_ATTRIBUTE_KEYS = {
    "mermaidGraph",
    "anchorMermaidGraph",
    "informationSupplyChainMermaidGraph",
    "fieldLevelLineageGraph",
    "fullLineageMermaidGraph",
    "actionMermaidGraph",
    "localLineageGraph",
    "rootHierarchyMermaidGraph",
    "edgeMermaidGraph",
    "iscImplementationMermaidGraph",
    "iscDataMeshMermaidGraph",
    "iscSystemFabricMermaidGraph",
    "iscDataFabricMermaidGraph",
    "iscDataMappingMermaidGraph",
    "specificationMermaidGraph",
    "solutionBlueprintMermaidGraph",
    "solutionSubcomponentMermaidGraph",
    "organizationTreeMermaidGraph",
    "governanceActionProcessMermaidGraph",
    "collectionMermaidMindMap",
    "zoneProfileMermaidPieChart",
    "zoneProfileAnchoredMermaidPieChart",
    "zoneProfileAllMermaidPieChart",
    "userAccountTypeProfileMermaidPieChart",
    "userAccountStatusProfileMermaidPieChart",
    "activityMermaidGraph",
}

#: Egeria names every graph it returns with one of these endings (6.2.29). Two lineage keys,
#: fieldLevelLineageGraph and localLineageGraph, carry no "Mermaid", hence "LineageGraph".
#: A key with one of these endings is a Mermaid graph, so a new kind of graph from Egeria is
#: recognised without a code change. MERMAID_ATTRIBUTE_KEYS stays for the keys named so far.
MERMAID_KEY_SUFFIXES = ("MermaidGraph", "MermaidMindMap", "MermaidPieChart", "LineageGraph")
_MERMAID_KEY_SUFFIXES_LOWER = tuple(s.lower() for s in MERMAID_KEY_SUFFIXES)
_MERMAID_TITLE_SUFFIXES = ("Mermaid Graph", "Mermaid Mind Map", "Mermaid Pie Chart", "Lineage Graph")

#: From Egeria 6.2.29 the context graph (mermaidGraph) leaves out relationships whose purpose is
#: Action or Activity; these two graphs show them. Wherever a report offers mermaidGraph, these
#: follow it when the element carries them, so those relationships do not vanish from the report.
MERMAID_COMPANION_GRAPHS = (
    ("actionMermaidGraph", "Action Mermaid Graph"),
    ("activityMermaidGraph", "Activity Mermaid Graph"),
)
#: Column keys that carry the context graph: the response key itself, and the 'mermaid' column
#: that populate_common_columns fills from mermaidGraph.
_CONTEXT_GRAPH_KEYS = ("mermaidGraph", "mermaid")


def is_mermaid_graph_key(key: str | None) -> bool:
    """True when `key` names a Mermaid graph in an Egeria response (case of the ending ignored)."""
    if not isinstance(key, str) or not key:
        return False
    return key in MERMAID_ATTRIBUTE_KEYS or key.lower().endswith(_MERMAID_KEY_SUFFIXES_LOWER)


def _is_mermaid_attribute(attribute_name: str | None = None, attribute_key: str | None = None) -> bool:
    """Return True when a selected report attribute should be rendered as Mermaid."""
    if is_mermaid_graph_key(attribute_key):
        return True

    attribute_title = camel_to_title_case(attribute_name or "")
    return (attribute_title in MERMAID_GRAPH_TITLES + ["Mermaid Graph", "Mermaid"]
            or attribute_title.endswith(_MERMAID_TITLE_SUFFIXES))


def _companion_mermaid_columns(element: Any, column_keys) -> list[dict]:
    """The action/activity graphs to show after the context graph, as columns.

    Only when the report offers the context graph (a column keyed mermaidGraph or 'mermaid'),
    only for a companion the report does not already select, and only when the element carries
    it with a value. An element with neither key gets nothing, so its output is unchanged.
    """
    keys = set(k for k in column_keys if k)
    if not isinstance(element, dict) or not keys.intersection(_CONTEXT_GRAPH_KEYS):
        return []
    lower = {k.lower() for k in keys if isinstance(k, str)}
    result = []
    for key, name in MERMAID_COMPANION_GRAPHS:
        if key.lower() in lower:
            continue
        value = _get_mermaid_graph_value(element, key)
        if value not in (None, ""):
            result.append({"name": name, "key": key, "value": value})
    return result


_VEGA_KEY_SUFFIXES = ("BarGraph", "PieGraph", "VegaGraph", "LineGraph", "AreaGraph", "ScatterGraph", "FunnelGraph")
_VEGA_TITLE_SUFFIXES = ("Bar Graph", "Pie Graph", "Vega Graph", "Line Graph", "Area Graph", "Scatter Graph", "Funnel Graph")


def _is_vega_attribute(attribute_name: str | None = None, attribute_key: str | None = None) -> bool:
    """Return True when a selected report attribute should be rendered as a Vega-Lite graph.

    Deliberately an explicit suffix allowlist rather than a blanket "endswith
    Graph" check — Mermaid's own attribute keys (e.g. organizationTreeMermaidGraph)
    also end in "Graph", and a blanket check would misroute those into the
    vega-lite fence instead of the mermaid one (see _is_mermaid_attribute)."""
    key = attribute_key or ""
    name = attribute_name or ""
    return key.endswith(_VEGA_KEY_SUFFIXES) or name.endswith(_VEGA_TITLE_SUFFIXES)


def _get_report_spec_attributes(columns_struct: Optional[dict]) -> list[dict]:
    """Return the selected report spec attributes in display order."""
    if not isinstance(columns_struct, dict):
        return []

    formats = columns_struct.get("formats") or {}
    attributes = formats.get("attributes") if isinstance(formats, dict) else None
    return attributes if isinstance(attributes, list) else []


def _resolve_dot_path(element: dict, path: str) -> Any:
    """Resolve a dot-separated path in a dictionary.
    Supports both exact keys and snake_case to camelCase conversion.
    Returns None if the path cannot be fully resolved.
    """
    if not isinstance(element, dict) or not path:
        return None
        
    parts = path.split('.')
    current = element
    
    for part in parts:
        if isinstance(current, dict):
            if part in current:
                current = current[part]
            else:
                part_camel = to_camel_case(part)
                if part_camel in current:
                    current = current[part_camel]
                else:
                    return None
        else:
            return None
            
    return current


def _get_element_value(element: dict, key: str) -> Any:
    """Get a report attribute value from top-level element data or its properties."""
    if not isinstance(element, dict) or not key:
        return None

    if "." in key:
        # Try to resolve deeply from the root first
        val = _resolve_dot_path(element, key)
        if val is not None:
            return val
        # Fallback to resolving from inside properties
        properties = element.get("properties")
        if isinstance(properties, dict):
            val = _resolve_dot_path(properties, key)
            if val is not None:
                return val
        return None

    if key in element:
        return element.get(key)

    properties = element.get("properties")
    if isinstance(properties, dict):
        if key in properties:
            return properties.get(key)

        key_camel = to_camel_case(key)
        if key_camel in properties:
            return properties.get(key_camel)

    key_camel = to_camel_case(key)
    if key_camel in element:
        return element.get(key_camel)

    return None


def _normalize_escaped_mermaid_newlines(mermaid_code: str) -> str:
    """Normalize escaped newline sequences in Mermaid content.

    Flowchart labels render more reliably with <br/>. Mindmaps and other
    indentation-sensitive graphs need real newlines.
    """
    if not isinstance(mermaid_code, str):
        return mermaid_code

    stripped = mermaid_code.lstrip()
    if stripped.startswith(("flowchart", "graph")):
        return mermaid_code.replace("\\n", "<br/>")

    return mermaid_code.replace("\\n", "\n")


def _format_mermaid_value(value: Any) -> str:
    """Format a Mermaid value as a Markdown Mermaid block, or --- when missing."""
    if value in (None, "", [], {}):
        return "---"

    if not isinstance(value, str):
        value = str(value)

    value = _normalize_escaped_mermaid_newlines(value)
    norm_mermaid = _normalize_mermaid_graph(value)
    return f"```mermaid\n{norm_mermaid}\n```"


def _extract_selected_mermaid_fields(element: dict, columns_struct: Optional[dict]) -> list[str]:
    """Extract only Mermaid fields selected by the active MERMAID report spec."""
    attributes = _get_report_spec_attributes(columns_struct)
    selected_fields = [
        attribute for attribute in attributes
        if _is_mermaid_attribute(attribute.get("name"), attribute.get("key"))
    ]

    # Legacy compatibility: if no explicit Mermaid fields were selected, use mermaidGraph.
    if not selected_fields:
        selected_fields = [{"name": "Mermaid Graph", "key": "mermaidGraph"}]
    # The action and activity graphs follow the context graph when the element carries them.
    selected_fields = selected_fields + _companion_mermaid_columns(
        element, [attribute.get("key") for attribute in selected_fields])

    result = []
    for attribute in selected_fields:
        key = attribute.get("key")
        value = _get_element_value(element, key)
        if value is None:
            value = _get_mermaid_graph_value(element, key)
        result.append(_format_mermaid_value(value))

    return result


def _get_mermaid_graph_value(element: dict, key: str | None) -> Any:
    """Look up a top-level mermaid graph key case-insensitively.

    Servers before Egeria 6.3 wrote 'iscimplementationMermaidGraph' (Jackson lower-cased the
    leading 'ISC'); from 6.3 it is 'iscImplementationMermaidGraph'. Exact match wins.
    """
    if not isinstance(element, dict) or not key:
        return None
    if key in element:
        return element[key]
    key_lower = key.lower()
    for element_key, value in element.items():
        if isinstance(element_key, str) and element_key.lower() == key_lower:
            return value
    return None


#: How DICT rows are shaped (R1): "flat" (default, today's stringified values) or "native" (lists stay
#: lists; related elements are {guid, qualifiedName, displayName, type}; classifications and zones are
#: lists; no format=True stringification). Set for one call by generate_output(dict_shape=...) or the
#: executor, so find methods that render through their own generator pick it up without a new argument.
DICT_SHAPES = ("flat", "native")
_DICT_SHAPE: ContextVar[str] = ContextVar("pyegeria_dict_shape", default="flat")


def check_dict_shape(dict_shape: Optional[str]) -> str:
    """The dict shape asked for, or a refusal in words."""
    shape = (dict_shape or "flat")
    if shape not in DICT_SHAPES:
        raise ValueError(f"dict_shape must be one of {', '.join(DICT_SHAPES)}, not {dict_shape!r}")
    return shape


@contextmanager
def dict_shape_for_call(dict_shape: Optional[str]):
    """Use `dict_shape` for DICT rows built inside this block."""
    token = _DICT_SHAPE.set(check_dict_shape(dict_shape))
    try:
        yield
    finally:
        _DICT_SHAPE.reset(token)


def current_dict_shape() -> str:
    return _DICT_SHAPE.get()


def related_ref(item: Any) -> Any:
    """A related element as R1's native object {guid, qualifiedName, displayName, name, type} (only the
    keys it has). Reads `relatedElement` (the Egeria 6 relationship shape) or the item itself; a string
    stays a string."""
    if not isinstance(item, dict):
        return item
    related = item.get('relatedElement') or item.get('related_element')
    node = related if isinstance(related, dict) else item
    props = (node.get('properties') or {}) if isinstance(related, dict) else {}
    header = node.get('elementHeader') or {}
    type_ = header.get('type')
    ref = {"guid": header.get('guid') or node.get('guid'),
           "qualifiedName": props.get('qualifiedName') or item.get('qualifiedName'),
           "displayName": props.get('displayName') or item.get('displayName'),
           "name": props.get('name') or item.get('name'),
           "type": type_.get('typeName') if isinstance(type_, dict) else None}
    return {k: v for k, v in ref.items() if v not in (None, "")}


def _legacy_name(value: Any, label: Optional[str] = None) -> Optional[str]:
    if isinstance(value, dict):
        if label == "display_name":  # Column.label (R2): the display name, opted in per column
            return value.get('displayName') or value.get('name') or value.get('qualifiedName')
        return value.get('qualifiedName') or value.get('displayName') or value.get('name')
    if value in (None, ""):
        return None
    return str(value)


def _legacy_text(value: Any, label: Optional[str] = None) -> str:
    """The flat text a native value has always rendered as (R1: every legacy string comes from here).
    A list joins its items' names with ", " (an unnamed related element is left out, as before); a
    related element or classification gives its name, qualifiedName first unless the column's
    `label` is "display_name" (R2); a scalar its str."""
    if isinstance(value, list):
        return ", ".join(n for n in (_legacy_name(v, label) for v in value) if n)
    return _legacy_name(value, label) or ""


_LINK_WRAP = re.compile(r"^\s*\[(.*)\]\(#[^)]*\)\s*$", re.S)


def value_names(value: Any) -> list:
    """The names a DICT cell holds, whether the row is native or flat (R4): a native list gives each
    item's qualifiedName (else displayName, name or its text); a flat string is split on commas, after
    unwrapping format_for_markdown_table's "[text](#guid)" link. Never iterates a string by character."""
    if value in (None, ""):
        return []
    if isinstance(value, dict):
        value = [value]
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            name = (item.get("qualifiedName") or item.get("displayName") or item.get("name")
                    if isinstance(item, dict) else item)
            if name not in (None, ""):
                out.append(str(name).strip())
        return out
    text = str(value)
    m = _LINK_WRAP.match(text)
    if m:
        text = m.group(1)
    return [part.strip() for part in text.split(",") if part.strip()]


def _zone_list(header: Any) -> list:
    """The zones an element is in, as a list (R1's native value)."""
    if not isinstance(header, dict):
        return []
    candidates = [header.get("zoneMembership")]
    for item in header.get("classifications") or []:
        if isinstance(item, dict) and item.get("classificationName") == "ZoneMembership":
            candidates.append(item)
    for cls in candidates:
        if not isinstance(cls, dict):
            continue
        zones = (cls.get("classificationProperties") or {}).get("zoneMembership")
        if isinstance(zones, str):
            zones = [zones]
        if isinstance(zones, (list, tuple)):
            return [str(z) for z in zones if z not in (None, "")]
    return []


def _zone_membership_text(header: Any) -> str:
    """The zones an element is in, as one string ("a, b"); "" when it is in none.

    Egeria v6 returns them as an ElementClassification at
    elementHeader.zoneMembership (its classificationProperties.zoneMembership is
    a list, or a single string), not in properties or elementHeader.classifications.
    An older header that lists a ZoneMembership entry in classifications is read too.
    """
    if not isinstance(header, dict):
        return ""
    candidates = [header.get("zoneMembership")]
    for item in header.get("classifications") or []:
        if isinstance(item, dict) and item.get("classificationName") == "ZoneMembership":
            candidates.append(item)
    for cls in candidates:
        if not isinstance(cls, dict):
            continue
        zones = (cls.get("classificationProperties") or {}).get("zoneMembership")
        if isinstance(zones, str):
            zones = [zones]
        if isinstance(zones, (list, tuple)):
            return ", ".join(str(z) for z in zones if z not in (None, ""))
    return ""


def _header_classifications(header: Any) -> list:
    """The element's classifications as a list of ElementClassification dicts. An Egeria 6 header has no
    `classifications` list: each classification sits in a named slot (anchor, zoneMembership, ...) or in a list
    slot (locationKinds, otherClassifications, ...). (The shared `classifications` value of
    _extract_referenceable_properties still reads only the list, so on Egeria 6 it is []; the default report
    outputs depend on it, so changing it is a change of its own.)"""
    if not isinstance(header, dict):
        return []
    if isinstance(header.get("classifications"), list):
        return header["classifications"]
    from pyegeria.view.column_source import _classification_dicts
    return list(_classification_dicts(header))


def _extract_referenceable_properties(element: dict[str, Any]) -> dict[str, Any]:
    # Get general header attributes
    guid = element.get('elementHeader', {}).get("guid", None)
    if guid is None:
        return {}
    metadata_collection_id = element['elementHeader']['origin'].get("homeMetadataCollectionId", None)
    metadata_collection_name = element['elementHeader']['origin'].get("homeMetadataCollectionName", None)
    origin_category = element['elementHeader'].get("origin_category", None)
    created_by = element['elementHeader']["versions"].get("createdBy", None)
    create_time = element['elementHeader']["versions"].get("createTime", None)
    updated_by = element['elementHeader']["versions"].get("updatedBy", None)
    update_time = element['elementHeader']["versions"].get("updateTime", None)
    version = element['elementHeader']["versions"].get("version", None)
    type_name = element['elementHeader']["type"].get("typeName", None)
    classifications = element['elementHeader'].get("classifications", [])
    effective_from = element['elementHeader'].get("effectiveFrom", None)
    effective_to = element['elementHeader'].get("effectiveTo", None)
    status = element['elementHeader'].get("status", None)
    # Get attributes from properties
    properties = element.get('properties',None)
    if properties:
        url = properties.get('url', None)
        display_name = properties.get("displayName","")
        description = properties.get("description", "") or ""
        qualified_name = properties.get("qualifiedName", "") or ""
        category = properties.get("category", "") or ""
        version_identifier = properties.get("versionIdentifier", "") or ""
        additional_properties = properties.get("additionalProperties", {}) or {}
        extended_properties = properties.get("extendedProperties", {}) or {}
        contentStatus = properties.get("contentStatus", "")
        activityStatus = properties.get("activityStatus", "")
        deploymentStatus = properties.get("deploymentStatus", "")
    else:
        display_name = element.get('displayName', "")
        description = element.get('description', "")
        qualified_name = element.get('qualifiedName', "")
        request_type = element.get('requestType', "")
        requester_user_id = element.get('requesterUserId', "")
        governance_engine_name = element.get('governanceEngineName', "")
        domain_identifier = element.get('domainIdentifier', 0)
        action_status = element.get('actionStatus', "")
        requested_time = element.get('requestedTime', None)
        start_time = element.get('startTime', None)
        url = None
        category = None
        version_identifier = None
        additional_properties = None
        extended_properties = None
        contentStatus = None
        activityStatus = None
        deploymentStatus = None


        description = None
        qualified_name = None


    return {
        "GUID": guid,
        "guid": guid,
        "metadata_collection_id": metadata_collection_id,
        "metadata_collection_name": metadata_collection_name,
        "origin_category": origin_category,
        "created_by": created_by,
        "create_time": create_time,
        "updated_by": updated_by,
        "update_time": update_time,
        "version": version,
        "type_name": type_name,
        "classifications": classifications,
        "element_status": status,
        "url": url,
        "display_name": display_name,
        "description": description,
        "qualified_name": qualified_name,
        "category": category,
        "version_identifier": version_identifier,
        "additional_properties": additional_properties,
        "extended_properties": extended_properties,
        "effective_from": effective_from,
        "effective_to": effective_to,
        "content_status": contentStatus,
        "activity_status": activityStatus,
        "deployment_status": deploymentStatus,
        "zone_membership": _zone_membership_text(element.get('elementHeader')),
        }






def markdown_to_html(markdown_text: str) -> str:
    """
    Convert markdown text to HTML, with special handling for mermaid code blocks.

    Args:
        markdown_text: The markdown text to convert

    Returns:
        HTML string
    """
    # Initialize markdown-it. The CommonMark preset leaves GFM tables off, so markdown tables (the
    # Asset-Graph edge table, LIST tables) came out as text; the page's CSS already styles tables.
    md = MarkdownIt().enable("table")

    # Find all mermaid code blocks
    mermaid_blocks = re.findall(r'```mermaid\n(.*?)\n```', markdown_text, re.DOTALL)

    # Replace each mermaid block with a placeholder
    placeholders = []
    for i, block in enumerate(mermaid_blocks):
        placeholder = f"MERMAID_PLACEHOLDER_{i}"
        markdown_text = markdown_text.replace(f"```mermaid\n{block}\n```", placeholder)
        placeholders.append((placeholder, block))

    # Find all vega-lite code blocks
    vega_blocks = re.findall(r'```vega-lite\n(.*?)\n```', markdown_text, re.DOTALL)
    vega_placeholders = []
    for i, block in enumerate(vega_blocks):
        placeholder = f"VEGA_PLACEHOLDER_{i}"
        markdown_text = markdown_text.replace(f"```vega-lite\n{block}\n```", placeholder)
        vega_placeholders.append((placeholder, block, i))

    # Convert markdown to HTML
    html_text = md.render(markdown_text)

    # Replace placeholders with rendered mermaid HTML
    for placeholder, mermaid_block in placeholders:
        mermaid_html = construct_mermaid_web(mermaid_block)
        html_text = html_text.replace(placeholder, mermaid_html)

    # Replace placeholders with rendered vega HTML
    for placeholder, vega_block, i in vega_placeholders:
        vega_html = f"<div id='vega_vis_{i}'></div><script>vegaEmbed('#vega_vis_{i}', {vega_block}).catch(console.error);</script>"
        html_text = html_text.replace(placeholder, vega_html)

    # Add basic HTML structure
    html_text = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Egeria Report</title>
        <script src="https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"></script>
        <script>
            mermaid.initialize({{ startOnLoad: true }});
        </script>
        <script src="https://cdn.jsdelivr.net/npm/vega@5"></script>
        <script src="https://cdn.jsdelivr.net/npm/vega-lite@5"></script>
        <script src="https://cdn.jsdelivr.net/npm/vega-embed@6"></script>
        <style>
            body {{ font-family: Arial, sans-serif; line-height: 1.6; padding: 20px; }}
            h1 {{ color: #2c3e50; }}
            h2 {{ color: #3498db; }}
            pre {{ background-color: #f8f8f8; padding: 10px; border-radius: 5px; overflow-x: auto; }}
            table {{ border-collapse: collapse; width: 100%; margin-bottom: 20px; }}
            th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
            th {{ background-color: #f2f2f2; }}
            tr:nth-child(even) {{ background-color: #f9f9f9; }}
        </style>
    </head>
    <body>
        {html_text}
    </body>
    </html>
    """

    return html_text

def make_preamble(obj_type: str, search_string: str, output_format: str = 'MD') -> Tuple[str, Optional[str]]:
    """
    Creates a preamble string and an elements action based on the given object type, search string,
    and output format.

    Args:
        obj_type: The type of object being updated or reported on (e.g., "Product", "Category").
        search_string: The search string used to filter objects. Defaults to "All Elements" if None.
        output_format: A format identifier determining the output structure.
            JSON - output standard json
            MD - output standard markdown with no preamble
            FORM - output markdown with a preamble for a form
            REPORT - output markdown with a preamble for a report

    Returns:
        tuple: A tuple containing:
            - A string representing the formatted update or report preamble.
            - A string or None indicating the action description for the elements,
              depending on the output format.
    """
    # search_string = search_string if search_string else "All Elements"
    elements_md = ""
    elements_action = "Update " + obj_type
    if output_format == "FORM":
        preamble = f"\n# Update {obj_type} Form - created at {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
        if search_string:
            preamble +=  f"\t {obj_type} found from the search string:  `{search_string}`\n\n"
        return preamble, elements_action
    elif output_format == "REPORT":
        elements_md += f"# {obj_type} Report - created at {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
        # A fetch by GUID is not a search: name a search string only when there is one (6.2.28).
        if search_string:
            elements_md += f"\t{obj_type}  found from the search string:  `{search_string}`\n\n"
        else:
            elements_md += "\n"
        elements_action = None
        return elements_md, elements_action
    else:
        return "\n", elements_action

def materialize_egeria_summary(summary: dict, columns_struct: Optional[dict] = None) -> dict:
    """Recursively materialize an Egeria summary object into a clean dictionary.
    
    If columns_struct (a FormatSet dict) is provided, it uses the detail_spec definitions
    to promote nested elements of specific types into their own keys, matching the 
    report specification's expectation.
    """
    if not isinstance(summary, dict):
        return {}

    res = {}

    # 1. Header & properties materialization
    # Check if we are dealing with a summary that has a top-level elementHeader or properties
    # This handles both raw elements and summary objects
    header = summary.get("elementHeader") or (summary.get("relatedElement") or {}).get("elementHeader")
    props = summary.get("properties") or (summary.get("relatedElement") or {}).get("properties") or {}
    rel_props = summary.get("relationshipProperties") or {}

    # 1a. Generic materialization of the header
    if isinstance(header, dict):
        res["type"] = (header.get("type") or {}).get("typeName")
        res["guid"] = header.get("guid")
        res["status"] = header.get("status")
        res["origin"] = header.get("origin")
        if "versions" in header and isinstance(header["versions"], dict):
            res["version"] = header["versions"].get("version")
            res["created_by"] = header["versions"].get("createdBy")
            res["create_time"] = header["versions"].get("createTime")
            res["updated_by"] = header["versions"].get("updatedBy")
            res["update_time"] = header["versions"].get("updateTime")
        
        # Pull everything else from the header generically
        for h_key, h_val in header.items():
            if h_key in ("guid", "type", "origin", "versions", "status"):
                continue
            
            # Materialize this header property
            if isinstance(h_val, list):
                materialized_list = []
                for item in h_val:
                    if isinstance(item, dict):
                        # Recursive materialization
                        m_item = materialize_egeria_summary(item, columns_struct)
                        # Fallback for classifications/roles found in headers
                        if not m_item.get('name') and item.get('classificationName'):
                            m_item['name'] = item['classificationName']
                        materialized_list.append(m_item)
                    else:
                        materialized_list.append(item)
                res[h_key] = materialized_list
            elif isinstance(h_val, dict):
                res[h_key] = materialize_egeria_summary(h_val, columns_struct)
            else:
                res[h_key] = h_val

    # 1b. Materialize relationship properties
    if isinstance(rel_props, dict):
        for k, v in rel_props.items():
            if k not in ("class", "typeName", "extendedProperties") and k not in res:
                res[k] = v

    # 1c. Materialize element properties
    if isinstance(props, dict):
        # Add a friendly 'name' if possible
        if "displayName" in props:
            res["name"] = props["displayName"]
        elif "qualifiedName" in props:
            res["name"] = props["qualifiedName"]

        for k, v in props.items():
            if k not in ("class", "typeName", "extendedProperties"):
                if k not in res:
                    res[k] = v

    # 1d. Generic materialization of any other top-level fields
    for k, v in summary.items():
        if k in ("elementHeader", "properties", "relationshipProperties", "relatedElement", "nestedElements", "class"):
            continue
        if k in res:
            continue

        if isinstance(v, list):
            materialized_list = []
            for item in v:
                if isinstance(item, dict):
                    materialized_list.append(materialize_egeria_summary(item, columns_struct))
                else:
                    materialized_list.append(item)
            res[k] = materialized_list
        elif isinstance(v, dict):
            res[k] = materialize_egeria_summary(v, columns_struct)
        else:
            res[k] = v

    # 3. Build type-to-key map from the current spec if provided
    type_map = {}
    if columns_struct:
        formats = columns_struct.get('formats') or {}
        attributes = formats.get('attributes', [])
        for col in attributes:
            # col can be a dict or a Column object
            key = col.get('key') if isinstance(col, dict) else getattr(col, 'key', None)
            ds_name = col.get('detail_spec') if isinstance(col, dict) else getattr(col, 'detail_spec', None)
            
            if ds_name:
                # Resolve the spec to get its target_type with fallbacks (DICT -> LIST -> REPORT -> ALL)
                linked_spec = (
                    select_report_format(ds_name, "DICT")
                    or select_report_format(ds_name, "LIST")
                    or select_report_format(ds_name, "REPORT")
                    or select_report_format(ds_name, "ALL")
                )
                if linked_spec and linked_spec.get('target_type'):
                    type_map[linked_spec['target_type']] = key

    # 4. Process nested elements
    nested = summary.get("nestedElements") or []
    if isinstance(nested, list) and len(nested) > 0:
        if "nested_elements" not in res:
            res["nested_elements"] = []
            
        for n in nested:
            if not isinstance(n, dict):
                continue
            # Descend into next level. 
            extracted = materialize_egeria_summary(n, columns_struct)
            res["nested_elements"].append(extracted)

            # Generic promotion: If the type of this nested element matches a column in our spec,
            # add it to that specific key so populate_columns_from_properties finds it.
            element_type = extracted.get("type")
            if element_type in type_map:
                target_key = type_map[element_type]
                if target_key not in res:
                    res[target_key] = []
                res[target_key].append(extracted)

    # 5. Generic Vega-Lite Chart Generation
    from pyegeria.view.vega_utilities import generate_vega_bar_chart, generate_vega_pie_chart

    def _is_categorical_counts(d: Any) -> bool:
        if not isinstance(d, dict) or not d:
            return False
        # To avoid false positives, we look for dicts where keys are strings and values are numbers
        for key, val in d.items():
            if not isinstance(key, str) or not isinstance(val, (int, float)) or isinstance(val, bool):
                return False
        return True

    def _find_categorical_counts(d: Any) -> list[tuple[str, dict]]:
        found = []
        if isinstance(d, dict):
            for key, val in d.items():
                if _is_categorical_counts(val):
                    found.append((key, val))
                elif isinstance(val, (dict, list)):
                    found.extend(_find_categorical_counts(val))
        elif isinstance(d, list):
            for item in d:
                found.extend(_find_categorical_counts(item))
        return found

    # Find all nested categorical count dicts and promote them as Vega graphs to the root
    for cat_key, cat_dict in _find_categorical_counts(res):
        bar_key = f"{cat_key}BarGraph"
        if bar_key not in res:
            bar_chart = generate_vega_bar_chart(cat_dict, title=f"{camel_to_title_case(cat_key)} Bar Chart")
            if bar_chart:
                res[bar_key] = bar_chart
                
        pie_key = f"{cat_key}PieGraph"
        if pie_key not in res:
            pie_chart = generate_vega_pie_chart(cat_dict, title=f"{camel_to_title_case(cat_key)} Pie Chart")
            if pie_chart:
                res[pie_key] = pie_chart

    return res

#: Spec column keys whose Egeria element field has another name (fix-now F7). Used only when the
#: element has no field of the column's own name. `members`: Egeria returns a collection's (and so a
#: digital product's) members as `collectionMembers` (CollectionMembership, 0021).
RELATIONSHIP_KEY_ALIASES = {"members": "collectionMembers"}

#: What FORM/MD say in place of a diagram they do not draw (fix-now F3).
DIAGRAM_OMITTED = "_Diagram omitted in this format; see REPORT or MERMAID._"


def markdown_cell(value: Any) -> str:
    """A value made safe for one markdown table cell (fix-now F9): `|` escaped, newlines as `<br>`
    (GFM), markdown emphasis kept."""
    text = "" if value is None else str(value)
    return text.replace("\r\n", "\n").replace("|", "\\|").replace("\n", "<br>")


def list_item_name(item: dict) -> str:
    """The name a LIST cell shows for an object in a list value: its name, else its first string
    value, else "(unnamed <type>)". An item is never dropped (fix-now F6)."""
    nm = item.get('name') or item.get('displayName') or item.get('qualifiedName')
    if not nm and isinstance(item.get('type'), str):
        nm = item.get('type')
    if nm:
        return str(nm)
    first = next((v for v in item.values() if isinstance(v, str) and v.strip()), None)
    if first:
        return first
    t = item.get('type')
    t = (t.get('typeName') if isinstance(t, dict) else t) or item.get('typeName') or "item"
    return f"(unnamed {t})"


def _render_intent(column: Any, native: Any) -> str:
    """The column's render (R2), else the default for its value's type (R1/R2)."""
    from pyegeria.view.structured_table import DEFAULT_MAX_ITEMS, DEFAULT_RENDER, value_type
    render = _get_column_attribute(column, 'render')
    if render:
        return render
    vtype = value_type(native) or "scalar"
    render = DEFAULT_RENDER[vtype]
    limit = _get_column_attribute(column, 'max_items') or DEFAULT_MAX_ITEMS
    if vtype == "elements" and isinstance(native, list) and len(native) > limit:
        render = "count"
    return render


def markdown_cell_from_native(native: Any, render: str, *, max_items: Optional[int] = None,
                              label: Optional[str] = None) -> str:
    """One markdown table cell drawn from a native value by its render intent (R3):

    - bullets: one item per line (`a<br>b`), "+N more" past max_items;
    - join: "a, b (+N more: c, d)";
    - kv: `k: v<br>...`;
    - count: the number of items;
    - text and anything else: the value's text.

    Every piece is escaped for a cell (`|` escaped, newlines as `<br>`). A markdown document does not
    clamp long text (REPORT and LIST are documents, not tiles)."""
    from pyegeria.view.structured_table import DEFAULT_MAX_ITEMS
    limit = max_items or DEFAULT_MAX_ITEMS
    if isinstance(native, dict) and render != "kv" and (native.get("guid") or native.get("qualifiedName")):
        native = [native]  # one related element
    if render == "count":
        return str(len(native)) if isinstance(native, (list, dict)) else markdown_cell(native)
    if render == "kv" and isinstance(native, dict):
        return "<br>".join(f"{markdown_cell(k)}: {markdown_cell(_legacy_text(v, label))}" for k, v in native.items())
    if isinstance(native, list):
        names = []
        for item in native:
            if isinstance(item, dict):
                names.append(_legacy_name(item, label) or list_item_name(item))
            elif item not in (None, ""):
                names.append(str(item))
        names = [markdown_cell(n) for n in names]
        shown, rest = names[:limit], names[limit:]
        if render == "bullets":
            return "<br>".join(shown) + (f"<br>+{len(rest)} more" if rest else "")
        return ", ".join(shown) + (f" (+{len(rest)} more: {', '.join(rest)})" if rest else "")
    if isinstance(native, dict):
        return "<br>".join(f"{markdown_cell(k)}: {markdown_cell(v)}" for k, v in native.items())
    return markdown_cell(native)


def markdown_bullets(value: Any) -> Any:
    """`format='bulleted-list'` in REPORT/MD (fix-now F10): a list becomes a markdown list, one item
    per line; anything else is returned unchanged."""
    if isinstance(value, list):
        items = [get_item_display_name(i) for i in value if i not in (None, "")]
        return "\n".join(f"- {i}" for i in items) if items else ""
    return value


def render_rich_value(value: Any, output_format: str) -> str:
    """Visually format rich nested values for text-based reports.
    - LIST: summarized string (handled elsewhere)
    - FORM: keep compact summary to preserve editability (or table if flat dict)
    - REPORT/MD: nested bullet lists (or table if flat dict)

    FORM and MD are read back in as Dr.Egeria commands, so a dict's names are shown as they are stored there:
    `checkRound` shown as `Check Round` would be written back as a different name. REPORT shows titles.
    """
    def dict_name(name: Any) -> Any:
        return camel_to_title_case(name) if isinstance(name, str) and output_format not in ("FORM", "MD") else name

    def is_flat_dict(d: Any) -> bool:
        if not isinstance(d, dict):
            return False
        for v in d.values():
            if isinstance(v, (dict, list)):
                return False
        return True

    def render_table(d: dict) -> str:
        table_lines = [
            "| Parameter Name | Parameter Value |",
            "| :--- | :--- |"
        ]
        for k, v in d.items():
            table_lines.append(f"| {markdown_cell(dict_name(k))} | {markdown_cell(v)} |")
        return "\n".join(table_lines)

    if isinstance(value, dict) and is_flat_dict(value):
        return render_table(value)

    def summarize(v: Any) -> str:
        if isinstance(v, dict):
            return v.get('name') or v.get('displayName') or v.get('qualifiedName') or v.get('type') or str(v)
        if isinstance(v, list):
            names = [summarize(i) for i in v]
            return ", ".join([x for x in names if x])
        return "" if v is None else str(v)

    if output_format == 'FORM':
        return summarize(value)

    # REPORT/MD nested bullets
    def bullets(v: Any, indent: int = 0) -> str:
        if not isinstance(v, (list, dict)):
            return "" if v is None else str(v)
        prefix = "  " * indent
        out = []
        if isinstance(v, list):
            for item in v:
                if isinstance(item, dict):
                    name = item.get('name') or item.get('type', 'Item')
                    out.append(f"{prefix}- **{name}**")
                    for k, val in item.items():
                        if k in ('name', 'nested_elements'): continue
                        out.append(f"{prefix}  - {camel_to_title_case(k)}: {'' if val is None else val}".rstrip())
                    if item.get('nested_elements'):
                        out.append(bullets(item['nested_elements'], indent + 2))
                elif item is not None:  # an unset item is not a bullet (PY-39)
                    out.append(f"{prefix}- {item}")
        else:  # dict
            for k, val in v.items():
                if k == 'nested_elements':
                    out.append(bullets(val, indent + 1))
                else:
                    out.append(f"{prefix}- **{dict_name(k)}**: {'' if val is None else val}".rstrip())
        return "\n".join(out)

    return bullets(value, 0)

def make_md_attribute(attribute_name: str, attribute_value: str|list|dict, output_type: str,
                      attribute_key: str | None = None) -> Optional[str]:
    """
    Create a markdown attribute line for a given attribute name and value.

    Args:
        attribute_name: The name of the attribute
        attribute_value: The value of the attribute
        output_type: The output format (FORM, MD, REPORT)
        attribute_key: The camelCase key from the column spec, used to detect mermaid attributes by key

    Returns:
        str: Formatted markdown for the attribute
    """
    output = ""
    if isinstance(attribute_value,str):
        attribute_value = attribute_value.strip() if attribute_value else ""
    elif attribute_value is None and output_type in ("FORM", "MD"):
        attribute_value = ""  # unset: the heading stays, the body is blank, never the text "None" (PY-39)

    if attribute_name:
        attribute_title = camel_to_title_case(attribute_name)
    else:
        attribute_title = ""

    # Intercept Vega graphs before generic dict/list rendering
    if _is_vega_attribute(attribute_name, attribute_key):
        if output_type in ["REPORT", "MERMAID", "GRAPH"]:
            import json
            if not attribute_value:
                return f"### {attribute_title}\n---\n\n"
            
            # If it's a dict, convert to json string for the fence
            vega_json = json.dumps(attribute_value, indent=2) if isinstance(attribute_value, dict) else str(attribute_value)
            return f"### {attribute_title}\n\n```vega-lite\n{vega_json}\n```\n\n"
        elif output_type in ["FORM", "MD"]:
            return "\n"

    if isinstance(attribute_value, (dict, list)):
        rendered = render_rich_value(attribute_value, output_type)
        if rendered:
            return f"### {attribute_title}\n{rendered}\n\n"
        else:
            return "\n"

    if output_type in ["FORM", "MD"]:
        # A diagram is not drawn in FORM/MD (fix-now F3): say so, never drop it silently. An empty one
        # has nothing to omit. (`links`, `implemented by` and `sub_components` render like any value.)
        if _is_mermaid_attribute(attribute_name, attribute_key) or \
                (attribute_name or "").lower() in ("mermaid", "solutionblueprintmermaidgraph"):
            if attribute_value in (None, ""):
                return "\n"
            return f"### {attribute_title}\n{DIAGRAM_OMITTED}\n\n"

        output = f"### {attribute_title}\n{attribute_value}\n\n"

    elif output_type in ["REPORT", "MERMAID"]:
        if _is_mermaid_attribute(attribute_name, attribute_key):
            if attribute_value in (None, ""):
                output = f"### {attribute_title}\n---\n\n"
            else:
                attribute_value = _normalize_escaped_mermaid_newlines(attribute_value)
                norm_mermaid = _normalize_mermaid_graph(attribute_value)
                output = f"### {attribute_title}\n\n```mermaid\n{norm_mermaid}\n```\n"
        elif attribute_value is not None and attribute_value != "":  # False and 0 are values (fix-now F2)
            output = f"### {attribute_title}\n{attribute_value}\n\n"
    return output


def format_for_markdown_table(text: str, guid: str = None, format_type: str = None) -> str:
    """
    Format text for markdown tables by joining list items with commas, turning newlines into <br> and escaping
    pipe characters (fix-now F9; markdown emphasis is kept).
    No truncation is applied to allow full-length text display regardless of console width.

    Args:
        text (str|list): The text or list of items to format
        guid (str): Optional GUID to link to
        format_type (str): Optional formatting style (e.g., "bulleted-list")

    Returns:
        str: Formatted text safe for markdown tables
    """
    if text is None:
        return ""
    if isinstance(text, list):
        if format_type == "bulleted-list":
            text = "<br> - " + "<br> - ".join([get_item_display_name(i) for i in text])
        else:
            text = ", ".join([str(i) for i in text])
    if not isinstance(text, str):
        text = str(text)

    t = markdown_cell(text)
    if '::' in t and guid:
        t = f" [{t}](#{guid}) "
    return t


def populate_columns_from_properties(element: dict, columns_struct: dict) -> dict:
    """
    Populate a columns_struct with values from the element's properties.

    The element can be either:
      - a full element dict that contains a nested 'properties' dict (preferred), or
      - a dict that itself represents the set of properties.

    In both cases, the effective properties are expected to use camelCase keys.
    The columns_struct is expected to follow the format returned by select_report_spec, where
    columns are located at columns_struct['formats']['columns'] and each column is a dict or Column object
    containing at least a 'key' field. For each column whose key corresponds
    to a key in the element properties (either directly or after converting to camelCase),
    this function adds a 'value' entry to the column with the matching property's value.

    Args:
        element: Either a dict with a nested 'properties' dict using camelCase keys, or
                 a dict that itself is the set of properties.
        columns_struct: The columns structure whose columns have 'key' fields.

    Returns:
        The updated columns_struct (the input structure is modified in place and also returned).
    """
    if not isinstance(columns_struct, dict):
        return columns_struct

    # Determine the effective properties:
    # 1) Prefer element['properties'] if present and a dict
    # 2) Otherwise, if element itself is a dict, treat it as the properties dict
    # 3) Otherwise, nothing to do
    props: dict | None = None
    if isinstance(element, dict):
        maybe_props = element.get('properties')
        if not isinstance(maybe_props, dict):
            # NEW: Check for relatedElement properties (common in relationship results)
            related = element.get('relatedElement') or element.get('related_element')
            if isinstance(related, dict):
                maybe_props = related.get('properties')

        props = maybe_props if isinstance(maybe_props, dict) else element
    if not isinstance(props, dict):
        return columns_struct

    # Get the attributes list if present
    formats = columns_struct.get('formats') or {}
    columns = formats.get('attributes') if isinstance(formats, dict) else None
    if not isinstance(columns, list):
        return columns_struct

    # Pre-compute snake_case to camelCase mapping for all columns
    key_mapping = {}
    for col in columns:
        key_snake = col.get('key') if isinstance(col, dict) else getattr(col, 'key', None)
        if key_snake:
            key_mapping[key_snake] = to_camel_case(key_snake)

    # Single pass to populate values
    for col in columns:
        try:
            key_snake = col.get('key') if isinstance(col, dict) else getattr(col, 'key', None)
            if not key_snake:
                continue
            
            # Helper to set value in col
            def set_col_value(val):
                # Apply Enum mapping if valid_values is present
                valid_values = col.get('valid_values') if isinstance(col, dict) else getattr(col, 'valid_values', None)
                if valid_values and isinstance(val, int):
                    if isinstance(valid_values, list):
                        if 0 <= val < len(valid_values):
                            val = valid_values[val]
                    elif isinstance(valid_values, dict):
                        # Try string key first (JSON usually has string keys)
                        mapped = valid_values.get(str(val))
                        if mapped is None:
                            mapped = valid_values.get(val)
                        if mapped is not None:
                            val = mapped

                if isinstance(col, dict):
                    col['value'] = val
                else:
                    setattr(col, 'value', val)

            # 1) Try original key (handles already camelCased keys like assignmentType)
            val = props.get(key_snake)
            # Fallback to root element if not found in nested properties
            if val is None and props is not element:
                val = element.get(key_snake)

            if val is not None:
                set_col_value(val)
                continue

            # 2) Try pre-computed camelCase key
            key_camel = key_mapping.get(key_snake)
            if key_camel:
                val = props.get(key_camel)
                # Fallback to root element if not found in nested properties
                if val is None and props is not element:
                    val = element.get(key_camel)
                
                if val is not None:
                    set_col_value(val)
                    continue
            
            # 3) Try uppercase (handles GUID if it was extracted as GUID)
            key_upper = key_snake.upper()
            val = props.get(key_upper)
            # Fallback to root element if not found in nested properties
            if val is None and props is not element:
                val = element.get(key_upper)

            if val is not None:
                set_col_value(val)
                continue

            # 4) GUID lives in elementHeader, not in properties
            if key_snake.lower() in ('guid',):
                val = element.get('elementHeader', {}).get('guid')
                if val is not None:
                    set_col_value(val)
                    continue

        except Exception as e:
            # Be resilient; log and continue
            logger.debug(f"populate_columns_from_properties: skipping column due to error: {e}")
            continue

    return columns_struct

def populate_feedback(element: dict, columns_struct: dict) -> dict:
    """
    Populate a columns_struct with values from the element's feedback.

    The element dict may have feedback relationships. If these are present in the column request, extract them
    and add the values to the columns_struct.
    The columns_struct is expected to follow the format returned by select_report_spec, where
    columns are located at columns_struct['formats']['columns'] and each column is a dict containing
    at least a 'key' field expressed in snake_case. For each column whose snake_case key corresponds
    to a key in the element properties (after converting to camelCase), this function adds a 'value'
    entry to the column with the matching property's value.

    Args:
        element: The element containing a 'properties' dict with camelCase keys.
        columns_struct: The columns structure whose columns have snake_case 'key' fields.

    Returns:
        The updated columns_struct (the input structure is modified in place and also returned).
    """
    if not isinstance(columns_struct, dict):
        return columns_struct

    # Need to think more about what I want to produce
    return columns_struct
    props = {}

    # Get the attributes list if present
    formats = columns_struct.get('formats') or {}
    columns = formats.get('attributes') if isinstance(formats, dict) else None
    if not isinstance(columns, list):
        return columns_struct

    for col in columns:
        try:
            key_snake = col.get('key') if isinstance(col, dict) else None
            if not key_snake:
                continue
            # Convert the snake_case key to camelCase to look up in properties
            key_camel = to_camel_case(key_snake)
            if key_camel in props:
                col['value'] = props.get(key_camel)
        except Exception as e:
            # Be resilient; log and continue
            logger.debug(f"populate_columns_from_properties: skipping column due to error: {e}")
            continue

    return columns_struct

def get_required_relationships(element: dict, columns_struct: dict) -> dict:
    """
    Populate relationship-derived column values in columns_struct based on top-level keys in the element.
    
    NOTE: This function is now a lightweight wrapper around the optimized logic in populate_common_columns.
    For best performance, use populate_common_columns directly with include_relationships=True.

    This function inspects the requested columns in columns_struct, converts each column key from
    snake_case to camelCase, and if a matching top-level key exists in the element, parses that value
    (typically lists of relationship beans) into a human-readable value (e.g., a comma-separated list
    of qualified names) and stores it under the column's 'value'. Columns not specified in the
    columns_struct are ignored. Existing non-empty 'value's are left as-is.

    Example: if a column with key 'member_of_collections' is present, this function will look for the
    top-level key 'memberOfCollections' in the element and derive a value if found.

    Args:
        element: The element dictionary containing top-level relationship lists (e.g., associatedGlossaries,
                 memberOfCollections, collectionMembers).
        columns_struct: The columns structure to augment with derived 'value's.

    Returns:
        The updated columns_struct (modified in place and returned).
    """
    if not isinstance(columns_struct, dict):
        return columns_struct

    formats = columns_struct.get('formats') or {}
    columns = formats.get('attributes') if isinstance(formats, dict) else None
    if not isinstance(columns, list):
        return columns_struct

    # Pre-compute relationship values for efficiency
    relationship_values = {}
    for col in columns:
        if not isinstance(col, dict):
            continue
        key_snake = col.get('key')
        if not key_snake:
            continue
        # If already has a non-empty value, don't overwrite
        if col.get('value') not in (None, ""):
            continue
            
        key_camel = to_camel_case(key_snake)
        if key_camel not in element:
            continue

        top_val = element.get(key_camel)
        derived_value = ""
        if isinstance(top_val, list):
            names = []
            for item in top_val:
                nm = _extract_name_from_relationship_item(item)
                if nm:
                    names.append(nm)
            derived_value = ", ".join(names)
        elif isinstance(top_val, dict):
            nm = _extract_name_from_relationship_item(top_val)
            derived_value = nm or ""
        else:
            derived_value = str(top_val) if top_val is not None else ""
        
        if derived_value:
            relationship_values[key_snake] = derived_value

    # Apply the values
    for col in columns:
        if isinstance(col, dict):
            key = col.get('key')
            if key and key in relationship_values and col.get('value') in (None, ""):
                col['value'] = relationship_values[key]

    return columns_struct




def generate_entity_md(elements: List[Dict], 
                      elements_action: str, 
                      output_format: str, 
                      entity_type: str,
                      extract_properties_func: Callable, 
                      get_additional_props_func: Optional[Callable] = None,
                       columns_struct: [dict] = None) -> str:
    """
    Generic method to generate markdown for entities.

    Args:
        elements (list): List of entity elements
        elements_action (str): Action description for elements
        output_format (str): Output format
        entity_type (str): Type of entity (Glossary, Term, Category, etc.)
        extract_properties_func: Function to extract properties from an element
        get_additional_props_func: Optional function to get additional properties
        columns (list): List of column name structures

    Returns:
        str: Markdown representation
    """
    heading = columns_struct.get("heading")
    if heading == "Default Base Attributes":
        elements_md = "### Reporting on Default Base Attributes - Perhaps couldn't find a valid combination of report_spec and output_format?\n\n"
    else:
        elements_md = ""
    base_columns = columns_struct['formats'].get('attributes') if columns_struct else None

    for element in elements:
        if not isinstance(element, dict):
            if isinstance(element, str):
                elements_md += element
            continue
        guid = element.get('elementHeader', {}).get('guid')

        # Prefer new behavior: extractor returns an updated columns_struct with values
        returned_struct = None
        local_columns_struct = None
        if columns_struct is not None:
            # Use shallow copy and reset only column values for performance
            local_columns_struct = columns_struct.copy()
            if 'formats' in local_columns_struct and 'attributes' in local_columns_struct['formats']:
                # Create new list of columns with reset values
                local_columns_struct['formats'] = local_columns_struct['formats'].copy()
                local_columns_struct['formats']['attributes'] = [
                    {**col, 'value': None} if isinstance(col, dict) else col
                    for col in local_columns_struct['formats']['attributes']
                ]

            try:
                returned_struct = extract_properties_func(element, local_columns_struct)
            except TypeError:
                # Fallback for legacy extractors without columns_struct parameter
                returned_struct = None
        
        # Legacy fallback: get props dict if no columns_struct provided/returned
        props = {}
        if returned_struct is None:
            props = extract_properties_func(element) if callable(extract_properties_func) else {}

        # Get additional properties if function is provided
        additional_props = {}
        if get_additional_props_func:
            # Use guid if available, else try to get from props
            guid_for_fmt = guid or props.get('GUID')
            additional_props = get_additional_props_func(element, guid_for_fmt, output_format)

        # Determine display name
        display_name = None
        if returned_struct is not None:
            cols = returned_struct.get('formats', {}).get('attributes', [])
            # Find value from 'display_name' or 'title'
            for col in cols:
                if col.get('key') in ('display_name', 'title', 'keyword', 'full_name'):
                    display_name = col.get('value')
                    if display_name:
                        break
        
        if display_name is None:
            # Fallback: get from element properties directly
            header_props = _extract_referenceable_properties(element)
            display_name = header_props.get('display_name') or header_props.get('title') or header_props.get('keyword') or header_props.get('full_name') or header_props.get('qualified_name')

        if display_name is None and (keyword:= element.get('properties',{}).get('keyword',None)) is not None:
            display_name = keyword
        elif display_name is None:
            display_name = "NO DISPLAY NAME"

        # Format header based on output format
        if output_format in ['FORM', 'MD']:
            elements_md += f"## {elements_action}\n\n"
            elements_md += f"### {entity_type} Name \n\n{display_name}\n\n"
        elif output_format == 'REPORT':
            elements_md += f'<a id="{(guid or props.get("GUID") or "No GUID" )}"></a>\n## {entity_type} Name: {display_name}\n\n'
        else:
            elements_md += f"### {entity_type} Name \n\n{display_name}\n\n"

        # Add attributes based on column spec if available, otherwise, add all (legacy)
        if returned_struct is not None:
            cols = returned_struct.get('formats', {}).get('attributes', [])
            # The action and activity graphs follow the context graph in a REPORT (and so in HTML).
            companions = (_companion_mermaid_columns(element, [c.get('key') for c in cols if isinstance(c, dict)])
                          if output_format == 'REPORT' else [])
            for column in cols:
                name = column.get('name')
                key = column.get('key')
                value = column.get('value')
                detail_spec = column.get('detail_spec')

                if value in (None, "") and key in additional_props:
                    value = additional_props[key]
                if column.get('format') == "bulleted-list" and output_format in ('REPORT', 'MD'):
                    value = markdown_bullets(value)  # fix-now F10: honoured outside LIST
                elif column.get('format'):
                    value = format_for_markdown_table(value, guid)

                elements_md += make_md_attribute(name, value, output_format, attribute_key=key)
                if companions and key in _CONTEXT_GRAPH_KEYS:
                    for companion in companions:
                        elements_md += make_md_attribute(companion["name"], companion["value"], output_format,
                                                         attribute_key=companion["key"])
                    companions = []

                # Master-Detail support for REPORT, MD, and FORM formats
                if detail_spec and value and output_format in ['REPORT', 'MD', 'FORM']:
                    values_list = value if isinstance(value, list) else [value]
                    if values_list and all(isinstance(v, dict) for v in values_list):
                        # Resolve the linked spec
                        detail_struct = select_report_format(detail_spec, 'REPORT')
                        if detail_struct:
                            elements_md += f"\n#### {name} Details\n\n"
                            elements_md += generate_output(
                                elements=values_list,
                                search_string="",
                                entity_type=detail_struct.get('target_type') or name,
                                output_format='REPORT',
                                extract_properties_func=populate_columns_from_properties,
                                columns_struct=detail_struct,
                                include_preamble=False,
                            )
                            elements_md += "\n"
            # wikilinks are Obsidian-style backlinks meant for human-readable
            # markdown documents (REPORT/MD/FORM) only - TABLE/DICT callers
            # don't route through this branch of generate_output at all
            # (see the DICT/TABLE dispatch above), but guard explicitly here
            # too since this function can in principle be called directly.
            if output_format in ('REPORT', 'MD', 'FORM') and (wk := returned_struct.get("annotations", {}).get("wikilinks", None)):
                elements_md += ", ".join(wk)
        elif base_columns:
            # If we have columns but extractor didn't return struct, use legacy props lookup
            companions = (_companion_mermaid_columns(element, [c.get('key') for c in base_columns])
                          if output_format == 'REPORT' else [])
            for column in base_columns:
                key = column['key']
                name = column['name']
                value = ""
                if key in props:
                    value = props[key]
                elif key in additional_props:
                    value = additional_props[key]
                if column.get('format') == "bulleted-list" and output_format in ('REPORT', 'MD'):
                    value = markdown_bullets(value)  # fix-now F10
                elif column.get('format'):
                    value = format_for_markdown_table(value, guid or props.get('GUID'))
                elements_md += make_md_attribute(name, value, output_format, attribute_key=key)
                if companions and key in _CONTEXT_GRAPH_KEYS:
                    for companion in companions:
                        elements_md += make_md_attribute(companion["name"], companion["value"], output_format,
                                                         attribute_key=companion["key"])
                    companions = []
            if output_format in ('REPORT', 'MD', 'FORM') and (wk := columns_struct.get("annotations", {}).get("wikilinks", None)):
                elements_md += ", ".join(wk)
        else:
            # Legacy path without columns: dump all props
            for key, value in props.items():
                if output_format in ['FORM', 'MD', 'DICT'] and key == 'mermaid':
                    continue
                if key not in ['properties', 'display_name']:
                    if key == 'mermaid' and value == '':
                        continue
                    elements_md += make_md_attribute(key.replace('_', ' '), value, output_format, attribute_key=key)
            for key, value in additional_props.items():
                elements_md += make_md_attribute(key.replace('_', ' '), value, output_format, attribute_key=key)

        if element != elements[-1]:
            elements_md += MD_SEPARATOR

    return elements_md

def _get_column_attribute(column: Union[dict, Any], attribute_name: str, default: Any = None) -> Any:
    """Helper to safely access column attributes from either dict or Column object."""
    if isinstance(column, dict):
        return column.get(attribute_name, default)
    return getattr(column, attribute_name, default)

def generate_entity_md_table(elements: List[Dict],
                            search_string: str,
                            entity_type: str,
                            extract_properties_func: Callable,
                            columns_struct: dict,
                            get_additional_props_func: Optional[Callable] = None,
                            output_format: str = 'LIST') -> str:
    """
    Generic method to generate a markdown table for entities.

    Args:
        elements (list): List of entity elements
        search_string (str): The search string used
        entity_type (str): Type of entity (Glossary, Term, Category, etc.)
        extract_properties_func: Function to extract properties from an element
        columns: List of column definitions, each containing 'name', 'key', and 'format' (optional)
        get_additional_props_func: Optional function to get additional properties
        output_format (str): Output format (FORM, REPORT, LIST, etc.)

    Returns:
        str: Markdown table
    """
    # Handle pluralization - if entity_type ends with 'y', use 'ies' instead of 's'
    target_type = columns_struct.get('target_type') or entity_type or "Referenceable"
    # if target_type.endswith('y'):
    #     target_type = target_type.replace('y', 'ies')
    # else:
    #     target_type = target_type.replace('s', 's')

    entity_type_plural = f"{target_type[:-1]}ies" if target_type.endswith('y') else f"{target_type}s"
    # entity_type_plural = target_type
    columns = columns_struct['formats'].get('attributes', [])
    heading = columns_struct.get("heading")
    if heading == "Default Base Attributes":
        elements_md = "### Reporting on Default Base Attributes - Perhaps couldn't find a valid combination of report_spec and output_format?\n\n"
    else:
        elements_md = ""

    if output_format == "LIST":
        elements_md = f"### {entity_type_plural} Table\n\n"
        elements_md += f"{entity_type_plural} found from the search string: `{search_string}`\n\n"

    # Add column headers
    header_row = "| "
    separator_row = "|"
    for column in columns:
        header_row += f"{_get_column_attribute(column, 'name')} | "
        separator_row += "-------------|"

    elements_md += header_row + "\n"
    elements_md += separator_row + "\n"

    details_md = ""

    for element in elements:
        if not isinstance(element, dict):
            continue
        guid = element.get('elementHeader', {}).get('guid', None)

        # Extractor returns columns_struct with values when possible
        # Use shallow copy and reset only column values for performance
        local_columns_struct = columns_struct.copy()
        if 'formats' in local_columns_struct and 'attributes' in local_columns_struct['formats']:
            # Create new list of columns with reset values
            local_columns_struct['formats'] = local_columns_struct['formats'].copy()
            local_columns_struct['formats']['attributes'] = [
                {**col, 'value': None} if isinstance(col, dict) else col
                for col in local_columns_struct['formats']['attributes']
            ]
        try:
            returned_struct = extract_properties_func(element, local_columns_struct)
        except TypeError:
            returned_struct = None

        # Additional props (if any)
        additional_props = {}
        if get_additional_props_func:
            additional_props = get_additional_props_func(element, guid, output_format)

        # Heuristic to get display name for section headings
        display_name_for_row = None
        if returned_struct is not None:
            for col in returned_struct.get('formats', {}).get('attributes', []):
                if _get_column_attribute(col, 'key') in ('display_name', 'title', 'keyword', 'full_name') and _get_column_attribute(col, 'value'):
                    display_name_for_row = _get_column_attribute(col, 'value')
                    break

        # Build row
        row = "| "
        pending_details = []  # (anchor_id, col_display_name, detail_spec, values)

        if returned_struct is not None:
            for column in returned_struct.get('formats', {}).get('attributes', []):
                key = _get_column_attribute(column, 'key')
                value = _get_column_attribute(column, 'value')
                if (value in (None, "")) and key in additional_props:
                    value = additional_props[key]

                # Summarize for LIST
                col_format = _get_column_attribute(column, 'format')
                cell_value = value
                native = _get_column_attribute(column, 'native', value)
                cell_ready = False  # R3: a cell drawn from its native value is already escaped
                if (not col_format and not _get_column_attribute(column, 'detail_spec')
                        and isinstance(native, (list, dict)) and native not in ([], {})):
                    cell_value = markdown_cell_from_native(
                        native, _render_intent(column, native),
                        max_items=_get_column_attribute(column, 'max_items'),
                        label=_get_column_attribute(column, 'label'))
                    cell_ready = True
                elif isinstance(value, list) and not isinstance(col_format, str):
                    names = []
                    for item in value:
                        if isinstance(item, dict):
                            names.append(list_item_name(item))  # never dropped (fix-now F6)
                        elif item is not None:
                            names.append(str(item))
                    cell_value = ", ".join(names)
                elif isinstance(value, dict) and not isinstance(col_format, str):
                    nm = value.get('name') or value.get('displayName') or value.get('qualifiedName')
                    if nm:
                        cell_value = nm
                    else:
                        cell_value = ", ".join([f"{k}: {v}" for k, v in value.items()])

                # If detail_spec present and we have values to show later, add a link
                detail_spec = _get_column_attribute(column, 'detail_spec')
                if detail_spec and value not in (None, "", [], {}):
                    anchor_id = f"{guid or 'noguid'}_{key}"
                    # show compact + link
                    summary_label = f"{len(value)} items" if isinstance(value, list) else (cell_value or "detail")
                    link = f" [details](#{anchor_id})"
                    cell_value = (cell_value + link) if cell_value else (summary_label + link)

                    # queue rendering of the detail section (values are already materialized dicts)
                    values_list = value if isinstance(value, list) else [value]
                    pending_details.append((anchor_id, _get_column_attribute(column, 'name', key), detail_spec, values_list))

                if value in (None, "", [], {}):
                    cell_value = " --- "

                col_format = _get_column_attribute(column, 'format')
                if col_format:
                    if isinstance(col_format, str):
                        cell_value = format_for_markdown_table(cell_value, guid, format_type=col_format)
                    else:
                        cell_value = format_for_markdown_table(cell_value, guid)
                elif isinstance(cell_value, str) and not cell_ready:
                    cell_value = markdown_cell(cell_value)

                row += f"{cell_value} | "
        else:
            # Legacy fallback: read from props dict
            props = extract_properties_func(element)
            for column in columns:
                key = _get_column_attribute(column, 'key')
                value = " "
                if key in props:
                    value = props[key]
                elif key in additional_props:
                    value = additional_props[key]

                if value in (None, "", " "):
                    value = " --- "

                col_format = _get_column_attribute(column, 'format')
                if col_format:
                    if isinstance(col_format, str):
                        value = format_for_markdown_table(value, guid or props.get('GUID'), format_type=col_format)
                    else:
                        value = format_for_markdown_table(value, guid or props.get('GUID'))
                elif isinstance(value, str):
                    value = markdown_cell(value)

                row += f"{value} | "

        elements_md += row + "\n"

        # After the row, append queued detail sections
        for anchor_id, col_disp, spec_name, values_list in pending_details:
            # Resolve the linked spec in an appropriate format (prefer LIST for compactness)
            detail_struct = resolve_output_formats(entity_type, 'LIST', spec_name, default_label=spec_name)
            if detail_struct is None:
                # fallback to REPORT if LIST not available
                detail_struct = resolve_output_formats(entity_type, 'REPORT', spec_name, default_label=spec_name)

            # Render by reusing the generic pipeline; treat each dict as a properties payload
            # so populate_columns_from_properties can do key-mapping
            if detail_struct is not None:
                details_md += f"\n\n<a id=\"{anchor_id}\"></a>\n### {col_disp} for {display_name_for_row or (guid or '')}\n\n"
                details_md += generate_output(
                    elements=values_list,               # list of dicts already materialized
                    search_string="",
                    entity_type=detail_struct.get('target_type') or col_disp,
                    output_format='LIST' if 'LIST' in detail_struct.get('formats', {}).get('types', ['LIST']) else 'REPORT',
                    extract_properties_func=populate_columns_from_properties,
                    columns_struct=detail_struct,
                    include_preamble=False,
                )

    elements_md += details_md
    return elements_md


def _uniform_companion_keys(rows: List[Dict], row_context_keys: List[Optional[str]]) -> None:
    """Key on every row (owner, 2026-11-09): when any DICT row carries a companion graph, every row
    gets that key, empty ("") where its element has none, right after the row's context graph, so
    table renderers see one row shape. A single row, or rows with no companion, are left as they are.
    """
    names = [name for _, name in MERMAID_COMPANION_GRAPHS if any(name in row for row in rows)]
    if not names or len(rows) < 2:
        return
    for row, context_key in zip(rows, row_context_keys):
        if all(name in row for name in names):
            continue
        values = {name: row.get(name, "") for name in names}
        if context_key not in row:
            for name in names:
                row.setdefault(name, "")
            continue
        rebuilt = {}
        for key, value in row.items():
            if key in values:
                continue
            rebuilt[key] = value
            if key == context_key:
                rebuilt.update(values)
        row.clear()
        row.update(rebuilt)


def generate_entity_dict(elements: List[Dict], 
                        extract_properties_func: Callable, 
                        get_additional_props_func: Optional[Callable] = None,
                        include_keys: Optional[List[str]] = None, 
                        exclude_keys: Optional[List[str]] = None,
                        columns_struct: dict = None,
                        output_format: str = 'DICT') -> List[Dict]:
    """
    Generic method to generate a dictionary representation of entities.

    Args:
        elements (list): List of entity elements
        extract_properties_func: Function to extract properties from an element
        get_additional_props_func: Optional function to get additional properties
        include_keys: Optional list of keys to include in the result (if None, include all)
        exclude_keys: Optional list of keys to exclude from the result (if None, exclude none)
        columns_struct: Optional dict of columns to include (if None, include all)
        output_format (str): Output format (FORM, REPORT, DICT, etc.)

    Returns:
        list: List of entity dictionaries
    """
    result = []
    row_context_keys = []
    # DICT under dict_shape="native"; TABLE only under the executor's structured request (R1)
    native_shape = output_format in ('DICT', 'TABLE') and current_dict_shape() == "native"

    #####
    # Add attributes based on column spec if available, otherwise, add all
    import copy
    for element in elements:
        if not isinstance(element, dict):
            continue

        guid = element.get('elementHeader', {}).get('guid')

        # Use shallow copy and reset only column values for performance
        local_columns_struct = None
        if columns_struct is not None:
            local_columns_struct = columns_struct.copy()
            if 'formats' in local_columns_struct and 'attributes' in local_columns_struct['formats']:
                # Create new list of columns with reset values
                local_columns_struct['formats'] = local_columns_struct['formats'].copy()
                local_columns_struct['formats']['attributes'] = [
                    {**col, 'value': None} if isinstance(col, dict) else col
                    for col in local_columns_struct['formats']['attributes']
                ]

        returned_struct = None
        if local_columns_struct is not None:
            try:
                returned_struct = extract_properties_func(element, local_columns_struct)
            except TypeError:
                returned_struct = None

        # Additional props (if any)
        additional_props = {}
        if get_additional_props_func:
            additional_props = get_additional_props_func(element, guid, output_format)

        # Create entity dictionary
        entity_dict = {}
        context_dict_key = None  # the DICT key of the context graph's column, if the row has one

        cols = local_columns_struct['formats'].get('attributes', None) if local_columns_struct else None
        # The action and activity graphs follow the context graph in a DICT (not in a TABLE, whose
        # rows must all have the same columns).
        companion_source = (returned_struct.get('formats', {}).get('attributes', []) if returned_struct is not None
                            else cols or [])
        companions = (_companion_mermaid_columns(element, [c.get('key') for c in companion_source if isinstance(c, dict)])
                      if output_format == 'DICT' else [])
        if returned_struct is not None:
            for column in returned_struct.get('formats', {}).get('attributes', []):
                key = column.get('key')
                name = column.get('name')
                value = column.get('value')
                detail_spec = column.get('detail_spec')

                if (value in (None, "")) and key in additional_props:
                    value = additional_props[key]
                if native_shape:
                    if 'native' in column:
                        value = column['native']  # R1: lists, related elements as objects
                elif column.get('format'):
                    value = format_for_markdown_table(value, guid)

                # Master-Detail support for DICT format
                if detail_spec and value and output_format in ['DICT', 'TABLE']:
                    values_list = value if isinstance(value, list) else [value]
                    if values_list and all(isinstance(v, dict) for v in values_list):
                        # Use DICT for nested details if top-level is TABLE
                        recursive_ofmt = 'DICT' if output_format == 'TABLE' else output_format
                        detail_struct = select_report_format(detail_spec, recursive_ofmt)
                        if detail_struct:
                            value = generate_output(
                                elements=values_list,
                                search_string="",
                                entity_type=detail_struct.get('target_type') or name,
                                output_format=recursive_ofmt,
                                extract_properties_func=populate_columns_from_properties,
                                columns_struct=detail_struct,
                                include_preamble=False,
                            )

                # Avoid overwriting when multiple columns share the same display name in a spec
                dict_key = name
                if dict_key in entity_dict:
                    logger.warning(f"DICT key collision for display name '{dict_key}'. Suffixing duplicate to preserve all values.")
                    suffix_idx = 1
                    tmp_key = f"{dict_key}_{suffix_idx}"
                    while tmp_key in entity_dict:
                        suffix_idx += 1
                        tmp_key = f"{dict_key}_{suffix_idx}"
                    dict_key = tmp_key
                entity_dict[dict_key] = value
                if key in _CONTEXT_GRAPH_KEYS and context_dict_key is None:
                    context_dict_key = dict_key
                if companions and key in _CONTEXT_GRAPH_KEYS:
                    for companion in companions:
                        entity_dict.setdefault(companion["name"], companion["value"])
                    companions = []
        elif cols:
            for column in cols:
                key = column['key']
                name = column['name']
                value = ""
                props = extract_properties_func(element, columns_struct)
                if key in props:
                    value = props[key]
                elif key in additional_props:
                    value = additional_props[key]
                if  column.get('format', None):
                    value = format_for_markdown_table(value, guid or props.get('GUID'))
                dict_key = name
                if dict_key in entity_dict:
                    logger.warning(f"DICT key collision for display name '{dict_key}'. Suffixing duplicate to preserve all values.")
                    suffix_idx = 1
                    tmp_key = f"{dict_key}_{suffix_idx}"
                    while tmp_key in entity_dict:
                        suffix_idx += 1
                        tmp_key = f"{dict_key}_{suffix_idx}"
                    dict_key = tmp_key
                entity_dict[dict_key] = value
                if key in _CONTEXT_GRAPH_KEYS and context_dict_key is None:
                    context_dict_key = dict_key
                if companions and key in _CONTEXT_GRAPH_KEYS:
                    for companion in companions:
                        entity_dict.setdefault(companion["name"], companion["value"])
                    companions = []
        else:
            props = extract_properties_func(element, local_columns_struct)
            # Add properties based on include/exclude lists
            for key, value in props.items():
                if key not in ['properties', 'mermaid']:  # Skip the raw properties object
                    if (include_keys is None or key in include_keys) and (
                            exclude_keys is None or key not in exclude_keys):
                        entity_dict[key] = value

            # Add additional properties
            for key, value in additional_props.items():
                if (include_keys is None or key in include_keys) and (exclude_keys is None or key not in exclude_keys):
                    entity_dict[key] = value

        result.append(entity_dict)
        row_context_keys.append(context_dict_key)

    if output_format == 'DICT':
        _uniform_companion_keys(result, row_context_keys)
    #####
    # for element in elements:
    #     if element is None:
    #         continue
    #     props = extract_properties_func(element)
    #
    #     # Get additional properties if function is provided
    #     additional_props = {}
    #     if get_additional_props_func:
    #         additional_props = get_additional_props_func(element,props['GUID'], output_format)
    #
    #     # Create entity dictionary
    #     entity_dict = {}
    #
    #     # Add properties based on include/exclude lists
    #     for key, value in props.items():
    #         if key not in [ 'properties', 'mermaid']:  # Skip the raw properties object
    #             if (include_keys is None or key in include_keys) and (
    #                     exclude_keys is None or key not in exclude_keys):
    #                 entity_dict[key] = value
    #
    #     # Add additional properties
    #     for key, value in additional_props.items():
    #         if (include_keys is None or key in include_keys) and (exclude_keys is None or key not in exclude_keys):
    #             entity_dict[key] = value
    #
    #     result.append(entity_dict)

    return result

def resolve_output_formats(entity_type: str,
                           output_format: str,
                           report_spec: Optional[Union[str, dict]] = None,
                           default_label: Optional[str] = None,
                           **kwargs) -> Optional[dict]:
    """
    Resolve a report format structure given an entity type, the desired output format
    (e.g., DICT, LIST, MD, REPORT, FORM), and either a label (str) or a dict of format sets.

    Notes:
    - Preferred naming is report_spec (formerly output_format); compatibility for the
      old 'output_format_spec' terminology has been removed.

    Selection order:
    - If report_spec is a str: select by label.
    - If report_spec is a dict: use get_report_spec_match to pick a matching format.
    - Else: try selecting by entity_type or default_label.
    - Fallback: select "Default".
    """
    from pyegeria.view.base_report_formats import get_report_spec_match

    if report_spec is None and isinstance(kwargs, dict):
        if 'report_spec' in kwargs:
            report_spec = kwargs.get('report_spec')
        elif 'report_format' in kwargs:
            # Still accept 'report_format' as a synonym for report_spec
            report_spec = kwargs.get('report_format')

    if isinstance(report_spec, str):
        return select_report_format(report_spec, output_format)
    if isinstance(report_spec, dict):
        return get_report_spec_match(report_spec, output_format)

    label = default_label or entity_type
    fmt = select_report_format(label, output_format)
    if fmt is None:
        fmt = select_report_format("Default", output_format)
    return fmt


def overlay_additional_values(columns_struct: dict, extra: Optional[dict]) -> dict:
    """
    Overlay extra values into columns_struct only where the column's value is empty or missing.
    Returns the modified columns_struct.
    """
    if not isinstance(columns_struct, dict) or not extra:
        return columns_struct
    columns = columns_struct.get('formats', {}).get('attributes')
    if not isinstance(columns, list):
        return columns_struct
    for col in columns:
        if not isinstance(col, dict):
            continue
        key = col.get('key')
        if not key:
            continue
        if col.get('value') in (None, "") and key in extra:
            col['value'] = extra[key]
    return columns_struct


def populate_common_columns(
    element: dict,
    columns_struct: dict,
    *,
    include_header: bool = True,
    include_relationships: bool = True,
    include_subject_area: bool = True,
    mermaid_source_key: str = 'mermaidGraph',
    mermaid_dest_key: str = 'mermaid'
) -> dict:
    """
    Populate the common columns in columns_struct based on a standard Egeria element shape.

    Steps:
    - Populate from element.properties (camelCase mapped from snake_case keys)
    - Optionally overlay header-derived values (GUID, type_name, times, etc.)
    - Optionally populate relationship-based columns via get_required_relationships
    - Optionally populate subject_area from element.elementHeader.subjectArea.classificationProperties.subjectAreaName
    - If a column with key == mermaid_dest_key is present, set it from mermaid_source_key
    - Do not overwrite non-empty values already set
    """
    # Pre-compute values that will be reused
    props = element.get('properties', {}) if isinstance(element, dict) else {}
    header_props = _extract_referenceable_properties(element) if include_header else {}
    guid = header_props.get('GUID') if include_header else None
    
    # Pre-compute subject area value
    subject_area_val = ""
    if include_subject_area:
        try:
            subject_area = element.get('elementHeader', {}).get('subjectArea') or ""
            if isinstance(subject_area, dict):
                subject_area_val = subject_area.get('classificationProperties', {}).get('subjectAreaName', '')
        except Exception as e:
            logger.debug(f"populate_common_columns: subject_area handling error: {e}")
    
    # Pre-compute mermaid value
    mermaid_val = element.get(mermaid_source_key, '') or ''
    
    # Pre-compute relationship values for efficiency
    relationship_values = {}
    relationship_natives = {}  # R1: the same values, native (related elements as objects)
    if include_relationships:
        formats = columns_struct.get('formats') or {}
        columns = formats.get('attributes') if isinstance(formats, dict) else None
        if isinstance(columns, list):
            for col in columns:
                if not isinstance(col, dict):
                    continue
                key_snake = col.get('key')
                if not key_snake:
                    continue
                key_camel = to_camel_case(key_snake)
                if key_camel not in element and RELATIONSHIP_KEY_ALIASES.get(key_snake) in element:
                    key_camel = RELATIONSHIP_KEY_ALIASES[key_snake]  # fix-now F7
                if key_camel in element:
                    top_val = element.get(key_camel)
                    if isinstance(top_val, (list, dict)) and col.get('detail_spec'):
                        relationship_values[key_snake] = top_val  # raw, for master-detail
                        continue
                    if isinstance(top_val, list):
                        native = [related_ref(item) for item in top_val]
                    elif isinstance(top_val, dict):
                        native = related_ref(top_val)
                    else:
                        native = top_val
                    derived_value = _legacy_text(native, col.get('label'))
                    if derived_value:
                        relationship_values[key_snake] = derived_value
                        relationship_natives[key_snake] = native
    
    # Single pass through columns - consolidate all operations
    col_data = columns_struct
    columns_list = col_data.get('formats', {}).get('attributes', [])
    header = element.get('elementHeader', {}) if isinstance(element, dict) else {}
    
    for column in columns_list:
        if not isinstance(column, dict):
            continue
        
        key = column.get('key')
        if not key:
            continue
        
        # Skip if already has a value
        if column.get('value') not in (None, ""):
            continue
        column.pop('native', None)

        # PY-53: related information named by the column's `source` (class:, rel:, of:)
        if column.get('source'):
            from pyegeria.view.column_source import resolve_source
            native, text = resolve_source(element, column['source'])
            column['native'] = native
            column['value'] = text
            continue

        # 0) Dot notation path resolution
        if "." in key:
            val = _resolve_dot_path(element, key)
            if val is None:
                val = _resolve_dot_path(props, key)
            if val is None:
                val = _resolve_dot_path(header, key)
            
            if val is not None:
                column['value'] = val
                continue
                
        # 0a) Zone Membership: v6 keeps it as an ElementClassification in the header;
        # show the zones as one string, never the classification object.
        if key == 'zone_membership' and not props.get('zoneMembership'):
            zones = _zone_list(header)
            column['native'] = zones
            column['value'] = _legacy_text(zones)
            continue

        # 1) Try properties (camelCase conversion)
        key_camel = to_camel_case(key)
        if key_camel in props:
            column['value'] = props.get(key_camel)
            continue
        
        # 1a) Try elementHeader (generic fallback)
        if key_camel in header:
            h_val = header.get(key_camel)
            if isinstance(h_val, list):
                # A list of classifications (like projectKinds): native {name, properties?}; the
                # legacy text joins the names with ", " (fix-now F1).
                native = []
                for item in h_val:
                    if isinstance(item, dict):
                        nm = item.get('classificationName') or item.get('name') or item.get('displayName') or item.get('qualifiedName')
                        if nm:
                            entry = {"name": nm}
                            if item.get('classificationProperties'):
                                entry["properties"] = item['classificationProperties']
                            native.append(entry)
                        else:
                            native.append(str(item))  # nameless: its text, as before
                    else:
                        native.append(str(item))
                column['native'] = native
                column['value'] = _legacy_text(native)
            elif isinstance(h_val, dict):
                # Generic fallback for dicts in header
                column['value'] = h_val.get('name') or h_val.get('displayName') or h_val.get('qualifiedName') or str(h_val)
            else:
                column['value'] = h_val
            continue

        # 2) Try header properties (from pre-extracted referenceable properties)
        if include_header:
            if key in header_props:
                column['value'] = header_props.get(key)
                continue
            elif isinstance(key, str) and key.lower() == 'guid':
                column['value'] = guid
                continue
        
        # 3) Try relationship values
        if include_relationships and key in relationship_values:
            column['value'] = relationship_values[key]
            if key in relationship_natives:
                column['native'] = relationship_natives[key]
            continue
        
        # 4) Try subject area
        if include_subject_area and key == 'subject_area':
            column['value'] = subject_area_val
            continue
        
        # 5) Try mermaid
        if key == mermaid_dest_key:
            column['value'] = mermaid_val
            continue
        if key in MERMAID_GRAPHS and mermaid_dest_key not in MERMAID_GRAPHS:
            column['value'] = _get_mermaid_graph_value(element, key) or ''
            continue
        # Any other graph key (the generic endings): fill it only when the element carries it,
        # so a column the element lacks keeps the value it had before.
        if is_mermaid_graph_key(key) and mermaid_dest_key not in MERMAID_GRAPHS:
            graph_value = _get_mermaid_graph_value(element, key)
            if graph_value is not None:
                column['value'] = graph_value
            continue
    
    # --- Auto-generate Vega graphs for categorical counts if requested by the columns_struct ---
    # Only do the heavy recursive scan if the report spec actually asks for a BarGraph or PieGraph
    requested_graph_keys = [c.get('key') for c in columns_list if isinstance(c, dict) and c.get('key') and (c['key'].endswith('BarGraph') or c['key'].endswith('PieGraph')) and c.get('value') in (None, "")]
    if requested_graph_keys:
        from pyegeria.view.vega_utilities import generate_vega_bar_chart, generate_vega_pie_chart
        from pyegeria.core.utils import camel_to_title_case
        
        def _is_cat_counts(d: Any) -> bool:
            if not isinstance(d, dict) or not d: return False
            for k, v in d.items():
                if not isinstance(k, str) or not isinstance(v, (int, float)) or isinstance(v, bool): return False
            return True

        def _find_cat_counts(d: Any) -> list[tuple[str, dict]]:
            found = []
            if isinstance(d, dict):
                for k, v in d.items():
                    if _is_cat_counts(v): found.append((k, v))
                    elif isinstance(v, (dict, list)): found.extend(_find_cat_counts(v))
            elif isinstance(d, list):
                for i in d: found.extend(_find_cat_counts(i))
            return found
            
        cat_counts = _find_cat_counts(element)
        cat_graphs = {}
        for cat_key, cat_dict in cat_counts:
            bar_key = f"{cat_key}BarGraph"
            if bar_key in requested_graph_keys:
                cat_graphs[bar_key] = generate_vega_bar_chart(cat_dict, title=f"{camel_to_title_case(cat_key)} Bar Chart")
            pie_key = f"{cat_key}PieGraph"
            if pie_key in requested_graph_keys:
                cat_graphs[pie_key] = generate_vega_pie_chart(cat_dict, title=f"{camel_to_title_case(cat_key)} Pie Chart")

        for col in columns_list:
            key = col.get('key')
            if key in cat_graphs and col.get('value') in (None, ""):
                col['value'] = cat_graphs[key]

    # Get any Feedback Values that have been requested (kept separate as it may have side effects)
    col_data = populate_feedback(element, columns_struct)
    
    return col_data


def _extract_name_from_relationship_item(item: Any) -> Optional[str]:
    """Best-effort extraction of a display/qualified name from a relationship item."""
    try:
        if isinstance(item, dict):
            # Common pattern: item['relatedElement']['properties']['qualifiedName']
            related = item.get('relatedElement') or item.get('related_element')
            if isinstance(related, dict):
                props = related.get('properties') or {}
                name = (  # qualifiedName first (My Egeria splits it; the "::" link wrap needs it). A
                    # display-name label is per column (Column.label, R2), never a global flip (F7 read-back).
                    props.get('qualifiedName')
                    or props.get('displayName')
                    or props.get('name')
                )
                if name:
                    return name
            # Sometimes the properties may be at the top level of the item
            name = (
                item.get('qualifiedName')
                or item.get('displayName')
                or item.get('name')
            )
            if name:
                return name
        elif isinstance(item, str):
            return item
    except Exception as e:
        logger.debug(f"_extract_name_from_relationship_item: error extracting name: {e}")
    return None


def extract_mermaid_only(elements: Union[Dict, List[Dict]], columns_struct: Optional[dict] = None) -> str:
    """
    Extract Mermaid graph data from elements.

    If columns_struct is provided, only the Mermaid attributes selected by the
    active report spec are rendered. If no Mermaid attributes are selected,
    legacy behavior renders mermaidGraph.
    """
    if isinstance(elements, dict):
        elements = [elements]

    result = []
    for element in elements:
        if isinstance(element, str):
            result.append(element)
            continue

        selected_mermaid = _extract_selected_mermaid_fields(element, columns_struct)
        result.append("\n\n".join(selected_mermaid))

    return "\n\n".join(result)

def extract_basic_dict(elements: Union[Dict, List[Dict]]) -> Union[Dict, List[Dict]]:
    """
    Extract basic dictionary data from elements.

    Args:
        elements: Dictionary or list of dictionaries containing element data

    Returns:
        Dictionary or list of dictionaries with extracted data
    """
    if isinstance(elements, dict):
        body = {'guid': elements['elementHeader']['guid']}
        for key in elements['properties']:
            body[key] = elements['properties'][key]

        # Add classifications if present
        classifications = elements['elementHeader'].get('classifications', [])
        if classifications:
            classification_names = "["
            for classification in classifications:
                if len(classification_names) > 1:
                    classification_names += ", "
                classification_names += f"{classification['classificationName']}"
            body['classification_names'] = classification_names + ']'

        return body

    result = []
    for element in elements:
        if element is None:
            continue
        body = {'guid': element['elementHeader']['guid']}
        for key in element['properties']:
            body[key] = element['properties'][key]

        # Add classifications if present
        classifications = element['elementHeader'].get('classifications', [])
        if classifications:
            classification_names = "["
            for classification in classifications:
                if len(classification_names) > 1:
                    classification_names += ", "
                classification_names += f"{classification['classificationName']}"
            body['classifications'] = classification_names + ']'

        result.append(body)
    return result

def _extract_default_properties(element: dict, columns_struct: dict) -> dict:
    props = element.get('properties', {}) or {}
    normalized = {
        'properties': props,
        'elementHeader': element.get('elementHeader', {}),
    }
    # Common population pipeline
    col_data = populate_common_columns(element, columns_struct)
    columns_list = col_data.get('formats', {}).get('attributes', [])

    return col_data


def _generate_default_output(elements: dict | list[dict], search_string: str,
                             element_type_name: str | None,
                             output_format: str = 'DICT',
                             report_format: dict | str | None = None,
                             **kwargs) -> str | list[dict]:
    entity_type = 'Referenceable' if element_type_name is None else element_type_name
    # Backward compatibility: accept legacy kwarg
    if report_format is None and isinstance(kwargs, dict) and 'report_spec' in kwargs:
        report_format = kwargs.get('report_spec')
    if report_format:
        if isinstance(report_format, str):
            output_formats = select_report_format(report_format, output_format)
        elif isinstance(report_format, dict):
            output_formats = get_report_spec_match(report_format, output_format)
        else:
            output_formats = None
    else:
        output_formats = select_report_format(entity_type, output_format)
    if output_formats is None:
        output_formats = select_report_format('Default', output_format)
    return generate_output(
        elements=elements,
        search_string=search_string,
        entity_type=entity_type,
        output_format=output_format,
        extract_properties_func=_extract_default_properties,
        get_additional_props_func=None,
        columns_struct=output_formats,
    )


def _normalize_mermaid_graph(mermaid_code: str) -> str:
    """Normalize and transform Mermaid graph for broad compatibility.
    - Ensures standard line endings (\n)
    - Escapes literal newlines in double-quoted labels
    - Converts newer @{ shape: ..., label: ... } syntax to standard nodes
    - Removes frontmatter (---) which is often unsupported in older versions
    """
    if not mermaid_code or not isinstance(mermaid_code, str):
        return mermaid_code

    if not NORMALIZE_MERMAID:
        return mermaid_code

    # 1. Basic normalization
    mermaid_code = mermaid_code.strip().replace("\r\n", "\n").replace("\r", "\n")

    # 2. Handle frontmatter (move title out of Mermaid block if present)
    if mermaid_code.startswith("---"):
        parts = mermaid_code.split("---", 2)
        if len(parts) >= 3:
            mermaid_code = parts[2].strip()

    # 3. Escape literal newlines in labels
    if '"' in mermaid_code:
        mermaid_code = re.sub(
            r'"(?:[^"\\]|\\.)*"',
            lambda m: m.group(0).replace("\n", "\\n"),
            mermaid_code,
        )

    # 4. Syntax Compatibility Transformation
    def transform_shape(match):
        node_id = match.group(1)
        shape_type = match.group(2).lower()
        label = match.group(3)

        if shape_type in ("rounded", "stadium"):
            return f"{node_id}({label})"
        elif shape_type in ("diamond", "decision"):
            return f"{node_id}{{{label}}}"
        elif shape_type in ("circle",):
            return f"{node_id}(({label}))"
        elif shape_type in ("hexagon",):
            return f"{node_id}{{{{{label}}}}}"
        else:
            # Default to square box for unknown/doc/etc.
            return f"{node_id}[{label}]"

    # Regex to match: node_id@{ shape: some_shape, label: "some label" }
    mermaid_code = re.sub(
        r"(\w+)\s*@\{\s*shape:\s*(\w+),\s*label:\s*(\"(?:[^\"\\]|\\.)*\")\s*\}",
        transform_shape,
        mermaid_code,
    )
    out = _normalize_escaped_mermaid_newlines(mermaid_code)
    return out


def _lg_node_title(d: Dict[str, Any]) -> str:
    return (
        d.get("displayName")
        or d.get("name")
        or d.get("qualifiedName")
        or d.get("guid")
        or "(unnamed)"
    )


def _lg_rel_label(d: Dict[str, Any]) -> str:
    try:
        return (
            (d.get("relationshipHeader") or {}).get("type", {}).get("typeName")
            or "related"
        )
    except Exception:
        return "related"


def _lg_extract_peers(norm: Dict[str, Any]) -> list[Dict[str, Any]]:
    peers: list[Dict[str, Any]] = []
    for k, v in norm.items():
        if k == "nested_elements":
            continue
        if isinstance(v, list) and v and all(isinstance(i, dict) for i in v):
            # Treat lists that carry a relationshipHeader as peer links
            if any(isinstance(i.get("relationshipHeader"), dict) for i in v):
                peers.extend(v)
        # Some materializations may have already flattened peer items without explicit key markers
    return peers


def _lg_extract_children(norm: Dict[str, Any]) -> list[Dict[str, Any]]:
    items = norm.get("nested_elements")
    if isinstance(items, list) and all(isinstance(i, dict) for i in items):
        return items
    return []


def generate_linked_graph_report(
    elements: Union[Dict[str, Any], List[Dict[str, Any]]],
    *,
    entity_type: str = "Referenceable",
    max_depth: int = 5,
    include_peers: bool = True,
    include_children: bool = True,
) -> str:
    """
    Produce a recursive, linked Markdown report that walks peers and children.
    - Adds anchors by GUID and intra-doc links for peer/child elements
    - Renders each GUID exactly once; later references are links only
    """
    items: List[Dict[str, Any]] = elements if isinstance(elements, list) else [elements]
    visited: set[str] = set()
    lines: list[str] = []

    def render_node(raw: Dict[str, Any], depth: int = 0) -> None:
        norm = materialize_egeria_summary(raw)
        guid = norm.get("guid") or f"no-guid-{id(norm)}"
        title = _lg_node_title(norm)

        if guid in visited:
            return

        visited.add(guid)
        # Section header and identifiers
        if lines:
            lines.append("\n---\n")
        lines.append(
            f'# {norm.get("type", entity_type)} Name: {title} <a id="{guid}" name="{guid}"></a>\n'
        )
        qn = norm.get("qualifiedName")
        if qn:
            lines.append(f"- Qualified Name: `{qn}`")
        lines.append(f"- GUID: `{guid}`\n")

        # Scalar properties (skip big nested/header keys)
        keys_to_skip = {"guid", "type", "name", "displayName", "qualifiedName", "nested_elements"}
        props = []
        mermaid_blocks = []
        for k, v in norm.items():
            if k in keys_to_skip:
                continue

            # Special handling for Mermaid graphs
            if isinstance(v, str) and ("flowchart" in v.lower() or "mermaid" in k.lower()):
                mermaid_blocks.append((k, v))
                continue

            if isinstance(v, (dict, list)):
                continue
            props.append((k, v))

        if props:
            lines.append("### Properties")
            for k, v in sorted(props, key=lambda kv: kv[0].lower()):
                lines.append(f"- {k}: {v}")
            lines.append("")

        for k, v in mermaid_blocks:
            lines.append(f"### {camel_to_title_case(k)}")
            lines.append("```mermaid")
            # Normalize and transform Mermaid graph for compatibility
            mermaid_code = _normalize_mermaid_graph(v)
            lines.append(mermaid_code)
            lines.append("```\n")

        if depth >= max_depth:
            return

        peers = _lg_extract_peers(norm) if include_peers else []
        children = _lg_extract_children(norm) if include_children else []

        if peers:
            lines.append("### Peers")
            for p in peers:
                pn = materialize_egeria_summary(p)
                plabel = _lg_rel_label(p)
                lines.append(f"- [{_lg_node_title(pn)}](#{pn.get('guid')}) — {plabel}")
            lines.append("")

        if children:
            lines.append("### Children")
            for c in children:
                cn = materialize_egeria_summary(c)
                lines.append(f"- [{_lg_node_title(cn)}](#{cn.get('guid')})")
            lines.append("")

        # Recurse
        for nxt in list(peers) + list(children):
            render_node(nxt, depth + 1)

    for el in items:
        if isinstance(el, dict):
            render_node(el, 0)

    return "\n".join(lines)


def generate_output(elements: Union[Dict, List[Dict]],
               search_string: Optional[str] = None,
               entity_type: str = "Referenceable",
               output_format: str = "DICT",
               extract_properties_func: Optional[Callable] = None,
               get_additional_props_func: Optional[Callable] = None,
               columns_struct: dict = None,
               include_preamble: bool = True,
               dict_shape: Optional[str] = None,
               **kwargs) -> Union[str, list[dict]]:
    """
    Generate output in the specified format for the given elements.

    Args:
        elements: Dictionary or list of dictionaries containing element data
        search_string: The search string used to find the elements
        entity_type: The type of entity (e.g., "Glossary", "Term", "Category")
        output_format: The desired output format (MD, FORM, REPORT, LIST, DICT, MERMAID, HTML)
        extract_properties_func: Function to extract properties from an element
        get_additional_props_func: Optional function to get additional properties
        columns_struct: Optional report specification structure
        include_preamble: Whether to include the report header/preamble
        **kwargs: Additional arguments, including potential 'filter_string'

    Returns:
        Formatted output as string or list of dictionaries
    """
    if extract_properties_func is None:
        extract_properties_func = _extract_referenceable_properties

    if search_string is None:
        search_string = kwargs.get('filter_string')

    columns = columns_struct['formats'].get('attributes',None) if columns_struct else None
    if not columns:
        columns_struct = select_report_format("Default",output_format)
        if columns_struct:
            columns = columns_struct.get('formats', {}).get('attributes', None)

    target_type = (columns_struct.get('target_type') if columns_struct else None) or entity_type or "Referenceable"

    # Ensure elements is a list
    if isinstance(elements, dict):
        elements = [elements]

    # Handle empty search string. The REPORT preamble names a search string only when the caller
    # searched (a fetch by GUID is not a search; 6.2.28), so remember whether one was given.
    searched_for = search_string or None
    if search_string is None or search_string == '':
        search_string = "All"

    # Set the output format to DICT to return values to table display
    # if output_format == "TABLE":
    #     output_format = "DICT"

    # Generate output based on format
    if output_format.upper() == 'JSON':
        return elements

    if output_format == 'MERMAID':
        return extract_mermaid_only(elements, columns_struct)

    elif output_format in ('HTML', 'GRAPH'):
        report_output = generate_output(
            elements=elements,
            search_string=searched_for,
            entity_type=entity_type,
            output_format="REPORT",
            extract_properties_func=extract_properties_func,
            get_additional_props_func=get_additional_props_func,
            columns_struct=columns_struct
        )
        return markdown_to_html(report_output)

    if output_format in ('DICT', 'TABLE'):
        if dict_shape is not None:  # R1: an explicit shape for this call; otherwise the caller's context
            with dict_shape_for_call(dict_shape):
                return generate_entity_dict(elements, extract_properties_func, get_additional_props_func,
                                            columns_struct=columns_struct, output_format=output_format)
        return generate_entity_dict(elements, extract_properties_func, get_additional_props_func, columns_struct=columns_struct, output_format=output_format)
    elif output_format == 'LIST':
        return generate_entity_md_table(elements, search_string, entity_type, extract_properties_func, columns_struct, get_additional_props_func, output_format=output_format)

    elif output_format == 'REPORT-GRAPH':
        return generate_linked_graph_report(
            elements=elements,
            entity_type=target_type,
            max_depth=kwargs.get('max_depth', 5),
            include_peers=kwargs.get('include_peers', True),
            include_children=kwargs.get('include_children', True),
        )

    else:  #  MD, FORM, REPORT
        elements_md = ""
        elements_action = "Details"
        if include_preamble:
            elements_md, elements_action = make_preamble(
                obj_type=target_type,
                search_string=searched_for if output_format == "REPORT" else search_string,
                output_format=output_format
            )

        elements_md += generate_entity_md(
            elements=elements,
            elements_action=elements_action,
            output_format=output_format,
            entity_type=target_type,
            extract_properties_func=extract_properties_func,
            get_additional_props_func=get_additional_props_func,
            columns_struct = columns_struct
        )

        return elements_md
