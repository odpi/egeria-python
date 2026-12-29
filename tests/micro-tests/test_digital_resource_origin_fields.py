# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""
Classify/Reclassify Digital Resource Origin send organization and businessCapability, the names Egeria's
DigitalResourceOriginProperties has (Egeria 6d86090ac4). They used to send owner and ownerTypeName, which belong to
Ownership, so Egeria refused the request.
"""
import importlib.util
from pathlib import Path

import pytest

from md_processing.md_processing_utils.properties_class_fields import PROPERTIES_CLASS_FIELDS

pytestmark = pytest.mark.unit
_spec = importlib.util.spec_from_file_location("dre_wire_harness", Path(__file__).parent / "dre_wire_harness.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)

TARGET, CAPABILITY = "DataSet::Orders", "BusinessCapability::Sales"


@pytest.mark.parametrize("verb", ["Classify", "Reclassify"])
async def test_origin_is_sent_under_egerias_names(monkeypatch, verb):
    wire = await H.run_document(monkeypatch, f"""## {verb} Digital Resource Origin

### Target Element
{TARGET}

### Organization
Coco Pharmaceuticals

### Business Capability
{CAPABILITY}
""", names=(TARGET, CAPABILITY))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    assert len(wire.writes) == 1
    assert wire.paths()[0].endswith(f"elements/{H.guid_of(TARGET)}/digital-resource-origin")
    properties = wire.writes[0]["body"]["properties"]
    assert properties == {"class": "DigitalResourceOriginProperties", "organization": "Coco Pharmaceuticals",
                          "businessCapability": H.guid_of(CAPABILITY)}
    assert set(properties) - {"class"} <= set(PROPERTIES_CLASS_FIELDS["DigitalResourceOriginProperties"][1])
