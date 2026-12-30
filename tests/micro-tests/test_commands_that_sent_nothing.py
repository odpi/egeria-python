# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Attach Comment, Assign Data Value Specification and Detach First Process Step never did their job. The first two
gave no sign of it."""
import importlib.util
from pathlib import Path

import pytest

from md_processing.v2.extraction import UniversalExtractor
from pyegeria.core._exceptions import PyegeriaException

pytestmark = pytest.mark.unit
_spec = importlib.util.spec_from_file_location("dre_wire_harness", Path(__file__).parent / "dre_wire_harness.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)
A, B = "QN::A", "QN::B"


def _document(command, **values):
    return f"## {command}\n" + "".join(f"\n### {n.replace('_', ' ')}\n{v}\n" for n, v in values.items())


def _comment(**properties):
    """An answer as Egeria gives it: the text is under `properties`, not at the top."""
    return {"/comments/": {"class": "OpenMetadataRootElementResponse", "relatedHTTPCode": 200, "element": {
        "class": "OpenMetadataRootElement", "elementHeader": {"guid": H.guid_of(B), "type": {"typeName": "Comment"}},
        "properties": {"class": "CommentProperties", **properties}}}}


async def test_attach_comment_copies_the_text_of_an_existing_comment(monkeypatch):
    wire = await H.run_document(monkeypatch, _document("Attach Comment", Commented_On_Element=A, Comment=B), (A, B),
                                reads=_comment(description="It works.", commentType="ANSWER"))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    (write,) = wire.writes
    assert write["path"].startswith(f"feedback-manager/elements/{H.guid_of(A)}/comments")
    assert (write["body"]["properties"]["description"], write["body"]["properties"]["commentType"]) == \
        ("It works.", "ANSWER")


@pytest.mark.parametrize("values, reads, words", [
    ({}, None, "'Comment'"), ({"Comment": ""}, None, "'Comment'"), ({"Comment": B}, _comment(), "no text")])
async def test_attach_comment_without_a_text_fails(monkeypatch, values, reads, words):
    wire = await H.run_document(monkeypatch, _document("Attach Comment", Commented_On_Element=A, **values), (A, B),
                                reads=reads)
    assert wire.results[0]["status"] == "failure" and words in wire.results[0]["message"]
    assert wire.writes == []


@pytest.mark.parametrize("verb, end", [("Assign", "attach"), ("Link", "attach"), ("Attach", "attach"),
                                       ("Detach", "detach"), ("Unlink", "detach")])
async def test_assign_data_value_specification_is_a_command(monkeypatch, verb, end):
    text = _document(f"{verb} Data Value Specification", Data_Value_Specification=A, Element_Id=B)
    wire = await H.run_document(monkeypatch, text, (A, B))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    (write,) = wire.writes
    assert H.guid_of(A) in write["path"] and H.guid_of(B) in write["path"] and write["path"].endswith(end)


@pytest.mark.parametrize("line", ["Assign owners to the data", "## Assign an owner", "Assign Data Value Specification to all"])
def test_other_text_that_starts_with_assign_stays_text(line):
    assert [c for c in UniversalExtractor(line + "\n").extract_commands() if c.is_command] == []


@pytest.mark.parametrize("verb", ["Assign", "Detach"])
async def test_data_value_specification_refused_by_egeria_is_a_failure(monkeypatch, verb):
    """The error was logged, and the command reported success."""
    from pyegeria.omvs.data_designer import DataDesigner

    async def refuse(self, *args, **kwargs):
        raise PyegeriaException(context={"issue": "Egeria refused it"})
    for method in ("_async_link_data_value_assignment", "_async_detach_data_value_assignment"):
        monkeypatch.setattr(DataDesigner, method, refuse)
    text = _document(f"{verb} Data Value Specification", Data_Value_Specification=A, Element_Id=B)
    wire = await H.run_document(monkeypatch, text, (A, B))
    assert wire.results[0]["status"] == "failure"


async def test_detach_first_process_step_names_both_ends(monkeypatch):
    text = _document("Detach First Process Step", Governance_Action_Process=A, Governance_Action_Process_Step=B)
    wire = await H.run_document(monkeypatch, text, (A, B))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    assert wire.paths() == [f"action-author/governance-action-processes/{H.guid_of(A)}/first-process-step/"
                            f"{H.guid_of(B)}/detach"]
