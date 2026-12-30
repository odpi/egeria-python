# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Runs a Dr.Egeria document through the real extractor, dispatcher, processors and pyegeria clients, and records the
requests pyegeria would send. Loaded by file path from the tests. No live server: every read answers "nothing found",
unless the test gives its answer, and every write answers with NEW_GUID.
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any, Dict, List

import httpx

from md_processing.dr_egeria import setup_dispatcher
from md_processing.md_processing_utils.common_md_utils import clear_element_dictionary
from md_processing.v2.extraction import UniversalExtractor
from md_processing.v2.processors import AsyncBaseCommandProcessor
from pyegeria import EgeriaTech
from pyegeria.core._base_server_client import BaseServerClient

PLATFORM = "https://localhost:1"
ROOT = f"{PLATFORM}/servers/view-server/api/open-metadata/"
NEW_GUID = "0a9e9a52-0000-4000-8000-00000000c0de"
_WRITE_CLASS = re.compile(r"^(New|Update|Delete|Template)")
_WRITE_PATH = re.compile(r"/(attach|detach|likes|ratings|remove|delete|update)(/|\?|$)|/tags/|/questions/[^/]+/answers/|/clear-(value|map-name|map-value)/")


def guid_of(name: str) -> str:
    """The guid the fake Egeria gives an element it is told about."""
    return str(uuid.uuid5(uuid.NAMESPACE_OID, name))


class Wire:
    """What a document sent, and how each command ended."""

    def __init__(self):
        self.writes: List[Dict[str, Any]] = []
        self.results: List[Dict[str, Any]] = []

    def paths(self) -> List[str]:
        return [w["path"] for w in self.writes]


async def run_document(monkeypatch, text: str, names=(), directive: str = "process", reads=None) -> Wire:
    """Run `text`; only the elements in `names` exist. `reads` maps part of a path to the answer for a read of it.
    Returns the recorded writes and the command results."""
    wire = Wire()

    async def make_request(self, method, endpoint, payload=None, *args, **kwargs):
        body = json.loads(payload) if isinstance(payload, str) and payload[:1] in "{[" else payload
        path = endpoint.replace(ROOT, "")
        cls = str((body or {}).get("class", "")) if isinstance(body, dict) else ""
        if _WRITE_CLASS.match(cls) or _WRITE_PATH.search(path):
            wire.writes.append({"method": method, "path": path, "body": body})
            answer = {"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": NEW_GUID}
        else:
            answer = {"class": "OpenMetadataRootElementsResponse", "relatedHTTPCode": 200, "elements": []}
            answer = next((a for part, a in (reads or {}).items() if part in path), answer)
        return httpx.Response(200, json=answer, request=httpx.Request(method, endpoint))

    async def resolve(self, name, tech_type=None):
        return guid_of(name) if name in names else None

    async def no_values(self, *args, **kwargs):
        raise RuntimeError("offline: use the spec's own values")

    monkeypatch.setattr(BaseServerClient, "_async_make_request", make_request)
    monkeypatch.setattr(BaseServerClient, "check_connection", lambda self: "test", raising=False)
    monkeypatch.setattr(AsyncBaseCommandProcessor, "resolve_element_guid", resolve)
    client = EgeriaTech("view-server", PLATFORM, "user", "pwd")
    for method in ("_async_validate_metadata_value", "_async_validate_metadata_map_value",
                   "_async_get_valid_metadata_values"):
        monkeypatch.setattr(type(client.valid_metadata), method, no_values, raising=False)
    clear_element_dictionary()
    commands = [c for c in UniversalExtractor(text).extract_commands() if c.is_command]
    assert commands, "the document has no command"
    wire.results = await setup_dispatcher(client).dispatch_batch(commands, {"directive": directive})
    clear_element_dictionary()
    return wire
