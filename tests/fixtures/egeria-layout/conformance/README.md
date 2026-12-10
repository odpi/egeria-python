# Layout check cases

Folder trees, each with a layout and the findings the layout check must give for them. They are shared with Egeria
Trellis, where they hold its Python check and Egeria's folder survey to the same answers.

Each case is a directory:

- `tree.paths.tsv`: one relative path per line. A trailing `/` marks a directory; a second tab-separated field
  `symlink` marks a symbolic link.
- `layout.template.txt`: the layout in Egeria's template grammar.
- `expected.json`: `violations` (each `violationType`, `relativePath`, which is Egeria's `offendingPath`, and
  `expectedPattern`), `checkedCount` and `conformanceScore`.

Where the expected answers come from:

| Cases | Source |
|---|---|
| `cae-sweep-clean`, `cae-sweep-faulty` | a real Egeria folder survey (6.4-SNAPSHOT, 2026-12-07) |
| `cae-sweep-faulty-gap1` | written for the case; **pending gap 1** (no template yet), skipped by name |
| all the others | read from Egeria's `DirectoryLayout.validate`; not yet run on a platform |

| Case | What it shows |
|---|---|
| `below-unexpected-directory` | an unexpected directory is one finding; nothing below it is checked |
| `cae-sweep-clean` | a clean simulation campaign |
| `cae-sweep-faulty` | a copied folder, a misnamed folder and a stray file |
| `directory-without-children` | a directory segment with no children is checked by name only |
| `dot-entries` | names starting with a dot are neither checked nor counted |
| `empty-directory` | an empty directory is looked into, so its required child is missing |
| `fixed-over-variable` | a fixed-name segment wins over a variable one |
| `hidden-role-unexpected` | every unexpected entry is reported, whatever kind of file it is |
| `missing-required` | required segments missing at the root and inside a directory |
| `symbolic-links` | a link is checked by name and never descended |
| `too-many` | a second match of a segment that is not `[multiple]` |
