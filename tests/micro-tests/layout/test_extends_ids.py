# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""A profile's `extends` lists profile ids, and nothing else."""
from . import _paths

import pytest
import yaml

from pyegeria.layout.profiles import ProfileError, load_profile

pytestmark = pytest.mark.unit

HEAD = {"version": "0.1.0", "status": "proposed", "applies_to": "any", "roles": ["component"], "relevance": {"primary": ["component"]}, "rules": []}


@pytest.fixture
def folder(tmp_path):
    """A folder with a base profile in it."""
    (tmp_path / "base.yaml").write_text(yaml.safe_dump({"profile_id": "base", **HEAD}), encoding="utf-8")
    return tmp_path


def load(folder, extends):
    (folder / "child.yaml").write_text(yaml.safe_dump({"profile_id": "child", **HEAD, "extends": extends}), encoding="utf-8")
    return load_profile("child", search_dirs=[folder])


@pytest.mark.parametrize("entry", ["Not An Id", "", 7, None, ["base"]], ids=repr)
def test_an_entry_that_is_not_a_profile_id_is_refused(folder, entry):
    with pytest.raises(ProfileError, match="extends must list profile ids; .* is not one"):
        load(folder, [entry])


def test_every_entry_is_looked_at(folder):
    with pytest.raises(ProfileError, match="extends must list profile ids; 'Not An Id' is not one"):
        load(folder, ["base", "Not An Id"])


def test_a_base_is_extended_by_its_id(folder):
    assert load(folder, ["base"]).extends == ("base",)


@pytest.mark.parametrize("path", sorted(_paths.PROFILES.glob("*.yaml")), ids=lambda p: p.stem)
def test_every_shipped_profile_still_loads(path):
    assert load_profile(path.stem).profile_id == path.stem
