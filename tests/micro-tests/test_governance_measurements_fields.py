# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""
Classify/Update Governance Measurements send the properties Egeria's GovernanceMeasurementsProperties has
(Egeria 6d86090ac4): dataCollectionStartTime, dataCollectionEndTime, counts (whole numbers), values (text), flags
(booleans) and dates. They used to send "measurements", which the class doesn't have, so Egeria refused the request.
"""
import importlib.util
from pathlib import Path

import pytest

from md_processing.md_processing_utils.properties_class_fields import PROPERTIES_CLASS_FIELDS

pytestmark = pytest.mark.unit
_spec = importlib.util.spec_from_file_location("dre_wire_harness", Path(__file__).parent / "dre_wire_harness.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)

TARGET = "DataSet::Orders"
FULL = f"""### Target Element
{TARGET}

### Data Collection Start Time
2027-01-01T00:00:00Z

### Data Collection End Time
2027-01-31T00:00:00Z

### Governance Measurements Counts
- actualRecords: 90
- rejected: 0

### Governance Measurements Values
- quality: good

### Governance Measurements Flags
- complete: true
- late: False

### Governance Measurements Dates
- lastRun: 2027-01-31T00:00:00Z
"""


@pytest.mark.parametrize("verb, path, body_class", [
    ("Classify", "governance-measurements", "NewClassificationRequestBody"),
    ("Update", "governance-measurements/update", "UpdateClassificationRequestBody")])
async def test_every_field_is_sent_under_egerias_name(monkeypatch, verb, path, body_class):
    wire = await H.run_document(monkeypatch, f"## {verb} Governance Measurements\n\n{FULL}", names=(TARGET,))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    assert len(wire.writes) == 1
    assert wire.paths()[0].endswith(f"elements/{H.guid_of(TARGET)}/{path}")
    body = wire.writes[0]["body"]
    assert body["class"] == body_class
    assert body["properties"] == {
        "class": "GovernanceMeasurementsProperties",
        "dataCollectionStartTime": "2027-01-01T00:00:00Z", "dataCollectionEndTime": "2027-01-31T00:00:00Z",
        "counts": {"actualRecords": 90, "rejected": 0}, "values": {"quality": "good"},
        "flags": {"complete": True, "late": False}, "dates": {"lastRun": "2027-01-31T00:00:00Z"}}
    assert set(body["properties"]) - {"class"} <= set(PROPERTIES_CLASS_FIELDS["GovernanceMeasurementsProperties"][1])


@pytest.mark.parametrize("directive", ["validate", "process"])
async def test_an_older_document_keeps_its_measurements_as_values(monkeypatch, directive):
    text = f'## Classify Governance Measurements\n\n### Target Element\n{TARGET}\n\n' \
           '### Governance Measurements\n{"actualRecords": 90}\n'
    wire = await H.run_document(monkeypatch, text, names=(TARGET,), directive=directive)
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    assert not wire.results[0].get("warnings")
    if directive == "process":
        assert wire.writes[0]["body"]["properties"] == {"class": "GovernanceMeasurementsProperties",
                                                        "values": {"actualRecords": "90"}}


@pytest.mark.parametrize("attribute, value, words", [
    ("Governance Measurements Counts", "actualRecords: many", "actualRecords must be a whole number"),
    ("Governance Measurements Flags", "complete: perhaps", "complete must be true or false")])
async def test_a_value_of_the_wrong_kind_is_refused_in_words(monkeypatch, attribute, value, words):
    text = f"## Classify Governance Measurements\n\n### Target Element\n{TARGET}\n\n### {attribute}\n{value}\n"
    wire = await H.run_document(monkeypatch, text, names=(TARGET,))
    assert wire.results[0]["status"] == "failure" and words in wire.results[0]["message"]
    assert wire.writes == []
