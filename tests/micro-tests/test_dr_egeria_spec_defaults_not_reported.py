# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""A spec default the class can't take is dropped silently; a value the document wrote is still reported.

On a create, the v2 parser fills a missing attribute from its spec default_value and marks it `is_default`
(md_processing/v2/parsing.py). The "not applied" reporters used to treat that default as a given value, so a
Create Reference Data Value with no "Is Default Member" reported "not applied: Is Default Member: …". What is sent
doesn't change; only the report does. Offline: no live server.
"""
from __future__ import annotations

import asyncio

import pytest

from md_processing.md_processing_utils import common_md_utils as cmu
from md_processing.md_processing_utils.md_processing_constants import get_command_spec, load_commands
from md_processing.md_processing_utils.typed_properties import not_applied_notes
from md_processing.v2 import egeria_6_4
from md_processing.v2.extraction import UniversalExtractor
from md_processing.v2.parsing import AttributeFirstParser


class _NoValidValues:
    def __init__(self):
        self.valid_metadata = self

    async def _async_validate_metadata_value(self, prop_name, type_name, value):
        return None

    async def _async_validate_metadata_map_value(self, prop_name, type_name, map_name, value):
        return None

    async def _async_get_valid_metadata_values(self, prop_name, type_name=None):
        return []


def _parse(command: str, attrs: dict) -> dict:
    if not get_command_spec(command):
        load_commands()
    body = "\n\n".join(f"### {k}\n{v}" for k, v in attrs.items())
    cmd = UniversalExtractor(f"## {command}\n\n{body}\n").extract_commands()[0]
    return asyncio.run(AttributeFirstParser(cmd, client=_NoValidValues(), directive="validate").parse())["attributes"]


# ------------------------------------------------------------------------ how the parser marks a default

def test_the_parser_marks_only_a_filled_default():
    filled = _parse("Create Reference Data Value", {"Display Name": "v"})["Is Default Member"]
    written = _parse("Create Reference Data Value", {"Display Name": "v", "Is Default Member": "false"})[
        "Is Default Member"]
    assert filled.get("is_default") is True
    assert not written.get("is_default")
    assert filled["value"] == written["value"]  # same value: only the mark tells them apart


# ---------------------------------------------- the real parser feeding the real reporter (W-SBX-3 B3)

def test_a_filled_default_is_not_reported():
    attributes = _parse("Create Reference Data Value", {"Display Name": "v"})
    cmu.complete_bundle_properties({"class": "ReferenceDataValueProperties"}, attributes)
    assert not [n for n in not_applied_notes(attributes) if "Is Default Member" in n]


def test_an_explicitly_written_default_value_is_still_reported():
    attributes = _parse("Create Reference Data Value", {"Display Name": "v", "Is Default Member": "false"})
    cmu.complete_bundle_properties({"class": "ReferenceDataValueProperties"}, attributes)
    assert ("not applied: Is Default Member: ReferenceDataValueProperties has no isDefaultMember property"
            in not_applied_notes(attributes))


# ------------------------------------------------------------------- each report site, default vs given

def _entry(value, default):
    entry = {"value": value}
    if default:
        entry["is_default"] = True
    return entry


def _site_bundle(default):  # complete_bundle_properties: BUNDLE_PROPERTIES
    attributes = {"Authors": _entry(["a"], default)}
    props = cmu.complete_bundle_properties({"class": "SolutionActorRoleProperties", "authors": ["a"]}, attributes)
    return props, attributes, "authors"


def _site_one_off(default):  # complete_bundle_properties: ONE_OFF_REPORTED
    attributes = {"Is Default Member": _entry(True, default)}
    props = cmu.complete_bundle_properties({"class": "ReferenceDataValueProperties"}, attributes)
    return props, attributes, "isDefaultMember"


def _site_optional(default):  # complete_bundle_properties: BUNDLE_OPTIONAL
    attributes = {"Usage": _entry("u", default)}
    props = cmu.complete_bundle_properties({"class": "SchemaAttributeProperties", "usage": "u"}, attributes)
    return props, attributes, "usage"


def _site_drop_unread(default):  # drop_unread_keys
    attributes = {"Support Level": _entry("Gold", default)}
    props = cmu.drop_unread_keys({"class": "GlossaryProperties", "supportLevel": "Gold"}, attributes)
    return props, attributes, "supportLevel"


def _site_read_keys_only(default):  # egeria_6_4.read_keys_only
    attributes = {"Support Level": _entry("Gold", default)}
    props = egeria_6_4.read_keys_only({"class": "DecisionProperties", "supportLevel": "Gold"}, attributes,
                                      {"supportLevel": "Support Level"})
    return props, attributes, "supportLevel"


SITES = [_site_bundle, _site_one_off, _site_optional, _site_drop_unread, _site_read_keys_only]


@pytest.mark.parametrize("site", SITES, ids=[s.__name__[6:] for s in SITES])
def test_a_spec_default_is_dropped_silently(site):
    props, attributes, key = site(default=True)
    assert key not in props
    assert not_applied_notes(attributes) == []


@pytest.mark.parametrize("site", SITES, ids=[s.__name__[6:] for s in SITES])
def test_a_given_value_is_still_reported(site):
    """Also the behaviour for a caller that builds `attributes` itself: no `is_default` key means given."""
    props, attributes, key = site(default=False)
    assert key not in props
    notes = not_applied_notes(attributes)
    assert len(notes) == 1 and notes[0].startswith("not applied: ") and f"has no {key} property" in notes[0]
