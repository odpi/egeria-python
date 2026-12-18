# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Whether one folder name fits two name patterns: each answer is compared with trying every short name."""
import itertools
import random

import pytest

from pyegeria.core import directory_layout_overlap as overlap
from pyegeria.core.directory_layout import compile_name_pattern


@pytest.mark.parametrize("first, second, shared", [
    ("x{n}", "{t:[a-z]+}", True),
    ("x{n:[0-9]+}", "{t:[a-z]+}", False),
    ("campaign={c}", "{k:(?!campaign(?![a-z0-9]))[a-z][a-z0-9]*}={v}", False),
    ("campaigns={c}", "{k:(?!campaign(?![a-z0-9]))[a-z][a-z0-9]*}={v}", True),
    ("{f:[^/]*\\.log}", "{f:[^/]*\\.txt}", False),
    ("{a:(a|b){3}}", "{b:.b.}", True),
    ("baseline", "{t:[a-z]+}", True),
    ("base.line", "base{x}line", True),
    ("{n:[0-9]{4}}-{m:[0-9]{2}}", "{d:[0-9]{4}-1[0-2]}", True),
    ("{a:\\D+}", "{b:\\d+}", False)])
def test_whether_a_name_fits_both(first, second, shared):
    assert overlap.may_share_a_name(first, second) is shared is overlap.may_share_a_name(second, first)


@pytest.mark.parametrize("wide, narrow, covers", [
    ("{k:[a-z_]+}={v:[A-Za-z0-9_-]+}", "dt={d:[0-9]{4}-[0-9]{2}}", True), ("dt={d:[0-9]+}", "{k:[a-z]+}={v:[0-9]+}", False),
    ("{t}", "a", True), ("{t:[a-z]}", "{t:[a-z]}", True), ("{t:[a-y]}", "{t:[a-z]}", False)])
def test_whether_one_pattern_takes_every_name_of_another(wide, narrow, covers):
    assert overlap.surely_covers(wide, narrow) is covers


def test_what_cannot_be_settled_gets_the_careful_answer():
    for hard in ("{a:(?:(?!x)[a-z])*}", "{a:a{500}}"):
        assert overlap.may_share_a_name(hard, "9") and not overlap.surely_covers("{t}", hard)


def test_the_search_agrees_with_trying_every_short_name():
    rand = random.Random(20261216)
    atoms = ["a", "b", "[ab]", "[^a]", ".", "c", "(a|bc)", "(?!ab)", "(?=b)", "(?!c)", "\\d"]

    def regex():
        out = ""
        for atom in rand.choices(atoms, k=rand.randint(1, 5)):
            out += atom + (rand.choice(["", "", "*", "+", "?", "{2}", "{1,2}"]) if "(?" not in atom else "")
        return out

    names = ["".join(n) for size in range(1, 5) for n in itertools.product("abc1", repeat=size)]
    for _ in range(400):
        first, second = "{x:" + regex() + "}", "{y:" + regex() + "}"
        one, two = compile_name_pattern(first), compile_name_pattern(second)
        for both in (True, False):
            fits = lambda n: bool(one.fullmatch(n)) and bool(two.fullmatch(n)) is both  # noqa: E731
            found = overlap.find_name(first, second, both)
            assert fits(found) if found is not None else not any(map(fits, names)), (first, second, both, found)
