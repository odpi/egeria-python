# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""One list of layouts: those in files (shipped with pyegeria, or in directories you name) and those published in Egeria.

Nothing here reads Egeria. The caller reads the published layouts as the signed-in person and passes them in, so the
list never holds a published layout that person may not see. The same goes for ``extra_dirs``: pass only directories whose
layouts the person may see, and note that a file's ``error`` can name its folder and quote lines of the file.
"""
from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Optional

from pyegeria.core.egeria_layout_names import SPECIFICATION_QN_PREFIX
from pyegeria.layout.profiles import Profile, available_profiles

#: Where a layout comes from. ``published``: Egeria has it, and no file here does.
SOURCES = ("shipped", "user", "published")


@dataclass(frozen=True)
class LayoutEntry:
    """One layout, by its id. ``published`` holds the versions Egeria has, oldest first, as the caller passed them."""

    layout: str
    source: str
    description: str = ""
    version: Optional[str] = None           # the file's version; None for a layout that is only published
    status: Optional[str] = None            # the file's status: proposed, confirmed or retired
    applies_to: Optional[str] = None
    checks: Optional[bool] = None           # True: checks folders. False: only recognises them. None: not known
    extends: tuple = ()
    published: tuple = ()
    error: Optional[str] = None             # why the file doesn't load

    @property
    def version_published(self) -> bool:
        """Egeria has a layout with this id and the file's version. Matched by name only: its rules aren't compared."""
        return self.version is not None and any(p["version"] == self.version for p in self.published)


def checks_folders(profile: Profile) -> bool:
    """True when the layout, with what it extends, has a rule a folder can break; False when it only recognises folders."""
    return bool(profile.path_grammar or profile.required or profile.allowed_only or profile.content_checks)


def layout_and_version(qualified_name: str) -> Optional[tuple[str, str]]:
    """(layout id, version) from a published layout's qualifiedName; None for a name that pyegeria didn't make."""
    layout, _, version = str(qualified_name or "").removeprefix(SPECIFICATION_QN_PREFIX).rpartition("::")
    return (layout, version) if layout and str(qualified_name).startswith(SPECIFICATION_QN_PREFIX) else None


def _version_key(version: str) -> tuple:
    return tuple((0, int(x), "") if x.isdecimal() else (1, 0, x) for x in re.split(r"[.\-]", version))


def list_layouts(published: Iterable[Mapping] = (), extra_dirs: Iterable[str | os.PathLike] = ()) -> list[LayoutEntry]:
    """Every layout once: the shipped ones, then those in ``extra_dirs``, then those only Egeria has. Files are in the
    order of ``available_profiles``; the last group is by name.

    ``published``: a mapping for each DataFolderLayoutSpecification, with its ``qualifiedName`` and any other keys you want
    back (``guid``, ``displayName``, ``description``). Each comes back in its layout's ``published`` with ``version``, taken
    from its name. One whose name pyegeria didn't make is listed under its whole name, with the ``version`` you passed.

    A file that doesn't load is listed with its ``error``. When two files have the same id, each is listed, and the published
    versions are with the one that loads, else with the first. A missing extra directory raises ProfileError, as for
    ``available_profiles``."""
    by_layout: dict[str, list] = {}
    for row in published:
        name = str(row.get("qualifiedName") or "")
        if not name:
            raise ValueError("list_layouts: a published layout has no qualifiedName")
        layout, version = layout_and_version(name) or (name, str(row.get("version") or ""))
        by_layout.setdefault(layout, []).append({**row, "version": version})
    for rows in by_layout.values():
        rows.sort(key=lambda r: _version_key(r["version"]))

    files = available_profiles(extra_dirs)
    holder: dict[str, int] = {}                                          # layout id -> the file its published versions go with
    for n, f in enumerate(files):
        if f.profile_id not in holder or (f.ok and not files[holder[f.profile_id]].ok):
            holder[f.profile_id] = n
    out = []
    for n, f in enumerate(files):
        rows = tuple(by_layout.pop(f.profile_id, ())) if holder[f.profile_id] == n else ()
        p = f.profile
        if p is None:
            out.append(LayoutEntry(f.profile_id, f.source, published=rows, error=f.error))
        else:
            out.append(LayoutEntry(f.profile_id, f.source, p.description, p.version, p.status, p.applies_to, checks_folders(p),
                                   tuple(p.extends), rows))
    for layout in sorted(by_layout, key=lambda x: (x.lower(), x)):
        rows = tuple(by_layout[layout])
        ours = layout_and_version(rows[0]["qualifiedName"]) is not None  # pyegeria doesn't publish a layout that checks nothing
        out.append(LayoutEntry(layout, "published", str(rows[-1].get("description") or ""), checks=True if ours else None, published=rows))
    return out


__all__ = ["SOURCES", "LayoutEntry", "checks_folders", "layout_and_version", "list_layouts"]
