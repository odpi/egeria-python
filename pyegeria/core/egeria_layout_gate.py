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

Every layout method in pyegeria asks here first, through :func:`async_require_layout_types`.
"""
from __future__ import annotations

import time
from typing import Any, Optional

from loguru import logger

from pyegeria.core import egeria_layout_names as names
from pyegeria.core.egeria_6_4_bodies import e64_url, refuse

GATE_TTL_SECONDS = 3600          # a definite answer
GATE_FAILED_TTL_SECONDS = 60     # an unknown answer is asked again soon

_CACHE: dict[tuple[str, str], tuple[float, Optional[bool]]] = {}   # (platform URL, view server) -> (expires, answer)


def layout_types_words(what: str, platform_url: str = "") -> str:
    """The one sentence every refusal uses."""
    where = f"the platform at {platform_url}" if platform_url else "this platform"
    return (f"{what} needs an Egeria with the directory layout types (LayoutStandardRule, DirectorySchemaType, "
            f"PathSegmentAttribute): {where} does not define {names.CAPABILITY_TYPE}. Nothing was sent to Egeria.")


def answer_from_lookup(response_json: Any) -> Optional[bool]:
    """Read a type-lookup response: True when it carries the LayoutStandardRule definition, False when the platform
    says it has none, None when the answer can't be read."""
    if not isinstance(response_json, dict):
        return None
    type_def = response_json.get("typeDef")
    if isinstance(type_def, dict):
        return True if type_def.get("name") == names.CAPABILITY_TYPE else None
    if response_json.get("relatedHTTPCode") == 404:
        return False
    if "typeDef" in response_json and type_def is None:
        return False
    return None


async def async_layout_types_status(client: Any) -> Optional[bool]:
    """Whether the client's platform has the layout types: True | False | None (unknown). Never raises."""
    platform_url = getattr(client, "platform_url", None)
    view_server = getattr(client, "view_server", None)
    if not isinstance(platform_url, str) or not platform_url or not isinstance(view_server, str) or not view_server:
        return None
    key = (platform_url, view_server)
    hit = _CACHE.get(key)
    if hit is not None and hit[0] > time.monotonic():
        return hit[1]

    from pyegeria.core._exceptions import PyegeriaNotFoundException
    answer: Optional[bool] = None
    try:
        url = e64_url(platform_url, view_server, names.TYPE_DEF_BY_NAME, typeName=names.CAPABILITY_TYPE)
        response = await client._async_make_request("GET", url)
        answer = answer_from_lookup(response.json())
    except PyegeriaNotFoundException:
        answer = False
    except Exception as e:  # noqa: BLE001 -- any other failure is "unknown", never "no"
        logger.debug(f"Layout types gate: could not look up {names.CAPABILITY_TYPE} at {platform_url}: {e}")
    ttl = GATE_TTL_SECONDS if answer is not None else GATE_FAILED_TTL_SECONDS
    _CACHE[key] = (time.monotonic() + ttl, answer)
    return answer


async def async_require_layout_types(client: Any, method: str) -> None:
    """Refuse locally, in words, when the platform does not have the layout types. Unknown lets the request go."""
    if await async_layout_types_status(client) is False:
        refuse(method, layout_types_words(method, getattr(client, "platform_url", "")))


def set_status(platform_url: str, view_server: str, answer: Optional[bool], ttl: float = GATE_TTL_SECONDS) -> None:
    """Record an answer for a platform (tests; a caller that already knows)."""
    _CACHE[(platform_url, view_server)] = (time.monotonic() + ttl, answer)


def clear_cache() -> None:
    """Forget every platform's answer (tests; a platform upgraded in place)."""
    _CACHE.clear()
