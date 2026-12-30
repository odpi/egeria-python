# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""
Attributes a command offers but won't use, known before anything is sent, so validate and process both say so.

- Never used by that command: md_processing/data/attributes_not_applied.json, written by
  scripts/gen_attributes_not_applied.py (see there for how it is measured).
- Used only with another attribute: the rules in `_CONDITIONAL` below.

What depends on the value itself (a dictionary key the type doesn't have, say) is still found only when the request is
built. Every note is a warning; none fails a command.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from md_processing.md_processing_utils.typed_properties import record_not_applied

_FILE = Path(__file__).resolve().parent.parent / "data" / "attributes_not_applied.json"
_REMOVAL_VERBS = {"detach", "unlink", "declassify", "delete", "clear", "remove"}

#: Stored on the link to a data structure or parent field, not on the data field.
DATA_FIELD_LINK_ATTRIBUTES = ("Position", "Minimum Cardinality", "Maximum Cardinality", "Coverage Category")
_DATA_FIELD_LINKS = ("In Data Structure", "In Data Field")


def removes(command: str) -> bool:
    """True for a command that takes something away: it has nothing to store."""
    return (command.split() or [""])[0].lower() in _REMOVAL_VERBS


@lru_cache(maxsize=1)
def table() -> dict:
    """{command: {attribute: reason}}; the reason is "" where there is nothing more to say than "not used"."""
    out: dict = {}
    for attribute, reasons in json.loads(_FILE.read_text(encoding="utf-8")).items():
        for reason, commands in reasons.items():
            for command in commands:
                out.setdefault(command, {})[attribute] = reason
    return out


def _value(attributes: dict, name: str):
    return (attributes.get(name) or {}).get("value")


def _blank(value) -> bool:
    return value in (None, "", [], {}) or (isinstance(value, str) and not value.strip())


def _asked_for(attributes: dict, name: str, default) -> bool:
    """The document gives a value: not blank, not filled in from the spec, and not a yes or no that changes nothing."""
    value = _value(attributes, name)
    if _blank(value) or (attributes.get(name) or {}).get("is_default"):
        return False
    text = str(value).strip().lower()
    return text not in ("true", "false") or text != (str(default).strip().lower() or "false")


def _data_field_links(attributes: dict) -> tuple:
    if all(_blank(_value(attributes, link)) for link in _DATA_FIELD_LINKS):
        return DATA_FIELD_LINK_ATTRIBUTES, "belongs on the link to a data structure; name one in In Data Structure"
    return (), ""


def _parent_relationship(attributes: dict) -> tuple:
    if _blank(_value(attributes, "Parent ID")):
        return (("Parent Relationship Attributes", "Parent Relationship Properties"),
                "there is no Parent ID to attach them to")
    return (), ""


def _default_member(attributes: dict) -> tuple:
    """Default Member is stored on the link to the member it names, so it must be one of those the document lists."""
    listed: list = []
    for name in ("Members", "Values"):
        value = _value(attributes, name) or []
        listed += [value] if isinstance(value, str) else list(value)
    rows = _value(attributes, "Value Table") or []
    for row in rows if isinstance(rows, list) else []:
        columns = {str(k).strip().lower(): v for k, v in row.items()} if isinstance(row, dict) else {}
        listed.append(columns.get("value") or columns.get("preferred value"))
    if _value(attributes, "Default Member") in listed:
        return (), ""
    return ("Default Member",), "it must be one of the Members, Values or Value Table values given"


#: (command or None for every command, only when validating, rule); a rule returns (attributes, reason).
#: Processing says why parent attributes can't be sent when it builds the request, so there that rule would say it twice.
_CONDITIONAL = (("Create Data Field", False, _data_field_links), ("Update Data Field", False, _data_field_links),
                ("Create Reference Data Set", False, _default_member),
                ("Update Reference Data Set", False, _default_member), (None, True, _parent_relationship))


def note_attributes_not_applied(command: str | None, spec: dict | None, attributes: dict, validating: bool,
                                rerun: bool = False) -> None:
    """Record a "not applied" note on each attribute given that `command` (its name in the specs) won't use.

    `rerun`: the document says Create, and the element is there already, so `command` is the Update. What only the
    Create uses (Anchor ID, say) was stored the first time, so only what neither uses is noted."""
    if not command or removes(command):
        return
    defaults = {a.get("name"): a.get("default_value") for a in (spec or {}).get("Attributes") or []}

    def note(name: str, reason: str) -> None:
        if name in attributes and _asked_for(attributes, name, defaults.get(name)):
            record_not_applied(attributes, name, [f"not applied: {name}: {reason}"])

    unused = table().get(command, {})
    if rerun:
        updated, command = unused, command.replace("Update ", "Create ", 1)
        unused = {n: reason for n, reason in table().get(command, {}).items() if n in updated}
    for name, reason in unused.items():
        note(name, reason or f"{command} doesn't use it")
    for only, validate_only, rule in _CONDITIONAL:
        if only in (None, command) and (validating or not validate_only):
            names, reason = rule(attributes)
            for name in names:
                note(name, reason)
