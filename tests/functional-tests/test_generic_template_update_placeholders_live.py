# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""What Egeria does with a placeholder on update-from-template (odpi/egeria #9498, Egeria 6.4+). Live only.

Each case creates a Data Value element from Egeria's generic Data Value template with description
"original description" and version identifier "V1", updates it once with
AutomatedCuration.update_element_from_generic_template, and reads it back:

=========================  =========================================================================
update sends               result
=========================  =========================================================================
description left out       description kept ("original description"); no ~{description}~ text
description: null          description removed from the element
description: ""            description is the empty string
left out, mergeUpdate      every property the update does not fill is removed (description, version
false                      identifier, resource name, namespace path); the qualified name is kept
=========================  =========================================================================

Observed on an Egeria 6.4-SNAPSHOT platform with #9498, 2026-12-07. (On create, by contrast, a left-out
placeholder gives the literal ~{description}~, null gives absent and "" gives empty.)

Runs only with PYEG_LIVE_EGERIA=1, against the platform in EGERIA_PLATFORM_URL / EGERIA_VIEW_SERVER as
EGERIA_USER, and skips when the Data Value template is not registered (Egeria before 6.4). It creates four
elements named "trial-gtu-update-placeholder-<case>-<run id>" each run and does not delete them.
"""
import asyncio
import os
import uuid

import pytest

from md_processing.v2.asset_maker import GENERIC_TEMPLATES
from pyegeria import PyegeriaException

pytestmark = pytest.mark.skipif(os.environ.get("PYEG_LIVE_EGERIA") != "1",
                                reason="live Egeria test: set PYEG_LIVE_EGERIA=1")

DATA_VALUE = next(t for t in GENERIC_TEMPLATES if t.technology_type == "Data Value")
ABSENT = object()


@pytest.fixture(scope="module")
def client():
    from pyegeria import EgeriaTech
    user = os.environ.get("EGERIA_USER", "erinoverview")
    password = os.environ.get("EGERIA_USER_PASSWORD", "secret")
    c = EgeriaTech(os.environ.get("EGERIA_VIEW_SERVER", "qs-view-server"),
                   os.environ.get("EGERIA_PLATFORM_URL", "https://localhost:9443"), user, password)
    c.create_egeria_bearer_token(user, password)
    try:
        asyncio.run(c.automated_curation._async_check_catalog_template(DATA_VALUE.technology_type,
                                                                      DATA_VALUE.template_guid))
    except PyegeriaException:
        pytest.skip("the generic Data Value template is not registered: needs Egeria 6.4+")
    return c


def _properties(client, guid) -> dict:
    element = asyncio.run(client._async_get_element_by_guid_(guid))
    element = element.get("element", element)
    return element.get("properties") or {}


def _create_and_update(client, case: str, update_values: dict, merge_update: bool = True) -> dict:
    name = f"trial-gtu-update-placeholder-{case}-{uuid.uuid4().hex[:8]}"
    curation = client.automated_curation
    guid = curation.create_element_from_generic_template(
        DATA_VALUE.technology_type, DATA_VALUE.template_guid,
        {"displayName": name, "resourceName": f"{name}-resource", "namespacePath": "trial-ns",
         "description": "original description", "versionIdentifier": "V1"})
    before = _properties(client, guid)
    assert before["description"] == "original description" and before["versionIdentifier"] == "V1"
    curation.update_element_from_generic_template(DATA_VALUE.technology_type, DATA_VALUE.template_guid, guid,
                                                  {"displayName": name, **update_values},
                                                  merge_update=merge_update)
    after = _properties(client, guid)
    assert after["qualifiedName"] == before["qualifiedName"]       # the update never rewrites it
    assert after["displayName"] == name
    return after


def test_left_out_placeholder_keeps_the_value(client):
    after = _create_and_update(client, "omit", {})
    assert after["description"] == "original description"
    assert after["versionIdentifier"] == "V1"
    assert not any("~{" in str(v) for v in after.values())


def test_null_placeholder_removes_the_property(client):
    after = _create_and_update(client, "null", {"description": None})
    assert after.get("description", ABSENT) is ABSENT
    assert after["versionIdentifier"] == "V1"


def test_empty_placeholder_sets_the_empty_string(client):
    after = _create_and_update(client, "empty", {"description": ""})
    assert after.get("description", ABSENT) == ""
    assert after["versionIdentifier"] == "V1"


def test_merge_update_false_removes_what_is_left_out(client):
    after = _create_and_update(client, "replace", {}, merge_update=False)
    for key in ("description", "versionIdentifier", "resourceName", "namespacePath"):
        assert after.get(key, ABSENT) is ABSENT, key
