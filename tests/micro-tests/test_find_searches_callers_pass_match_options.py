"""The three property-value find searches send starts_with, ends_with and ignore_case to Egeria's find endpoints, which
read them. Their own defaults (True, False, False) mean "starts with, case-sensitive", so a caller that means the
old "contains, ignoring case" has to say so. This checks that every caller in this repository does, and that the report-spec
path does when a spec gives no options. No live server."""
import ast
from pathlib import Path

import pytest

from pyegeria.view import format_set_executor as fse

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
FINDERS = {"find_elements_by_property_value", "find_elements_by_classification_with_property_value",
           "find_related_elements_with_property_value"}
FINDERS |= {"_async_" + n for n in set(FINDERS)}
OPTIONS = {"starts_with", "ends_with", "ignore_case"}
SKIP_DIRS = {"tests", "docs", ".venv", "build", "dist", ".git"}


def _passes_options(call: ast.Call) -> bool:
    return OPTIONS <= {k.arg for k in call.keywords if k.arg}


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
                    if node.func.attr == "_async_" + fn.name:   # a sync method handing its own signature to its twin
                        continue
                    yield rel, node


def test_every_caller_of_the_find_searches_passes_the_three_options():
    missing = [f"{rel}:{n.lineno} {n.func.attr}" for rel, n in _callers() if not _passes_options(n)]
    assert missing == []


def test_the_scan_sees_the_known_callers():
    seen = {str(rel) for rel, _ in _callers()}
    for expected in ("commands/tech/list_elements_by_property_value.py",
                     "commands/tech/list_elements_by_property_value_x.py",
                     "commands/tech/list_elements_by_classification_by_property_value.py",
                     "commands/tech/list_anchored_elements.py"):
        assert expected in seen, expected


# ── the report-spec path ──────────────────────────────────────────────────────────────────────────────────────

CONTAINS = {"starts_with": False, "ends_with": False, "ignore_case": True}


@pytest.mark.parametrize("decl", [
    "ClassificationExplorer.find_elements_by_property_value",
    "ClassificationExplorer._async_find_elements_by_property_value",
    "ClassificationExplorer.find_elements_by_classification_with_property_value",
    "ClassificationExplorer.find_related_elements_with_property_value"])
def test_a_find_spec_with_no_options_asks_for_contains_ignoring_case(decl):
    out = fse._default_match_options(decl, {"search_string": "x", "property_names": ["displayName"]})
    assert {k: out[k] for k in CONTAINS} == CONTAINS
    assert out["search_string"] == "x"


def test_options_the_caller_or_the_spec_gave_are_kept():
    decl = "ClassificationExplorer.find_elements_by_property_value"
    out = fse._default_match_options(decl, {"starts_with": True, "ignore_case": False})
    assert (out["starts_with"], out["ends_with"], out["ignore_case"]) == (True, False, False)
    out = fse._default_match_options(decl, dict(CONTAINS, ends_with=True))
    assert out["ends_with"] is True


@pytest.mark.parametrize("extra", [{"default_deployed_implementation_type": "PostgreSQL Server"},
                                   {"deployed_implementation_type": "Kafka"},
                                   {"qualified_name_prefix": "Prefix::"}])
def test_a_technology_or_prefix_search_builds_its_own_query_and_is_left_alone(extra):
    out = fse._default_match_options("ClassificationExplorer.find_elements_by_property_value", dict(extra))
    assert out == extra


def test_a_star_technology_is_the_plain_search():
    out = fse._default_match_options("ClassificationExplorer.find_elements_by_property_value",
                                     {"default_deployed_implementation_type": "*"})
    assert {k: out[k] for k in CONTAINS} == CONTAINS


def test_other_functions_and_search_string_finds_are_untouched():
    for decl in ("ClassificationExplorer.find_elements", "ProjectManager.find_projects",
                 "ClassificationExplorer.find_relationships_with_property_value",
                 "ClassificationExplorer.get_elements_by_property_value"):
        assert fse._default_match_options(decl, {"search_string": "x"}) == {"search_string": "x"}


def test_both_report_paths_apply_the_default():
    src = (ROOT / "pyegeria/view/format_set_executor.py").read_text()
    assert src.count("call_params = _default_match_options(func_decl, call_params)") == 2
