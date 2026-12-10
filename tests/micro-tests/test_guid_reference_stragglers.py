# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Three GUID-or-name decisions still assumed a bare UUID; Egeria 6.4 returns "<TypeName>-<uuid>".

export_dcat._read_scope, SecurityOfficer._async_resolve_statement_of_applicability and
DataDiscovery._async_resolve_guid each took a type-prefixed GUID for a name and looked it up by name, which
finds nothing. They now use is_guid_reference, as the Dr.Egeria processors already do.
"""
import asyncio

import pytest

from pyegeria.omvs.data_discovery import DataDiscovery
from pyegeria.omvs.security_officer import SecurityOfficer
from pyegeria.view import export_dcat

PREFIXED = "Collection-5d2a1857-27fb-4615-aaae-e90e362f09b5"
PLAIN = "5d2a1857-27fb-4615-aaae-e90e362f09b5"
NAME = "Coco::Scope::Sales"
NAME_ENDING_IN_UUID = "Run-Extract-5d2a1857-27fb-4615-aaae-e90e362f09b5"


class _DcatClient:
    user_id = "test-user"

    def __init__(self):
        self.by_guid = []

    def get_collection_by_guid(self, guid, **_kw):
        self.by_guid.append(guid)
        return {"elementHeader": {"guid": guid}}


@pytest.mark.parametrize("scope", [PREFIXED, PLAIN])
def test_export_dcat_reads_a_prefixed_or_plain_guid_scope_by_guid(scope):
    client = _DcatClient()
    assert export_dcat._read_scope(client, scope) == {"elementHeader": {"guid": scope}}
    assert client.by_guid == [scope]


@pytest.mark.parametrize("scope", [NAME, NAME_ENDING_IN_UUID])
def test_export_dcat_reads_a_name_scope_by_unique_name(scope, monkeypatch):
    seen = []

    class _Found:
        answer = "found"
        element = {"elementHeader": {"guid": PLAIN}}
        reason = ""

    def fake_by_unique_name(client, name, type_name):
        seen.append((name, type_name))
        return _Found()

    monkeypatch.setattr("pyegeria.core.unique_name.by_unique_name", fake_by_unique_name)
    client = _DcatClient()
    try:
        export_dcat._read_scope(client, scope)
    except Exception:  # noqa: BLE001 - only the routing is under test here
        pass
    assert client.by_guid == []
    assert seen == [(scope, "Collection")]


class _SoaStub:
    def __init__(self):
        self.by_name, self.by_guid = [], []

    async def _async_get_statements_of_applicability_by_name(self, name):
        self.by_name.append(name)
        return [{"elementHeader": {"guid": PLAIN}}]

    async def _async_get_statement_of_applicability_by_guid(self, guid, body=None):
        self.by_guid.append(guid)
        return {"elementHeader": {"guid": guid}}


@pytest.mark.parametrize("value, by_name", [(PREFIXED, []), (PLAIN, []), (NAME, [NAME]),
                                            (NAME_ENDING_IN_UUID, [NAME_ENDING_IN_UUID])])
def test_security_officer_resolves_a_prefixed_guid_without_a_name_lookup(value, by_name):
    stub = _SoaStub()
    asyncio.run(SecurityOfficer._async_resolve_statement_of_applicability(stub, value))
    assert stub.by_name == by_name
    assert stub.by_guid == [value if not by_name else PLAIN]


class _DiscoveryStub:
    def __init__(self):
        self.names = []

    async def _async_get_guid_for_name(self, name, type_name):
        self.names.append((name, type_name))
        return PLAIN


@pytest.mark.parametrize("value, looked_up", [(PREFIXED, False), (PLAIN, False), (NAME, True),
                                              (NAME_ENDING_IN_UUID, True)])
def test_data_discovery_resolves_a_prefixed_guid_without_a_name_lookup(value, looked_up):
    stub = _DiscoveryStub()
    got = asyncio.run(DataDiscovery._async_resolve_guid(stub, value, "Asset"))
    assert got == (PLAIN if looked_up else value)
    assert stub.names == ([(value, "Asset")] if looked_up else [])
