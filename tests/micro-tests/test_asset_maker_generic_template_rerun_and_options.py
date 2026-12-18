# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Asset Maker's thirteen generic template Create commands, run again and with their advanced options.

Re-run (upsert):
- a Create whose element is already in Egeria (by GUID, Qualified Name or name, of the template's type) updates it
  from the template, as Update does, instead of creating a second one, and says so;
- on that re-run a blank placeholder is left out (the element keeps its value), as Update does;
- a name that belongs to an element of another type is not this element: the Create goes ahead;
- a GUID that names an element of another type is refused, and nothing is sent;
- --validate says that a --process run will update the element.

Advanced options (the advanced templates offer them; they were dropped):
- Parent ID, Parent Relationship Type Name, Parent at End1, Anchor ID, Is Own Anchor, Anchor Scope Name, Effective
  From/To and External Source GUID/Name go in the TemplateRequestBody;
- Parent ID without Parent Relationship Type Name is reported, not sent;
- any other attribute given a value that the element type has no property for is reported not applied;
- on a re-run (an update from the template) the anchor and effectivity are reported not applied.

The commands go through the real extractor, dispatcher, processor and client; only _async_make_request and the
element lookups are replaced (tests/micro-tests/e64_dre_harness.py). GUIDs are made up, except the template GUIDs,
which are Egeria's. No live server.
"""
import importlib.util
import json
import pathlib

import pytest

from md_processing.v2.asset_maker import GENERIC_TEMPLATES
from pyegeria.omvs.automated_curation import AutomatedCuration
from pyegeria.omvs.metadata_expert import MetadataExpert

_here = pathlib.Path(__file__).parent
_spec = importlib.util.spec_from_file_location("e64_dre_harness", _here / "e64_dre_harness.py")
h = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h)

BY_TECH = {t.technology_type: t for t in GENERIC_TEMPLATES}
ELEMENT_GUID = "5e1ec7ed-0000-4000-8000-0000000e1e00"
PARENT_GUID = "9a7e9700-0000-4000-8000-0000000a9e01"
ANCHOR_GUID = "a9c40700-0000-4000-8000-0000000a9c02"
SCOPE_GUID = "5c09e000-0000-4000-8000-00000005c003"


@pytest.fixture(autouse=True)
def _fresh_element_cache():
    from md_processing.md_processing_utils.common_md_utils import (
        clear_element_dictionary,
    )
    clear_element_dictionary()
    yield
    clear_element_dictionary()


def _fake(monkeypatch, element_type=None, names=None, qualified_name="QN"):
    """A fake Egeria: every technology type report lists its row's template; an element fetch answers with an
    element of element_type (None: no element); relationship reads find none."""
    def respond(method, path, body):
        if path == "automated-curation/technology-types/by-name":
            row = BY_TECH.get(body.get("filter"))
            guids = [row.template_guid] if row else []
            return {"class": "TechnologyTypeReportResponse", "relatedHTTPCode": 200,
                    "element": {"catalogTemplates": [{"relatedElement": {"elementHeader": {"guid": g}}}
                                                     for g in guids]}}
        if "/update-element/" in path:
            return {"class": "VoidResponse", "relatedHTTPCode": 200}
        if "related-elements" in path or "relationships" in path:
            return {"class": "RelatedMetadataElementsListResponse", "relatedHTTPCode": 200, "elementList": []}
        return None
    fake = h.FakeEgeria(monkeypatch, names=names, respond=respond)
    for cls in (AutomatedCuration, MetadataExpert):
        monkeypatch.setattr(cls, "check_connection", lambda self: "test")
    fake.automated_curation = fake._wrap(AutomatedCuration(h.SERVER, h.PLATFORM, "user", "pwd"))
    fake.metadata_expert = fake._wrap(MetadataExpert(h.SERVER, h.PLATFORM, "user", "pwd"))

    async def get_element(guid, *args, **kwargs):
        if element_type is None:
            return h.NO_ELEMENTS_FOUND
        return {"elementHeader": {"guid": guid, "type": {"typeName": element_type}},
                "properties": {"qualifiedName": qualified_name, "displayName": "name"}}
    fake._async_get_element_by_guid_ = get_element
    return fake


def _doc(command: str, values: dict) -> str:
    return f"## {command}\n" + "".join(f"### {a}\n{v}\n\n" for a, v in values.items())


def _required(row, name="trial element"):
    return {a: name if a == row.name_attribute else f"{a} value" for p, a in row.placeholders if p in row.required}


def _creates(fake):
    return fake.writes("catalog-templates/new-element")


def _updates(fake):
    return fake.writes("/update-element/")


# ---------------------------------------------------------------------------------------------------------------
# Re-run: the Create updates the element it finds
# ---------------------------------------------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("row", GENERIC_TEMPLATES, ids=[t.technology_type for t in GENERIC_TEMPLATES])
async def test_a_rerun_create_updates_the_element_it_finds_by_name(monkeypatch, row):
    fake = _fake(monkeypatch, element_type=row.om_type, names={"trial element": ELEMENT_GUID})
    values = {**_required(row), "Description": "changed on re-run"}
    [result] = await h.run_doc(fake, _doc(row.command, values))
    assert result["status"] == "success", result
    assert not _creates(fake), "a re-run must not create a second element"
    [update] = _updates(fake)
    assert update["path"] == (f"automated-curation/catalog-templates/{row.template_guid}/update-element/"
                              f"{ELEMENT_GUID}")
    sent = update["body"]["placeholderPropertyValues"]
    assert sent["description"] == "changed on re-run"
    assert None not in sent.values(), "a blank placeholder is left out on a re-run, not sent as null"
    assert "updated from its template, not created again" in json.dumps(result)


@pytest.mark.asyncio
async def test_a_rerun_create_finds_the_element_by_qualified_name_and_by_guid(monkeypatch):
    row = BY_TECH["Data Value"]
    fake = _fake(monkeypatch, element_type=row.om_type, names={"DataValue::trial": ELEMENT_GUID},
                 qualified_name="DataValue::trial")
    [result] = await h.run_doc(fake, _doc(row.command, {"Display Name": "renamed", "Qualified Name": "DataValue::trial"}))
    assert result["status"] == "success", result
    assert not _creates(fake) and _updates(fake)[0]["path"].endswith(ELEMENT_GUID)

    fake = _fake(monkeypatch, element_type=row.om_type)
    [result] = await h.run_doc(fake, _doc(row.command, {"Display Name": "renamed", "GUID": ELEMENT_GUID}))
    assert result["status"] == "success", result
    assert not _creates(fake) and _updates(fake)[0]["path"].endswith(ELEMENT_GUID)


@pytest.mark.asyncio
async def test_a_create_whose_element_is_not_there_still_creates(monkeypatch):
    row = BY_TECH["Data Store"]
    fake = _fake(monkeypatch, element_type=None)
    [result] = await h.run_doc(fake, _doc(row.command, _required(row)))
    assert result["status"] == "success", result
    assert len(_creates(fake)) == 1 and not _updates(fake)


@pytest.mark.asyncio
async def test_a_name_that_belongs_to_another_type_is_not_this_element(monkeypatch):
    row = BY_TECH["Data Store"]
    fake = _fake(monkeypatch, element_type="GlossaryTerm", names={"trial element": ELEMENT_GUID})
    [result] = await h.run_doc(fake, _doc(row.command, _required(row)))
    assert result["status"] == "success", result
    assert len(_creates(fake)) == 1 and not _updates(fake)


@pytest.mark.asyncio
async def test_a_guid_that_names_another_type_is_refused(monkeypatch):
    row = BY_TECH["Data Store"]
    fake = _fake(monkeypatch, element_type="GlossaryTerm")
    [result] = await h.run_doc(fake, _doc(row.command, {**_required(row), "GUID": ELEMENT_GUID}))
    assert result["status"] != "success", result
    assert "GlossaryTerm" in json.dumps(result)
    assert not _creates(fake) and not _updates(fake)


@pytest.mark.asyncio
async def test_validate_says_a_rerun_will_update(monkeypatch):
    row = BY_TECH["Software Server"]
    fake = _fake(monkeypatch, element_type=row.om_type, names={"trial element": ELEMENT_GUID})
    [result] = await h.run_doc(fake, _doc(row.command, _required(row)), directive="validate")
    assert "updated from its template, not created again" in json.dumps(result), result
    assert not _creates(fake) and not _updates(fake)


# ---------------------------------------------------------------------------------------------------------------
# Advanced options: parent, anchor, effectivity, external source
# ---------------------------------------------------------------------------------------------------------------

def _named():
    return {"trial parent": PARENT_GUID, "trial anchor": ANCHOR_GUID, "trial scope": SCOPE_GUID}


@pytest.mark.asyncio
@pytest.mark.parametrize("row", GENERIC_TEMPLATES, ids=[t.technology_type for t in GENERIC_TEMPLATES])
async def test_a_create_sends_the_parent_and_anchor_it_is_given(monkeypatch, row):
    fake = _fake(monkeypatch, element_type=None, names=_named())
    values = {**_required(row), "Parent ID": "trial parent", "Parent Relationship Type Name": "TrialRelationship",
              "Parent at End1": "false", "Anchor ID": "trial anchor", "Is Own Anchor": "false",
              "Anchor Scope Name": "trial scope"}
    [result] = await h.run_doc(fake, _doc(row.command, values))
    assert result["status"] == "success", result
    [create] = _creates(fake)
    body = create["body"]
    assert body["parentGUID"] == PARENT_GUID
    assert body["parentRelationshipTypeName"] == "TrialRelationship"
    assert body["parentAtEnd1"] is False
    assert body["anchorGUID"] == ANCHOR_GUID
    assert body["isOwnAnchor"] is False
    assert body["anchorScopeGUIDs"] == [SCOPE_GUID]


@pytest.mark.asyncio
async def test_a_create_sends_effectivity_and_external_source(monkeypatch):
    row = BY_TECH["Data Set"]
    fake = _fake(monkeypatch, element_type=None)
    values = {**_required(row), "Effective From": "2026-12-01T00:00:00Z", "Effective To": "2027-12-01T00:00:00Z",
              "External Source GUID": "e0000000-0000-4000-8000-00000000e5e1", "External Source Name": "trial source"}
    [result] = await h.run_doc(fake, _doc(row.command, values))
    assert result["status"] == "success", result
    body = _creates(fake)[0]["body"]
    assert body["effectiveFrom"].startswith("2026-12-01") and body["effectiveTo"].startswith("2027-12-01")
    assert body["externalSourceGUID"] == "e0000000-0000-4000-8000-00000000e5e1"
    assert body["externalSourceName"] == "trial source"
    assert "Effective From" not in json.dumps(result.get("warnings", []))


@pytest.mark.asyncio
async def test_a_create_without_options_sends_no_parent_or_anchor(monkeypatch):
    row = BY_TECH["Data Value"]
    fake = _fake(monkeypatch, element_type=None)
    [result] = await h.run_doc(fake, _doc(row.command, _required(row)))
    assert result["status"] == "success", result
    body = _creates(fake)[0]["body"]
    for key in ("parentGUID", "parentRelationshipTypeName", "anchorGUID", "anchorScopeGUIDs", "effectiveFrom",
                "externalSourceGUID"):
        assert key not in body, key


@pytest.mark.asyncio
async def test_a_parent_without_its_relationship_type_is_reported_not_sent(monkeypatch):
    row = BY_TECH["Data Value"]
    fake = _fake(monkeypatch, element_type=None, names=_named())
    [result] = await h.run_doc(fake, _doc(row.command, {**_required(row), "Parent ID": "trial parent"}))
    assert result["status"] == "success", result
    assert "parentGUID" not in _creates(fake)[0]["body"]
    assert "give Parent Relationship Type Name too" in json.dumps(result)


@pytest.mark.asyncio
async def test_an_attribute_the_template_cannot_carry_is_reported(monkeypatch):
    row = BY_TECH["Data Value"]
    fake = _fake(monkeypatch, element_type=None)
    [result] = await h.run_doc(fake, _doc(row.command, {**_required(row), "Status": "NOT_A_STATUS"}))
    assert result["status"] == "success", result
    assert "not applied: Status" in json.dumps(result), result
    assert "replacementProperties" not in _creates(fake)[0]["body"]


@pytest.mark.asyncio
async def test_a_rerun_reports_the_anchor_it_cannot_change(monkeypatch):
    row = BY_TECH["Data Value"]
    names = {"trial element": ELEMENT_GUID, **_named()}
    fake = _fake(monkeypatch, element_type=row.om_type, names=names)
    values = {**_required(row), "Anchor ID": "trial anchor", "Effective From": "2026-12-01T00:00:00Z"}
    [result] = await h.run_doc(fake, _doc(row.command, values))
    assert result["status"] == "success", result
    assert not _creates(fake) and _updates(fake)
    words = json.dumps(result)
    assert "not applied: Anchor ID" in words and "not applied: Effective From" in words


# ---------------------------------------------------------------------------------------------------------------
# The client method
# ---------------------------------------------------------------------------------------------------------------

def _client(monkeypatch):
    monkeypatch.setattr(AutomatedCuration, "check_connection", lambda self: "test")
    client = AutomatedCuration(h.SERVER, h.PLATFORM, "user", "pwd")
    client.sent = []
    template = BY_TECH["Data Store"].template_guid

    async def fake_make_request(method, url, payload=None, *args, **kwargs):
        if url.endswith("technology-types/by-name"):
            return h._Response({"class": "TechnologyTypeReportResponse", "relatedHTTPCode": 200,
                                "element": {"catalogTemplates": [
                                    {"relatedElement": {"elementHeader": {"guid": template}}}]}})
        client.sent.append(json.loads(payload))
        return h._Response({"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": h.NEW_GUID})
    client._async_make_request = fake_make_request
    return client, template


@pytest.mark.asyncio
async def test_client_sends_only_the_options_given(monkeypatch):
    client, template = _client(monkeypatch)
    await client._async_create_element_from_generic_template("Data Store", template, {"displayName": "x"})
    assert not {"parentGUID", "anchorGUID", "anchorScopeGUIDs", "effectiveFrom"} & set(client.sent[0])
    await client._async_create_element_from_generic_template(
        "Data Store", template, {"displayName": "x"}, parent_guid=PARENT_GUID,
        parent_relationship_type_name="TrialRelationship", parent_at_end1=False, anchor_guid=ANCHOR_GUID,
        is_own_anchor=False, anchor_scope_guids=[SCOPE_GUID])
    body = client.sent[1]
    assert (body["parentGUID"], body["parentRelationshipTypeName"], body["parentAtEnd1"]) == (
        PARENT_GUID, "TrialRelationship", False)
    assert (body["anchorGUID"], body["isOwnAnchor"], body["anchorScopeGUIDs"]) == (ANCHOR_GUID, False, [SCOPE_GUID])


def test_a_spec_default_is_not_sent_on_rerun():
    """The upsert attributes default Version Identifier to "1.0"; a re-run must not overwrite the element's version
    with it, so a defaulted attribute counts as blank."""
    from md_processing.v2.asset_maker import (
        GENERIC_TEMPLATES,
        update_placeholder_values,
    )
    template = next(t for t in GENERIC_TEMPLATES if any(a == "Version Identifier" for _, a in t.placeholders))
    attributes = {a: {"value": f"v-{a}"} for _, a in template.placeholders}
    attributes["Version Identifier"] = {"value": "1.0", "is_default": True}
    sent = update_placeholder_values(template, attributes)
    assert "versionIdentifier" not in sent
    attributes["Version Identifier"] = {"value": "2.0"}
    assert update_placeholder_values(template, attributes)["versionIdentifier"] == "2.0"


# ---------------------------------------------------------------------------------------------------------------
# --validate says what --process will report; the summary's Found column says the element was found
# ---------------------------------------------------------------------------------------------------------------

def _not_applied(result):
    return sorted(w for w in result.get("warnings") or [] if w.startswith("not applied:")) or \
        sorted(set(n for n in json.dumps(result).split('"') if n.startswith("not applied:")))


@pytest.mark.asyncio
async def test_validate_reports_the_rerun_anchor_and_effectivity_as_process_does(monkeypatch):
    row = BY_TECH["Software Server"]
    names = {"trial element": ELEMENT_GUID, **_named()}
    values = {**_required(row), "Anchor ID": "trial anchor", "Effective From": "2026-12-01T00:00:00Z"}
    fake = _fake(monkeypatch, element_type=row.om_type, names=names)
    [validated] = await h.run_doc(fake, _doc(row.command, values), directive="validate")
    assert not _creates(fake) and not _updates(fake)
    words = json.dumps(validated)
    assert "not applied: Anchor ID" in words and "not applied: Effective From" in words, validated
    fake = _fake(monkeypatch, element_type=row.om_type, names=names)
    [processed] = await h.run_doc(fake, _doc(row.command, values))
    assert _not_applied(validated) == _not_applied(processed)


@pytest.mark.asyncio
@pytest.mark.parametrize("directive", ["validate", "process"])
async def test_a_rerun_is_found(monkeypatch, directive):
    row = BY_TECH["Software Server"]
    fake = _fake(monkeypatch, element_type=row.om_type, names={"trial element": ELEMENT_GUID})
    [result] = await h.run_doc(fake, _doc(row.command, _required(row)), directive=directive)
    assert result["found"] is True, result


@pytest.mark.asyncio
async def test_a_first_create_is_not_found(monkeypatch):
    row = BY_TECH["Software Server"]
    fake = _fake(monkeypatch)
    [result] = await h.run_doc(fake, _doc(row.command, _required(row)))
    assert result["status"] == "success", result
    assert not result["found"], result
