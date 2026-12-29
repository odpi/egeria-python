# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Egeria 298e4ec1 makes every key a Properties class doesn't declare a 400 (OPEN-METADATA-400-028):
`strictPropertyValidation` defaults to true. Before that, such keys were silently dropped.

These tests check that the request bodies pyegeria and Dr.Egeria build only carry keys their
`properties.class` reads, according to md_processing/md_processing_utils/properties_class_fields.py
(generated from Egeria 35dd41699b). No server is needed.
"""
import importlib.util
import os
import sys
from typing import Any, cast

import pytest

from md_processing.md_processing_utils.properties_class_fields import PROPERTIES_CLASS_FIELDS

_ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
_AUDIT = os.path.join(_ROOT, "scripts", "audit_properties_class_bodies.py")
_GEN = os.path.join(_ROOT, "scripts", "gen_properties_class_fields.py")


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses look the module up by name
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def audit():
    return _load(_AUDIT, "audit_properties_class_bodies")


def _keys(cls: str) -> set[str]:
    return set(PROPERTIES_CLASS_FIELDS[cls][1])


def _assert_reads_all(props: dict):
    unread = {k for k in props if k != "class"} - _keys(props["class"])
    assert not unread, f"{props['class']} doesn't read {sorted(unread)}"


# ------------------------------------------------------------------ the table (T1, T2)

def test_the_table_lists_no_unrecognized_properties_key():
    """298e4ec1's setUnrecognizedProperties is a public setter but not a metadata property."""
    assert not [c for c, (_, keys) in PROPERTIES_CLASS_FIELDS.items() if "unrecognizedProperties" in keys]


def test_the_generator_skips_set_unrecognized_properties():
    gen = _load(_GEN, "_gen_properties_class_fields_strict")
    info = gen.parse("""
        package org.example;
        public class EntityProperties {
            public void setEffectiveFrom(Date effectiveFrom) { this.effectiveFrom = effectiveFrom; }
            public void setUnrecognizedProperties(Map<String, Object> unrecognizedProperties) { }
            @JsonAnySetter
            public void setUnrecognizedProperty(String propertyName, Object propertyValue) { }
        }
    """)
    assert info["keys"] == ["effectiveFrom"]


@pytest.mark.parametrize("cls, removed", [
    ("SchemaTypeProperties", {"formula", "formulaType"}),
    ("PrimitiveSchemaTypeProperties", {"formula", "formulaType"}),
    ("EnumSchemaTypeProperties", {"formula", "formulaType", "validValueSetGUID"}),
    ("SemanticAssignmentProperties", {"createdBy"}),
])
def test_the_table_drops_the_fields_298e4ec1_removed(cls, removed):
    assert not removed & _keys(cls)


def test_calculated_value_still_reads_formula():
    """Dr.Egeria's Add Calculated Value sends formula/formulaType; that classification still has them."""
    assert {"formula", "formulaType"} <= _keys("CalculatedValueProperties")


# ------------------------------------------------------------------ Dr.Egeria agreement links (D1, D2)

class _AgreementClient:
    def __init__(self):
        self.item_bodies, self.actor_bodies = [], []

    async def _async_link_agreement_item(self, agreement_guid, item_guid, body):
        self.item_bodies.append(body)
        return "item-rel-guid"

    async def _async_link_agreement_actor(self, agreement_guid, actor_guid, body):
        self.actor_bodies.append(body)
        return "actor-rel-guid"

    async def _async_find_relationships_between_elements(self, body):
        return "No elements returned"


def _link_processor(client, object_type, attributes):
    from md_processing.v2.collection_manager_processor import CollectionLinkProcessor
    from md_processing.v2.extraction import DrECommand
    command = DrECommand(verb="Link", object_type=object_type, attributes={}, raw_block=f"# Link {object_type}")
    p = CollectionLinkProcessor(client=cast(Any, client), command=command, context={})
    p.canonical_object_type = object_type
    p.parsed_output = {"qualified_name": f"{object_type}::test::1", "attributes": attributes}
    return p


_AGREEMENT_TERMS = {
    "Agreement Start Date": {"value": "2026-01-01"},
    "Agreement End Date": {"value": "2026-12-31"},
    "Restrictions": {"value": {"r": "1"}},
    "Obligations": {"value": {"o": "1"}},
    "Entitlements": {"value": {"e": "1"}},
    "Usage Measurements": {"value": {"u": "1"}},
}


@pytest.mark.asyncio
async def test_link_agreement_actor_sends_only_agreement_actor_properties():
    client = _AgreementClient()
    p = _link_processor(client, "Agreement Actor", {
        "Agreement Name": {"guid": "agreement-guid"},
        "Actors": {"guid": "actor-guid"},
        "Agreement Party Name": {"value": "Data Steward"},
        **_AGREEMENT_TERMS,
    })
    await p.apply_changes()
    props = client.actor_bodies[0]["properties"]
    _assert_reads_all(props)
    assert props["agreementPartyName"] == "Data Steward"


@pytest.mark.asyncio
async def test_link_agreement_item_sends_no_item_type_name():
    client = _AgreementClient()
    p = _link_processor(client, "Agreement Item", {
        "Agreement Name": {"guid": "agreement-guid"},
        "Item Name": {"guid": "item-guid"},
        "Agreement Item Id": {"value": "item-1"},
        "Agreement Item Type": {"value": "Service"},
        **_AGREEMENT_TERMS,
    })
    await p.apply_changes()
    props = client.item_bodies[0]["properties"]
    _assert_reads_all(props)
    assert props["agreementItemId"] == "item-1" and props["entitlements"] == {"e": "1"}


# ------------------------------------------------------------------ Dr.Egeria schema links (D3)

class _SchemaClient:
    def __init__(self):
        self.calls = []
        outer = self

        class _SchemaMaker:
            def __getattr__(self, name):
                async def link(end1, end2, body):
                    outer.calls.append((name, body))
                return link

        self.schema_maker = _SchemaMaker()


def _schema_link_processor(client, om_type, attributes):
    from md_processing.v2.extraction import DrECommand
    from md_processing.v2.schema_maker import SchemaLinkProcessor
    command = DrECommand(verb="Link", object_type=om_type, attributes={}, raw_block=f"# Link {om_type}")
    p = SchemaLinkProcessor(client=cast(Any, client), command=command, context={})
    p.get_command_spec = lambda: {"OM_TYPE": om_type}
    p.parsed_output = {"qualified_name": f"{om_type}::test::1", "attributes": attributes}
    return p


@pytest.mark.asyncio
async def test_schema_link_properties_carry_the_relationship_class():
    """ForeignKeyProperties reads description but not label: a class is sent, the label is reported."""
    client = _SchemaClient()
    attributes = {"Link Label": {"value": "fk"}, "Link Description": {"value": "orders to customers"}}
    from md_processing.v2.schema_maker import _LINK_SPECS
    _, _, attr1, attr2 = _LINK_SPECS["ForeignKey"]
    attributes[attr1], attributes[attr2] = {"guid": "g1"}, {"guid": "g2"}
    await _schema_link_processor(client, "ForeignKey", attributes).apply_changes()
    body = client.calls[0][1]
    assert body["class"] == "NewRelationshipRequestBody"
    assert body["properties"] == {"class": "ForeignKeyProperties", "description": "orders to customers"}
    assert any("label" in n for n in attributes["Link Label"].get("not_applied", []))
    assert not attributes["Link Description"].get("not_applied")  # description was sent, so no note there


@pytest.mark.asyncio
async def test_schema_link_with_nothing_the_relationship_reads_sends_no_body():
    client = _SchemaClient()
    from md_processing.v2.schema_maker import _LINK_SPECS
    _, _, attr1, attr2 = _LINK_SPECS["Schema"]
    attributes = {attr1: {"guid": "g1"}, attr2: {"guid": "g2"}, "Link Label": {"value": "x"}}
    await _schema_link_processor(client, "Schema", attributes).apply_changes()
    assert client.calls[0][1] is None


# ------------------------------------------------------------------ informal tags (P1)

@pytest.mark.asyncio
async def test_create_informal_tag_sends_display_name_not_name():
    from pyegeria.core._server_client import ServerClient
    sent = []
    client = ServerClient.__new__(ServerClient)
    client.command_root = "https://egeria.example/servers/view/api/open-metadata/"
    client.make_feedback_qn = lambda *a: "InformalTag::t"

    async def capture(url, classes, body):
        sent.append(body)
        return "tag-guid"

    client._async_create_element_body_request = capture
    await ServerClient._async_create_informal_tag(client, display_name="pii", description="personal data")
    props = sent[0]["properties"]
    _assert_reads_all(props)
    assert props["displayName"] == "pii"


# ------------------------------------------------------------------ static checks per file (P2-P4, D4) and the guard

@pytest.mark.parametrize("path", [
    "pyegeria/omvs/glossary_manager.py",      # P2: CSV term import
    "commands/cat/glossary_actions.py",       # P3: create/update term CLI
    "commands/cat/collection_actions.py",     # P4: update collection CLI
    "pyegeria/view/md_processing_utils.py",   # D4: v1 term upsert
])
def test_file_builds_no_body_with_unread_keys(audit, path):
    with open(os.path.join(_ROOT, path), encoding="utf-8") as f:
        result = audit.audit_source(f.read(), path, "egeria-python", audit.Hierarchy(None))
    assert [(f.line, f.cls, f.keys) for f in result.findings if f.kind == audit.UNREAD_KEYS] == []


@pytest.mark.parametrize("tree", ["pyegeria", "md_processing", "commands"])
def test_no_built_body_sends_a_key_its_class_does_not_read(audit, tree):
    """Under strict property validation each of these is a 400. my_egeria/ and examples/ are not covered yet."""
    result = audit.audit_repo(os.path.join(_ROOT, tree))
    bad = [f"{f.kind} {f.path}:{f.line} {f.cls} {f.keys}" for f in result.findings
           if f.kind in (audit.UNREAD_KEYS, audit.NO_CLASS)]
    assert bad == []
