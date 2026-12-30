# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""
A link command with an end missing says which one and sends nothing. For these 16 commands the end was optional, so
the request went out with "None" in its path. Each names its ends in `required_attributes`, because the attribute
definitions are shared with commands that can leave them out.
"""
import importlib.util
import re
from pathlib import Path

import pytest

from md_processing.md_processing_utils.md_processing_constants import get_command_spec, load_commands
from md_processing.md_processing_utils.parse_compact_export import expand_command, validate_export

pytestmark = pytest.mark.unit
_spec = importlib.util.spec_from_file_location("dre_wire_harness", Path(__file__).parent / "dre_wire_harness.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)

# command -> (both ends, as the command names them; the path sent, with {0} and {1} for their guids)
LINKS = {
    "Add Member to Collection": (("Collection Id", "Element Id"), "collections/{0}/members/{1}/attach"),
    "Link Data Description": (("Collection Id", "Element Id"), "metadata-elements/{1}/data-descriptions/{0}/attach"),
    "Attach Like": (("Liked Element",), "elements/{0}/likes"),
    "Attach Rating": (("Reviewed Element",), "elements/{0}/ratings"),
    "Attach Tag": (("Tagged Element", "Informal Tag"), "elements/{0}/tags/{1}"),
    "Link Assignment Scope": (("Scope Element", "Assigned Actor"), "elements/{0}/actors/{1}/attach"),
    "Link Associated Skill Set": (("Actor Name", "SkillSet Name"), "actors/{0}/associated-skill-sets/{1}/attach"),
    "Link IT Profile Role Appointment": (("IT Profile Role", "IT Profile"),
                                         "actor-roles/{0}/it-profile-role-appointments/{1}/attach"),
    "Link Person Role Appointment": (("Person Role", "Person"), "actor-roles/{0}/person-role-appointments/{1}/attach"),
    "Link Team Role Appointment": (("Team Role", "Team"), "actor-roles/{0}/team-role-appointments/{1}/attach"),
    "Link Team Leader": (("Team", "Team Leader Role"), "elements/{0}/actors/{1}/attach"),
    "Link Team Membership": (("Team", "Team Member Role"), "elements/{0}/actors/{1}/attach"),
    "Link Team Structure": (("Super Team", "Sub Team"), "actor-profiles/{0}/team-structures/{1}/attach"),
    "Link Digital Subscriber": (("Subscriber Id", "Subscription Id"), "subscribers/{0}/subscriptions/{1}/attach"),
    "Link Semantic Assignment": (("Target Element", "Glossary Term"),
                                 "elements/{0}/semantic-assignment/terms/{1}/attach"),
    "Unlink Semantic Assignment": (("Target Element", "Glossary Term"),
                                   "elements/{0}/semantic-assignment/terms/{1}/detach"),
}
CASES = [(command, end) for command, (ends, _) in LINKS.items() for end in ends]


def _document(command, values):
    stars = "\n### Stars\nFIVE_STARS\n" if command == "Attach Rating" else ""
    return f"## {command}\n" + "".join(f"\n### {name}\n{value}\n" for name, value in values.items()) + stars


@pytest.mark.parametrize("command", LINKS)
async def test_with_both_ends_the_link_is_sent(monkeypatch, command):
    ends, path = LINKS[command]
    wire = await H.run_document(monkeypatch, _document(command, {e: f"QN::{e}" for e in ends}),
                                names=tuple(f"QN::{e}" for e in ends))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    assert len(wire.writes) == 1
    assert path.format(*(H.guid_of(f"QN::{e}") for e in ends)) in wire.paths()[0]


@pytest.mark.parametrize("directive", ["validate", "process"])
@pytest.mark.parametrize("blank", [False, True], ids=["left out", "left blank"])
@pytest.mark.parametrize("command, missing", CASES)
async def test_a_missing_end_is_named_and_nothing_is_sent(monkeypatch, command, missing, blank, directive):
    ends, _ = LINKS[command]
    values = {e: f"QN::{e}" for e in ends if e != missing}
    if blank:
        values[missing] = ""
    if not values:
        values["Description"] = "no end at all"
    wire = await H.run_document(monkeypatch, _document(command, values), names=tuple(f"QN::{e}" for e in ends),
                                directive=directive)
    assert wire.results[0]["status"] == "failure"
    assert f"'{missing}'" in wire.results[0]["message"]
    assert wire.writes == []


def test_sharing_commands_are_unchanged():
    load_commands()
    for command, attribute in (("Create Glossary Term", "Glossary Term"), ("Create Collection", "Glossary Term"),
                               ("Attach Collection to Resource", "Collection Id")):
        assert get_command_spec(command)["attribute_definitions"][attribute]["input_required"] is False


def test_required_attributes_marks_only_that_command():
    definitions = {"End": {"variable_name": "end", "input_required": False}}
    expanded = expand_command({"custom_attributes": ["End"], "required_attributes": ["End"]}, {}, definitions)
    assert expanded["all_attributes"][0]["input_required"] is True
    assert definitions["End"]["input_required"] is False


def test_a_required_name_the_command_does_not_have_is_an_issue():
    issues = validate_export({"attribute_definitions": {"End": {"variable_name": "end"}}, "bundles": {},
                              "commands": {"Link X": {"custom_attributes": ["End"], "required_attributes": ["Ned"]}}})
    assert [i for i in issues if re.search("Link X.*'Ned'", i)]


@pytest.mark.parametrize("command", ["Attach Tag", "Link Tag", "Detach Tag"])
@pytest.mark.parametrize("tag, element", [("Tag ID", "Element Name"), ("Tag Id", "Element Id")])
async def test_the_older_tag_labels_still_name_the_ends(monkeypatch, command, tag, element):
    wire = await H.run_document(monkeypatch, _document(command, {tag: "QN::T", element: "QN::E"}),
                                names=("QN::T", "QN::E"))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    assert f"elements/{H.guid_of('QN::E')}/tags/{H.guid_of('QN::T')}" in wire.paths()[0]
