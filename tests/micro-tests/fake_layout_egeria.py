# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""A small fake Egeria for the folder layout specification publisher (model 0583): it keeps elements and
relationships, answers the Data Designer creates, updates, attaches and detaches the publisher sends, and the
classification-explorer reads it uses (GUID by unique name, element by GUID, related elements).

It answers only the paths in pyegeria.core.egeria_layout_names; any other request fails the test.
"""
from __future__ import annotations

import itertools
import re
from typing import Any, Optional
from urllib.parse import urlparse, parse_qs

from pyegeria.core import egeria_layout_names as names
from pyegeria.core._exceptions import PyegeriaNotFoundException

PLATFORM = "https://fake-egeria:9443"
VIEW = "fake-view-server"

_CREATES = {names.SPECIFICATIONS: names.DATA_FOLDER_LAYOUT_SPECIFICATION,
            names.SEGMENTS: names.PATH_SEGMENT_SPECIFICATION,
            names.DATA_FIELDS: names.DATA_FIELD,
            names.DATA_CLASSES: names.DATA_CLASS,
            names.DATA_STRUCTURES: names.DATA_STRUCTURE}
_UPDATES = [names.SPECIFICATION_UPDATE, names.SEGMENT_UPDATE, names.DATA_FIELD_UPDATE, names.DATA_CLASS_UPDATE,
            names.DATA_STRUCTURE_UPDATE]
_LINKS = {**{path: rel for rel, path in names.FOLDER_RULE_PATHS.items()},
          names.PATH_SEGMENT_TOKEN_LINK: names.PATH_SEGMENT_TOKEN,
          names.PATH_SEGMENT_CONTENT_LINK: names.PATH_SEGMENT_CONTENT,
          names.EXTENSION_LINK: names.DATA_FOLDER_LAYOUT_EXTENSION,
          names.LAYOUT_DEFINITION_LINK: names.DATA_FOLDER_LAYOUT_DEFINITION,
          names.DATA_CLASS_DEFINITION_LINK: names.DATA_VALUE_DEFINITION,
          names.MEMBER_DATA_FIELD_LINK: names.MEMBER_DATA_FIELD}


def _matcher(path: str) -> re.Pattern:
    """A regex for a names path: each {part} is a group of that name."""
    out, last = "", 0
    for m in re.finditer(r"\{(\w+)\}", path):
        out += re.escape(path[last:m.start()]) + f"(?P<{m.group(1)}>[^/?]+)"
        last = m.end()
    return re.compile(out + re.escape(path[last:]) + "$")


class _Response:
    def __init__(self, body: Any):
        self._body = body

    def json(self) -> Any:
        return self._body


class FakeEgeria:
    """Elements by GUID ({type, properties}) and relationships ([type, end1, end2, properties])."""

    def __init__(self):
        self.elements: dict[str, dict] = {}
        self.relationships: list[list] = []
        self.calls: list[tuple[str, str, Optional[dict]]] = []
        self._guids = (f"guid-{n:04d}" for n in itertools.count(1))
        self.fail_next: Optional[str] = None
        self.update_kinds: list[bool] = []         # mergeUpdate of each update, in order

    # --- helpers for tests ----------------------------------------------------------------------------------
    def add(self, type_name: str, properties: dict) -> str:
        guid = next(self._guids)
        self.elements[guid] = {"type": type_name, "properties": dict(properties)}
        return guid

    def all_named(self, qualified_name: str) -> list[str]:
        return [g for g, e in self.elements.items() if e["properties"].get(names.QUALIFIED_NAME) == qualified_name]

    def by_name(self, qualified_name: str) -> Optional[str]:
        found = self.all_named(qualified_name)
        assert len(found) <= 1, f"two elements are called {qualified_name}"
        return found[0] if found else None

    def of_type(self, type_name: str) -> list[str]:
        return [g for g, e in self.elements.items() if e["type"] == type_name]

    def links(self, rel: str, end1: Optional[str] = None) -> list[list]:
        return [r for r in self.relationships if r[0] == rel and (end1 is None or r[1] == end1)]

    def writes(self) -> list[tuple[str, str, Optional[dict]]]:
        """The calls that change Egeria (not the reads)."""
        return [c for c in self.calls if "classification-explorer" not in c[1]]

    # --- the endpoint -------------------------------------------------------------------------------------------
    async def request(self, method: str, url: str, body: Optional[dict] = None, *args, **kwargs) -> _Response:
        assert method == "POST", f"{method} {url}"
        parsed = urlparse(url)
        prefix = f"/servers/{VIEW}/api/open-metadata/"
        assert url.startswith(PLATFORM) and parsed.path.startswith(prefix), url
        path = parsed.path[len(prefix):]
        self.calls.append((path, url, body))
        if self.fail_next and self.fail_next in path:
            self.fail_next = None
            raise RuntimeError("the fake Egeria was told to fail this request")
        return _Response(self._answer(path, parse_qs(parsed.query), body))

    def _answer(self, path: str, query: dict, body: Optional[dict]) -> Any:
        if path == names.GUID_BY_UNIQUE_NAME:
            assert body["propertyName"] == names.QUALIFIED_NAME
            found = self.all_named(body["propertyValue"])
            if len(found) > 1:                      # as OpenMetadataClient answers: a 404 with its own message id
                raise PyegeriaNotFoundException(None, additional_info={
                    "relatedHTTPCode": 404, "exceptionErrorMessageId": "OPEN-METADATA-404-002",
                    "exceptionErrorMessage": f"OPEN-METADATA-404-002 {len(found)} entities where found"})
            if not found:                           # as Egeria answers it: 200, a GUIDResponse with no guid
                return {"class": "GUIDResponse", "relatedHTTPCode": 200}
            return {"guid": found[0]}
        if path in _CREATES:
            assert body["class"] == "NewElementRequestBody", body
            props = body["properties"]
            assert props["typeName"] == _CREATES[path], (path, props)
            assert self.by_name(props[names.QUALIFIED_NAME]) is None, f"a second {props[names.QUALIFIED_NAME]}"
            guid = self.add(_CREATES[path], {k: v for k, v in props.items() if k not in ("class", "typeName")})
            if body.get("parentGUID"):
                assert body["parentAtEnd1"] is True
                self.relationships.append([body["parentRelationshipTypeName"], body["parentGUID"], guid, {}])
            return {"guid": guid}
        for update in _UPDATES:
            m = _matcher(update).match(path)
            if m:
                guid = next(iter(m.groupdict().values()))
                assert guid in self.elements, path
                assert body["class"] == "UpdateElementRequestBody" and isinstance(body["mergeUpdate"], bool)
                new = {k: v for k, v in body["properties"].items() if k not in ("class", "typeName")}
                if body["mergeUpdate"]:
                    self.elements[guid]["properties"].update(new)
                else:
                    self.elements[guid]["properties"] = new
                self.update_kinds.append(body["mergeUpdate"])
                return {}
        for link, rel in _LINKS.items():
            m = _matcher(link).match(path)
            if m:
                ends = [v for k, v in m.groupdict().items() if k != "verb"]
                assert all(e in self.elements for e in ends), path
                if m["verb"] == "attach":
                    assert not [r for r in self.relationships if r[:3] == [rel, *ends]], f"{rel} attached twice"
                    props = {k: v for k, v in ((body or {}).get("properties") or {}).items() if k != "class"}
                    self.relationships.append([rel, *ends, props])
                else:
                    assert m["verb"] == "detach", path
                    before = len(self.relationships)
                    self.relationships = [r for r in self.relationships if r[:3] != [rel, *ends]]
                    assert len(self.relationships) == before - 1, f"detach of a missing {rel}"
                return {}
        m = _matcher(names.RELATED_ELEMENTS.split("?")[0]).match(path)
        if m:
            guid, rel = m["elementGUID"], m["relationshipTypeName"]
            at_end = query.get("startingAtEnd")
            assert at_end in (["1"], ["2"]), at_end
            start = body.get("startFrom", 0)
            if at_end == ["1"]:         # guid at end 1: the elements at end 2
                found = [self._element(r[2], r[3], rel) for r in self.relationships if r[0] == rel and r[1] == guid]
            else:                       # guid at end 2: the elements at end 1
                found = [self._element(r[1], r[3], rel) for r in self.relationships if r[0] == rel and r[2] == guid]
            page = found[start:start + body.get("pageSize", 100)]
            if not page:
                raise PyegeriaNotFoundException(None)
            return {names.ROOT_ELEMENTS_LIST_KEY: page}
        m = _matcher(names.ELEMENT_BY_GUID).match(path)
        if m:
            if m["elementGUID"] not in self.elements:
                raise PyegeriaNotFoundException(None)
            return {"element": self._element(m["elementGUID"])}
        raise AssertionError(f"the fake Egeria has no answer for {path}")

    def _element(self, guid: str, relationship_properties: Optional[dict] = None, rel: str = "") -> dict:
        e = self.elements[guid]
        out = {"elementHeader": {"guid": guid, "type": {"typeName": e["type"]}}, "properties": dict(e["properties"])}
        if relationship_properties is not None:     # as Egeria returns them: with the relationship's typeName
            out["relatedBy"] = {"relationshipProperties": {"class": f"{rel}Properties", "typeName": rel,
                                                           **relationship_properties}}
        return out


class FakeClient:
    """What the publisher needs of a pyegeria client."""

    def __init__(self, egeria: FakeEgeria):
        self.platform_url, self.view_server, self.egeria = PLATFORM, VIEW, egeria

    async def _async_make_request(self, method: str, url: str, body: Optional[dict] = None, *args, **kwargs):
        return await self.egeria.request(method, url, body)
