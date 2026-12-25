# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Write two small made-up eCTD application folders for profiles/ectd-submission.yaml. Every file is one line that says it is a placeholder: no real
product, company or application number, and no text from ICH.

    python ectd_gen.py OUT

OUT/good      three submissions; the second and third leave modules out. The layout finds no problems.
OUT/faulty    the same with four faults, which FAULTS lists.
"""
from __future__ import annotations

import sys
from pathlib import Path

PLACEHOLDER = "A placeholder in a made-up sample. It isn't a real submission document.\n"
MODULES = {
    "m1": "eu/eu-regional.xml",
    "m2": "23-qos/quality-summary.pdf",
    "m3": "32-body-data/stability-data.pdf",
    "m4": "42-stud-rep/toxicology-report.pdf",
    "m5": "53-clin-stud-rep/study-report.pdf",
}
SUBMISSIONS = {"0000": ("m1", "m2", "m3", "m4", "m5"), "0001": ("m1", "m3"), "0002": ("m1", "m5")}
#: What is wrong in the faulty folder: (path, status).
FAULTS = (("0000/M2", "misnamed"), ("0000/drafts", "unexpected"), ("0001/index-md5.txt", "missing"), ("notes.txt", "unexpected"))


def good() -> list[str]:
    return sorted(f"{number}/{path}" for number, modules in SUBMISSIONS.items()
                  for path in ("index.xml", "index-md5.txt", "util/dtd/ich-ectd-3-2.dtd", *(f"{m}/{MODULES[m]}" for m in modules)))


def faulty() -> list[str]:
    paths = [p.replace("0000/m2/", "0000/M2/") for p in good() if p != "0001/index-md5.txt"]
    return sorted([*paths, "0000/drafts/summary-draft.pdf", "notes.txt"])


def write(out: Path) -> None:
    for name, paths in (("good", good()), ("faulty", faulty())):
        for path in paths:
            f = out / name / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(PLACEHOLDER, encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python ectd_gen.py OUT")
    write(Path(sys.argv[1]))
