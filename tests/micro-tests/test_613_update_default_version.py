# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Issue #613: a Dr.Egeria Update that names its element by Display Name only must not make a duplicate when
Create added the default Version Identifier (1.0) to the qualified name.

Runs a real Dr.Egeria document (extractor -> dispatcher -> processor -> pyegeria wrapper) against a fake Egeria
that knows one element, `SchemaType::d1-probe::1.0` -- what `Create Schema Type` with Display Name `d1-probe` makes.
Schema Type's processor overrides fetch_as_is, so this also shows the retry reaches processors that do.
"""
import importlib.util
import pathlib

import pytest

_spec = importlib.util.spec_from_file_location("e64_dre_harness",
                                               pathlib.Path(__file__).with_name("e64_dre_harness.py"))
h = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h)

GUID = "d1000000-0000-4000-8000-000000000001"
QN = "SchemaType::d1-probe::1.0"
ELEMENT = {"elementHeader": {"guid": GUID, "type": {"typeName": "SchemaType"}},
           "properties": {"qualifiedName": QN, "displayName": "d1-probe"}}


@pytest.fixture(autouse=True)
def _fresh_element_cache():
    """Dr.Egeria caches qualified name -> GUID across commands; each test starts from an empty cache."""
    from md_processing.md_processing_utils.common_md_utils import clear_element_dictionary
    clear_element_dictionary()
    yield
    clear_element_dictionary()


def _fake(monkeypatch, names):
    fake = h.FakeEgeria(monkeypatch, names=names)

    async def by_guid(guid, *args, **kwargs):
        return ELEMENT if guid == GUID else h.NO_ELEMENTS_FOUND

    fake._async_get_element_by_guid_ = by_guid
    return fake


def _posts(fake):
    return [c for c in fake.calls if c["method"] == "POST"]


UPDATE_BY_NAME = "## Update Schema Type\n### Display Name\nd1-probe\n### Description\nsecond\n"


@pytest.mark.asyncio
async def test_update_by_display_name_finds_the_element_create_made(monkeypatch):
    fake = _fake(monkeypatch, {QN: GUID})
    [result] = await h.run_doc(fake, UPDATE_BY_NAME)
    assert result["status"] == "success", result
    assert result["verb"] == "Update"
    [post] = _posts(fake)
    assert post["path"] == f"schema-maker/schema-types/{GUID}/update"  # the same element, no second create
    assert post["body"]["properties"]["description"] == "second"
    assert "versionIdentifier" not in post["body"]["properties"]  # the default is for the lookup only
    assert any("default Version Identifier 1.0" in w for w in result.get("warnings", []))


@pytest.mark.asyncio
async def test_the_retry_does_not_match_another_type(monkeypatch):
    """A same-named element of another type is not this command's element."""
    fake = _fake(monkeypatch, {"SchemaAttribute::d1-probe::1.0": GUID})
    [result] = await h.run_doc(fake, UPDATE_BY_NAME)
    assert result["verb"] == "Create"
    assert [p["path"] for p in _posts(fake)] == ["schema-maker/schema-types"]
    assert not any("default Version Identifier" in w for w in result.get("warnings", []))


@pytest.mark.asyncio
async def test_an_update_of_a_new_name_still_becomes_a_create(monkeypatch):
    fake = _fake(monkeypatch, {})
    [result] = await h.run_doc(fake, UPDATE_BY_NAME)
    assert result["verb"] == "Create"
    assert [p["path"] for p in _posts(fake)] == ["schema-maker/schema-types"]


@pytest.mark.asyncio
async def test_a_given_version_identifier_is_not_replaced_by_the_default(monkeypatch):
    """The user said 2.0; the 1.0 element is a different element, so the default retry doesn't run."""
    fake = _fake(monkeypatch, {QN: GUID})
    [result] = await h.run_doc(fake, UPDATE_BY_NAME + "### Version Identifier\n2.0\n")
    assert result["verb"] == "Create"
    [post] = _posts(fake)
    assert post["path"] == "schema-maker/schema-types"
    assert post["body"]["properties"]["qualifiedName"] == "SchemaType::d1-probe::2.0"
