# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Read what a folder survey wrote about a layout, for both layout models.

DataDiscovery.get_layout_conformance and get_path_violations return each annotation as Egeria returned it
(``{"guid", "typeName", "properties", "elementHeader"}``). These helpers read the parts that changed with the folder
layout specification model (0583):

  * the governing layout's qualified name is under ``layoutSpecification`` in the annotation's jsonProperties; surveys
    before 0583 wrote ``layoutStandard``, which is still read;
  * a violation is one of eight types (names.SPECIFICATION_VIOLATION_TYPES): the four before (MISSING_REQUIRED,
    UNEXPECTED_FILE, UNEXPECTED_DIRECTORY, TOO_MANY) and MISNAMED, MISSING_CONTENT_FIELD, INVALID_CONTENT_VALUE and
    UNREADABLE_CONTENT. It is read from ``violationType``, else from the annotationType of the four older types;
  * ``ruleId`` is the label of the folder rule that was broken (``<profile id>:<rule id>`` for a published profile).

Nothing here calls Egeria. A value that cannot be read is None, never a guess.
"""
from __future__ import annotations

import json
from collections import Counter
from typing import Any, Iterable, Mapping, Optional

from pyegeria.core import egeria_layout_names as names

JSON_PROPERTIES = "jsonProperties"
_VIOLATION_BY_ANNOTATION_TYPE = {a: v for v, a in names.ANNOTATION_TYPE_BY_VIOLATION_TYPE.items()}


def _properties(annotation: Mapping) -> Mapping:
    """The annotation's properties: from a DataDiscovery result, or the properties themselves."""
    inner = annotation.get("properties") if isinstance(annotation, Mapping) else None
    return inner if isinstance(inner, Mapping) else (annotation if isinstance(annotation, Mapping) else {})


def json_properties(annotation: Mapping) -> dict:
    """The annotation's jsonProperties as a dict (Egeria stores them as a JSON string); {} when absent or unreadable."""
    raw = _properties(annotation).get(JSON_PROPERTIES)
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str):
        try:
            value = json.loads(raw)
        except ValueError:
            return {}
        return value if isinstance(value, dict) else {}
    return {}


def _value(annotation: Mapping, key: str) -> Any:
    """A key from the annotation's properties, else from its jsonProperties."""
    found = _properties(annotation).get(key)
    return found if found is not None else json_properties(annotation).get(key)


def governing_layout(annotation: Mapping) -> Optional[str]:
    """The qualified name of the layout the survey checked against: ``layoutSpecification``, else (a survey before
    0583) ``layoutStandard``."""
    for key in (names.LAYOUT_SPECIFICATION_KEY, names.LAYOUT_STANDARD_KEY):
        found = _value(annotation, key)
        if isinstance(found, str) and found:
            return found
    return None


def layout_model(annotation: Mapping) -> Optional[str]:
    """``"specification"`` or ``"template"``, by which key the survey wrote; None when it wrote neither."""
    if _value(annotation, names.LAYOUT_SPECIFICATION_KEY):
        return "specification"
    if _value(annotation, names.LAYOUT_STANDARD_KEY):
        return "template"
    return None


def violation_type(annotation: Mapping) -> Optional[str]:
    """The violation's type: ``violationType`` as written, else the type of one of the four older annotationTypes.
    None for the single annotationType surveys wrote before the types were split ("Path Violation"), and when there is
    nothing to read. A type pyegeria does not know is returned as written."""
    written = _value(annotation, names.VIOLATION_TYPE)
    if isinstance(written, str) and written:
        return written
    return _VIOLATION_BY_ANNOTATION_TYPE.get(_value(annotation, names.ANNOTATION_TYPE))


def rule_label(annotation: Mapping) -> Optional[str]:
    """The label of the broken folder rule (``ruleId``)."""
    found = _value(annotation, names.RULE_ID)
    return found if isinstance(found, str) and found else None


def count_violations(annotations: Iterable[Mapping]) -> dict:
    """How many violations of each type, the eight known types first (each listed, zero or not), then any other
    type as written, then ``None`` for those whose type cannot be read."""
    counts = Counter(violation_type(a) for a in annotations)
    out = {t: counts.pop(t, 0) for t in names.SPECIFICATION_VIOLATION_TYPES}
    unread = counts.pop(None, 0)
    out.update(sorted(counts.items()))
    if unread:
        out[None] = unread
    return out


__all__ = ["JSON_PROPERTIES", "count_violations", "governing_layout", "json_properties", "layout_model",
           "rule_label", "violation_type"]
