# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Asset Maker's generic asset template Update commands ("Update <Technology Type> Element", one per Create).

The client method (AutomatedCuration.update_element_from_template / update_element_from_generic_template):
- POSTs an UpdateWithTemplateRequestBody to catalog-templates/{template}/update-element/{element}
  (odpi/egeria #9498, Egeria 6.4+);
- sends placeholderPropertyValues exactly as given: a None stays a JSON null, "" stays "", a missing key stays
  missing (Egeria reads the three differently: null removes the property, "" sets it empty, missing keeps it);
- for a generic template, checks that the template is registered for the technology type first, and sends no
  update when it is not ("needs Egeria 6.4+").

The Dr.Egeria commands go through the real extractor, dispatcher, processor and client; only
_async_make_request and the element lookups are replaced (tests/micro-tests/e64_dre_harness.py):
- the element is found by GUID, else Qualified Name, else name (test_asset_maker_update_lookup.py); Update never creates one, and an element of another type
  is refused;
- only placeholders given a value are sent: a blank attribute is left out, so the element keeps its value;
- Merge Update false is sent as mergeUpdate false.

GUIDs are made up, except the template GUIDs, which are Egeria's. No live server.
"""
import importlib.util
import json
import re
import pathlib

import pytest

from md_processing.v2.asset_maker import GENERIC_TEMPLATES, update_placeholder_values
from pyegeria import PyegeriaException
from pyegeria.omvs.automated_curation import AutomatedCuration

_spec = importlib.util.spec_from_file_location("e64_dre_harness",
                                               pathlib.Path(__file__).with_name("e64_dre_harness.py"))
h = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h)

SPEC_FILE = (pathlib.Path(__file__).parents[2] / "md_processing" / "data" / "compact_commands"
             / "commands_asset_maker_compact.json")
BY_TECH = {t.technology_type: t for t in GENERIC_TEMPLATES}
# Attribute definitions with inUpdate false (the connection-side placeholders: Network Address, the secrets store,
# Capability Name, Connection User Id): the parser drops them from any Update, so the Update commands leave them
# out. File Path Name and Directory Path Name are updatable: Update Data File / Data Folder Element change the path.
NOT_IN_UPDATE = ("Network Address", "Secrets Store Path Name", "Secrets Collection Name", "Capability Name",
                 "Connection User Id")
CREATE_ONLY = ("Deployed Implementation Type", "Deep Copy")     # sent by the Create, and by its re-run
PATHS = (("Data File", "File Path Name", "filePathName"), ("Data Folder", "Directory Path Name", "directoryPathName"))
ELEMENT_GUID = "5e1ec7ed-0000-4000-8000-0000000e1e00"
DATA_STORE = BY_TECH["Data Store"].template_guid


@pytest.fixture(autouse=True)
def _fresh_element_cache():
    from md_processing.md_processing_utils.common_md_utils import clear_element_dictionary
    clear_element_dictionary()
    yield
    clear_element_dictionary()


# ---------------------------------------------------------------------------------------------------------------
# The client method
# ---------------------------------------------------------------------------------------------------------------

def _client(monkeypatch, registered=(DATA_STORE,)):
    monkeypatch.setattr(AutomatedCuration, "check_connection", lambda self: "test")
    client = AutomatedCuration(h.SERVER, h.PLATFORM, "user", "pwd")
    client.calls = []
    root = f"{h.ROOT}automated-curation/"

    async def fake_make_request(method, url, payload=None, *args, **kwargs):
        path = url[len(root):] if url.startswith(root) else url
        client.calls.append({"method": method, "path": path, "payload": payload, "kwargs": kwargs})
        if path == "technology-types/by-name":
            return h._Response({"class": "TechnologyTypeReportResponse", "relatedHTTPCode": 200,
                                "element": {"catalogTemplates": [
                                    {"relatedElement": {"elementHeader": {"guid": g}}} for g in registered]}})
        return h._Response({"class": "VoidResponse", "relatedHTTPCode": 200})
    client._async_make_request = fake_make_request
    return client


def _updates(calls):
    return [c for c in calls if "/update-element/" in c["path"]]


@pytest.mark.asyncio
async def test_update_body_keeps_null_empty_and_missing_apart(monkeypatch):
    client = _client(monkeypatch)
    await client._async_update_element_from_template(
        ELEMENT_GUID, DATA_STORE, {"displayName": "Sales store", "description": None, "versionIdentifier": ""})
    [update] = _updates(client.calls)
    assert update["method"] == "POST"
    assert update["path"] == f"catalog-templates/{DATA_STORE}/update-element/{ELEMENT_GUID}"
    assert isinstance(update["payload"], str) and update["kwargs"].get("is_json") is True
    body = json.loads(update["payload"])
    assert body == {"class": "UpdateWithTemplateRequestBody", "mergeUpdate": True, "mergeClassifications": True,
                    "placeholderPropertyValues": {"displayName": "Sales store", "description": None,
                                                  "versionIdentifier": ""}}
    assert "resourceName" not in body["placeholderPropertyValues"]


@pytest.mark.asyncio
async def test_update_merge_flags_and_no_placeholders(monkeypatch):
    client = _client(monkeypatch)
    await client._async_update_element_from_template(ELEMENT_GUID, DATA_STORE, None, merge_update=False,
                                                     merge_classifications=False)
    body = json.loads(_updates(client.calls)[0]["payload"])
    assert body == {"class": "UpdateWithTemplateRequestBody", "mergeUpdate": False, "mergeClassifications": False}


@pytest.mark.asyncio
async def test_generic_update_checks_the_template_first(monkeypatch):
    client = _client(monkeypatch)
    await client._async_update_element_from_generic_template("Data Store", DATA_STORE, ELEMENT_GUID,
                                                              {"description": "new"})
    assert [c["path"] for c in client.calls] == ["technology-types/by-name",
                                                 f"catalog-templates/{DATA_STORE}/update-element/{ELEMENT_GUID}"]


@pytest.mark.asyncio
async def test_generic_update_unregistered_template_needs_6_4_and_sends_nothing(monkeypatch):
    client = _client(monkeypatch, registered=())
    with pytest.raises(PyegeriaException) as raised:
        await client._async_update_element_from_generic_template("Data Store", DATA_STORE, ELEMENT_GUID,
                                                                  {"description": "new"})
    assert "needs Egeria 6.4+" in str(raised.value.message)
    assert not _updates(client.calls)


def test_sync_update(monkeypatch):
    client = _client(monkeypatch)
    client.update_element_from_generic_template("Data Store", DATA_STORE, ELEMENT_GUID, {"description": None})
    assert json.loads(_updates(client.calls)[0]["payload"])["placeholderPropertyValues"] == {"description": None}


# ---------------------------------------------------------------------------------------------------------------
# The Dr.Egeria commands
# ---------------------------------------------------------------------------------------------------------------

def _fake(monkeypatch, element_type=None, names=None, registered=True, qualified_name="QN"):
    """A fake Egeria: the technology type report lists the row's template; an element fetch answers with an
    element of element_type (None: no element)."""
    def respond(method, path, body):
        if path == "automated-curation/technology-types/by-name":
            row = BY_TECH.get(body.get("filter"))
            guids = [row.template_guid] if (row and registered) else []
            return {"class": "TechnologyTypeReportResponse", "relatedHTTPCode": 200,
                    "element": {"catalogTemplates": [{"relatedElement": {"elementHeader": {"guid": g}}}
                                                     for g in guids]}}
        if "/update-element/" in path:
            return {"class": "VoidResponse", "relatedHTTPCode": 200}
        return None
    fake = h.FakeEgeria(monkeypatch, names=names, respond=respond)
    monkeypatch.setattr(AutomatedCuration, "check_connection", lambda self: "test")
    fake.automated_curation = fake._wrap(AutomatedCuration(h.SERVER, h.PLATFORM, "user", "pwd"))

    async def get_element(guid, *args, **kwargs):
        if element_type is None:
            return h.NO_ELEMENTS_FOUND
        return {"elementHeader": {"guid": guid, "type": {"typeName": element_type}},
                "properties": {"qualifiedName": qualified_name, "displayName": "name"}}
    fake._async_get_element_by_guid_ = get_element
    return fake


def _updatable(row):
    return [a for _, a in row.placeholders if a not in NOT_IN_UPDATE]


def _doc(row, values: dict) -> str:
    text = f"## {row.update_command}\n"
    for attribute, value in values.items():
        text += f"### {attribute}\n{value}\n"
    return text


def _sent_updates(fake):
    return fake.writes("/update-element/")


@pytest.mark.asyncio
@pytest.mark.parametrize("row", GENERIC_TEMPLATES, ids=[t.technology_type for t in GENERIC_TEMPLATES])
async def test_update_by_guid_sends_only_given_placeholders(monkeypatch, row):
    fake = _fake(monkeypatch, element_type=row.om_type)
    values = {row.name_attribute: "trial name", "Description": "a new description"}
    [result] = await h.run_doc(fake, _doc(row, {"GUID": ELEMENT_GUID, **values}))
    assert result["status"] == "success", result
    [update] = _sent_updates(fake)
    assert update["path"] == f"automated-curation/catalog-templates/{row.template_guid}/update-element/{ELEMENT_GUID}"
    body = update["body"]
    assert body["class"] == "UpdateWithTemplateRequestBody" and body["mergeUpdate"] is True
    expected = {p: values[a] for p, a in row.placeholders if a in values}
    assert body["placeholderPropertyValues"] == expected    # blank ones are left out, not sent as null
    assert None not in body["placeholderPropertyValues"].values()
    assert not fake.writes("catalog-templates/new-element")


@pytest.mark.asyncio
async def test_update_by_name_and_by_qualified_name(monkeypatch):
    row = BY_TECH["Data Value"]
    fake = _fake(monkeypatch, element_type=row.om_type, names={"trial value": ELEMENT_GUID})
    [result] = await h.run_doc(fake, _doc(row, {"Display Name": "trial value", "Description": "d"}))
    assert result["status"] == "success", result
    assert _sent_updates(fake)[0]["path"].endswith(f"/update-element/{ELEMENT_GUID}")

    other = "5e1ec7ed-0000-4000-8000-0000000e1e01"
    fake = _fake(monkeypatch, element_type=row.om_type, names={"DataValue::trial": other},
                 qualified_name="DataValue::trial")
    [result] = await h.run_doc(fake, _doc(row, {"Display Name": "renamed value", "Qualified Name": "DataValue::trial"}))
    assert result["status"] == "success", result
    [update] = _sent_updates(fake)
    assert update["path"].endswith(f"/update-element/{other}")
    assert update["body"]["placeholderPropertyValues"] == {"displayName": "renamed value"}


@pytest.mark.asyncio
async def test_update_never_creates(monkeypatch):
    row = BY_TECH["Data Store"]
    fake = _fake(monkeypatch, element_type=None)
    [result] = await h.run_doc(fake, _doc(row, {"Display Name": "nothing here"}))
    assert result["status"] != "success", result
    assert "Update never creates" in json.dumps(result)
    assert not _sent_updates(fake) and not fake.writes("catalog-templates/new-element")


@pytest.mark.asyncio
async def test_update_refuses_an_element_of_another_type(monkeypatch):
    row = BY_TECH["Data Store"]
    fake = _fake(monkeypatch, element_type="GlossaryTerm")
    [result] = await h.run_doc(fake, _doc(row, {"GUID": ELEMENT_GUID, "Display Name": "x"}))
    assert result["status"] != "success", result
    assert "GlossaryTerm" in json.dumps(result)
    assert not _sent_updates(fake)


@pytest.mark.asyncio
async def test_update_accepts_a_subtype(monkeypatch):
    row = BY_TECH["Data Store"]
    fake = _fake(monkeypatch, element_type="DataStore")
    original = fake._async_get_element_by_guid_

    async def subtype(guid, *args, **kwargs):
        element = await original(guid)
        element["elementHeader"]["type"] = {"typeName": "RelationalDatabase", "superTypeNames": ["DataStore"]}
        return element
    fake._async_get_element_by_guid_ = subtype
    [result] = await h.run_doc(fake, _doc(row, {"GUID": ELEMENT_GUID, "Display Name": "x"}))
    assert result["status"] == "success", result


@pytest.mark.asyncio
async def test_update_merge_update_false(monkeypatch):
    row = BY_TECH["Data Value"]
    fake = _fake(monkeypatch, element_type=row.om_type)
    [result] = await h.run_doc(fake, _doc(row, {"GUID": ELEMENT_GUID, "Display Name": "v", "Merge Update": "false"}))
    assert result["status"] == "success", result
    assert _sent_updates(fake)[0]["body"]["mergeUpdate"] is False


@pytest.mark.asyncio
async def test_update_unregistered_template_needs_6_4(monkeypatch):
    row = BY_TECH["Data Value"]
    fake = _fake(monkeypatch, element_type=row.om_type, registered=False)
    [result] = await h.run_doc(fake, _doc(row, {"GUID": ELEMENT_GUID, "Display Name": "v"}))
    assert result["status"] != "success", result
    assert "needs Egeria 6.4+" in json.dumps(result)
    assert not _sent_updates(fake)


@pytest.mark.asyncio
async def test_update_does_not_require_the_create_only_parts(monkeypatch):
    """Resource Name and Namespace Path build a Data File's qualified name on create; an Update keeps the
    qualified name, so they may be blank."""
    row = BY_TECH["Data File"]
    fake = _fake(monkeypatch, element_type=row.om_type)
    [result] = await h.run_doc(fake, _doc(row, {"GUID": ELEMENT_GUID, "Display Name": "f"}))
    assert result["status"] == "success", result
    assert _sent_updates(fake)[0]["body"]["placeholderPropertyValues"] == {"displayName": "f"}


@pytest.mark.asyncio
@pytest.mark.parametrize("tech, attribute, placeholder", PATHS, ids=[p[0] for p in PATHS])
async def test_update_changes_the_path(monkeypatch, tech, attribute, placeholder):
    row = BY_TECH[tech]
    fake = _fake(monkeypatch, element_type=row.om_type)
    [result] = await h.run_doc(fake, _doc(row, {"GUID": ELEMENT_GUID, "Display Name": "f",
                                                attribute: "/data/landing/moved"}))
    assert result["status"] == "success", result
    assert _sent_updates(fake)[0]["body"]["placeholderPropertyValues"] == {"displayName": "f",
                                                                          placeholder: "/data/landing/moved"}


@pytest.mark.asyncio
@pytest.mark.parametrize("command, attribute", [("Create Data File Element", "File Path Name"),
                                                ("Create Data Folder Element", "Directory Path Name"),
                                                ("Create CSV Data File Element", "File Path Name"),
                                                ("Create Secrets Store Element", "File Path Name"),
                                                ("Create Folder Element", "Directory Path Name")])
async def test_a_create_still_needs_its_path(monkeypatch, command, attribute):
    """The path definitions are no longer input_required (an Update may leave the path blank); the processor
    still refuses a create without one, before any request."""
    fake = _fake(monkeypatch)
    [result] = await h.run_doc(fake, f"## {command}\n### Display Name\nf\n### File Name\nf\n### Folder Name\nf\n"
                                     f"### Resource Name\nr\n### Namespace Path\nn\n")
    assert result["status"] != "success", result
    assert f"'{attribute}' must not be blank" in json.dumps(result)
    assert not fake.writes("")


@pytest.mark.asyncio
@pytest.mark.parametrize("row", GENERIC_TEMPLATES, ids=[t.technology_type for t in GENERIC_TEMPLATES])
async def test_every_updatable_attribute_maps_to_its_placeholder(monkeypatch, row):
    fake = _fake(monkeypatch, element_type=row.om_type)
    values = {a: f"{a} value" for a in _updatable(row)}
    [result] = await h.run_doc(fake, _doc(row, {"GUID": ELEMENT_GUID, **values}))
    assert result["status"] == "success", result
    assert _sent_updates(fake)[0]["body"]["placeholderPropertyValues"] == {
        p: values[a] for p, a in row.placeholders if a in values}


def test_update_placeholder_values_leaves_blanks_out():
    row = BY_TECH["Data Value"]
    attributes = {"Display Name": {"value": "v"}, "Description": {"value": "  "}, "Resource Name": {"value": None},
                  "Namespace Path": {"value": "n"}}
    assert update_placeholder_values(row, attributes) == {"displayName": "v", "namespacePath": "n"}


def test_all_13_update_commands_registered():
    from md_processing.dr_egeria import setup_dispatcher
    from md_processing.v2.asset_maker import AssetMakerProcessor
    from md_processing.v2.extraction import DrECommand
    dispatcher = setup_dispatcher(object())
    for row in GENERIC_TEMPLATES:
        command = DrECommand(verb="Update", object_type=f"{row.technology_type} Element", attributes={},
                             raw_block=f"## {row.update_command}\n")
        assert dispatcher.resolve_processor_class(command) is AssetMakerProcessor, row.update_command


def test_all_13_update_commands_in_the_spec():
    spec = json.loads(SPEC_FILE.read_text(encoding="utf-8"))
    for row in GENERIC_TEMPLATES:
        command = spec["commands"][row.update_command]
        create = spec["commands"][row.command]
        assert command["verb"] == "Update" and command["family"] == "Asset Maker"
        assert command["OM_TYPE"] == row.om_type == create["OM_TYPE"]
        assert command["custom_attributes"] == ([row.name_attribute, "Qualified Name", "GUID"]
                                                + [a for a in create["custom_attributes"][1:]
                                                   if a not in NOT_IN_UPDATE + CREATE_ONLY] + ["Merge Update"])
        assert "Needs Egeria 6.4+" in command["description"]
        assert not command["upsert"] and not command["attach"]


def test_not_in_update_attributes_really_are_dropped_on_update():
    """If a shared definition ever allows update, add the attribute back to the Update commands."""
    spec = json.loads(SPEC_FILE.read_text(encoding="utf-8"))
    for attribute in NOT_IN_UPDATE:
        assert spec["attribute_definitions"][attribute]["inUpdate"] is False, attribute
    for _, attribute, _ in PATHS:
        definition = spec["attribute_definitions"][attribute]
        assert definition["inUpdate"] is True and definition["input_required"] is False, attribute


# ---------------------------------------------------------------------------------------------------------------
# A processed Create re-runs as its Update
# ---------------------------------------------------------------------------------------------------------------

def _round_trip_fake(monkeypatch, row):
    """A fake Egeria that creates h.NEW_GUID and then answers element fetches with that element, as the
    template made it (the name in displayName, as the server templates also do for serverName)."""
    fake = _fake(monkeypatch, element_type=row.om_type)

    async def get_element(guid, *args, **kwargs):
        return {"elementHeader": {"guid": guid, "type": {"typeName": row.om_type}},
                "properties": {"class": f"{row.om_type}Properties",
                               "qualifiedName": f"{row.technology_type}::trial-round-trip",
                               "displayName": "trial-round-trip", "description": "original description",
                               "versionIdentifier": "V1"}}
    fake._async_get_element_by_guid_ = get_element
    return fake


def _create_values(row):
    values = {a: "trial-round-trip" if a == row.name_attribute else f"{a} value" for p, a in row.placeholders
              if p in row.required}
    values["Description"] = "original description"
    return values


@pytest.mark.asyncio
@pytest.mark.parametrize("row", GENERIC_TEMPLATES, ids=[t.technology_type for t in GENERIC_TEMPLATES])
async def test_processed_create_output_reruns_as_the_update_command(monkeypatch, row):
    from md_processing.dr_egeria import setup_dispatcher
    from md_processing.v2.asset_maker import AssetMakerProcessor
    from md_processing.v2.extraction import UniversalExtractor

    fake = _round_trip_fake(monkeypatch, row)
    create_doc = f"## {row.command}\n" + "".join(f"### {a}\n{v}\n\n" for a, v in _create_values(row).items())
    [created] = await h.run_doc(fake, create_doc)
    assert created["status"] == "success", created
    output = created["output"]
    assert output.lstrip().startswith(f"## {row.update_command}\n"), output[:200]
    assert f"### {row.om_type} Name" not in output

    # The output dispatches to the Update command ...
    [command] = [c for c in UniversalExtractor(output).extract_commands() if c.is_command]
    assert (command.verb, command.object_type) == ("Update", f"{row.technology_type} Element")
    assert setup_dispatcher(fake).resolve_processor_class(command) is AssetMakerProcessor

    # ... and, edited and re-run, updates the element it created.
    edited = re.sub(r"^### Description\n.*$", "### Description\nchanged on re-run", output, count=1, flags=re.M)
    fake.calls.clear()
    [rerun] = await h.run_doc(fake, edited)
    assert rerun["status"] == "success", rerun
    [update] = _sent_updates(fake)
    assert update["path"].endswith(f"/update-element/{h.NEW_GUID}")
    sent = update["body"]["placeholderPropertyValues"]
    assert sent["description"] == "changed on re-run"
    assert sent[row.placeholders[0][0]] == "trial-round-trip"      # serverName / displayName
    assert not fake.writes("catalog-templates/new-element")


def test_rerunnable_update_markdown_leaves_an_unrendered_block_alone():
    from md_processing.v2.asset_maker import rerunnable_update_markdown
    raw = "## Create Data Store Element\n### Display Name\nx\n"
    assert rerunnable_update_markdown(BY_TECH["Data Store"], raw) == raw
