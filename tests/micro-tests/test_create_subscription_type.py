# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Create Subscription Type, from the markdown to the request Egeria gets, and a guard against losing a command's
registration again: every processor dr_egeria.py imports is registered for at least one command.

tests/fixtures/dr-egeria/coco_subscription_types.md holds the 68 commands of the Coco Data Hub workbook, unchanged.
They use the interval's old label, "Subscription Notification Interval".
"""
import json
from collections import Counter
from pathlib import Path

import pytest

import md_processing.dr_egeria as dr_egeria
from md_processing.dr_egeria import setup_dispatcher
from md_processing.v2.extraction import UniversalExtractor
from md_processing.v2.processors import AsyncBaseCommandProcessor
from md_processing.v2.product_manager import SubscriptionTypeProcessor
from pyegeria.omvs.product_manager import ProductManager

pytestmark = pytest.mark.unit

COCO = Path(__file__).parents[1] / "fixtures" / "dr-egeria" / "coco_subscription_types.md"
# Registered for Create Data Specification and Create Data Dictionary, then replaced by a later registration of
# CollectionManagerProcessor for the same commands, so no command reaches it.
KNOWN_UNREGISTERED = {"DataCollectionProcessor"}


class _Response:
    def json(self):
        return {"class": "GUIDResponse", "guid": "process-guid"}


class _Client:
    """The real ProductManager with its HTTP call captured; every name resolves to `guid of <name>`."""

    def __init__(self, monkeypatch):
        monkeypatch.setattr(ProductManager, "check_connection", lambda self: "test")
        self.product_manager = ProductManager("view-server", "https://localhost:1", "user", "pwd")
        self.sent = []

        async def capture(method, url, payload=None, *args, **kwargs):
            self.sent.append((method, url, json.loads(payload)))
            return _Response()

        self.product_manager._async_make_request = capture

    async def __async_get_guid__(self, qualified_name=None, display_name=None, **kwargs):
        return f"guid of {qualified_name or display_name}"


def _commands(text):
    return [c for c in UniversalExtractor(text).extract_commands() if c.is_command]


async def _process(text, monkeypatch):
    client = _Client(monkeypatch)
    results = await setup_dispatcher(client).dispatch_batch(_commands(text), {"directive": "process"})
    return results, client.sent


def _markdown(kind, *more):
    parts = [("Digital Product", "Weekly Data"), ("Subscription Kind", kind), ("Display Name", "Refresh"),
             ("Identifier", "REFRESH"), *more]
    return "\n___\n\n## Create Subscription Type\n\n" + "".join(f"### {k}\n{v}\n\n" for k, v in parts) + "___\n"


def test_the_command_is_registered():
    assert setup_dispatcher(None).processors["Create Subscription Type"] is SubscriptionTypeProcessor


@pytest.mark.asyncio
@pytest.mark.parametrize("label", ["Minimum Notification Interval", "Subscription Notification Interval"])
@pytest.mark.parametrize("kind, path, more, expected", [
    ("ONE_TIME", "one-time", [], {}),
    ("PERIODIC", "periodic", ["interval"], {"minimumNotificationInterval": 1440}),
    ("ONGOING_UPDATE", "ongoing-update", ["interval", ("Monitored Resources", "- Table A\n- Table B")],
     {"minimumNotificationInterval": 1440, "monitoredResourceGUIDs": ["guid of Table A", "guid of Table B"]}),
])
async def test_each_kind_sends_its_request(label, kind, path, more, expected, monkeypatch):
    more = [(label, "1440") if m == "interval" else m for m in more]
    results, sent = await _process(_markdown(kind, *more), monkeypatch)

    assert [r["status"] for r in results] == ["success"], results
    [(method, url, body)] = sent
    assert method == "POST"
    assert url.endswith(f"/product-manager/digital-products/guid of Weekly Data/subscription-types/{path}")
    # "notificationInterval" is the name Egeria used before 6.3, still sent beside the current one; the other two are
    # on every request.
    body = {k: v for k, v in body.items()
            if k not in ("notificationInterval", "forLineage", "forDuplicateProcessing")}
    assert body == {"class": "NewSubscriptionTypeRequestBody", "identifier": "REFRESH", "displayName": "Refresh",
                    **expected}


@pytest.mark.asyncio
async def test_the_coco_data_hub_commands_all_reach_egeria(monkeypatch):
    text = COCO.read_text(encoding="utf-8")
    results, sent = await _process(text, monkeypatch)

    assert len(results) == 68
    assert [r for r in results if r["status"] != "success"] == []
    assert Counter(url.rsplit("/", 1)[1] for _, url, _ in sent) == {
        "one-time": 1, "periodic": 39, "ongoing-update": 28}
    for _, url, body in sent:
        assert body["licenseTypeGUID"] and body["serviceLevelObjectiveGUID"], body
        if not url.endswith("/one-time"):
            assert body["minimumNotificationInterval"] > 0, body
        if url.endswith("/ongoing-update"):
            assert body["monitoredResourceGUIDs"], body


def test_every_imported_processor_is_registered_for_a_command():
    used = set(setup_dispatcher(None).processors.values())
    unregistered = {name for name, cls in vars(dr_egeria).items()
                    if isinstance(cls, type) and issubclass(cls, AsyncBaseCommandProcessor)
                    and cls is not AsyncBaseCommandProcessor and cls not in used}
    assert unregistered == KNOWN_UNREGISTERED
