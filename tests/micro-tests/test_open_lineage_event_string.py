"""publish_open_lineage_event_string sends the event's JSON as the request body, unchanged.

Egeria hands the body of publish-event-string to the listeners as it arrives, so a wrapper object or a quoted string
reaches them as something that isn't an Open Lineage event.
"""
import json
from types import SimpleNamespace

import httpx
import pytest

from pyegeria.omvs.runtime_manager import RuntimeManager

GUID = "00000000-0000-0000-0000-000000000001"
ROOT = "https://egeria/servers/vs/api/open-metadata/runtime-manager"
# Odd spacing, key order and a non-ASCII name: any re-writing of the JSON would change these.
EVENT = '{ "eventType":"START",  "eventTime": "2026-12-30T10:00:00.000Z",\n "job": {"name": "caf\u00e9", "namespace": "n"} }'


@pytest.fixture
def manager():
    sent = []

    def answer(request):
        sent.append(request)
        return httpx.Response(200, json={"class": "VoidResponse", "relatedHTTPCode": 200})

    class Offline(RuntimeManager):
        session = None      # in place of the real one, which opens a connection to the platform

    m = Offline.__new__(Offline)
    m.runtime_command_root = ROOT
    m.session = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    m.headers = {"Content-Type": "application/json"}
    m.text_headers = {"Content-Type": "text/plain"}
    m.timeout, m.token_src, m.user_id = 5, None, "tester"
    return SimpleNamespace(client=m, sent=sent)


def test_the_event_string_is_the_body_exactly_as_given(manager):
    manager.client.publish_open_lineage_event_string(EVENT, server_guid=GUID)
    [request] = manager.sent
    assert request.content == EVENT.encode("utf-8")
    assert str(request.url) == f"{ROOT}/integration-daemons/{GUID}/open-lineage-events/publish-event-string"
    assert request.headers["content-type"] == "application/json"


def test_a_body_given_as_a_dict_is_sent_as_the_event(manager):
    event = json.loads(EVENT)
    manager.client.publish_open_lineage_event_string("", server_guid=GUID, body=event)
    [request] = manager.sent
    assert json.loads(request.content) == event


def test_the_event_as_a_dict_goes_to_publish_event(manager):
    event = json.loads(EVENT)
    manager.client.publish_open_lineage_event(event, server_guid=GUID)
    [request] = manager.sent
    assert str(request.url).endswith("/open-lineage-events/publish-event")
    assert json.loads(request.content) == event
