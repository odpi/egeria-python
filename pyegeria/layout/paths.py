# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Path lists for the recognizer: names and sizes ONLY, never a file's content (formerly listpaths.py and gitlist.py).

* ``list_paths(root)``: every file under a directory as ``(repo-relative path, size)``, sorted. Symlinked files and directories are neither
  followed nor listed.
* ``list_entries(root)``: the input of the Egeria-form check (``pyegeria.layout.check_layout``): every entry, dot entries included, a directory
  with a trailing ``/`` when nothing is listed below it, and a symbolic link as an entry of its own, marked ``<TAB>symlink``, never followed.
* ``list_commit(repo, commit)``: the files of ONE commit of a git repository, from ``git ls-tree -r -l`` (never a working tree), so a dirty
  tree cannot leak in. Symlinks and submodules are skipped. Needs ``git`` on PATH; without it, a clear error.

No console scripts are installed. ``python -m pyegeria.layout.paths ROOT OUT.tsv`` (or ``--entries ROOT OUT.tsv``) writes a list.
"""
import os
import shutil
import subprocess
import sys


def walk(root):
    """Yield (repo-relative path, size) for every regular file under `root`, in walk order."""
    root = os.path.abspath(root)
    for dp, dn, fn in os.walk(root, followlinks=False):
        dn[:] = sorted(d for d in dn if not os.path.islink(os.path.join(dp, d)))
        rel = os.path.relpath(dp, root)
        prefix = "" if rel == "." else rel.replace(os.sep, "/") + "/"
        for n in fn:
            p = os.path.join(dp, n)
            try:
                if os.path.islink(p):
                    continue
                size = os.stat(p).st_size
            except OSError:
                continue
            yield prefix + n, size


def list_entries(root):
    """Lines of the parity path's input, sorted. Names only: no file is opened."""
    root = os.path.abspath(root)
    out = []
    for dp, dn, fn in os.walk(root, followlinks=False):
        rel = os.path.relpath(dp, root)
        prefix = "" if rel == "." else rel.replace(os.sep, "/") + "/"
        empty = not dn and not fn
        real_dirs = []
        for d in dn:
            if os.path.islink(os.path.join(dp, d)):
                out.append(f"{prefix}{d}/\tsymlink")
            else:
                real_dirs.append(d)
        dn[:] = sorted(real_dirs)
        for n in fn:
            p = os.path.join(dp, n)
            if os.path.islink(p):
                out.append(f"{prefix}{n}{'/' if os.path.isdir(p) else ''}\tsymlink")
            else:
                out.append(prefix + n)
        if prefix and empty:
            out.append(prefix)                            # an empty directory
    return sorted(out)


def list_paths(root) -> list:
    """Every file under `root` as (repo-relative path, size), sorted."""
    return sorted(walk(root))


def list_commit(repo, commit):
    """(path, size) for every regular file of `commit` in `repo`, sorted."""
    if shutil.which("git") is None:
        raise RuntimeError("listing a commit needs git on PATH, and git was not found")
    out = subprocess.run(["git", "-C", repo, "ls-tree", "-r", "-l", "-z", "--full-tree", commit], check=True, capture_output=True).stdout
    rows = []
    for rec in out.split(b"\0"):
        if not rec:
            continue
        meta, _, path = rec.partition(b"\t")
        mode, kind, _sha, size = meta.split()
        if kind != b"blob" or mode not in (b"100644", b"100755"):
            continue
        rows.append((path.decode("utf-8", "surrogateescape"), int(size)))
    return sorted(rows)


def main(argv):
    if len(argv) == 4 and argv[1] == "--entries":
        lines = list_entries(argv[2])
        with open(argv[3], "w", encoding="utf-8", newline="\n") as out:
            out.writelines(line + "\n" for line in lines)
        print(f"{len(lines)} entries listed to {argv[3]}")
        return
    if len(argv) != 3:
        sys.exit(__doc__)
    rows = list_paths(argv[1])
    with open(argv[2], "w", encoding="utf-8", newline="\n") as out:
        out.writelines(f"{path}\t{size}\n" for path, size in rows)
    print(f"{len(rows)} files listed to {argv[2]}")


if __name__ == "__main__":
    main(sys.argv)
