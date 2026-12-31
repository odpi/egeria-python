# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""The twelve type-specific Asset Maker creates send the properties a document writes.

- What is written goes in replacementProperties, by the rules of the generic creates: a spec default never does, and a
  block that writes none of these sends the request it always sent.
- Only the three servers take a written Qualified Name. Egeria's cataloguing finds the other nine by the name their
  template makes, so for those it is reported as not applied.
- A re-run adds and changes nothing, and keeps what Egeria's template would reset.
- The Unity Catalog templates keep the server's address in additionalProperties: it is never lost, and neither are
  the element's own entries.

The commands go through the real extractor, dispatcher, processor and client. TEMPLATES holds what Egeria's templates
hold, and the stand-in fills and lays them over an element as Egeria does (OpenMetadataHandlerBase.
updateElementFromTemplate, at 4cdda168). GUIDs are made up. No live server.
"""
import importlib.util
import inspect
import json
import pathlib
import re

import pytest

from md_processing.md_processing_utils.common_md_utils import clear_element_dictionary
from md_processing.v2.asset_maker import TYPE_SPECIFIC_TEMPLATES
from pyegeria.omvs.automated_curation import AutomatedCuration

_here = pathlib.Path(__file__).parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, _here / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


generic = _load("test_asset_maker_generic_template_written_properties")
rerun = _load("test_asset_maker_type_specific_rerun")

BY_KEY = {t.object_type: t for t in TYPE_SPECIFIC_TEMPLATES}
SERVERS = ("Kafka Server Element", "Postgres Server Element", "UC Server Element")
OTHERS = tuple(k for k in BY_KEY if k not in SERVERS)
UC = ("UC Catalog Element", "UC Schema Element", "UC Table Element", "UC Function Element", "UC Volume Element")
ALL_ROWS = pytest.mark.parametrize("key", BY_KEY)
WRITTEN = {"Identifier": "T-1", "Category": "trial category", "URL": "https://example.org/one",
           "Additional Properties": '{"owner": "a team"}'}
SENT = {"identifier": "T-1", "category": "trial category", "url": "https://example.org/one"}

_COMMON = {"description": "~{description}~", "versionIdentifier": "~{versionIdentifier}~"}


def _server(technology):     # SoftwareServerTemplateDefinition, ContentPackBaseArchiveWriter:690-800
    return {"qualifiedName": f"{technology}::~{{serverName}}~", "displayName": "~{serverName}~",
            "resourceName": "~{resourceName}~", "identifier": "~{serverName}~", "deploymentStatus": "ACTIVE",
            "deployedImplementationType": technology, **_COMMON}


def _file(om_type, technology):     # DataAssetTemplateDefinition:1085-1098
    return {"qualifiedName": f"{om_type}::~{{fileSystemName}}~:~{{filePathName}}~", "displayName": "~{fileName}~",
            "resourceName": "~{filePathName}~", "pathName": "~{filePathName}~", "namespacePath": "file",
            "fileType": "~{fileType}~", "fileExtension": "~{fileExtension}~", "fileName": "~{fileName}~",
            "deployedImplementationType": technology, "contentStatus": "ACTIVE", **_COMMON}


def _uc(technology, names, status):     # UnityCatalogPackArchiveWriter:388-708
    parts = [f"~{{{n}}}~" for n in names]
    return {"qualifiedName": f"{technology}::~{{serverNetworkAddress}}~::{'.'.join(parts)}", "displayName": parts[-1],
            "resourceName": ".".join(parts), "namespacePath": ".".join(parts[:-1]),
            "deployedImplementationType": technology, **status,
            "additionalProperties": {"serverNetworkAddress": "~{serverNetworkAddress}~"}, **_COMMON}


_ACTIVE = {"contentStatus": "ACTIVE"}
TEMPLATES = {
    "Secrets Store Element": _file("KeyStoreFile", "YAML File Secrets Collection"),
    "Kafka Server Element": _server("Apache Kafka Server"),
    "CSV Data File Element": _file("CSVFile", "CSV Data File"),
    "Postgres Server Element": _server("PostgreSQL Server"),
    "Postgres Database Element": {
        "qualifiedName": "PostgreSQL Relational Database::~{serverName}~::~{databaseName}~",
        "displayName": "~{databaseName}~", "resourceName": "~{databaseName}~", "contentStatus": "ACTIVE",
        "deployedImplementationType": "PostgreSQL Relational Database", **_COMMON,
        "description": "~{databaseDescription}~"},
    "Folder Element": {
        "qualifiedName": "FileFolder::~{fileSystemName}~:~{directoryPathName}~", "displayName": "~{directoryName}~",
        "resourceName": "~{directoryPathName}~", "pathName": "~{directoryPathName}~", "namespacePath": "file",
        "deployedImplementationType": "File System Directory", "contentStatus": "ACTIVE", **_COMMON},
    "UC Server Element": _server("Unity Catalog Server"),
    "UC Catalog Element": {
        "qualifiedName": "Unity Catalog Catalog::~{serverNetworkAddress}~::~{ucCatalogName}~",
        "displayName": "~{ucCatalogName}~", "description": "~{description}~",
        "additionalProperties": {"serverNetworkAddress": "~{serverNetworkAddress}~"}},
    "UC Schema Element": _uc("Unity Catalog Schema", ("ucCatalogName", "ucSchemaName"), _ACTIVE),
    "UC Table Element": _uc("Unity Catalog Table", ("ucCatalogName", "ucSchemaName", "ucTableName"), _ACTIVE),
    "UC Function Element": _uc("Unity Catalog Function", ("ucCatalogName", "ucSchemaName", "ucFunctionName"),
                               {"activityStatus": "APPROVED"}),
    "UC Volume Element": _uc("Unity Catalog Volume", ("ucCatalogName", "ucSchemaName", "ucVolumeName"), _ACTIVE),
}


def _fill(value, placeholders):
    """A template value with its placeholders filled; None when one is left, and a map without those entries."""
    if isinstance(value, dict):
        return {k: f for k, v in value.items() if (f := _fill(v, placeholders)) is not None}
    filled = re.sub(r"~\{(\w+)\}~", lambda m: str(placeholders.get(m[1], m[0])), value)
    return None if "~{" in filled else filled


class Store(generic.Store):
    """The stand-in for the type-specific templates: each template's GUID is the technology name it was asked for."""

    def respond(self, method, path, body):
        if path == "automated-curation/technology-types/by-name":
            return {"relatedHTTPCode": 200, "element": {"catalogTemplates": [
                {"relatedElement": {"elementHeader": {"guid": self._template_guid(body["filter"])}}}]}}
        if path.endswith("catalog-templates/new-element"):
            key = self._key(body["templateGUID"])
            made = _fill(TEMPLATES[key], body["placeholderPropertyValues"])
            guid = self.add(BY_KEY[key].om_type, {**made, **_properties(body.get("replacementProperties"))})
            self._name()
            return {"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": guid}
        if "/update-element/" in path:
            key, guid = self._key(path.split("/")[-3]), path.rsplit("/", 1)[1]
            made = _fill(TEMPLATES[key], body.get("placeholderPropertyValues") or {})
            made.pop("qualifiedName", None)
            stored = self.elements[guid][1]
            if body.get("mergeUpdate") is False:
                kept = stored["qualifiedName"]
                stored.clear()
                stored["qualifiedName"] = kept
            stored.update({**made, **_properties(body.get("properties"))})
            return {"class": "VoidResponse", "relatedHTTPCode": 200}
        return super().respond(method, path, body)

    @staticmethod
    def _template_guid(technology):
        [n] = [i for i, t in enumerate(TYPE_SPECIFIC_TEMPLATES) if t.technology_type == technology]
        return f"7e3a1a7e-0000-4000-8000-{n:012d}"

    @staticmethod
    def _key(template_guid):
        return TYPE_SPECIFIC_TEMPLATES[int(template_guid.rsplit("-", 1)[1])].object_type

    @property
    def only(self):
        [(guid, (_, properties))] = self.elements.items()
        return guid, properties


def _properties(sent):
    return {k: v for k, v in (sent or {}).items() if k not in ("class", "typeName")}


@pytest.fixture(autouse=True)
def _fresh_element_cache():
    clear_element_dictionary()
    yield
    clear_element_dictionary()


def _values(key, **extra):
    row = BY_KEY[key]
    values = rerun._required(row)
    for _, attribute in row.placeholders:
        if attribute == "File System Name":
            values.setdefault(attribute, "trial system")
    return {**values, **extra}


def _expected_map(key, values):
    address = {"serverNetworkAddress": values["Network Address"]} if key in UC else {}
    return {**address, "owner": "a team"}


@ALL_ROWS
@pytest.mark.asyncio
async def test_what_is_written_is_sent_and_a_rerun_changes_nothing(monkeypatch, key):
    store, row = Store(monkeypatch), BY_KEY[key]
    values = _values(key, **WRITTEN)
    result = await store.run(row.command, values)
    assert result["status"] == "success", result
    [body] = store.creates
    assert body["replacementProperties"] == {
        "class": f"{row.om_type}Properties", **SENT, "additionalProperties": _expected_map(key, values)}
    assert "not applied" not in json.dumps(result)
    guid, stored = store.only
    before = json.loads(json.dumps(stored))
    result = await store.run(row.command, values)
    assert result["status"] == "success", result
    assert store.only == (guid, before)
    assert len(store.creates) == 1 and len(store.updates) == 1


@ALL_ROWS
@pytest.mark.asyncio
async def test_nothing_extra_is_sent_when_nothing_more_is_written(monkeypatch, key):
    store, row = Store(monkeypatch), BY_KEY[key]
    for _ in range(2):
        assert (await store.run(row.command, _values(key)))["status"] == "success"
    [create], [update] = store.creates, store.updates
    assert "replacementProperties" not in create
    assert "properties" not in update


@pytest.mark.parametrize("key", SERVERS)
@pytest.mark.asyncio
async def test_a_server_gets_the_name_written(monkeypatch, key):
    store, row = Store(monkeypatch), BY_KEY[key]
    values = _values(key, **{"Qualified Name": "Trial::one"})
    assert (await store.run(row.command, values))["status"] == "success"
    guid, stored = store.only
    assert stored["qualifiedName"] == "Trial::one"
    result = await store.run(row.command, values)
    assert store.only[0] == guid and len(store.updates) == 1
    assert "keeps its qualified name" not in json.dumps(result)
    assert "qualifiedName" not in (store.updates[0].get("properties") or {})
    # A changed name and no GUID is a new element; the same display name does not say which one is meant.
    assert (await store.run(row.command, {**values, "Qualified Name": "Trial::two"}))["status"] == "success"
    assert sorted(p["qualifiedName"] for _, p in store.elements.values()) == ["Trial::one", "Trial::two"]


@pytest.mark.parametrize("key", SERVERS)
@pytest.mark.asyncio
async def test_a_server_from_before_keeps_the_templates_name(monkeypatch, key):
    store, row = Store(monkeypatch), BY_KEY[key]
    await store.run(row.command, _values(key))
    made = store.only[1]["qualifiedName"]
    for directive in ("validate", "process"):
        result = await store.run(row.command, _values(key, **{"Qualified Name": "Trial::one"}), directive=directive)
        assert f"keeps its qualified name '{made}'" in json.dumps(result)
    assert store.only[1]["qualifiedName"] == made


@pytest.mark.asyncio
async def test_a_server_name_of_another_type_stops(monkeypatch):
    store = Store(monkeypatch, ("DataStore", {"qualifiedName": "Trial::one", "displayName": "x"}))
    result = await store.run("Create Kafka Server Element", _values("Kafka Server Element",
                                                                    **{"Qualified Name": "Trial::one"}))
    assert result["status"] != "success" and not store.creates and not store.updates
    assert "already belongs to a DataStore element" in json.dumps(result)


@pytest.mark.asyncio
async def test_a_later_command_finds_a_server_by_its_written_name(monkeypatch):
    store, values = Store(monkeypatch), _values("UC Server Element", **{"Qualified Name": "Trial::one"})
    monkeypatch.setattr(store, "_name", lambda: None)       # Egeria's lookup finds nothing: only what the run remembers
    doc = "## Create UC Server Element\n" + "".join(f"### {a}\n{v}\n\n" for a, v in values.items()) + "___\n\n"
    results = await generic.h.run_doc(store.egeria, doc * 2)
    assert [r["status"] for r in results] == ["success", "success"], results
    assert len(store.creates) == 1 and len(store.updates) == 1


@pytest.mark.parametrize("key", OTHERS)
@pytest.mark.asyncio
async def test_the_other_nine_say_why_they_do_not_take_a_name(monkeypatch, key):
    store, row = Store(monkeypatch), BY_KEY[key]
    values = _values(key, **{"Qualified Name": "Trial::one"})
    for directive in ("validate", "process", "process"):
        result = await store.run(row.command, values, directive=directive)
        assert result["status"] == "success", result
        assert "not applied: Qualified Name" in json.dumps(result) and "second copy" in json.dumps(result)
    [body] = store.creates
    assert "replacementProperties" not in body and "Trial::one" not in json.dumps(body)
    standard = store.only[1]["qualifiedName"]
    result = await store.run(row.command, _values(key, **{"Qualified Name": standard}))
    assert "not applied" not in json.dumps(result), "the standard name is the element's own"
    assert len(store.elements) == 1


@pytest.mark.parametrize("several", [False, True])
@pytest.mark.parametrize("key, elsewhere", [
    ("Secrets Store Element", "File Path Name"), ("CSV Data File Element", "File Path Name"),
    ("CSV Data File Element", "File System Name"), ("Folder Element", "Directory Path Name"),
    ("Postgres Database Element", "Postgres Server Name"), ("UC Catalog Element", "Network Address"),
    ("UC Schema Element", "UC Catalog Name"), ("UC Table Element", "UC Schema Name"),
    ("UC Function Element", "Network Address"), ("UC Volume Element", "UC Catalog Name")])
@pytest.mark.asyncio
async def test_the_same_short_name_elsewhere_is_another_element(monkeypatch, key, elsewhere, several):
    store, row = Store(monkeypatch), BY_KEY[key]
    places = ["a", "b", "c"] if several else ["a", "b"]
    for place in places[:-1]:
        await store.run(row.command, _values(key, **{elsewhere: place}))
    before = json.loads(json.dumps(store.elements))
    if several:     # Egeria's answer for a short name that several elements have
        look = store.egeria.__async_get_guid__
        shared = {p["displayName"] for _, p in store.elements.values()}

        async def ambiguous(*args, **kwargs):
            if shared & {str(a) for a in (*args, *kwargs.values())}:
                raise rerun.PyegeriaException(response="Multiple elements found for the name")
            return await look(*args, **kwargs)
        store.egeria.__async_get_guid__ = ambiguous
    result = await store.run(row.command, _values(key, **{elsewhere: places[-1], "Qualified Name": "Trial::new"}))
    assert result["status"] == "success", result
    assert len(store.creates) == len(store.elements) == len(places) and not store.updates
    assert "standard name its template makes. " in json.dumps(result), "no other element's name is reported as its own"
    assert {g: list(store.elements[g]) for g in before} == before
    assert (await store.run(row.command, _values(key, **{elsewhere: places[-1]})))["status"] == "success"
    assert len(store.elements) == len(places) and len(store.updates) == 1


@ALL_ROWS
@pytest.mark.asyncio
async def test_anothers_display_name_is_not_the_name_written(monkeypatch, key):
    """The shared lookup also matches display names, so the element found must really have the name."""
    row = BY_KEY[key]
    other = {"qualifiedName": "Some::other", "displayName": "Trial::one"}
    store = Store(monkeypatch, (row.om_type, dict(other)))
    result = await store.run(row.command, _values(key, **{"Qualified Name": "Trial::one"}))
    assert result["status"] == "success", result
    assert len(store.creates) == 1 and not store.updates
    assert next(iter(store.elements.values()))[1] == other
    assert "Some::other" not in json.dumps(result)


@pytest.mark.asyncio
async def test_a_blank_file_system_is_still_found_again(monkeypatch):
    store, values = Store(monkeypatch), _values("Folder Element")
    values.pop("File System Name")
    for _ in range(2):
        assert (await store.run("Create Folder Element", values))["status"] == "success"
    assert store.only[1]["qualifiedName"] == f"FileFolder:::{values['Directory Path Name']}"
    assert len(store.updates) == 1


@pytest.mark.parametrize("key", OTHERS)
@pytest.mark.asyncio
async def test_a_written_name_an_element_has_finds_it(monkeypatch, key):
    """An element named differently, for example by an earlier Egeria, can still be given by its name."""
    store, row = Store(monkeypatch), BY_KEY[key]
    guid = store.add(row.om_type, {"qualifiedName": "Old::name", "displayName": "old"})
    store._name()
    result = await store.run(row.command, _values(key, **{"Qualified Name": "Old::name"}))
    assert result["status"] == "success", result
    assert store.only[0] == guid and store.only[1]["qualifiedName"] == "Old::name"
    assert "not applied" not in json.dumps(result)


@ALL_ROWS
@pytest.mark.asyncio
async def test_an_update_keeps_what_the_template_would_reset(monkeypatch, key):
    store, row = Store(monkeypatch), BY_KEY[key]
    values = _values(key)
    await store.run(row.command, values)
    guid, stored = store.only
    changed = {"deployedImplementationType": "Own technology", "contentStatus": "DRAFT",
               "deploymentStatus": "DISABLED", "activityStatus": "PAUSED", "identifier": "own-id",
               "namespacePath": "own namespace", "resourceName": "own resource"}
    stored.update({k: v for k, v in changed.items() if k in TEMPLATES[key]})
    stored["additionalProperties"] = {**stored.get("additionalProperties", {}), "mine": "1"}
    before = json.loads(json.dumps(stored))
    assert (await store.run(row.command, values))["status"] == "success"
    assert store.only[1] == before
    # an Update that leaves the address blank must not empty the map either
    result = await store.run(row.update_command, {"GUID": guid, "Description": "new words"})
    assert result["status"] == "success", result
    assert store.only[1] == {**before, "description": "new words"}


@pytest.mark.parametrize("key, attribute, name, follows", [
    ("Kafka Server Element", "Kafka Server Name", "renamed", {"identifier": "renamed", "resourceName": "renamed"}),
    ("CSV Data File Element", "File Path Name", "/new/path", {"resourceName": "/new/path", "pathName": "/new/path"}),
    ("UC Table Element", "Network Address", "http://new:1",
     {"additionalProperties": {"serverNetworkAddress": "http://new:1", "owner": "a team"}}),
])
@pytest.mark.asyncio
async def test_a_value_the_template_made_follows_a_new_placeholder(monkeypatch, key, attribute, name, follows):
    store, row = Store(monkeypatch), BY_KEY[key]
    values = _values(key, **{"Additional Properties": '{"owner": "a team"}'})
    await store.run(row.command, values)
    guid, _ = store.only
    values.pop("Additional Properties")
    result = await store.run(row.command, {**values, attribute: name, "GUID": guid})
    assert result["status"] == "success", result
    assert {k: store.only[1][k] for k in follows} == follows


@pytest.mark.asyncio
async def test_merge_update_false_takes_the_templates_values(monkeypatch):
    store, values = Store(monkeypatch), _values("UC Schema Element", **WRITTEN)
    await store.run("Create UC Schema Element", values)
    store.only[1]["additionalProperties"]["mine"] = "1"
    result = await store.run("Create UC Schema Element", {
        **values, "Additional Properties": '{"owner": "b"}', "Merge Update": "False"})
    assert store.updates[0]["mergeUpdate"] is False
    assert store.only[1]["additionalProperties"] == {"serverNetworkAddress": values["Network Address"], "owner": "b"}
    assert "mine" in json.dumps(result), "the key it removes is named"


@pytest.mark.asyncio
async def test_an_update_that_cannot_read_the_element_sends_nothing(monkeypatch):
    store, key = Store(monkeypatch), "Folder Element"
    await store.run("Create Folder Element", _values(key))
    read, calls = store.egeria._async_get_element_by_guid_, []

    async def once(guid, *args, **kwargs):
        calls.append(guid)
        return await read(guid) if len(calls) == 1 else rerun.h.NO_ELEMENTS_FOUND
    store.egeria._async_get_element_by_guid_ = once
    result = await store.run("Create Folder Element", _values(key))
    assert result["status"] != "success" and "could not be read" in json.dumps(result)
    assert not store.updates and len(store.creates) == 1


@pytest.mark.asyncio
async def test_what_the_type_cannot_take_is_reported(monkeypatch):
    store = Store(monkeypatch)
    result = await store.run("Create UC Catalog Element", _values(
        "UC Catalog Element", **{"Effective From": "2026-01-01T00:00:00Z", "Category": "kept"}))
    assert result["status"] == "success", result
    assert "not applied: Effective From" in json.dumps(result)
    assert _properties(store.creates[0]["replacementProperties"]) == {"category": "kept"}


def test_the_sync_methods_take_the_argument_too():
    names = [n for n in dir(AutomatedCuration) if re.fullmatch(r"(_async_)?create_\w+_element_from_template", n)]
    names = [n for n in names if n not in ("create_element_from_template", "_async_create_element_from_template")]
    assert len(names) == 24
    for name in names:
        parameter = inspect.signature(getattr(AutomatedCuration, name)).parameters["replacement_properties"]
        assert parameter.default is None
        if not name.startswith("_async_"):
            assert "replacement_properties=replacement_properties" in inspect.getsource(getattr(AutomatedCuration, name))
