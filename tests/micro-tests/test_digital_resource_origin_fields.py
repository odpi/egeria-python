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

TARGET, CAPABILITY, ORGANIZATION = "DataSet::Orders", "Sales", "Coco"


def _element(name, kind="Organization", **properties):
    return {f"/elements/{H.guid_of(name)}": {"class": "OpenMetadataRootElementResponse", "relatedHTTPCode": 200,
                                             "element": {"elementHeader": {"guid": H.guid_of(name), "type": {"typeName": kind}}, "properties": properties}}}


@pytest.mark.parametrize("verb", ["Classify", "Reclassify"])
async def test_origin_is_sent_under_egerias_names(monkeypatch, verb):
    wire = await H.run_document(monkeypatch, f"""## {verb} Digital Resource Origin

### Target Element
{TARGET}

### Organization
Coco Pharmaceuticals

### Business Capability
{CAPABILITY}
""", names=(TARGET, CAPABILITY),
                                reads=_element(CAPABILITY, qualifiedName="BusinessCapability::Sales"))
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    assert len(wire.writes) == 1
    assert wire.paths()[0].endswith(f"elements/{H.guid_of(TARGET)}/digital-resource-origin")
    properties = wire.writes[0]["body"]["properties"]
    assert properties == {"class": "DigitalResourceOriginProperties", "organization": "Coco Pharmaceuticals",
                          "businessCapability": "BusinessCapability::Sales"}
    assert set(properties) - {"class"} <= set(PROPERTIES_CLASS_FIELDS["DigitalResourceOriginProperties"][1])


async def test_both_are_stored_by_qualified_name(monkeypatch):
    """It stored the business capability's GUID, and the organization's name as written."""
    reads = {**_element(ORGANIZATION, qualifiedName="Organization::Coco"), **_element(CAPABILITY, qualifiedName="BusinessCapability::Sales")}
    wire = await H.run_document(monkeypatch, f"""## Classify Digital Resource Origin

### Target Element
{TARGET}

### Organization
{ORGANIZATION}

### Business Capability
{CAPABILITY}
""", names=(TARGET, ORGANIZATION, CAPABILITY), reads=reads)
    assert wire.results[0]["status"] == "success", wire.results[0]["message"]
    (write,) = wire.writes
    assert write["body"]["properties"] == {"class": "DigitalResourceOriginProperties", "organization": "Organization::Coco",
                                           "businessCapability": "BusinessCapability::Sales"}


async def test_an_origin_without_a_qualified_name_is_refused(monkeypatch):
    wire = await H.run_document(monkeypatch, f"""## Classify Digital Resource Origin

### Target Element
{TARGET}

### Organization
{ORGANIZATION}
""", names=(TARGET, ORGANIZATION), reads=_element(ORGANIZATION, displayName="Coco"))
    assert wire.results[0]["status"] == "failure" and "qualifiedName" in wire.results[0]["message"]
    assert wire.writes == []


async def test_something_else_with_the_organizations_name_is_not_taken_for_it(monkeypatch):
    wire = await H.run_document(monkeypatch, f"""## Classify Digital Resource Origin

### Target Element
{TARGET}

### Organization
{ORGANIZATION}
""", names=(TARGET, ORGANIZATION), reads=_element(ORGANIZATION, kind="Glossary", qualifiedName="Glossary::Coco"))
    (write,) = wire.writes
    assert write["body"]["properties"]["organization"] == ORGANIZATION


async def test_a_name_that_several_elements_have_is_refused(monkeypatch):
    text = f"## Classify Digital Resource Origin\n\n### Target Element\n{TARGET}\n\n### Organization\n{ORGANIZATION}\n"
    from md_processing.v2.curation import CurationClassifyProcessor
    apply = CurationClassifyProcessor.apply_changes

    async def ambiguous_then_apply(self):     # what resolve_element_guid notes when Egeria says the name is not unique
        self.__dict__.setdefault("_lookups_ambiguous", set()).add(ORGANIZATION)
        return await apply(self)
    monkeypatch.setattr(CurationClassifyProcessor, "apply_changes", ambiguous_then_apply)
    wire = await H.run_document(monkeypatch, text, names=(TARGET,))
    assert wire.results[0]["status"] == "failure" and "More than one element" in wire.results[0]["message"]
    assert wire.writes == []
