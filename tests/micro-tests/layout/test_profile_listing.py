# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""The profile listing and the search-directory loader.

`available_profiles(extra_dirs=())`, `shipped_profiles()` and `load_profile(name_or_path, profiles_dir=None, *, search_dirs=())`:
a file that does not load is listed with its reason, an id defined twice is refused naming both files, and the original
`load_profile(id, profiles_dir)` behaviour is unchanged.
"""
import shutil
from pathlib import Path

import pytest
from pyegeria.layout.profiles import (
    SHIPPED_DIR,
    ProfileEntry,
    ProfileError,
    available_profiles,
    compose_profiles,
    load_profile,
    shipped_profiles,
)

SAMPLE = Path(__file__).resolve().parent / "samples" / "user-preferences-example.yaml"


def own_profile(folder: Path, pid: str, extends: str = "code-repo-conventions") -> Path:
    """A valid profile of one's own: the shipped sample under a new id."""
    text = SAMPLE.read_text(encoding="utf-8").replace("profile_id: user-preferences-example", f"profile_id: {pid}")
    text = text.replace("extends: [code-repo-conventions]", f"extends: [{extends}]")
    path = folder / f"{pid}.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def by_path(entries, path: Path) -> ProfileEntry:
    return next(e for e in entries if e.path.resolve() == path.resolve())


def test_shipped_profiles_all_load_with_unique_ids_and_no_sample():
    entries = shipped_profiles()
    assert entries == available_profiles()
    assert [e.source for e in entries] == ["shipped"] * len(entries)
    assert all(e.ok for e in entries), [(e.profile_id, e.error) for e in entries if not e.ok]
    ids = [e.profile_id for e in entries]
    assert len(ids) == len(set(ids)) == len(list(SHIPPED_DIR.glob("*.yaml")))
    assert "user-preferences-example" not in ids
    assert all(e.profile.profile_id == e.profile_id for e in entries)


def test_a_user_profile_is_listed_after_the_shipped_ones_and_loads_by_search(tmp_path):
    path = own_profile(tmp_path, "my-conventions")
    entries = available_profiles([tmp_path])
    mine = by_path(entries, path)
    assert mine.source == "user" and mine.ok and mine.profile_id == "my-conventions"
    assert entries.index(mine) == len(entries) - 1
    p = load_profile("my-conventions", search_dirs=[tmp_path])
    assert p.shipped is False and p.has_overlay is True
    assert [pid for pid, _ in p.composed_of][:2] == ["my-conventions", "code-repo-conventions"]


def test_a_user_profile_may_extend_one_in_another_directory(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    own_profile(a, "base-mine")
    own_profile(b, "child-mine", extends="base-mine")
    p = load_profile("child-mine", search_dirs=[a, b])
    assert [pid for pid, _ in p.composed_of][:2] == ["child-mine", "base-mine"]
    assert by_path(available_profiles([a, b]), b / "child-mine.yaml").ok


def test_a_user_profile_with_a_shipped_id_is_refused_naming_both_files(tmp_path):
    shutil.copy(SHIPPED_DIR / "worktree-copies.yaml", tmp_path / "worktree-copies.yaml")
    entries = available_profiles([tmp_path])
    mine = by_path(entries, tmp_path / "worktree-copies.yaml")
    assert not mine.ok and str(SHIPPED_DIR / "worktree-copies.yaml") in mine.error and str(tmp_path / "worktree-copies.yaml") in mine.error
    assert by_path(entries, SHIPPED_DIR / "worktree-copies.yaml").ok
    with pytest.raises(ProfileError, match="more than one file"):
        load_profile("worktree-copies", search_dirs=[tmp_path])


def test_the_original_profiles_dir_rule_is_unchanged(tmp_path):
    shutil.copy(SHIPPED_DIR / "worktree-copies.yaml", tmp_path / "worktree-copies.yaml")
    p = load_profile("worktree-copies", tmp_path)                          # J3b: a copy in another folder is an overlay
    assert p.shipped is False and p.has_overlay is True
    assert load_profile("docs-site", SHIPPED_DIR).has_overlay is False


def test_the_same_id_in_two_directories_is_refused_in_both(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    own_profile(a, "twice")
    own_profile(b, "twice")
    entries = available_profiles([a, b])
    for f in (a / "twice.yaml", b / "twice.yaml"):
        e = by_path(entries, f)
        assert not e.ok and str(a / "twice.yaml") in e.error and str(b / "twice.yaml") in e.error
    with pytest.raises(ProfileError, match="more than one file"):
        load_profile("twice", search_dirs=[a, b])


def test_a_broken_profile_is_listed_with_its_reason(tmp_path):
    (tmp_path / "broken.yaml").write_text("profile_id: broken\nversion: 0.1.0\n", encoding="utf-8")
    (tmp_path / "bad-yaml.yaml").write_text("profile_id: [unclosed\n", encoding="utf-8")
    own_profile(tmp_path, "needs-missing", extends="no-such-profile")
    entries = available_profiles([tmp_path])
    for name, words in (("broken", "missing"), ("bad-yaml", "not valid YAML"), ("needs-missing", "not found")):
        e = by_path(entries, tmp_path / f"{name}.yaml")
        assert e.source == "user" and not e.ok and e.profile is None and words in e.error, (name, e.error)


def test_a_yml_file_is_listed_with_words_not_skipped(tmp_path):
    own_profile(tmp_path, "spelled").rename(tmp_path / "spelled.yml")
    e = by_path(available_profiles([tmp_path]), tmp_path / "spelled.yml")
    assert not e.ok and "spelled.yaml" in e.error


def test_a_missing_or_unusable_directory_raises_naming_it(tmp_path):
    with pytest.raises(ProfileError, match="not found"):
        available_profiles([tmp_path / "nowhere"])
    (tmp_path / "a-file").write_text("x", encoding="utf-8")
    with pytest.raises(ProfileError, match="not found"):
        available_profiles([tmp_path / "a-file"])


def test_profiles_dir_and_search_dirs_together_are_refused(tmp_path):
    with pytest.raises(ProfileError, match="not both"):
        load_profile("docs-site", SHIPPED_DIR, search_dirs=[tmp_path])
    with pytest.raises(ProfileError, match="not both"):
        compose_profiles("docs-site,code-repo", SHIPPED_DIR, search_dirs=[tmp_path])


def test_a_bare_id_with_no_folder_is_a_shipped_profile():
    assert load_profile("docs-site").profile_id == "docs-site"
    with pytest.raises(ProfileError, match="not found"):
        load_profile("no-such-profile")


def test_compose_and_a_path_use_the_search_directories(tmp_path):
    own_profile(tmp_path, "mine")
    c = compose_profiles("mine,docs-site", search_dirs=[tmp_path])
    assert c.profile_id == "mine+docs-site"
    other = tmp_path / "other"
    other.mkdir()
    path = own_profile(other, "by-path", extends="mine")
    assert load_profile(path, search_dirs=[tmp_path]).profile_id == "by-path"


def test_schema_version_1_is_read_and_another_is_refused(tmp_path):
    path = own_profile(tmp_path, "versioned")
    path.write_text("schema_version: 1\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    assert load_profile("versioned", search_dirs=[tmp_path]).profile_id == "versioned"
    path.write_text(path.read_text(encoding="utf-8").replace("schema_version: 1", "schema_version: 2"), encoding="utf-8")
    with pytest.raises(ProfileError, match="schema_version 2"):
        load_profile("versioned", search_dirs=[tmp_path])


def test_every_shipped_profile_carries_schema_version_1():
    import yaml

    for f in sorted(SHIPPED_DIR.glob("*.yaml")):
        assert yaml.safe_load(f.read_text(encoding="utf-8"))["schema_version"] == 1, f.name
