<!-- SPDX-License-Identifier: CC-BY-4.0 -->
<!-- Copyright Contributors to the ODPi Egeria project. -->

# Layout recognition (`pyegeria.layout`)

`pyegeria.layout` looks at a list of file names and sizes and says what the folders of the tree are: which are
components, which hold source, tests, documentation or configuration, and which are generated, vendored, copies or
runtime output. It judges the tree against a **layout profile**, can check whether the tree conforms to the profile,
and can compare two surveys of the same tree (drift).

It works on names and sizes only. No file is opened, except for a short, closed list of manifest files when a profile
asks for them (`package.json`, `pyproject.toml`, `mkdocs.yml` and the like; see `manifests.py`). Nothing here calls
Egeria. Checking a tree against an Egeria layout template, the way Egeria's folder survey does, is
`pyegeria.layout.check_layout`.

**The profile format is provisional.** A profile says which version of the format it uses with `schema_version`
(version 1 today; a profile without it is read as version 1). pyegeria may change the format in a minor release, and
says so in the release notes when it does.

## Load a profile

```python
from pyegeria.layout import available_profiles, load_profile, shipped_profiles

for entry in shipped_profiles():                 # the profiles that ship with pyegeria
    print(entry.profile_id, entry.profile.version)

profile = load_profile("bids-dataset")           # a shipped profile, by id
```

Fourteen profiles ship with pyegeria, in `pyegeria/layout/profiles/`: `generic-relevance`, `code-repo`,
`code-repo-conventions`, `docs-site`, `workspace-repo`, `workspace-runtime-data`, `worktree-copies`,
`egeria-workspace`, `bids-dataset`, `fea-sweep`, `cae-sweep`, `lakehouse-partitions`,
`sim-output-containers` and `ectd-submission`.

What each profile is, whether Egeria can validate it through a published layout template (and what the template
cannot carry), which notebook covers it, and Egeria's own compound asset rules are listed in
[Layout standards and formats](layout-standards-and-formats.md). That page is generated: a pull request that adds or
changes a shipped profile updates `pyegeria/layout/coverage.yaml` and runs `python -m pyegeria.layout.standards_page`,
and a test fails if it does not. A profile may carry a one-line `description:` for that page.

## Your own profiles

Keep your own profiles in a folder of your own, one `<id>.yaml` per profile, and pass the folder:

```python
entries = available_profiles(extra_dirs=["~/my-layout-profiles"])
for e in entries:
    print(e.source, e.profile_id, "ok" if e.ok else e.error)

mine = load_profile("my-conventions", search_dirs=["~/my-layout-profiles"])
```

- `available_profiles(extra_dirs=())` lists the shipped profiles, then each folder's. Every file gives an entry
  (`ProfileEntry`: `profile_id`, `source` "shipped" or "user", `path`, `profile`, `error`). **A file that does not load is
  listed with its reason, never skipped.** A missing or unreadable folder raises `ProfileError` naming it.
- `load_profile(name_or_path, profiles_dir=None, *, search_dirs=())` looks an id up in the shipped profiles and in every
  search folder, and so does every profile it `extends`. **An id that more than one file defines is refused, naming the
  files**: a profile of your own needs an id of its own. Passing `profiles_dir` instead keeps the older rule: that folder
  first, then the shipped profiles.
- A profile of your own usually `extends` a shipped one and changes only what it must. It may **set a setting**, override
  a named list (`add`, `remove` or `replace`), `disable` an inherited rule or replace one by its id, and add rules of its
  own. **It can narrow what is read, never widen it**: it cannot add a manifest reader or field, or loosen a size cap.
  The loader refuses a profile that tries.
- A survey run with a profile of your own records it (`classes.json`, `configuration`: `overlays`,
  `default_configuration: false` and `config_sha256`), and its report says it used a non-default configuration.

A small example:

```yaml
schema_version: 1
profile_id: my-conventions
version: 0.1.0
status: proposed
applies_to: code-repo
extends: [code-repo-conventions]
roles: [component]
relevance: {primary: [component], supporting: [], hidden: []}
settings:
  scripts-are-tooling: false
  docs-min-files: 1
rules: []
```

## Recognize a tree

```python
from pathlib import Path
from pyegeria.layout import paths
from pyegeria.layout.recognize import Recognizer

listing = Path("paths.tsv")
listing.write_text("".join(f"{p}\t{s}\n" for p, s in paths.list_paths("/path/to/tree")))
classes = Recognizer(load_profile("code-repo-conventions")).run(listing, Path("out"))
```

The input is one path per line, optionally `path<TAB>size`. `paths.list_paths(root)` walks a folder without following
symbolic links; `paths.list_commit(repo, commit)` lists one git commit (it needs `git`). The outputs in the out folder
are byte-identical for the same input and profile: `components.txt`, `components-all.txt`, `findings.jsonl`,
`classes.json` and `report.md`.

Rules are tried in order and the first match wins. Each finding has a `finding_id` that depends only on the profile id
and major version, the rule id and the path, so the same folder keeps its id from one survey to the next.

## Conformance

A profile can also say what a conforming tree looks like. Every item carries `id`, `basis`, `confidence` and
`evidence`.

- **`path_grammar`**: `{id, pattern, tokens}`. `pattern` is a relative folder path with named tokens,
  `sub-{sub}/ses-{ses}/{datatype}`; each token is `{regex: R}` or `{values: [...]}`.
- **`name_grammar`**: file names `<key>-<label>[_<key>-<label>...]_<suffix><extension>`. `entities` is the ordered list
  of keys; an entity may be tied to a folder token, and `required_for` lists the suffixes that need it. `suffixes` may
  depend on a folder token (`by_token`), and `extensions` may differ by suffix (`by_suffix`).
- **`required`**: a path that must exist, or `{of: <path_grammar id>, for_each: [tokens]}`: for each value of the
  `for_each` tokens seen in the tree, every combination of the other tokens must exist. `{of, path}` asks every folder
  of the pattern for that path; `when_present: <path>` asks it only where that file or folder is there, and
  `when_absent: <glob>` (or a list of globs) only where no entry of the folder matches, which tells variants apart.
- **`allowed_only`**: a closed set below the folders `under` names: the sub-folders and files it allows, and
  `not_checked` globs of names that are counted but never judged. A `files` entry is an exact name or a glob of one
  entry (`*.step`); a name that matches only ignoring case is `misnamed`.

A folder is given a pattern only when `dirs` names it for the folder above. A pattern describes the whole path, so it must
be one level deeper than the `under` pattern whose `dirs` names it. A rule about a pattern that fails either test can't be
checked, and the result lists it under `uncheckable_rules` (`rule_id`, `kind` and `patterns`).

A profile that `extends` another can have rules about the other's folder patterns, and pyegeria checks them. Egeria can't, so
`profile_to_specification` refuses to translate such a profile. To publish it, write one profile that has both sets of rules.

A conformance finding has a `kind` (`structure`, `naming` or `content-type`) and a `status`: `missing` or `unexpected`
for structure, `misnamed` for naming (with a short `reason`), and `missing-field`, `invalid-value` or `unreadable` for
content.

```python
from pyegeria.layout import drift, findings

summary = findings.write(Path("out"))                     # out/conformance.json and a section of out/report.md
print(findings.headline(summary))                         # "97% conformant; 12 findings"
change = drift.write(Path("old-out"), Path("out"))        # out/drift.json: new, resolved and unchanged findings
print(drift.headline(change))
```

`drift` first compares the two surveys' configurations (`drift.config_change`): when they differ, the result is a
configuration change, not finding drift.

`pyegeria.layout.suggest.suggest` ranks the shipped profiles for a path list by named signals (manifests found, how
much of the tree a profile's grammar explains, and what the profile applies to). With `search_dirs=[...]` it also ranks
the profiles in those folders beside the shipped ones, including one that extends a shipped profile. Each row then says
its `source` ("shipped" or "user"), and a file that does not load is listed under `not_loaded` with its reason. The
shipped profiles' scores do not change when a folder is added.

## From the command line

No console scripts are installed. The modules can be run with `python -m`:

```
python -m pyegeria.layout.recognize PATHLIST --out OUTDIR --profile code-repo-conventions
python -m pyegeria.layout.findings OUTDIR
python -m pyegeria.layout.drift OLD_OUTDIR NEW_OUTDIR
python -m pyegeria.layout.suggest PATHLIST --search-dir MY_PROFILES
python -m pyegeria.layout.paths ROOT OUT.tsv
```

## Sources

The `bids-dataset` profile restates facts from the BIDS specification v1.11.2 (CC-BY-4.0). That attribution, and the
tools other profiles name, are in `pyegeria/layout/SOURCES.md`.
