# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Phase 1k K1: a private config-only npm package (package.json "private": true, read; not the repository root) whose files are, by NAME only, shared configuration
(the closed list shared-config-files plus lint-config-names; index.* only with another configuration file or a config word) or package housekeeping, with at least one
configuration file, is a component of kind shared-configuration (R-conv-private-config-package, before R-ts-private-package). (b2): when a WORD of the package folder's
name (split at - and _, case-insensitive) is a closed config word, its .json/.jsonc/.js/.cjs/.mjs/.ts/.cts/.mts/.yaml/.yml files count as configuration too, unless a file
is below a src, test, tests or __tests__ folder of the package. Setting private-config-packages-are-components (default true). Synthetic trees only."""
from . import _paths
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from pyegeria.layout import manifests as mf
from pyegeria.layout.profiles import ProfileError, load_profile
from pyegeria.layout.recognize import Recognizer
from .test_i import DEFINED_BY, PRIV, PUB, survey
from .test_j import mine, reads_of, run, write

PROFILES = _paths.PROFILES
K1 = "R-conv-private-config-package"


def pkg(d, *names, private=True, root=PUB):
    files = {"package.json": root, f"{d}/package.json": PRIV if private else PUB}
    files.update({f"{d}/{n}": "x" for n in names})
    return files


def claimed(r, d):
    return d in r.allc and r.f[d]["rule_id"] == K1 and r.f[d]["role"] == "component" and r.f[d]["kind"] == "shared-configuration" \
        and r.f[d]["basis"] == "manifest-content"


def today(r, d):
    return d in r.allc and r.f[d]["rule_id"] == "R-comp-package-json" and r.f[d]["kind"] == "node-package"


# ======================================================================== the brief's synthetic tests (1)-(16) ======================================================
def test_01_an_eslint_config_package_is_a_shared_configuration_component(tmp_path):
    r = survey(tmp_path, pkg("configs/eslint", "index.js", ".eslintrc.json"))
    assert claimed(r, "configs/eslint")


def test_02_a_tsconfig_package_is_a_component(tmp_path):
    r = survey(tmp_path, pkg("configs/ts", "tsconfig.base.json", "tsconfig.node.json"))
    assert claimed(r, "configs/ts")


def test_03_one_source_file_and_today_s_rules_apply(tmp_path):
    r = survey(tmp_path, pkg("configs/ts", "tsconfig.base.json", "tsconfig.node.json", "src/a.ts"))
    assert today(r, "configs/ts")


def test_04_an_index_js_without_a_config_file_is_not_claimed(tmp_path):
    r = survey(tmp_path, pkg("pkgs/core", "index.js"))
    assert today(r, "pkgs/core")


def test_05_a_non_private_config_package_is_unchanged(tmp_path):
    r = survey(tmp_path, pkg("configs/eslint", "index.js", ".eslintrc.json", private=False))
    assert today(r, "configs/eslint")


def test_06_the_i1b_case_is_still_test_support_and_the_rule_order_holds(tmp_path):
    r = survey(tmp_path, pkg("private/util-test", "index.js", "src/x.ts"))
    assert "private/util-test" not in r.allc and r.f["private/util-test"]["rule_id"] == "R-ts-private-package" and r.f["private/util-test"]["role"] == "test-support"
    ids = [x.id for x in load_profile("code-repo-conventions", PROFILES).rules]
    assert ids.index("R-tool-package") < ids.index(K1) == ids.index("R-ts-private-package") - 1


ALL_CASES = {**pkg("configs/eslint", "index.js", ".eslintrc.json"), **pkg("configs/ts", "tsconfig.base.json", "tsconfig.node.json"),
             **pkg("eslint-config-acme", "index.js"), **pkg("config-typescript", "base.json", "nextjs.json", "README.md"),
             **pkg("eslint-config", "index.ts", "types.d.ts"), **pkg("utils", "index.js"), **pkg("config-x", "base.json", "src/a.ts"),
             **pkg("shared", "base.json"), **pkg("tooling/eslint-config", "index.js"), **pkg("splinter-presets", "base.json"),
             **pkg("private/util-test", "index.js"), "lib/pom.xml": "<project/>", "core/pyproject.toml": "[project]\nname='c'\n"}
CLAIMED = ("configs/eslint", "configs/ts", "eslint-config-acme", "config-typescript", "eslint-config")


def test_07_the_setting_off_is_today_s_behaviour(tmp_path):
    (tmp_path / "pon").mkdir()
    on = run(tmp_path / "on", mine(tmp_path / "pon", **{"private-config-packages-are-components": True}), ALL_CASES)   # the same overlay id both ways
    p = mine(tmp_path, **{"private-config-packages-are-components": False})
    assert K1 not in [r.id for r in p.rules] and p.manifest_reading.skip_fields == frozenset()     # private-test-packages-internal is still on: the field is read
    off = run(tmp_path / "off", p, ALL_CASES)
    assert all(on.f[d]["rule_id"] == K1 for d in CLAIMED) and all(off.f[d]["rule_id"] == "R-comp-package-json" for d in CLAIMED)
    assert {d: x for d, x in on.f.items() if d not in CLAIMED} == {d: x for d, x in off.f.items() if d not in CLAIMED}
    assert sorted(on.allc) == sorted(off.allc)                                               # the same components: only their rule and kind differ
    raw_on = (tmp_path / "on" / "out" / "findings.jsonl").read_text().splitlines()
    raw_off = (tmp_path / "off" / "out" / "findings.jsonl").read_text().splitlines()
    assert [x for x in raw_on if json.loads(x)["path"] not in CLAIMED] == [x for x in raw_off if json.loads(x)["path"] not in CLAIMED]   # byte for byte


def test_08_unaffected_finding_ids_do_not_change(tmp_path):
    files1 = {"package.json": PUB, "lib/pom.xml": "<project/>", "core/pyproject.toml": "[project]\nname='c'\n"}
    r1 = survey(tmp_path, files1, out="r1", name="tree1")
    r2 = survey(tmp_path, {**files1, **pkg("configs/eslint", "index.js", ".eslintrc.json"), **pkg("config-typescript", "base.json")}, out="r2", name="tree2")
    assert load_profile("code-repo-conventions", PROFILES).major == "0" and claimed(r2, "configs/eslint") and claimed(r2, "config-typescript")
    for d in ("core", "lib"):
        rid = r1.f[d]["rule_id"]
        assert r1.f[d]["finding_id"] == r2.f[d]["finding_id"] == hashlib.sha256(f"{DEFINED_BY[rid]}@0|{rid}|{d}".encode()).hexdigest()[:16]
    assert r2.f["configs/eslint"]["finding_id"] == hashlib.sha256(f"code-repo-conventions@0|{K1}|configs/eslint".encode()).hexdigest()[:16]


def test_09_a_config_word_in_the_folder_name_claims_an_index_only_package(tmp_path):
    assert claimed(survey(tmp_path, pkg("eslint-config-acme", "index.js")), "eslint-config-acme")


def test_10_no_config_word_and_no_config_file_is_not_claimed(tmp_path):
    assert today(survey(tmp_path, pkg("utils", "index.js")), "utils")


def test_11_preset_json_in_a_config_word_package_is_claimed(tmp_path):
    assert claimed(survey(tmp_path, pkg("config-typescript", "base.json", "nextjs.json", "README.md")), "config-typescript")


def test_12_ts_and_d_ts_in_a_config_word_package_are_claimed(tmp_path):
    assert claimed(survey(tmp_path, pkg("eslint-config", "index.ts", "types.d.ts")), "eslint-config")


def test_13_the_src_exception(tmp_path):
    assert today(survey(tmp_path, pkg("config-x", "base.json", "src/a.ts")), "config-x")


def test_14_no_config_word_is_not_claimed(tmp_path):
    assert today(survey(tmp_path, pkg("shared", "base.json")), "shared")


def test_15_a_config_package_under_tooling_stays_tooling(tmp_path):
    r = survey(tmp_path, pkg("tooling/eslint-config", "index.js"))
    assert "tooling/eslint-config" not in r.allc and r.f["tooling/eslint-config"]["rule_id"] == "R-tool-package"
    ids = [x.id for x in load_profile("code-repo-conventions", PROFILES).rules]
    assert ids.index("R-tool-package") < ids.index(K1)


def test_16_config_words_match_whole_words_not_substrings(tmp_path):
    assert today(survey(tmp_path, pkg("splinter-presets", "base.json")), "splinter-presets")


# ======================================================================== more edges ================================================================================
@pytest.mark.parametrize("d", ["eslintconfig", "myconfig", "configurations", "linting-x", "babelfish", "jester", "x.config", "postcss2"])
def test_a_config_word_inside_a_longer_word_does_not_count(tmp_path, d):
    assert today(survey(tmp_path, pkg(d, "base.json")), d)


@pytest.mark.parametrize("d", ["ESLint-Config", "x_PRETTIER", "Tailwind_preset", "a-b-lint", "pkgs/configs", "tsconfig", "commitlint-x", "jest-presets", "vitest_shared",
                               "postcss", "stylelint-x", "babel-x", "pkgs/config"])   # a TOP-LEVEL config or configs folder is R-conv-config's (an earlier rule)
def test_every_config_word_and_separator_and_case_counts(tmp_path, d):
    assert claimed(survey(tmp_path, pkg(d, "base.json")), d)


@pytest.mark.parametrize("seg", ["src", "test", "tests", "__tests__", "SRC"])
def test_every_excluded_segment_and_at_any_depth(tmp_path, seg):
    assert today(survey(tmp_path, pkg("eslint-config", "index.js", f"{seg}/a.js")), "eslint-config")
    assert today(survey(tmp_path, pkg("prettier-config", "index.js", f"lib/{seg}/a.json"), out="o2", name="t2"), "prettier-config")


@pytest.mark.parametrize("name", ["a.json", "a.jsonc", "a.js", "a.cjs", "a.mjs", "a.ts", "a.cts", "a.mts", "a.d.ts", "a.d.cts", "a.d.mts", "a.yaml", "a.yml", "A.JSON",
                                  "lib/rules/a.js"])
def test_every_b2_extension_counts_in_a_config_word_package(tmp_path, name):
    assert claimed(survey(tmp_path, pkg("eslint-config", name)), "eslint-config")


@pytest.mark.parametrize("name", ["a.tsx", "a.jsx", "a.py", "a.md", "a.css", "a.toml", "a.json5", "a.txt"])
def test_other_extensions_do_not_count_in_a_config_word_package(tmp_path, name):
    assert today(survey(tmp_path, pkg("eslint-config", "index.js", name)), "eslint-config")


@pytest.mark.parametrize("name", ["tsconfig.json", "tsconfig.lib.json", "jsconfig.json", ".eslintrc", ".eslintrc.cjs", "eslint.config.mjs", ".prettierrc", "prettier.config.js",
                                  ".stylelintrc.json", "stylelint.config.cjs", "babel.config.js", ".babelrc", "jest.config.ts", "jest.preset.js", "vitest.config.mts",
                                  "biome.json", "biome.jsonc", "tslint.json", ".editorconfig", "commitlint.config.js", ".commitlintrc.json", "lint-staged.config.mjs",
                                  ".lintstagedrc", ".markdownlint.json", ".markdownlint-cli2.yaml", "postcss.config.js", "tailwind.config.ts", "checkstyle.xml", ".flake8",
                                  "TSCONFIG.JSON"])
def test_every_listed_configuration_name_makes_a_shared_configuration_package(tmp_path, name):
    assert claimed(survey(tmp_path, pkg("shared", name)), "shared")


@pytest.mark.parametrize("names", [(".eslintignore",), (".prettierignore",), ("tsconfig.json", ".eslintignore", ".prettierignore")])
def test_the_two_ignore_files_are_configuration(tmp_path, names):
    assert claimed(survey(tmp_path, pkg("shared", *names)), "shared")


@pytest.mark.parametrize("name", [".stylelintignore", ".gitattributes", "vitest.workspace.ts", "webpack.config.js", "rollup.config.js", "tsconfig.yaml", "base.json"])
def test_names_outside_the_list_are_not_configuration(tmp_path, name):
    assert today(survey(tmp_path, pkg("shared", "tsconfig.json", name)), "shared")


def test_housekeeping_is_allowed_but_is_not_configuration(tmp_path):
    hk = ("README.md", "readme", "LICENSE", "LICENSE.txt", "CHANGELOG.md", ".npmignore", ".gitignore", ".npmrc")
    assert claimed(survey(tmp_path, pkg("shared", "tsconfig.json", *hk)), "shared")
    assert today(survey(tmp_path, pkg("shared", *hk), out="o2", name="t2"), "shared")                     # (c): no configuration file
    assert today(survey(tmp_path, pkg("eslint-config", *hk), out="o3", name="t3"), "eslint-config")       # (c): package.json is housekeeping, not (b2)


@pytest.mark.parametrize("name", ["index.js", "index.cjs", "index.mjs", "index.json"])
def test_an_index_file_counts_only_with_another_configuration_file(tmp_path, name):
    assert claimed(survey(tmp_path, pkg("shared", name, ".prettierrc")), "shared")
    assert today(survey(tmp_path, pkg("shared", name), out="o2", name="t2"), "shared")


def test_an_index_file_below_the_package_folder_is_not_configuration_without_a_config_word(tmp_path):
    assert today(survey(tmp_path, pkg("shared", ".prettierrc", "lib/index.js")), "shared")


def test_the_repository_root_is_never_claimed(tmp_path):
    r = survey(tmp_path, {"package.json": PRIV, "tsconfig.json": "{}", ".eslintrc.json": "{}"})
    assert r.f["."]["rule_id"] == "R-comp-package-json"


def test_without_manifest_reading_nothing_changes(tmp_path):
    assert today(survey(tmp_path, pkg("configs/eslint", "index.js", ".eslintrc.json"), blobs=False), "configs/eslint")


def test_a_private_aggregator_is_not_claimed(tmp_path):
    files = {"mono/package.json": json.dumps({"name": "m", "private": True, "workspaces": ["packages/*"]}), "mono/tsconfig.json": "{}", "mono/packages/a/package.json": PUB}
    r = survey(tmp_path, files)
    assert r.f["mono"]["rule_id"] == "M-aggregator"


def test_the_files_of_a_shared_configuration_package_keep_their_roles(tmp_path):
    files = pkg("configs/eslint", "index.js", ".eslintrc.json")
    r1 = survey(tmp_path, files, out="o1", name="t1")
    r2 = survey(tmp_path, {**files, "configs/eslint/package.json": PUB}, out="o2", name="t2")
    assert claimed(r1, "configs/eslint") and today(r2, "configs/eslint") and r1.rule == r2.rule


def test_no_new_file_is_read(tmp_path):
    r = survey(tmp_path, pkg("configs/eslint", "index.js", ".eslintrc.json"))
    assert r.reads == ["package.json", "configs/eslint/package.json"]


def test_k1_in_the_composite_profile(tmp_path):
    r = survey(tmp_path, pkg("configs/eslint", "index.js", ".eslintrc.json"), profile="code-repo-conventions,docs-site")
    assert claimed(r, "configs/eslint")


# ======================================================================== the reader skip: the Architect's conditions (a)-(c) =====================================
BOTH = {"x-test/package.json": PRIV, "x-test/index.js": "x", "eslint-config/package.json": PRIV, "eslint-config/index.js": "x", "package.json": PUB}


def test_a_both_settings_off_skip_the_private_field(tmp_path):
    p = mine(tmp_path, **{"private-test-packages-internal": False, "private-config-packages-are-components": False})
    assert p.manifest_reading.skip_fields == frozenset({"package-json.private"})
    off = run(tmp_path / "off", p, BOTH)
    assert off.f["x-test"]["rule_id"] == off.f["eslint-config"]["rule_id"] == "R-comp-package-json"
    assert all(d.private is False for ds in reads_of(tmp_path, p, BOTH).reading.decls.values() for d in ds)


def test_b_test_packages_off_config_packages_on_reads_the_field_and_k1_claims(tmp_path):
    p = mine(tmp_path, **{"private-test-packages-internal": False})
    assert p.manifest_reading.skip_fields == frozenset() and "R-ts-private-package" not in [r.id for r in p.rules] and K1 in [r.id for r in p.rules]
    r = run(tmp_path / "b", p, BOTH)
    assert r.f["eslint-config"]["rule_id"] == K1 and r.f["x-test"]["rule_id"] == "R-comp-package-json"
    assert any(d.private for ds in reads_of(tmp_path, p, BOTH).reading.decls.values() for d in ds)


def test_c_config_packages_off_test_packages_on_reads_the_field_and_i1_claims(tmp_path):
    p = mine(tmp_path, **{"private-config-packages-are-components": False})
    assert p.manifest_reading.skip_fields == frozenset() and K1 not in [r.id for r in p.rules] and "R-ts-private-package" in [r.id for r in p.rules]
    r = run(tmp_path / "c", p, BOTH)
    assert r.f["x-test"]["rule_id"] == "R-ts-private-package" and r.f["eslint-config"]["rule_id"] == "R-comp-package-json"


def test_both_settings_declare_the_one_field_they_read():
    d = load_profile("code-repo-conventions", PROFILES).settings_decl
    assert d["private-config-packages-are-components"]["reads"] == d["private-test-packages-internal"]["reads"] == ("package-json.private",)
    assert d["private-config-packages-are-components"]["default"] is True and d["private-config-packages-are-components"]["type"] == "bool"


# ======================================================================== the profile ================================================================================
SHARED_CONFIG_FILES = ["tsconfig*.json", "jsconfig*.json", ".eslintrc*", "eslint.config.*", ".eslintignore", ".prettierrc*", "prettier.config.*", ".prettierignore",
                       ".stylelintrc*", "stylelint.config.*", "babel.config.*", ".babelrc*", "jest.config.*", "jest.preset.*", "vitest.config.*",
                       "biome.json", "biome.jsonc", "tslint.json", ".editorconfig", "commitlint.config.*", ".commitlintrc*", "lint-staged.config.*", ".lintstagedrc*",
                       ".markdownlint*", "postcss.config.*", "tailwind.config.*"]
CONFIG_WORDS = ["config", "configs", "eslint", "prettier", "tsconfig", "stylelint", "babel", "jest", "vitest", "lint", "tailwind", "postcss", "commitlint"]


def test_the_closed_lists_are_exactly_the_review_s():
    raw = yaml.safe_load((PROFILES / "code-repo-conventions.yaml").read_text(encoding="utf-8"))
    assert raw["lists"]["shared-config-files"] == SHARED_CONFIG_FILES
    rule = next(x for x in raw["rules"] if x["id"] == K1)
    cp = rule["match"]["config_package"]
    assert cp["names"] == ["$shared-config-files", "$lint-config-names"] and cp["words"] == CONFIG_WORDS
    assert cp["housekeeping"] == ["package.json", "README*", "LICENSE*", "CHANGELOG*", ".npmignore", ".gitignore", ".npmrc"]
    assert cp["index"] == ["index.js", "index.cjs", "index.mjs", "index.json"] and cp["word_exclude_segments"] == ["src", "test", "tests", "__tests__"]
    assert cp["word_extensions"] == [".json", ".jsonc", ".js", ".cjs", ".mjs", ".ts", ".cts", ".mts", ".yaml", ".yml"]
    assert rule["when"] == {"private-config-packages-are-components": True} and rule["match"]["manifest_private"] is True


def test_the_k1_rule_carries_provenance_and_the_known_limits():
    p = load_profile("code-repo-conventions", PROFILES)
    r = next(x for x in p.rules if x.id == K1)
    assert p.version == "0.12.0" and load_profile("code-repo", PROFILES).version == "0.5.0"
    assert r.role == "component" and r.kind == "shared-configuration" and r.basis == "manifest-content" and r.grain == "component" and r.tuned_on
    assert "Known limits" in r.evidence and "never a substring" in r.evidence and {"shared-config-files", "lint-config-names"} <= r.list_refs


def test_the_list_is_overridable(tmp_path):
    p = load_profile("code-repo-conventions", PROFILES)
    write(tmp_path, "narrow", {"profile_id": "narrow", "version": "0.1.0", "status": "proposed", "applies_to": "code-repo", "roles": ["component"],
                               "relevance": {"primary": ["component"], "supporting": [], "hidden": []}, "rules": [], "extends": ["code-repo-conventions"],
                               "lists": {"shared-config-files": {"remove": ["tsconfig*.json"]}}})
    n = load_profile("narrow", tmp_path)
    files = pkg("configs/ts", "tsconfig.base.json")
    assert run(tmp_path / "d", p, files).f["configs/ts"]["rule_id"] == K1
    assert run(tmp_path / "n", n, files).f["configs/ts"]["rule_id"] == "R-comp-package-json"


@pytest.mark.parametrize("bad", [
    {"names": ["a"], "housekeeping": ["b"], "index": ["c"], "words": ["d"], "word_extensions": [".e"]},                                  # a key missing
    {"names": [], "housekeeping": ["b"], "index": ["c"], "words": ["d"], "word_extensions": [".e"], "word_exclude_segments": ["f"]},     # an empty list
    {"names": ["a"], "housekeeping": ["b"], "index": ["c"], "words": ["d-x"], "word_extensions": [".e"], "word_exclude_segments": ["f"]},  # a word with -
    {"names": ["a"], "housekeeping": ["b"], "index": ["c"], "words": ["d"], "word_extensions": ["e"], "word_exclude_segments": ["f"]},    # not an extension
    {"names": ["a/b"], "housekeeping": ["b"], "index": ["c"], "words": ["d"], "word_extensions": [".e"], "word_exclude_segments": ["f"]},  # a path
    ["a"],
])
def test_the_new_key_is_validated(tmp_path, bad):
    write(tmp_path, "v", {"profile_id": "v", "version": "0.1.0", "status": "proposed", "applies_to": "code-repo", "roles": ["component"],
                          "relevance": {"primary": ["component"], "supporting": [], "hidden": []},
                          "rules": [{"id": "R", "match": {"has_file": "package.json", "config_package": bad}, "assign": {"role": "component"}, "grain": "component",
                                     "basis": "convention", "confidence": "low", "evidence": "e"}]})
    with pytest.raises(ProfileError, match="config_package"):
        load_profile("v", tmp_path)
