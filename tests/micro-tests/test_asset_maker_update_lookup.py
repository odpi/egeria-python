# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Which element an Update changes: the thirteen generic template Updates and the Update form of the twelve
type-specific commands.

- Only the most exact identifier written is used: GUID, else Qualified Name, else the name (then the path).
- A written GUID or Qualified Name that no element has stops the command, even when the name matches another element.
- A GUID with a Qualified Name that belongs to a different element stops it; one that belongs to no element only
  warns, and the element keeps its name.

The commands go through the real extractor, dispatcher, processor and client; only _async_make_request and the element
lookups are replaced (tests/micro-tests/e64_dre_harness.py). GUIDs are made up. No live server.
"""
import importlib.util
import json
import pathlib

import pytest

from md_processing.md_processing_utils.common_md_utils import clear_element_dictionary
from md_processing.v2.asset_maker import GENERIC_TEMPLATES, TYPE_SPECIFIC_TEMPLATES
from pyegeria.core._exceptions import PyegeriaException
from pyegeria.omvs.automated_curation import AutomatedCuration

_spec = importlib.util.spec_from_file_location("e64_dre_harness",
                                               pathlib.Path(__file__).with_name("e64_dre_harness.py"))
h = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h)

ALL = [*GENERIC_TEMPLATES, *TYPE_SPECIFIC_TEMPLATES]
ROWS = pytest.mark.parametrize("row", ALL, ids=[r.update_command for r in ALL])
SERVER = GENERIC_TEMPLATES[0]
ONE, TWO, ABSENT = (f"5e1ec7ed-0000-4000-8000-0000000000{n}" for n in ("01", "02", "99"))


@pytest.fixture(autouse=True)
def _fresh_element_cache():
    clear_element_dictionary()
    yield
    clear_element_dictionary()


def _egeria(monkeypatch, row, types=None):
    """Two elements of the row's type: ONE ("Trial::one", display name "one") and TWO ("Trial::two", "two"). As in
    Egeria, the lookup by name matches the qualified name or the display name."""
    types = types or {ONE: row.om_type, TWO: row.om_type}
    stored = {ONE: ("Trial::one", "one"), TWO: ("Trial::two", "two")}

    def respond(method, path, body):
        if path.endswith("technology-types/by-name"):
            guid = getattr(row, "template_guid", "7e3a1a7e-0000-4000-8000-0000000e3a10")
            return {"class": "TechnologyTypeReportResponse", "relatedHTTPCode": 200,
                    "element": {"catalogTemplates": [{"relatedElement": {"elementHeader": {"guid": guid}}}]}}
        if "/update-element/" in path:
            return {"class": "VoidResponse", "relatedHTTPCode": 200}
        return None
    names = {name: guid for guid, both in stored.items() for name in both}
    fake = h.FakeEgeria(monkeypatch, names=names, respond=respond)
    monkeypatch.setattr(AutomatedCuration, "check_connection", lambda self: "test")
    fake.automated_curation = fake._wrap(AutomatedCuration(h.SERVER, h.PLATFORM, "user", "pwd"))

    async def get_element(guid, *args, **kwargs):
        if guid not in stored:
            return h.NO_ELEMENTS_FOUND
        qualified_name, display_name = stored[guid]
        return {"elementHeader": {"guid": guid, "type": {"typeName": types[guid]}},
                "properties": {"qualifiedName": qualified_name, "displayName": display_name}}
    fake._async_get_element_by_guid_ = get_element
    return fake


async def _update(fake, row, directive="process", **values):
    values = {a.replace("_", " "): v for a, v in values.items()}
    values = {row.name_attribute if a == "name" else a: v for a, v in values.items()}
    text = f"## {row.update_command}\n" + "".join(f"### {a}\n{v}\n\n" for a, v in values.items())
    [result] = await h.run_doc(fake, text, directive=directive)
    return result, json.dumps(result)


def _updated(fake):
    assert not fake.writes("new-element"), "an Update must never create"
    return [u["path"].rsplit("/", 1)[1] for u in fake.writes("/update-element/")]


@pytest.mark.asyncio
@ROWS
@pytest.mark.parametrize("written, looked_for", [
    ({"Qualified_Name": "Trial::mistyped"}, "Trial::mistyped"),
    ({"Qualified_Name": "one"}, "'one'"),                           # only a display name, not a qualified name
    ({"GUID": ABSENT}, ABSENT),
    ({"GUID": "one"}, "'one'"),                                     # a name is not a GUID
    ({"GUID": ABSENT, "Qualified_Name": "Trial::one"}, ABSENT),     # the less exact one is not tried
], ids=["wrong qualified name", "display name as qualified name", "wrong GUID", "name as GUID",
        "wrong GUID, right qualified name"])
async def test_a_wrong_identifier_never_falls_back_to_the_name(monkeypatch, row, written, looked_for):
    fake = _egeria(monkeypatch, row)
    result, words = await _update(fake, row, name="two", Description="new", **written)
    assert result["status"] == "failure", result
    assert _updated(fake) == []
    assert looked_for in words and "Nothing was sent to Egeria" in words


@pytest.mark.asyncio
@ROWS
@pytest.mark.parametrize("written", [{"GUID": ONE}, {"Qualified_Name": "Trial::one"},
                                     {"GUID": ONE, "Qualified_Name": "Trial::one"}], ids=["GUID", "name", "both"])
async def test_the_exact_identifier_wins_over_the_name(monkeypatch, row, written):
    fake = _egeria(monkeypatch, row)
    result, words = await _update(fake, row, name="two", Description="new", **written)
    assert result["status"] == "success", result
    assert _updated(fake) == [ONE]
    assert "keeps its qualified name" not in words


@pytest.mark.asyncio
@pytest.mark.parametrize("row", TYPE_SPECIFIC_TEMPLATES, ids=[r.update_command for r in TYPE_SPECIFIC_TEMPLATES])
async def test_a_type_specific_update_does_not_look_by_name(monkeypatch, row):
    """Their name attributes are not update attributes (inUpdate false), so the parser drops them."""
    fake = _egeria(monkeypatch, row)
    result, words = await _update(fake, row, name="two", Description="new")
    assert result["status"] == "failure" and _updated(fake) == []
    assert f"{row.name_attribute} is not used to find the element on an Update" in words


@pytest.mark.asyncio
@pytest.mark.parametrize("row", [r for r in TYPE_SPECIFIC_TEMPLATES if r.extra_lookup],
                         ids=[r.update_command for r in TYPE_SPECIFIC_TEMPLATES if r.extra_lookup])
async def test_the_path_is_used_only_when_nothing_more_exact_is_written(monkeypatch, row):
    [path] = row.extra_lookup
    fake = _egeria(monkeypatch, row)
    result, _ = await _update(fake, row, **{path: "two"})
    assert result["status"] == "success" and _updated(fake) == [TWO], result
    for written in ({"GUID": ABSENT}, {"Qualified_Name": "Trial::mistyped"}):
        fake = _egeria(monkeypatch, row)
        result, _ = await _update(fake, row, **{path: "two"}, **written)
        assert result["status"] == "failure" and _updated(fake) == [], result


@pytest.mark.asyncio
@pytest.mark.parametrize("row", GENERIC_TEMPLATES, ids=[r.update_command for r in GENERIC_TEMPLATES])
async def test_with_neither_written_the_name_still_works(monkeypatch, row):
    fake = _egeria(monkeypatch, row)
    result, _ = await _update(fake, row, name="two", Description="new")
    assert result["status"] == "success", result
    assert _updated(fake) == [TWO]


@pytest.mark.asyncio
@ROWS
async def test_a_guid_and_another_elements_name_stop(monkeypatch, row):
    fake = _egeria(monkeypatch, row)
    result, words = await _update(fake, row, name="x", GUID=ONE, Qualified_Name="Trial::two")
    assert result["status"] == "failure", result
    assert _updated(fake) == []
    assert "belongs to a different element" in words and TWO in words


@pytest.mark.asyncio
@ROWS
async def test_a_guid_and_a_name_no_element_has_updates_and_warns(monkeypatch, row):
    fake = _egeria(monkeypatch, row)
    result, words = await _update(fake, row, name="x", GUID=ONE, Qualified_Name="Trial::renamed")
    assert result["status"] == "success", result
    assert _updated(fake) == [ONE]
    assert f"{row.update_command}: the element keeps its qualified name 'Trial::one'" in words
    assert "qualifiedName" not in json.dumps(fake.writes("/update-element/")[0]["body"])


@pytest.mark.asyncio
async def test_a_name_that_is_only_anothers_display_name_belongs_to_no_element(monkeypatch):
    fake = _egeria(monkeypatch, SERVER)
    result, words = await _update(fake, SERVER, name="x", GUID=ONE, Qualified_Name="two")
    assert result["status"] == "success" and _updated(fake) == [ONE]
    assert "keeps its qualified name" in words


@pytest.mark.asyncio
async def test_the_other_owner_may_be_of_any_type(monkeypatch):
    fake = _egeria(monkeypatch, SERVER, types={ONE: SERVER.om_type, TWO: "GlossaryTerm"})
    result, words = await _update(fake, SERVER, name="x", GUID=ONE, Qualified_Name="Trial::two")
    assert result["status"] == "failure" and "belongs to a different element" in words
    assert _updated(fake) == []


@pytest.mark.asyncio
@ROWS
async def test_an_element_of_another_type_is_refused(monkeypatch, row):
    for written in ({"GUID": ONE}, {"Qualified_Name": "Trial::one"}):
        fake = _egeria(monkeypatch, row, types={ONE: "GlossaryTerm", TWO: row.om_type})
        result, words = await _update(fake, row, name="two", **written)
        assert result["status"] == "failure" and "GlossaryTerm" in words, result
        assert _updated(fake) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("written", [{}, {"Qualified_Name": "Trial::one"},
                                     {"GUID": ONE, "Qualified_Name": "Trial::other"}], ids=["name", "qn", "both"])
async def test_a_lookup_that_cannot_tell_sends_nothing(monkeypatch, written):
    fake = _egeria(monkeypatch, SERVER)

    async def ambiguous(*args, **kwargs):
        raise PyegeriaException(response="Multiple elements found for this name")
    fake.__async_get_guid__ = ambiguous
    result, _ = await _update(fake, SERVER, name="two", **written)
    assert result["status"] == "failure", result
    assert _updated(fake) == []


@pytest.mark.asyncio
async def test_validate_says_what_process_will_do(monkeypatch):
    fake = _egeria(monkeypatch, SERVER)
    _, words = await _update(fake, SERVER, "validate", name="two", Qualified_Name="Trial::mistyped")
    assert "Trial::mistyped" in words and "The name is not tried instead" in words
    _, words = await _update(fake, SERVER, "validate", name="x", GUID=ONE, Qualified_Name="Trial::renamed")
    assert "keeps its qualified name 'Trial::one'" in words
    assert not fake.writes("")


ENTITIES = "OMAG-REPOSITORY-HANDLER-404-002 Multiple DataStore entities where found with name two"


@pytest.mark.asyncio
@pytest.mark.parametrize("command", ["create", "update"])
@pytest.mark.parametrize("written", [{}, {"Qualified_Name": "Trial::one"}], ids=["by name", "by qualified name"])
async def test_egerias_own_several_matches_answer_sends_nothing(monkeypatch, command, written):
    """Egeria's 404-002 reaches the lookup as "nothing found" unless it is recorded."""
    fake = _egeria(monkeypatch, SERVER)

    async def several(*args, **kwargs):
        raise PyegeriaException(response=ENTITIES)
    fake.__async_get_guid__ = several
    values = {SERVER.name_attribute: "two", "Network Address": "n", **{a.replace("_", " "): v for a, v in written.items()}}
    heading = SERVER.command if command == "create" else SERVER.update_command
    text = f"## {heading}\n" + "".join(f"### {a}\n{v}\n\n" for a, v in values.items())
    [result] = await h.run_doc(fake, text)
    assert result["status"] == "failure", result
    assert "matches more than one element" in json.dumps(result)
    assert not fake.writes("new-element") and not fake.writes("/update-element/")


@pytest.mark.asyncio
async def test_a_remembered_name_without_a_guid_does_not_loop(monkeypatch):
    from md_processing.md_processing_utils.common_md_utils import update_element_dictionary
    from md_processing.v2.asset_maker import AssetMakerProcessor
    from md_processing.v2.extraction import DrECommand
    fake = _egeria(monkeypatch, SERVER)
    fake.names["gone"] = ABSENT
    update_element_dictionary("gone", {"display_name": "gone"})
    processor = AssetMakerProcessor(client=fake, context={},
                                    command=DrECommand(verb="Create", object_type="Software Server Element",
                                                       attributes={}, raw_block=f"## {SERVER.command}"))
    assert await processor._resolve_and_read("gone", SERVER.om_type) == (ABSENT, None)
