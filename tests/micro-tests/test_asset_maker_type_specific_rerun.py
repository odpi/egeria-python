# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Asset Maker's twelve type-specific Create commands (Create Kafka Server Element, Create Secrets Store Element, ...),
run again.

- A Create whose element is already in Egeria (by GUID, or the qualified name its template makes) updates it
  from its technology type's catalog template instead of creating a second element, and says so.
- On that re-run a blank value, or a spec default (Version Identifier "1.0"), is left out of the update.
- An "Update <Type> Element" (the upsert spec accepts it) updates and never creates.
- When the update route fails (it needs Egeria 6.4+), the command says so plainly and creates nothing.
- When the lookup cannot tell whether the element exists (a name that matches several), nothing is created.
- The anchor options these calls cannot take are reported not applied; --validate says a re-run will update.

The commands go through the real extractor, dispatcher, processor and client; only _async_make_request and the
element lookups are replaced (tests/micro-tests/e64_dre_harness.py). GUIDs are made up. No live server.
"""
import importlib.util
import json
import pathlib

import pytest

from md_processing.md_processing_utils.md_processing_constants import get_command_spec
from md_processing.v2.asset_maker import TYPE_SPECIFIC_TEMPLATES, template_qualified_name, update_placeholder_values
from pyegeria.core._exceptions import PyegeriaException
from pyegeria.omvs.automated_curation import AutomatedCuration
from pyegeria.omvs.metadata_expert import MetadataExpert

_here = pathlib.Path(__file__).parent
_spec = importlib.util.spec_from_file_location("e64_dre_harness", _here / "e64_dre_harness.py")
h = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h)

BY_KEY = {t.object_type: t for t in TYPE_SPECIFIC_TEMPLATES}
ELEMENT_GUID = "5e1ec7ed-0000-4000-8000-0000000e1e10"
TEMPLATE_GUID = "7e3a1a7e-0000-4000-8000-0000000e3a10"
ANCHOR_GUID = "a9c40700-0000-4000-8000-0000000a9c12"


@pytest.fixture(autouse=True)
def _fresh_element_cache():
    from md_processing.md_processing_utils.common_md_utils import clear_element_dictionary
    clear_element_dictionary()
    yield
    clear_element_dictionary()


def _fake(monkeypatch, element_type=None, names=None, update_fails=False, qualified_name="QN"):
    """A fake Egeria: every technology type lists TEMPLATE_GUID as its catalog template; an element fetch answers
    with an element of element_type (None: no element); relationship reads find none."""
    def respond(method, path, body):
        if "technology-types/by-name" in path:
            return {"class": "TechnologyTypeReportResponse", "relatedHTTPCode": 200,
                    "element": {"catalogTemplates": [{"relatedElement": {"elementHeader": {"guid": TEMPLATE_GUID}}}]}}
        if "/update-element/" in path:
            if update_fails:
                return PyegeriaException(response="404 no such endpoint")
            return {"class": "VoidResponse", "relatedHTTPCode": 200}
        if "related-elements" in path or "relationships" in path:
            return {"class": "RelatedMetadataElementsListResponse", "relatedHTTPCode": 200, "elementList": []}
        return None
    fake = h.FakeEgeria(monkeypatch, names=names, respond=respond)
    for cls in (AutomatedCuration, MetadataExpert):
        monkeypatch.setattr(cls, "check_connection", lambda self: "test")
    fake.automated_curation = fake._wrap(AutomatedCuration(h.SERVER, h.PLATFORM, "user", "pwd"))
    fake.metadata_expert = fake._wrap(MetadataExpert(h.SERVER, h.PLATFORM, "user", "pwd"))

    async def get_element(guid, *args, **kwargs):
        if element_type is None:
            return h.NO_ELEMENTS_FOUND
        return {"elementHeader": {"guid": guid, "type": {"typeName": element_type}},
                "properties": {"qualifiedName": qualified_name, "displayName": "trial element"}}
    fake._async_get_element_by_guid_ = get_element
    return fake


def _doc(command: str, values: dict) -> str:
    return f"## {command}\n" + "".join(f"### {a}\n{v}\n\n" for a, v in values.items())


def _required(row, name="trial element"):
    """The name, and every attribute the command's spec or its processor requires, with a value."""
    spec = get_command_spec(row.command) or {}
    required = {a.get("name") for a in spec.get("Attributes", []) if isinstance(a, dict) and a.get("input_required")}
    required |= {"Network Address"} & {a for _, a in row.placeholders}
    values = {a: "9092" if a == "Port" else f"{a} value" for a in sorted(required - {row.name_attribute})}
    for path in ("File Path Name", "Directory Path Name"):
        if any(a == path for _, a in row.placeholders):
            values[path] = f"/trial/{path.split()[0].lower()}"
    return {row.name_attribute: name, **values}


def _made(row, values):
    """What a re-run of values finds: the element with the qualified name its template makes (a server is looked up by
    its name when no Qualified Name is written)."""
    name = template_qualified_name(row, {a: {"value": v} for a, v in values.items()})
    looked_up = values[row.name_attribute] if row.takes_qualified_name else name
    return {"element_type": row.om_type, "names": {looked_up: ELEMENT_GUID}, "qualified_name": name}


def _creates(fake):
    return fake.writes("new-element")


def _updates(fake):
    return fake.writes("/update-element/")


@pytest.mark.asyncio
@pytest.mark.parametrize("row", TYPE_SPECIFIC_TEMPLATES, ids=[t.object_type for t in TYPE_SPECIFIC_TEMPLATES])
async def test_a_rerun_create_updates_the_element_it_made(monkeypatch, row):
    values = {**_required(row), "Description": "changed on re-run"}
    fake = _fake(monkeypatch, **_made(row, values))
    [result] = await h.run_doc(fake, _doc(row.command, values))
    assert result["status"] == "success", result
    assert not _creates(fake), "a re-run must not create a second element"
    [update] = _updates(fake)
    assert update["path"] == f"automated-curation/catalog-templates/{TEMPLATE_GUID}/update-element/{ELEMENT_GUID}"
    sent = update["body"]["placeholderPropertyValues"]
    assert sent["description"] == "changed on re-run"
    assert None not in sent.values() and "" not in sent.values(), "a blank value is left out, not sent"
    assert "versionIdentifier" not in sent, "the spec default Version Identifier must never overwrite"
    assert "not created again" in json.dumps(result)


@pytest.mark.asyncio
@pytest.mark.parametrize("row", TYPE_SPECIFIC_TEMPLATES, ids=[t.object_type for t in TYPE_SPECIFIC_TEMPLATES])
async def test_a_first_create_still_creates(monkeypatch, row):
    fake = _fake(monkeypatch, element_type=None)
    [result] = await h.run_doc(fake, _doc(row.command, _required(row)))
    assert result["status"] == "success", result
    assert len(_creates(fake)) == 1 and not _updates(fake)


@pytest.mark.asyncio
@pytest.mark.parametrize("row", TYPE_SPECIFIC_TEMPLATES, ids=[t.object_type for t in TYPE_SPECIFIC_TEMPLATES])
async def test_a_deleted_element_is_created_again_in_the_same_process(monkeypatch, row):
    """A remembered name whose element is gone is looked up in Egeria, not taken as an element that can't be read."""
    from md_processing.md_processing_utils.common_md_utils import update_element_dictionary
    update_element_dictionary("trial element", {"guid": ELEMENT_GUID, "display_name": "trial element"})
    fake = _fake(monkeypatch, element_type=None)
    [result] = await h.run_doc(fake, _doc(row.command, _required(row)))
    assert result["status"] == "success", result
    assert len(_creates(fake)) == 1 and not _updates(fake)


@pytest.mark.asyncio
async def test_a_rerun_finds_the_element_by_guid_and_by_qualified_name(monkeypatch):
    row = BY_KEY["Kafka Server Element"]
    fake = _fake(monkeypatch, element_type=row.om_type)
    [result] = await h.run_doc(fake, _doc(row.command, {**_required(row), "GUID": ELEMENT_GUID}))
    assert result["status"] == "success", result
    assert not _creates(fake) and _updates(fake)[0]["path"].endswith(ELEMENT_GUID)

    fake = _fake(monkeypatch, element_type=row.om_type, names={"Kafka::trial": ELEMENT_GUID},
                 qualified_name="Kafka::trial")
    [result] = await h.run_doc(fake, _doc(row.command, {**_required(row, "other"), "Qualified Name": "Kafka::trial"}))
    assert result["status"] == "success", result
    assert not _creates(fake) and _updates(fake)[0]["path"].endswith(ELEMENT_GUID)


@pytest.mark.asyncio
async def test_a_file_renamed_at_the_same_path_is_the_same_element(monkeypatch):
    row = BY_KEY["Secrets Store Element"]
    values = _required(row, "renamed.omsecrets")
    fake = _fake(monkeypatch, **_made(row, values))
    [result] = await h.run_doc(fake, _doc(row.command, values))
    assert result["status"] == "success", result
    assert not _creates(fake) and _updates(fake)
    sent = _updates(fake)[0]["body"]["placeholderPropertyValues"]
    assert sent["filePathName"] == sent["fileAddress"] == values["File Path Name"]


@pytest.mark.asyncio
async def test_a_written_version_is_sent_on_a_rerun(monkeypatch):
    row = BY_KEY["UC Table Element"]
    fake = _fake(monkeypatch, **_made(row, _required(row)))
    [result] = await h.run_doc(fake, _doc(row.command, {**_required(row), "Version Identifier": "2.0"}))
    assert result["status"] == "success", result
    assert _updates(fake)[0]["body"]["placeholderPropertyValues"]["versionIdentifier"] == "2.0"


@pytest.mark.asyncio
async def test_a_name_that_belongs_to_another_type_is_not_this_element(monkeypatch):
    row = BY_KEY["Postgres Server Element"]
    fake = _fake(monkeypatch, element_type="GlossaryTerm", names={"trial element": ELEMENT_GUID})
    [result] = await h.run_doc(fake, _doc(row.command, _required(row)))
    assert result["status"] == "success", result
    assert len(_creates(fake)) == 1 and not _updates(fake)


@pytest.mark.asyncio
async def test_a_guid_that_names_another_type_is_refused(monkeypatch):
    row = BY_KEY["Postgres Server Element"]
    fake = _fake(monkeypatch, element_type="GlossaryTerm")
    [result] = await h.run_doc(fake, _doc(row.command, {**_required(row), "GUID": ELEMENT_GUID}))
    assert result["status"] != "success", result
    assert "GlossaryTerm" in json.dumps(result)
    assert not _creates(fake) and not _updates(fake)


@pytest.mark.asyncio
async def test_an_update_route_failure_is_said_plainly_and_creates_nothing(monkeypatch):
    row = BY_KEY["Kafka Server Element"]
    fake = _fake(monkeypatch, element_type=row.om_type, names={"trial element": ELEMENT_GUID}, update_fails=True)
    [result] = await h.run_doc(fake, _doc(row.command, _required(row)))
    assert result["status"] != "success", result
    words = json.dumps(result)
    assert "needs Egeria 6.4+" in words and "No second element was created" in words
    assert not _creates(fake)


@pytest.mark.asyncio
async def test_an_ambiguous_name_creates_nothing(monkeypatch):
    row = BY_KEY["UC Schema Element"]
    fake = _fake(monkeypatch, element_type=row.om_type)

    async def ambiguous(*args, **kwargs):
        raise PyegeriaException(response="Multiple elements found for 'trial element'")
    fake.__async_get_guid__ = ambiguous
    [result] = await h.run_doc(fake, _doc(row.command, _required(row)))
    assert result["status"] != "success", result
    assert "Multiple elements found" in json.dumps(result)
    assert not _creates(fake) and not _updates(fake)


@pytest.mark.asyncio
async def test_an_update_command_updates_and_never_creates(monkeypatch):
    row = BY_KEY["Folder Element"]
    # The name attributes are inUpdate: false, so the parser drops them on an Update: it finds by GUID or
    # Qualified Name, and sends only the updatable placeholders.
    fake = _fake(monkeypatch, element_type=row.om_type)
    [result] = await h.run_doc(fake, _doc(row.update_command, {"GUID": ELEMENT_GUID, "Description": "new"}))
    assert result["status"] == "success", result
    assert not _creates(fake) and _updates(fake)
    assert _updates(fake)[0]["body"]["placeholderPropertyValues"] == {"description": "new"}

    fake = _fake(monkeypatch, element_type=None)
    [result] = await h.run_doc(fake, _doc(row.update_command, {"Qualified Name": "Folder::missing"}))
    assert result["status"] != "success", result
    assert "Update never creates an element" in json.dumps(result)
    assert not _creates(fake) and not _updates(fake)


@pytest.mark.asyncio
async def test_anchor_options_are_reported_not_applied(monkeypatch):
    row = BY_KEY["Kafka Server Element"]
    fake = _fake(monkeypatch, element_type=None, names={"trial anchor": ANCHOR_GUID})
    [result] = await h.run_doc(fake, _doc(row.command, {**_required(row), "Anchor ID": "trial anchor",
                                                        "Is Own Anchor": "false"}))
    assert result["status"] == "success", result
    words = json.dumps(result)
    assert "not applied: Anchor ID" in words and "not applied: Is Own Anchor" in words
    assert "anchorGUID" not in json.dumps(_creates(fake)[0]["body"])


@pytest.mark.asyncio
async def test_validate_says_a_rerun_will_update(monkeypatch):
    row = BY_KEY["Secrets Store Element"]
    fake = _fake(monkeypatch, **_made(row, _required(row)))
    [result] = await h.run_doc(fake, _doc(row.command, _required(row)), directive="validate")
    assert "not created again" in json.dumps(result), result
    assert not _creates(fake) and not _updates(fake)


def test_blank_and_default_values_are_left_out():
    row = BY_KEY["Postgres Database Element"]
    attributes = {a: {"value": f"v-{a}"} for _, a in row.placeholders}
    attributes["Version Identifier"] = {"value": "1.0", "is_default": True}
    attributes["Port"] = {"value": "  "}
    attributes["Host Name"] = {"value": None}
    sent = update_placeholder_values(row, attributes)
    assert not {"versionIdentifier", "portNumber", "hostIdentifier"} & set(sent)
    assert sent["description"] == sent["databaseDescription"] == "v-Description"


@pytest.mark.asyncio
async def test_validate_reports_the_anchor_options_as_process_does(monkeypatch):
    row = BY_KEY["Kafka Server Element"]
    names = {"trial element": ELEMENT_GUID, "trial anchor": ANCHOR_GUID}
    values = {**_required(row), "Anchor ID": "trial anchor", "Effective From": "2026-12-01T00:00:00Z"}
    fake = _fake(monkeypatch, element_type=row.om_type, names=names)
    [result] = await h.run_doc(fake, _doc(row.command, values), directive="validate")
    words = json.dumps(result)
    assert "not applied: Anchor ID" in words and "not applied: Effective From" in words, result
    assert not _creates(fake) and not _updates(fake)


@pytest.mark.asyncio
@pytest.mark.parametrize("directive", ["validate", "process"])
async def test_a_rerun_is_found(monkeypatch, directive):
    row = BY_KEY["Kafka Server Element"]
    fake = _fake(monkeypatch, element_type=row.om_type, names={"trial element": ELEMENT_GUID})
    [result] = await h.run_doc(fake, _doc(row.command, _required(row)), directive=directive)
    assert result["found"] is True, result
