"""Dr.Egeria re-run of an existing Glossary Term: no slow reads, no writes that change nothing, and an outcome.

The as-is term is a real `_async_get_term_by_guid` response from Egeria b8c8bc6396 (see
tests/fixtures/dr-egeria/glossary_term_real_shape_2026_12_10.SOURCE.md). On that platform the
CollectionMembership relationship read took 5.2 s (it returns every member of each collection) against
0.05 s for the term fetch, and a re-run made it twice per term.
"""
import copy
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from md_processing.v2.curation import CurationClassifyProcessor
from md_processing.v2.extraction import DrECommand
from md_processing.v2.glossary import TermProcessor

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "dr-egeria" / "glossary_term_real_shape_2026_12_10.json"
REAL = json.loads(FIXTURE.read_text())
TERM = REAL["term"]
TERM_GUID = TERM["elementHeader"]["guid"]
PROPS = TERM["properties"]
COLLECTIONS = {m["relatedElement"]["properties"]["qualifiedName"]: m["relatedElement"]["elementHeader"]["guid"]
               for m in TERM["memberOfCollections"]}
GLOSSARY_GUID = COLLECTIONS["Glossary::DataFieldNaming"]
FOLDER_GUID = COLLECTIONS["CollectionFolder::DataFieldNaming:CommonClassWords"]
OTHER_FOLDER = "f0f0f0f0-0000-4000-8000-000000000001"


def _attributes(**overrides):
    attrs = {
        "Display Name": {"value": PROPS["displayName"]},
        "Qualified Name": {"value": PROPS["qualifiedName"]},
        "Summary": {"value": PROPS["summary"]},
        "Content Status": {"value": PROPS["contentStatus"]},
        "Version Identifier": {"value": PROPS["versionIdentifier"]},
        "Authors": {"value": list(PROPS["authors"])},
        "Glossary Name": {"value": ["Glossary::DataFieldNaming"], "guid_list": [GLOSSARY_GUID]},
        "Folders": {"value": "CollectionFolder::DataFieldNaming:CommonClassWords", "guid": FOLDER_GUID},
    }
    attrs.update(overrides)
    return attrs


def _processor(attrs, as_is=None):
    client = AsyncMock()
    client._async_get_related_elements.return_value = [
        {"elementHeader": {"guid": g}, "properties": {"qualifiedName": qn}} for qn, g in COLLECTIONS.items()
    ]
    client._async_get_term_by_guid.return_value = copy.deepcopy(TERM)
    cmd = DrECommand(verb="Update", object_type="Glossary Term", attributes=attrs, raw_block="## Create Glossary Term")
    proc = TermProcessor(client, cmd)
    proc.parsed_output = {"attributes": attrs, "qualified_name": PROPS["qualifiedName"], "guid": TERM_GUID,
                          "valid": True}
    proc.as_is_element = copy.deepcopy(TERM) if as_is is None else as_is
    return proc, client


async def _run(proc):
    preview = await proc.analyze_relationships()      # validate_only() runs this before apply_changes()
    output = await proc.apply_changes()
    return preview, output


async def test_unchanged_term_makes_no_write_and_no_slow_read():
    proc, client = _processor(_attributes())
    preview, output = await _run(proc)

    client._async_get_related_elements.assert_not_called()   # neither the preview nor the sync
    client._async_update_glossary_term.assert_not_called()
    client._async_add_to_collection.assert_not_called()
    client._async_remove_from_collection.assert_not_called()
    client._async_get_term_by_guid.assert_not_called()       # rendered from the as-is fetch
    assert proc.parsed_output["outcome"] == "unchanged"
    assert output and output != proc.command.raw_block
    # The preview still names the memberships it found, from the term's own fetch.
    names = sorted(m["relatedElement"]["properties"]["displayName"] for m in TERM["memberOfCollections"])
    assert sorted(preview[0]["unchanged"]) == names
    assert preview[0]["added"] == [] and preview[0]["removed"] == []


async def test_a_changed_property_gives_exactly_one_update():
    proc, client = _processor(_attributes(Summary={"value": "A different summary."}))
    await _run(proc)

    client._async_update_glossary_term.assert_called_once()
    assert client._async_update_glossary_term.call_args.args[1]["properties"]["summary"] == "A different summary."
    client._async_get_related_elements.assert_not_called()
    assert proc.parsed_output["outcome"] == "updated"


async def test_a_new_membership_gives_exactly_one_add():
    attrs = _attributes(Folders={"value": ["CollectionFolder::DataFieldNaming:CommonClassWords", "Another"],
                                 "guid_list": [FOLDER_GUID, OTHER_FOLDER]})
    proc, client = _processor(attrs)
    await _run(proc)

    client._async_add_to_collection.assert_called_once_with(OTHER_FOLDER, TERM_GUID)
    client._async_remove_from_collection.assert_not_called()
    client._async_update_glossary_term.assert_not_called()
    client._async_get_related_elements.assert_not_called()
    assert proc.parsed_output["outcome"] == "updated"


async def test_a_removed_membership_gives_one_remove_and_one_full_read():
    # Merge Update false: memberships not listed are removed, which needs the complete list, so the
    # relationship read happens -- once, shared by the preview and the sync.
    attrs = _attributes(Folders={"value": [], "guid_list": []}, **{"Merge Update": {"value": False}})
    proc, client = _processor(attrs)
    await _run(proc)

    client._async_get_related_elements.assert_called_once()
    client._async_remove_from_collection.assert_called_once()
    assert client._async_remove_from_collection.call_args.args[:2] == (FOLDER_GUID, TERM_GUID)
    client._async_add_to_collection.assert_not_called()
    assert proc.parsed_output["outcome"] == "updated"


async def test_a_fetch_without_memberships_is_not_read_as_no_memberships():
    # A term fetch that doesn't carry memberOfCollections says nothing about memberships: fall back to the
    # relationship read rather than adding every listed collection again.
    as_is = copy.deepcopy(TERM)
    del as_is["memberOfCollections"]
    proc, client = _processor(_attributes(), as_is=as_is)
    await _run(proc)

    client._async_get_related_elements.assert_called_once()
    client._async_add_to_collection.assert_not_called()
    assert proc.parsed_output["outcome"] == "unchanged"


async def test_a_property_the_stored_term_lacks_counts_as_a_change():
    proc, client = _processor(_attributes(Abbreviation={"value": "TS"}))
    await _run(proc)

    client._async_update_glossary_term.assert_called_once()
    assert proc.parsed_output["outcome"] == "updated"


async def test_a_journal_entry_is_not_unchanged(monkeypatch):
    import md_processing.v2.glossary as glossary
    monkeypatch.setattr(glossary, "async_add_note_in_dr_e", AsyncMock(return_value="journal-guid"))
    proc, client = _processor(_attributes(**{"Journal Entry": {"value": "Re-checked."}}))
    await _run(proc)

    client._async_update_glossary_term.assert_not_called()
    assert proc.parsed_output["outcome"] == "updated"


async def test_create_says_created():
    client = AsyncMock()
    client._async_create_glossary_term.return_value = "00000000-0000-4000-8000-000000000009"
    attrs = _attributes()
    cmd = DrECommand(verb="Create", object_type="Glossary Term", attributes=attrs, raw_block="## Create Glossary Term")
    proc = TermProcessor(client, cmd)
    proc.parsed_output = {"attributes": attrs, "qualified_name": PROPS["qualifiedName"], "valid": True}
    proc.render_result_markdown = AsyncMock(return_value="# Result")
    await proc.apply_changes()

    assert proc.parsed_output["outcome"] == "created"
    client._async_get_related_elements.assert_not_called()


# --- The classify-* files (Step 0 finding 3) --------------------------------------------------------------
# On the 2026-12-10 re-run, classify-modifiers.md's 206 commands took 0.02-0.07 s each. That is real work,
# not a skip: each command resolves its Target Element by exact qualified name (one fast call, done in
# execute()) and sends one classify request, and the processed file says "Applied Modifier classification to
# <guid>" for all 206. This pins that apply_changes() does send the request for the resolved element.

async def test_classify_modifier_sends_one_classify_request_for_its_target():
    client = AsyncMock()
    attrs = {"Target Element": {"value": PROPS["qualifiedName"], "guid": TERM_GUID}}
    cmd = DrECommand(verb="Classify", object_type="Modifier", attributes=attrs, raw_block="## Classify Modifier")
    proc = CurationClassifyProcessor(client, cmd)
    proc.parsed_output = {"attributes": attrs, "valid": True}
    om_type = proc.get_command_spec().get("OM_TYPE")
    if not om_type:
        pytest.skip("Classify Modifier is not in this build's command specs")

    output = await proc.apply_changes()

    calls = [c for c in client.mock_calls if c.args and c.args[0] == TERM_GUID]
    assert len(calls) == 1, client.mock_calls
    assert f"Applied {om_type} classification to {TERM_GUID}" in output
