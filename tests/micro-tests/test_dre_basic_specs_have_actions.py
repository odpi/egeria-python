# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""View Report refuses a report spec without an action ("does not have an action"). Every generated DrE spec has
one, except the two whose command makes a type definition (Create Type Def / Create Enum Def): a type definition is
not a metadata element, so no element search finds it. No live server."""
import pytest

from pyegeria.view.base_report_formats import get_report_registry
from pyegeria.view.microflow import find_method_allowed

NOT_ELEMENTS = {"Type-Def", "Enum-Def"}

GENERIC = "ClassificationExplorer.find_elements_by_property_value"


def _dre_specs():
    return {label: spec for label, spec in get_report_registry().items()
            if label.endswith(("-DrE-Basic", "-DrE-Advanced"))}


def test_every_dre_spec_has_an_action_but_the_type_definitions():
    missing = sorted(label for label, spec in _dre_specs().items()
                     if spec.action is None and label.rsplit("-DrE-", 1)[0] not in NOT_ELEMENTS)
    assert not missing


@pytest.mark.parametrize("label, element_type", [
    ("ToDo", "ToDo"), ("Rating", "Rating"), ("Like", "Like"), ("Review", "Review"), ("Note", "Note"),
    ("Blog-Entry", "BlogEntry"), ("Journal-Entry", "JournalEntry"), ("Activity-Entry", "ActivityEntry"),
    ("Meeting", "Meeting"), ("Security-Finding", "SecurityFindingAnnotation"),
    ("Vulnerability-Finding", "VulnerabilityAnnotation"),
    ("Penetration-Test-Finding", "PenetrationTestFindingAnnotation"),
    ("Security-Posture-Summary", "SecurityPostureAnnotation"), ("Instance", "OpenMetadataRoot"),
    ("Dashboard-Sheet", "Dashboard"),
])
def test_the_added_actions_search_the_commands_type(label, element_type):
    registry = get_report_registry()
    for level in ("Basic", "Advanced"):
        action = registry[f"{label}-DrE-{level}"].action
        assert action is not None and action.function == GENERIC, label
        assert action.spec_params["metadata_element_type"] == element_type, label
        assert find_method_allowed(action.function) == (True, "")


def test_a_dashboard_sheet_spec_finds_only_sheets():
    action = get_report_registry()["Dashboard-Sheet-DrE-Basic"].action
    assert action.spec_params["qualified_name_prefix"] == "Dashboard::"
