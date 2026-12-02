# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Schema Maker doesn't report its spec defaults as "not applied" (the follow-up to the spec-defaults fix).

Create Schema Attribute / Display Data Field / Display Data Container fill Min and Max Cardinality from their spec
default (-1), and Create Schema Type fills Is Deprecated (false). With no Parent ID, or with a class that has no
isDeprecated, those defaults were reported as "not applied" though the document never gave them. A value the
document writes, even one equal to the default, is still reported. Run through the real extractor, parser and
dispatcher with a recording fake (e64_dre_harness); no live server.
"""
from __future__ import annotations

import asyncio
import importlib.util
import os

import pytest

_spec = importlib.util.spec_from_file_location("e64_dre_harness",
                                               os.path.join(os.path.dirname(__file__), "e64_dre_harness.py"))
harness = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(harness)


def _warnings(monkeypatch, text: str) -> list:
    [result] = asyncio.run(harness.run_doc(harness.FakeEgeria(monkeypatch), text))
    assert result["status"] == "success", result
    return [w for w in result.get("warnings") or [] if "not applied" in w]


# ---------------------------------------- the link properties (schema_maker._schema_link_properties)

@pytest.mark.parametrize("command", ["Create Schema Attribute", "Create Display Data Field",
                                     "Create Display Data Container"])
def test_default_cardinalities_are_not_reported(monkeypatch, command):
    notes = _warnings(monkeypatch, f"## {command}\n### Display Name\nSD {command}\n")
    assert [n for n in notes if "Cardinality" in n] == []


def test_a_written_cardinality_equal_to_the_default_is_still_reported(monkeypatch):
    notes = _warnings(monkeypatch, "## Create Schema Attribute\n### Display Name\nSD written\n"
                                   "### Min Cardinality\n-1\n")
    assert [n for n in notes if n.startswith("not applied: Min Cardinality: belongs on the link to the parent")]
    assert not [n for n in notes if "Max Cardinality" in n]  # not written: its default stays quiet


# ----------------------------------------------------------- Is Deprecated (Create Schema Type)

def test_default_is_deprecated_is_not_reported(monkeypatch):
    notes = _warnings(monkeypatch, "## Create Schema Type\n### Display Name\nSD type\n")
    assert [n for n in notes if "Is Deprecated" in n] == []


def test_a_written_is_deprecated_equal_to_the_default_is_still_reported(monkeypatch):
    notes = _warnings(monkeypatch, "## Create Schema Type\n### Display Name\nSD type written\n"
                                   "### Is Deprecated\nfalse\n")
    assert "not applied: Is Deprecated: SchemaTypeProperties has no isDeprecated property" in notes
