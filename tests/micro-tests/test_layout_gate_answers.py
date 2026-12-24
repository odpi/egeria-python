# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""The layout types gate says why an answer is unknown, and remembers only what is about the platform (egeria_layout_gate)."""
import httpx
import pytest

from pyegeria.core import egeria_layout_gate as gate
from pyegeria.core import egeria_layout_names as names
from pyegeria.core._exceptions import (
    PyegeriaAPIException,
    PyegeriaClientException,
    PyegeriaConnectionException,
    PyegeriaUnauthorizedException,
)

pytestmark = pytest.mark.unit

SPEC = names.SPECIFICATION_CAPABILITY_TYPE
GATES = [(gate.async_layout_types_answer, gate.async_layout_types_status, names.CAPABILITY_TYPE),
         (gate.async_specification_types_answer, gate.async_specification_types_status, SPEC)]


def response(body, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=body, request=httpx.Request("GET", "https://platform.test/x"))


class Client:
    platform_url, view_server = "https://platform.test", "view"

    def __init__(self, result):
        self.result, self.calls = result, 0

    async def _async_make_request(self, *_args, **_kw):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return response(self.result)


def raised(code: int):
    return PyegeriaUnauthorizedException(response({}, code), {}, {"relatedHTTPCode": code})


def wrapped(code: int, exception_class: str = "") -> dict:
    return {"class": "VoidResponse", "relatedHTTPCode": code, **({"exceptionClassName": exception_class} if exception_class else {})}


def raised_as_an_api_error(code: int):
    return PyegeriaAPIException(response(wrapped(code)), {}, additional_info=wrapped(code))


def raised_with_only_a_status(code: int):
    return PyegeriaClientException(response({}, code), {}, {})


def inside_a_response(code: int):
    return {"class": "TypeDefResponse", "relatedHTTPCode": code, "typeDef": None}


def names_the_refusal(code: int):
    return wrapped(code, "org.example.UserNotAuthorizedException")


OTHER_403 = wrapped(403, "org.example.InvalidParameterException")     # ISSUE-142: a 403 that isn't about permission


@pytest.fixture(autouse=True)
def fresh():
    gate.clear_cache()
    yield
    gate.clear_cache()


@pytest.mark.parametrize("answer_of, status_of, type_name", GATES, ids=["layout-types", "specification-types"])
@pytest.mark.parametrize("make", [raised, raised_as_an_api_error, raised_with_only_a_status, inside_a_response, names_the_refusal])
@pytest.mark.parametrize("code, why", [(401, "sign-in"), (403, "permission")])
async def test_a_refused_lookup_says_why_and_is_not_remembered(answer_of, status_of, type_name, make, code, why):
    refused = Client(make(code))
    assert await answer_of(refused) == (None, why)
    assert await status_of(refused) is None
    assert refused.calls == 2                                        # asked again each time
    signed_in = Client({"typeDef": {"name": type_name}})
    assert await answer_of(signed_in) == (True, "")                   # the real answer, straight away


@pytest.mark.parametrize("result", [PyegeriaConnectionException({}, {}, Exception("down")), {"relatedHTTPCode": 500}, "not an object", OTHER_403,
                                    PyegeriaAPIException(response(OTHER_403), {}, additional_info=OTHER_403)],
                         ids=["no-connection", "error-500", "unreadable", "another-403", "another-403-raised"])
async def test_any_other_failure_is_remembered_with_its_why(result):
    failing = Client(result)
    assert await gate.async_specification_types_answer(failing) == (None, "failed")
    later = Client({"typeDef": {"name": SPEC}})
    assert await gate.async_specification_types_answer(later) == (None, "failed")
    assert (failing.calls, later.calls) == (1, 0)


@pytest.mark.parametrize("result, answer", [({"typeDef": {"name": SPEC}}, True), ({"relatedHTTPCode": 404}, False)])
async def test_an_answer_about_the_platform_is_remembered(result, answer):
    first, second = Client(result), Client(raised(401))
    assert await gate.async_specification_types_answer(first) == (answer, "")
    assert await gate.async_specification_types_answer(second) == (answer, "") and second.calls == 0


async def test_a_client_with_no_platform_has_failed():
    assert await gate.async_specification_types_answer(object()) == (None, "failed")


async def test_a_recorded_unknown_has_failed():
    gate.set_status(Client.platform_url, Client.view_server, None, type_name=SPEC)
    assert await gate.async_specification_types_answer(Client({})) == (None, "failed")
