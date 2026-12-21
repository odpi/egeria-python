# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""
Dr.Egeria commands for folder layout specifications (model 0583): Publish Layout Specification and View Layout
Specification (md_processing/v2/layout_specifications.py), and the template commands' refusal on a platform with
0583, which names the new command.

Each document goes through the real extractor, dispatcher and processor. The specification requests go to the fake
Egeria in fake_layout_egeria.py (elements and relationships kept); the template commands' requests are captured by
e64_dre_harness.py. GUIDs are made up. No live server.
"""
import importlib.util
import pathlib

import pytest

from pyegeria.core import egeria_layout_gate as gate
from pyegeria.core import egeria_layout_names as names
from pyegeria.layout.specification import specification_qualified_name


def _module(name):
    spec = importlib.util.spec_from_file_location(name, pathlib.Path(__file__).with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


h = _module("e64_dre_harness")
fake = _module("fake_layout_egeria")

PROFILE = "fea-sweep"
VERSION = "0.1.0"
SPEC_QN = specification_qualified_name(PROFILE, VERSION)
PUBLISH = f"## Publish Layout Specification\n### Layout Profile\n{PROFILE}\n"


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    from md_processing.md_processing_utils.common_md_utils import clear_element_dictionary
    monkeypatch.delenv("EGERIA_LOCAL_QUALIFIER", raising=False)
    gate.clear_cache()
    clear_element_dictionary()
    yield
    gate.clear_cache()
    clear_element_dictionary()


def _has_0583():
    gate.set_status(fake.PLATFORM, fake.VIEW, True, type_name=names.DATA_FOLDER_LAYOUT_SPECIFICATION)


@pytest.fixture
def egeria(monkeypatch):
    """The Dr.Egeria client, whose data_designer subclient talks to the specification fake."""
    store = fake.FakeEgeria()
    client = h.FakeEgeria(monkeypatch)
    client.data_designer = fake.FakeClient(store)
    client.store = store
    return client


def _rule(store, qn="LayoutStandardRule::fea"):
    return store.add("LayoutStandardRule", {names.QUALIFIED_NAME: qn})


async def test_publish_writes_the_specification_and_says_what_it_did(egeria):
    _has_0583()
    [result] = await h.run_doc(egeria, PUBLISH)
    assert result["status"] == "success", result
    store = egeria.store
    [spec] = store.of_type(names.DATA_FOLDER_LAYOUT_SPECIFICATION)
    assert store.elements[spec]["properties"][names.QUALIFIED_NAME] == SPEC_QN
    assert store.elements[spec]["properties"][names.VERSION_IDENTIFIER] == VERSION
    assert store.of_type(names.PATH_SEGMENT_SPECIFICATION)
    out = result["output"] if "output" in result else str(result)
    assert SPEC_QN in out and f"**Version**: {VERSION}" in out
    assert "created" in out and "What Egeria does not check" in out
    assert "not bound to a rule" in out


async def test_a_second_publish_writes_nothing_and_says_so(egeria):
    _has_0583()
    [first] = await h.run_doc(egeria, PUBLISH)
    assert first["status"] == "success", first
    before = len(egeria.store.writes())
    [second] = await h.run_doc(egeria, PUBLISH)
    assert second["status"] == "success", second
    assert len(egeria.store.writes()) == before, egeria.store.writes()[before:]
    assert "Nothing was written" in str(second)
    assert "0 created, 0 updated" in str(second)


async def test_a_given_rule_gets_exactly_one_layout_definition(egeria):
    _has_0583()
    rule = _rule(egeria.store)
    doc = PUBLISH + "### Layout Standard Rule\nLayoutStandardRule::fea\n"
    for _ in range(2):
        [result] = await h.run_doc(egeria, doc)
        assert result["status"] == "success", result
    [spec] = egeria.store.of_type(names.DATA_FOLDER_LAYOUT_SPECIFICATION)
    links = egeria.store.links(names.DATA_FOLDER_LAYOUT_DEFINITION)
    assert [link[:3] for link in links] == [[names.DATA_FOLDER_LAYOUT_DEFINITION, rule, spec]]


async def test_a_rule_that_is_another_type_is_refused_before_anything_is_written(egeria):
    _has_0583()
    egeria.store.add(names.DATA_FIELD, {names.QUALIFIED_NAME: "Not::a::rule"})
    before = len(egeria.store.writes())
    [result] = await h.run_doc(egeria, PUBLISH + "### Layout Standard Rule\nNot::a::rule\n")
    assert result["status"] == "failure", result
    assert "not a LayoutStandardRule" in str(result)
    assert len(egeria.store.writes()) == before


async def test_an_unknown_profile_is_refused_in_words(egeria):
    _has_0583()
    [result] = await h.run_doc(egeria, "## Publish Layout Specification\n### Layout Profile\nno-such-profile\n")
    assert result["status"] == "failure", result
    assert "could not be loaded" in str(result)
    assert not egeria.store.writes()


async def test_publish_on_a_platform_without_0583_sends_nothing(egeria):
    gate.set_status(fake.PLATFORM, fake.VIEW, False, type_name=names.DATA_FOLDER_LAYOUT_SPECIFICATION)
    [result] = await h.run_doc(egeria, PUBLISH)
    assert result["status"] == "failure", result
    assert "folder layout specification types" in str(result)
    assert not egeria.store.writes()


@pytest.mark.parametrize("how", ["qualified name", "profile and version", "profile only"])
async def test_view_reads_the_published_specification_back(egeria, how):
    _has_0583()
    _rule(egeria.store)
    [published] = await h.run_doc(egeria, PUBLISH + "### Layout Standard Rule\nLayoutStandardRule::fea\n")
    assert published["status"] == "success", published
    before = len(egeria.store.writes())
    doc = {"qualified name": f"### Layout Specification\n{SPEC_QN}\n",
           "profile and version": f"### Layout Profile\n{PROFILE}\n### Profile Version\n{VERSION}\n",
           "profile only": f"### Layout Profile\n{PROFILE}\n"}[how]
    [result] = await h.run_doc(egeria, "## View Layout Specification\n" + doc)
    assert result["status"] == "success", result
    out = str(result)
    assert f"Layout Specification {SPEC_QN}" in out
    assert names.VERSION_IDENTIFIER in out and VERSION in out
    assert "## Path segments" in out and "## Folder rules" in out and "## Name tokens" in out
    assert "LayoutStandardRule::fea" in out
    assert len(egeria.store.writes()) == before, "View is read only"


async def test_view_of_an_unpublished_specification_says_so(egeria):
    _has_0583()
    [result] = await h.run_doc(egeria, "## View Layout Specification\n### Layout Specification\n"
                                       "DataFolderLayoutSpecification::nothing::9\n")
    assert result["status"] == "success", result
    assert "No folder layout specification is published under that name" in str(result)


# --- the template commands ---------------------------------------------------------------------------------------

SCHEMA_TYPE = "DirectorySchemaType-5b2e1d3c-0000-4000-8000-000000000001"

TEMPLATE_DOCS = {
    "Create Directory Schema Type": "## Create Directory Schema Type\n### Display Name\nRuns\n"
                                    "### Layout Template\nreport.pdf\n",
    "Create Path Segment": "## Create Path Segment\n### Display Name\nreport\n### Parent\nRuns\n### Position\n1\n"
                           "### Segment Type\nfile\n### Name Pattern\nreport.pdf\n",
}


def _template_writes(client):
    return [c for c in client.calls if c["method"] == "POST" and "schema-maker" in c["path"]
            and not c["path"].endswith("/retrieve") and "by-relationship" not in c["path"]
            and (c.get("body") or {}).get("class") != "GetRequestBody"]


@pytest.mark.parametrize("command", list(TEMPLATE_DOCS))
async def test_a_template_command_on_0583_is_refused_and_names_the_new_command(monkeypatch, command):
    def parent_is_a_schema_type(method, path, body):
        if path == f"classification-explorer/elements/{SCHEMA_TYPE}":
            return {"class": "OpenMetadataRootElementResponse", "relatedHTTPCode": 200,
                    "element": {"elementHeader": {"guid": SCHEMA_TYPE, "type": {"typeName": "DirectorySchemaType"}},
                                "properties": {}}}
        return None
    client = h.FakeEgeria(monkeypatch, names={"Runs": SCHEMA_TYPE}, respond=parent_is_a_schema_type)
    gate.set_status(h.PLATFORM, h.SERVER, True)
    gate.set_status(h.PLATFORM, h.SERVER, True, type_name=names.DATA_FOLDER_LAYOUT_SPECIFICATION)
    [result] = await h.run_doc(client, TEMPLATE_DOCS[command])
    assert result["status"] == "failure", result
    assert "'Publish Layout Specification'" in str(result)
    assert not _template_writes(client)


async def test_a_template_command_without_0583_still_writes_the_template(monkeypatch):
    def respond(method, path, body):
        if method == "POST" and path in ("schema-maker/schema-types", "schema-maker/schema-attributes"):
            return {"class": "GUIDResponse", "relatedHTTPCode": 200,
                    "guid": "DirectorySchemaType-5b2e1d3c-0000-4000-8000-00000000000a"}
        return None
    client = h.FakeEgeria(monkeypatch, respond=respond)
    gate.set_status(h.PLATFORM, h.SERVER, True)
    gate.set_status(h.PLATFORM, h.SERVER, False, type_name=names.DATA_FOLDER_LAYOUT_SPECIFICATION)
    [result] = await h.run_doc(client, TEMPLATE_DOCS["Create Directory Schema Type"])
    assert result["status"] == "success", result
    assert client.writes("schema-maker/schema-types")
    assert "Publish Layout Specification" not in str(result)
