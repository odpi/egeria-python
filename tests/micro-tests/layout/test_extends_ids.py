# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""A profile's `extends` lists profile ids, and nothing else."""
from . import _paths

import pytest
import yaml

from pyegeria.layout.profiles import ProfileError, load_profile

pytestmark = pytest.mark.unit

HEAD = {"version": "0.1.0", "status": "proposed", "applies_to": "any", "roles": ["component"], "relevance": {"primary": ["component"]}, "rules": []}
LOOKUPS = {"search_dirs": lambda folder: {"search_dirs": [folder]}, "profiles_dir": lambda folder: {"profiles_dir": folder}}


@pytest.fixture
def folder(tmp_path):
    """A folder of profiles with a base in it, and the same base in a sub-folder and beside the folder."""
    inside = tmp_path / "profiles"
    (inside / "sub").mkdir(parents=True)
    for where in (inside, inside / "sub", tmp_path):
        (where / "base.yaml").write_text(yaml.safe_dump({"profile_id": "base", **HEAD}), encoding="utf-8")
    return inside


def load(folder, extends, lookup):
    (folder / "child.yaml").write_text(yaml.safe_dump({"profile_id": "child", **HEAD, "extends": extends}), encoding="utf-8")
    return load_profile("child", **LOOKUPS[lookup](folder))


@pytest.mark.parametrize("lookup", LOOKUPS)
@pytest.mark.parametrize("entry", ["sub/base", "./base", "../base", "ABSOLUTE", "base.yaml/", "", "base\n", 7, None, ["base"]], ids=repr)
def test_an_entry_that_is_not_a_profile_id_is_refused(folder, entry, lookup):
    entry = str(folder / "base") if entry == "ABSOLUTE" else entry
    with pytest.raises(ProfileError, match="extends must list profile ids; .* is not one"):
        load(folder, [entry], lookup)


@pytest.mark.parametrize("lookup", LOOKUPS)
def test_every_entry_is_looked_at(folder, lookup):
    with pytest.raises(ProfileError, match="extends must list profile ids; 'sub/base' is not one"):
        load(folder, ["base", "sub/base"], lookup)


@pytest.mark.parametrize("lookup", LOOKUPS)
def test_a_base_in_the_same_folder_is_extended_by_its_id(folder, lookup):
    assert load(folder, ["base"], lookup).extends == ("base",)


@pytest.mark.parametrize("path", sorted(_paths.PROFILES.glob("*.yaml")), ids=lambda p: p.stem)
def test_every_shipped_profile_still_loads(path):
    assert load_profile(path.stem).profile_id == path.stem
