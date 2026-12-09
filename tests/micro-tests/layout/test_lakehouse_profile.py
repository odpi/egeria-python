# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""The lakehouse-partitions profile 0.1.0 (D-LP-3) on the committed synthetic list samples/lakehouse_sample.paths.tsv (samples/lakehouse_gen.py
seed 1) and on small edits of it. Names only: the list is names and sizes; no file is opened."""
from . import _paths
import json
import sys
from pathlib import Path

import pytest

from pyegeria.layout import grammar as gm
from pyegeria.layout.profiles import load_profile
from pyegeria.layout.recognize import Recognizer

ROOT = _paths.ROOT
PROFILES = _paths.PROFILES
SAMPLE = ROOT / "samples" / "lakehouse_sample.paths.tsv"
sys.path.insert(0, str(ROOT / "samples"))
from .samples import lakehouse_gen  # noqa: E402

PROF = load_profile("lakehouse-partitions", PROFILES)
TABLES = {"clickstream_hive": "R-lh-hive", "inventory_delta": "R-lh-delta", "meter_iceberg": "R-lh-iceberg", "lookup_codes": "R-lh-hive"}
FAMILY = {"dt": "dt", "region": "slug", "site": "slug", "bucket": "bucket"}       # typed keys -> pattern family; any other key -> kv


def rows():
    return [tuple(line.split("\t")) for line in SAMPLE.read_text(encoding="utf-8").splitlines()]


def survey(tmp_path, extra=(), drop=()):
    """The survey's findings (all grains) of the sample list plus `extra` paths, minus paths starting with any of `drop`."""
    rs = [(p, s) for p, s in rows() if not any(p.startswith(d) for d in drop)] + [(p, "1") for p in extra]
    lst = tmp_path / "paths.tsv"
    lst.write_text("".join(f"{p}\t{s}\n" for p, s in sorted(rs)), encoding="utf-8")
    out = tmp_path / "o"
    Recognizer(PROF).run(lst, out)
    return [json.loads(x) for x in (out / "findings.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]


def conformance(fs):
    return [(f["kind"], f["status"], f["rule_id"], f["path"]) for f in fs if f.get("grain") == "conformance"]


def test_profile_loads_and_extends_generic():
    assert PROF.profile_id == "lakehouse-partitions" and PROF.version == "0.1.0" and PROF.status == "proposed"
    assert "generic-relevance" in PROF.extends


def test_committed_sample_is_the_generator_at_seed_1(tmp_path):
    lakehouse_gen.write(tmp_path / "g", 1)
    assert (tmp_path / "g" / "paths.tsv").read_bytes() == SAMPLE.read_bytes()
    assert (tmp_path / "g" / "truth.jsonl").read_bytes() == b""


def test_clean_sample_has_no_finding(tmp_path):
    assert conformance(survey(tmp_path)) == []


def test_one_component_per_table_and_first_level_parts(tmp_path):
    fs = [f for f in survey(tmp_path) if f.get("grain") == "component"]
    tables = {f["path"]: f["rule_id"] for f in fs if f["kind"] == "lakehouse-table"}
    assert tables == TABLES
    parts = {f["path"] for f in fs if f["kind"] == "table-partition"}
    first = set()
    for p, _ in rows():
        segs = p.split("/")
        i = 2 if segs[1] == "data" else 1
        if "=" in segs[i]:
            first.add("/".join(segs[:i + 1]))
    assert parts == first and len(parts) == 8


def test_log_and_metadata_are_config_and_markers_hidden(tmp_path):
    fs = survey(tmp_path)
    by = {(f["rule_id"], f["path"]): f for f in fs if f.get("grain") in ("subtree", "dir")}
    assert by[("R-lh-delta-log", "inventory_delta/_delta_log")]["role"] == "config"
    assert by[("R-lh-iceberg-metadata", "meter_iceberg/metadata")]["role"] == "config"
    assert {f["role"] for f in fs if f.get("rule_id") == "R-lh-markers"} == {"generated"}
    assert {f["role"] for f in fs if f.get("rule_id") == "R-lh-data"} == {"source"}


def test_every_partition_folder_is_typed_by_its_key():
    paths = [p for p, _ in rows()]
    res = gm.evaluate(paths, PROF.path_grammar, PROF.name_grammar, PROF.required, PROF.allowed_only, PROF.states)
    assert res.findings == []
    folders = {"/".join(p.split("/")[:i + 1]) for p in paths for i, s in enumerate(p.split("/")[:-1]) if "=" in s}
    assert len(folders) == 42                    # Hive 2 sites + 8 dates; Delta 4 dates + 8 channels; Iceberg 2 regions + 6 dates + 12 buckets
    for d in sorted(folders):
        key, value = d.rsplit("/", 1)[1].split("=", 1)
        hit = res.typed[d]
        assert len(hit) == 1, d
        (pid, caps), = hit.items()
        assert pid.endswith("-" + FAMILY.get(key, "kv")), (d, pid)
        assert pid.startswith("PG-D" if "/data/" in d else "PG-L"), (d, pid)
        assert caps["k"] == key and caps[{"dt": "d", "slug": "s", "bucket": "n", "kv": "v"}[FAMILY.get(key, "kv")]] == value, (d, caps)


def test_date_alias_mutation_gives_exactly_the_non_canonical_spelling(tmp_path):
    rs, truth = lakehouse_gen.generate(1, ("date-alias",))
    extra = [p for p, _ in rs if "/date=" in p]
    assert len(extra) == 1 and len(truth) == 1
    t = truth[0]
    assert conformance(survey(tmp_path, extra)) == [(t["kind"], t["status"], t["rule"], t["path"])]


def test_a_date_alias_at_the_first_level_is_reported_at_that_level(tmp_path):
    got = conformance(survey(tmp_path, ["inventory_delta/date=2026-01-09/channel=web/part-00000.parquet"]))
    assert got == [("naming", "misnamed", "PG-L1-alias", "inventory_delta/date=2026-01-09")]


def test_a_badly_typed_value_is_misnamed(tmp_path):
    got = sorted(conformance(survey(tmp_path, ["clickstream_hive/site=north/dt=yesterday/part-00000.parquet",
                                               "meter_iceberg/data/region=eu/dt=2026-01-05/bucket=x/00000-0-a.parquet"])))
    assert got == [("naming", "misnamed", "PG-D3-bucket", "meter_iceberg/data/region=eu/dt=2026-01-05/bucket=x"),
                   ("naming", "misnamed", "PG-L2-dt", "clickstream_hive/site=north/dt=yesterday")]


def test_a_folder_that_is_not_key_value_a_fourth_level_and_a_root_file_are_unexpected(tmp_path):
    got = sorted(conformance(survey(tmp_path, ["inventory_delta/tmp/part-00000.parquet",
                                               "meter_iceberg/data/region=eu/dt=2026-01-05/bucket=1/hour=03/00000-0-a.parquet",
                                               "README.md"])))
    assert got == [("structure", "unexpected", "AO-D3", "meter_iceberg/data/region=eu/dt=2026-01-05/bucket=1/hour=03"),
                   ("structure", "unexpected", "AO-root", "README.md"),
                   ("structure", "unexpected", "AO-table", "inventory_delta/tmp")]


def test_null_partition_escaped_values_and_other_date_like_keys_conform(tmp_path):
    assert conformance(survey(tmp_path, ["clickstream_hive/site=__HIVE_DEFAULT_PARTITION__/dt=__HIVE_DEFAULT_PARTITION__/part-00000.parquet",
                                         "inventory_delta/dt=2026-01-05/channel=a%2Fb/part-00009.parquet",
                                         "lookup_codes/datetime=2026-01-05T00/part-00000.parquet"])) == []


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_generated_lists_are_clean_and_the_mutation_is_found_once(tmp_path, seed):
    for muts in ((), ("date-alias",)):
        out = tmp_path / f"s{seed}{len(muts)}"
        _, truth = lakehouse_gen.write(out, seed, muts)
        Recognizer(PROF).run(out / "paths.tsv", out / "o")
        fs = [json.loads(x) for x in (out / "o" / "findings.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        assert conformance(fs) == [(t["kind"], t["status"], t["rule"], t["path"]) for t in truth]
