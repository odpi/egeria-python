# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""
Link Nested Design Patterns puts the parent at end 1 (Egeria's design-patterns/{parent}/nested-design-patterns/{nested}).
The spec's attribute order decides the ends; it was the wrong way round, so parent and nested were swapped.
"""
import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
_spec = importlib.util.spec_from_file_location("dre_wire_harness", Path(__file__).parent / "dre_wire_harness.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)

PARENT, NESTED = "DesignPattern::Parent", "DesignPattern::Nested"
ENDS = [f"### Parent Design Pattern\n{PARENT}\n", f"### Nested Design Pattern\n{NESTED}\n"]


@pytest.mark.parametrize("ends", [ENDS, ENDS[::-1]], ids=["parent written first", "nested written first"])
@pytest.mark.parametrize("verb, action", [("Link", "attach"), ("Detach", "detach")])
async def test_parent_is_end_one(monkeypatch, verb, action, ends):
    wire = await H.run_document(monkeypatch, f"## {verb} Nested Design Patterns\n\n" + "\n".join(ends),
                                names=(PARENT, NESTED))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    assert wire.paths() == [f"solution-architect/design-patterns/{H.guid_of(PARENT)}"
                            f"/nested-design-patterns/{H.guid_of(NESTED)}/{action}"]
