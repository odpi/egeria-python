# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""
Validate and process both warn about an attribute the command won't use, and neither fails because of it. Nothing is said
about what is stored, about a default the document didn't give, or on a command that removes something.
"""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

from md_processing.md_processing_utils.attributes_not_applied import note_attributes_not_applied, table
from md_processing.md_processing_utils.md_processing_constants import get_command_spec, load_commands
from md_processing.md_processing_utils.typed_properties import not_applied_notes

pytestmark = pytest.mark.unit
_spec = importlib.util.spec_from_file_location("dre_wire_harness", Path(__file__).parent / "dre_wire_harness.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)

REPO = Path(__file__).resolve().parents[2]
BOTH = pytest.mark.parametrize("directive", ["validate", "process"])


async def _run(monkeypatch, directive, command, *names, **attributes):
    text = f"## {command}\n" + "".join(f"\n### {k.replace('_', ' ')}\n{v}\n" for k, v in attributes.items())
    wire = await H.run_document(monkeypatch, text, names=names, directive=directive)
    result = wire.results[0]
    assert result["status"] == "success", result["message"]
    assert bool(wire.writes) == (directive == "process")
    return wire, [w for w in result.get("warnings") or [] if w.startswith("not applied")], result


@BOTH
async def test_an_attribute_nothing_reads(monkeypatch, directive):
    _, notes, result = await _run(monkeypatch, directive, "Link Semantic Assignment", "E", "T",
                                  Target_Element="E", Glossary_Term="T", Label="means")
    assert notes == ["not applied: Label: Link Semantic Assignment doesn't use it"]
    if directive == "validate":
        assert "| Label | means | ⚠️ Not applied |" in result["output"]


@BOTH
async def test_the_processors_own_words_come_once(monkeypatch, directive):
    _, notes, _ = await _run(monkeypatch, directive, "Create Project", Display_Name="P", Purposes="Learning")
    assert notes == ["not applied: Purposes: Project Purposes was removed (owner's decision, 2026-11-12)"]


@BOTH
async def test_cardinality_without_a_data_structure(monkeypatch, directive):
    _, notes, _ = await _run(monkeypatch, directive, "Create Data Field", Display_Name="F", Minimum_Cardinality="1")
    assert notes == ["not applied: Minimum Cardinality: belongs on the link to a data structure; "
                     "name one in In Data Structure"]


@BOTH
@pytest.mark.parametrize("link", ["In_Data_Structure", "In_Data_Field"])
async def test_cardinality_stored_on_the_link_is_not_reported(monkeypatch, directive, link):
    wire, notes, _ = await _run(monkeypatch, directive, "Create Data Field", "S", Display_Name="F",
                                Minimum_Cardinality="0", Position="3", **{link: "S"})
    assert notes == []
    if directive == "process":
        sent = next(w["body"]["properties"] for w in wire.writes if w["path"].endswith("/attach"))
        assert (str(sent["minCardinality"]), str(sent["position"])) == ("0", "3")


@BOTH
@pytest.mark.parametrize("default, expected", [("Beta", []), ("Gamma", [
    "not applied: Default Member: it must be one of the Members, Values or Value Table values given"])])
async def test_a_default_member_is_stored_on_its_link(monkeypatch, directive, default, expected):
    wire, notes, _ = await _run(monkeypatch, directive, "Create Reference Data Set", Display_Name="S",
                                Values="Alpha\nBeta", Default_Member=default)
    assert notes == expected
    if directive == "process":
        links = [w["body"]["properties"]["isDefaultValue"] for w in wire.writes if w["path"].endswith("/attach")]
        assert links[-1] is (default == "Beta")     # both values get one simulated guid, so only Beta's link is sent


@BOTH
async def test_defaults_and_a_plain_no_are_not_reported(monkeypatch, directive):
    _, notes, _ = await _run(monkeypatch, directive, "Link Semantic Assignment", "E", "T", Target_Element="E",
                             Glossary_Term="T", For_Lineage="False", Label="")
    assert notes == []


@BOTH
async def test_a_removal_has_nothing_to_store(monkeypatch, directive):
    _, notes, _ = await _run(monkeypatch, directive, "Unlink Semantic Assignment", "E", "T", Target_Element="E",
                             Glossary_Term="T", Label="means")
    assert notes == []


@BOTH
async def test_parent_attributes_need_a_parent(monkeypatch, directive):
    _, notes, _ = await _run(monkeypatch, directive, "Create Project", Display_Name="P",
                             Parent_Relationship_Attributes="label: x")
    assert len(notes) == 1 and notes[0].startswith("not applied: Parent Relationship Attributes: ")


def test_a_create_run_again_does_not_report_what_the_first_run_stored():
    """The second run is an Update, which leaves Anchor ID alone; the Create stored it."""
    def notes(command, **options):
        attributes = {n: {"value": "x"} for n in ("Anchor ID", "Glossary Term")}
        note_attributes_not_applied(command, {}, attributes, True, **options)
        return not_applied_notes(attributes)
    update = "Update Solution Component"
    assert any("Anchor ID" in n for n in notes(update))
    again = notes(update, rerun=True)
    assert not any("Anchor ID" in n for n in again)
    assert again == notes("Create Solution Component")


def test_attributes_that_are_used_are_not_listed():
    """Each of these looked unused until the measuring tried another value, another choice or a parent."""
    for command, attribute in (("Create Comment", "Comment Type"), ("Update Comment", "Comment Type"),
                               ("Create Subscription Type", "Monitored Resources"),
                               ("Create Schema Attribute", "Min Cardinality"), ("Create Campaign", "Project Type"),
                               ("Create Reference Data Set", "Default Member"),
                               ("Update Reference Data Set", "Default Member"),
                               ("View Layout Specification", "Layout Profile"),
                               ("View Layout Specification", "Profile Version")):
        assert attribute not in table().get(command, {}), f"{command}: {attribute}"


def test_the_list_names_real_commands_and_attributes():
    load_commands()
    for command, attributes in table().items():
        spec = get_command_spec(command) or get_command_spec(command.replace("Update ", "Create ", 1))
        assert spec, command
        assert not set(attributes) - set(spec["attribute_definitions"]), command


def test_the_list_is_up_to_date():
    """Processes every command, one attribute at a time, against a simulated Egeria. If this fails, run
    `python scripts/gen_attributes_not_applied.py` and review the difference."""
    done = subprocess.run([sys.executable, "scripts/gen_attributes_not_applied.py", "--check"], cwd=REPO,
                          capture_output=True, text=True, errors="replace", timeout=900, stdin=subprocess.DEVNULL, env=dict(os.environ))
    assert done.returncode == 0, "\n".join(x for x in done.stdout.splitlines() if "used" in x)[-3000:] or done.stderr[-3000:]
