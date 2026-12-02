"""Every caller of the property-name finders in this repository passes starts_with, ends_with and ignore_case
explicitly, so a later change to what a method sends by default cannot alter what a caller means.

Today none of the callers' results depend on it: the exact endpoints do not read the options. No live server."""
import ast
import json
from pathlib import Path

import pytest

from pyegeria.omvs.classification_explorer import ClassificationExplorer

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
FINDERS = {"get_elements_by_property_value", "_async_get_elements_by_property_value",
           "get_elements_by_classification_with_property_value",
           "_async_get_elements_by_classification_with_property_value",
           "get_related_elements_with_property_value", "_async_get_related_elements_with_property_value",
           "find_relationships_with_property_value", "_async_find_relationships_with_property_value"}
OPTIONS = {"starts_with", "ends_with", "ignore_case"}
SKIP_DIRS = {"tests", "docs", ".venv", "build", "dist", ".git"}


def _passes_options(call: ast.Call) -> bool:
    named = {k.arg for k in call.keywords if k.arg}
    for k in call.keywords:  # **{"starts_with": ..., "ends_with": ..., "ignore_case": ..., **kwargs}
        if k.arg is None and isinstance(k.value, ast.Dict):
            named |= {key.value for key in k.value.keys if isinstance(key, ast.Constant)}
    return OPTIONS <= named


def _callers():
    for path in ROOT.rglob("*.py"):
        rel = path.relative_to(ROOT)
        if SKIP_DIRS & set(rel.parts):
            continue
        try:
            tree = ast.parse(path.read_text())
        except (SyntaxError, UnicodeDecodeError):
            continue
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for node in ast.walk(fn):
                if isinstance(node, ast.Call) and getattr(node.func, "attr", None) in FINDERS:
                    # A sync method that hands its own signature (which includes the three options) to its async
                    # twin is a pass-through, not a caller.
                    if node.func.attr == "_async_" + fn.name:
                        continue
                    yield rel, node


def test_every_caller_of_a_property_finder_passes_the_three_options():
    missing = [f"{rel}:{n.lineno} {n.func.attr}" for rel, n in _callers() if not _passes_options(n)]
    assert missing == []


def test_the_scan_sees_the_known_callers():
    seen = {str(rel) for rel, _ in _callers()}
    for expected in ("pyegeria/core/_server_client.py", "pyegeria/view/md_processing_utils.py",
                     "md_processing/md_processing_utils/extraction_utils.py", "commands/ops/list_archives.py",
                     "commands/cat/list_deployed_catalogs.py", "commands/tech/list_related_elements_with_prop_value.py",
                     "md_processing/v2/dashboard_sheet.py", "pyegeria/authoring/drafts.py"):
        assert expected in seen, expected


# ── the by-name helpers hand the options down to the finder ────────────────────────────────────────────────────

class _Recorder:
    def __init__(self):
        self.calls = []

    async def finder(self, *args, **kwargs):
        self.calls.append(kwargs)
        return [{"elementHeader": {"guid": "g1"}, "properties": {"qualifiedName": "n"}}]


def _client(monkeypatch):
    monkeypatch.setattr(ClassificationExplorer, "check_connection", lambda self: "test")
    return ClassificationExplorer("view-server", "https://localhost:1", "user", "pwd")


@pytest.mark.asyncio
async def test_the_classification_explorer_guid_lookup_passes_the_options(monkeypatch):
    client, rec = _client(monkeypatch), _Recorder()
    monkeypatch.setattr(ClassificationExplorer, "_async_get_elements_by_property_value",
                        lambda self, *a, **k: rec.finder(*a, **k))
    assert await client._async_get_guid_for_name("n") == "g1"
    assert (rec.calls[0]["starts_with"], rec.calls[0]["ends_with"], rec.calls[0]["ignore_case"]) == (False, False, True)


@pytest.mark.asyncio
async def test_a_caller_can_still_pass_its_own_options_to_the_guid_lookup(monkeypatch):
    client, rec = _client(monkeypatch), _Recorder()
    monkeypatch.setattr(ClassificationExplorer, "_async_get_elements_by_property_value",
                        lambda self, *a, **k: rec.finder(*a, **k))
    await client._async_get_guid_for_name("n", starts_with=True, ends_with=True, ignore_case=False)
    assert (rec.calls[0]["starts_with"], rec.calls[0]["ends_with"], rec.calls[0]["ignore_case"]) == (True, True, False)


@pytest.mark.asyncio
async def test_the_base_class_by_name_helpers_pass_the_options(monkeypatch):
    from pyegeria.core._server_client import ServerClient

    monkeypatch.setattr(ServerClient, "check_connection", lambda self: "test")
    client, rec = ServerClient("view-server", "https://localhost:1", "user", "pwd"), _Recorder()
    monkeypatch.setattr(ServerClient, "_async_get_elements_by_property_value",
                        lambda self, *a, **k: rec.finder(*a, **k))
    await client._async_get_guid_for_name("n")
    await client._async_lookup_guid_for_name("n")
    assert len(rec.calls) >= 2
    for kw in rec.calls:
        assert (kw["starts_with"], kw["ends_with"], kw["ignore_case"]) == (False, False, True)


@pytest.mark.asyncio
async def test_the_base_class_finder_still_returns_with_the_options_in_its_kwargs(monkeypatch):
    """The base-class finder takes the options through **kwargs and ignores them; check a call with them works,
    for JSON and for a formatted output."""
    from pyegeria.core._server_client import ServerClient

    monkeypatch.setattr(ServerClient, "check_connection", lambda self: "test")
    client = ServerClient("view-server", "https://localhost:1", "user", "pwd")
    sent = []

    class _Response:
        def json(self):
            return {"elements": [{"elementHeader": {"guid": "g1", "type": {"typeName": "T"}, "origin": {}}, "properties": {}}]}

    async def fake(method, url, payload=None, *a, **k):
        sent.append(json.loads(payload))
        return _Response()

    client._async_make_request = fake
    opts = {"starts_with": False, "ends_with": False, "ignore_case": True}
    assert (await client._async_get_elements_by_property_value("n", ["displayName"], **opts))[0][
        "elementHeader"]["guid"] == "g1"
    assert sent[0]["class"] == "FindPropertyNamesProperties"
    seen = {}
    client._generate_referenceable_output = lambda **kw: seen.update(kw) or "formatted"
    assert await client._async_get_elements_by_property_value(
        "n", ["displayName"], output_format="DICT", **opts) == "formatted"
    assert seen["output_format"] == "DICT"
