# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""
Regression tests for ISSUE-76 (PYEGERIA_ISSUES.md): TermRelationshipProcessor
offered several term-to-term relationship types that have never existed as
real Egeria types (TermHASARelationship, TermTYPEDBYRelationship,
TermISATYPEOFRelationship -- confirmed against a live server's
get_all_relationship_defs() and against every open-metadata-types archive
version in odpi/egeria's own history), so every "Link Term-Term
Relationship" command using HASA/TYPED BY/TYPE OF always failed server-side
with a 400.

Worse: apply_changes() caught that failure internally and returned
self.command.raw_block instead of letting it propagate, which defeated
AsyncBaseCommandProcessor.execute()'s own failure reporting -- the batch
summary said "status": "success" for a command that changed nothing.

No live server needed: a fake client stands in for the OMVS layer.
"""
from typing import Any, cast

import httpx
import pytest

from md_processing.dr_egeria import setup_dispatcher
from md_processing.md_processing_utils.md_processing_constants import get_command_spec
from md_processing.v2.extraction import DrECommand, UniversalExtractor
from md_processing.v2.glossary import TermRelationshipProcessor
from pyegeria.core._exceptions import PyegeriaException
from pyegeria.omvs.glossary_manager import GlossaryManager


class _FakeClient:
    def __init__(self, raise_on_add: bool = False):
        self.add_calls = []
        self.remove_calls = []
        self.raise_on_add = raise_on_add

    async def _async_add_relationship_between_terms(self, term1_guid, term2_guid, relationship):
        if self.raise_on_add:
            raise PyegeriaException()
        self.add_calls.append((term1_guid, term2_guid, relationship))

    async def _async_remove_relationship_between_terms(self, term1_guid, term2_guid, relationship):
        self.remove_calls.append((term1_guid, term2_guid, relationship))


def _command(verb: str) -> DrECommand:
    return DrECommand(verb=verb, object_type="Term-Term Relationship", attributes={},
                       raw_block=f"# {verb} Term-Term Relationship")


def _processor(client, verb, relationship_value):
    p = TermRelationshipProcessor(client=cast(Any, client), command=_command(verb), context={})
    p.parsed_output = {
        "qualified_name": "TermRel::test::1",
        "attributes": {
            "Term 1": {"guid": "term-1-guid", "qualified_name": "Term::One"},
            "Term 2": {"guid": "term-2-guid", "qualified_name": "Term::Two"},
            "Relationship Type": {"value": relationship_value},
        },
    }
    return p


@pytest.mark.asyncio
async def test_real_relationship_type_links_successfully():
    client = _FakeClient()
    p = _processor(client, "Link", "Synonym")

    result = await p.apply_changes()

    assert client.add_calls == [("term-1-guid", "term-2-guid", "Synonym")]
    assert "Synonym" in result


@pytest.mark.asyncio
async def test_isa_alias_maps_to_real_isa_relationship_type():
    client = _FakeClient()
    p = _processor(client, "Link", "ISA")

    await p.apply_changes()

    assert client.add_calls == [("term-1-guid", "term-2-guid", "ISARelationship")]


@pytest.mark.asyncio
async def test_obsolete_hasa_type_raises_clear_error_instead_of_hitting_the_server():
    client = _FakeClient()
    p = _processor(client, "Link", "HASA")

    with pytest.raises(ValueError, match="Unknown term relationship type"):
        await p.apply_changes()

    # Never reached the client at all -- caught before the request was built.
    assert client.add_calls == []


@pytest.mark.asyncio
async def test_obsolete_type_of_type_raises_clear_error():
    client = _FakeClient()
    p = _processor(client, "Link", "TYPE OF")

    with pytest.raises(ValueError, match="Unknown term relationship type"):
        await p.apply_changes()


@pytest.mark.asyncio
async def test_server_failure_propagates_instead_of_being_swallowed():
    """The core ISSUE-76 regression: a real PyegeriaException from the client
    must propagate out of apply_changes(), not be caught and turned into a
    quiet self.command.raw_block return -- swallowing it here is exactly
    what let execute() report "status": "success" for a failed link."""
    client = _FakeClient(raise_on_add=True)
    p = _processor(client, "Link", "Synonym")

    with pytest.raises(PyegeriaException):
        await p.apply_changes()


# ---------------------------------------------------------------- MoreDetail and FollowOn (odpi/egeria #9515)

REAL_TYPES = ["Antonym", "FollowOn", "ISARelationship", "MoreDetail", "PreferredTerm", "RelatedTerm",
              "ReplacementTerm", "Synonym"]
REFUSAL = {
    "class": "GUIDResponse", "relatedHTTPCode": 400,
    "exceptionClassName": "org.odpi.openmetadata.frameworks.openmetadata.ffdc.InvalidParameterException",
    "exceptionErrorMessage": "The type name MoreDetail is not recognized",
}


class _Terms:
    """The real GlossaryManager with its HTTP session captured; every term resolves to `guid-of-<name>`."""

    def __init__(self, monkeypatch, reply=None):
        monkeypatch.setattr(GlossaryManager, "check_connection", lambda self: "test")
        self.glossary_manager = GlossaryManager("view-server", "https://localhost:1", "user", token="a-token")
        self.sent = []

        def handler(request):
            self.sent.append((request.method, request.url.path))
            return httpx.Response(200, json=reply or {"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": "g"})

        self.glossary_manager.session = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self._async_add_relationship_between_terms = self.glossary_manager._async_add_relationship_between_terms
        self._async_remove_relationship_between_terms = (
            self.glossary_manager._async_remove_relationship_between_terms)

    async def __async_get_guid__(self, qualified_name=None, display_name=None, **kwargs):
        return f"guid-of-{qualified_name or display_name}"


async def _run(client, relationship, verb="Link"):
    text = (f"\n___\n\n## {verb} Term-Term Relationship\n\n### Term 1\nOverview\n\n### Term 2\nDetails\n\n"
            f"### Relationship Type\n{relationship}\n\n___\n")
    commands = [c for c in UniversalExtractor(text).extract_commands() if c.is_command]
    [result] = await setup_dispatcher(client).dispatch_batch(commands, {"directive": "process"})
    return result


@pytest.mark.asyncio
@pytest.mark.parametrize("relationship", ["MoreDetail", "FollowOn"])
@pytest.mark.parametrize("verb, action", [("Link", ""), ("Detach", "/remove")])
async def test_one_way_links_go_from_term_1_to_term_2(monkeypatch, relationship, verb, action):
    client = _Terms(monkeypatch)

    result = await _run(client, relationship, verb)

    assert result["status"] == "success", result
    assert client.sent == [("POST", "/servers/view-server/api/open-metadata/glossary-manager/glossaries/terms/"
                                    f"guid-of-Overview/relationships/{relationship}/terms/guid-of-Details{action}")]


@pytest.mark.asyncio
async def test_an_egeria_without_the_new_links_gives_a_failure_with_its_reason(monkeypatch):
    client = _Terms(monkeypatch, REFUSAL)

    result = await _run(client, "MoreDetail")

    assert result["status"] == "failure"
    assert REFUSAL["exceptionErrorMessage"] in str(result)


@pytest.mark.asyncio
async def test_a_misspelled_type_in_a_document_is_refused_and_nothing_is_sent(monkeypatch):
    client = _Terms(monkeypatch)

    result = await _run(client, "MoreDetials")

    assert result["status"] == "failure", result
    assert "MoreDetials" in str(result)
    assert client.sent == []


@pytest.mark.asyncio
async def test_the_processor_names_all_eight_types_when_it_refuses_one():
    client = _FakeClient()

    with pytest.raises(ValueError) as refused:
        await _processor(client, "Link", "MoreDetials").apply_changes()

    assert f"Valid types are: {', '.join(REAL_TYPES)} (" in str(refused.value)
    assert client.add_calls == []


def test_the_spec_offers_the_same_types_as_the_processor_and_says_which_way_round():
    [attribute] = [a for a in get_command_spec("Link Term-Term Relationship")["Attributes"]
                   if a["name"] == "Relationship Type"]

    assert sorted(set(attribute["valid_values"]) - {"ISA"}) == REAL_TYPES
    assert "MoreDetail: Term 1 is the summary term and Term 2 goes deeper." in attribute["description"]
    assert "FollowOn: Term 1 introduces the subject and Term 2 is where to learn more." in attribute["description"]
