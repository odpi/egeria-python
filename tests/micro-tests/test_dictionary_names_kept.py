# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""The names in a dictionary are shown as stored in the documents Dr.Egeria reads back (MD and FORM).

They used to be turned into titles: `checkRound` was written back as `Check Round`, so copying the table into a
command added a second name beside the first. REPORT is only read by people, and keeps the titles. No live server.
"""
import importlib.util
import pathlib

import pytest

from md_processing.v2.utils import parse_key_value
from pyegeria.view.output_formatter import make_md_attribute, render_rich_value

_here = pathlib.Path(__file__).parent
_spec = importlib.util.spec_from_file_location(
    "generic_written_properties", _here / "test_asset_maker_generic_template_written_properties.py")
written = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(written)

NAMES = {"checkRound": "1", "owner_id": "a", "guid": "b", "Already Spaced": "c", "lower case": "d", "ALLCAPS": "e",
         "dotted.name": "f"}


@pytest.mark.parametrize("output_format", ["MD", "FORM"])
def test_a_dictionary_reads_back_with_the_same_names(output_format):
    block = make_md_attribute("additionalProperties", NAMES, output_format)
    heading, table = block.split("\n", 1)
    assert heading == "### Additional Properties"
    assert parse_key_value(table) == NAMES


def test_a_nested_dictionary_keeps_its_names_in_md():
    shown = render_rich_value({"checkRound": "1", "innerPart": {"deepName": "x"}}, "MD")
    assert "**checkRound**" in shown and "**innerPart**" in shown and "deepName" in shown


def test_a_report_still_shows_titles():
    assert "| Check Round | 1 |" in render_rich_value({"checkRound": "1"}, "REPORT")
    assert "**Check Round**" in render_rich_value({"checkRound": "1", "inner": {"a": "b"}}, "REPORT")


@pytest.mark.asyncio
async def test_a_create_run_again_from_the_shown_table_adds_no_name(monkeypatch):
    stored = {"checkRound": "1", "checkPurpose": "a check"}
    store = written.Store(monkeypatch, ("SoftwareServer", {
        "qualifiedName": "Trial::one", "displayName": "one", "additionalProperties": dict(stored)}))
    [guid] = store.elements
    result = await store.run("Create Software Server Element", {
        "Server Name": "one", "Network Address": "host:1", "Qualified Name": "Trial::one",
        "Additional Properties": render_rich_value(stored, "MD")})
    assert result["status"] == "success"
    assert list(store.elements) == [guid]
    assert store.elements[guid][1]["additionalProperties"] == stored
