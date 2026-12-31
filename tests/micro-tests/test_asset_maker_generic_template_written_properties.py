# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""The thirteen generic Asset Maker creates send the Qualified Name and properties a document writes.

They used to send only the template's placeholders: a written Qualified Name was used to look for the element and
then dropped, so the new element had the template's name and later commands could not find it.

- What is written goes in replacementProperties; a spec default never does, and a block that writes none of these
  sends the request it always sent.
- With a written Qualified Name, a re-run finds the element by that name or by the name the template would have made
  (an element from before this change, which keeps its name, with a warning). An element that only shares the display
  name is a different one.
- Deep Copy false makes the element alone, and Network Address is then not required.

The commands go through the real extractor, dispatcher, processor and client against a stand-in that stores what it
is sent. GUIDs are made up, except Egeria's template GUIDs. No live server.
"""
import importlib.util
import json
import pathlib

import pytest

from md_processing.md_processing_utils.common_md_utils import clear_element_dictionary
from md_processing.md_processing_utils.properties_class_fields import PROPERTIES_CLASS_FIELDS
from md_processing.v2.asset_maker import GENERIC_TEMPLATES, template_qualified_name, written_properties
from pyegeria.core._exceptions import PyegeriaException
from pyegeria.omvs.automated_curation import AutomatedCuration
from pyegeria.omvs.metadata_expert import MetadataExpert

_here = pathlib.Path(__file__).parent
_spec = importlib.util.spec_from_file_location("e64_dre_harness", _here / "e64_dre_harness.py")
h = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h)

ROWS = pytest.mark.parametrize("row", GENERIC_TEMPLATES, ids=[t.technology_type for t in GENERIC_TEMPLATES])
BY_TECH = {t.technology_type: t for t in GENERIC_TEMPLATES}
SERVER_ROW = BY_TECH["Software Server"]
WRITTEN = {"Qualified Name": "Trial::one", "Identifier": "T-1", "Category": "trial category",
           "URL": "https://example.org/one", "Deployed Implementation Type": "Trial Technology",
           "Additional Properties": '{"owner": "a team", "floor": "2"}'}
SENT = {"qualifiedName": "Trial::one", "identifier": "T-1", "category": "trial category",
        "url": "https://example.org/one", "deployedImplementationType": "Trial Technology",
        "additionalProperties": {"owner": "a team", "floor": "2"}}


@pytest.fixture(autouse=True)
def _fresh_element_cache():
    clear_element_dictionary()
    yield
    clear_element_dictionary()


def _guid(n):
    return f"5e1ec7ed-0000-4000-8000-{n:012d}"


class Store:
    """Elements by GUID: (type, properties). As Egeria does, a create lays the replacement properties over the
    template's values, and an update lays the template's values over the element's and then its own properties. The
    template's values are its name placeholder and the ones in fixed(); the qualified name is never updated."""

    def __init__(self, monkeypatch, *elements):
        self.elements, self.deleted, self.remembered = {}, 0, {}
        for om_type, properties in elements:
            self.add(om_type, properties)
        self.egeria = h.FakeEgeria(monkeypatch, names={}, respond=self.respond)
        self._name()
        for cls in (AutomatedCuration, MetadataExpert):
            monkeypatch.setattr(cls, "check_connection", lambda self: "test")
        self.egeria.automated_curation = self.egeria._wrap(AutomatedCuration(h.SERVER, h.PLATFORM, "user", "pwd"))
        self.egeria.metadata_expert = self.egeria._wrap(MetadataExpert(h.SERVER, h.PLATFORM, "user", "pwd"))

        async def get_element(guid, *args, **kwargs):
            if guid not in self.elements:
                return h.NO_ELEMENTS_FOUND
            om_type, properties = self.elements[guid]
            return {"elementHeader": {"guid": guid, "type": {"typeName": om_type}}, "properties": dict(properties)}
        self.egeria._async_get_element_by_guid_ = get_element

    def add(self, om_type, properties):
        guid = _guid(self.deleted + len(self.elements) + 1)
        self.elements[guid] = (om_type, properties)
        return guid

    def delete_all(self):
        self.deleted += len(self.elements)      # a GUID is never used again
        self.elements.clear()
        self._name()

    def _name(self):
        """The name lookup matches a display name as well as a qualified name, as the shared one does."""
        self.egeria.names.clear()
        for key in ("displayName", "qualifiedName"):
            self.egeria.names.update({p[key]: g for g, (_, p) in self.elements.items() if p.get(key)})

    @staticmethod
    def fixed(row, values):
        """What the template holds that is not a placeholder of its own (ContentPackBaseArchiveWriter)."""
        fields = PROPERTIES_CLASS_FIELDS[f"{row.om_type}Properties"][1]
        fixed = {"deployedImplementationType": row.technology_type,
                 **{f: "ACTIVE" for f in ("contentStatus", "deploymentStatus") if f in fields}}
        if row.group == "server" and values.get("serverName"):
            fixed["identifier"] = values["serverName"]
        return fixed

    def respond(self, method, path, body):
        if path == "automated-curation/technology-types/by-name":
            row = BY_TECH[body["filter"]]
            return {"relatedHTTPCode": 200, "element": {"catalogTemplates": [
                {"relatedElement": {"elementHeader": {"guid": row.template_guid}}}]}}
        if path.endswith("catalog-templates/new-element"):
            [row] = [t for t in GENERIC_TEMPLATES if t.template_guid == body["templateGUID"]]
            values = body["placeholderPropertyValues"]
            name = values.get("serverName") or values.get("displayName")
            made = f"{row.technology_type}::{name}"
            if row.group == "resource":
                made = f"{row.technology_type}::{values['namespacePath']}::{values['resourceName']}"
            guid = self.add(row.om_type, {"qualifiedName": made, "displayName": name, **self.fixed(row, values),
                                          **(body.get("replacementProperties") or {})})
            self._name()
            return {"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": guid}
        if "/update-element/" in path:
            [row] = [t for t in GENERIC_TEMPLATES if t.template_guid == path.split("/")[-3]]
            values = body.get("placeholderPropertyValues") or {}
            name = values.get("serverName") or values.get("displayName")
            self.elements[path.rsplit("/", 1)[1]][1].update({**self.fixed(row, values),
                                                             **({"displayName": name} if name else {}),
                                                             **(body.get("properties") or {})})
            return {"class": "VoidResponse", "relatedHTTPCode": 200}
        if "related-elements" in path or "relationships" in path:
            return {"relatedHTTPCode": 200, "elementList": []}
        return None

    async def run(self, command, values, directive="process", remembering=False):
        """remembering: the run already holds the names the last one did, as if its commands had come first."""
        doc = f"## {command}\n" + "".join(f"### {a}\n{v}\n\n" for a, v in values.items())
        if not remembering:
            self.remembered = {}
        [result] = await h.run_doc(self.egeria, doc, directive=directive, remembered=self.remembered)
        return result

    creates = property(lambda self: [c["body"] for c in self.egeria.writes("catalog-templates/new-element")])
    updates = property(lambda self: [c["body"] for c in self.egeria.writes("/update-element/")])


def _required(row, name="trial element"):
    return {a: name if a == row.name_attribute else f"{a} value" for p, a in row.placeholders if p in row.required}


def _old_name(row, name="trial element"):
    return template_qualified_name(row, {a: {"value": v} for a, v in _required(row, name).items()})


@pytest.mark.asyncio
@ROWS
async def test_a_create_sends_what_was_written(monkeypatch, row):
    store = Store(monkeypatch)
    result = await store.run(row.command, {**_required(row), **WRITTEN, "Status": "ACTIVE"})
    assert result["status"] == "success", result
    [body] = store.creates
    sent = dict(body["replacementProperties"])
    [status] = {"contentStatus", "deploymentStatus", "activityStatus"} & set(sent) or [None]
    if row.om_type in ("DeployedSoftwareComponent", "DeployedAPI", "DeployedAnalyticsModel", "AnalyticsModelRun"):
        assert status is None and "not applied: Status" in json.dumps(result)   # ACTIVE is no activity status
    else:
        assert sent.pop(status) == "ACTIVE"
        assert "not applied" not in json.dumps(result)
    assert sent == {"class": f"{row.om_type}Properties", **SENT}
    assert body["templateGUID"] == row.template_guid
    assert set(body["placeholderPropertyValues"]) == {p for p, _ in row.placeholders}


@pytest.mark.asyncio
@ROWS
async def test_a_create_that_writes_none_of_them_sends_no_properties(monkeypatch, row):
    """The spec defaults (Status ACTIVE, Version Identifier 1.0) are filled in by the parser and must not be sent."""
    store = Store(monkeypatch)
    result = await store.run(row.command, _required(row))
    assert result["status"] == "success", result
    [body] = store.creates
    assert "replacementProperties" not in body
    assert store.elements[_guid(1)][1]["qualifiedName"] == _old_name(row)


def test_a_spec_default_is_not_a_written_property():
    """None of these has a default in the spec today; one added later must still not be sent."""
    attributes = {a: {"value": "x", "is_default": True} for a in ("Category", "Identifier", "URL", "Status")}
    assert written_properties(SERVER_ROW, attributes) == ({}, set())
    attributes["Category"] = {"value": "x"}
    assert written_properties(SERVER_ROW, attributes) == ({"category": "x"}, {"Category"})


@pytest.mark.asyncio
@ROWS
async def test_a_second_run_updates_the_element_and_adds_nothing(monkeypatch, row):
    store = Store(monkeypatch)
    await store.run(row.command, {**_required(row), **WRITTEN})
    result = await store.run(row.command, {**_required(row), **WRITTEN, "Category": "changed"})
    assert result["status"] == "success", result
    assert len(store.creates) == 1 and len(store.elements) == 1
    [update] = store.updates
    assert "qualifiedName" not in update["properties"], "Egeria would take it as a rename"
    assert update["properties"] == {"class": f"{row.om_type}Properties",
                                    **{k: v for k, v in SENT.items() if k != "qualifiedName"}, "category": "changed"}
    assert "keeps its qualified name" not in json.dumps(result)


@pytest.mark.asyncio
@ROWS
@pytest.mark.parametrize("directive", ["validate", "process"])
async def test_an_element_with_the_templates_own_name_is_updated_and_keeps_it(monkeypatch, row, directive):
    store = Store(monkeypatch, (row.om_type, {"qualifiedName": _old_name(row), "displayName": "trial element"}))
    result = await store.run(row.command, {**_required(row), **WRITTEN}, directive)
    assert store.creates == []
    assert len(store.updates) == (1 if directive == "process" else 0)
    assert store.elements[_guid(1)][1]["qualifiedName"] == _old_name(row)
    [words] = [w for w in result["warnings"] if "keeps its qualified name" in w]
    assert _old_name(row) in words and "Trial::one" in words


@pytest.mark.asyncio
@ROWS
async def test_an_element_that_only_has_the_same_display_name_is_left_alone(monkeypatch, row):
    store = Store(monkeypatch, (row.om_type, {"qualifiedName": "Another::one", "displayName": "trial element"}))
    result = await store.run(row.command, {**_required(row), **WRITTEN})
    assert result["status"] == "success", result
    assert len(store.creates) == 1 and store.updates == []
    assert store.elements[_guid(1)][1] == {"qualifiedName": "Another::one", "displayName": "trial element"}


@pytest.mark.asyncio
async def test_a_display_name_that_equals_the_written_name_is_not_a_match(monkeypatch):
    store = Store(monkeypatch, ("SoftwareServer", {"qualifiedName": "Another::one", "displayName": "Trial::one"}))
    await store.run(SERVER_ROW.command, {**_required(SERVER_ROW), **WRITTEN})
    assert len(store.creates) == 1 and store.updates == []


@pytest.mark.asyncio
async def test_a_written_name_that_belongs_to_another_type_creates_nothing(monkeypatch):
    store = Store(monkeypatch, ("GlossaryTerm", {"qualifiedName": "Trial::one", "displayName": "a term"}))
    result = await store.run(SERVER_ROW.command, {**_required(SERVER_ROW), **WRITTEN})
    assert result["status"] == "failure"
    assert "already belongs to a GlossaryTerm element" in json.dumps(result)
    assert store.creates == [] and store.updates == []


@pytest.mark.asyncio
async def test_a_lookup_that_fails_creates_nothing(monkeypatch):
    from md_processing.v2.asset_maker import AssetMakerProcessor
    monkeypatch.setattr(AssetMakerProcessor, "_lookup_was_unknown", lambda self, name: name == "Trial::one")
    store = Store(monkeypatch)
    result = await store.run(SERVER_ROW.command, {**_required(SERVER_ROW), **WRITTEN})
    assert result["status"] == "failure" and "could not tell" in json.dumps(result)
    assert store.creates == []


@pytest.mark.asyncio
async def test_a_guid_still_finds_the_element_whatever_its_name(monkeypatch):
    store = Store(monkeypatch, ("SoftwareServer", {"qualifiedName": "Another::one", "displayName": "x"}))
    result = await store.run(SERVER_ROW.command, {**_required(SERVER_ROW), **WRITTEN, "GUID": _guid(1)})
    assert store.creates == [] and len(store.updates) == 1
    assert "keeps its qualified name 'Another::one'" in json.dumps(result)


@pytest.mark.asyncio
@pytest.mark.parametrize("merge, expected", [("true", {"owner": "a team", "floor": "2", "kept": "yes"}),
                                             ("false", {"owner": "a team", "floor": "2"})])
async def test_a_second_run_keeps_the_additional_properties_it_does_not_write(monkeypatch, merge, expected):
    """Egeria replaces the map as a whole, even on a merge update."""
    store = Store(monkeypatch, ("SoftwareServer", {"qualifiedName": "Trial::one", "displayName": "x",
                                                   "additionalProperties": {"floor": "1", "kept": "yes"}}))
    result = await store.run(SERVER_ROW.command, {**_required(SERVER_ROW), **WRITTEN, "Merge Update": merge})
    assert store.updates[0]["properties"]["additionalProperties"] == expected
    assert store.updates[0]["mergeUpdate"] is (merge == "true")
    assert ("these stored keys are removed: kept" in json.dumps(result)) is (merge == "false")


@pytest.mark.asyncio
async def test_a_later_command_finds_the_element_by_its_written_name_and_by_its_display_name(monkeypatch):
    store = Store(monkeypatch)
    store.egeria.names = {}                 # Egeria's own lookup finds nothing: only what this run remembers
    store._name = lambda: None
    child = "## Create Data Set Element\n### Display Name\n{n}\n\n### Parent ID\n{p}\n\n" \
            "### Parent Relationship Type Name\nDataSetContent\n\n"
    server = "## Create Software Server Element\n" + "".join(
        f"### {a}\n{v}\n\n" for a, v in {**_required(SERVER_ROW), **WRITTEN}.items())
    results = await h.run_doc(store.egeria, server + child.format(n="first", p="Trial::one")
                              + child.format(n="second", p="trial element"))
    assert [r["status"] for r in results] == ["success"] * 3, results
    assert [b.get("parentGUID") for b in store.creates] == [None, _guid(1), _guid(1)]


STANDBY = {"DataFile": "DRAFT", "SoftwareServer": "STANDBY", "SoftwareServerPlatform": "STANDBY"}


@pytest.mark.asyncio
@ROWS
@pytest.mark.parametrize("verb", ["Update", "Create"])
async def test_an_update_that_leaves_them_out_keeps_what_the_create_stored(monkeypatch, row, verb):
    """The template's own type, status and identifier are laid over the element on every update."""
    store = Store(monkeypatch)
    [status_field] = [f for f in ("contentStatus", "deploymentStatus")
                      if f in PROPERTIES_CLASS_FIELDS[f"{row.om_type}Properties"][1]] or [None]
    written = {**WRITTEN, **({"Status": STANDBY.get(row.om_type, "DRAFT")} if status_field else {})}
    await store.run(row.command, {**_required(row), **written})
    before = dict(store.elements[_guid(1)][1])
    result = await store.run(f"{verb} {row.command.split(' ', 1)[1]}",
                             {**_required(row), "Qualified Name": "Trial::one", "Description": "new"})
    assert result["status"] == "success", result
    assert len(store.updates) == 1 and len(store.creates) == 1
    assert store.elements[_guid(1)][1] == {**before, "class": f"{row.om_type}Properties"}


@pytest.mark.asyncio
async def test_an_identifier_that_is_only_the_servers_name_follows_a_new_name(monkeypatch):
    store = Store(monkeypatch)
    await store.run(SERVER_ROW.command, _required(SERVER_ROW))
    result = await store.run(SERVER_ROW.update_command, {"Server Name": "renamed", "GUID": _guid(1)})
    assert result["status"] == "success", result
    assert "properties" not in store.updates[0]
    assert store.elements[_guid(1)][1]["identifier"] == "renamed"


@pytest.mark.asyncio
async def test_merge_update_false_takes_the_templates_values(monkeypatch):
    store = Store(monkeypatch)
    await store.run(SERVER_ROW.command, {**_required(SERVER_ROW), **WRITTEN})
    await store.run(SERVER_ROW.update_command, {"Server Name": "trial element", "GUID": _guid(1),
                                                "Merge Update": "false"})
    assert "properties" not in store.updates[0]


def _unreadable(monkeypatch, store, after=0):
    """The element is there, but reading it fails once it has been read `after` times."""
    read, reads = store.egeria._async_get_element_by_guid_, []

    async def get_element(guid, *args, **kwargs):
        reads.append(guid)
        return await read(guid) if len(reads) <= after else h.NO_ELEMENTS_FOUND
    store.egeria._async_get_element_by_guid_ = get_element


@pytest.mark.asyncio
async def test_an_update_stops_when_it_cannot_read_what_to_keep(monkeypatch):
    store = Store(monkeypatch, ("SoftwareServer", {"qualifiedName": "Trial::one", "displayName": "x"}))
    _unreadable(monkeypatch, store, after=2)        # the two lookups read it (validate, apply); the update cannot
    result = await store.run(SERVER_ROW.command, {**_required(SERVER_ROW), "Qualified Name": "Trial::one"})
    assert result["status"] == "failure" and "could overwrite values it should keep" in json.dumps(result)
    assert store.updates == [] and store.creates == []


DELETED = pytest.mark.parametrize("values", [{}, WRITTEN], ids=["without a qualified name", "with one"])


@pytest.mark.asyncio
@DELETED
async def test_a_remembered_element_that_was_deleted_is_created_again(monkeypatch, values):
    """The names a run remembers can outlive the element: someone else may delete it while the document runs."""
    store = Store(monkeypatch)
    doc = {**_required(SERVER_ROW), **values}
    await store.run(SERVER_ROW.command, doc)
    store.delete_all()
    result = await store.run(SERVER_ROW.command, doc, remembering=True)
    assert result["status"] == "success", result
    assert len(store.creates) == 2 and store.updates == []
    result = await store.run(SERVER_ROW.command, doc, remembering=True)     # the new one is remembered instead
    assert result["status"] == "success", result
    assert len(store.creates) == 2 and len(store.updates) == 1


@pytest.mark.asyncio
@DELETED
async def test_a_remembered_element_egeria_still_finds_is_not_created_again(monkeypatch, values):
    store = Store(monkeypatch)
    doc = {**_required(SERVER_ROW), **values}
    await store.run(SERVER_ROW.command, doc)
    _unreadable(monkeypatch, store)
    result = await store.run(SERVER_ROW.command, doc, remembering=True)
    assert result["status"] == "failure" and "could not be read" in json.dumps(result)
    assert len(store.creates) == 1 and store.updates == []


@pytest.mark.asyncio
@DELETED
@pytest.mark.parametrize("error", ["Multiple elements found for this name", "503 the server is busy"],
                         ids=["several matches", "failed lookup"])
async def test_a_remembered_element_and_a_lookup_that_cannot_tell_creates_nothing(monkeypatch, values, error):
    store = Store(monkeypatch)
    doc = {**_required(SERVER_ROW), **values}
    await store.run(SERVER_ROW.command, doc)
    store.delete_all()

    async def cannot_tell(*args, **kwargs):
        raise PyegeriaException(response=error)
    store.egeria.__async_get_guid__ = cannot_tell
    for _ in range(2):      # nor on a second try
        result = await store.run(SERVER_ROW.command, doc, remembering=True)
        assert result["status"] == "failure", result
    assert len(store.creates) == 1 and store.updates == []


@pytest.mark.asyncio
@ROWS
@pytest.mark.parametrize("values", [{}, WRITTEN], ids=["without a qualified name", "with one"])
async def test_a_failed_first_lookup_creates_nothing(monkeypatch, row, values):
    store = Store(monkeypatch)

    async def fails(*args, **kwargs):
        raise PyegeriaException(response="503 the server is busy")
    store.egeria.__async_get_guid__ = fails
    result = await store.run(row.command, {**_required(row), **values})
    assert result["status"] == "failure" and "could not tell" in json.dumps(result), result
    assert store.creates == []


@pytest.mark.asyncio
@DELETED
async def test_the_batchs_own_records_never_stand_in_for_egeria(monkeypatch, values):
    """Twice in one document: the first Create's lookup recorded "not found", and the name is also planned. Neither
    may make the second Create go ahead when the element it finds cannot be read."""
    store = Store(monkeypatch)
    _unreadable(monkeypatch, store)
    doc = {**_required(SERVER_ROW), **values}
    text = "".join(f"## {SERVER_ROW.command}\n" + "".join(f"### {a}\n{v}\n\n" for a, v in doc.items()) + "___\n\n"
                   for _ in range(2))
    first, second = await h.run_doc(store.egeria, text)
    assert first["status"] == "success", first
    assert second["status"] == "failure" and "could not be read" in json.dumps(second)
    assert len(store.creates) == 1 and store.updates == []


@pytest.mark.asyncio
@DELETED
async def test_repeats_in_one_document_when_the_later_lookups_fail(monkeypatch, values):
    """The first Create's "not found" is on record; the later ones find it remembered, unreadable, and Egeria's
    lookup now fails. None may fall back on that record."""
    store = Store(monkeypatch)
    _unreadable(monkeypatch, store)
    find = store.egeria.__async_get_guid__

    async def fails_once_created(*args, **kwargs):
        if store.creates:
            raise PyegeriaException(response="503 the server is busy")
        return await find(*args, **kwargs)
    store.egeria.__async_get_guid__ = fails_once_created
    doc = {**_required(SERVER_ROW), **values}
    text = "".join(f"## {SERVER_ROW.command}\n" + "".join(f"### {a}\n{v}\n\n" for a, v in doc.items()) + "___\n\n"
                   for _ in range(3))
    first, *later = await h.run_doc(store.egeria, text)
    assert first["status"] == "success", first
    for result in later:
        assert result["status"] == "failure" and "could not tell" in json.dumps(result)
    assert len(store.creates) == 1 and store.updates == []


@pytest.mark.asyncio
async def test_a_name_this_batch_plans_is_still_looked_up_in_egeria(monkeypatch):
    from md_processing.md_processing_utils.common_md_utils import update_element_dictionary
    from md_processing.v2.asset_maker import AssetMakerProcessor
    from md_processing.v2.extraction import DrECommand
    store = Store(monkeypatch, ("SoftwareServer", {"qualifiedName": "Trial::one", "displayName": "x"}))
    update_element_dictionary("Trial::one", {"guid": _guid(9), "display_name": "x"})       # an older one, deleted
    processor = AssetMakerProcessor(client=store.egeria, context={"planned_elements": {"Trial::one"}},
                                    command=DrECommand(verb="Create", object_type="Software Server Element",
                                                       attributes={}, raw_block=f"## {SERVER_ROW.command}"))
    guid, element = await processor._resolve_and_read("Trial::one", "SoftwareServer")
    assert guid == _guid(1) and element["properties"]["qualifiedName"] == "Trial::one"
    assert processor.context["planned_elements"] == {"Trial::one"}


@pytest.mark.asyncio
@pytest.mark.parametrize("values, name", [(WRITTEN, "Trial::one"), (WRITTEN, _old_name(SERVER_ROW)), ({}, "any")],
                         ids=["by the written name", "by the template's name", "by the display name"])
async def test_an_element_found_but_not_readable_creates_nothing(monkeypatch, values, name):
    store = Store(monkeypatch, ("SoftwareServer", {"qualifiedName": name, "displayName": "trial element"}))
    _unreadable(monkeypatch, store)
    result = await store.run(SERVER_ROW.command, {**_required(SERVER_ROW), **values})
    assert result["status"] == "failure" and "could not be read" in json.dumps(result)
    assert store.creates == [] and store.updates == []


CONNECTED = pytest.mark.parametrize("row", [t for t in GENERIC_TEMPLATES if "networkAddress" in t.required],
                                    ids=[t.technology_type for t in GENERIC_TEMPLATES if "networkAddress" in t.required])


@pytest.mark.asyncio
@CONNECTED
async def test_deep_copy_false_needs_no_network_address(monkeypatch, row):
    store = Store(monkeypatch)
    result = await store.run(row.command, {row.name_attribute: "trial element", "Deep Copy": "False"})
    assert result["status"] == "success", result
    [body] = store.creates
    assert body["deepCopy"] is False and body["placeholderPropertyValues"]["networkAddress"] is None


@pytest.mark.asyncio
@CONNECTED
@pytest.mark.parametrize("extra", [{}, {"Deep Copy": "True"}], ids=["not written", "true"])
async def test_without_deep_copy_false_the_network_address_is_still_required(monkeypatch, row, extra):
    store = Store(monkeypatch)
    result = await store.run(row.command, {row.name_attribute: "trial element", **extra})
    assert result["status"] == "failure" and "'Network Address' must not be blank" in json.dumps(result)
    assert store.creates == []


@pytest.mark.asyncio
async def test_deep_copy_is_sent_only_when_written_and_says_what_it_leaves_out(monkeypatch):
    store = Store(monkeypatch)
    await store.run(SERVER_ROW.command, _required(SERVER_ROW))
    assert "deepCopy" not in store.creates[0]
    result = await store.run(SERVER_ROW.command, {**_required(SERVER_ROW, "second"), "Capability Name": "c",
                                                  "Deep Copy": "False"})
    assert sorted(w.split(": ")[1] for w in result["warnings"] if w.startswith("not applied")) == [
        "Capability Name", "Network Address"]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["Catalog", "Schema", "Table", "Function", "Volume"])
async def test_the_unity_catalog_creates_still_require_a_network_address(monkeypatch, kind):
    store = Store(monkeypatch)
    values = {f"UC {k} Name": k for k in dict.fromkeys(["Catalog", "Schema", kind])}
    result = await store.run(f"Create UC {kind} Element", values)
    assert result["status"] == "failure" and "Missing required attribute: 'Network Address'" in json.dumps(result)
    assert store.creates == []


def test_the_generated_report_shows_the_deployed_implementation_type():
    """The column's key has to be the property's own name, or the column is always blank."""
    from pyegeria.view.base_report_formats import get_report_registry, select_report_spec
    from pyegeria.view.output_formatter import generate_output, populate_common_columns
    element = {"elementHeader": {"guid": _guid(1), "type": {"typeName": "SoftwareServer"}, "origin": {},
                                 "versions": {}},
               "properties": {"qualifiedName": "q", "deployedImplementationType": "Trial Technology"}}
    [name] = [n for n in get_report_registry() if n.startswith("Software-Server-Element-DrE-Advanced")]
    rows = generate_output([element], "q", "SoftwareServer", "DICT", populate_common_columns,
                           columns_struct=select_report_spec(name, "DICT"))
    assert "Trial Technology" in str(rows), rows
