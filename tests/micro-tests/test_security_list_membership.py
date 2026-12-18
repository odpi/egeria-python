# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""
Add or remove one user in one security list (odpi/egeria #9513), and what set_user_account sends for an empty or
missing part of an account.

No live server: the client's own HTTP session is given a transport that records each request, so the URL, method and
body are the ones that would go on the wire. URLs are from SecurityOfficerResource.java.
"""
import json

import httpx
import pytest

from pyegeria.core._exceptions import (
    PyegeriaBadRequestException,
    PyegeriaClientException,
    PyegeriaInvalidParameterException,
    PyegeriaNotFoundException,
    PyegeriaUnauthorizedException,
)
from pyegeria.core._globals import NO_ELEMENTS_FOUND
from pyegeria.models import UserAccountRequestBody
from pyegeria.omvs.security_officer import SecurityOfficer

pytestmark = pytest.mark.unit

ACCOUNTS = "/servers/view-server/api/open-metadata/security-officer/platforms/platform-guid/user-accounts"
OK = {"class": "VoidResponse", "relatedHTTPCode": 200}
CALLS = [("add_user_to_security_list", "add"), ("remove_user_from_security_list", "remove")]


def _client(monkeypatch, reply=None, status=200):
    monkeypatch.setattr(SecurityOfficer, "check_connection", lambda self: "test")
    client = SecurityOfficer("view-server", "https://localhost:1", "garygeeke", token="a-token")
    requests: list[httpx.Request] = []

    def handler(request):
        requests.append(request)
        return httpx.Response(status, json=reply or OK)

    client.session = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client, requests


@pytest.mark.parametrize("method, action", CALLS)
def test_posts_to_the_exact_url_with_no_body(monkeypatch, method, action):
    client, requests = _client(monkeypatch)

    result = getattr(client, method)("A platform", "peterprofile", "assetOwners", platform_guid="platform-guid")

    assert result is None
    assert len(requests) == 1
    assert requests[0].method == "POST"
    assert requests[0].url.raw_path.decode() == f"{ACCOUNTS}/peterprofile/security-lists/assetOwners/{action}"
    assert requests[0].content == b""


@pytest.mark.parametrize("method, action", CALLS)
@pytest.mark.asyncio
async def test_user_id_and_list_name_are_encoded_once(monkeypatch, method, action):
    client, requests = _client(monkeypatch)

    await getattr(client, f"_async_{method}")("A platform", "peter/p?x#y", "data 100% owners/EU", "platform-guid")

    assert requests[0].url.raw_path.decode() == (
        f"{ACCOUNTS}/peter%2Fp%3Fx%23y/security-lists/data%20100%25%20owners%2FEU/{action}")
    assert requests[0].url.query == b""


@pytest.mark.parametrize("method, action", CALLS)
@pytest.mark.parametrize("http_code, exception_class, expected", [
    (400, "InvalidParameterException", PyegeriaBadRequestException),
    (403, "UserNotAuthorizedException", PyegeriaUnauthorizedException),
])
def test_egeria_refusal_is_raised_with_its_reason(monkeypatch, method, action, http_code, exception_class, expected):
    reason = "The security list assetOwnerz is not defined"
    client, _ = _client(monkeypatch, {
        "class": "VoidResponse", "relatedHTTPCode": http_code,
        "exceptionClassName": f"org.odpi.openmetadata.frameworks.openmetadata.ffdc.{exception_class}",
        "exceptionErrorMessage": reason,
    })

    with pytest.raises(expected) as raised:
        getattr(client, method)("A platform", "peterprofile", "assetOwnerz", platform_guid="platform-guid")

    assert reason in str(raised.value.additional_info)


@pytest.mark.parametrize("method, action", CALLS)
@pytest.mark.parametrize("status", [400, 404])
def test_bare_http_error_is_raised(monkeypatch, method, action, status):
    """404: an Egeria without the call. 400: an encoded slash is refused before it reaches the call."""
    client, _ = _client(monkeypatch, {"status": status}, status=status)

    with pytest.raises(PyegeriaClientException):
        getattr(client, method)("A platform", "peterprofile", "a/b", platform_guid="platform-guid")


@pytest.mark.parametrize("method, action", CALLS)
@pytest.mark.parametrize("user_id, list_name", [("", "assetOwners"), (None, "assetOwners"),
                                                ("peterprofile", ""), ("peterprofile", None)])
def test_missing_user_or_list_is_refused_before_sending(monkeypatch, method, action, user_id, list_name):
    client, requests = _client(monkeypatch)

    with pytest.raises(PyegeriaInvalidParameterException):
        getattr(client, method)("A platform", user_id, list_name, platform_guid="platform-guid")

    assert requests == []


@pytest.mark.parametrize("method, action", CALLS)
def test_platform_is_looked_up_by_name(monkeypatch, method, action):
    client, requests = _client(monkeypatch)
    asked = []

    async def lookup(name, property_name=None, **kwargs):
        asked.append(name)
        return "platform-guid" if name == "A platform" else NO_ELEMENTS_FOUND

    client._async_get_guid_for_name = lookup

    getattr(client, method)("A platform", "peterprofile", "assetOwners")
    with pytest.raises(PyegeriaNotFoundException):
        getattr(client, method)("No such platform", "peterprofile", "assetOwners")

    assert asked == ["A platform", "No such platform"]
    assert [r.url.raw_path.decode() for r in requests] == [
        f"{ACCOUNTS}/peterprofile/security-lists/assetOwners/{action}"]


@pytest.mark.parametrize("as_model", [False, True])
def test_set_user_account_sends_empty_parts_and_omits_missing_ones(monkeypatch, as_model):
    """Empty means "remove them all" and missing means "keep them" in #9513, so the two must stay different."""
    client, requests = _client(monkeypatch)
    account = {"class": "OpenMetadataUserAccount", "userId": "peterprofile"}

    for extra in ({"securityRoles": [], "securityGroups": [], "secrets": {}}, {}):
        body = {"class": "UserAccountRequestBody", "userAccount": {**account, **extra}}
        client.set_user_account("A platform", UserAccountRequestBody(**body) if as_model else body,
                                platform_guid="platform-guid")
        assert json.loads(requests[-1].content) == body
