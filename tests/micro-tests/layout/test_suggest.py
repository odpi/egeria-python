# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""The profile suggester (recognizer/suggest.py) on tiny synthetic path lists. Names only: every tree here is a path list."""
from . import _paths
import builtins
import os
from pathlib import Path

import pytest

from pyegeria.layout import suggest as sg

ROOT = _paths.ROOT
PROFILES = _paths.PROFILES
FIXTURE = ROOT / "samples" / "cae_sweep_fixture.paths.tsv"


def write(tmp_path, paths, name="t.tsv"):
    p = tmp_path / name
    p.write_text("".join(f"{x}\t1\n" for x in sorted(paths)), encoding="utf-8")
    return p


def by_id(res):
    return {r["profile_id"]: r for r in res["suggestions"]}


CODE = ["pom.xml", "src/main/java/a/A.java", "src/main/java/a/B.java", "src/main/java/a/C.java", "README.md"]


def test_manifest_signal_counts_specific_names_more(tmp_path):
    r = by_id(sg.suggest(write(tmp_path, ["campaign=2026-11-a/_campaign_manifest.json", "package.json"]), PROFILES))
    assert r["cae-sweep"]["signals"]["manifest"] > r["code-repo"]["signals"]["manifest"]
    assert "_campaign_manifest.json" in r["cae-sweep"]["signals"]["manifests_found"]


def test_grammar_fit_full_for_a_conforming_tree(tmp_path):
    res = sg.suggest(FIXTURE, PROFILES)
    r = by_id(res)
    assert r["cae-sweep"]["signals"]["grammar"] > 0.8
    assert r["fea-sweep"]["signals"]["grammar"] == 0.0
    assert r["code-repo"]["signals"]["grammar"] is None          # no grammar: None, never 0
    assert res["top"][0] == "cae-sweep"


def test_composition_code_repo_with_nested_docs_site(tmp_path):
    res = sg.suggest(write(tmp_path, CODE + ["docs/mkdocs.yml", "docs/docs/index.md"]), PROFILES)
    assert res["composition"]["profile"] == "code-repo-conventions,docs-site"
    assert res["top"][0] == "code-repo-conventions,docs-site"


def test_docs_site_alone_at_root(tmp_path):
    res = sg.suggest(write(tmp_path, ["mkdocs.yml", "docs/index.md", "docs/guide.md"]), PROFILES)
    assert res["composition"] is None
    assert res["top"][0] == "docs-site"


def test_root_site_beside_code_is_composed(tmp_path):
    """V3: a site config at the root beside code composes (v0 required it below the root)."""
    res = sg.suggest(write(tmp_path, CODE + ["mkdocs.yml", "docs/index.md"]), PROFILES)
    assert res["composition"]["profile"] == "code-repo-conventions,docs-site"
    assert res["top"][0] == "code-repo-conventions,docs-site"


def test_building_block_is_not_ranked(tmp_path):
    """V1: workspace-runtime-data (extended by egeria-workspace, nothing of its own) is listed as a building block, not ranked."""
    res = sg.suggest(write(tmp_path, CODE), PROFILES)
    assert [b["profile_id"] for b in res["building_blocks"]] == ["workspace-runtime-data"]
    assert "workspace-runtime-data" not in by_id(res)
    assert "generic-relevance" in by_id(res) and "worktree-copies" in by_id(res)


def test_cue_alone_scores_at_most_epsilon(tmp_path):
    """V2: a workspace cue with no manifest or grammar evidence cannot lift a profile above EPSILON."""
    ws = ["deploy/a/docker-compose.yml", "deploy/b/docker-compose.yml", "notes/x.md", "templates/t.yaml"]
    r = by_id(sg.suggest(write(tmp_path, ws), PROFILES))
    assert r["egeria-workspace"]["signals"]["applies_to"] == 1.0
    assert r["egeria-workspace"]["score"] <= sg.EPSILON


def test_manifests_found_has_no_duplicates(tmp_path):
    """V4."""
    r = by_id(sg.suggest(write(tmp_path, CODE + ["sub/pom.xml"]), PROFILES))
    found = r["code-repo-conventions"]["signals"]["manifests_found"]
    assert found == sorted(set(found))


def test_generic_is_fallback_only(tmp_path):
    res = sg.suggest(write(tmp_path, CODE), PROFILES)
    assert res["top"][0] != "generic-relevance"
    r = by_id(res)
    assert r["generic-relevance"]["score"] == sg.EPSILON


def test_tie_breaks_by_profile_id(tmp_path):
    """bids-dataset, cae-sweep and fea-sweep score the same on a tree with one text file and none extends another: they keep id order."""
    res = sg.suggest(write(tmp_path, ["notes.txt"]), PROFILES)
    r = by_id(res)
    trio = ["bids-dataset", "cae-sweep", "fea-sweep"]
    assert len({r[p]["score"] for p in trio}) == 1
    order = [x["profile_id"] for x in res["suggestions"] if x["profile_id"] in trio]
    assert order == trio


def test_specific_ranks_above_its_parent(tmp_path):
    order = [r["profile_id"] for r in sg.suggest(write(tmp_path, CODE), PROFILES)["suggestions"]]
    assert order.index("code-repo-conventions") < order.index("code-repo")


def test_workspace_cue_needs_parts_not_packages(tmp_path):
    modules = [f"mod{i}/build.gradle" for i in range(4)] + ["build.gradle", "settings.gradle"] + [f"nb/n{i}.ipynb" for i in range(5)]
    r = by_id(sg.suggest(write(tmp_path, modules), PROFILES))
    assert r["workspace-repo"]["signals"]["applies_to"] == 0.0     # most first-level folders are packages
    ws = ["deploy/a/docker-compose.yml", "deploy/b/docker-compose.yml", "notes/x.md", "templates/t.yaml", "pyproject.toml"]
    r = by_id(sg.suggest(write(tmp_path, ws, "w.tsv"), PROFILES))
    assert r["workspace-repo"]["signals"]["applies_to"] == 1.0


def test_large_list_is_stride_sampled_deterministically(tmp_path, monkeypatch):
    monkeypatch.setattr(sg, "MAX_FULL", 10)
    paths = [f"d{i:03d}/f.txt" for i in range(200)]
    a = sg.suggest(write(tmp_path, paths), PROFILES)
    b = sg.suggest(write(tmp_path, paths, "u.tsv"), PROFILES)
    assert a["tree"]["sampled"] and a["tree"]["sampled"]["stride"] > 1
    assert sg.dumps(a) == sg.dumps(b)


def test_output_is_byte_identical(tmp_path):
    p = write(tmp_path, CODE + ["docs/mkdocs.yml"])
    assert sg.dumps(sg.suggest(p, PROFILES)) == sg.dumps(sg.suggest(p, PROFILES))


def test_names_only_opens_no_file_but_the_list_and_profiles(tmp_path, monkeypatch):
    lst = write(tmp_path, CODE + ["docs/mkdocs.yml"])
    allowed = {str(lst.resolve())}
    real_open, real_os_open = builtins.open, os.open

    def guard(path, *a, **k):
        rp = str(Path(path).resolve())
        if rp not in allowed and not rp.startswith(str(PROFILES.resolve())) and not rp.endswith(".py"):
            raise AssertionError(f"suggest opened {path}")
        return real_open(path, *a, **k)

    def guard_os(path, *a, **k):
        rp = str(Path(path).resolve())
        if rp not in allowed and not rp.startswith(str(PROFILES.resolve())) and not rp.endswith((".py", ".pyc")):
            raise AssertionError(f"suggest os.opened {path}")
        return real_os_open(path, *a, **k)

    monkeypatch.setattr(builtins, "open", guard)
    monkeypatch.setattr(os, "open", guard_os)
    res = sg.suggest(lst, PROFILES)
    assert res["top"]


def test_cli_writes_json(tmp_path):
    p = write(tmp_path, CODE)
    out = tmp_path / "s.json"
    assert sg.main([str(p), "--profiles-dir", str(PROFILES), "--json", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == sg.dumps(sg.suggest(p, PROFILES))


# ---- the workspace-structure signal W, its precedence SC-W, and the suggested_composition field --------------------------------------------
def structure(tmp_path, paths, name="w.tsv"):
    res = sg.suggest(write(tmp_path, paths, name), PROFILES)
    return res, by_id(res)["workspace-repo"]["signals"]


def files(folder, n, ext=".txt", first=None):
    out = [f"{folder}/{first}"] if first else []
    return out + [f"{folder}/f{i:03d}{ext}" for i in range(n - len(out))]


@pytest.mark.parametrize("cls, paths", [
    ("P", files("pkg", 4, ".txt", "pyproject.toml")),
    ("C", files("lib", 4, ".py")),
    ("D", files("deploy", 4, ".txt", "a/b/docker-compose.yml")),
    ("N", files("labs", 4, ".ipynb")),
    ("M", files("notes", 5, ".md")),
    ("S", files("data", 5, ".csv")),
])
def test_structure_classes(tmp_path, cls, paths):
    """Each W class, alone in a tree: one first-level folder of that class."""
    _, s = structure(tmp_path, paths)
    assert s["structure_detail"]["folders"][cls] == 1
    assert sum(s["structure_detail"]["folders"].values()) == 1


def test_structure_class_order(tmp_path):
    """First match wins: a manifest at the top beats code, code beats a compose file, a compose file beats notebooks."""
    _, s = structure(tmp_path, ["a/pyproject.toml", "a/x.py", "a/y.py", "a/compose.yml",
                                "b/m1.py", "b/m2.py", "b/compose.yml", "b/r.txt",
                                "c/compose.yml", "c/n1.ipynb", "c/n2.ipynb", "c/n3.ipynb"])
    assert s["structure_detail"]["folders"] == {"P": 1, "C": 1, "D": 1, "N": 0, "M": 0, "S": 0}


def test_compose_deeper_than_two_is_not_a_deployment(tmp_path):
    _, s = structure(tmp_path, files("deploy", 4, ".txt", "a/b/c/docker-compose.yml"))
    assert s["structure_detail"]["folders"]["D"] == 0


def test_hidden_folders_and_root_files_are_not_counted(tmp_path):
    _, s = structure(tmp_path, files(".cache", 5, ".py") + files("x/node_modules", 5, ".js") + ["README.md", "pyproject.toml"] + files("labs", 3, ".ipynb"))
    assert s["structure_detail"]["files"] == 3
    assert s["structure"] == 1.0


def test_structure_needs_a_deployment_or_notebook_part(tmp_path):
    """Documentation and data alone never make a workspace: W is 0."""
    _, s = structure(tmp_path, files("notes", 5, ".md") + files("data", 5, ".csv"))
    assert s["structure"] == 0.0


def test_structure_subtracts_package_and_code_files(tmp_path):
    _, s = structure(tmp_path, files("labs", 3, ".ipynb") + files("lib", 7, ".py"))
    assert s["structure"] == 0.0                                  # 0.3 - 0.7, floored at 0


@pytest.mark.parametrize("d, p, first", [(6, 4, True), (59, 41, False)])
def test_precedence_at_the_tau_boundary(tmp_path, d, p, first):
    """W = 0.6 - 0.4 = 0.20 (= TAU_W) takes precedence; W = 0.59 - 0.41 = 0.18 does not."""
    res, s = structure(tmp_path, files("deploy", d, ".yaml", "compose.yml") + files("pkg", p, ".txt", "pyproject.toml"))
    assert s["structure"] == pytest.approx(0.2 if first else 0.18)
    assert (res["top"][0] == "workspace-repo") is first


def test_precedence_above_a_composition(tmp_path):
    """SC-W puts workspace-repo first even where code and a site are composed; the composition stays in the list."""
    paths = CODE + ["mkdocs.yml", "docs/index.md"] + files("deploy", 20, ".yaml", "compose.yml") + files("labs", 20, ".ipynb")
    res, s = structure(tmp_path, paths)
    assert s["structure"] >= sg.TAU_W
    assert res["suggested_composition"] is not None
    assert res["top"][:2] == ["workspace-repo", "code-repo-conventions,docs-site"]


def test_structure_is_never_scored(tmp_path, monkeypatch):
    """v0.2 scores are byte-identical whatever W is: W only reorders."""
    paths = CODE + files("deploy", 20, ".yaml", "compose.yml") + files("labs", 20, ".ipynb")
    a = sg.suggest(write(tmp_path, paths), PROFILES)
    real = sg.s_structure
    monkeypatch.setattr(sg, "s_structure", lambda rules, tree: (0.0, real(rules, tree)[1]))
    b = sg.suggest(write(tmp_path, paths, "u.tsv"), PROFILES)
    assert [(r["profile_id"], r["score"]) for r in a["suggestions"]] == [(r["profile_id"], r["score"]) for r in b["suggestions"]]
    assert a["top"][0] == "workspace-repo" and b["top"][0] != "workspace-repo"


def test_top_order_is_v02_with_a_composition(tmp_path):
    """`top` keeps v0.2's order, the composition first and then the profiles by score, even when a profile scores above it."""
    fixture = [line.split("\t")[0] for line in FIXTURE.read_text(encoding="utf-8").splitlines() if line]
    res = sg.suggest(write(tmp_path, fixture + ["pyproject.toml", "mkdocs.yml", "docs/index.md"]), PROFILES)
    r = by_id(res)
    assert res["suggested_composition"]["score"] < r["cae-sweep"]["score"]
    assert res["top"] == ["code-repo-conventions,docs-site"] + [x["profile_id"] for x in res["suggestions"]][:2]
    assert res["top"][:2] == ["code-repo-conventions,docs-site", "cae-sweep"]


def test_composition_alias_is_identical(tmp_path):
    for paths in (CODE + ["mkdocs.yml"], CODE):
        res = sg.suggest(write(tmp_path, paths), PROFILES)
        assert res["suggested_composition"] == res["composition"]


# ---- profiles of one's own (search_dirs) ------------------------------------------------------------------------------------------------------
SAMPLE_OWN = Path(__file__).resolve().parent / "samples" / "user-preferences-example.yaml"


def own_profile(folder, pid, extends="code-repo-conventions"):
    """A valid profile of one's own: the shipped sample under a new id, extending `extends`."""
    text = SAMPLE_OWN.read_text(encoding="utf-8").replace("profile_id: user-preferences-example", f"profile_id: {pid}")
    text = text.replace("extends: [code-repo-conventions]", f"extends: [{extends}]")
    (folder / f"{pid}.yaml").write_text(text, encoding="utf-8")
    return folder / f"{pid}.yaml"


def test_a_profile_of_ones_own_that_extends_a_shipped_one_is_ranked_beside_it(tmp_path):
    mine = tmp_path / "mine"
    mine.mkdir()
    own_profile(mine, "my-conventions")
    tree = write(tmp_path, CODE)
    res = sg.suggest(tree, search_dirs=[mine])
    r = by_id(res)
    assert r["my-conventions"]["source"] == "user" and r["code-repo-conventions"]["source"] == "shipped"
    assert r["my-conventions"]["score"] == r["code-repo-conventions"]["score"] > sg.EPSILON
    ranked = [x["profile_id"] for x in res["suggestions"]]
    assert ranked.index("my-conventions") < ranked.index("code-repo-conventions"), "an extender that ties its parent ranks above it"
    assert res["not_loaded"] == [] and res["search_dirs"] == [str(mine)]


def test_a_folder_of_ones_own_never_moves_a_shipped_profiles_score(tmp_path):
    mine = tmp_path / "mine"
    mine.mkdir()
    own_profile(mine, "my-conventions")
    tree = write(tmp_path, CODE + ["package.json", "docs/mkdocs.yml"])
    alone, beside = by_id(sg.suggest(tree)), by_id(sg.suggest(tree, search_dirs=[mine]))
    for pid, row in alone.items():
        assert beside[pid]["score"] == row["score"] and beside[pid]["signals"] == row["signals"], pid
    assert [b["profile_id"] for b in sg.suggest(tree, search_dirs=[mine])["building_blocks"]] == \
        [b["profile_id"] for b in sg.suggest(tree)["building_blocks"]]


def test_without_search_dirs_the_result_is_unchanged(tmp_path):
    tree = write(tmp_path, CODE)
    a, b = sg.suggest(tree), sg.suggest(tree, PROFILES)
    assert sg.dumps(a) == sg.dumps(b)
    assert "not_loaded" not in a and "search_dirs" not in a and all("source" not in r for r in a["suggestions"])


def test_a_profile_that_does_not_load_is_listed_with_its_reason_not_dropped(tmp_path):
    import shutil

    from pyegeria.layout.profiles import SHIPPED_DIR

    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "broken.yaml").write_text("profile_id: broken\nversion: 0.1.0\n", encoding="utf-8")
    shutil.copy(SHIPPED_DIR / "worktree-copies.yaml", mine / "worktree-copies.yaml")
    res = sg.suggest(write(tmp_path, CODE), search_dirs=[mine])
    gone = {x["profile_id"]: x for x in res["not_loaded"]}
    assert set(gone) == {"broken", "worktree-copies"} and all(x["source"] == "user" and x["error"] for x in gone.values())
    assert by_id(res)["worktree-copies"]["source"] == "shipped", "the shipped profile is still ranked"
    assert "broken" not in by_id(res)


def test_profiles_dir_and_search_dirs_together_are_refused(tmp_path):
    from pyegeria.layout.profiles import ProfileError

    with pytest.raises(ProfileError, match="not both"):
        sg.suggest(write(tmp_path, CODE), tmp_path, search_dirs=[tmp_path])


def test_the_command_line_takes_search_dirs(tmp_path, capsys):
    mine = tmp_path / "mine"
    mine.mkdir()
    own_profile(mine, "my-conventions")
    (mine / "broken.yaml").write_text("profile_id: broken\nversion: 0.1.0\n", encoding="utf-8")
    out = tmp_path / "s.json"
    assert sg.main([str(write(tmp_path, CODE)), "--search-dir", str(mine), "--top", "5", "--json", str(out)]) == 0
    printed = capsys.readouterr()
    assert "my-conventions" in printed.out and "not ranked: broken (user" in printed.err
    import json
    assert json.loads(out.read_text(encoding="utf-8"))["search_dirs"] == [str(mine)]


# ---- a manifest name counts only where its rule can match (worktree-copies and a lone worktree's .git file) -----------------------------------
REPO = ["pyproject.toml", "src/pkg/__init__.py", "src/pkg/a.py", "src/pkg/b.py", "src/pkg/c.py", "README.md"]


def test_a_lone_worktree_no_longer_ranks_worktree_copies_above_code_repo(tmp_path):
    """A tree that IS a linked worktree has a .git FILE at its root; worktree-copies' rule names a .git file inside a top-level wt-*/ws-*
    folder, so the root's does not count for it."""
    res = sg.suggest(write(tmp_path, [".git"] + REPO), PROFILES)
    r = by_id(res)
    assert r["worktree-copies"]["signals"]["manifest"] == 0.0 and r["worktree-copies"]["score"] <= sg.EPSILON
    assert r["code-repo"]["score"] > r["worktree-copies"]["score"]
    assert r["code-repo-conventions"]["score"] > r["worktree-copies"]["score"]
    assert res["top"][0] != "worktree-copies"


def test_a_clone_does_not_suggest_worktree_copies(tmp_path):
    r = by_id(sg.suggest(write(tmp_path, [".git/HEAD", ".git/config", ".git/objects/ab/cdef"] + REPO), PROFILES))
    assert r["worktree-copies"]["signals"]["manifest"] == 0.0 and r["worktree-copies"]["score"] <= sg.EPSILON


def test_a_workspace_holding_wt_copies_still_suggests_worktree_copies(tmp_path):
    tree = ["wt-one/.git", "wt-one/pyproject.toml", "wt-one/src/x.py", "ws-two/.git", "ws-two/README.md", "main/pyproject.toml", "main/src/x.py"]
    res = sg.suggest(write(tmp_path, tree), PROFILES)
    r = by_id(res)
    assert r["worktree-copies"]["signals"]["manifest"] == 1.0 and ".git" in r["worktree-copies"]["signals"]["manifests_found"]
    assert res["top"].index("worktree-copies") < 3


def test_a_name_counts_anywhere_when_any_source_lists_it_without_a_glob(tmp_path):
    from pyegeria.layout.profiles import load_profile

    where = sg.manifest_item_where(load_profile("worktree-copies", PROFILES))
    assert where[frozenset({".git"})] is not None, "worktree-copies' .git is placed by its rule's path_glob"
    where = sg.manifest_item_where(load_profile("cae-sweep", PROFILES))
    assert where[frozenset({"_campaign_manifest.json"})] is None, "a rule with no path_glob: anywhere"
