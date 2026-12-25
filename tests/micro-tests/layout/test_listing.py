# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""One list of layouts from files and from Egeria (pyegeria.layout.listing)."""
from . import _paths  # noqa: F401
import pytest
import yaml

from pyegeria.layout.listing import LayoutEntry, checks_folders, list_layouts
from pyegeria.layout.profiles import SHIPPED_DIR, ProfileError, load_profile
from pyegeria.layout.specification import profile_to_specification, specification_qualified_name

from .test_profile_listing import own_profile


def published(layout, version, **more):
    return {"guid": f"{layout}-{version}", "qualifiedName": specification_qualified_name(layout, version), **more}


def entry(entries, layout) -> LayoutEntry:
    found = [e for e in entries if e.layout == layout]
    assert len(found) == 1
    return found[0]


def test_with_nothing_published_the_list_is_the_shipped_layouts():
    entries = list_layouts()
    assert [e.layout for e in entries] == [p.stem for p in sorted(SHIPPED_DIR.glob("*.yaml"))]
    assert all(e.source == "shipped" and e.description and e.version and e.published == () and not e.version_published for e in entries)
    bids = entry(entries, "bids-dataset")
    assert bids.checks and bids.applies_to == "any" and bids.extends == load_profile("bids-dataset", SHIPPED_DIR).extends


@pytest.mark.parametrize("path", sorted(SHIPPED_DIR.glob("*.yaml")), ids=lambda p: p.stem)
def test_a_layout_checks_folders_exactly_when_it_could_be_published(path):
    raws = {p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) for p in SHIPPED_DIR.glob("*.yaml")}
    assert checks_folders(load_profile(path.stem, SHIPPED_DIR)) == profile_to_specification(raws[path.stem], raws).publishable


def test_a_published_copy_is_with_its_file_and_versions_are_in_order():
    now = load_profile("bids-dataset", SHIPPED_DIR).version
    e = entry(list_layouts([published("bids-dataset", "99.10.0"), published("bids-dataset", now, displayName="x"),
                            published("bids-dataset", "99.9.0")]), "bids-dataset")
    assert (e.source, e.version, e.version_published) == ("shipped", now, True)
    assert [p["version"] for p in e.published] == [now, "99.9.0", "99.10.0"]
    assert e.published[0]["displayName"] == "x" and e.published[0]["guid"] == f"bids-dataset-{now}"


def test_another_version_published_is_not_this_version():
    e = entry(list_layouts([published("bids-dataset", "0.0.1")]), "bids-dataset")
    assert len(e.published) == 1 and not e.version_published


def test_what_only_egeria_has_comes_last_with_its_newest_description():
    entries = list_layouts([published("river-watch", "1.0.0", description="new"), published("river-watch", "0.9.0", description="old"),
                            {"qualifiedName": "Somebody's own name", "version": "7"}])
    assert [e.layout for e in entries[-2:]] == ["river-watch", "Somebody's own name"]
    river, other = entries[-2:]
    assert (river.source, river.description, river.version, river.checks) == ("published", "new", None, True)
    assert not river.version_published
    assert other.published[0]["version"] == "7" and other.checks is None


def test_own_files_are_listed_and_one_that_doesnt_load_says_why(tmp_path):
    own_profile(tmp_path, "my-layout")
    (tmp_path / "broken.yaml").write_text("profile_id: broken\n")
    entries = list_layouts([published("my-layout", "0.0.1"), published("broken", "0.0.1")], [tmp_path])
    assert entry(entries, "my-layout").source == "user" and len(entry(entries, "my-layout").published) == 1
    broken = entry(entries, "broken")
    assert "missing required key" in broken.error and broken.checks is None and len(broken.published) == 1


def test_a_file_with_a_shipped_id_doesnt_take_the_published_versions(tmp_path):
    own_profile(tmp_path, "bids-dataset")
    shipped, own = [e for e in list_layouts([published("bids-dataset", "0.0.1")], [tmp_path]) if e.layout == "bids-dataset"]
    assert (shipped.source, len(shipped.published)) == ("shipped", 1)
    assert (own.source, own.published) == ("user", ()) and "also a shipped profile" in own.error


def test_a_missing_directory_and_a_row_without_a_name_are_refused(tmp_path):
    with pytest.raises(ProfileError, match="not found"):
        list_layouts(extra_dirs=[tmp_path / "none"])
    with pytest.raises(ValueError, match="qualifiedName"):
        list_layouts([{"guid": "x"}])
