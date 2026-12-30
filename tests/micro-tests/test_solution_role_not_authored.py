# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""
Create Solution Role doesn't offer Authors, Content Status or User Defined Content Status: Egeria's
SolutionActorRoleProperties is not an authored element and has none of them (Egeria 6d86090ac4).
"""
import importlib.util
from pathlib import Path

import pytest

from md_processing.md_processing_utils.md_processing_constants import get_command_spec, load_commands
from md_processing.md_processing_utils.properties_class_fields import PROPERTIES_CLASS_FIELDS

pytestmark = pytest.mark.unit
_spec = importlib.util.spec_from_file_location("dre_wire_harness", Path(__file__).parent / "dre_wire_harness.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)

AUTHORED = {"Authors": "authors", "Content Status": "contentStatus",
            "User Defined Content Status": "userDefinedContentStatus"}


def test_the_command_offers_only_what_the_class_has():
    load_commands()
    attributes = get_command_spec("Create Solution Role")["attribute_definitions"]
    for attribute, key in AUTHORED.items():
        assert key not in PROPERTIES_CLASS_FIELDS["SolutionActorRoleProperties"][1]
        assert attribute not in attributes
    assert {"Display Name", "Description", "Scope", "Role Domain Identifier", "Title"} <= set(attributes)


async def test_an_older_document_still_creates_the_role(monkeypatch):
    wire = await H.run_document(monkeypatch, """## Create Solution Role

### Display Name
Plant Operator

### Scope
Austin

### Authors
Erin Overview

### Content Status
DRAFT
""")
    assert wire.results[0]["status"] == "success"
    create = [w for w in wire.writes if w["body"]["class"] == "NewElementRequestBody"]
    assert len(create) == 1
    properties = create[0]["body"]["properties"]
    assert properties["class"] == "SolutionActorRoleProperties"
    assert properties["displayName"] == "Plant Operator" and properties["scope"] == "Austin"
    assert not set(AUTHORED.values()) & set(properties)
    warnings = " ".join(wire.results[0]["warnings"])
    assert "'Authors'" in warnings and "'Content Status'" in warnings   # said, not dropped in silence
