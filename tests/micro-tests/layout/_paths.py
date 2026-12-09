# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Where the layout tests find the shipped profiles, the recognizer's modules and their own sample data."""
from pathlib import Path

import pyegeria.layout
from pyegeria.layout.profiles import SHIPPED_DIR

ROOT = Path(__file__).resolve().parent             # tests/micro-tests/layout
PROFILES = SHIPPED_DIR                               # pyegeria/layout/profiles
SAMPLES = ROOT / "samples"                           # synthetic generators, small fixtures and the ds000117 name list (test data, not in the wheel)
RECOGNIZER = Path(pyegeria.layout.__file__).resolve().parent
