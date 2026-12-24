# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""The capability gate for the directory layout types: "needs an Egeria with the layout types", in words.

The layout types are defined on odpi/egeria main as of c1bea4b08b (6.4-SNAPSHOT line). A platform's version string
does not tell a build with them from one without, so the gate asks the platform itself: one read-only lookup of the
LayoutStandardRule type definition (Valid Metadata, ``open-metadata-types/name/LayoutStandardRule``), cached per
platform and view server.

The answer:

* True: the type definition is there. The request is sent.
* False: the platform answered that it does not know the type. The request is refused locally, in words, and
  nothing is sent.
* None (unknown): the lookup failed for another reason (a network error, a server that does not serve Valid
  Metadata). The request is sent, and Egeria answers for itself. Unknown is never reported as "no".

An answer about the platform is remembered. A lookup refused for the sign-in or its permissions (401, 403) says nothing
about the platform, so it is unknown and is not remembered: the next call asks again. :func:`async_layout_types_answer`
and :func:`async_specification_types_answer` also say why an answer is unknown (:class:`TypesAnswer`).

Every layout method in pyegeria asks here first, through :func:`async_require_layout_types`.

The specification model (0583) has its own gate, on the DataFolderLayoutSpecification type, with the same three
answers: :func:`async_specification_types_status` and :func:`async_require_specification_types`. LayoutStandardRule
alone does not tell the models apart, since 6.4 platforms without 0583 have it too. On a platform WITH 0583 a layout
written the template way is ignored by the folder survey, so :func:`async_refuse_template_layout` refuses to write one
there, with words that say to publish a specification instead.
"""
from __future__ import annotations

import time
from typing import Any, NamedTuple, Optional

from loguru import logger

from pyegeria.core import egeria_layout_names as names
from pyegeria.core.egeria_6_4_bodies import e64_url, refuse

GATE_TTL_SECONDS = 3600          # a definite answer
GATE_FAILED_TTL_SECONDS = 60     # an unknown answer is asked again soon

WHY_SIGN_IN = "sign-in"          # the lookup was refused with 401: the sign-in is missing, wrong or expired
WHY_PERMISSION = "permission"    # the lookup was refused with 403
WHY_FAILED = "failed"            # anything else
_REFUSED = {"401": WHY_SIGN_IN, "403": WHY_PERMISSION}


class TypesAnswer(NamedTuple):
    """Whether a platform has a type: `answer` True | False | None (unknown). `why` is "" unless the answer is None, and
    then WHY_SIGN_IN, WHY_PERMISSION or WHY_FAILED: a code for the caller to put in words, never Egeria's own text."""

    answer: Optional[bool]
    why: str = ""


_CACHE: dict[tuple, tuple[float, TypesAnswer]] = {}      # (platform URL, view server[, type]) -> (expires, answer)


def layout_types_words(what: str, platform_url: str = "") -> str:
    """The one sentence every refusal uses."""
    where = f"the platform at {platform_url}" if platform_url else "this platform"
    return (f"{what} needs an Egeria with the directory layout types (LayoutStandardRule, DirectorySchemaType, "
            f"PathSegmentAttribute): {where} does not define {names.CAPABILITY_TYPE}. Nothing was sent to Egeria.")


def specification_types_words(what: str, platform_url: str = "") -> str:
    """The one sentence every refusal of the specification model uses."""
    where = f"the platform at {platform_url}" if platform_url else "this platform"
    return (f"{what} needs an Egeria with the folder layout specification types (0583: "
            f"{names.DATA_FOLDER_LAYOUT_SPECIFICATION}, {names.PATH_SEGMENT_SPECIFICATION}): {where} does not define "
            f"{names.SPECIFICATION_CAPABILITY_TYPE}. Nothing was sent to Egeria.")


#: The Dr.Egeria command that publishes a layout the 0583 way; the template refusal names it.
PUBLISH_SPECIFICATION_COMMAND = "Publish Layout Specification"


def template_layout_words(what: str, platform_url: str = "") -> str:
    """The refusal of a template-model write on a platform with the specification model."""
    where = f"the platform at {platform_url}" if platform_url else "this platform"
    return (f"{what} writes a layout the template way ({names.DIRECTORY_SCHEMA_TYPE} with "
            f"{names.PATH_SEGMENT_ATTRIBUTE}s), but {where} has the folder layout specification types (0583), and its "
            f"folder survey no longer checks a layout written that way. Publish it as a specification instead "
            f"with the Dr.Egeria command {PUBLISH_SPECIFICATION_COMMAND!r} (or pyegeria.layout.publish). Nothing was "
            f"sent to Egeria.")


def answer_from_lookup(response_json: Any, type_name: str = names.CAPABILITY_TYPE) -> Optional[bool]:
    """Read a type-lookup response: True when it carries the `type_name` definition, False when the platform says it
    has none, None when the answer can't be read."""
    if not isinstance(response_json, dict):
        return None
    type_def = response_json.get("typeDef")
    if isinstance(type_def, dict):
        return True if type_def.get("name") == type_name else None
    if response_json.get("relatedHTTPCode") == 404:
        return False
    if "typeDef" in response_json and type_def is None:
        return False
    return None


def why_refused(result: Any) -> str:
    """WHY_SIGN_IN, WHY_PERMISSION, or "" when a lookup was not refused. `result` is what it gave: the exception it raised,
    or the body of an answer that arrived normally (Egeria can put an error inside one).

    Egeria also uses 403 for errors that have nothing to do with permission (ISSUE-142), so a 403 that names an exception
    class other than UserNotAuthorizedException is not a refusal."""
    if isinstance(result, BaseException):
        # Egeria's own code, else the HTTP status: a bare 403 is a PyegeriaClientException, which has only the status
        code = getattr(result, "related_http_code", None) or getattr(result, "http_status_code", None)
        result = getattr(result, "additional_info", None)
    else:
        code = result.get("relatedHTTPCode") if isinstance(result, dict) else None
    named = str(result.get("exceptionClassName") or "") if isinstance(result, dict) else ""
    if str(code) == "403" and named and not named.endswith("UserNotAuthorizedException"):
        return ""
    return _REFUSED.get(str(code), "")


async def async_layout_types_status(client: Any) -> Optional[bool]:
    """Whether the client's platform has the layout types: True | False | None (unknown). Never raises."""
    return (await async_layout_types_answer(client)).answer


async def async_specification_types_status(client: Any) -> Optional[bool]:
    """Whether the client's platform has the specification model (0583): True | False | None (unknown). Never
    raises."""
    return (await async_specification_types_answer(client)).answer


async def async_layout_types_answer(client: Any) -> TypesAnswer:
    """:func:`async_layout_types_status`, with why when it is unknown. Never raises."""
    return await _async_type_answer(client, names.CAPABILITY_TYPE)


async def async_specification_types_answer(client: Any) -> TypesAnswer:
    """:func:`async_specification_types_status`, with why when it is unknown. Never raises."""
    return await _async_type_answer(client, names.SPECIFICATION_CAPABILITY_TYPE)


async def _async_type_answer(client: Any, type_name: str) -> TypesAnswer:
    platform_url = getattr(client, "platform_url", None)
    view_server = getattr(client, "view_server", None)
    if not isinstance(platform_url, str) or not platform_url or not isinstance(view_server, str) or not view_server:
        return TypesAnswer(None, WHY_FAILED)
    key = (platform_url, view_server) if type_name == names.CAPABILITY_TYPE else (platform_url, view_server, type_name)
    hit = _CACHE.get(key)
    if hit is not None and hit[0] > time.monotonic():
        return hit[1]

    from pyegeria.core._exceptions import PyegeriaNotFoundException
    answer: Optional[bool] = None
    refused = ""
    try:
        url = e64_url(platform_url, view_server, names.TYPE_DEF_BY_NAME, typeName=type_name)
        response = await client._async_make_request("GET", url)
        body = response.json()
        refused = why_refused(body)
        answer = None if refused else answer_from_lookup(body, type_name)
    except PyegeriaNotFoundException:
        answer = False
    except Exception as e:  # noqa: BLE001 -- any other failure is "unknown", never "no"
        refused = why_refused(e)
        logger.debug(f"Layout types gate: could not look up {type_name} at {platform_url}: {e}")
    if refused:                                          # about this sign-in, not the platform: not remembered
        return TypesAnswer(None, refused)
    found = TypesAnswer(answer, "" if answer is not None else WHY_FAILED)
    ttl = GATE_TTL_SECONDS if answer is not None else GATE_FAILED_TTL_SECONDS
    _CACHE[key] = (time.monotonic() + ttl, found)
    return found


async def async_require_layout_types(client: Any, method: str) -> None:
    """Refuse locally, in words, when the platform does not have the layout types. Unknown lets the request go."""
    if await async_layout_types_status(client) is False:
        refuse(method, layout_types_words(method, getattr(client, "platform_url", "")))


async def async_require_specification_types(client: Any, method: str) -> None:
    """Refuse locally, in words, when the platform does not have the specification model. Unknown lets the request
    go."""
    if await async_specification_types_status(client) is False:
        refuse(method, specification_types_words(method, getattr(client, "platform_url", "")))


async def async_refuse_template_layout(client: Any, method: str) -> None:
    """A template-model layout write: refused where the folder survey would ignore it (the platform has 0583), and
    where the platform has no layout types at all. Unknown lets the request go."""
    await async_require_layout_types(client, method)
    if await async_specification_types_status(client) is True:
        refuse(method, template_layout_words(method, getattr(client, "platform_url", "")))


def set_status(platform_url: str, view_server: str, answer: Optional[bool], ttl: float = GATE_TTL_SECONDS,
               type_name: str = names.CAPABILITY_TYPE) -> None:
    """Record an answer for a platform (tests; a caller that already knows)."""
    key = (platform_url, view_server) if type_name == names.CAPABILITY_TYPE else (platform_url, view_server, type_name)
    _CACHE[key] = (time.monotonic() + ttl, TypesAnswer(answer, "" if answer is not None else WHY_FAILED))


def clear_cache() -> None:
    """Forget every platform's answer (tests; a platform upgraded in place)."""
    _CACHE.clear()
