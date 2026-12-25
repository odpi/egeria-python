# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""async_publish_specification against a fake Egeria: what it writes, and that running it again changes nothing."""
from __future__ import annotations

import copy
import importlib.util
import pathlib

import pytest
import yaml

from pyegeria.core import egeria_layout_gate as gate
from pyegeria.core import egeria_layout_names as names
from pyegeria.core._exceptions import PyegeriaInvalidParameterException
from pyegeria.layout.publish import async_publish_specification
from pyegeria.layout.specification import profile_to_specification

_here = pathlib.Path(__file__).parent
_spec = importlib.util.spec_from_file_location("fake_layout_egeria", _here / "fake_layout_egeria.py")
fake = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fake)

PROFILES = _here.parents[1] / "pyegeria" / "layout" / "profiles"


def _load(profile_id):
    return yaml.safe_load((PROFILES / f"{profile_id}.yaml").read_text())


def _bids_profile():
    return _load("bids-dataset")


EXTENDED = {"generic-relevance": _load("generic-relevance")}


@pytest.fixture(autouse=True)
def _platform_has_the_specification_model():
    gate.set_status(fake.PLATFORM, fake.VIEW, True, type_name=names.DATA_FOLDER_LAYOUT_SPECIFICATION)
    yield
    gate._CACHE.clear()


@pytest.fixture
def egeria():
    return fake.FakeEgeria()


@pytest.fixture
def bids():
    return profile_to_specification(_bids_profile(), EXTENDED)


async def _publish(egeria, translation, **kwargs):
    return await async_publish_specification(fake.FakeClient(egeria), translation, **kwargs)


async def test_the_specification_and_every_segment_are_written_with_their_version(egeria, bids):
    result = await _publish(egeria, bids)
    spec = egeria.by_name(bids.qualified_name)
    assert result.specification_guid == spec
    assert egeria.elements[spec]["type"] == names.DATA_FOLDER_LAYOUT_SPECIFICATION
    segments = egeria.of_type(names.PATH_SEGMENT_SPECIFICATION)
    assert len(segments) == len(bids.segments)
    for guid in segments + [spec]:
        assert egeria.elements[guid]["properties"][names.VERSION_IDENTIFIER] == "0.1.2"
    for seg in bids.segments:
        guid = egeria.by_name(bids.segment_qualified_name(seg["key"]))
        assert egeria.elements[guid]["properties"][names.NAME_PATTERN] == seg[names.NAME_PATTERN]
    assert {r[2] for r in egeria.links(names.PATH_GRAMMAR, spec)} == set(segments)


async def test_folder_rules_hang_off_the_specification_or_the_folder_segment(egeria, bids):
    await _publish(egeria, bids)
    spec = egeria.by_name(bids.qualified_name)
    sub = egeria.by_name(bids.segment_qualified_name("sub-{sub}/"))
    session = egeria.by_name(bids.segment_qualified_name("sub-{sub}/ses-{ses}/"))
    [top_allows_sub] = [r for r in egeria.links(names.ALLOWED_PATH_SEGMENT, spec) if r[2] == sub]
    assert top_allows_sub[3] == {names.LABEL: "bids-dataset:AO-root", names.MULTIPLE: True}
    [required] = [r for r in egeria.links(names.REQUIRED_PATH_SEGMENT, sub) if r[2] == session]
    assert required[3][names.FOR_EACH_TOKENS] == ["ses"]
    for kind, rel in (("allowed", names.ALLOWED_PATH_SEGMENT), ("required", names.REQUIRED_PATH_SEGMENT),
                      ("unchecked", names.UNCHECKED_PATH_SEGMENT)):
        assert len(egeria.links(rel)) == len([r for r in bids.rules if r["kind"] == kind]), kind


async def test_tokens_link_segments_to_data_fields_with_classes(egeria, bids):
    await _publish(egeria, bids)
    assert len(egeria.links(names.PATH_SEGMENT_TOKEN)) == len(bids.tokens)
    run = egeria.by_name(f"{names.DATA_FIELD}::bids-dataset::0.1.2::token:run")
    [(_, _, data_class, _)] = egeria.links(names.DATA_VALUE_DEFINITION, run)
    assert egeria.elements[data_class]["properties"][names.DATA_PATTERNS] == ["[0-9]+"]
    session = egeria.by_name(f"{names.DATA_FIELD}::bids-dataset::0.1.2::token:datatype")
    assert not egeria.links(names.DATA_VALUE_DEFINITION, session)   # a path token only: its values are inline


async def test_content_checks_are_a_data_structure_with_member_fields(egeria, bids):
    await _publish(egeria, bids)
    [structure] = egeria.of_type(names.DATA_STRUCTURE)
    members = egeria.links(names.MEMBER_DATA_FIELD, structure)
    assert {egeria.elements[m[2]]["properties"][names.DISPLAY_NAME] for m in members} == \
        {"BIDSVersion", "Name", "License"}
    assert all(egeria.elements[m[2]]["properties"][names.IS_NULLABLE] is False for m in members)
    assert sorted(m[3][names.POSITION] for m in members) == [1, 2, 3]   # positions count from 1, as in Egeria
    file_segment = egeria.by_name(bids.segment_qualified_name("dataset_description.json"))
    [link] = egeria.links(names.PATH_SEGMENT_CONTENT, file_segment)
    assert link[2] == structure and link[3] == {names.LABEL: "bids-dataset:content:dataset_description.json"}


async def test_running_it_again_writes_nothing(egeria, bids):
    await _publish(egeria, bids)
    before = (copy.deepcopy(egeria.elements), copy.deepcopy(egeria.relationships))
    egeria.calls.clear()
    result = await _publish(egeria, bids)
    assert egeria.writes() == []
    assert (egeria.elements, egeria.relationships) == before
    assert (result.created, result.updated, result.linked, result.relinked, result.detached) == (0, 0, 0, 0, 0)
    assert result.unchanged == len(egeria.elements)


async def test_a_new_version_of_a_rule_is_relinked_not_doubled(egeria, bids):
    await _publish(egeria, bids)
    changed = copy.deepcopy(bids)
    [rule] = [r for r in changed.rules if r[names.LABEL] == "bids-dataset:RQ-readme"]
    rule[names.CATEGORY] = "required-by-standard"
    result = await _publish(egeria, changed)
    assert (result.relinked, result.linked, result.created) == (1, 0, 0)
    spec = egeria.by_name(bids.qualified_name)
    readme = egeria.by_name(bids.segment_qualified_name("README"))
    [link] = [r for r in egeria.links(names.REQUIRED_PATH_SEGMENT, spec) if r[2] == readme]
    assert link[3][names.CATEGORY] == "required-by-standard"


async def test_a_changed_property_is_updated_in_place(egeria, bids):
    await _publish(egeria, bids)
    changed = copy.deepcopy(bids)
    changed.segment("sub-{sub}/")[names.NAME_PATTERN] = "sub-{sub:[a-z]+}"
    result = await _publish(egeria, changed)
    assert (result.updated, result.created) == (1, 0)
    guid = egeria.by_name(bids.segment_qualified_name("sub-{sub}/"))
    assert egeria.elements[guid]["properties"][names.NAME_PATTERN] == "sub-{sub:[a-z]+}"


async def test_a_rule_the_translation_no_longer_has_is_detached_and_a_segment_listed(egeria, bids):
    await _publish(egeria, bids)
    smaller = copy.deepcopy(bids)
    smaller.rules = [r for r in smaller.rules if r["segment"] != "CHANGES"]
    smaller.segments = [s for s in smaller.segments if s["key"] != "CHANGES"]
    result = await _publish(egeria, smaller)
    assert result.detached == 2                                     # allowed and required
    assert result.stale == [bids.segment_qualified_name("CHANGES")]
    assert egeria.by_name(bids.segment_qualified_name("CHANGES"))     # not deleted


async def test_a_name_taken_by_another_type_stops_the_publish(egeria, bids):
    egeria.add("Collection", {names.QUALIFIED_NAME: bids.qualified_name})
    with pytest.raises(PyegeriaInvalidParameterException, match="not a DataFolderLayoutSpecification"):
        await _publish(egeria, bids)
    assert egeria.writes() == []


async def test_a_platform_without_the_model_is_refused_before_anything_is_sent(egeria, bids):
    gate.set_status(fake.PLATFORM, fake.VIEW, False, type_name=names.DATA_FOLDER_LAYOUT_SPECIFICATION)
    with pytest.raises(PyegeriaInvalidParameterException):
        await _publish(egeria, bids)
    assert egeria.calls == []


async def test_an_empty_translation_is_refused(egeria):
    empty = profile_to_specification(_load("generic-relevance"), {})
    with pytest.raises(PyegeriaInvalidParameterException, match="score 100%"):
        await _publish(egeria, empty)
    assert egeria.calls == []


async def test_a_rule_is_bound_by_data_folder_layout_definition(egeria, bids):
    rule = egeria.add("LayoutStandardRule", {names.QUALIFIED_NAME: "LayoutStandardRule::bids"})
    await _publish(egeria, bids, rule_guid=rule)
    await _publish(egeria, bids, rule_guid=rule)
    [link] = egeria.links(names.DATA_FOLDER_LAYOUT_DEFINITION, rule)
    assert link[2] == egeria.by_name(bids.qualified_name)


async def test_an_extension_needs_the_base_guid_and_links_it_once(egeria, bids):
    extended = copy.deepcopy(bids)
    extended.extends = ["base-layout"]
    with pytest.raises(PyegeriaInvalidParameterException, match="base-layout"):
        await _publish(egeria, extended)
    base = egeria.add(names.DATA_FOLDER_LAYOUT_SPECIFICATION, {names.QUALIFIED_NAME: "base"})
    await _publish(egeria, extended, bases={"base-layout": base})
    await _publish(egeria, extended, bases={"base-layout": base})
    assert [r[2] for r in egeria.links(names.DATA_FOLDER_LAYOUT_EXTENSION)] == [base]


async def test_a_run_that_stops_halfway_is_finished_by_the_next(egeria, bids):
    egeria.fail_next = "path-segment-tokens"
    with pytest.raises(RuntimeError):
        await _publish(egeria, bids)
    await _publish(egeria, bids)
    assert len(egeria.of_type(names.PATH_SEGMENT_SPECIFICATION)) == len(bids.segments)
    assert len(egeria.links(names.PATH_SEGMENT_TOKEN)) == len(bids.tokens)


@pytest.mark.parametrize("profile_id", ["cae-sweep", "ectd-submission", "fea-sweep", "lakehouse-partitions"])
async def test_the_other_profiles_publish_and_republish_cleanly(egeria, profile_id):
    t = profile_to_specification(_load(profile_id), EXTENDED)
    await _publish(egeria, t)
    assert len(egeria.of_type(names.PATH_SEGMENT_SPECIFICATION)) == len(t.segments)
    egeria.calls.clear()
    await _publish(egeria, t)
    assert egeria.writes() == []


async def test_republishing_a_layout_that_shared_one_field_per_token_name_leaves_no_old_link(egeria):
    """Before, every segment's token `k` had the one field token:k."""
    now = profile_to_specification(_load("lakehouse-partitions"), EXTENDED)
    before = copy.deepcopy(now)
    for token in before.tokens:
        token["field"] = token["field"].split("@")[0]
    before.fields = [f for f in before.fields if "@" not in f["key"]]
    before.fields.append({"key": "token:gone", names.DISPLAY_NAME: "gone"})
    before.tokens.append({"segment": "{t}/", "field": "token:gone", names.TOKEN_NAME: "gone", names.POSITION: 2})
    await _publish(egeria, before)
    result = await _publish(egeria, now)
    qn = lambda key: egeria.by_name(f"{names.DATA_FIELD}::lakehouse-partitions::{now.version}::{key}")  # noqa: E731
    wanted = {(egeria.by_name(now.segment_qualified_name(t["segment"])), qn(t["field"])) for t in now.tokens}
    assert {(r[1], r[2]) for r in egeria.links(names.PATH_SEGMENT_TOKEN)} == wanted
    assert result.detached == len([t for t in now.tokens if "@" in t["field"]]) + 1
    gone = qn("token:gone")                                 # an unused field stays, and nothing leads to it
    assert gone and not [r for r in egeria.links(names.PATH_SEGMENT_TOKEN) if r[2] == gone]
    egeria.calls.clear()
    await _publish(egeria, now)
    assert egeria.writes() == []


# --- reading it back -------------------------------------------------------------------------------------------

def _without_none(items):
    return [{k: v for k, v in i.items() if v is not None} for i in items]


@pytest.mark.parametrize("profile_id", ["bids-dataset", "cae-sweep", "ectd-submission", "fea-sweep", "lakehouse-partitions"])
async def test_what_is_published_reads_back_as_the_translation(egeria, profile_id):
    from pyegeria.core.directory_layout import async_find_specification, async_read_specification
    t = profile_to_specification(_bids_profile() if profile_id == "bids-dataset" else _load(profile_id), EXTENDED)
    await _publish(egeria, t)
    client = fake.FakeClient(egeria)
    guid = await async_find_specification(client, t.qualified_name)
    read = await async_read_specification(client, guid)

    assert read["specification"][names.QUALIFIED_NAME] == t.qualified_name
    assert read["specification"][names.VERSION_IDENTIFIER] == t.version
    key = lambda x: repr(sorted(x.items()))  # noqa: E731
    for got, wanted in ((read["segments"], t.segments), (read["rules"], t.rules), (read["tokens"], t.tokens),
                        (read["fields"], t.fields), (read["content"], t.content)):
        assert sorted(_without_none(got), key=key) == sorted(_without_none(wanted), key=key)
    assert read["extends"] == []


async def test_publishing_and_reading_ask_for_no_related_elements(egeria, bids):
    from pyegeria.core.directory_layout import async_find_specification, async_read_specification
    for _ in range(2):                          # the second publish finds and reads everything
        await _publish(egeria, bids)
    client = fake.FakeClient(egeria)
    assert await async_read_specification(client, await async_find_specification(client, bids.qualified_name))
    reads = [body for _, _, body in egeria.calls if (body or {}).get("class") in ("GetRequestBody", "ResultsRequestBody")]
    assert {b["class"] for b in reads} == {"GetRequestBody", "ResultsRequestBody"}
    assert all(b.get("graphQueryDepth") == 0 for b in reads)


async def test_reading_a_missing_specification_gives_none(egeria):
    from pyegeria.core.directory_layout import async_find_specification, async_read_specification
    client = fake.FakeClient(egeria)
    assert await async_find_specification(client, "DataFolderLayoutSpecification::none::0") is None
    assert await async_read_specification(client, "guid-none") is None


# --- review fixes -------------------------------------------------------------------------------------------------

async def test_applies_to_is_sent_and_compared_as_a_list(egeria, bids):
    await _publish(egeria, bids)
    spec = egeria.by_name(bids.qualified_name)
    assert egeria.elements[spec]["properties"][names.APPLIES_TO] == ["any"]
    egeria.calls.clear()
    await _publish(egeria, bids)
    assert egeria.writes() == []


@pytest.mark.parametrize("which", ["specification", "segment"])
async def test_two_elements_with_the_name_stop_the_publish(egeria, bids, which):
    name = bids.qualified_name if which == "specification" else bids.segment_qualified_name("README")
    type_name = names.DATA_FOLDER_LAYOUT_SPECIFICATION if which == "specification" else \
        names.PATH_SEGMENT_SPECIFICATION
    if which == "segment":
        await _publish(egeria, bids)
    egeria.add(type_name, {names.QUALIFIED_NAME: name})
    egeria.add(type_name, {names.QUALIFIED_NAME: name}) if which == "specification" else None
    before = len(egeria.elements)
    egeria.calls.clear()
    with pytest.raises(PyegeriaInvalidParameterException, match="more than one element is named"):
        await _publish(egeria, bids)
    assert len(egeria.elements) == before
    assert not [c for c in egeria.writes() if c[0] in (names.SPECIFICATIONS, names.SEGMENTS)]


async def test_finding_a_specification_named_twice_is_refused(egeria):
    from pyegeria.core.directory_layout import async_find_specification
    for _ in range(2):
        egeria.add(names.DATA_FOLDER_LAYOUT_SPECIFICATION, {names.QUALIFIED_NAME: "DataFolderLayoutSpecification::x::1"})
    with pytest.raises(PyegeriaInvalidParameterException, match="more than one"):
        await async_find_specification(fake.FakeClient(egeria), "DataFolderLayoutSpecification::x::1")


async def test_a_link_property_no_longer_wanted_is_cleared_by_relinking(egeria, bids):
    await _publish(egeria, bids)
    changed = copy.deepcopy(bids)
    [rule] = [r for r in changed.rules if r[names.LABEL] == "bids-dataset:RQ-readme"]
    del rule[names.CATEGORY]
    result = await _publish(egeria, changed)
    assert result.relinked == 1
    readme = egeria.by_name(bids.segment_qualified_name("README"))
    [link] = [r for r in egeria.links(names.REQUIRED_PATH_SEGMENT) if r[2] == readme]
    assert names.CATEGORY not in link[3]


async def test_a_property_no_longer_wanted_is_cleared_by_a_replacing_update(egeria, bids):
    await _publish(egeria, bids)
    changed = copy.deepcopy(bids)
    run = next(f for f in changed.fields if f["key"] == "token:run")
    del run["regex"]
    run["values"] = ["1", "2"]
    egeria.update_kinds.clear()
    await _publish(egeria, changed)
    data_class = egeria.by_name(f"{names.DATA_CLASS}::bids-dataset::0.1.2::token:run")
    props = egeria.elements[data_class]["properties"]
    assert names.DATA_PATTERNS not in props and props[names.VALUE_LIST] == ["1", "2"]
    assert egeria.update_kinds == [False]
    egeria.calls.clear()
    await _publish(egeria, changed)
    assert egeria.writes() == []


async def test_a_field_that_loses_its_class_is_unlinked_from_it(egeria, bids):
    await _publish(egeria, bids)
    changed = copy.deepcopy(bids)
    run = next(f for f in changed.fields if f["key"] == "token:run")
    del run["regex"]
    result = await _publish(egeria, changed)
    field = egeria.by_name(f"{names.DATA_FIELD}::bids-dataset::0.1.2::token:run")
    assert egeria.links(names.DATA_VALUE_DEFINITION, field) == []
    assert result.detached == 1


async def test_what_a_folder_is_becomes_its_artifact_role(egeria, bids):
    await _publish(egeria, bids)
    sub = egeria.by_name(bids.segment_qualified_name("sub-{sub}/"))
    assert egeria.elements[sub]["properties"][names.ARTIFACT_ROLE] == "subject"


# --- how Egeria answers a name lookup (checked on a 0583 platform, 2026-12-18) -------------------------------------

class _Answer:
    def __init__(self, answer):
        self.answer = answer

    def json(self):
        return self.answer


class _OneAnswerClient:
    platform_url, view_server = fake.PLATFORM, fake.VIEW

    def __init__(self, answer=None, raises=None):
        self.answer, self.raises = answer, raises

    async def _async_make_request(self, *args, **kwargs):
        if self.raises:
            raise self.raises
        return _Answer(self.answer)


async def test_a_name_no_element_has_reads_as_none():
    from pyegeria.core.directory_layout import async_guid_by_qualified_name
    client = _OneAnswerClient({"class": "GUIDResponse", "requestId": "r", "relatedHTTPCode": 200})
    assert await async_guid_by_qualified_name(client, "X::none", "m") is None


async def test_a_not_found_exception_reads_as_none():
    from pyegeria.core._exceptions import PyegeriaNotFoundException
    from pyegeria.core.directory_layout import async_guid_by_qualified_name
    client = _OneAnswerClient(raises=PyegeriaNotFoundException(None, additional_info={"relatedHTTPCode": 404}))
    assert await async_guid_by_qualified_name(client, "X::none", "m") is None


@pytest.mark.parametrize("answer", [None, [], {"class": "GUIDResponse", "relatedHTTPCode": 500},
                                    {"class": "VoidResponse", "relatedHTTPCode": 200}])
async def test_an_answer_that_is_not_a_guid_or_none_is_refused(answer):
    from pyegeria.core.directory_layout import async_guid_by_qualified_name
    with pytest.raises(PyegeriaInvalidParameterException, match="did not answer with a GUID"):
        await async_guid_by_qualified_name(_OneAnswerClient(answer), "X::odd", "m")


async def test_a_guid_answer_gives_the_guid():
    from pyegeria.core.directory_layout import async_guid_by_qualified_name
    client = _OneAnswerClient({"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": "g-1"})
    assert await async_guid_by_qualified_name(client, "X::one", "m") == "g-1"


# --- Egeria returns relationship properties with the relationship's typeName (seen on a 0583 platform) -------------

async def test_no_row_read_back_keeps_a_relationship_type_or_class():
    from pyegeria.core.directory_layout import async_find_specification, async_read_specification
    kinds = set()
    for profile_id in ("bids-dataset", "cae-sweep", "fea-sweep", "lakehouse-partitions"):
        egeria = fake.FakeEgeria()
        t = profile_to_specification(_bids_profile() if profile_id == "bids-dataset" else _load(profile_id), EXTENDED)
        await _publish(egeria, t)
        client = fake.FakeClient(egeria)
        read = await async_read_specification(client, await async_find_specification(client, t.qualified_name))
        for part in ("segments", "rules", "tokens", "fields", "content"):
            for row in read[part]:
                assert not {"typeName", "class"} & set(row), (profile_id, part, row)
        kinds |= {r["kind"] for r in read["rules"]}
        assert read["tokens"] or not t.tokens
    assert kinds == {"allowed", "required", "unchecked"}


# --- zones: ZoneMembership on every element the publisher creates -------------------------------------------------

def _creates(egeria):
    return [c for c in egeria.writes() if c[0] in fake._CREATES]


def _zone_classifications(egeria):
    return [(c[2] or {}).get("initialClassifications") for c in _creates(egeria)]


async def test_given_zones_are_on_every_element_created(egeria, bids):
    result = await _publish(egeria, bids, zones=["layouts", "research"])
    created = _creates(egeria)
    assert len(created) == result.created > 0
    assert {c[0] for c in created} == set(fake._CREATES)          # every kind of element the publisher creates
    assert all(z == {names.ZONE_MEMBERSHIP: {"class": names.ZONE_MEMBERSHIP_PROPERTIES,
                                             "zoneMembership": ["layouts", "research"]}}
               for z in _zone_classifications(egeria))
    assert all("zoneMembership" not in c[2]["properties"] for c in created)


async def test_an_empty_zone_list_is_sent_as_no_zones(egeria, bids):
    await _publish(egeria, bids, zones=[])
    zones = _zone_classifications(egeria)
    assert zones and all(z == {names.ZONE_MEMBERSHIP: {"class": names.ZONE_MEMBERSHIP_PROPERTIES,
                                                       "zoneMembership": []}} for z in zones)


async def test_no_zones_sends_no_zone_membership(egeria, bids):
    result = await _publish(egeria, bids)
    assert _creates(egeria) and all(z is None for z in _zone_classifications(egeria))
    assert result.not_rezoned == 0


async def test_a_rerun_with_the_same_zones_writes_nothing_and_rezones_nothing(egeria, bids):
    first = await _publish(egeria, bids, zones=["layouts"])
    before = len(egeria.writes())
    again = await _publish(egeria, bids, zones=["layouts"])
    assert egeria.writes()[before:] == []
    assert again.created == 0 and again.not_rezoned == first.created


# --- a layout published with the old description -------------------------------------------------------------------------

async def _with_the_old_text(egeria, translation):
    """Published as before the profile's own description was: only the generated sentence."""
    await _publish(egeria, translation)
    spec = egeria.elements[egeria.by_name(translation.qualified_name)]["properties"]
    spec[names.DESCRIPTION] = spec[names.DESCRIPTION][spec[names.DESCRIPTION].index("Translated from"):]


async def test_publishing_again_rewrites_the_old_description_and_nothing_else(egeria):
    t = profile_to_specification(_load("ectd-submission"), EXTENDED)
    await _with_the_old_text(egeria, t)
    guids = set(egeria.elements)
    result = await _publish(egeria, t)
    assert (result.created, result.updated, result.relinked, result.detached) == (0, 1, 0, 0) and set(egeria.elements) == guids
    assert egeria.elements[result.specification_guid]["properties"][names.DESCRIPTION] == t.description()
    assert (await _publish(egeria, t)).updated == 0


async def test_somebody_who_may_not_change_it_is_stopped_and_nothing_is_changed(egeria):
    t = profile_to_specification(_load("ectd-submission"), EXTENDED)
    await _with_the_old_text(egeria, t)
    before, links = copy.deepcopy(egeria.elements), copy.deepcopy(egeria.relationships)
    egeria.fail_next = names.SPECIFICATION_UPDATE.split("{")[0]
    with pytest.raises(RuntimeError):
        await _publish(egeria, t)
    assert egeria.fail_next is None and egeria.elements == before and egeria.relationships == links


async def test_somebody_who_may_not_change_it_can_publish_again_when_the_text_is_the_same(egeria):
    t = profile_to_specification(_load("ectd-submission"), EXTENDED)
    await _publish(egeria, t)
    written = len([c for c in egeria.writes() if (c[2] or {}).get("class") == "UpdateElementRequestBody"])
    result = await _publish(egeria, t)
    assert result.updated == 0 and written == len([c for c in egeria.writes() if (c[2] or {}).get("class") == "UpdateElementRequestBody"])
