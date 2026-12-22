# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Directory layouts as plain dicts: the shape pyegeria reads from Egeria and writes to it.

**Two models.** On an Egeria with the folder layout specification model (0583), a layout's rules are a
DataFolderLayoutSpecification and its PathSegmentSpecifications: :func:`async_read_specification` reads one, in the
graph shape pyegeria.layout.specification makes (see the end of this module). There, a DirectorySchemaType with
PathSegmentAttributes records only the path names a survey *found*; the folder survey no longer checks a folder against
it. Everything else in this module reads and writes that template tree, which was the layout itself before 0583:
use it for a platform without 0583, and on a 0583 platform only to show observed names.

A template layout is the tree of path segments of a DirectorySchemaType (see pyegeria.core.egeria_layout_names). At
the pyegeria boundary it is a plain dict, built and read here without any I/O apart from the read helpers at the end:

    {
      "schemaType": {"guid", "qualifiedName", "displayName", "description", "versionIdentifier",
                     "additionalProperties"},
      "rule": {"guid", "qualifiedName", "displayName", "enforcementMode", "additionalProperties"} | None,
      "binding": [{"folderGuid", "folderQualifiedName", "via": "Schema" | "GovernedBy"}],   # a folder's layout only
      "segments": [
        {"position", "segmentType", "namePattern", "required", "multiple", "artifactRole", "qualifiedName",
         "displayName", "guid", "additionalProperties", "children": [...same shape...]}
      ]
    }

Keys always come in this order. A key whose value Egeria did not return is left out, and nothing is defaulted:
``required`` and ``multiple`` are reported as stored. Segments are ordered as Egeria's folder survey orders them:
by ``position`` (missing, or 0 and below, last), then ``segmentType``, then ``namePattern``. Without GUIDs
(``include_guids=False``) the dict is also the input shape for writing a layout.

A layout can also be written as text in Egeria's own template grammar, one path per line, as the folder survey
proposes it and the adopt action accepts it::

    run_{n:\\d+}/ [multiple]
    run_{n:\\d+}/report.pdf
    run_{n:\\d+}/notes.txt [optional] [role=notes]

A line that ends in ``/`` is a directory; ``[optional]``, ``[multiple]`` and ``[role=...]`` describe the last
segment of the path; blank lines and lines starting with ``#`` are ignored. :func:`template_to_segments` and
:func:`segments_to_template` convert between the two, as Egeria's DirectoryLayout.fromTemplate and toTemplate do.

A variable ``{name:regex}`` in a name pattern must use only the regular expressions Java and Python read the same way
(see pyegeria.core.directory_layout_regex). A pattern outside that subset is refused with a
:class:`LayoutTemplateError`, both when a template is read and when a segment is written.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Optional

from pyegeria.core import egeria_layout_names as names
from pyegeria.core._exceptions import PyegeriaInvalidParameterException
from pyegeria.core.directory_layout_regex import shared_regex_problem
from pyegeria.core.egeria_6_4_bodies import e64_url, refuse

SCHEMA_TYPE_KEYS = ("guid", "qualifiedName", "displayName", "description", "versionIdentifier",
                    "additionalProperties")
RULE_KEYS = ("guid", "qualifiedName", "displayName", "enforcementMode", "additionalProperties")
SEGMENT_KEYS = ("position", "segmentType", "namePattern", "required", "multiple", "artifactRole", "qualifiedName",
                "displayName", "guid", "additionalProperties", "children")
#: The keys a segment may carry when it is written (position and guid are given by the tree, not the caller).
SEGMENT_INPUT_KEYS = frozenset(SEGMENT_KEYS)

_FLAG = re.compile(r"\s+\[(optional|multiple|role=[^\]]*)]\s*$")


# --- Checks ------------------------------------------------------------------------------------------------

def split_path(path: str) -> list[str]:
    """The segment names of a template path: split at ``/`` outside ``{...}``, empty names dropped."""
    out: list[str] = []
    current: list[str] = []
    depth = 0
    for ch in path:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if ch == "/" and depth <= 0:
            if current:
                out.append("".join(current))
                current = []
        else:
            current.append(ch)
    if current:
        out.append("".join(current))
    return out


class LayoutTemplateError(PyegeriaInvalidParameterException, ValueError):
    """A layout template or name pattern that cannot be used. Nothing was sent to Egeria."""


def _refuse_template(method: str, reason: str) -> None:
    raise LayoutTemplateError(None, context={"caller_method": method}, additional_info={"reason": reason})


#: What a variable with no regex matches, as in Egeria's PathSegment.
ANY_TEXT = "[^/]+?"


def compile_name_pattern(pattern: Any, method: str = "compile_name_pattern") -> re.Pattern:
    """The regular expression a name pattern stands for, to be matched against a whole name.

    Refused: an empty pattern, a ``{`` not closed with ``}``, a ``}`` that closes nothing, a ``/`` outside a variable
    (one segment is one name), and a variable's regex outside the subset Java and Python read the same way."""
    if not isinstance(pattern, str) or not pattern.strip():
        _refuse_template(method, f"{method}: a path segment needs a namePattern (literal text with optional {{name}} "
                                 f"or {{name:regex}} variables).")
    out: list[str] = []
    literal: list[str] = []
    variable: list[str] = []
    depth = 0
    for ch in pattern:
        if ch == "{":
            depth += 1
            if depth == 1:
                out.append(re.escape("".join(literal)))
                literal = []
                continue
        elif ch == "}":
            depth -= 1
            if depth < 0:
                _refuse_template(method, f"{method}: the name pattern {pattern!r} closes a variable that was not "
                                         f"opened.")
            if depth == 0:
                out.append(_variable_regex(pattern, "".join(variable), method))
                variable = []
                continue
        elif ch == "/" and depth == 0:
            _refuse_template(method, f"{method}: the name pattern {pattern!r} holds a '/'; a segment is one name, and "
                                     f"the levels of a path are nested segments.")
        (variable if depth else literal).append(ch)
    if depth != 0:
        _refuse_template(method, f"{method}: the name pattern {pattern!r} has a variable that is not closed with }}.")
    out.append(re.escape("".join(literal)))
    return re.compile("".join(out), re.ASCII)


def _variable_regex(pattern: str, variable: str, method: str) -> str:
    """The regex of one variable (the text between its braces): ``name`` or ``name:regex``."""
    colon = variable.find(":")
    if not 0 <= colon < len(variable) - 1:
        return ANY_TEXT
    rx = variable[colon + 1:]
    problem = shared_regex_problem(rx)
    if problem:
        _refuse_template(method, f"{method}: the name pattern {pattern!r} has the regex {rx!r}, which is outside what "
                                 f"Java (Egeria) and Python read the same way: {problem}.")
    return f"(?:{rx})"


def check_name_pattern(pattern: Any, method: str) -> None:
    """Refuse a name pattern Egeria's folder survey could not use, or could read differently from pyegeria
    (see :func:`compile_name_pattern`)."""
    compile_name_pattern(pattern, method)


def check_segment_type(segment_type: Any, method: str) -> None:
    if segment_type not in names.SEGMENT_TYPES:
        refuse(method, f"{method}: segmentType must be one of {', '.join(names.SEGMENT_TYPES)}, "
                       f"not {segment_type!r}.")


def check_enforcement_mode(mode: Any, method: str) -> None:
    if mode is not None and mode not in names.ENFORCEMENT_MODES:
        refuse(method, f"{method}: enforcementMode must be one of {', '.join(names.ENFORCEMENT_MODES)}, "
                       f"not {mode!r}.")


def check_position(position: Any, method: str) -> None:
    if type(position) is not int or position < 1:
        refuse(method, f"{method}: position must be an int of 1 or more, not {position!r}. Position counts "
                       f"from 1 and orders the segments of one parent; Egeria reads 0 as no position, and the "
                       f"folder survey sorts an unpositioned segment last.")


def check_segments(segments: Any, method: str, where: str = "segments") -> None:
    """Refuse a segment tree that cannot be written: not a list of dicts, an unknown key, a bad segmentType or
    namePattern, a file with children, a non-bool required or multiple, or two siblings with the same type and
    pattern (Egeria's template parser would merge them)."""
    if not isinstance(segments, list):
        refuse(method, f"{method}: {where} must be a list of segments, not {type(segments).__name__}.")
    seen: set[tuple[str, str]] = set()
    for i, seg in enumerate(segments):
        at = f"{where}[{i}]"
        if not isinstance(seg, dict):
            refuse(method, f"{method}: {at} must be a dict, not {type(seg).__name__}.")
        unknown = sorted(set(seg) - SEGMENT_INPUT_KEYS)
        if unknown:
            refuse(method, f"{method}: {at} has keys a path segment does not have: {', '.join(unknown)}. "
                           f"A segment has: {', '.join(SEGMENT_KEYS)}.")
        check_segment_type(seg.get("segmentType"), method)
        check_name_pattern(seg.get("namePattern"), method)
        for key in ("required", "multiple"):
            if seg.get(key) is not None and type(seg[key]) is not bool:
                refuse(method, f"{method}: {at}.{key} must be true or false, not {seg[key]!r}.")
        if seg.get("artifactRole") is not None and not isinstance(seg["artifactRole"], str):
            refuse(method, f"{method}: {at}.artifactRole must be a string.")
        if seg.get("additionalProperties") is not None and not isinstance(seg["additionalProperties"], dict):
            refuse(method, f"{method}: {at}.additionalProperties must be a map of strings.")
        if seg.get("position") is not None:
            check_position(seg["position"], method)
        pair = (seg["segmentType"], seg["namePattern"])
        if pair in seen:
            refuse(method, f"{method}: {at} repeats the {pair[0]} {pair[1]!r} of an earlier sibling.")
        seen.add(pair)
        children = seg.get("children") or []
        if children and seg["segmentType"] == "file":
            refuse(method, f"{method}: {at} is a file and cannot have children.")
        if children:
            check_segments(children, method, f"{at}.children")


# --- Order and names ---------------------------------------------------------------------------------------

def segment_sort_key(segment: dict) -> tuple:
    """The folder survey's order: position (missing, 0 or below: last), then segmentType, then namePattern."""
    position = segment.get("position")
    rank = position if isinstance(position, int) and position > 0 else 2 ** 31 - 1
    return rank, segment.get("segmentType") or "", segment.get("namePattern") or ""


def segment_path(parent_path: str, segment: dict) -> str:
    """The path of a segment within its layout: ``parent/`` plus its name, with ``/`` after a directory."""
    return parent_path + segment["namePattern"] + ("/" if segment.get("segmentType") == "directory" else "")


def segment_qualified_name(schema_type_qualified_name: str, path: str) -> str:
    """``<schema type qualifiedName>::<path>``, as Egeria's adopt action names a segment."""
    return f"{schema_type_qualified_name}::{path}"


# --- The template grammar ----------------------------------------------------------------------------------

def template_to_segments(template: Optional[str], method: str = "template_to_segments") -> list[dict]:
    """The segment tree of a layout written in Egeria's template grammar (see the module docstring).

    Each segment is ``{"segmentType", "namePattern", "required", "multiple"[, "artifactRole"][, "children"]}``.
    A directory a line passes through without naming it last keeps required true and multiple false, as in
    Egeria. Positions are not given: the order of the lines is the order of the list."""
    root: list[dict] = []
    if template is None:
        return root
    for raw in template.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        optional = multiple = False
        role: Optional[str] = None
        m = _FLAG.search(line)
        while m:
            flag = m.group(1)
            if flag == "optional":
                optional = True
            elif flag == "multiple":
                multiple = True
            else:
                role = flag[len("role="):].strip()
            line = line[:m.start()]
            m = _FLAG.search(line)
        last_is_directory = line.endswith("/")
        parts = split_path(line)
        if not parts:
            _refuse_template(method, f"{method}: the template line {raw!r} has no path.")
        siblings = root
        for i, part in enumerate(parts):
            last = i == len(parts) - 1
            seg_type = "file" if (last and not last_is_directory) else "directory"
            check_name_pattern(part, method)
            seg = next((s for s in siblings if s["segmentType"] == seg_type and s["namePattern"] == part), None)
            if seg is None:
                seg = {"segmentType": seg_type, "namePattern": part, "required": True, "multiple": False}
                siblings.append(seg)
            if last:
                seg["required"] = not optional
                seg["multiple"] = multiple
                if role:
                    seg["artifactRole"] = role
            if seg_type == "directory":
                siblings = seg.setdefault("children", [])
    _drop_empty_children(root)
    return root


def _drop_empty_children(segments: list[dict]) -> None:
    for seg in segments:
        if "children" in seg:
            if seg["children"]:
                _drop_empty_children(seg["children"])
            else:
                del seg["children"]


def segments_to_template(segments: Iterable[dict], parent_path: str = "") -> str:
    """The segment tree as Egeria's template text, one line per segment, in the order given. A missing
    ``required`` is written as required (Egeria's default) and a missing ``multiple`` as single."""
    lines: list[str] = []
    for seg in segments:
        path = segment_path(parent_path, seg)
        line = path
        if seg.get("required") is False:
            line += " [optional]"
        if seg.get("multiple") is True:
            line += " [multiple]"
        if seg.get("artifactRole") is not None:
            line += f" [role={seg['artifactRole']}]"
        lines.append(line + "\n")
        if seg.get("segmentType") == "directory" and seg.get("children"):
            lines.append(segments_to_template(seg["children"], path))
    return "".join(lines)


# --- Elements as dicts -------------------------------------------------------------------------------------

def element_guid(element: dict) -> Optional[str]:
    return ((element or {}).get("elementHeader") or {}).get("guid")


def element_type(element: dict) -> str:
    return (((element or {}).get("elementHeader") or {}).get("type") or {}).get("typeName", "")


def element_super_types(element: dict) -> tuple[str, ...]:
    return tuple((((element or {}).get("elementHeader") or {}).get("type") or {}).get("superTypeNames") or ())


def is_type(element: dict, type_name: str) -> bool:
    """The element is of `type_name` or a subtype of it (as far as its header says)."""
    return element_type(element) == type_name or type_name in element_super_types(element)


def element_properties(element: dict) -> dict:
    return (element or {}).get("properties") or {}


def relationship_properties(element: dict) -> dict:
    return ((element or {}).get("relatedBy") or {}).get("relationshipProperties") or {}


def _picked(source: dict, keys: Iterable[str], guid: Optional[str], include_guids: bool) -> dict:
    out: dict = {}
    for key in keys:
        if key == "guid":
            if include_guids and guid:
                out["guid"] = guid
            continue
        if source.get(key) is not None:
            out[key] = source[key]
    return out


def schema_type_dict(element: dict, include_guids: bool = True) -> dict:
    return _picked(element_properties(element), SCHEMA_TYPE_KEYS, element_guid(element), include_guids)


def rule_dict(element: dict, include_guids: bool = True) -> dict:
    return _picked(element_properties(element), RULE_KEYS, element_guid(element), include_guids)


def segment_dict(element: dict, children: list[dict], include_guids: bool = True) -> dict:
    """One segment of the export dict: the element's own properties, its link's position, its children."""
    props = dict(element_properties(element))
    position = relationship_properties(element).get("position")
    if position is not None:
        props["position"] = position
    out = _picked(props, [k for k in SEGMENT_KEYS if k != "children"], element_guid(element), include_guids)
    if children:
        out["children"] = children
    return out


def layout_dict(schema_type: dict, segments: list[dict], rule: Optional[dict] = None,
                binding: Optional[list[dict]] = None, include_guids: bool = True) -> dict:
    """The export dict, keys in order (see the module docstring)."""
    out: dict = {"schemaType": schema_type_dict(schema_type, include_guids),
                 "rule": rule_dict(rule, include_guids) if rule else None}
    if binding is not None:
        out["binding"] = [{k: v for k, v in b.items() if include_guids or k != "folderGuid"} for b in binding]
    out["segments"] = segments
    return out


# --- Reads (the only I/O here) -----------------------------------------------------------------------------

RELATED_PAGE_SIZE = 100
RELATED_MAX_PAGES = 100


async def async_related(client: Any, guid: str, relationship: str, start_at_end: int = 1) -> list[dict]:
    """Every element related to `guid` by `relationship`, read page by page from Classification Explorer: its header,
    its properties and the link that relates it. Not what the element is itself related to, nor its diagram: with
    Egeria's default depth those made up nearly all of the answer (3.2 MB for the 83 names of one layout, and 7 seconds
    against 0.07), and a large layout ran past the client's time limit. Egeria's not-found (nothing related) is an
    empty list."""
    from pyegeria.core._exceptions import PyegeriaNotFoundException
    url = e64_url(client.platform_url, client.view_server, names.RELATED_ELEMENTS, elementGUID=guid,
                  relationshipTypeName=relationship, startingAtEnd=str(start_at_end))
    out: list[dict] = []
    for page in range(RELATED_MAX_PAGES):
        body = {"class": "ResultsRequestBody", "startFrom": page * RELATED_PAGE_SIZE, "pageSize": RELATED_PAGE_SIZE,
                "graphQueryDepth": 0}
        try:
            response = await client._async_make_request("POST", url, body)
        except PyegeriaNotFoundException:
            break
        elements = (response.json() or {}).get(names.ROOT_ELEMENTS_LIST_KEY) or []
        out.extend(e for e in elements if isinstance(e, dict))
        if len(elements) < RELATED_PAGE_SIZE:
            break
    else:
        refuse("async_related", f"async_related: more than {RELATED_PAGE_SIZE * RELATED_MAX_PAGES} elements are "
                                f"related to {guid} by {relationship}; the layout was not read.")
    return out


async def async_retrieve(client: Any, path: str, *, graph_query_depth: Optional[int] = None,
                         **guids: str) -> Optional[dict]:
    """One element by GUID through a ``…/retrieve`` path; None when Egeria has no such element.

    `graph_query_depth` is how far Egeria follows the element's relationships. 0 is much faster, and right for a caller
    that uses only the element's header and properties. Left out, Egeria uses its own default, and the answer also has
    the related elements and the diagram, which some callers use (Dr.Egeria's search keywords, the Portal's layout
    diagram)."""
    from pyegeria.core._exceptions import PyegeriaNotFoundException
    url = e64_url(client.platform_url, client.view_server, path, **guids)
    body: dict = {"class": "GetRequestBody"}
    if graph_query_depth is not None:
        body["graphQueryDepth"] = graph_query_depth
    try:
        response = await client._async_make_request("POST", url, body)
    except PyegeriaNotFoundException:
        return None
    element = (response.json() or {}).get("element")
    return element if isinstance(element, dict) else None


async def async_segment_tree(client: Any, parent_guid: str, relationship: str, include_guids: bool = True,
                             _seen: Optional[set] = None) -> list[dict]:
    """The PathSegmentAttributes below a schema type (AttributeForSchema) or a segment (NestedSchemaAttribute),
    each with its children, in the folder survey's order. A segment reached twice is read once."""
    seen = _seen if _seen is not None else set()
    segments: list[dict] = []
    for element in await async_related(client, parent_guid, relationship):
        if not is_type(element, names.PATH_SEGMENT_ATTRIBUTE):
            continue
        guid = element_guid(element)
        if guid in seen:
            continue
        seen.add(guid)
        children = await async_segment_tree(client, guid, names.NESTED_SCHEMA_ATTRIBUTE, include_guids, seen)
        segments.append(segment_dict(element, children, include_guids))
    segments.sort(key=segment_sort_key)
    return segments


# --- The specification model (0583) ------------------------------------------------------------------------

#: Relationship properties a reader keeps, per kind of link (all of them; nothing is defaulted).
_RULE_KIND = {names.ALLOWED_PATH_SEGMENT: "allowed", names.REQUIRED_PATH_SEGMENT: "required",
              names.UNCHECKED_PATH_SEGMENT: "unchecked"}
_ELEMENT_KEYS_LEFT_OUT = {names.QUALIFIED_NAME, names.VERSION_IDENTIFIER, names.DISPLAY_NAME, "class", "typeName"}
#: Left out of a relationship's properties: Egeria returns them with the relationship's typeName (and a class).
_RELATIONSHIP_KEYS_LEFT_OUT = {"class", "typeName"}


def _link_properties(element: dict) -> dict:
    return {k: v for k, v in relationship_properties(element).items() if k not in _RELATIONSHIP_KEYS_LEFT_OUT}


def _key_after(qualified_name: Optional[str], prefix: str) -> Optional[str]:
    if not qualified_name:
        return None
    return qualified_name[len(prefix):] if qualified_name.startswith(prefix) else qualified_name


#: Egeria's answer when several elements have the unique name looked up (OpenMetadataClient): an HTTP 404, as for
#: none, so it must be told apart by its message id.
SEVERAL_FOUND_MESSAGE_ID = "OPEN-METADATA-404-002"


def several_found(answer: Any) -> bool:
    """`answer` (an exception, or Egeria's response dict) is "more than one element has this name", not "none"."""
    info = answer if isinstance(answer, dict) else (getattr(answer, "additional_info", None) or {})
    text = " ".join(str(x) for x in (info.get("exceptionErrorMessageId"), info.get("exceptionErrorMessage"),
                                     "" if isinstance(answer, dict) else answer))
    return SEVERAL_FOUND_MESSAGE_ID in text or "404-002" in text or "entities where found" in text


async def async_guid_by_qualified_name(client: Any, qualified_name: str, method: str) -> Optional[str]:
    """The GUID of the one element with this qualifiedName, or None when there is none. Egeria does not keep
    qualified names unique: when several elements have it, this refuses rather than answer "none" (a caller that
    then created would make one more). Egeria answers "none" with HTTP 200 and a GUIDResponse without a guid
    (checked on a 0583 platform, 2026-12-18); a 404 not-found reads as none too. Any other answer without a GUID
    refuses."""
    from pyegeria.core._exceptions import PyegeriaNotFoundException
    url = e64_url(client.platform_url, client.view_server, names.GUID_BY_UNIQUE_NAME)
    body = {"class": "FindPropertyNameProperties", "propertyName": names.QUALIFIED_NAME,
            "propertyValue": qualified_name}
    try:
        response = await client._async_make_request("POST", url, body)
    except PyegeriaNotFoundException as exc:
        if several_found(exc):
            refuse(method, f"{method}: more than one element is named {qualified_name}; nothing was created or "
                           f"changed. Remove or rename the extra ones first.")
        return None
    answer = response.json() if response is not None else None
    guid = answer.get("guid") if isinstance(answer, dict) else None
    if isinstance(guid, str) and guid:
        return guid
    if isinstance(answer, dict) and answer.get("class") == "GUIDResponse" and answer.get("relatedHTTPCode") == 200 \
            and not several_found(answer):
        return None                                 # how Egeria answers "no element has this name": 200, no guid
    if isinstance(answer, dict) and answer.get("relatedHTTPCode") == 404:
        if several_found(answer):
            refuse(method, f"{method}: more than one element is named {qualified_name}; nothing was created or "
                           f"changed. Remove or rename the extra ones first.")
        return None
    refuse(method, f"{method}: the lookup of {qualified_name} did not answer with a GUID; nothing was created or "
                   f"changed.")


async def async_find_specification(client: Any, qualified_name: str) -> Optional[str]:
    """The GUID of the DataFolderLayoutSpecification with this qualifiedName, or None. Refuses when several
    elements have the name."""
    return await async_guid_by_qualified_name(client, qualified_name, "find_specification")


async def async_read_specification(client: Any, specification_guid: str) -> Optional[dict]:
    """A DataFolderLayoutSpecification as the graph pyegeria.layout.specification makes, read from Egeria.

    ``{"specification": {guid, qualifiedName, versionIdentifier, displayName, description, appliesTo,
    additionalProperties}, "segments", "rules", "tokens", "fields", "content", "extends"}``, the last six with the
    shapes of Translation's: a segment's key is its qualifiedName after the specification's and ``::``; a data
    field's after ``<type>::<profile id>::<version>::`` (else its whole qualifiedName); a rule's folder is ``.`` for
    the specification; a field carries ``regex`` and ``values`` from its data class. ``extends`` holds the bases'
    qualified names. A property Egeria did not return is left out. None when there is no such specification.

    Reads only (classification explorer); every list is in the order Egeria returned it.
    """
    spec = await async_retrieve(client, names.ELEMENT_BY_GUID, graph_query_depth=0, elementGUID=specification_guid)
    if spec is None:
        return None
    if not is_type(spec, names.DATA_FOLDER_LAYOUT_SPECIFICATION):
        refuse("read_specification", f"read_specification: {specification_guid} is a {element_type(spec) or 'element'}"
                                     f", not a {names.DATA_FOLDER_LAYOUT_SPECIFICATION}.")
    props = element_properties(spec)
    spec_qn = props.get(names.QUALIFIED_NAME) or ""
    profile_version = _key_after(spec_qn, names.SPECIFICATION_QN_PREFIX)
    out: dict = {"specification": {"guid": specification_guid,
                                   **{k: props[k] for k in (names.QUALIFIED_NAME, names.VERSION_IDENTIFIER,
                                                            names.DISPLAY_NAME, names.DESCRIPTION, names.APPLIES_TO,
                                                            names.ADDITIONAL_PROPERTIES) if props.get(k) is not None}},
                 "segments": [], "rules": [], "tokens": [], "fields": [], "content": [], "extends": []}
    segment_key: dict = {}
    for element in await async_related(client, specification_guid, names.PATH_GRAMMAR):
        if not is_type(element, names.PATH_SEGMENT_SPECIFICATION):
            continue
        p = element_properties(element)
        key = _key_after(p.get(names.QUALIFIED_NAME), spec_qn + "::") or element_guid(element)
        segment_key[element_guid(element)] = key
        out["segments"].append({"key": key, **{k: v for k, v in p.items() if k not in _ELEMENT_KEYS_LEFT_OUT}})
    fields: dict = {}

    async def field_key(element: dict) -> str:
        guid = element_guid(element)
        if guid not in fields:
            p = element_properties(element)
            prefix = f"{element_type(element) or names.DATA_FIELD}::{profile_version}::"
            entry = {"key": _key_after(p.get(names.QUALIFIED_NAME), prefix) or guid}
            if p.get(names.DISPLAY_NAME) is not None:
                entry[names.DISPLAY_NAME] = p[names.DISPLAY_NAME]
            if p.get(names.IS_NULLABLE) is not None:
                entry[names.IS_NULLABLE] = p[names.IS_NULLABLE]
            for data_class in await async_related(client, guid, names.DATA_VALUE_DEFINITION):
                c = element_properties(data_class)
                if c.get(names.DATA_PATTERNS):
                    entry["regex"] = c[names.DATA_PATTERNS][0] if len(c[names.DATA_PATTERNS]) == 1 \
                        else list(c[names.DATA_PATTERNS])
                if c.get(names.VALUE_LIST) is not None:
                    entry["values"] = list(c[names.VALUE_LIST])
            fields[guid] = entry
            out["fields"].append(entry)
        return fields[guid]["key"]

    folders = [(specification_guid, TOP_FOLDER_KEY)] + [(g, k) for g, k in segment_key.items() if k.endswith("/")]
    for folder_guid, folder in folders:
        for relationship, kind in _RULE_KIND.items():
            for element in await async_related(client, folder_guid, relationship):
                target = segment_key.get(element_guid(element), element_guid(element))
                out["rules"].append({"kind": kind, "folder": folder, "segment": target,
                                     **_link_properties(element)})
    for guid, key in segment_key.items():
        for element in await async_related(client, guid, names.PATH_SEGMENT_TOKEN):
            out["tokens"].append({"segment": key, "field": await field_key(element),
                                  **_link_properties(element)})
        for structure in await async_related(client, guid, names.PATH_SEGMENT_CONTENT):
            members = await async_related(client, element_guid(structure), names.MEMBER_DATA_FIELD)
            members.sort(key=lambda m: relationship_properties(m).get(names.POSITION, 0))
            entry = {"segment": key, **_link_properties(structure),
                     "fields": [await field_key(m) for m in members]}
            out["content"].append(entry)
    for base in await async_related(client, specification_guid, names.DATA_FOLDER_LAYOUT_EXTENSION):
        out["extends"].append(element_properties(base).get(names.QUALIFIED_NAME) or element_guid(base))
    return out


#: The folder key of the specification itself in a read rule (the top-level folder).
TOP_FOLDER_KEY = names.TOP_FOLDER
