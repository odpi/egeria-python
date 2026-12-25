# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""A published layout may find less than its profile's own check, never more: `check_layout` on the translated template is
compared with the recognizer's conformance findings on the same made-up trees. Synthetic names only."""
from . import _paths
import copy
import json
import re

import pytest
import yaml

from pyegeria.layout import profile_to_template
from pyegeria.layout.egeria_check import check_layout
from pyegeria.layout.hidden import HideRules
from pyegeria.layout.profiles import load_profile, parse_profile
from pyegeria.layout.recognize import Recognizer
from .samples import ectd_gen, fea_sweep_gen, lakehouse_gen

DOCS = {p.stem: yaml.safe_load(p.read_text()) for p in _paths.PROFILES.glob("*.yaml")}
C = {"basis": "convention", "confidence": "high", "evidence": "made up"}

CAMPAIGN, DATED = "campaign=2025-01-demo", "demo-2025-01"
CALCULIX = ["_dp_manifest.json", "input_deck.inp", "solve.log", "kpis.json", "results.frd"]
OPENFOAM = ["system/controlDict", "system/fvSchemes", "system/fvSolution", "constant/g", "0/U", "100/U",
            "postProcessing/residuals/0.dat", "kpis.json"]
ATTEMPT = ["input_deck.inp", "solve.log", "attempt_status.json", "kpis.json"]


def key_value_points(root=""):
    return [f"{root}baseline/part.step", *(f"{root}x=1_y=2/{f}" for f in CALCULIX), *(f"{root}x=2_y=2/{f}" for f in OPENFOAM),
            *(f"{root}x=3_y=2/attempt=01/{f}" for f in ATTEMPT),
            *(f"{root}x=4_y=2/attempt=01/{f}" for f in OPENFOAM + ["attempt_status.json"])]


CAMPAIGNS = [*(f"{CAMPAIGN}/{f}" for f in ("_campaign_manifest.json", "_directory_schema.json", "baseline/part.step",
                                           "baseline/materials/steel.yaml")),
             *(f"{CAMPAIGN}/dp=001_pressure=1.0_cup=1.0_fric=0.1/{f}" for f in CALCULIX),
             f"{CAMPAIGN}/dp=002_pressure=1.0_cup=1.0_fric=0.1/_dp_manifest.json",
             *(f"{CAMPAIGN}/dp=002_pressure=1.0_cup=1.0_fric=0.1/attempt=01/{f}" for f in ATTEMPT),
             f"{DATED}/_campaign_manifest.json", *key_value_points(f"{DATED}/")]
TREES = {
    "cae-sweep": CAMPAIGNS,
    "cae-sweep/crate": ["ro-crate-metadata.json", *key_value_points()],
    "fea-sweep": list(fea_sweep_gen.generate(1, (2, 2, 1))[0]),
    "lakehouse-partitions": [path for path, _size in lakehouse_gen.generate(1)[0]],
    "ectd-submission": ectd_gen.good(),
}
#: Files a name or a place hides, put in every folder. Build output is not here: its rules look at what is beside it.
HIDDEN = ["node_modules/a.js", "venv/bin/python", "site-packages/a.py", "__pycache__/a.pyc", "db-backups/a", "x.log", "run.log",
          "x.hprof", "x.openlineageevent", "x.bak", "x.sql.gz", "x.dump", "x.inp~", "job.frd", "job.dat", "job.12d", "job.rout",
          "job.rin", "job.sta", "job.cvg", "job.msg", "scratch/trial.inp", "_committed_1", "_started_1", "_SUCCESS"]


def translation(name):
    return profile_to_template(DOCS[name], DOCS)


def own_findings(tmp_path, profile, paths, name="run"):
    listing = tmp_path / f"{name}.tsv"
    listing.write_text("".join(f"{p}\t0\n" for p in sorted(set(paths))))
    Recognizer(profile).run(listing, tmp_path / name)
    found = map(json.loads, (tmp_path / name / "findings.jsonl").read_text().splitlines())
    return [f for f in found if f.get("grain") == "conformance"]


def only_in_layout(tmp_path, profile, template, paths, name="run"):
    """Paths the layout's check reports and the profile's own check does not."""
    own = own_findings(tmp_path, profile, paths, name)
    there = {f["path"] for f in own if f["status"] != "missing"}
    missing = {f["path"] for f in own if f["status"] == "missing"}
    out = []
    for f in check_layout(template, sorted(set(paths)))["findings"]:
        path = f["offendingPath"]
        if f["violationType"] == "MISSING_REQUIRED":
            path = f"{path}/{f['expectedPattern']}".strip("/")
            if path not in missing and path not in there:
                out.append(path)
        elif path not in there:
            out.append(path)
    return out


def folders(paths):
    return sorted({"/".join(p.split("/")[:n]) for p in paths for n in range(len(p.split("/")))})


@pytest.mark.parametrize("tree", TREES)
def test_a_tree_that_follows_the_layout_has_no_findings(tmp_path, tree):
    name = tree.split("/")[0]
    assert own_findings(tmp_path, load_profile(name, _paths.PROFILES), TREES[tree]) == []
    assert check_layout(translation(name).template, sorted(TREES[tree]))["findings"] == []


@pytest.mark.parametrize("tree", TREES)
@pytest.mark.parametrize("hidden", HIDDEN)
def test_a_hidden_file_in_any_folder_is_never_reported_by_the_layout_alone(tmp_path, tree, hidden):
    name, paths = tree.split("/")[0], TREES[tree]
    paths = paths + [f"{d}/{hidden}".strip("/") for d in folders(paths)]
    assert only_in_layout(tmp_path, load_profile(name, _paths.PROFILES), translation(name).template, paths) == []


@pytest.mark.parametrize("tree, broken, reported", [
    ("cae-sweep", [f"{CAMPAIGN}/notes/a.txt", f"{CAMPAIGN}/baseline/x.log", f"{DATED}/x=1_y=2/stray.txt", "other/a.txt"],
     {f"{CAMPAIGN}/notes", f"{CAMPAIGN}/baseline/x.log", f"{DATED}/x=1_y=2/stray.txt", "other"}),
    ("cae-sweep/crate", ["old copy/a.txt", "x=1_y=2/attempt=1/a"], {"old copy", "x=1_y=2/attempt=1"}),
    ("fea-sweep", ["study-flange/cases/old_runs/a", "study-flange/post/x.log"], {"study-flange/cases/old_runs", "study-flange/post/x.log"}),
    ("lakehouse-partitions", ["clickstream_hive/notes.txt", "lookup_codes/date=2026-01-01/part-0.parquet"],
     {"clickstream_hive/notes.txt", "lookup_codes/date=2026-01-01"}),
    ("ectd-submission", ["0000/drafts/a.pdf", "0000/M2/a.pdf", "notes.txt"], {"0000/drafts", "0000/M2", "notes.txt"}),
])
def test_a_real_problem_is_reported_by_both(tmp_path, tree, broken, reported):
    name, paths = tree.split("/")[0], TREES[tree] + broken
    assert {f["path"] for f in own_findings(tmp_path, load_profile(name, _paths.PROFILES), paths)} == reported
    assert {f["offendingPath"] for f in check_layout(translation(name).template, sorted(paths))["findings"]} == reported


@pytest.mark.parametrize("name, entries", [("cae-sweep", 97), ("fea-sweep", 23), ("lakehouse-partitions", 685)])
def test_every_folder_is_judged_and_the_size_is_known(name, entries):
    """Publishing creates each entry on its own, so a change in size is a change in how long it takes."""
    t = translation(name)
    assert t.not_judged == [] and len(t.template.splitlines()) == entries


def test_what_hidden_files_leave_out_is_listed():
    items = {n["item"]: n["what"] for n in translation("lakehouse-partitions").not_carried if n["gap"] == 10}
    assert "a folder that holds only hidden files" in items and "hide rule R-gen-build-output" in items
    shown = next(i for i in items if i.startswith("a file named"))
    assert "*.log" in shown and shown.endswith("in a folder named build, dist or target")
    assert items[shown] == "Egeria does not report it there; the profile's own check does"
    (row,) = [n for n in translation("lakehouse-partitions").not_carried if "files" in n]
    assert "*.log" in row["files"] and row["folders"] == ["build", "dist", "target"]
    assert not any(i.startswith("a file named") for i in (n["item"] for n in translation("cae-sweep").not_carried))


def test_a_log_in_a_table_called_build_is_found_by_the_profile_only(tmp_path):
    paths = TREES["lakehouse-partitions"] + ["build/part-00000.parquet", "build/Main.java", "build/x.log"]
    own = {f["path"] for f in own_findings(tmp_path, load_profile("lakehouse-partitions", _paths.PROFILES), paths)}
    layout = {f["offendingPath"] for f in check_layout(translation("lakehouse-partitions").template, sorted(paths))["findings"]}
    assert own - layout == {"build/x.log"} and layout <= own


def test_the_design_point_pattern_changes_no_finding_and_no_id(tmp_path):
    """0.3.0 writes one name test in a form Java and Python read alike."""
    text = (_paths.PROFILES / "cae-sweep.yaml").read_text()
    new, old = "(?!campaign(?![a-z0-9]))", "(?!campaign(?:=|$))"
    assert text.count(new) == 5                       # four tokens and the design point rule
    before = parse_profile(yaml.safe_load(text.replace(new, old)), profiles_dir=_paths.PROFILES)
    names = ["x=1", "campaign=1", "campaigns=1", "campaign1=2", "campaign-a=1", "Campaign=1", "a_b=1", "x=1_y=2", "x=1_Y=2", "1x=2", "camp=1"]
    paths = [*CAMPAIGNS, *(f"{DATED}/{n}/kpis.json" for n in names), *(f"{n}/kpis.json" for n in names)]
    a, b = (own_findings(tmp_path, p, paths, n) for n, p in (("old", before), ("new", load_profile("cae-sweep", _paths.PROFILES))))
    assert {f["finding_id"] for f in a} == {f["finding_id"] for f in b} and a


# ── A small profile for each rule of the translation ─────────────────────────────────────────────────────────────────
SMALL = {
    "profile_id": "small", "version": "1.0.0", "status": "proposed", "applies_to": "any", "roles": ["component", "runtime-output"],
    "relevance": {"primary": ["component"], "hidden": ["runtime-output"]}, "rules": [],
    "path_grammar": [{"id": "PG-run", "pattern": "run-{n}", "tokens": {"n": {"regex": "[0-9]+"}}, **C}],
    "allowed_only": [{"id": "AO-root", "under": ".", "dirs": ["PG-run"], **C}, {"id": "AO-run", "under": ["PG-run"], "files": ["deck.inp"], **C}],
}


def small(rules=(), **changes):
    doc = {**copy.deepcopy(SMALL), **changes}
    doc["rules"] = [{"id": f"R-{n}", "assign": {"role": "component" if r.pop("shown", False) else "runtime-output"}, "grain": r.pop("grain", "dir"),
                     "match": r, **C} for n, r in enumerate(copy.deepcopy(list(rules)))]
    return doc


def agree(tmp_path, doc, *extra):
    """The translation, after checking that its layout reports nothing the profile does not."""
    t = profile_to_template(doc)
    assert only_in_layout(tmp_path, parse_profile(doc), t.template, ["run-1/deck.inp", *extra]) == []
    return t


def run_with(**changes):
    return [SMALL["allowed_only"][0], {**SMALL["allowed_only"][1], **changes}]


def test_unjudged_names_are_one_entry_for_files_and_one_for_folders(tmp_path):
    t = agree(tmp_path, small(allowed_only=run_with(not_checked=["case", "try-*"])), "run-1/case/x", "run-2/case", "run-2/deck.inp", "run-1/try-1/y")
    assert t.template.splitlines()[2:] == ["run-{n:[0-9]+}/{ignored:case|try\\-[^/]*}/ [optional] [multiple]",
                                           "run-{n:[0-9]+}/{ignored_file:case|try\\-[^/]*} [optional] [multiple]"]
    assert t.not_carried == []


def test_a_folder_with_an_entry_that_cannot_be_written_is_not_judged_inside(tmp_path):
    odd = {"id": "PG-odd", "pattern": "run-{n}/odd{x}", "tokens": {"n": {"regex": "[0-9]+"}, "x": {"regex": "[0-9]++"}}, **C}
    t = agree(tmp_path, small(path_grammar=SMALL["path_grammar"] + [odd], allowed_only=run_with(dirs=["PG-odd"])), "run-1/odd12/a")
    assert t.template.splitlines() == ["run-{n:[0-9]+}/ [optional] [multiple]"] and t.not_judged == ["run-{n}"]
    assert {"gap": 9, "item": "PG-run contents", "what": "Egeria does not check inside this folder"} in t.not_carried


def test_a_requirement_without_a_closed_set_leaves_the_folder_unjudged(tmp_path):
    required = [{"id": "RQ-deck", "of": "PG-run", "path": "deck.inp", **C}]
    t = agree(tmp_path, small(allowed_only=[SMALL["allowed_only"][0]], required=required), "run-1/anything.txt")
    assert t.template.splitlines() == ["run-{n:[0-9]+}/ [optional] [multiple]"] and t.not_judged == ["run-{n}"]


def test_a_requirement_below_another_folder_is_left_out(tmp_path):
    required = [{"id": "RQ-dict", "of": "PG-run", "path": "system/dict", "when_present": "system", **C}]
    t = agree(tmp_path, small(allowed_only=run_with(not_checked=["system"]), required=required), "run-1/system/other")
    assert "system/dict" not in t.template and (1, "RQ-dict") in [(n["gap"], n["item"]) for n in t.not_carried]


def test_a_hidden_folder_name_comes_before_a_pattern_it_matches(tmp_path):
    grammar = [{"id": "PG-run", "pattern": "{t}", "tokens": {"t": {"regex": "[a-z0-9-]+"}}, **C}]
    t = agree(tmp_path, small([{"path_segment": ["venv"], "grain": "subtree"}], path_grammar=grammar), "venv/lib/a.py")
    assert t.template.splitlines()[0] == "{ignored:venv}/ [optional] [multiple]"


def pattern(pid, text, **tokens):
    return {"id": pid, "pattern": text, "tokens": {k: {"regex": v} for k, v in tokens.items()}, **C}


def closed(under, *dirs, files=(), **more):
    item = {"id": f"AO-{under}", "under": under if under == "." else [under], **more, **C}
    return {**item, **({"dirs": list(dirs)} if dirs else {}), **({"files": list(files)} if files else {})}


def test_a_hidden_folder_that_is_also_an_allowed_one_is_not_looked_into(tmp_path):
    doc = small([{"path_segment": ["build"], "grain": "subtree"}], path_grammar=[pattern("PG-build", "build")],
                allowed_only=[closed(".", "PG-build", files=["a.txt"]), closed("PG-build", files=["a.o"])])
    t = agree(tmp_path, doc, "a.txt", "build/x.txt")
    assert t.template.splitlines() == ["build/ [optional]", "a.txt [optional]"]


def test_a_fixed_name_that_a_variable_one_takes_too_is_not_looked_into(tmp_path):
    grammar = [pattern("PG-base", "baseline"), pattern("PG-any", "{t}", t="[a-z]+")]
    doc = small(path_grammar=grammar, allowed_only=[closed(".", "PG-base", "PG-any"), closed("PG-base", files=["a.step"]),
                                                    closed("PG-any", files=["b.csv"])])
    t = agree(tmp_path, doc, "baseline/a.step", "baseline/b.csv", "other/b.csv")
    assert t.not_judged == ["baseline"] and (11, "PG-base contents") in [(n["gap"], n["item"]) for n in t.not_carried]
    assert "{t:[a-z]+}/b.csv [optional]" in t.template.splitlines()
    # It stays checked when the other pattern allows nothing more there.
    doc["allowed_only"][2] = closed("PG-any", files=["a.step"])
    assert agree(tmp_path, doc, "baseline/a.step").not_judged == []


@pytest.mark.parametrize("second, unjudged", [("[a-z]+", ["x{n}"]), ("[a-w]+", []), ("(?!x)[a-z]+", [])],
                         ids=["overlap", "no-x", "lookahead"])
def test_two_variable_names_are_not_looked_into_only_when_a_name_fits_both(tmp_path, second, unjudged):
    grammar = [pattern("PG-x", "x{n}", n="[a-z0-9]+"), pattern("PG-any", "{t}", t=second)]
    doc = small(path_grammar=grammar, allowed_only=[closed(".", "PG-x", "PG-any"), closed("PG-x", files=["a.step"]),
                                                    closed("PG-any", files=["b.csv"])])
    t = agree(tmp_path, doc, "x1/a.step", "a/b.csv", *(["xa/b.csv"] if unjudged else []))
    assert t.not_judged == unjudged and "{t:" + second + "}/b.csv [optional]" in t.template.splitlines()


def test_two_patterns_written_alike_are_one_entry(tmp_path):
    grammar = [pattern("PG-a", "{t}", t="[a-z]+"), pattern("PG-b", "{t}", t="[a-z]+")]
    doc = small(path_grammar=grammar, allowed_only=[closed(".", "PG-a", "PG-b"), closed("PG-a", files=["a"]), closed("PG-b", files=["b"])])
    assert agree(tmp_path, doc, "x/a", "x/b").template.splitlines() == ["{t:[a-z]+}/ [optional] [multiple]"]


@pytest.mark.parametrize("change, entry", [
    ({"path_grammar": [pattern("PG-any", "{t}", t="[a-z]+")], "allowed_only": [closed(".", "PG-any"), closed("PG-any", files=["b.csv"])]}, "data/b.csv"),
    ({"path_grammar": [], "allowed_only": [closed(".", files=["a"], not_checked=["da*"])]}, "data/x"),
    ({"path_grammar": [], "allowed_only": [closed(".", files=["a"])],
      "rules": [{"path_segment": ["data"], "grain": "subtree"}]}, "data/x")],
    ids=["variable", "not-checked", "hidden"])
def test_a_required_name_that_a_folder_may_have_is_not_a_required_file(tmp_path, change, entry):
    doc = small(**{"required": [{"id": "RQ-data", "path": "data", **C}], **change})
    t = profile_to_template(doc)
    assert only_in_layout(tmp_path, parse_profile(doc), t.template, [entry]) == []
    assert "data [optional]" in t.template.splitlines() and (5, "RQ-data") in [(n["gap"], n["item"]) for n in t.not_carried]


def test_a_file_and_a_folder_may_be_allowed_under_one_name(tmp_path):
    doc = small(path_grammar=[pattern("PG-data", "data")], allowed_only=[closed(".", "PG-data", files=["data"]), closed("PG-data", files=["a"])])
    t = profile_to_template(doc)
    assert t.template.splitlines() == ["data/ [optional]", "data/a [optional]", "{file:data} [optional]"]
    for tree in (["data"], ["data/a"]):
        assert only_in_layout(tmp_path, parse_profile(doc), t.template, tree) == []


def test_a_file_entry_and_a_folder_entry_are_never_written_alike(tmp_path):
    """Egeria names an entry by its path, the same for a file and a folder."""
    doc = small(allowed_only=[closed(".", files=["a"], not_checked=["tmp*"])])
    assert agree(tmp_path, doc, "a", "tmp1", "tmp2/x").template.splitlines() == [
        "a [optional]", "{ignored:tmp[^/]*}/ [optional] [multiple]", "{ignored_file:tmp[^/]*} [optional] [multiple]"]


def test_a_folder_name_both_hidden_and_not_checked_is_one_entry(tmp_path):
    doc = small([{"path_segment": ["build"], "grain": "subtree"}], path_grammar=[pattern("PG-any", "{t}", t="[a-z]+")],
                allowed_only=[closed(".", "PG-any", not_checked=["build"]), closed("PG-any", files=["a"])])
    assert agree(tmp_path, doc, "x/a", "build/b").template.splitlines() == [
        "{ignored:build}/ [optional] [multiple]", "{t:[a-z]+}/ [optional] [multiple]", "{t:[a-z]+}/a [optional]",
        "{t:[a-z]+}/{ignored:build}/ [optional] [multiple]", "{ignored_file:build} [optional] [multiple]"]


@pytest.mark.parametrize("parent, lines, unjudged", [
    ("[a-z]+", ["{t:[a-z]+}/ [optional] [multiple]", "{t:[a-z]+}/sub/ [optional]"], ["{p}/sub"]),      # fits some of them
    ("[a-c]", ["{t:[a-c]}/ [optional] [multiple]", "{t:[a-c]}/sub/ [optional]", "{t:[a-c]}/sub/f [optional]"], []),   # all
    ("[0-9]", ["{t:[0-9]}/ [optional] [multiple]", "{t:[0-9]}/a [optional]"], [])],                         # none
    ids=["some", "all", "none"])
def test_a_folder_pattern_is_used_where_its_path_fits(tmp_path, parent, lines, unjudged):
    grammar = [pattern("PG-p", "{t}", t=parent), pattern("PG-sub", "{p}/sub", p="[a-d]")]
    doc = small(path_grammar=grammar, allowed_only=[closed(".", "PG-p"), closed("PG-p", "PG-sub", **({"files": ["a"]} if parent == "[0-9]" else {})),
                                                    closed("PG-sub", files=["f"])])
    t = agree(tmp_path, doc, "a/sub/f", "z/sub/x", "1/sub/x")
    assert t.template.splitlines() == lines and t.not_judged == unjudged


@pytest.mark.parametrize("rules, hidden", [
    ([{"extension": ".log"}], ["[^/]*\\.log"]),
    ([{"name": ["a.txt"]}], ["a\\.txt"]),
    ([{"name_regex": "^_(a|b)$"}], ["_(a|b)"]),
    ([{"path_glob": "run-*/*", "extension": [".x"]}], ["[^/]*\\.x"]),
    ([{"path_glob": "run-*/**", "extension": [".x"]}], ["[^/]*\\.x"]),
    ([{"path_glob": "run-*/out-?.txt"}], ["out\\-[^/]\\.txt"]),
    ([{"path_glob": "*/log.txt"}], ["log\\.txt"]),
    ([{"path_glob": "other/**", "extension": [".x"]}], []),                                  # another place
    ([{"path_glob": "run-*/sub/**", "extension": [".x"]}], []),                              # further down
    ([{"path_glob": "run-*/**", "grain": "subtree", "shown": True}, {"extension": ".log"}], []),   # shown first
    ([{"extension": ".log", "shown": True}, {"extension": ".log"}], []),
    ([{"extension": ".txt", "shown": True}, {"extension": ".log"}], ["[^/]*\\.log"]),
])
def test_which_file_names_are_hidden_in_a_folder(tmp_path, rules, hidden):
    doc = small(rules)
    found = HideRules(doc).inside([("run-{n:[0-9]+}", re.compile("run-[0-9]+"))])
    assert (found.files, found.problems) == (hidden, [])
    agree(tmp_path, doc, *(f"run-1/{f}" for f in ("z.log", "a.txt", "_a", "_c", "z.x", "out-1.txt", "log.txt")))


def test_a_hide_rule_for_one_kind_of_folder_that_cannot_be_written_leaves_it_unjudged(tmp_path):
    t = agree(tmp_path, small([{"path_glob": "run-*/**", "name_regex": "tmp"}]), "run-1/a-tmp-b")
    assert t.not_judged == ["run-{n}"] and (10, "hide rule R-0") in [(n["gap"], n["item"]) for n in t.not_carried]


def test_a_hide_rule_for_every_folder_that_cannot_be_written_is_only_listed():
    t = profile_to_template(small([{"name_regex": "tmp"}]))
    assert t.not_judged == [] and "run-{n:[0-9]+}/deck.inp [optional]" in t.template.splitlines()
    assert (10, "hide rule R-0") in [(n["gap"], n["item"]) for n in t.not_carried]


def test_a_folder_that_holds_only_hidden_files_is_the_listed_exception(tmp_path):
    doc = small([{"extension": ".log"}])
    t = profile_to_template(doc)
    assert only_in_layout(tmp_path, parse_profile(doc), t.template, ["run-1/deck.inp", "run-1/sub/z.log"]) == ["run-1/sub"]
    assert (10, "a folder that holds only hidden files") in [(n["gap"], n["item"]) for n in t.not_carried]


def test_names_that_start_with_a_dot_are_left_out():
    assert ".idea" not in profile_to_template(small([{"path_segment": [".idea", "venv"], "grain": "subtree"}])).template


def test_an_extending_profile_can_replace_or_disable_a_hide_rule():
    base = small([{"extension": ".log"}, {"extension": ".bak"}])
    child = {"profile_id": "child", "version": "1", "extends": ["small"], "disable": ["R-1"], "relevance": {"primary": ["component"]},
             "rules": [{"id": "R-0", "match": {"extension": ".log"}, "assign": {"role": "component"}, "grain": "dir"}]}
    assert HideRules(child, {"small": base}).inside([]).files == []
    assert HideRules({**child, "rules": [], "disable": []}, {"small": base}).inside([]).files == ["[^/]*\\.log", "[^/]*\\.bak"]
