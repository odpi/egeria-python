# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Each Dr.Egeria document looks up the items it names for itself.

Within a document, a command finds what an earlier command made without asking Egeria. The next document asks Egeria.
Documents go through the real extractor, dispatcher, processors and LocationArena client. GUIDs are made up. No live
server.
"""
import asyncio
import importlib.util
import pathlib
import threading

import pytest

from md_processing.dr_egeria import process_md_file_v2
from md_processing.md_processing_utils import common_md_utils as utils
from md_processing.v2.dispatcher import V2Dispatcher
from pyegeria.omvs.location_arena import LocationArena

_spec = importlib.util.spec_from_file_location("e64_dre_harness",
                                               pathlib.Path(__file__).with_name("e64_dre_harness.py"))
h = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h)

NAME = "Location::hall"
CREATE = f"## Create Location\n### Display Name\nHall\n### Qualified Name\n{NAME}\n\n___\n\n"
CLASSIFY = f"## Classify Location as Cyber Location\n### Location\n{NAME}\n### Location Network Address\n10.0.0.1\n\n___\n\n"


def _guid(n):
    return f"10c00000-0000-4000-8000-{n:012d}"


@pytest.fixture(autouse=True)
def _nothing_remembered():
    utils.clear_element_dictionary()
    yield
    utils.clear_element_dictionary()


def _egeria(monkeypatch, makes, holds=None):
    """A pretend Egeria: a create answers with the GUID `makes`; NAME is the element `holds`, if any.
    `asked` lists the names it was asked for."""
    fake = h.FakeEgeria(monkeypatch, names={NAME: holds} if holds else {},
                        respond=lambda *_: {"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": makes})
    monkeypatch.setattr(LocationArena, "check_connection", lambda self: "test")
    arena = fake._wrap(LocationArena(h.SERVER, h.PLATFORM, "user", "pwd"))
    for name in dir(arena):
        if name.startswith("_async_") and "location" in name:
            setattr(fake, name, getattr(arena, name))
    fake.asked, lookup = [], fake.__async_get_guid__

    async def get_guid(qualified_name=None, **kwargs):
        fake.asked.append(qualified_name)
        return await lookup(qualified_name=qualified_name, **kwargs)
    fake.__async_get_guid__ = get_guid
    return fake


def _classified(fake):
    """The GUIDs of the locations it was asked to classify."""
    return [c["path"].split("/locations/")[1].split("/")[0] for c in fake.writes("/cyber-location")]


def _succeeded(results):
    assert results and all(r["status"] == "success" for r in results), results


@pytest.mark.asyncio
async def test_a_later_command_finds_what_an_earlier_one_made_without_asking_egeria(monkeypatch):
    fake, dispatch, asked = _egeria(monkeypatch, _guid(1)), V2Dispatcher.dispatch, []

    async def counted(self, command, context=None):
        asked.append(len(fake.asked))
        return await dispatch(self, command, context)
    monkeypatch.setattr(V2Dispatcher, "dispatch", counted)
    _succeeded(await h.run_doc(fake, CREATE + CLASSIFY))
    assert _classified(fake) == [_guid(1)]
    assert len(asked) == 2 and asked[1] == len(fake.asked), "the second command asked Egeria"


@pytest.mark.asyncio
async def test_the_next_document_asks_egeria(monkeypatch):
    first, second = _egeria(monkeypatch, _guid(1)), _egeria(monkeypatch, _guid(9), holds=_guid(2))
    _succeeded(await h.run_doc(first, CREATE))
    _succeeded(await h.run_doc(second, CLASSIFY))
    assert NAME in second.asked and _classified(second) == [_guid(2)]


@pytest.mark.asyncio
async def test_a_name_egeria_does_not_hold_is_not_found(monkeypatch):
    _succeeded(await h.run_doc(_egeria(monkeypatch, _guid(1)), CREATE))
    second = _egeria(monkeypatch, _guid(9))
    [result] = await h.run_doc(second, CLASSIFY)
    assert result["status"] == "failure" and _classified(second) == []


def _pause_after_create(monkeypatch, made, go_on):
    """The run that creates stops after its first command until go_on(); made() says it is there."""
    dispatch = V2Dispatcher.dispatch

    async def dispatch_and_wait(self, command, context=None):
        result = await dispatch(self, command, context)
        if command.verb == "Create":
            made()
            await go_on()
        return result
    monkeypatch.setattr(V2Dispatcher, "dispatch", dispatch_and_wait)


@pytest.mark.asyncio
async def test_documents_that_overlap_as_tasks_keep_their_own_names(monkeypatch):
    first, second = _egeria(monkeypatch, _guid(1)), _egeria(monkeypatch, _guid(9), holds=_guid(2))
    made, go_on = asyncio.Event(), asyncio.Event()
    _pause_after_create(monkeypatch, made.set, go_on.wait)
    running = asyncio.create_task(h.run_doc(first, CREATE + CLASSIFY))
    await asyncio.wait_for(made.wait(), 30)
    _succeeded(await h.run_doc(second, CLASSIFY))
    go_on.set()
    _succeeded(await running)
    assert _classified(second) == [_guid(2)]
    assert _classified(first) == [_guid(1)], "the other run's end must not empty this one's list"


def test_documents_that_overlap_in_threads_keep_their_own_names(monkeypatch):
    first, second = _egeria(monkeypatch, _guid(1)), _egeria(monkeypatch, _guid(9), holds=_guid(2))
    made, go_on, results = threading.Event(), threading.Event(), []

    async def wait():
        assert go_on.wait(30)
    _pause_after_create(monkeypatch, made.set, wait)
    other = threading.Thread(target=lambda: results.extend(asyncio.run(h.run_doc(first, CREATE + CLASSIFY))),
                             daemon=True)
    other.start()
    try:
        assert made.wait(30)
        _succeeded(asyncio.run(h.run_doc(second, CLASSIFY)))
    finally:
        go_on.set()
        other.join(30)
    _succeeded(results)
    assert _classified(second) == [_guid(2)] and _classified(first) == [_guid(1)]


@pytest.mark.asyncio
async def test_the_names_are_dropped_after_an_error(monkeypatch):
    seen = []

    async def fails(self, command, context=None):
        utils.update_element_dictionary(NAME, {"guid": _guid(1), "display_name": "Hall"})
        seen.append(utils.is_present(NAME))
        raise RuntimeError("stopped")
    with monkeypatch.context() as patch:
        patch.setattr(V2Dispatcher, "dispatch", fails)
        with pytest.raises(RuntimeError, match="stopped"):
            await h.run_doc(_egeria(monkeypatch, _guid(1)), CREATE)
    assert seen == [True] and not utils.is_present(NAME)
    second = _egeria(monkeypatch, _guid(9), holds=_guid(2))
    _succeeded(await h.run_doc(second, CLASSIFY))
    assert _classified(second) == [_guid(2)]


@pytest.mark.asyncio
async def test_a_run_neither_sees_nor_changes_what_is_remembered_outside_it(monkeypatch):
    outside = {"guid": _guid(7), "display_name": "Hall"}
    utils.update_element_dictionary(NAME, outside)
    fake = _egeria(monkeypatch, _guid(9), holds=_guid(2))
    _succeeded(await h.run_doc(fake, CLASSIFY))
    assert _classified(fake) == [_guid(2)]
    assert utils.get_element_dictionary() == {NAME: outside}


def test_every_function_uses_the_runs_own_list():
    utils.update_element_dictionary("outside", {"guid": _guid(7), "display_name": "Outside"})
    with utils.run_elements():
        assert utils.get_element_dictionary() == {} and not utils.is_present("outside")
        entry = {"guid": _guid(1), "display_name": "Hall"}
        utils.update_element_dictionary(NAME, entry)
        assert utils.is_present("Hall") and utils.find_key_with_value(_guid(1)) == NAME
        assert utils.find_key_with_value("Outside") is None
        assert utils.forget_element(_guid(7)) == {}
        assert utils.forget_element(_guid(1)) == {NAME: entry} and not utils.is_present(NAME)
        utils.update_element_dictionary(NAME, entry)
        with utils.run_elements():
            assert not utils.is_present(NAME)
        assert utils.is_present(NAME)
        utils.clear_element_dictionary()
        assert utils.get_element_dictionary() == {}
    assert utils.is_present("outside") and not utils.is_present(NAME)


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("EGERIA_ROOT_PATH", str(tmp_path))
    monkeypatch.setattr("md_processing.dr_egeria.EGERIA_ROOT_PATH", str(tmp_path))
    monkeypatch.setattr("md_processing.dr_egeria.EGERIA_OUTBOX_PATH", "outbox")
    path = tmp_path / "documents"
    path.mkdir()
    (path / "1-create.md").write_text(CREATE)
    (path / "2-classify.md").write_text(CLASSIFY)
    return path


@pytest.mark.asyncio
async def test_the_second_file_of_a_folder_asks_egeria_for_what_the_first_made(monkeypatch, folder):
    fake, dispatch, asked = _egeria(monkeypatch, _guid(1)), V2Dispatcher.dispatch, []

    async def store_what_is_made(self, command, context=None):
        if command.verb == "Classify":
            asked.append(len(fake.asked))
        result = await dispatch(self, command, context)
        if command.verb == "Create":
            fake.names[NAME] = _guid(1)
        return result
    monkeypatch.setattr(V2Dispatcher, "dispatch", store_what_is_made)
    assert await process_md_file_v2(str(folder), "", "process", fake) == 0
    assert _classified(fake) == [_guid(1)]
    assert len(asked) == 1 and NAME in fake.asked[asked[0]:]


def test_each_file_of_a_folder_asks_egeria_as_its_own_user(monkeypatch, folder):
    from click.testing import CliRunner
    from commands.cat.dr_egeria_folder import dr_egeria_folder
    (folder / "_batch.json").write_text('{"files": [{"file": "1-create.md", "userid": "one"}, '
                                        '{"file": "2-classify.md", "userid": "two"}]}')
    people = {"one": _egeria(monkeypatch, _guid(1)), "two": _egeria(monkeypatch, _guid(9), holds=_guid(2))}
    for fake in people.values():
        fake.create_egeria_bearer_token = lambda *args: None
    monkeypatch.setattr("pyegeria.EgeriaTech", lambda server, url, user, pwd: people[user])
    result = CliRunner().invoke(dr_egeria_folder, [str(folder), "--process", "--userid", "one", "--user_pass", "x"])
    assert result.exception is None or isinstance(result.exception, SystemExit), result.output
    assert len(people["one"].writes("location-arena/locations")) == 1 and _classified(people["one"]) == []
    assert NAME in people["two"].asked and _classified(people["two"]) == [_guid(2)]
