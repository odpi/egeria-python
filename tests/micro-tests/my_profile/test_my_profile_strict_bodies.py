# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
# Author: Dan Wolfson
"""My Profile's create bodies send only properties their class declares.

Strict Egeria (odpi/egeria 298e4ec1) refuses a property its class doesn't declare (OPEN-METADATA-400-028). Each
body below is built by the real handler with a mocked client, and its keys are checked against the generated
declared-key table (PROPERTIES_CLASS_FIELDS, the same source Dr.Egeria's filter uses). No live server.
"""
from unittest.mock import MagicMock, patch

import pytest

from md_processing.md_processing_utils.properties_class_fields import PROPERTIES_CLASS_FIELDS
from test_bookmarks_handler import DummyApp as BookmarksApp
from test_network_handler import DummyApp as NetworkApp
from test_project_handler import DummyApp as ProjectsApp


def _undeclared(properties: dict) -> list:
    declared = set(PROPERTIES_CLASS_FIELDS[properties["class"]][1])
    return sorted(k for k in properties if k != "class" and k not in declared)


def test_project_create_body():
    with patch("project_handler.Egeria") as egeria:
        client = egeria.return_value
        client.__create_qualified_name__ = MagicMock(side_effect=lambda type_name, name: f"{type_name}::{name}")
        client.get_element_by_unique_name.return_value = "No elements found"
        client.create_project.return_value = "new-proj-guid"
        ProjectsApp().create_project("Trial", "A trial", "Its mission", "Leader", "Project")
        properties = client.create_project.call_args.kwargs["body"]["properties"]
    assert properties["class"] == "ProjectProperties"
    assert _undeclared(properties) == []


def test_bookmarks_collection_parent_relationship_body():
    with patch("bookmarks_handler.Egeria") as egeria:
        client = egeria.return_value
        client.get_element_by_unique_name.return_value = "No elements found"
        client.create_collection.return_value = "new-coll-guid"
        BookmarksApp().add_my_bookmark("asset-1")
        body = client.create_collection.call_args.kwargs["body"]
    for properties in (body["parentRelationshipProperties"], body["properties"]):
        assert _undeclared(properties) == [], properties["class"]


@pytest.mark.parametrize("nickname", ["Tan", ""], ids=["nickname", "no-nickname"])
def test_peer_link_body(nickname):
    with patch("network_handler.Egeria") as egeria:
        client = egeria.return_value
        NetworkApp().link_peer("tanya-guid", nickname, "Met at the summit")
        properties = client.link_peer_person.call_args.args[2]["properties"]
    assert properties["class"] == "PeerProperties"
    assert _undeclared(properties) == []
