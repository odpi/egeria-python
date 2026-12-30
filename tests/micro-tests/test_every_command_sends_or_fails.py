# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""No Dr.Egeria command reports success without doing its job, and none that adds sends a removal. Every registered command that changes Egeria is run, so a
new command is checked without adding it here. If this fails for yours: a command that can't send its request must raise,
and an attribute that names an element the command needs is `input_required`, or listed in its `required_attributes`."""
import importlib.util
import os
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
_path = Path(__file__).parent / "dre_command_audit.py"
_spec = importlib.util.spec_from_file_location("dre_command_audit", _path)
A = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(A)


@pytest.fixture(scope="module")
def audit(tmp_path_factory):
    """In its own process, because the stand-in Egeria replaces pyegeria's methods."""
    import json
    import subprocess
    import sys
    out = tmp_path_factory.mktemp("audit") / "runs.json"
    done = subprocess.run([sys.executable, str(_path), str(out)], capture_output=True, text=True, timeout=600,
                          cwd=out.parent, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(out.read_text())


def test_the_check_reaches_the_commands(audit):
    """Guards the check itself: it covers many commands, and most of them did send something."""
    commands = {r["command"] for r in audit["runs"]}
    sent = {r["command"] for r in audit["runs"] if r["status"] == "success" and r["writes"]}
    assert len(commands) > 1200 and len(sent) > 1000


def test_success_means_the_right_request_was_sent(audit):
    assert sorted(A.faults(audit["runs"])) == []


def test_every_listed_name_runs_the_command_that_lists_it():
    from md_processing.dr_egeria import setup_dispatcher
    from md_processing.md_processing_utils import md_processing_constants as M
    M.load_commands()
    processors, wrong, seen = setup_dispatcher(None).processors, [], 0
    for command, spec in M.COMMAND_DEFINITIONS["Command Specifications"].items():
        for name in M._parse_alternate_names(spec) if isinstance(spec, dict) else ():
            if name.split()[0] in M.ALL_VERBS:
                seen += 1
                if M.resolve_command_spec(name)[0] != command or processors.get(name) is not processors.get(command):
                    wrong.append((name, command))
    assert seen > 15 and wrong == []


def test_every_command_name_in_a_spec_is_read_as_a_command(audit):
    """A heading whose verb isn't known is read as text, and the command is skipped."""
    from md_processing.md_processing_utils.md_processing_constants import COMMAND_DEFINITIONS
    specs = COMMAND_DEFINITIONS["Command Specifications"]
    assert [name for name, _ in audit["unread"] if name in specs] == []


def test_a_detach_by_the_links_guid_needs_no_names(audit):
    by_guid = {r["spec"] for r in audit["runs"] if r["case"] == "relationship GUID only" and r["status"] == "success"
               and any(A.LINK_GUID in w for w in r["writes"])}
    assert by_guid == {"Link Agreement Actor", "Link Agreement Item", "Link Cited Document", "Link External Reference",
                       "Link Media Reference", "Link Product Dependency"}


def test_the_templates_show_what_is_required():
    """Each template, basic ones too, has every required attribute of its command, and says it is required."""
    from md_processing.md_processing_utils.md_processing_constants import COMMAND_DEFINITIONS
    wrong, seen = [], 0
    for command, spec in COMMAND_DEFINITIONS["Command Specifications"].items():
        for template in Path(__file__).parents[2].glob(f"sample-data/templates/*/*/{command.replace(' ', '_')}.md"):
            text, seen = template.read_text(encoding="utf-8"), seen + 1
            for name, details in A.attributes_of(spec if isinstance(spec, dict) else {}).items():
                shown = re.search(rf"^### {re.escape(name)}\n>\t\*\*Input Required\*\*: (\w+)", text, re.M)
                required = bool(details.get("input_required"))
                if (required and not shown) or (shown and (shown.group(1) == "True") != required):
                    wrong.append((template.parent.parent.name, command, name))
    assert seen > 500 and wrong == []


@pytest.mark.parametrize("command, writes, wrong", [
    ("Link X", ["POST a/1/b/2/detach"], True), ("Add X", ["POST a/1/x/remove"], True),
    ("Attach X", ["POST a/1/x/remove?for=1"], True), ("Classify X", ["POST a/1/x/remove"], True),
    ("Create X", ["POST a/1/delete"], True), ("Create X", ["POST a", "POST a/1/x/remove"], False),
    ("Setup X", ["POST a/clear-value/p"], True), ("Link X", ["POST a/1/b/2/attach"], False),
    ("Detach X", ["POST a/1/b/2/attach"], True), ("Declassify X", ["POST a/1/x"], True),
    ("Remove X", ["POST a/1/x/remove"], False), ("Unlink X", ["POST a/1/b/2/detach-all"], False)])
def test_an_add_must_not_remove_and_a_remove_must(command, writes, wrong):
    found = list(A.faults([{"command": command, "case": "all given", "status": "success", "writes": writes}]))
    assert bool(found) == wrong


@pytest.mark.parametrize("run, wrong", [
    ({"case": "all given", "writes": []}, "sent nothing"),
    ({"case": "blank End", "writes": ["POST a/None/b/1/attach"]}, "None"),
    ({"case": "blank End", "writes": ["POST a/clear-value/p?preferredValue=None&typeName=T"]}, "None"),
    ({"case": "refused by Egeria", "writes": ["POST a/1/attach"]}, "refused"),
    ({"case": "all given", "writes": ["POST a/1/attach"]}, None)])
def test_what_counts_as_a_fault(run, wrong):
    found = list(A.faults([{"command": "Link X", "status": "success", **run}]))
    assert (found == []) if wrong is None else re.search(wrong, found[0][2])
