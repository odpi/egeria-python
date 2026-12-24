# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""A lookup refused for the sign-in or its permissions is not remembered by any gate (refused_lookup.why_refused)."""
import json

import httpx
import pytest

from pyegeria.core import egeria_6_4_gate as version_gate
from pyegeria.core import egeria_layout_gate as layout_gate
from pyegeria.core import egeria_layout_names as names
from pyegeria.core import paging
from pyegeria.core._exceptions import (
    PyegeriaAPIException,
    PyegeriaClientException,
    PyegeriaConnectionException,
    PyegeriaUnauthorizedException,
)
from pyegeria.core.refused_lookup import why_refused

pytestmark = pytest.mark.unit

ABOUT = json.dumps({"version": "6.4.0", "time": "2026-12-20T00:00:00Z"})
DOWN = PyegeriaConnectionException({}, {}, Exception("down"))


def response(body, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=body, request=httpx.Request("GET", "https://platform.test/x"))


def wrapped(code: int, exception_class: str = "org.example.UserNotAuthorizedException") -> dict:
    return {"class": "VoidResponse", "relatedHTTPCode": code, "exceptionClassName": exception_class}


OTHER_403 = wrapped(403, "org.example.InvalidParameterException")     # ISSUE-142: a 403 that isn't about permission


FORMS = {
    "unauthorized": lambda code: PyegeriaUnauthorizedException(response({}, code), {}, {"relatedHTTPCode": code}),
    "bare-status": lambda code: PyegeriaClientException(response({}, code), {}, {}),
    "api-error": lambda code: PyegeriaAPIException(response(wrapped(code)), {}, additional_info=wrapped(code)),
    "inside-an-answer": lambda code: json.dumps(wrapped(code)),
}


class Client:
    platform_url, view_server = "https://platform.test", "view"

    def __init__(self, result):
        self.result, self.calls = result, 0

    def _answer(self):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    def get_platform_origin(self):
        return self._answer()

    async def async_get_platform_origin(self):
        return self._answer()

    async def _async_make_request(self, *_args, **_kw):
        return response(json.loads(self._answer()))


async def paging_now(client):
    return paging.platform_fixes(client)


#: the call, its answer for a 6.4.0 platform, its answer when unknown
PLACES = {
    "version": (version_gate.async_egeria_6_4_status, (True, "6.4.0", Client.platform_url), (None, "", Client.platform_url)),
    "paging": (paging_now, paging.fixes_from_about(ABOUT), paging.NO_FIXES),
    "paging-async": (paging.async_platform_fixes, paging.fixes_from_about(ABOUT), paging.NO_FIXES),
}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.delenv(paging.GATE_OVERRIDE_ENV, raising=False)
    clear = (version_gate.clear_cache, layout_gate.clear_cache, paging._GATE_CACHE.clear)
    for c in clear:
        c()
    yield
    for c in clear:
        c()


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("code", [401, 403])
async def test_a_refused_read_is_not_remembered(place, form, code):
    ask, right, unknown = PLACES[place]
    assert right != unknown
    refused = Client(FORMS[form](code))
    assert await ask(refused) == unknown and await ask(refused) == unknown
    assert refused.calls == 2                                  # asked again each time
    assert await ask(Client(ABOUT)) == right                    # a good sign-in gets the answer straight away


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("result", [DOWN, "", PyegeriaClientException(response({}, 500), {}, {}),
                                    PyegeriaAPIException(response(OTHER_403), {}, additional_info=OTHER_403)],
                         ids=["no-connection", "empty", "error-500", "another-403"])
async def test_any_other_failure_is_remembered_as_before(place, result):
    ask, _right, unknown = PLACES[place]
    failing, later = Client(result), Client(ABOUT)
    assert await ask(failing) == unknown and await ask(later) == unknown
    assert (failing.calls, later.calls) == (1, 0)


@pytest.mark.parametrize("place", PLACES)
async def test_the_right_answer_is_still_shared(place):
    ask, right, _unknown = PLACES[place]
    second = Client(FORMS["unauthorized"](401))
    assert await ask(Client(ABOUT)) == right and await ask(second) == right and second.calls == 0


@pytest.mark.parametrize("code", [401, 403])
@pytest.mark.parametrize("method", sorted(paging.GATED_TRUSTED_METHODS))
async def test_a_paged_read_is_as_careful_as_before_when_refused_and_right_straight_after(method, code):
    careful = paging._paging(method, promoted=False)
    refused, signed_in = Client(FORMS["unauthorized"](code)), Client(ABOUT)
    assert paging.paging_for(method, refused) == careful and await paging.async_paging_for(method, refused) == careful
    assert refused.calls == 2                                  # one version read for each paged read, until one is answered
    assert paging.paging_for(method, signed_in) == await paging.async_paging_for(method, signed_in) == {"end_policy": "trusted"}
    assert signed_in.calls == 1                                # answered, so remembered


@pytest.mark.parametrize("code, why", [(401, "sign-in"), (403, "permission")])
async def test_the_layout_gate_reads_a_bare_status_too(code, why):
    refused = Client(FORMS["bare-status"](code))
    assert await layout_gate.async_specification_types_answer(refused) == (None, why)
    signed_in = Client(json.dumps({"typeDef": {"name": names.SPECIFICATION_CAPABILITY_TYPE}}))
    assert await layout_gate.async_specification_types_answer(signed_in) == (True, "")


@pytest.mark.parametrize("result", [None, "", "not json", b"[401]", "401", {"relatedHTTPCode": 404}, {"relatedHTTPCode": 200}, OTHER_403, DOWN, ValueError("x")])
def test_anything_else_is_not_a_refusal(result):
    assert why_refused(result) == ""
