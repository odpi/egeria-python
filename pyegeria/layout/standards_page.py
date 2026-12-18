# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Write docs/layout-standards-and-formats.md: the layout standards and formats pyegeria can recognise and check, and
what Egeria can validate of each.

The page is generated, never edited by hand:

  * from the shipped profiles (``profiles/*.yaml``): id, version, description, what they extend, what the
    translator (``specification.profile_to_specification``) can and cannot carry into an Egeria folder layout
    specification (model 0583), and whether the older template translator (``translate.profile_to_template``, for an
    Egeria without 0583) can publish it;
  * from ``coverage.yaml``: what code cannot know (which public notebook covers each profile, its scenario level,
    what is underway), and Egeria's own compound asset rules and format readers at a named Egeria build.

    python -m pyegeria.layout.standards_page            # write the page
    python -m pyegeria.layout.standards_page --check    # exit 1 if the committed page is stale

A test (tests/micro-tests/layout/test_standards_page.py) runs the check, so a profile change that does not
regenerate the page fails CI.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Mapping

import yaml

from pyegeria.layout.profiles import SHIPPED_DIR, load_profile
from pyegeria.layout.specification import GAP_WORDS, profile_to_specification
from pyegeria.layout.translate import profile_to_template

COVERAGE_FILE = Path(__file__).resolve().parent / "coverage.yaml"
PAGE = Path(__file__).resolve().parents[2] / "docs" / "layout-standards-and-formats.md"
COVERAGE_FIELDS = ("covered_by", "level", "underway")
LEVELS = {
    0: "not started",
    1: "data with ground truth: the scenario's files exist and its checker passes",
    2: "a notebook walks the scenario on that data and runs clean",
    3: "Resource Explorer has surveyed the scenario's store and its results agree with the ground truth",
    4: "the scenario's elements are registered and governed in Egeria, and seen in the Portal",
    5: "polished: a rehearsed demo, video or blog",
}


class CoverageError(ValueError):
    """coverage.yaml does not cover the shipped profiles, or leaves a field empty."""


def load_coverage(path: Path = COVERAGE_FILE) -> dict:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    shipped = sorted(p.stem for p in SHIPPED_DIR.glob("*.yaml"))
    rows = doc.get("profiles") or {}
    missing = [p for p in shipped if p not in rows]
    unknown = [p for p in rows if p not in shipped]
    if missing or unknown:
        raise CoverageError(f"coverage.yaml: shipped profiles without a row: {missing or 'none'}; "
                            f"rows for profiles that are not shipped: {unknown or 'none'}")
    for pid, row in rows.items():
        for f in COVERAGE_FIELDS:
            value = (row or {}).get(f)
            if value in (None, "", []) or (isinstance(value, list) and any(v in (None, "") for v in value)):
                raise CoverageError(f"coverage.yaml: {pid} has no {f}; write \"none\" (or \"none yet\") instead")
        level = row["level"]
        if level != "none" and level not in LEVELS:
            raise CoverageError(f"coverage.yaml: {pid} level {level!r} is not 0-5 or \"none\"")
    for key in ("as_of", "egeria_build", "compound_asset_rules", "format_readers"):
        if not doc.get(key):
            raise CoverageError(f"coverage.yaml: {key} is missing")
    return doc


def _raw_profiles() -> dict:
    return {p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(SHIPPED_DIR.glob("*.yaml"))}


def _not_translated(exc: Exception, method: str) -> str:
    m = re.search(rf"{method}: (.*?)`", str(exc), re.S)
    return (m.group(1) if m else str(exc).strip().splitlines()[0]).strip().rstrip(".")


def _specification_cells(raw: Mapping, raws: Mapping) -> tuple[str, str]:
    """(what Egeria can validate, the gaps not carried) for one profile, as a folder layout specification."""
    try:
        t = profile_to_specification(raw, raws)
    except ValueError as exc:
        return f"not translated: {_not_translated(exc, 'profile_to_specification')}", "not assessed (not translated)"
    if not t.publishable:
        return "nothing to publish: no conformance rules (recognition only)", "none (nothing to carry)"
    gaps = ", ".join(str(g) for g in t.gaps) or "none"
    open_folders = f"; {len(t.not_judged)} folder{'s' if len(t.not_judged) != 1 else ''} checked for requirements " \
                   f"only" if t.not_judged else ""
    count = len(t.not_carried)
    return f"publishable ({count} item{'s' if count != 1 else ''} not carried{open_folders})", gaps


def _template_cell(raw: Mapping, raws: Mapping) -> str:
    """Whether the template translator (an Egeria without 0583) can publish the profile."""
    try:
        t = profile_to_template(raw, raws)
    except ValueError as exc:
        return f"not translated: {_not_translated(exc, 'profile_to_template')}"
    if not t.publishable:
        return "nothing to publish"
    return f"publishable (gaps {', '.join(str(g) for g in t.gaps) or 'none'})"


def _cell(value) -> str:
    text = "; ".join(str(v) for v in value) if isinstance(value, list) else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def render(coverage: dict | None = None) -> str:
    coverage = coverage or load_coverage()
    raws = _raw_profiles()
    rows = coverage["profiles"]
    build = coverage["egeria_build"]
    out = [
        "<!-- SPDX-License-Identifier: CC-BY-4.0 -->",
        "<!-- Copyright Contributors to the ODPi Egeria project. -->",
        "<!-- GENERATED by `python -m pyegeria.layout.standards_page` from pyegeria/layout/profiles/*.yaml and",
        "     pyegeria/layout/coverage.yaml. Do not edit by hand: a test fails when this page is stale. -->",
        "",
        "# Layout standards and formats",
        "",
        f"*Coverage as of {coverage['as_of']}. Egeria facts are for Egeria build `{build}`; a later Egeria release may "
        "change them, and this page says so only when it is regenerated against that build.*",
        "",
        "This page lists the folder layouts and file formats that pyegeria's layout recognition "
        "([layout-recognition.md](layout-recognition.md)) knows, and what Egeria can do with each:",
        "",
        "- **Recognise:** pyegeria says what a folder is (a sweep, a dataset, a repository) from file names and sizes.",
        "- **Check:** pyegeria checks a tree against a profile's conformance rules and lists what does not conform.",
        "- **Validate in Egeria:** a profile's conformance rules are translated into an Egeria folder layout "
        "specification (`pyegeria.layout.specification`), published (`pyegeria.layout.publish`), and checked by "
        "Egeria's own folder survey. What a specification cannot say is listed as *not carried*, by gap number, and "
        "never guessed. This needs an Egeria with the folder layout specification model (0583). An Egeria without it "
        "checks the older directory layout template instead (`pyegeria.layout.translate`), which carries less: see "
        "the last column.",
        "",
        "## Shipped layout profiles",
        "",
        "| Profile | Version | What it is | Extends | Egeria specification | Gaps not carried | Covered by | Level | "
        "Underway | Template (Egeria without 0583) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for pid in sorted(raws):
        raw, row = raws[pid], rows[pid]
        prof = load_profile(pid, SHIPPED_DIR)
        specification, gaps = _specification_cells(raw, raws)
        extends = ", ".join(f"`{e}`" for e in raw.get("extends") or []) or "none"
        out.append("| " + " | ".join([
            f"`{pid}`", prof.version, _cell(prof.description or "no description"), extends, _cell(specification), gaps,
            _cell(row["covered_by"]), _cell(row["level"]), _cell(row["underway"]),
            _cell(_template_cell(raw, raws))]) + " |")
    out += [
        "",
        "**Gaps not carried into an Egeria specification** (the translator's numbers). The template also had gaps "
        "1 (a conditional requirement), 2 (a misnamed form) and 6 (a token shared across levels), which the "
        "specification carries, and its gap 5 covered name grammars, content checks, `for_each` and requirements "
        "without a closed set, which the specification carries too:",
        "",
    ]
    out += [f"- **{n}:** {GAP_WORDS[n]}." for n in sorted(GAP_WORDS)]
    out += [
        "",
        "**Levels** say how far a scenario that uses the profile has been taken. *none* means no scenario exercises it:",
        "",
    ]
    out += [f"- **{n}:** {words}." for n, words in LEVELS.items()]
    out += [
        "",
        "## Egeria's compound asset rules",
        "",
        f"Egeria recognises these multi-file data sets itself (`CompoundAssetRule`, Egeria build `{build}`), in its folder "
        "survey and cataloguing. Where a pyegeria profile recognises the same thing, it is named.",
        "",
        "| Rule | Kind | Recognised by | pyegeria profiles |",
        "|---|---|---|---|",
    ]
    for r in coverage["compound_asset_rules"]:
        profiles = ", ".join(f"`{p}`" for p in r.get("profiles") or []) or "none"
        out.append(f"| `{r['rule']}` | {r['kind']} | {_cell(r['marker'])} | {profiles} |")
    out += [
        "",
        "## Formats whose headers Egeria reads",
        "",
        f"Egeria's file and folder surveys (Egeria build `{build}`) read what these files say about themselves, and report it. "
        "They read headers, manifests and settings, not the data itself; a KPI file's named values are the exception. A file "
        "is chosen by its name.",
        "",
        "| Format | Files | What is reported |",
        "|---|---|---|",
    ]
    for r in coverage["format_readers"]:
        out.append(f"| {_cell(r['format'])} | {_cell(r['files'])} | {_cell(r['reads'])} |")
    out += ["", "## Keeping this page current", "",
            "- A pull request that adds or changes a shipped profile updates `pyegeria/layout/coverage.yaml` and "
            "regenerates this page with `python -m pyegeria.layout.standards_page`.",
            "- A test fails when this page differs from what the generator writes, or when a shipped profile has no "
            "coverage row.",
            "- When Egeria's compound asset rules or format readers change, update them and `egeria_build` in "
            "`coverage.yaml`.", ""]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if the committed page differs from the generated one")
    ap.add_argument("--page", type=Path, default=PAGE)
    args = ap.parse_args(argv)
    text = render()
    if args.check:
        current = args.page.read_text(encoding="utf-8") if args.page.is_file() else ""
        if current != text:
            print(f"{args.page} is stale: run python -m pyegeria.layout.standards_page", file=sys.stderr)
            return 1
        print(f"{args.page} is current")
        return 0
    args.page.write_text(text, encoding="utf-8")
    print(f"wrote {args.page}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
