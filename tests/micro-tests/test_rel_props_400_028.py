# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""
Dr.Egeria Link commands send only the properties the relationship's class declares.

Strict Egeria refuses the whole link otherwise (OPEN-METADATA-400-028). A property the document gave and the class
cannot hold is reported "not applied"; when nothing is left, no properties are sent. No live server: a recording
client stands in for the OMVS layer, and each body is checked against PROPERTIES_CLASS_FIELDS.
"""
import re
from pathlib import Path
from typing import Any, cast

import pytest

from md_processing.md_processing_utils.common_md_utils import set_rel_properties
from md_processing.md_processing_utils.properties_class_fields import PROPERTIES_CLASS_FIELDS
from md_processing.md_processing_utils.typed_properties import not_applied_notes
from md_processing.v2.actor_manager import ActorManagerLinkProcessor
from md_processing.v2.extraction import DrECommand
from md_processing.v2.feedback import FeedbackLinkProcessor
from md_processing.v2.governance import GovernanceLinkProcessor
from md_processing.v2.solution_architect import SolutionLinkProcessor

pytestmark = pytest.mark.unit

SUB_CLIENTS = ("actor_manager", "people_organizer", "collection_manager", "classification_manager", "metadata_expert")


class Client:
    def __init__(self, existing=None):
        self.existing, self.calls = existing or [], []

    async def _async_find_relationships_between_elements(self, body):
        return {"relationships": self.existing} if self.existing else "No elements returned"

    def __getattr__(self, name):
        if name in SUB_CLIENTS:
            return self
        if not name.startswith("_async_"):
            raise AttributeError(name)

        async def record(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            return "new-guid"
        return record

    def body(self, name):
        calls = [(args, kwargs) for n, args, kwargs in self.calls if n == name]
        assert len(calls) == 1, f"{name} called {len(calls)} times; calls: {[c[0] for c in self.calls]}"
        args, kwargs = calls[0]
        return kwargs.get("body") or next(a for a in reversed(args) if isinstance(a, dict))


def processor(cls, client, object_type, attributes, spec=None, verb="Link"):
    p = cls(client=cast(Any, client), context={},
            command=DrECommand(verb=verb, object_type=object_type, attributes={}, raw_block=f"# {verb} {object_type}"))
    p.canonical_object_type = object_type
    if spec:
        p.get_command_spec = lambda: spec

    async def render(guid):
        return f"rendered {guid}"
    p.render_result_markdown = render
    p.parsed_output = {"qualified_name": f"{object_type}::test", "attributes": attributes}
    return p


def v(value):
    return {"value": value}


def check_declared(body):
    """The properties sent, after checking every key against the class's declared ones."""
    props = body.get("properties")
    if props is None:
        return {}
    declared = PROPERTIES_CLASS_FIELDS[props["class"]][1]
    assert [k for k in props if k != "class" and k not in declared] == [], props
    return props


ROLE = {"Person Role": {"guid": "role"}, "Person": {"guid": "person"}}
SCOPE = {"Scope Element": {"guid": "scope"}, "Assigned Actor": {"guid": "actor"}}


@pytest.mark.asyncio
async def test_assignment_scope_drops_label_and_says_so():
    client, attributes = Client(), {**SCOPE, "Label": v("leads"), "Description": v("why")}
    p = processor(ActorManagerLinkProcessor, client, "Assignment Scope", attributes)
    p.egeria_type_name = "AssignmentScope"
    await p.apply_changes()
    props = check_declared(client.body("_async_link_assignment_scope"))
    assert props["description"] == "why" and "label" not in props
    assert not_applied_notes(attributes) == ["not applied: Label: AssignmentScopeProperties has no label property"]


@pytest.mark.asyncio
async def test_role_appointment_with_nothing_it_can_hold_sends_only_the_class():
    client, attributes = Client(), {**ROLE, "Link Label": v("CDO"), "Description": v("appointed")}
    p = processor(ActorManagerLinkProcessor, client, "Person Role Appointment", attributes)
    p.egeria_type_name = "PersonRoleAppointment"
    await p.apply_changes()
    # Egeria refuses this link with no properties object at all (OMAG-COMMON-400-029)
    assert client.body("_async_link_person_role_to_profile")["properties"] == {"class": "PersonRoleAppointmentProperties"}
    assert sorted(not_applied_notes(attributes)) == [
        "not applied: Description: PersonRoleAppointmentProperties has no description property",
        "not applied: Link Label: PersonRoleAppointmentProperties has no label property"]


@pytest.mark.asyncio
@pytest.mark.parametrize("command", ["Blueprint Child", "Solution Component to Blueprint", "Actor to Blueprint"])
async def test_blueprint_links_carry_the_description_as_the_rationale(command):
    client = Client()
    attributes = {"Blueprint": {"guid": "bp"}, "Element": {"guid": "el"}, "Description": v("part of it")}
    spec = {"OM_TYPE": "CollectionMembership", "custom_attributes": ["Blueprint", "Element"]}
    await processor(SolutionLinkProcessor, client, command, attributes, spec).apply_changes()
    props = check_declared(client.body("_async_add_to_collection"))
    assert props["membershipRationale"] == "part of it" and "description" not in props
    assert not_applied_notes(attributes) == []     # nothing was lost, so nothing is reported


@pytest.mark.asyncio
async def test_blueprint_link_reports_a_description_the_rationale_displaced_and_a_label():
    client = Client()
    attributes = {"Blueprint": {"guid": "bp"}, "Element": {"guid": "el"}, "Description": v("d"),
                  "Membership Rationale": v("r"), "Label": v("l")}
    spec = {"OM_TYPE": "CollectionMembership", "custom_attributes": ["Blueprint", "Element"]}
    await processor(SolutionLinkProcessor, client, "Blueprint Child", attributes, spec).apply_changes()
    assert check_declared(client.body("_async_add_to_collection"))["membershipRationale"] == "r"
    assert sorted(not_applied_notes(attributes)) == [
        "not applied: Description: CollectionMembershipProperties has no description property",
        "not applied: Label: CollectionMembershipProperties has no label property"]


@pytest.mark.asyncio
async def test_solution_design_keeps_its_label():
    client = Client()
    attributes = {"Design": {"guid": "d"}, "Element": {"guid": "el"}, "Label": v("realizes")}
    spec = {"OM_TYPE": "SolutionDesign", "custom_attributes": ["Design", "Element"]}
    await processor(SolutionLinkProcessor, client, "Solution Design", attributes, spec).apply_changes()
    assert check_declared(client.body("_async_link_solution_design"))["label"] == "realizes"
    assert not_applied_notes(attributes) == []


def external(**extra):
    return {"Referenceable Element": {"guid": "element"}, "External Reference": {"guid": "ref"}, **extra}


@pytest.mark.asyncio
async def test_external_reference_keeps_label_and_description_and_never_sends_reference_id():
    client, attributes = Client(), external(Label=v("spec"), Description=v("the standard"))
    await processor(FeedbackLinkProcessor, client, "External Reference", attributes).apply_changes()
    props = check_declared(client.body("_async_link_external_reference"))
    assert (props["label"], props["description"]) == ("spec", "the standard") and "referenceId" not in props
    assert not_applied_notes(attributes) == []


@pytest.mark.asyncio
async def test_external_reference_reports_a_given_reference_id():
    client, attributes = Client(), external(**{"Label": v("spec"), "Reference Id": v("R1")})
    await processor(FeedbackLinkProcessor, client, "External Reference", attributes).apply_changes()
    check_declared(client.body("_async_link_external_reference"))
    assert not_applied_notes(attributes) == [
        "not applied: Reference Id: ExternalReferenceLinkProperties has no referenceId property"]


def stored(props):
    return {"relationshipGUID": "existing", "elementGUIDAtEnd1": "element", "elementGUIDAtEnd2": "ref",
            "relationshipProperties": {"propertyValueMap": {
                k: {"class": "PrimitiveTypePropertyValue", "typeName": "string", "primitiveValue": val}
                for k, val in props.items()}}}


@pytest.mark.asyncio
@pytest.mark.parametrize("attributes, existing", [
    (external(Label=v("spec")), {"label": "spec"}),
    (external(), {}),
], ids=["labelled", "bare"])
async def test_rerunning_an_external_reference_does_not_add_a_second_link(attributes, existing):
    client = Client([stored(existing)])
    await processor(FeedbackLinkProcessor, client, "External Reference", attributes).apply_changes()
    assert not [c for c in client.calls if c[0] == "_async_link_external_reference"]


@pytest.mark.asyncio
async def test_governed_by_keeps_label_and_description():
    client = Client()
    attributes = {"Referenceable": {"guid": "element"}, "Governance Definition": {"guid": "rule"},
                  "Label": v("l"), "Description": v("d")}
    await processor(GovernanceLinkProcessor, client, "Governed By", attributes, {"OM_TYPE": "GovernedBy"}).apply_changes()
    props = check_declared(client.body("_async_attach_governed_by_definition"))
    assert (props["label"], props["description"]) == ("l", "d")
    assert not_applied_notes(attributes) == []


def test_a_class_with_no_label_drops_it_and_an_empty_value_is_not_reported():
    attributes = {"Label": v("x")}
    body = set_rel_properties({"properties": ""}, {"class": "ScopedByProperties", "typeName": "ScopedBy",
                                                   "label": "x", "description": None}, attributes)
    assert body["properties"] == {"class": "ScopedByProperties"}
    assert not_applied_notes(attributes) == ["not applied: Label: ScopedByProperties has no label property"]


def test_no_caller_sends_set_rel_prop_body_unfiltered():
    root = Path(__file__).resolve().parents[2] / "md_processing"
    raw = re.compile(r'(\[.properties.\]\s*=|"properties"\s*:)\s*set_rel_prop_body\(')
    assert [str(f) for f in root.rglob("*.py") if raw.search(f.read_text())] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("object_type, om_type, link, ends", [
    ("Team Role Appointment", "TeamRoleAppointment", "_async_link_team_role_to_profile",
     {"Team Role": {"guid": "role"}, "Team": {"guid": "team"}}),
])
async def test_team_role_appointment_also_sends_its_class(object_type, om_type, link, ends):
    client, attributes = Client(), {**ends, "Description": v("x")}
    p = processor(ActorManagerLinkProcessor, client, object_type, attributes)
    p.egeria_type_name = om_type
    await p.apply_changes()
    assert client.body(link)["properties"] == {"class": f"{om_type}Properties"}
