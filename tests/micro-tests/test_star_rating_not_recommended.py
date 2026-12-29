# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""
Egeria's lowest StarRating is NOT_RECOMMENDED and its SequencingOrder has CREATION_DATE_OLDEST (Egeria 6d86090ac4).
Our specs said NO_RECOMMENDATION and CREATION_DATA_OLDEST, which Egeria never had. An older document with either gets
the value it meant.
"""
import importlib.util
from pathlib import Path

import pytest

from md_processing.md_processing_utils.md_processing_constants import get_command_spec, load_commands
from md_processing.v2.extraction import UniversalExtractor
from md_processing.v2.parsing import AttributeFirstParser
from pyegeria.core._globals import star_ratings

pytestmark = pytest.mark.unit
_spec = importlib.util.spec_from_file_location("dre_wire_harness", Path(__file__).parent / "dre_wire_harness.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)

EGERIA = {"NOT_RECOMMENDED", "ONE_STAR", "TWO_STARS", "THREE_STARS", "FOUR_STARS", "FIVE_STARS"}
ELEMENT = "DigitalProduct::Orders"


def test_the_spec_and_the_client_list_are_egerias():
    load_commands()
    assert set(get_command_spec("Attach Rating")["attribute_definitions"]["Stars"]["valid_values"]) == EGERIA
    assert set(star_ratings) == EGERIA


@pytest.mark.parametrize("written", ["NOT_RECOMMENDED", "Not Recommended", "NO_RECOMMENDATION", "No Recommendation"])
async def test_the_rating_sent(monkeypatch, written):
    wire = await H.run_document(
        monkeypatch, f"## Attach Rating\n\n### Reviewed Element\n{ELEMENT}\n\n### Stars\n{written}\n", names=(ELEMENT,))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    assert not wire.results[0].get("warnings")
    assert [w["body"]["properties"]["starRating"] for w in wire.writes] == ["NOT_RECOMMENDED"]


@pytest.mark.parametrize("written", ["CREATION_DATE_OLDEST", "CREATION_DATA_OLDEST"])
async def test_the_sort_order(written):
    load_commands()
    command = UniversalExtractor(f"## View Report\n\n### Report Spec\nCollections\n\n"
                                 f"### Output Sort Order\n{written}\n").extract_commands()[0]
    parsed = await AttributeFirstParser(command, client=None, directive="validate").parse()
    assert parsed["attributes"]["Output Sort Order"]["value"] == "CREATION_DATE_OLDEST"
    assert not [w for w in parsed["warnings"] if "Sort Order" in w or "OLDEST" in w]
