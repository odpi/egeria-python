# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Dr.Egeria's generic element body sends only the keys its properties class reads.

Strict Egeria (298e4ec1) rejects a body with a property its class doesn't declare, even a null one
(OPEN-METADATA-400-028). Up to 6.3.5, set_element_prop_body put supportLevel and serviceLevels into every element's
properties, which only DigitalSubscriptionProperties reads: a strict platform refused Create Glossary, Glossary Term,
Collection and Agreement (and every other command built on it).

Checked offline against the generated table (properties_class_fields, Egeria 35dd41699b). No live server.
"""
from __future__ import annotations

import asyncio
import importlib.util
import os

import pytest

from md_processing.md_processing_utils import common_md_utils as cmu
from md_processing.md_processing_utils.common_md_utils import (
    BUNDLE_PROPERTIES, set_actor_manager_prop_body, set_collection_manager_body,
    set_data_field_body, set_element_prop_body, set_gov_prop_body, set_product_body, set_solution_architect_body)
from md_processing.md_processing_utils.properties_class_fields import PROPERTIES_CLASS_FIELDS

ENTITY_CLASSES = sorted(c for c, (kind, _) in PROPERTIES_CLASS_FIELDS.items() if kind == "entity")
HELPERS = [set_collection_manager_body, set_actor_manager_prop_body, set_solution_architect_body, set_product_body,
           set_data_field_body, set_gov_prop_body]

#: The attributes the generic body reads, beyond the bundle (BUNDLE_PROPERTIES).
GENERIC = ["Display Name", "Extended Properties", "Support Level", "Service Levels"]


def _type(cls: str) -> str:
    return cls[: -len("Properties")]


def _reads(cls: str) -> set:
    return set(PROPERTIES_CLASS_FIELDS[cls][1])


def _attributes(given: bool) -> dict:
    attributes = {}
    for name in [*BUNDLE_PROPERTIES, *GENERIC]:
        value = None
        if given:
            value = ["an author"] if name == "Authors" else (
                {"k": "v"} if name in ("Additional Properties", "Extended Properties") else "given")
        attributes[name] = {"value": value}
    return attributes


def _unread(props: dict) -> list:
    cls = props["class"]
    return sorted(k for k in props if k != "class" and k not in _reads(cls))


# ------------------------------------------------------------------------------- 1. every class, every key read

@pytest.mark.parametrize("given", [False, True], ids=["empty", "given"])
@pytest.mark.parametrize("cls", ENTITY_CLASSES)
def test_generic_body_sends_only_keys_the_class_reads(cls, given):
    props = set_element_prop_body(_type(cls), "QN::strict", _attributes(given))
    assert props["class"] == cls
    assert _unread(props) == []


# ------------------------------------------------------------------------- 2. nothing the class reads is lost

@pytest.mark.parametrize("cls", ENTITY_CLASSES)
def test_every_readable_key_given_is_kept(cls):
    props = set_element_prop_body(_type(cls), "QN::strict", _attributes(True))
    proposed = {"displayName", "extendedProperties", "supportLevel", "serviceLevels", *BUNDLE_PROPERTIES.values()}
    wanted = proposed & _reads(cls)
    assert {k for k in wanted if props.get(k) in (None, "", [], {})} == set()


def test_a_digital_subscription_keeps_support_and_service_levels():
    props = set_element_prop_body("Digital Subscription", "QN::sub", _attributes(True))
    assert props["supportLevel"] == "given" and props["serviceLevels"] == "given"


# ------------------------------------------------------------------------------------- 3. the six helpers

@pytest.mark.parametrize("given", [False, True], ids=["empty", "given"])
@pytest.mark.parametrize("helper", HELPERS, ids=lambda h: h.__name__)
@pytest.mark.parametrize("cls", ENTITY_CLASSES)
def test_helper_bodies_send_only_keys_the_class_reads(helper, cls, given):
    props = helper(_type(cls), "QN::strict", _attributes(given))
    assert _unread(props) == []


# ------------------------------------------------------------------- 4. a given value that can't be sent is reported

def test_a_given_support_level_on_a_glossary_is_reported_not_sent():
    attributes = {"Display Name": {"value": "g"}, "Support Level": {"value": "Gold"}}
    props = set_element_prop_body("Glossary", "QN::g", attributes)
    assert "supportLevel" not in props and "serviceLevels" not in props
    notes = " ".join(attributes["Support Level"].get("not_applied") or [])
    assert "not applied: Support Level: GlossaryProperties has no supportLevel property" in notes


def test_an_empty_default_is_dropped_without_a_report():
    attributes = {"Display Name": {"value": "g"}}
    props = set_element_prop_body("Collection", "QN::c", attributes)
    assert "supportLevel" not in props and "serviceLevels" not in props
    assert set(attributes) == {"Display Name"}


def test_drop_unread_keys_leaves_a_class_outside_the_table_alone():
    props = {"class": "NotAnEgeriaClassProperties", "anything": 1}
    assert cmu.drop_unread_keys(dict(props), {}) == props


def test_drop_unread_keys_resolves_an_alias():
    props = {"class": "RetentionClassificationProperties", "retentionBasis": 1, "supportLevel": None}
    assert cmu.drop_unread_keys(props, {}) == {"class": "RetentionClassificationProperties", "retentionBasis": 1}


# -------------------------------------------------------------- 6. every type string a caller passes is in the table

#: The literal types the set_element_prop_body callers pass (the others pass a command's own object type).
CALLER_TYPES = ["Glossary", "GlossaryTerm", "Data Structure", "Data Grain", "Note", "ExternalReference", "RelatedMedia",
                "CitedDocument", "ExternalDataSource", "ExternalModelSource", "ExternalSourceCode",
                "ExternalStandard", "SavedQuery", "Embedded Process", "StatementOfApplicability", "SurveyReport",
                "Report", "Dashboard", "Solution Blueprint", "SolutionComponent", "InformationSupplyChain",
                "Decision", "Collection", "Agreement", "Digital Subscription", "Digital Product", "Project"]


@pytest.mark.parametrize("object_type", CALLER_TYPES)
def test_each_caller_type_resolves_to_a_table_class(object_type):
    props = set_element_prop_body(object_type, "QN::t", {})
    assert props["class"] in PROPERTIES_CLASS_FIELDS


# ------------------------------------------------- 5 and 7. through the real processors (extractor -> dispatcher)

_HERE = os.path.dirname(__file__)
_spec = importlib.util.spec_from_file_location("e64_dre_harness", os.path.join(_HERE, "e64_dre_harness.py"))
harness = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(harness)


class _CollectionsFake(harness.FakeEgeria):
    """FakeEgeria plus the collection and glossary clients (real wrappers, requests recorded)."""

    def __init__(self, monkeypatch, **kwargs):
        from pyegeria.omvs.collection_manager import CollectionManager
        from pyegeria.omvs.glossary_manager import GlossaryManager
        for cls in (CollectionManager, GlossaryManager):
            monkeypatch.setattr(cls, "check_connection", lambda self: "test")
        super().__init__(monkeypatch, **kwargs)
        self.collection_manager = self._wrap(CollectionManager(harness.SERVER, harness.PLATFORM, "user", "pwd"))
        self.glossary_manager = self._wrap(GlossaryManager(harness.SERVER, harness.PLATFORM, "user", "pwd"))

    def __getattr__(self, name):
        for client in ("glossary_manager", "collection_manager"):
            target = self.__dict__.get(client)
            if target is not None and hasattr(target, name):
                return getattr(target, name)
        raise AttributeError(name)


def _doc(*commands: str) -> str:
    return "\n\n".join(commands)


GLOSSARY = "## Create Glossary\n### Display Name\nStrict Glossary\n### Description\nd"
TERM = "## Create Glossary Term\n### Display Name\nStrict Term\n### Glossary Name\nStrict Glossary\n### Summary\ns"
COLLECTION = "## Create Collection\n### Display Name\nStrict Collection\n### Description\nd"
AGREEMENT = "## Create Agreement\n### Display Name\nStrict Agreement\n### Description\nd"
EMBEDDED = "## Create Embedded Process\n### Display Name\nStrict Embedded\n### Description\nd"


@pytest.mark.parametrize("text", [GLOSSARY, TERM, COLLECTION, AGREEMENT, EMBEDDED],
                         ids=["glossary", "term", "collection", "agreement", "embedded-process"])
def test_create_commands_send_only_keys_the_class_reads(monkeypatch, text):
    names = {"Glossary::Strict Glossary": harness.NEW_GUID, "Strict Glossary": harness.NEW_GUID}
    fake = _CollectionsFake(monkeypatch, names=names)
    asyncio.run(harness.run_doc(fake, text))
    sent = [c["body"]["properties"] for c in fake.calls
            if isinstance(c.get("body"), dict) and isinstance(c["body"].get("properties"), dict)
            and c["body"]["properties"].get("class") in PROPERTIES_CLASS_FIELDS]
    assert sent, f"no properties body was sent: {[c['path'] for c in fake.calls]}"
    assert [(p["class"], _unread(p)) for p in sent if _unread(p)] == []
