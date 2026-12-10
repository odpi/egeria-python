# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Anchor Scope Name, the anchor-scope attribute every upsert command has, reaches anchorScopeGUIDs on a create.

It is a single reference (Reference Name), resolved to a "guid"; set_create_body used to read only Anchor Scope ID,
so a value written in Anchor Scope Name was resolved and then dropped. No live server.
"""
import importlib.util
import pathlib

import pytest

from md_processing.md_processing_utils.common_md_utils import anchor_scope_guids, set_create_body

SCOPE, OTHER = "5c0be000-0000-4000-8000-000000000001", "5c0be000-0000-4000-8000-000000000002"


def _ref(guid):
    return {"value": "Collection::scope", "guid": guid, "valid": True, "exists": True}


@pytest.mark.parametrize("attributes, expected", [
    ({}, None),
    ({"Anchor Scope Name": _ref(SCOPE)}, [SCOPE]),
    ({"Anchor Scope ID": _ref(SCOPE)}, [SCOPE]),
    ({"Anchor Scope ID": _ref(SCOPE), "Anchor Scope Name": _ref(SCOPE)}, [SCOPE]),           # the same scope once
    ({"Anchor Scope ID": _ref(SCOPE), "Anchor Scope Name": _ref(OTHER)}, [SCOPE, OTHER]),
    ({"Anchor Scope Name": {"value": "unresolved", "guid": None}}, None),
])
def test_anchor_scope_guids(attributes, expected):
    assert anchor_scope_guids(attributes) == expected
    assert set_create_body("Location", attributes)["anchorScopeGUIDs"] == expected


_spec = importlib.util.spec_from_file_location(
    "test_dr_egeria_location_arena", pathlib.Path(__file__).with_name("test_dr_egeria_location_arena.py"))
loc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(loc)


@pytest.fixture(autouse=True)
def _fresh_element_cache():
    from md_processing.md_processing_utils.common_md_utils import clear_element_dictionary
    clear_element_dictionary()
    yield
    clear_element_dictionary()


@pytest.mark.asyncio
async def test_create_location_sends_its_anchor_scope_name(monkeypatch):
    fake = loc._fake(monkeypatch)
    [result] = await loc.h.run_doc(fake, loc._doc("Create Location", Display_Name="Room 102",
                                                  Qualified_Name="Location::room-102",
                                                  Anchor_Scope_Name="Location::building-1"))
    assert result["status"] == "success", result
    [create] = [c for c in fake.writes("location-arena/locations") if c["path"].endswith("/locations")]
    assert create["body"]["anchorScopeGUIDs"] == [loc.BUILDING]
