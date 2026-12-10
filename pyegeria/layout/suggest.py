# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Suggest the layout profile(s) that fit a tree, from its path list ONLY (F1 step 3). Names only: no file of the tree is ever opened.

    python -m pyegeria.layout.suggest PATHLIST [--profiles-dir profiles | --search-dir DIR ...] [--top 3] [--json OUT]

Reads the path list (the recognizer's format: `path[TAB]size`) and the shipped profiles (through the loader and their compiled grammar items; the
recognizer itself is never run), and ranks every profile by a transparent weighted sum of named signals (WEIGHTS, below). The output is
deterministic: the same input gives byte-identical JSON.

Signals (each in [0, 1]; a signal a profile cannot have is None and is left out of its weighted mean, never counted as 0):

  manifest    S1  The profile's manifest ITEMS found in the tree, by basename. An item is one rule's has_file/has_entry set (alternatives such as
                  docusaurus.config.{js,ts,mjs,cjs} are ONE item, found if any is present), one manifest reader (the exact file names
                  manifests.ALLOWED_FILES maps it to) or one literal required path. Each item weighs 1 / (the number of shipped profiles listing any of
                  its names), so a name only one profile uses (_campaign_manifest.json, sweep.yaml, mkdocs.yml) counts more than package.json.
                  manifest = found-item weights / all item weights. An item from a rule with a path_glob is found only in a folder that glob
                  matches (worktree-copies' .git FILE only inside a top-level wt-*/ws-* folder, never at the tree's own root); an item any
                  source lists without a glob is found anywhere.
  grammar     S2  Only for profiles with path_grammar: (share of the tree's directories, down to the deepest pattern's depth, that match a pattern
                  exactly + share of required items satisfied) / 2, or the first share alone when the profile has no evaluable required item.
                  The tree's root is the list's root (choosing another scan root is RE's step).
  applies_to  S3  'any' 0.5. 'code-repo' 1 when a build manifest of code-repo's set is at depth <= 1, or a folder holding one directly holds
                  >= 3 source files. 'docs-site' 1 when a site config (mkdocs.yml/.yaml, docusaurus.config.*) is present, 0.5 when a docs/ folder
                  directly holds >= 10 .md files. 'workspace-of-repos' 1 when compose files sit in >= 2 folders or there are >= 5 notebooks, AND
                  fewer than half of the first-level folders hold a build manifest at their top (amendment A1); else 0.
  generic         generic-relevance scores a fixed EPSILON: it is the fallback, never top-1 while a specific profile scores above it.

Ranking: score = sum(weight * signal) / sum(weight) over the signals the profile has, rounded to 4 places. A profile is ranked above a profile it
extends when it scores at least as much (the extender adds to the inherited claims). Ties break by profile id.
  V1  A building block (a profile named in another shipped profile's `extends` that has no manifest item and no path_grammar of its own) is not
      ranked: it is listed under `building_blocks`, for information.
  V2  A profile with neither a manifest nor a grammar signal above 0 scores at most EPSILON, whatever its applies_to cue.

Composition (code-repo-conventions + docs-site), V3: suggested when the code cue holds and a docs-site config is present ANYWHERE in the tree, at
the root or below. A site config without the code cue gives docs-site alone (no composition). It is placed first unless workspace-repo, which
already composes both, scores at least the higher of the two parts (clarification C2). Accepted false-positive mode: a code repository whose only
site config is a test fixture is composed.
  F-c (D-LS-5)  the composition is emitted as `suggested_composition`; `composition` is an identical alias, DEPRECATED, kept for one
      version. The order of `top` is v0.2's (the composition first, then the profiles by score), except that SC-W puts workspace-repo first.

Workspace structure W (D-LS-5), names only, from workspace-repo's own structural_rules; reported in workspace-repo's signals as `structure`,
NEVER part of any score. Each first-level, non-hidden folder takes the first class that fits:
  P  a build manifest (BUILD_MANIFESTS) directly at its top      C  >= W_CODE_SHARE of its files are source files (SOURCE_EXTS)
  D  a compose file (S-compose-deployment name_regex, by NAME only) at depth <= W_COMPOSE_DEPTH inside it
  N  >= S-notebooks min .ipynb files      M  >= min files, >= share of them S-mostly-docs extensions
  S  >= min files, >= share of them S-mostly-data extensions, and no source file
With each class's share of the non-hidden files inside first-level folders: W = 0 when share(D, N) = 0, else max(0, share(D, N, M, S) - share(P, C)).
  SC-W  When W >= TAU_W, workspace-repo is ranked first, above any composition. No A1 conjunct.
  Known limits (D-LS-5): a deployment folder with >= 25% vendored source reads as C; W counts FILES, so a folder of very many generated files
  (notebook output images, say) dominates it.

Profiles of one's own (search_dirs): ranked beside the shipped ones, each loaded through the loader's search (so `extends` of a shipped
profile resolves), each row with its `source`. The manifest weights and the building blocks are the SHIPPED profiles' own, so a folder of one's
own never moves a shipped profile's score; a file that does not load is listed under `not_loaded` with its reason.

Cost: one streaming pass. Above MAX_FULL paths the grammar share is computed on a deterministic stride sample of the directories (said in the
output); manifests and cues always use every path.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import sys
from collections.abc import Iterable
from pathlib import Path

from . import manifests as mf
from .grammar import absent_glob_matches
from .profiles import ProfileError, available_profiles, load_profile

DEFAULT_PROFILES = Path(__file__).resolve().parent / "profiles"
WEIGHTS = {"manifest": 0.45, "grammar": 0.40, "applies_to": 0.15}
EPSILON = 0.05
MAX_FULL = 500_000
GENERIC = "generic-relevance"
COMPOSITION = ("code-repo-conventions", "docs-site")
COMPOSER = "workspace-repo"
SITE_CONFIGS = ("mkdocs.yml", "mkdocs.yaml", "docusaurus.config.js", "docusaurus.config.ts", "docusaurus.config.mjs", "docusaurus.config.cjs")
COMPOSE_GLOBS = ("docker-compose*.yml", "docker-compose*.yaml", "compose*.yml", "compose*.yaml")
SOURCE_EXTS = (".py", ".java", ".kt", ".scala", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".c", ".cc", ".cpp", ".h", ".rb", ".php", ".cs", ".swift")
# D-LS-5: the workspace-structure signal W and its precedence (SC-W)
TAU_W = 0.20
W_CODE_SHARE = 0.25
W_COMPOSE_DEPTH = 2
BUILD_MANIFESTS = frozenset({"pyproject.toml", "setup.py", "package.json", "pom.xml", "build.gradle", "build.gradle.kts", "Cargo.toml", "go.mod"})
HIDDEN_SEGMENTS = ("node_modules",)            # and every segment that starts with "."


# ---- the tree, in one pass --------------------------------------------------------------------------------------------------------------------
class Tree:
    """What the signals need from a path list: basenames and where they sit, the directories, each directory's direct children (names only)."""

    def __init__(self, paths):
        self.n = 0
        self.names: dict = {}             # basename -> sorted set of the directories holding it ('' = root)
        self.dirs: set = {""}
        self.files_in: dict = {}          # directory -> list of basenames directly in it
        self.children: dict = {}          # directory -> set of direct entry names (files and folders)
        for p in paths:
            self.n += 1
            d, _, name = p.rpartition("/")
            self.names.setdefault(name, set()).add(d)
            self.files_in.setdefault(d, []).append(name)
            parts = p.split("/")
            for i in range(len(parts)):
                parent = "/".join(parts[:i])
                self.children.setdefault(parent, set()).add(parts[i])
                if i < len(parts) - 1:
                    self.dirs.add("/".join(parts[: i + 1]))

    @staticmethod
    def depth(d: str) -> int:
        return 0 if d == "" else d.count("/") + 1


def read_paths(pathlist: Path):
    with open(pathlist, encoding="utf-8") as fh:
        for line in fh:
            p = line.rstrip("\n").split("\t", 1)[0]
            if p:
                yield p


# ---- what each profile exposes ----------------------------------------------------------------------------------------------------------------
def manifest_items(profile) -> list:
    """The profile's manifest items: frozensets of file names (S1)."""
    items = []
    for r in profile.rules:
        for s in (r.has_files, r.has_entries):
            if s:
                items.append(frozenset(s))
    if profile.manifest_reading is not None:
        for reader in profile.manifest_reading.readers:
            names = frozenset(n for n, rs in mf.ALLOWED_FILES.items() if reader in rs)
            if names:
                items.append(names)
    for rq in profile.required:
        lit = rq.file if rq.file is not None else rq.path
        if lit and "{" not in lit:
            items.append(frozenset({lit.rsplit("/", 1)[-1]}))
    return sorted(set(items), key=lambda s: sorted(s))


def manifest_item_where(profile) -> dict:
    """{item: the compiled path globs of the folder the item's names must sit in, or None for anywhere}. An item from a rule
    with a `path_glob` counts only where that rule can match (a `.git` FILE counts for worktree-copies only inside a
    top-level wt-* or ws-* folder, never at the tree's own root); an item that any source lists without a glob counts
    anywhere, as before."""
    where: dict = {}
    for r in profile.rules:
        for s in (r.has_files, r.has_entries):
            if not s:
                continue
            it = frozenset(s)
            globs = tuple(r.globs) or None
            if it in where and (where[it] is None or globs is None):
                where[it] = None
            elif it in where:
                where[it] = where[it] + globs
            else:
                where[it] = globs
    for it in manifest_items(profile):
        where.setdefault(it, None)            # readers and required literals: anywhere
    for rq in profile.required:
        lit = rq.file if rq.file is not None else rq.path
        if lit and "{" not in lit:
            where[frozenset({lit.rsplit("/", 1)[-1]})] = None
    if profile.manifest_reading is not None:
        for reader in profile.manifest_reading.readers:
            names = frozenset(n for n, rs in mf.ALLOWED_FILES.items() if reader in rs)
            if names:
                where[names] = None
    return where


def chain_ids(profile) -> set:
    return {pid for pid, _ in profile.composed_of} - {profile.profile_id}


def building_blocks(loaded: dict, items: dict) -> list:
    """V1: profiles named in another shipped profile's `extends` with no manifest item and no path_grammar of their own (beyond their parents')."""
    named = {e for p in loaded.values() for e in p.extends}
    out = []
    for pid, p in loaded.items():
        if pid not in named:
            continue
        inherited, grammar = set(), set()
        for e in p.extends:
            if e in loaded:
                inherited |= set(items[e])
                grammar |= {g.id for g in loaded[e].path_grammar}
        if not [it for it in items[pid] if it not in inherited] and not [g for g in p.path_grammar if g.id not in grammar]:
            out.append(pid)
    return sorted(out)


# ---- signals ----------------------------------------------------------------------------------------------------------------------------------
def _present(tree, n: str, globs) -> bool:
    """Is the name `n` in the tree, in a folder the globs allow (anywhere when `globs` is None)?"""
    dirs = tree.names.get(n)
    if not dirs:
        return False
    return globs is None or any(g.match(d) for d in dirs for g in globs)


def s_manifest(items, tree, weight_of, where=None):
    """S1. `where` ({item: globs or None}, manifest_item_where): an item counts only in a folder its rule can match."""
    if not items:
        return None, []
    where = where or {}
    total = sum(weight_of[it] for it in items)
    hits = {it: sorted(n for n in it if _present(tree, n, where.get(it))) for it in items}
    found = [it for it in items if hits[it]]
    return round(sum(weight_of[it] for it in found) / total, 4), sorted({n for it in found for n in hits[it]})      # V4: a set


def s_grammar(profile, tree, sample_stride):
    if not profile.path_grammar:
        return None, {}
    maxdepth = max(len(pg.segs) for pg in profile.path_grammar)
    dirs = sorted(d for d in tree.dirs if d and Tree.depth(d) <= maxdepth)
    if sample_stride > 1:
        dirs = dirs[::sample_stride]
    typed: dict = {}
    for d in dirs:
        for pg in profile.path_grammar:
            if pg.match(d) is not None:
                typed.setdefault(pg.id, []).append(d)
    matched = len({d for v in typed.values() for d in v})
    gd = matched / len(dirs) if dirs else 0.0
    shares = []
    for rq in profile.required:
        if rq.file is not None and rq.of is not None:
            folders = typed.get(rq.of, [])
            if not folders:
                continue
            ok = checked = 0
            for d in folders:
                kids = tree.children.get(d, set())
                if rq.when_present is not None and not _has(tree, f"{d}/{rq.when_present}"):
                    continue                              # not required here (as the recognizer: skipped, not counted)
                if getattr(rq, "when_absent", None) is not None and any(absent_glob_matches(rq.when_absent, k) for k in kids):
                    continue
                checked += 1
                ok += 1 if _has(tree, f"{d}/{rq.file}") else 0
            if checked:
                shares.append(ok / checked)
        elif rq.path is not None and not rq.for_each and "{" not in rq.path:
            shares.append(1.0 if _has(tree, rq.path) else 0.0)
    gr = sum(shares) / len(shares) if shares else None
    g = gd if gr is None else (gd + gr) / 2
    return round(g, 4), {"dirs_checked": len(dirs), "dirs_matched": matched, "required_share": None if gr is None else round(gr, 4)}


def _has(tree, path: str) -> bool:
    """Is `path` (a file or a folder) in the tree? Names only."""
    d, _, name = path.rpartition("/")
    return name in tree.children.get(d, set())


def code_manifest_names(code_profile) -> set:
    return {n for it in manifest_items(code_profile) for n in it}


def s_applies(profile, tree, code_names) -> tuple:
    a = profile.applies_to
    if a == "any":
        return 0.5, "applies to any tree"
    if a == "code-repo":
        shallow = sorted(n for n in code_names if any(Tree.depth(d) <= 1 for d in tree.names.get(n, ())))
        if shallow:
            return 1.0, f"build manifest near the root: {', '.join(shallow[:3])}"
        for n in sorted(code_names):
            for d in sorted(tree.names.get(n, ())):
                if sum(1 for f in tree.files_in.get(d, ()) if f.endswith(SOURCE_EXTS)) >= 3:
                    return 1.0, f"{n} beside source files in {d or '.'}"
        return 0.0, "no build manifest near the root"
    if a == "docs-site":
        site = sorted(n for n in SITE_CONFIGS if n in tree.names)
        if site:
            return 1.0, f"site config present: {', '.join(site)}"
        if any(sum(1 for f in tree.files_in.get(d, ()) if f.endswith(".md")) >= 10 for d in tree.dirs if d.rpartition("/")[2] == "docs"):
            return 0.5, "a docs/ folder with many Markdown pages"
        return 0.0, "no site config, no docs/ folder of pages"
    if a == "workspace-of-repos":
        compose_dirs = {d for n, ds in tree.names.items() if any(fnmatch.fnmatchcase(n, g) for g in COMPOSE_GLOBS) for d in ds}
        notebooks = sum(len(ds) for n, ds in tree.names.items() if n.endswith(".ipynb"))
        first = sorted(k for k in tree.children.get("", set()) if k in tree.dirs)
        built = sum(1 for k in first if tree.children.get(k, set()) & code_names)
        parts = len(compose_dirs) >= 2 or notebooks >= 5
        mostly_packages = bool(first) and built * 2 >= len(first)
        if parts and not mostly_packages:
            return 1.0, f"workspace parts: {len(compose_dirs)} compose folders, {notebooks} notebooks; {built} of {len(first)} first-level folders are packages"
        return 0.0, f"not a workspace: {len(compose_dirs)} compose folders, {notebooks} notebooks; {built} of {len(first)} first-level folders are packages"
    return 0.5, f"applies to {a}"


def _structure_rules(profile) -> dict | None:
    """The thresholds W reads from the profile's own structural_rules, by op (None when the profile has none of them)."""
    import re  # local: the module's import block is left as step 0 has it
    ops = {}
    for r in getattr(profile, "structural", ()):
        ops.setdefault(r["op"], []).append(r)
    compose = ops.get("compose-deployment", [])
    notebooks = ops.get("notebook-folder", [])
    folders = ops.get("mostly-extension-folder", [])
    docs = [r for r in folders if not r.get("no_code")]
    data = [r for r in folders if r.get("no_code")]
    if not (compose and notebooks and docs and data):
        return None
    return {"compose": [re.compile(x) for x in compose[0].get("name_regex", [])], "notebooks_min": notebooks[0]["min"],
            "docs": (docs[0]["min"], docs[0]["share"], tuple(docs[0]["extensions"])),
            "data": (data[0]["min"], data[0]["share"], tuple(data[0]["extensions"]))}


def _hidden(path: str) -> bool:
    return any(s.startswith(".") or s in HIDDEN_SEGMENTS for s in path.split("/"))


def s_structure(rules: dict, tree) -> tuple:
    """W (D-LS-5): the share of the files inside first-level folders that sit in workspace parts, less the share in package and code folders."""
    by_top: dict = {}
    for name, ds in tree.names.items():
        for d in ds:
            if d == "":
                continue
            p = f"{d}/{name}"
            if _hidden(p):
                continue
            top, _, rest = p.partition("/")
            by_top.setdefault(top, []).append((rest, name))
    n = sum(len(v) for v in by_top.values())
    share = dict.fromkeys("PCDNMS", 0)
    folders = dict.fromkeys("PCDNMS", 0)
    for top, files in sorted(by_top.items()):
        names = [nm for _, nm in files]
        k = len(names)
        src = sum(1 for nm in names if nm.endswith(SOURCE_EXTS))
        if any("/" not in rest and nm in BUILD_MANIFESTS for rest, nm in files):
            c = "P"
        elif src >= W_CODE_SHARE * k:
            c = "C"
        elif any(rest.count("/") <= W_COMPOSE_DEPTH and any(rx.match(nm) for rx in rules["compose"]) for rest, nm in files):
            c = "D"
        elif sum(1 for nm in names if nm.endswith(".ipynb")) >= rules["notebooks_min"]:
            c = "N"
        elif k >= rules["docs"][0] and sum(1 for nm in names if nm.endswith(rules["docs"][2])) >= rules["docs"][1] * k:
            c = "M"
        elif k >= rules["data"][0] and src == 0 and sum(1 for nm in names if nm.endswith(rules["data"][2])) >= rules["data"][1] * k:
            c = "S"
        else:
            continue
        share[c] += k
        folders[c] += 1
    sh = {c: (v / n if n else 0.0) for c, v in share.items()}
    if sh["D"] + sh["N"] == 0:
        w = 0.0
    else:
        w = max(0.0, sh["D"] + sh["N"] + sh["M"] + sh["S"] - sh["P"] - sh["C"])
    detail = {"files": n, "first_level_folders": len(by_top), "folders": folders, "shares": {c: round(v, 4) for c, v in sh.items()}, "tau": TAU_W}
    return round(w, 4), detail


# ---- ranking ----------------------------------------------------------------------------------------------------------------------------------
def _from_search_dirs(search_dirs: tuple, profiles: list | None) -> tuple[list, dict, set, dict, list]:
    """(ids, loaded, shipped ids, source per id, not loaded) from the shipped profiles and `search_dirs` (available_profiles: one file per id).
    A file that does not load is reported under `not_loaded` with its reason, never dropped silently."""
    entries = available_profiles(search_dirs)
    wanted = set(profiles) if profiles else None
    loaded, source, not_loaded = {}, {}, []
    for e in entries:
        if wanted is not None and e.profile_id not in wanted:
            continue
        if e.ok:
            loaded[e.profile_id] = e.profile
            source[e.profile_id] = e.source
        else:
            not_loaded.append({"profile_id": e.profile_id, "source": e.source, "path": str(e.path), "error": e.error})
    ids = sorted(loaded)
    if wanted is not None:
        missing = sorted(wanted - set(loaded) - {x["profile_id"] for x in not_loaded})
        if missing:
            raise ProfileError(f"no such profile: {', '.join(missing)}")
    return ids, loaded, {pid for pid, s in source.items() if s == "shipped"}, source, not_loaded


def suggest(pathlist: Path, profiles_dir: Path | None = None, top: int = 3, profiles: list | None = None, *,
            search_dirs: Iterable[str | os.PathLike] = ()) -> dict:
    """Rank the profiles for the tree in `pathlist` (the module's docstring says how).

    * `profiles_dir` (default: the shipped profiles): every `<id>.yaml` there, each loaded from that folder. The original behaviour.
    * `search_dirs` (keyword only): the shipped profiles AND every profile in these folders (available_profiles: one file per id), each loaded
      with load_profile(search_dirs=...), so a profile of one's own that extends a shipped one is ranked beside it. Each row then says its
      `source` ("shipped" or "user"), and a file that does not load is listed under `not_loaded` with its reason. The manifest weights and the
      building blocks stay the SHIPPED profiles' own, so adding a folder never moves a shipped profile's score.
    """
    search_dirs = tuple(search_dirs)
    if search_dirs and profiles_dir is not None and Path(profiles_dir).resolve() != DEFAULT_PROFILES:
        raise ProfileError("give profiles_dir or search_dirs, not both")
    tree = Tree(read_paths(Path(pathlist)))
    if search_dirs:
        ids, loaded, basis, source, not_loaded = _from_search_dirs(search_dirs, profiles)
    else:
        pdir = Path(profiles_dir) if profiles_dir is not None else DEFAULT_PROFILES
        ids = profiles or sorted(p.stem for p in pdir.glob("*.yaml"))
        loaded = {pid: load_profile(pid, pdir) for pid in ids}
        basis, source, not_loaded = set(loaded), None, None
    items = {pid: manifest_items(p) for pid, p in loaded.items()}
    listing: dict = {}
    for pid, its in items.items():
        if pid not in basis:
            continue                                  # a profile of one's own never changes how much a shipped name weighs
        for it in its:
            for n in it:
                listing.setdefault(n, set()).add(pid)
    weight_of = {it: 1.0 / max(1, len({pid for n in it for pid in listing.get(n, ())})) for its in items.values() for it in its}
    code_names = code_manifest_names(loaded["code-repo"]) if "code-repo" in loaded else set()
    dir_count = len(tree.dirs)
    stride = 1 if tree.n <= MAX_FULL else max(1, -(-dir_count // (MAX_FULL // 10)))

    blocks = [b for b in building_blocks({k: v for k, v in loaded.items() if k in basis}, {k: v for k, v in items.items() if k in basis})
              if b != GENERIC]
    rows = []
    for pid in ids:
        p = loaded[pid]
        if pid in blocks:
            continue
        if pid == GENERIC:
            rows.append({"profile_id": pid, "version": p.version, "score": EPSILON, "signals": {"generic": True},
                         "reasons": ["the generic fallback: hides build output, vendored and runtime files in any tree"]})
            continue
        m, found = s_manifest(items[pid], tree, weight_of, manifest_item_where(p))
        g, gdet = s_grammar(p, tree, stride)
        a, areason = s_applies(p, tree, code_names)
        sig = {"manifest": m, "grammar": g, "applies_to": a}
        num = sum(WEIGHTS[k] * v for k, v in sig.items() if v is not None)
        den = sum(WEIGHTS[k] for k, v in sig.items() if v is not None)
        score = round(num / den, 4) if den else 0.0
        reasons = []
        if not m and not g and score > EPSILON:
            score = EPSILON                                                   # V2
            reasons.append(f"no manifest or grammar evidence: capped at {EPSILON}")
        if found:
            reasons.append(f"manifest names present: {', '.join(found[:6])}")
        elif m is not None:
            reasons.append("none of its manifest names is present")
        if g is not None:
            reasons.append(f"grammar fit {g:.2f}: {gdet['dirs_matched']} of {gdet['dirs_checked']} directories match"
                           + ("" if gdet["required_share"] is None else f"; required items {gdet['required_share']:.2f}"))
        reasons.append(areason)
        extra = {}
        if pid == COMPOSER:
            wrules = _structure_rules(p)
            if wrules is not None:                                            # D-LS-5: reported, never scored
                w, wdet = s_structure(wrules, tree)
                extra = {"structure": w, "structure_detail": wdet}
                reasons.append(f"workspace structure W {w:.2f} (precedence at {TAU_W}): "
                               + ", ".join(f"{c} {wdet['shares'][c]:.2f}" for c in "DNMSPC"))
        rows.append({"profile_id": pid, "version": p.version, "score": score,
                     "signals": {**sig, "manifests_found": found, **({"grammar_detail": gdet} if gdet else {}), **extra}, "reasons": reasons})

    # order: score desc, id asc; then an extender moves above a parent it ties or beats; generic last unless nothing beats it
    rows.sort(key=lambda r: (-r["score"], r["profile_id"]))
    chains = {pid: chain_ids(loaded[pid]) for pid in ids}
    changed = True
    while changed:
        changed = False
        for i in range(len(rows) - 1):
            a, b = rows[i], rows[i + 1]
            if a["profile_id"] in chains[b["profile_id"]] and b["score"] >= a["score"]:
                rows[i], rows[i + 1] = b, a
                changed = True

    composition = None
    code, docs = COMPOSITION
    byid = {r["profile_id"]: r for r in rows}
    if code in byid and docs in byid:
        site_dirs = sorted(d for n in SITE_CONFIGS for d in tree.names.get(n, ()))
        if byid[code]["signals"]["applies_to"] == 1.0 and site_dirs:          # V3: anywhere, the root included
            hi = max(byid[code]["score"], byid[docs]["score"])
            composer = byid.get(COMPOSER)
            if composer is None or composer["score"] < hi:
                composition = {"profile": f"{code},{docs}", "score": hi,
                               "reasons": [f"a code repository (code cue) with a documentation site: {', '.join(d or '.' for d in site_dirs[:3])}"]}
    ranked = ([composition["profile"]] if composition else []) + [r["profile_id"] for r in rows]          # v0.2's order (D-LS-5)
    ws = byid.get(COMPOSER)
    if ws is not None and ws["signals"].get("structure", 0.0) >= TAU_W:      # SC-W: workspace-repo first, above any composition
        ranked.remove(COMPOSER)
        ranked.insert(0, COMPOSER)
    if source is not None:
        for r in rows:
            r["source"] = source[r["profile_id"]]
    extra_keys = {} if source is None else {"not_loaded": not_loaded, "search_dirs": [str(d) for d in search_dirs]}
    return {
        **extra_keys,
        "tree": {"paths": tree.n, "directories": dir_count, "sampled": False if stride == 1 else {"stride": stride, "applies_to": "grammar share"}},
        "weights": WEIGHTS, "epsilon": EPSILON,
        "top": ranked[:top],
        "suggested_composition": composition,
        "composition": composition,                                           # DEPRECATED alias of suggested_composition (one version)
        "building_blocks": [{"profile_id": b, "reason": "named in another profile's extends, with no manifest item or path_grammar of its own (V1)"}
                            for b in blocks],
        "suggestions": rows,
    }


def dumps(result: dict) -> str:
    return json.dumps(result, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pathlist", type=Path)
    ap.add_argument("--profiles-dir", type=Path, default=None)
    ap.add_argument("--search-dir", type=Path, action="append", default=[], metavar="DIR",
                    help="also rank the profiles in DIR beside the shipped ones (repeatable; not with --profiles-dir)")
    ap.add_argument("--top", type=int, default=3)
    ap.add_argument("--json", type=Path, metavar="OUT")
    a = ap.parse_args(argv)
    res = suggest(a.pathlist, a.profiles_dir, a.top, search_dirs=a.search_dir)
    if a.json:
        a.json.write_text(dumps(res), encoding="utf-8")
    byid = {r["profile_id"]: r for r in res["suggestions"]}
    for pid in res["top"]:
        r = byid.get(pid)
        if r is None:
            print(f"{res['composition']['score']:.4f}  {pid}  (composition)  {'; '.join(res['composition']['reasons'])}")
        else:
            print(f"{r['score']:.4f}  {pid}  {'; '.join(r['reasons'])}")
    for x in res.get("not_loaded") or []:
        print(f"not ranked: {x['profile_id']} ({x['source']}, {x['path']}): {x['error']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
