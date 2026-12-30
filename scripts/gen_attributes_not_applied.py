#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""
Write md_processing/data/attributes_not_applied.json: the attributes each Dr.Egeria command offers but doesn't use.

    python scripts/gen_attributes_not_applied.py           # write the file (about 30 seconds on 14 cores)
    python scripts/gen_attributes_not_applied.py --check   # exit 1 if it is out of date

Each command is processed against a simulated Egeria (sockets are blocked, nothing is sent anywhere) with only its
required attributes, with all of them, and with a Parent ID and Anchor ID too; then each again with every attribute in
turn added or taken away, with every choice of each fixed-value attribute, and with each optional one left out. An attribute is
listed when that changed no write, no read and nothing in the result, in every run that worked.
The run with everything must have worked, because an attribute can depend on another one.

Not listed, on purpose:
- detach, unlink, declassify, clear and delete commands: a removal has nothing to store;
- Request ID, Merge Update and GUID, which steer Dr.Egeria itself;
- commands the simulation can't run (no catalog template, a file to read, ...): --unmeasured prints them.

"Update X" is measured and listed apart from "Create X": the two can use different attributes.

The file is {attribute: {reason: [commands]}}. The reason is "" where the processor says nothing, and otherwise what it
says when it leaves the attribute out, whatever its value.
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import contextlib
import io
import json
import multiprocessing
import os
import re
import socket
import sys
import tempfile
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TARGET = REPO / "md_processing" / "data" / "attributes_not_applied.json"
STEERING = {"Request ID", "Merge Update", "GUID"}
#: Left out of the run with everything: each sends the command down another path.
_OWN_PATH = {"GUID", "Parent ID", "Anchor ID", "Journal Entry"}
_GUID = "11111111-1111-4111-8111-111111111111"
_READ_PATH = re.compile(r"/(by-[a-z-]+|retrieve|get-[a-z-]+|find-[a-z-]+|lookup[a-z-]*|validate[a-z-]*)(/|$|\?)"
                        r"|/(by|in)-search-string|/types?/|/origin$|valid-metadata-values")
_READ_BODY = re.compile(r"^(Get|Results|SearchString|Filter|Find|Effective)\w*RequestBody$")
_VARYING = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f-]{22}|\d{4}-\d\d-\d\d[-T ]?[\d:.-]*(Z|\+[\d:]+)?|\d{8,}[-T_]?\d*")   # guids, times, clock seconds


def _choices(attribute: dict) -> list:
    """The attribute's valid values."""
    valid = attribute.get("valid_values") or []
    if isinstance(valid, str):
        valid = re.split("[;,]", valid)
    return [str(v).strip() for v in valid if str(v).strip()]


def _value(attribute: dict) -> str:
    """A value the attribute accepts, and not its default."""
    name, style = attribute["name"], attribute.get("style") or "Simple"
    marker, default = "ZZ" + re.sub(r"\W+", "", name), str(attribute.get("default_value"))
    valid = _choices(attribute)
    if name == "Status":
        return "DRAFT"
    if name == "Parent Relationship Type Name":
        return "AttributeForSchema"     # a real one: some attributes go on this link
    if name == "Default Member":
        return "ZZValues"               # one of the set's Values
    if name == "Microflow":
        return "[]"
    if style in ("Reference Name", "Reference Name List", "ID", "GUID") or attribute.get("existing_element"):
        return "REF" + marker if name != "GUID" else str(uuid.uuid5(uuid.NAMESPACE_OID, "guid"))
    if valid:
        return next((v for v in valid if v != default), valid[0])
    if style in ("Bool", "Boolean"):
        return "false" if default.lower() == "true" else "true"
    if "Int" in style:
        return "7"
    if "Float" in style:
        return "7.5"
    if style in ("Dictionary", "Named DICT", "KeyValue"):
        return f"zzkey: {marker}"
    if re.search(r"(Date|Time|Effective From|Effective To)$", name) and name != "Service Time":
        return "2031-01-02T00:00:00Z"
    if style == "Table":
        return "| A | B |\n|---|---|\n| 1 | 2 |"
    return marker


class _Simulation:
    """A dispatcher whose requests go to a list."""

    def __init__(self, home: str):
        for key in [k for k in os.environ if k.startswith(("EGERIA_", "PYEGERIA_"))]:
            del os.environ[key]
        nowhere = "https://dry.invalid:1"
        os.environ.update(HOME=home, PYEGERIA_ROOT_PATH=home, PYEGERIA_CONFIG_DIRECTORY=home, EGERIA_WIDTH="100000",
                          PYEGERIA_DASHBOARD_SHEETS_STORE=f"{home}/sheets.json",
                          PYEGERIA_USER_REPORT_SPECS_DIR=f"{home}/specs", EGERIA_PLATFORM_URL=nowhere,
                          EGERIA_VIEW_SERVER_URL=nowhere, EGERIA_VIEW_SERVER="dry", EGERIA_USER="dry",
                          EGERIA_USER_PASSWORD="dry")
        os.chdir(home)

        def blocked(*args, **kwargs):
            raise OSError("no network in this script")
        socket.socket.connect = socket.create_connection = socket.getaddrinfo = blocked
        sys.path.insert(0, str(REPO))
        from loguru import logger
        logger.remove()
        import httpx
        import md_processing.dr_egeria as dr_egeria
        import md_processing.md_processing_utils.attributes_not_applied as not_applied
        import md_processing.md_processing_utils.md_processing_constants as constants
        from md_processing.md_processing_utils.common_md_utils import clear_element_dictionary
        from md_processing.v2.extraction import UniversalExtractor
        from md_processing.v2.processors import AsyncBaseCommandProcessor
        from pyegeria import EgeriaTech
        from pyegeria.core._base_server_client import BaseServerClient

        self.calls, self.known, self.type_name = [], set(), "Referenceable"
        self.extract, self.forget = UniversalExtractor, clear_element_dictionary
        not_applied.table = lambda: {}      # what the processors say by themselves

        def element(guid=_GUID):
            return {"elementHeader": {"class": "ElementHeader", "guid": guid, "status": "ACTIVE", "origin": {},
                                      "type": {"typeName": self.type_name,
                                               "superTypeNames": ["Referenceable", "OpenMetadataRoot"]},
                                      "versions": {}},
                    "properties": {"class": f"{self.type_name}Properties", "qualifiedName": "QN::dry",
                                   "displayName": "dry"}}

        async def request(client, method, endpoint, payload=None, *args, params=None, **kwargs):
            sent = payload
            if isinstance(sent, str):
                with contextlib.suppress(ValueError):
                    sent = json.loads(sent)
            cls = sent.get("class", "") if isinstance(sent, dict) else ""
            read = (method == "GET" or _READ_PATH.search(endpoint) or _READ_BODY.search(cls)) \
                and not re.search("New|Update|Delete|Template", cls)
            answer = httpx.Request(method, endpoint)
            if "/api/about" in endpoint or endpoint.endswith("/origin"):
                return httpx.Response(200, text="Egeria OMAG Server Platform (version 6.4-SNAPSHOT)", request=answer)
            self.calls.append(["R" if read else "W", method, endpoint, sent, params])
            body = {"class": "GUIDResponse", "relatedHTTPCode": 200, "guid": _GUID}
            if read and re.search("by-search-string|by-name|find|lookup", endpoint):
                body = {"class": "OpenMetadataRootElementsResponse", "relatedHTTPCode": 200, "elements": []}
            elif read:
                body = {"class": "OpenMetadataRootElementResponse", "relatedHTTPCode": 200, "element": element()}
            return httpx.Response(200, json=body, request=answer)

        async def resolve(processor, name, tech_type=None):
            name = str(name or "").strip()
            if name.startswith("REF"):
                return str(uuid.uuid5(uuid.NAMESPACE_OID, name))
            if name in self.known:
                return _GUID
            return name if re.fullmatch("[0-9a-f-]{36}", name) else None

        async def fetch(processor, guid, *args, **kwargs):
            return element(guid)

        async def no_values(*args, **kwargs):
            raise RuntimeError("use the spec's own values")

        BaseServerClient._async_make_request = request
        AsyncBaseCommandProcessor.resolve_element_guid = resolve
        AsyncBaseCommandProcessor.fetch_element = fetch
        client = EgeriaTech("dry", nowhere, "dry", "dry")
        for method in ("_async_validate_metadata_value", "_async_validate_metadata_map_value",
                       "_async_get_valid_metadata_values"):
            setattr(type(client.valid_metadata), method, no_values)
        constants.load_commands()
        self.specs = constants.COMMAND_DEFINITIONS["Command Specifications"]
        self.resolve_spec = constants.resolve_command_spec
        self.dispatcher = dr_egeria.setup_dispatcher(client)

    async def run(self, command: str, attributes: dict) -> dict:
        self.calls.clear()
        self.forget()
        text = f"## {command}\n" + "".join(f"\n### {k}\n{v}\n" for k, v in attributes.items())
        found = [c for c in self.extract(text).extract_commands() if c.is_command]
        if not found:
            return {"ok": False, "writes": 0, "trace": "", "warnings": []}
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                result = await asyncio.wait_for(self.dispatcher.dispatch(found[0], {"directive": "process"}), 20)
        except Exception as error:      # a processor that raises is a command this can't measure
            result = {"status": "raised", "message": repr(error)}
        trace = json.dumps([self.calls, result.get("status"), str(result.get("message"))], sort_keys=True, default=str)
        return {"ok": result.get("status") == "success", "writes": sum(c[0] == "W" for c in self.calls),
                "trace": _VARYING.sub("*", trace), "warnings": result.get("warnings") or []}

    def forms(self) -> list:
        """(form, command in the specs): every command, and "Update X" where a document may write that for "Create X"."""
        found = []
        for command in sorted(self.specs):
            found.append((command, command))
            update = "Update " + command.split(" ", 1)[1]
            if command.startswith("Create ") and update not in self.specs and self.resolve_spec(update)[0] == command:
                found.append((update, command))
        return found

    async def measure(self, form: str, command: str) -> tuple[bool, dict]:
        """(measured, {attribute: reason}) for one form of a command."""
        spec = self.specs[command]
        attributes = {a["name"]: a for a in spec["Attributes"] if a.get("name")}
        self.type_name = spec.get("OM_TYPE") or "Referenceable"
        required = {n: _value(a) for n, a in attributes.items() if a.get("input_required")}
        if "Display Name" in attributes:
            required["Display Name"] = "Dry Name"
        self.known = set()
        if form != command:
            required["Qualified Name"] = "QN::dry"
            self.known = {"QN::dry", "Dry Name"}
        every = {n: required.get(n, _value(a)) for n, a in attributes.items() if n not in _OWN_PATH or n in required}
        parented = {**every, **{n: _value(attributes[n]) for n in ("Parent ID", "Anchor ID") if n in attributes}}
        documents = [required, every] + ([parented] if parented != every else [])
        seen = collections.defaultdict(list)
        await self.run(form, every)     # not counted: a first run may read what later ones keep (the user's profile)
        for document in documents:
            whole = await self.run(form, document)
            if document is every and not (whole["ok"] and whole["writes"]):
                return False, {}
            if not whole["ok"]:         # what makes it work is used; nothing else can be told from it
                for name, attribute in attributes.items():
                    if name not in document and (await self.run(form, {**document, name: _value(attribute)}))["ok"]:
                        seen[name].append((False, ""))
                continue
            for name, attribute in attributes.items():
                if name in document:
                    without, given = await self.run(form, {k: v for k, v in document.items() if k != name}), whole
                else:
                    without, given = whole, await self.run(form, {**document, name: _value(attribute)})
                said = [w for w in given["warnings"] if w.startswith(f"not applied: {name}: ")]
                otherwise = [w for w in given["warnings"] if w not in without["warnings"] and w not in said]
                reason = said[0].split(": ", 2)[2] if said else ""
                fixed = not re.search(r"zzkey|ZZ|REF|\b7\.5\b", reason) and not any(name in w for w in otherwise)
                seen[name].append((without["trace"] == given["trace"] and fixed, reason))
        listed = {}
        for name, results in seen.items():
            reasons = {reason for _, reason in results}
            if name not in STEERING and all(same for same, _ in results) and len(reasons) == 1:
                listed[name] = reasons.pop()
        # The value tried may be the one the command falls back to when there is none: try the others.
        for name in list(listed):
            choices = _choices(attributes[name])
            if len(choices) < 2 and str(attributes[name].get("style", "")).lower() in ("bool", "boolean"):
                choices = ["True", "False"]
            traces = {(await self.run(form, {**every, name: choice}))["trace"] for choice in choices}
            if len(traces) > 1:
                del listed[name]
        # An attribute may be used only with one choice of another ("ONGOING_UPDATE", a relationship type), or only
        # when another isn't given (Layout Profile, without a Layout Specification): try them all.
        for selector, attribute in attributes.items():
            absent = () if selector in required else (None,)
            for choice in (*absent, *_choices(attribute)) if selector not in listed else ():
                document = {n: v for n, v in every.items() if n != selector}
                if choice is not None:
                    document[selector] = choice
                whole = await self.run(form, document)
                bare = await self.run(form, {k: v for k, v in document.items() if k not in listed})
                if whole["ok"] and whole["trace"] != bare["trace"]:
                    for name in [n for n in listed if n in document]:
                        if (await self.run(form, {k: v for k, v in document.items() if k != name}))["trace"] \
                                != whole["trace"]:
                            del listed[name]
        return True, listed


def _shard(job: tuple[int, int]) -> dict:
    index, count = job
    os.dup2(os.open(os.devnull, os.O_WRONLY), 2)     # megabytes of log, garbled between processes; errors are raised
    with tempfile.TemporaryDirectory(prefix="dre-not-applied-") as home:
        simulation = _Simulation(home)

        async def all_of_them():
            return {form: await simulation.measure(form, command) for form, command in simulation.forms()[index::count]}
        try:
            return asyncio.run(all_of_them())
        finally:
            os.chdir(REPO)


def build() -> tuple[dict, list]:
    from md_processing.md_processing_utils.attributes_not_applied import removes
    count = max(1, min(14, os.cpu_count() or 1))
    with multiprocessing.get_context("spawn").Pool(count) as pool:
        results = {c: r for shard in pool.map(_shard, [(i, count) for i in range(count)]) for c, r in shard.items()}
    table = collections.defaultdict(lambda: collections.defaultdict(list))
    for command in sorted(results):
        if not removes(command):
            for attribute, reason in results[command][1].items():
                table[attribute][reason].append(command)
    unmeasured = sorted(c for c, (measured, _) in results.items() if not measured and not removes(c))
    return {a: dict(sorted(table[a].items())) for a in sorted(table)}, unmeasured


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--check", action="store_true", help="compare with the file; write nothing")
    parser.add_argument("--unmeasured", action="store_true", help="also print the commands that couldn't be run")
    args = parser.parse_args()
    sys.path.insert(0, str(REPO))
    table, unmeasured = build()
    if args.unmeasured:
        print("\n".join(unmeasured))
    text = json.dumps(table, indent=1, ensure_ascii=False) + "\n"
    if args.check:
        old = json.loads(TARGET.read_text(encoding="utf-8"))

        def pairs(t):
            return {(a, r, c) for a, reasons in t.items() for r, commands in reasons.items() for c in commands}
        wrong, missing = sorted(pairs(old) - pairs(table)), sorted(pairs(table) - pairs(old))
        for title, rows in (("listed, but used (or another reason)", wrong), ("not used, but not listed", missing)):
            for attribute, reason, command in rows:
                print(f"{title}: {command}: {attribute} {reason}")
        return 1 if wrong or missing else 0
    TARGET.write_text(text, encoding="utf-8")
    print(f"{TARGET.relative_to(REPO)}: {sum(len(c) for r in table.values() for c in r.values())} entries, "
          f"{len(unmeasured)} commands not measured")
    return 0


if __name__ == "__main__":
    sys.exit(main())
