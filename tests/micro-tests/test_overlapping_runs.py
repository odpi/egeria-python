"""
Dr.Egeria documents can be run at the same time: starting one leaves the command list whole for the others.
"""
import asyncio
import contextlib
import threading

import pytest

from md_processing.dr_egeria import setup_dispatcher
from md_processing.md_processing_utils import compact_loader
from md_processing.md_processing_utils import md_processing_constants as constants
from md_processing.v2.extraction import UniversalExtractor

DOCUMENT = """## Create Glossary
### Display Name
Overlap {n}

___

## Create Project
### Display Name
Overlap {n}

___
"""


class _EmptyEgeria:
    """Egeria holds nothing: every lookup by name answers "not found"."""

    async def __async_get_guid__(self, *args, **kwargs):
        return "No elements found"


@pytest.fixture
def paused_load(monkeypatch):
    """Another run, stopped while it reads the command files. Yields once it is there; lets it finish afterwards."""
    constants.load_commands()
    reading, go_on = threading.Event(), threading.Event()
    real = compact_loader.load_compact_specs_from_dir

    def slow(*args, **kwargs):
        if threading.current_thread().name == "other-run":
            reading.set()
            assert go_on.wait(30)
        return real(*args, **kwargs)

    monkeypatch.setattr(compact_loader, "load_compact_specs_from_dir", slow)
    other = threading.Thread(target=constants.load_commands, name="other-run", daemon=True)

    @contextlib.contextmanager
    def paused():
        other.start()
        assert reading.wait(30)
        try:
            yield
        finally:
            go_on.set()
            other.join(30)
        assert not other.is_alive()

    return paused


def test_the_command_list_is_whole_while_another_run_starts(paused_load):
    specs, names = dict(constants.COMMAND_DEFINITIONS["Command Specifications"]), list(constants.command_list)
    assert len(specs) > 100
    with paused_load():
        assert constants.COMMAND_DEFINITIONS["Command Specifications"] == specs
        assert constants.command_list == names
        assert constants.get_command_spec("Create Glossary")
    assert constants.COMMAND_DEFINITIONS["Command Specifications"] == specs
    assert constants.command_list == names


def _validate(document):
    client = _EmptyEgeria()
    commands = UniversalExtractor(document).extract_commands()
    return asyncio.run(setup_dispatcher(client).dispatch_batch(commands, context={"directive": "validate"}))


def _results(results):
    return [(r["verb"], r["object_type"], r["status"], r.get("message")) for r in results if r.get("is_command", True)]


def test_a_document_runs_the_same_while_another_run_starts(paused_load, monkeypatch):
    commands = UniversalExtractor(DOCUMENT.format(n=1)).extract_commands()
    dispatcher = setup_dispatcher(_EmptyEgeria())

    def run():
        return _results(asyncio.run(dispatcher.dispatch_batch(commands, context={"directive": "validate"})))

    alone = run()
    assert [r[:2] for r in alone] == [("Create", "Glossary"), ("Create", "Project")]
    assert "No specification found" not in str(alone)
    with paused_load():
        assert run() == alone


def test_several_documents_at_once_give_what_each_gives_alone():
    alone = {n: _results(_validate(DOCUMENT.format(n=n))) for n in range(4)}
    together, start = {}, threading.Barrier(4)

    def run(n):
        start.wait(30)
        together[n] = _results(_validate(DOCUMENT.format(n=n)))

    threads = [threading.Thread(target=run, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    assert together == alone
