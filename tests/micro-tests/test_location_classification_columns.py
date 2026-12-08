# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""The Location report specs show a location's Fixed, Cyber and Secure Location classifications, and the
Classifications column lists them. An Egeria 6 header keeps them in its locationKinds list slot, not in the
location's properties nor in a `classifications` list. No live server."""
import copy

import pytest

from pyegeria.omvs.location_arena import LocationArena
from pyegeria.view.base_report_formats import get_report_registry, select_report_format
from pyegeria.view.output_formatter import _header_classifications, populate_common_columns

CLASS_COLUMNS = {
    "fixed_location_coordinates": "class:FixedLocation.coordinates",
    "fixed_location_map_projection": "class:FixedLocation.mapProjection",
    "fixed_location_postal_address": "class:FixedLocation.postalAddress",
    "fixed_location_time_zone": "class:FixedLocation.timeZone",
    "cyber_location_network_address": "class:CyberLocation.networkAddress",
    "secure_location_description": "class:SecureLocation.description",
    "secure_location_level": "class:SecureLocation.level",
}


def _location(kinds=None):
    """A location as Egeria 6 returns it (named classification slots; location classifications in locationKinds)."""
    header = {"guid": "1oc00000-0000-4000-8000-000000000001", "type": {"typeName": "Location"},
              "origin": {}, "versions": {},
              "anchor": {"classificationName": "Anchors", "classificationProperties": {}}}
    if kinds is not None:
        header["locationKinds"] = kinds
    return {"elementHeader": header,
            "properties": {"qualifiedName": "Location::optsite", "displayName": "optsite"}}


ALL_THREE = [
    {"classificationName": "FixedLocation",
     "classificationProperties": {"coordinates": "51.5, -0.1", "mapProjection": "WGS84",
                                  "postalAddress": "1 High St", "timeZone": "Europe/London"}},
    {"classificationName": "CyberLocation", "classificationProperties": {"networkAddress": "10.0.0.12"}},
    {"classificationName": "SecureLocation", "classificationProperties": {"description": "Badge access",
                                                                         "level": "restricted"}},
]


def _arena(monkeypatch):
    monkeypatch.setattr(LocationArena, "check_connection", lambda self: "test")
    return LocationArena("view-server", "https://localhost:9443", "user", "pwd")


def _values(columns_struct):
    return {c["key"]: c.get("value") for c in columns_struct["formats"]["attributes"]}


def test_the_advanced_spec_reads_the_classification_columns_from_the_classifications():
    for fmt in get_report_registry()["Location-DrE-Advanced"].formats:
        sources = {c.key: c.source for c in fmt.attributes if c.key in CLASS_COLUMNS}
        assert sources == CLASS_COLUMNS


@pytest.mark.parametrize("fmt", ["DICT", "LIST", "REPORT", "MD"])
def test_the_location_extractor_fills_them(monkeypatch, fmt):
    columns = select_report_format("Location-DrE-Advanced", fmt)
    if columns is None:
        pytest.skip(f"no {fmt} format")
    values = _values(_arena(monkeypatch)._extract_location_properties(_location(ALL_THREE), copy.deepcopy(columns)))
    assert values["fixed_location_coordinates"] == "51.5, -0.1"
    assert values["fixed_location_map_projection"] == "WGS84"
    assert values["fixed_location_postal_address"] == "1 High St"
    assert values["fixed_location_time_zone"] == "Europe/London"
    assert values["cyber_location_network_address"] == "10.0.0.12"
    assert values["secure_location_description"] == "Badge access"
    assert values["secure_location_level"] == "restricted"
    assert values["classifications"] == "Anchors, FixedLocation, CyberLocation, SecureLocation"
    assert values["display_name"] == "optsite"


def test_a_location_without_them_shows_blank_not_none(monkeypatch):
    columns = copy.deepcopy(select_report_format("Location-DrE-Advanced", "DICT"))
    values = _values(_arena(monkeypatch)._extract_location_properties(_location(), columns))
    for key in CLASS_COLUMNS:
        assert values[key] == "", key
    assert values["classifications"] == "Anchors"


def test_the_generic_pipeline_fills_them_too():
    columns = copy.deepcopy(select_report_format("Location-DrE-Advanced", "DICT"))
    values = _values(populate_common_columns(_location(ALL_THREE), columns))
    assert values["secure_location_level"] == "restricted"


def test_header_classifications():
    assert _header_classifications(None) == []
    assert _header_classifications({"guid": "g"}) == []
    old = {"classifications": [{"classificationName": "Confidence"}]}
    assert _header_classifications(old) == old["classifications"]        # an older header's list is used as is
    names = [c["classificationName"] for c in _header_classifications(_location(ALL_THREE)["elementHeader"])]
    assert names == ["Anchors", "FixedLocation", "CyberLocation", "SecureLocation"]


def test_the_help_file_name_has_no_colon():
    from commands.tech.generate_dr_help import get_iso8601_datetime
    stamp = get_iso8601_datetime()
    assert ":" not in stamp and len(stamp) == len("2026-12-07T201205")
