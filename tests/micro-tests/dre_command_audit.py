# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Runs every registered Dr.Egeria command against a stand-in Egeria, with its names given, missing and blank, and says
which runs reported success without doing their job, or did the opposite (an add that removes). Loaded by file path from test_every_command_sends_or_fails.py.

To see the results, and the commands it can't reach:   python tests/micro-tests/dre_command_audit.py out.json
"""
from __future__ import annotations

import asyncio
import collections
import contextlib
import io
import json
import re
import sys
import uuid
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

LINK, DETACH = ("Link", "Attach", "Add"), ("Detach", "Unlink", "Remove")
REMOVES = (*DETACH, "Declassify", "Unset", "Delete", "Clear")
REFERENCE_STYLES = ("Reference Name", "Reference Name List", "Reference", "ID", "GUID")
NEW_GUID, LINK_GUID = "0a9e9a52-0000-4000-8000-00000000c0de", "0a9e9a52-0000-4000-8000-0000000011bb"
_WRITE_BODY = re.compile(r"(New|Update|Delete|Template|Initiate|Metadata|OpenMetadata(?!Root).*Body|Archive|Classification)")
_READ_BODY = re.compile(r"(Search|Filter|Results|Get|Find|Name)\w*RequestBody")
_READ_PATH = re.compile(r"(by-search-string|by-name|by-property|retrieve|/by-|/find|search|/graph$|/graph\?|count|"
                        r"valid-metadata-values/.*/(consistent|get)|open-metadata-types|/elements/[^/]+$|get-)", re.I)
_CHANGE_PATH = re.compile(r"/(attach|detach|remove|delete|update)(\?|$)")

REMOVAL_PATH = re.compile(r"^DELETE |/(detach|detach-all|remove|delete|clear-[\w-]+)(/|\?|$)")


def guid_of(name):
    return str(uuid.uuid5(uuid.NAMESPACE_OID, name))


def is_write(method, path, body_class):
    if method.upper() == "GET":
        return False
    if _CHANGE_PATH.search(path) or _WRITE_BODY.match(body_class):
        return True
    return not (_READ_PATH.search(path) or _READ_BODY.search(body_class))


class _Audit:
    """One process's stand-in Egeria and dispatcher."""

    def __init__(self):
        import httpx
        from loguru import logger
        from md_processing.dr_egeria import setup_dispatcher
        from md_processing.md_processing_utils.md_processing_constants import load_commands
        from md_processing.v2 import processors
        from pyegeria import EgeriaTech
        from pyegeria.core._base_server_client import BaseServerClient
        from pyegeria.core._exceptions import PyegeriaException
        logger.remove()
        self.log, self.refuse, audit = [], False, self

        async def request(client, method, endpoint, payload=None, *args, **kwargs):
            body = payload
            if isinstance(payload, (str, bytes)):
                with contextlib.suppress(ValueError):
                    body = json.loads(payload)
            body_class = str(body.get("class", "")) if isinstance(body, dict) else ""
            path = endpoint.split("/servers/view-server/")[-1].replace("api/open-metadata/", "")
            write = is_write(method, path, body_class)
            audit.log.append((write, f"{method} {path}"))
            if write and audit.refuse:
                raise PyegeriaException(context={"issue": "the stand-in Egeria refused this"})
            answer = {"class": "GUIDResponse", "guid": NEW_GUID} if write else \
                {"class": "OpenMetadataRootElementsResponse", "elements": []}
            return httpx.Response(200, json={**answer, "relatedHTTPCode": 200}, request=httpx.Request(method, endpoint))

        async def resolve(processor, name, tech_type=None):
            if isinstance(name, str) and name.startswith("REF "):
                return guid_of(name)
            return name if isinstance(name, str) and re.fullmatch(r"[0-9a-f-]{36}", name) else None

        async def offline(*args, **kwargs):
            raise RuntimeError("offline: use the spec's own values")

        processors.print_basic_exception = lambda error: None
        BaseServerClient._async_make_request = request
        BaseServerClient.check_connection = lambda client: "test"
        processors.AsyncBaseCommandProcessor.resolve_element_guid = resolve
        client = EgeriaTech("view-server", "https://localhost:1", "user", "pwd")
        for method in ("_async_validate_metadata_value", "_async_validate_metadata_map_value",
                       "_async_get_valid_metadata_values"):
            setattr(type(client.valid_metadata), method, offline)
        load_commands()
        self.dispatcher = setup_dispatcher(client)

    async def run(self, command, values, refuse=False):
        from md_processing.md_processing_utils.common_md_utils import clear_element_dictionary
        from md_processing.v2.extraction import UniversalExtractor
        self.log, self.refuse = [], refuse
        clear_element_dictionary()
        text = f"## {command}\n\n" + "".join(f"### {name}\n{value}\n\n" for name, value in values.items())
        commands = [c for c in UniversalExtractor(text).extract_commands() if c.is_command]
        if not commands:
            return "not a command", "", []
        try:
            result = (await asyncio.wait_for(self.dispatcher.dispatch_batch(commands, {"directive": "process"}), 30))[0]
        except Exception as error:      # the dispatcher should have made it a failure
            return "raised", f"{type(error).__name__}: {error}", [p for w, p in self.log if w]
        return result.get("status"), str(result.get("message")), [p for w, p in self.log if w]


def attributes_of(spec):
    found = {}
    for item in (spec or {}).get("Attributes") or (spec or {}).get("attributes") or []:
        name, details = (item["name"], item) if "variable_name" in item and "name" in item else next(iter(item.items()))
        if isinstance(details, dict):
            found[name] = details
    return found


def is_reference(details):
    return details.get("style") in REFERENCE_STYLES or bool(details.get("existing_element"))


def value_for(name, details):
    style, valid = str(details.get("style", "")).lower(), details.get("valid_values") or []
    if isinstance(valid, str):
        valid = [v.strip() for v in valid.split(";") if v.strip()]
    if is_reference(details) and name != "Qualified Name":
        return "REF " + name
    if details.get("default_value") not in (None, ""):
        return str(details["default_value"])
    if valid:
        return str(valid[0])
    for words, value in ((("bool",), "true"), (("int", "float"), "1"), (("dict", "keyvalue"), '{"a": "b"}')):
        if any(word in style for word in words):
            return value
    if re.search(r"date|time|effective (from|to)", f"{name} {style}", re.I):
        return "2026-12-30"
    return "https://example.com/x" if "url" in name.lower() else f"text {name}"


def cases_for(verb, attributes):
    """What each command is given: (case, values, does Egeria refuse it)."""
    full = {n: value_for(n, d) for n, d in attributes.items() if n not in ("GUID", "Request ID", "Journal Entry")}
    names = [n for n, d in attributes.items() if n in full and is_reference(d)]
    required = {n: full[n] for n, d in attributes.items() if n in full and d.get("input_required")}
    ends = {n: full[n] for n in full if n in names or n in required or n in ("Display Name", "Qualified Name")}
    yield "all given", full, False
    yield "refused by Egeria", ends, True
    yield "names and required only", ends, False
    yield "nothing given", {}, False
    yield "only required", required, False
    for name in names:
        yield f"without {name}", {n: v for n, v in full.items() if n != name}, False
        yield f"blank {name}", {**full, name: ""}, False
    if verb in DETACH:
        yield "relationship GUID, names blank", {**{n: "" for n in names}, "GUID": LINK_GUID}, False
        yield "relationship GUID only", {"GUID": LINK_GUID}, False


_audit = None


def run_commands(commands):
    """The runs of these commands, each a dict."""
    global _audit
    from md_processing.md_processing_utils.md_processing_constants import resolve_command_spec

    async def everything():
        runs = []
        for command in commands:
            name, spec = resolve_command_spec(command)
            verb = command.split()[0]
            for case, values, refuse in cases_for(verb, attributes_of(spec)):
                status, message, writes = await _audit.run(command, values, refuse)
                runs.append({"command": command, "spec": name, "case": case, "status": status, "message": message[:300],
                             "writes": writes, "processor": _audit.dispatcher.processors[command].__name__})
        return runs
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        _audit = _audit or _Audit()
        return asyncio.run(everything())


def commands_to_check():
    """Registered commands that change Egeria, once per verb, spec and processor."""
    from md_processing.md_processing_utils.md_processing_constants import VIEW_VERBS, resolve_command_spec
    global _audit
    _audit = _audit or _Audit()
    from md_processing.v2.extraction import UniversalExtractor
    seen, found, unread = set(), [], []
    for command in sorted(_audit.dispatcher.processors):
        verb = command.split()[0]
        if verb in VIEW_VERBS or verb == "Count":
            continue
        name, spec = resolve_command_spec(command)
        if not any(c.is_command for c in UniversalExtractor(f"## {command}\n").extract_commands()):
            unread.append((command, name))
            continue
        key = (verb, name or command, _audit.dispatcher.processors[command].__name__)
        if key not in seen:
            seen.add(key)
            found.append(command)
    return found, unread


def run_all(workers):
    commands, _ = commands_to_check()
    parts = [commands[i::workers * 4] for i in range(workers * 4)]
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
        return [run for part in pool.map(run_commands, parts) for run in part]


def wrong_way(command, writes):
    """What is wrong if a command that adds sent a removal, or one that removes sent none. A Create or Update may also
    clear something, such as a classification its document turns off, so only one that does nothing else is wrong."""
    verb, removals = command.split()[0], [bool(REMOVAL_PATH.search(w)) for w in writes]
    if verb in REMOVES:
        return None if any(removals) else "removes, but sent no removal"
    wrong = all(removals) if verb in ("Create", "Update") else any(removals)
    return "adds or changes, but sent a removal" if wrong else None


def faults(runs):
    """(command, case, what is wrong) for each run that reported success and didn't do its job, or that pyegeria
    refused because Dr.Egeria built a request it doesn't accept."""
    for run in runs:
        if "Request body failed validation" in run.get("message", ""):
            yield run["command"], run["case"], "built a request that pyegeria refused"
        if run["status"] != "success":
            continue
        if run["case"] == "refused by Egeria":
            if run["writes"]:
                yield run["command"], run["case"], "reported success though Egeria refused the request"
        elif not run["writes"]:
            yield run["command"], run["case"], "reported success and sent nothing"
        elif any(re.search(r"[/=]None([/?&]|$)", w) for w in run["writes"]):
            yield run["command"], run["case"], 'sent "None" as a GUID or a value'
        elif wrong_way(run["command"], run["writes"]):
            yield run["command"], run["case"], wrong_way(run["command"], run["writes"])


if __name__ == "__main__":
    import os
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    os.environ["PYTHONPATH"] = str(Path(__file__).resolve().parents[2])
    all_runs = run_all(max(2, (os.cpu_count() or 2) - 4))
    Path(sys.argv[1]).write_text(json.dumps({"runs": all_runs, "unread": commands_to_check()[1]}, indent=0))
    print(len(all_runs), "runs", collections.Counter(r["status"] for r in all_runs),
          collections.Counter(what for _, _, what in faults(all_runs)))
