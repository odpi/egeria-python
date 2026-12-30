# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""
Link Associated Skill Set's Actor Name is a reference to an actor. Link Agreement Actor had an attribute of the same
name that is plain text, and definitions are pooled by name with the last file winning, so the actor was never looked
up and the link was sent for actor "None". The agreement's attribute is now Agreement Party Name; Actor Name stays as
its other label.
"""
import importlib.util
from pathlib import Path

import pytest

from md_processing.md_processing_utils.md_processing_constants import get_command_spec, load_commands

pytestmark = pytest.mark.unit
_spec = importlib.util.spec_from_file_location("dre_wire_harness", Path(__file__).parent / "dre_wire_harness.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)

ROLE, SKILLS = "PersonRole::HR", "SkillSet::Data Analysis"
AGREEMENT, PARTY = "Agreement::Supply", "Organization::Coco"


def test_the_loaded_definition_is_a_reference():
    load_commands()
    actor = get_command_spec("Link Associated Skill Set")["attribute_definitions"]["Actor Name"]
    assert (actor["style"], actor["existing_element"]) == ("Reference Name", "Actor")


async def test_skill_set_link_names_both_ends(monkeypatch):
    wire = await H.run_document(monkeypatch, f"""## Link Associated Skill Set

### Actor Name
{ROLE}

### SkillSet Name
{SKILLS}
""", names=(ROLE, SKILLS))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    assert wire.paths() == [f"collection-manager/actors/{H.guid_of(ROLE)}"
                            f"/associated-skill-sets/{H.guid_of(SKILLS)}/attach"]


async def test_an_unknown_actor_is_reported_and_nothing_is_sent(monkeypatch):
    wire = await H.run_document(monkeypatch, f"## Link Associated Skill Set\n\n### Actor Name\nNobody\n\n"
                                             f"### SkillSet Name\n{SKILLS}\n", names=(SKILLS,))
    assert wire.results[0]["status"] == "failure" and "'Nobody'" in wire.results[0]["message"]
    assert wire.writes == []


@pytest.mark.parametrize("label", ["Agreement Party Name", "Actor Name"])
async def test_agreement_actor_sends_the_party_name_under_either_label(monkeypatch, label):
    wire = await H.run_document(monkeypatch, f"""## Link Agreement Actor

### Agreement Name
{AGREEMENT}

### Actors
{PARTY}

### {label}
Supplier
""", names=(AGREEMENT, PARTY))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    assert not wire.results[0].get("warnings")
    links = [w for w in wire.writes if w["body"]["class"] == "NewRelationshipRequestBody"]
    assert len(links) == 1
    assert links[0]["body"]["properties"]["agreementPartyName"] == "Supplier"
