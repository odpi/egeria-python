# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""A deterministic, seeded generator of synthetic lakehouse table LISTS for profiles/lakehouse-partitions.yaml (D-LP-3). Names and sizes only: it
writes a path list, never a data file, and models the public folder conventions of Hive-style partitions, Delta Lake (`_delta_log/`) and Apache
Iceberg (`metadata/` beside `data/`). No table, log, manifest, schema or example is copied, and no tool is run.

    python samples/lakehouse_gen.py --seed 1 --out OUT [--mutate date-alias]

Writes, below OUT (which must be empty or absent):
  OUT/paths.tsv     `path<TAB>size` of every file of the tables, sorted; paths start with the table folder (the scanned root is OUT, the folder
                    that holds the tables)
  OUT/truth.jsonl   one line per INJECTED deviation: path, kind, status, rule and mutation. Empty for a clean list.

The tables (names, keys and values are synthetic; the seed picks the values, the dates and every size):
  clickstream_hive/site=<s>/dt=<d>/part-NNNNN.parquet, _SUCCESS     Hive style, two levels (2 sites x 4 dates x 2 files)
  inventory_delta/_delta_log/<20 digits>.json, a checkpoint and _last_checkpoint;
  inventory_delta/dt=<d>/channel=<c>/part-NNNNN-<uuid>.c000.snappy.parquet       Delta style, two levels, a generic key (4 dates x 2 x 2 files)
  meter_iceberg/metadata/vN.metadata.json, version-hint.text, snap-*.avro, *-m0.avro;
  meter_iceberg/data/region=<r>/dt=<d>/bucket=<n>/00000-0-<uuid>.parquet           Iceberg style, three levels (2 regions x 3 dates x 2 buckets)
  lookup_codes/part-NNNNN.parquet, _SUCCESS                                       an unpartitioned table

Mutation `date-alias`: adds a `date=<d>` folder (with one data file) beside the `dt=` folders of the first site of clickstream_hive: the
non-canonical key spelling the profile reports, exactly once, as naming/misnamed under PG-L2-alias.

Every number is an integer: sizes are drawn with random.Random(seed).randrange, dates are a fixed anchor plus whole days, identifiers are uuid5 of
a fixed namespace and the path parts. No clock, locale or float is used, so the same seed and mutation give a byte-identical list and truth.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

ANCHOR = date(2026, 1, 1)
NS = uuid.UUID("0b8f6a52-3c1d-5e47-9a2b-6d4c8e1f7a30")
SITES = ("east", "north", "south", "west")
CHANNELS = ("store", "web")
REGIONS = ("eu", "us")
BUCKETS = 8
MUTATIONS = ("date-alias",)


def _uid(*parts) -> str:
    return str(uuid.uuid5(NS, "/".join(str(p) for p in parts)))


def _data(rng: random.Random) -> int:
    return 512 + rng.randrange(8192)


def _meta(rng: random.Random) -> int:
    return 256 + rng.randrange(2048)


def generate(seed: int, mutations=()) -> tuple:
    """(rows, truth): rows are (path, size) sorted by path; truth is a list of dicts, one per injected deviation."""
    for m in mutations:
        if m not in MUTATIONS:
            raise ValueError(f"unknown mutation {m!r}; known {list(MUTATIONS)}")
    rng = random.Random(seed)
    start = ANCHOR + timedelta(days=rng.randrange(28))
    days = [(start + timedelta(days=i)).isoformat() for i in range(4)]
    rows: dict = {}

    def add(path: str, size: int) -> None:
        rows[path] = size

    # Hive style: site=<s>/dt=<d>, a _SUCCESS marker in each leaf
    sites = sorted(rng.sample(SITES, 2))
    for s in sites:
        for d in days:
            leaf = f"clickstream_hive/site={s}/dt={d}"
            for i in range(2):
                add(f"{leaf}/part-{i:05d}.parquet", _data(rng))
            add(f"{leaf}/_SUCCESS", 0)

    # Delta style: dt=<d>/channel=<c>; four commits, a checkpoint at version 2 and _last_checkpoint
    for v in range(4):
        add(f"inventory_delta/_delta_log/{v:020d}.json", _meta(rng))
    add(f"inventory_delta/_delta_log/{2:020d}.checkpoint.parquet", _meta(rng))
    add("inventory_delta/_delta_log/_last_checkpoint", _meta(rng))
    for d in days:
        for c in CHANNELS:
            for i in range(2):
                add(f"inventory_delta/dt={d}/channel={c}/part-{i:05d}-{_uid(seed, 'delta', d, c, i)}.c000.snappy.parquet", _data(rng))

    # Iceberg style: metadata/ beside data/region=<r>/dt=<d>/bucket=<n>; one snapshot per date
    buckets = sorted(rng.sample(range(BUCKETS), 2))
    for n, d in enumerate(days[:3], start=1):
        add(f"meter_iceberg/metadata/v{n}.metadata.json", _meta(rng))
        add(f"meter_iceberg/metadata/snap-{rng.randrange(10 ** 18)}-1-{_uid(seed, 'snap', d)}.avro", _meta(rng))
        add(f"meter_iceberg/metadata/{_uid(seed, 'manifest', d)}-m0.avro", _meta(rng))
        for r in REGIONS:
            for b in buckets:
                add(f"meter_iceberg/data/region={r}/dt={d}/bucket={b}/00000-0-{_uid(seed, 'iceberg', r, d, b)}.parquet", _data(rng))
    add("meter_iceberg/metadata/version-hint.text", 1)

    # an unpartitioned table
    for i in range(2):
        add(f"lookup_codes/part-{i:05d}.parquet", _data(rng))
    add("lookup_codes/_SUCCESS", 0)

    truth = []
    if "date-alias" in mutations:
        d = (start + timedelta(days=len(days))).isoformat()
        folder = f"clickstream_hive/site={sites[0]}/date={d}"
        add(f"{folder}/part-00000.parquet", _data(rng))
        truth.append({"path": folder, "kind": "naming", "status": "misnamed", "rule": "PG-L2-alias", "mutation": "date-alias"})
    return sorted(rows.items()), truth


def write(out: Path, seed: int, mutations=()) -> tuple:
    out = Path(out)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise FileExistsError(f"{out} must be empty or absent")
    rows, truth = generate(seed, mutations)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "paths.tsv", "w", encoding="utf-8", newline="\n") as fh:
        for path, size in rows:
            fh.write(f"{path}\t{size}\n")
    with open(out / "truth.jsonl", "w", encoding="utf-8", newline="\n") as fh:
        for t in truth:
            fh.write(json.dumps(t, sort_keys=True) + "\n")
    return rows, truth


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--mutate", action="append", default=[], choices=MUTATIONS)
    a = ap.parse_args(argv)
    try:
        rows, truth = write(a.out, a.seed, tuple(a.mutate))
    except FileExistsError as exc:
        print(f"lakehouse_gen: {exc}", file=sys.stderr)
        return 2
    print(f"{len(rows)} files, {len(truth)} injected deviation(s) -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
