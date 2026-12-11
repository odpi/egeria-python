"""dr_egeria's exit status says whether the commands succeeded, and curation commands record their Journal Entry.

Before 2026-12-10 dr_egeria exited 0 whatever happened, so a batch runner's "ok" meant only that the process
ended; and all 110 curation commands (Classify/Declassify/Link/...) accepted `### Journal Entry` and dropped it
without a word.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from click.testing import CliRunner

import md_processing.dr_egeria as dre
from md_processing.v2.curation import CurationClassifyProcessor, CurationLinkProcessor
from md_processing.v2.extraction import DrECommand

COMMAND_DOC = """# A test file

## Create Glossary Term

### Display Name
Alpha

### Qualified Name
GlossaryTerm::Test::Alpha
"""


def _result(status, **extra):
    return {"status": status, "verb": "Create", "object_type": "Glossary Term", "message": status,
            "display_name": "Alpha", "qualified_name": "GlossaryTerm::Test::Alpha", "output": "## out", **extra}


@pytest.fixture
def run_file(tmp_path, monkeypatch):
    monkeypatch.setattr(dre, "EGERIA_ROOT_PATH", str(tmp_path))

    async def run(results=None, raises=None, content=COMMAND_DOC, directive="validate", name="doc.md"):
        dispatcher = SimpleNamespace(dispatch_batch=AsyncMock(return_value=results, side_effect=raises))
        monkeypatch.setattr(dre, "setup_dispatcher", lambda client: dispatcher)
        path = tmp_path / name
        if content is not None:
            path.write_text(content)
        return await dre.process_md_file_v2(str(path), "", directive, client=MagicMock())
    return run


async def test_all_commands_succeed_is_0(run_file):
    assert await run_file([_result("success")]) == dre.EXIT_OK


async def test_one_failed_command_is_1(run_file, capsys):
    status = await run_file([_result("success"), _result("failure")])
    assert status == dre.EXIT_COMMANDS_FAILED
    assert "Result: 1 succeeded, 1 failed" in capsys.readouterr().out


async def test_a_command_that_never_ran_is_1(run_file, capsys):
    status = await run_file([_result("deferred", deferred=True)])
    assert status == dre.EXIT_COMMANDS_FAILED
    assert "1 never ran" in capsys.readouterr().out


async def test_process_mode_uses_the_same_codes(run_file):
    assert await run_file([_result("failure")], directive="process") == dre.EXIT_COMMANDS_FAILED
    assert await run_file([_result("success")], directive="process") == dre.EXIT_OK


async def test_a_missing_file_is_2(run_file):
    assert await run_file(content=None, name="missing.md") == dre.EXIT_INPUT_ERROR


async def test_a_file_with_no_commands_is_3(run_file):
    assert await run_file(content="") == dre.EXIT_NO_COMMANDS
    # Prose only: the extractor hands back text blocks, none of them a command.
    prose = [{"is_command": False, "status": "success", "output": "# Just prose", "verb": "", "object_type": ""}]
    assert await run_file(prose, content="# Just prose\n\nNothing to run here.\n") == dre.EXIT_NO_COMMANDS


async def test_a_batch_that_fails_is_4(run_file):
    assert await run_file(raises=RuntimeError("connection refused")) == dre.EXIT_RUN_FAILED


async def test_a_folder_gives_its_worst_file(tmp_path, monkeypatch):
    monkeypatch.setattr(dre, "EGERIA_ROOT_PATH", str(tmp_path))
    folder = tmp_path / "batch"
    folder.mkdir()
    (folder / "a.md").write_text(COMMAND_DOC)
    (folder / "b.md").write_text(COMMAND_DOC)
    answers = iter([[_result("success")], [_result("failure")]])
    dispatcher = SimpleNamespace(dispatch_batch=AsyncMock(side_effect=lambda *a, **k: next(answers)))
    monkeypatch.setattr(dre, "setup_dispatcher", lambda client: dispatcher)
    assert await dre.process_md_file_v2(str(folder), "", "validate", client=MagicMock()) == dre.EXIT_COMMANDS_FAILED


def _cli(monkeypatch, status=None, raises=None):
    import commands.cat.dr_egeria as cli
    monkeypatch.setattr("pyegeria.EgeriaTech", MagicMock())
    monkeypatch.setattr(cli, "resolve_egeria_credentials", lambda u, p: ("someone", "x"))
    monkeypatch.setattr(cli, "process_md_file_v2", AsyncMock(return_value=status, side_effect=raises))
    return CliRunner().invoke(cli.process_markdown_file, ["doc.md", "--validate"])


@pytest.mark.parametrize("status", [dre.EXIT_OK, dre.EXIT_COMMANDS_FAILED, dre.EXIT_INPUT_ERROR,
                                    dre.EXIT_NO_COMMANDS, dre.EXIT_RUN_FAILED])
def test_the_command_line_exits_with_the_status(monkeypatch, status):
    assert _cli(monkeypatch, status=status).exit_code == status


def test_the_command_line_exits_4_when_the_run_raises(monkeypatch):
    assert _cli(monkeypatch, raises=RuntimeError("sign-in failed")).exit_code == dre.EXIT_RUN_FAILED


# --- Journal Entry on curation commands -------------------------------------------------------------------

TARGET = "11111111-2222-4333-8444-555555555555"
QN = "GlossaryTerm::DataFieldNaming::Inpatient"


def _classify(attrs, client=None):
    client = client or AsyncMock()
    client._async_get_element_by_guid_.return_value = {"properties": {"qualifiedName": QN, "displayName": "Inpatient"}}
    client._async_add_journal_entry.return_value = "note-guid"
    cmd = DrECommand(verb="Classify", object_type="Modifier", attributes=attrs, raw_block="## Classify Modifier")
    proc = CurationClassifyProcessor(client, cmd)
    proc.parsed_output = {"attributes": attrs, "valid": True}
    if not proc.get_command_spec().get("OM_TYPE"):
        pytest.skip("Classify Modifier is not in this build's command specs")
    return proc, client


async def test_classify_records_its_journal_entry_on_the_element():
    attrs = {"Target Element": {"value": QN, "guid": TARGET}, "Journal Entry": {"value": "Modifier for Hospital."}}
    proc, client = _classify(attrs)
    await proc.apply_changes()

    client._async_add_journal_entry.assert_called_once()
    args = client._async_add_journal_entry.call_args.args
    assert args[0] == f"{QN}-NoteLog" and args[1] == QN and args[4] == "Modifier for Hospital."
    assert any(r["label"] == "Journal Entry" and r.get("guid") == "note-guid" for r in proc.related_results)


async def test_classify_without_a_journal_entry_writes_no_note():
    proc, client = _classify({"Target Element": {"value": QN, "guid": TARGET}})
    await proc.apply_changes()
    client._async_add_journal_entry.assert_not_called()
    client._async_get_element_by_guid_.assert_not_called()


async def test_a_journal_entry_that_cannot_be_recorded_says_so():
    attrs = {"Target Element": {"value": QN, "guid": TARGET}, "Journal Entry": {"value": "Modifier for Hospital."}}
    client = AsyncMock()
    proc, client = _classify(attrs, client)
    client._async_get_element_by_guid_.return_value = "No elements found"
    await proc.apply_changes()

    client._async_add_journal_entry.assert_not_called()
    failed = [r for r in proc.related_results if r["label"] == "Journal Entry"]
    assert failed and failed[0]["status"] == "failure" and "not recorded" in failed[0]["message"]


async def test_link_records_its_journal_entry_too():
    client = AsyncMock()
    client._async_get_element_by_guid_.return_value = {"properties": {"qualifiedName": QN}}
    client._async_add_journal_entry.return_value = "note-guid"
    attrs = {"Target Element": {"value": QN, "guid": TARGET},
             "Scope Reference": {"value": "Scope", "guid": "66666666-7777-4888-8999-000000000000"},
             "Journal Entry": {"value": "Scoped for the trial."}}
    cmd = DrECommand(verb="Link", object_type="Element To Scope", attributes=attrs, raw_block="## Link Element To Scope")
    proc = CurationLinkProcessor(client, cmd)
    proc.parsed_output = {"attributes": attrs, "valid": True}
    if proc.get_command_spec().get("OM_TYPE") != "ScopedBy":
        pytest.skip("Link Element To Scope is not in this build's command specs")
    await proc.apply_changes()

    client._async_add_journal_entry.assert_called_once()
    assert client._async_add_journal_entry.call_args.args[1] == QN
