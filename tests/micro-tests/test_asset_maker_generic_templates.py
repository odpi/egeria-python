# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Asset Maker's generic asset template commands ("Create <Technology Type> Element", one table row each).

Each command's document goes through the real extractor, dispatcher, processor and AutomatedCuration client;
only _async_make_request is replaced, to record the request and answer it (tests/micro-tests/e64_dre_harness.py).

- Every placeholder the template declares is sent, by Egeria's names, with null for a blank attribute.
- The name placeholder (serverName or displayName), and for the resource rows resourceName and namespacePath,
  must not be blank. Network Address, File Path Name and Directory Path Name reuse shared attribute definitions
  that are required, so a blank one fails too. Each of these fails before any request.
- The template must be registered for the technology type; otherwise the "needs Egeria 6.4+" error, and nothing
  is created.
- All 13 commands are registered and present in the compact spec, and the table matches Egeria's declarations.

GUIDs are made up, except the template GUIDs, which are Egeria's. No live server.
"""
import importlib.util
import json
import pathlib

import pytest

from md_processing.v2.asset_maker import (GENERIC_TEMPLATES, GENERIC_TEMPLATES_BY_OBJECT_TYPE, GROUP_PLACEHOLDERS,
                                          GROUP_REQUIRED)
from pyegeria.omvs.automated_curation import AutomatedCuration

_spec = importlib.util.spec_from_file_location("e64_dre_harness",
                                               pathlib.Path(__file__).with_name("e64_dre_harness.py"))
h = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h)

SPEC_FILE = (pathlib.Path(__file__).parents[2] / "md_processing" / "data" / "compact_commands"
             / "commands_asset_maker_compact.json")
BY_TECH = {t.technology_type: t for t in GENERIC_TEMPLATES}
SHARED_REQUIRED = ("Network Address", "File Path Name", "Directory Path Name")


@pytest.fixture(autouse=True)
def _fresh_element_cache():
    from md_processing.md_processing_utils.common_md_utils import clear_element_dictionary
    clear_element_dictionary()
    yield
    clear_element_dictionary()


def _fake(monkeypatch, registered=True):
    """A fake Egeria whose technology type report lists the command's own template (or none)."""
    def respond(method, path, body):
        if path == "automated-curation/technology-types/by-name":
            row = BY_TECH.get(body.get("filter"))
            guids = [row.template_guid] if (row and registered) else []
            return {"class": "TechnologyTypeReportResponse", "relatedHTTPCode": 200,
                    "element": {"name": body.get("filter"),
                                "catalogTemplates": [{"relatedElement": {"elementHeader": {"guid": g}}}
                                                     for g in guids]}}
        return None
    fake = h.FakeEgeria(monkeypatch, respond=respond)
    monkeypatch.setattr(AutomatedCuration, "check_connection", lambda self: "test")
    fake.automated_curation = fake._wrap(AutomatedCuration(h.SERVER, h.PLATFORM, "user", "pwd"))
    return fake


def _creates(fake):
    return fake.writes("automated-curation/catalog-templates/new-element")


def _value(attribute: str, technology_type: str) -> str:
    return f"{technology_type} {attribute} value"


def _doc(row, values: dict) -> str:
    text = f"## {row.command}\n"
    for attribute, value in values.items():
        text += f"### {attribute}\n{value}\n"
    return text


def _required_attributes(row):
    return [a for p, a in row.placeholders if p in row.required]


@pytest.mark.asyncio
@pytest.mark.parametrize("row", GENERIC_TEMPLATES, ids=[t.technology_type for t in GENERIC_TEMPLATES])
async def test_all_placeholders_sent_and_blanks_are_null(monkeypatch, row):
    fake = _fake(monkeypatch)
    values = {a: _value(a, row.technology_type) for a in _required_attributes(row)}
    [result] = await h.run_doc(fake, _doc(row, values))
    assert result["status"] == "success", result
    [create] = _creates(fake)
    body = create["body"]
    assert body["templateGUID"] == row.template_guid
    assert body["isTemplateSubstitute"] is False
    sent = body["placeholderPropertyValues"]
    assert list(sent) == [p for p, _ in row.placeholders]      # every declared placeholder, in order
    for placeholder, attribute in row.placeholders:
        if attribute in values:
            assert sent[placeholder] == values[attribute]
        else:
            assert sent[placeholder] is None, placeholder      # blank: an explicit null


@pytest.mark.asyncio
@pytest.mark.parametrize("row", GENERIC_TEMPLATES, ids=[t.technology_type for t in GENERIC_TEMPLATES])
async def test_every_attribute_maps_to_its_placeholder(monkeypatch, row):
    fake = _fake(monkeypatch)
    values = {a: _value(a, row.technology_type) for _, a in row.placeholders}
    [result] = await h.run_doc(fake, _doc(row, values))
    assert result["status"] == "success", result
    [create] = _creates(fake)
    assert create["body"]["placeholderPropertyValues"] == {p: values[a] for p, a in row.placeholders}


@pytest.mark.asyncio
@pytest.mark.parametrize("row, missing", [(t, a) for t in GENERIC_TEMPLATES for a in _required_attributes(t)],
                         ids=[f"{t.technology_type}-{a}" for t in GENERIC_TEMPLATES for a in _required_attributes(t)])
async def test_blank_required_attribute_fails_before_any_request(monkeypatch, row, missing):
    fake = _fake(monkeypatch)
    values = {a: _value(a, row.technology_type) for a in _required_attributes(row) if a != missing}
    [result] = await h.run_doc(fake, _doc(row, values))
    assert result["status"] != "success", result
    assert missing in json.dumps(result)
    assert not fake.calls        # not even the template check was sent


@pytest.mark.asyncio
@pytest.mark.parametrize("row", [BY_TECH["Data File"], BY_TECH["Data Folder"]], ids=["Data File", "Data Folder"])
@pytest.mark.parametrize("blank", ["Resource Name", "Namespace Path"])
async def test_resource_qualified_name_parts_must_not_be_blank(monkeypatch, row, blank):
    """Present but whitespace-only: the processor's own check, before any request."""
    fake = _fake(monkeypatch)
    values = {a: _value(a, row.technology_type) for a in _required_attributes(row)}
    values[blank] = "   "
    [result] = await h.run_doc(fake, _doc(row, values))
    assert result["status"] != "success", result
    assert blank in json.dumps(result)
    assert not fake.calls


@pytest.mark.asyncio
async def test_apply_changes_refuses_a_blank_required_placeholder_without_a_request():
    """The processor's own guard, for a route that skips the pre-flight check."""
    from md_processing.v2.asset_maker import AssetMakerProcessor
    from md_processing.v2.extraction import DrECommand

    class _Curation:
        calls = []

        async def _async_create_element_from_generic_template(self, *args):
            self.calls.append(args)
            return h.NEW_GUID

    class _Client:
        automated_curation = _Curation()

        async def __async_get_guid__(self, *args, **kwargs):
            return h.NO_ELEMENTS_FOUND      # a failed lookup would stop the create first

    row = BY_TECH["Data File"]
    p = AssetMakerProcessor(client=_Client(), command=DrECommand(verb="Create", object_type="Data File Element",
                                                                 attributes={}, raw_block=f"## {row.command}"),
                            context={})
    p.get_command_spec = lambda: {"OM_TYPE": "DataFile"}
    p.parsed_output = {"attributes": {"Display Name": {"value": "d"}, "Resource Name": {"value": ""},
                                      "Namespace Path": {"value": "n"}, "File Path Name": {"value": "f"}}}
    with pytest.raises(ValueError) as raised:
        await p.apply_changes()
    assert "Resource Name" in str(raised.value)
    assert not _Curation.calls


@pytest.mark.parametrize("group", sorted(GROUP_REQUIRED))
def test_shared_required_attributes_are_required_in_every_group_that_has_them(group):
    rows = [t for t in GENERIC_TEMPLATES if t.group == group]
    for row in rows:
        for placeholder, attribute in row.placeholders:
            if attribute in SHARED_REQUIRED:
                assert placeholder in row.required, (row.technology_type, attribute)


@pytest.mark.asyncio
async def test_unregistered_template_needs_6_4_and_creates_nothing(monkeypatch):
    fake = _fake(monkeypatch, registered=False)
    row = BY_TECH["Data Store"]
    [result] = await h.run_doc(fake, _doc(row, {a: "x" for a in _required_attributes(row)}))
    assert result["status"] != "success", result
    assert "needs Egeria 6.4+" in json.dumps(result)
    assert not _creates(fake)


@pytest.mark.asyncio
async def test_deployed_api_uses_its_template_not_the_uc_function_call(monkeypatch):
    """"Deployed API Element" shares OM_TYPE DeployedAPI with "UC Function Element"."""
    fake = _fake(monkeypatch)
    row = BY_TECH["Deployed API"]
    [result] = await h.run_doc(fake, _doc(row, {a: "x" for a in _required_attributes(row)}))
    assert result["status"] == "success", result
    [create] = _creates(fake)
    assert create["body"]["templateGUID"] == row.template_guid


def test_secrets_store_placeholder_spelling():
    for group in ("server", "connected"):
        names = [p for p, _ in GROUP_PLACEHOLDERS[group]]
        assert "secretsStorePathName" in names and "secretsStore" not in names
        assert ("secretsStorePathName", "Secrets Store Path Name") in GROUP_PLACEHOLDERS[group]


def test_name_placeholders():
    for row in GENERIC_TEMPLATES:
        name = "serverName" if row.group == "server" else "displayName"
        assert row.placeholders[0][0] == name and name in row.required


def test_table_matches_egeria():
    """Egeria c079d9f8: GenericAssetTemplateType.java:30-113; FileStoreTemplateType.java:172-191."""
    expected = {
        "Software Server": ("98425c04-6a62-4c3f-b961-d112764cd601", "SoftwareServer", "server"),
        "Software Platform": ("3c41b2d8-4058-4b14-9946-4202aa86f2b8", "SoftwareServerPlatform", "server"),
        "Data Set": ("2a109383-5af5-4be7-934b-cacaad03b3fb", "DataSet", "data set"),
        "Data Store": ("485b0be5-60f6-4a2e-9eca-5c5f4bbc152d", "DataStore", "connected"),
        "Relational Database": ("9718b033-ffb8-4f66-b026-bfbaae07f502", "RelationalDatabase", "connected"),
        "Data Feed": ("1cfbef30-2b1d-4529-af92-583f7e2ccec6", "DataFeed", "connected"),
        "Data Value": ("eabea9a0-d4e8-4864-bac8-21e765592c49", "DataValue", "basic"),
        "Software Component": ("4a18f6b5-7d74-44de-be88-a464e0fb28d5", "DeployedSoftwareComponent", "connected"),
        "Deployed API": ("5f525028-85ab-4393-ab02-bcfd65c90756", "DeployedAPI", "connected"),
        "Analytic Model": ("004875c3-71e3-4d13-a2c0-735c9baa7bff", "DeployedAnalyticsModel", "connected"),
        "Analytic Model Run": ("fda6083f-2ff3-48cb-b726-65d34d83bb0b", "AnalyticsModelRun", "basic"),
        "Data File": ("ff2a4de1-d8e0-40ab-a5e2-212f06c6a6dd", "DataFile", "resource"),
        "Data Folder": ("589934b4-3902-4ed0-9ae1-f40880eb0096", "DataFolder", "resource"),
    }
    assert {t.technology_type: (t.template_guid, t.om_type, t.group) for t in GENERIC_TEMPLATES} == expected
    assert BY_TECH["Data File"].placeholders[-1] == ("filePathName", "File Path Name")
    assert BY_TECH["Data Folder"].placeholders[-1] == ("directoryPathName", "Directory Path Name")


def test_all_13_commands_registered():
    from md_processing.dr_egeria import setup_dispatcher
    from md_processing.v2.asset_maker import AssetMakerProcessor
    from md_processing.v2.extraction import DrECommand
    dispatcher = setup_dispatcher(object())  # registration only; the client is never called
    for row in GENERIC_TEMPLATES:
        object_type = f"{row.technology_type} Element"
        command = DrECommand(verb="Create", object_type=object_type, attributes={}, raw_block=f"## {row.command}\n")
        assert dispatcher.resolve_processor_class(command) is AssetMakerProcessor, row.command
    # the Data Engineer family keeps "Create Data Value"
    data_value = DrECommand(verb="Create", object_type="Data Value", attributes={}, raw_block="## Create Data Value\n")
    assert dispatcher.resolve_processor_class(data_value) is not AssetMakerProcessor
    assert set(GENERIC_TEMPLATES_BY_OBJECT_TYPE) == {f"{t.technology_type} Element" for t in GENERIC_TEMPLATES}


def test_all_13_commands_in_the_spec():
    spec = json.loads(SPEC_FILE.read_text(encoding="utf-8"))
    for row in GENERIC_TEMPLATES:
        command = spec["commands"][row.command]
        assert command["verb"] == "Create" and command["family"] == "Asset Maker"
        assert command["OM_TYPE"] == row.om_type
        assert command["custom_attributes"] == (
            [a for _, a in row.placeholders] + ["Deployed Implementation Type"]
            + (["Deep Copy"] if "networkAddress" in row.required else []))
        assert "Needs Egeria 6.4+" in command["description"]
        assert command["upsert"] and not command["attach"]      # upsert: a re-run updates; adds the option attributes
        assert "Run again when the element already exists" in command["description"]


def test_spec_attribute_definitions():
    """Every attribute the 13 commands use resolves globally. Network Address (optional with Deep Copy false), File
    Path Name and Directory Path Name (an Update may leave them blank) are not input_required, so the processor
    requires them on create (row.required, checked above)."""
    from md_processing.md_processing_utils.compact_loader import load_compact_specs_from_dir
    specs = load_compact_specs_from_dir(str(SPEC_FILE.parent))
    for row in GENERIC_TEMPLATES:
        defs = specs[row.command]["attribute_definitions"]
        assert set(defs) >= {a for _, a in row.placeholders}, row.command
        for attribute in SHARED_REQUIRED:
            if attribute in defs:
                assert defs[attribute]["input_required"] is False, attribute
        if row.group == "server":
            assert defs["Server Name"]["input_required"] is True
