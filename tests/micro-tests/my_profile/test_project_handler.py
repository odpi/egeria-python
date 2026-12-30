"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   Unit tests for the Work with Projects mixin and screens (a user belongs to a
   project when their profile, or a role they hold, is linked to it by an
   AssignmentScope relationship; a project has a blog/note log and comments).

   Author: Peter Coldicott
"""

import copy
from unittest.mock import MagicMock, patch

import pytest
from textual.app import App
from textual.widgets import DataTable, Input, Button, Select, Static, TextArea

import project_handler
from paging_support import PagedRows
from project_handler import ProjectsMixin
from ProjectsScreen import (ProjectsScreen, ConfirmLeaveProjectScreen, CreateProjectScreen, DIRECT_LINK,
                            NOT_JOINING, PROJECT_TYPES, CREATOR_ASSIGNMENT_TYPES)
from ProjectScreen import (ProjectScreen, NewProjectBlogPostScreen, AddProjectCommentScreen)
from ProjectManageScreens import EditProjectScreen, ProjectProgressScreen, can_edit_project, today
from ProjectManageScreens import (AddProjectMemberScreen, ChangeAssignmentScreen, ConfirmRemoveMemberScreen,
                                  ConfirmDeleteProjectScreen, leaves_no_leader)
from ProjectRolesScreen import (ProjectRolesScreen, ProjectRoleFormScreen, ConfirmRoleActionScreen,
                                role_change_leaves_no_leader)
from textual.widgets import Switch, Tree
from ProjectLinksScreen import ProjectLinksScreen, AddProjectLinkScreen
from project_handler import IN_SCOPE, LIKE_EMOJI
from pyegeria import PyegeriaException, PyegeriaUnauthorizedException


def _element(guid, type_name, display_name, description=""):
    return {"elementHeader": {"guid": guid, "type": {"typeName": type_name}},
            "properties": {"displayName": display_name, "qualifiedName": f"{type_name}::{guid}",
                           "description": description}}


def _created(element, by, at):
    element["elementHeader"]["versions"] = {"createdBy": by, "createTime": at}
    return element


def _scope(element, assignment_type):
    return {"relationshipHeader": {"guid": f"rel-{element['elementHeader']['guid']}"},
            "relationshipProperties": {"class": "AssignmentScopeProperties", "assignmentType": assignment_type},
            "relatedElement": element}


ROLE_PERFORMERS: dict[str, dict] = {}


def _role(guid, type_name, display_name, people):
    """A role actor (whose type header lists its supertypes) appointed to the given people."""
    role = _element(guid, type_name, display_name)
    supertypes = ["ActorRole", "Actor", "Referenceable", "OpenMetadataRoot"]
    if type_name == "GovernanceRole":
        supertypes.insert(0, "PersonRole")
    role["elementHeader"]["type"]["superTypeNames"] = supertypes
    ROLE_PERFORMERS[guid] = {**role, "rolePerformers": [{"relatedElement": person} for person in people]}
    return role


CLINICAL_TRIAL = _element("ct-guid", "Project", "Cancer Clinical Trial", "Phase 3 clinical trial")
AI_PILOT = _element("ai-guid", "Campaign", "AI Pilot Campaign", "Healthcare AI research")

PROFILE = {
    "elementHeader": {"guid": "profile-guid"},
    "assignmentScope": [
        _scope(CLINICAL_TRIAL, "Contributor"),
        _scope(_element("comm-guid", "Community", "Data Science SIG"), "Member"),  # not a project
    ],
    "performsRoles": [
        {"relatedElement": _element("lead-role", "GovernanceRole", "Research Lead"),
         "nestedElements": [_scope(AI_PILOT, "Leader")]},
        {"relatedElement": _element("champ-role", "GovernanceRole", "Trial Champion"),
         "nestedElements": [_scope(AI_PILOT, "Contributor"),
                            _scope(_element("loc-guid", "Location", "London"), None)]},
        {"relatedElement": _element("tester-role", "PersonRole", "Tester")},
    ],
}


class DummyApp(ProjectsMixin):
    def __init__(self):
        self.view_server = "qs-view-server"
        self.platform_url = "https://127.0.0.1:9443"
        self.user_name = "garygeeke"
        self.user_password = "secret"
        self.user_GUID = "profile-guid"
        self.notices = []
        self.pushed = []

    def log(self, *args, **kwargs):
        pass

    def notify(self, message, **kwargs):
        self.notices.append((message, kwargs.get("severity")))

    def push_screen(self, screen, callback=None):
        self.pushed.append((screen, callback))

    def add_element_comment(self, element_guid: str, text: str, comment_type: str) -> bool:
        return True


@pytest.fixture
def client():
    with patch("project_handler.Egeria") as mock_egeria:
        mock_egeria.return_value.__create_qualified_name__ = MagicMock(
            side_effect=lambda type_name, name: f"{type_name}::{name.replace(' ', '-')}")
        mock_egeria.return_value.get_element_by_unique_name.return_value = "No elements found"
        yield mock_egeria.return_value


class TestProjectsMixin:
    def test_list_merges_direct_and_role_memberships(self, client):
        client.get_my_profile.return_value = PROFILE
        app = DummyApp()
        projects = app.list_my_projects()

        assert len(projects) == 2
        # AI Pilot campaign (alphabetical first)
        assert projects[0][0] == "AI Pilot Campaign"
        assert projects[0][1] == "Leader, Contributor"
        assert projects[0][2] == "Role: Research Lead; Role: Trial Champion"
        assert projects[0][3] == "Healthcare AI research"
        assert projects[0][4] == "ai-guid"

        # Cancer Clinical Trial (direct)
        assert projects[1][0] == "Cancer Clinical Trial"
        assert projects[1][1] == "Contributor"
        assert projects[1][2] == DIRECT_LINK
        assert projects[1][3] == "Phase 3 clinical trial"
        assert projects[1][4] == "ct-guid"

    def test_list_handles_empty_or_failed_profile(self, client):
        app = DummyApp()
        client.get_my_profile.return_value = {}
        assert app.list_my_projects() == []

        client.get_my_profile.side_effect = PyegeriaException("Server error")
        assert app.list_my_projects() is None
        assert any("Could not retrieve your projects" in n[0] for n in app.notices)

    def test_search_projects(self, client):
        app = DummyApp()
        client.find_projects.return_value = [
            _element("proj-1", "Project", "Alpha Project", "Alpha description"),
            _element("proj-2", "Project", "Beta Project", "Beta description"),
        ]
        results = app.search_projects("Project")
        # Anywhere in the name, not only at the start (Egeria's default)
        assert client.find_projects.call_args.kwargs["starts_with"] is False
        assert len(results) == 2
        assert results[0][0] == "Alpha Project"
        assert results[0][1] == "Alpha description"
        assert results[0][3] == "proj-1"

    def test_search_projects_failure(self, client):
        app = DummyApp()
        client.find_projects.side_effect = PyegeriaException("Network Error")
        assert app.search_projects("Project") is None
        assert any("Searching for projects failed" in n[0] for n in app.notices)

    def test_get_project_members(self, client):
        app = DummyApp()
        client.get_project_by_guid.return_value = {
            "elementHeader": {"guid": "proj-1"},
            "assignedActors": [
                {"relatedElement": _element("user-1", "Person", "Gary Geeke"),
                 "relationshipProperties": {"assignmentType": "Leader"}},
            ],
            "projectTeam": [
                {"relatedElement": _element("user-2", "Person", "Callie Quartile"),
                 "relationshipProperties": {"assignmentType": "Contributor"}},
            ],
        }
        members = app.get_project_members("proj-1")
        assert len(members) == 2
        assert members[0][0] == "Callie Quartile"
        assert members[0][1] == "Contributor"
        assert members[0][2] == "Direct"
        assert members[1][0] == "Gary Geeke"
        assert members[1][1] == "Leader"

    def test_get_project_resources(self, client):
        app = DummyApp()
        client.get_project_by_guid.return_value = {
            "elementHeader": {"guid": "proj-1"},
            "resourceList": [
                {"relatedElement": _element("res-1", "DataSet", "Patient Cohort Data"),
                 "relationshipProperties": {"resourceUse": "Primary Assay"}},
            ],
            "relevantToScopes": [
                {"relatedElement": _element("res-2", "DigitalProduct", "Clinical Trial Product"),
                 "relationshipProperties": {}},
            ],
        }
        resources = app.get_project_resources("proj-1")
        # linked projects are read by get_project_links, not listed as resources
        assert client.get_project_by_guid.call_args.kwargs["include_only_relationships"] == ["ResourceList",
                                                                                             "ScopedBy"]
        assert len(resources) == 2
        assert resources[0][0] == "Clinical Trial Product"
        assert resources[0][1] == "DigitalProduct"
        assert resources[0][2] == IN_SCOPE
        assert resources[1][0] == "Patient Cohort Data"
        assert resources[1][2] == "Resource: Primary Assay"

    def test_get_project_blog_posts(self, client):
        app = DummyApp()
        client.get_attached_note_logs.return_value = [
            _element("log-1", "NoteLog", "Project Blog")
        ]
        post_elem = _created(_element("post-1", "BlogEntry", "Milestone 1 Reached", "Completed initial assay"),
                             "garygeeke", "2026-11-18T08:00:00.000+00:00")
        client.get_notes_for_note_log.return_value = [post_elem]

        posts = app.get_project_blog_posts("proj-1")
        assert len(posts) == 1
        assert posts[0][0] == "Milestone 1 Reached"
        assert posts[0][1] == "garygeeke"
        assert posts[0][2] == "2026-11-18 08:00"
        assert posts[0][3] == "Completed initial assay"
        assert posts[0][4] == "post-1"

    def test_add_project_blog_post(self, client):
        app = DummyApp()
        client.get_attached_note_logs.return_value = [
            _element("log-1", "NoteLog", "Project Blog")
        ]
        client.get_element_by_unique_name.return_value = {
            "elementHeader": {"guid": "log-1", "type": {"typeName": "NoteLog"}}
        }
        client.create_note.return_value = "post-new-guid"

        success = app.add_project_blog_post("proj-1", "Cancer Trial", "Assay Complete", "Full report attached")
        assert success is True
        assert any("Your post 'Assay Complete' has been added" in n[0] for n in app.notices)

    def test_get_and_add_project_comments(self, client):
        app = DummyApp()
        comment_elem = _created(_element("comm-1", "Comment", "Review", "Looks good"),
                                "tessatube", "2026-11-18T08:15:00.000+00:00")
        comment_elem["properties"]["commentType"] = "STANDARD_COMMENT"
        client.get_attached_comments.return_value = [comment_elem]

        comments = app.get_project_comments("proj-1")
        assert len(comments) == 1
        assert comments[0][0] == "Looks good"
        assert comments[0][2] == "tessatube"

        client.add_comment_to_element.return_value = "comm-2-guid"
        assert app.add_project_comment("proj-1", "Great progress", "QUESTION") is True

    def test_create_project(self, client):
        app = DummyApp()
        client.get_element_by_unique_name.return_value = "No elements found"
        client.create_project.return_value = "new-proj-guid"
        client.link_assignment_scope.return_value = "rel-guid"

        guid = app.create_project("New Trial", "Trial Description", "Goal 1", "Leader", "Project")
        assert guid == "new-proj-guid"
        assert getattr(app, "projects_changed", False) is True
        properties = client.create_project.call_args.kwargs["body"]["properties"]
        assert properties["mission"] == "Goal 1" and "plannedResults" not in properties

    def test_create_project_kind_is_a_classification(self, client):
        # Egeria refuses StudyProject, Campaign, Task... as a typeName: they classify a Project
        client.get_element_by_unique_name.return_value = "No elements found"
        client.create_project.return_value = "new-proj-guid"
        DummyApp().create_project("Study", "Desc", "", "", "StudyProject")
        body = client.create_project.call_args.kwargs["body"]
        assert body["properties"]["typeName"] == "Project"
        assert body["initialClassifications"] == {"StudyProject": {"class": "StudyProjectProperties"}}

        DummyApp().create_project("Plain", "Desc", "", "", "Project")
        assert "initialClassifications" not in client.create_project.call_args.kwargs["body"]

    def test_create_project_without_mission_sends_none(self, client):
        client.create_project.return_value = "new-proj-guid"
        DummyApp().create_project("New Trial", "Trial Description", "", "", "Project")
        assert "mission" not in client.create_project.call_args.kwargs["body"]["properties"]

    def test_get_project_details(self, client):
        project = _element("proj-1", "Project", "Alpha", "Alpha description")
        project["properties"].update({"projectStatus": "Active", "priority": 2,
                                      "plannedStartDate": "2026-12-17T00:00:00.000+00:00"})
        project["elementHeader"]["projectKinds"] = [
            {"classificationName": "Campaign", "type": {"typeName": "Campaign", "superTypeNames": ["ProjectKind"]}}]
        client.get_project_by_guid.return_value = project
        details = DummyApp().get_project_details("proj-1")
        assert details["kind"] == "Campaign"
        assert details["projectStatus"] == "Active" and details["priority"] == 2
        assert details["projectHealth"] == ""                     # unset keys are ""
        assert details["properties"]["qualifiedName"] == "Project::proj-1"

        del project["elementHeader"]["projectKinds"]
        assert DummyApp().get_project_details("proj-1")["kind"] == "Project"

    def test_get_project_details_failure(self, client):
        client.get_project_by_guid.side_effect = PyegeriaException("boom")
        app = DummyApp()
        assert app.get_project_details("proj-1") is None
        assert app.notices[-1][1] == "error"

        client.get_project_by_guid.side_effect = None
        client.get_project_by_guid.return_value = "No elements found"
        assert app.get_project_details("proj-1") is None

    def test_get_project_valid_values(self, client):
        client.get_valid_metadata_values.side_effect = lambda name, type_name: {
            "projectStatus": [{"preferredValue": "Completed", "ordinal": 0}, {"preferredValue": "Proposed", "ordinal": 0},
                              {"preferredValue": "Retired", "ordinal": 0, "isDeprecated": True}],
            "projectPhase": [],
            "projectHealth": [{"preferredValue": "At Risk", "ordinal": 2}, {"preferredValue": "On Track", "ordinal": 1}],
        }[name]
        app = DummyApp()
        values = app.get_project_valid_values()
        # equal ordinals keep the lifecycle order of the defaults; deprecated values are left out
        assert values["projectStatus"] == ["Proposed", "Completed"]
        assert values["projectPhase"] == project_handler.DEFAULT_VALID_VALUES["projectPhase"]
        assert values["projectHealth"] == ["On Track", "At Risk"]
        app.get_project_valid_values()
        assert client.get_valid_metadata_values.call_count == 3   # read once per session

    def test_get_project_valid_values_falls_back_and_retries(self, client):
        client.get_valid_metadata_values.side_effect = PyegeriaException("boom")
        app = DummyApp()
        assert app.get_project_valid_values() == project_handler.DEFAULT_VALID_VALUES
        app.get_project_valid_values()
        assert client.get_valid_metadata_values.call_count == 6   # a failed read isn't cached

    @staticmethod
    def _details(**extra):
        properties = {"class": "ProjectProperties", "typeName": "Project", "qualifiedName": "Project::alpha",
                      "displayName": "Alpha", "description": "Old", "mission": "Win", "url": "https://x"}
        details = {key: properties.get(key, "") for key in project_handler.PROJECT_DETAIL_KEYS}
        details.update({"kind": "Project", "properties": properties}, **extra)
        return details

    def test_update_project_details_merge(self, client):
        app = DummyApp()
        assert app.update_project_details("proj-1", self._details(),
                                          {"description": "New", "projectStatus": "Active", "mission": "Win"}) is True
        body = client.update_project.call_args.kwargs["body"]
        assert body["mergeUpdate"] is True
        # only what changed is sent, with the class, type and qualified name
        assert body["properties"] == {"class": "ProjectProperties", "typeName": "Project",
                                      "qualifiedName": "Project::alpha", "description": "New",
                                      "projectStatus": "Active"}
        assert app.projects_changed is True

    def test_update_project_details_clearing_replaces_everything(self, client):
        DummyApp().update_project_details("proj-1", self._details(), {"mission": "", "description": "New"})
        body = client.update_project.call_args.kwargs["body"]
        assert body["mergeUpdate"] is False
        properties = body["properties"]
        assert "mission" not in properties
        assert properties["description"] == "New"
        assert properties["url"] == "https://x"                   # a property the form doesn't show is kept

    def test_update_project_details_nothing_changed(self, client):
        app = DummyApp()
        assert app.update_project_details("proj-1", self._details(), {"description": "Old", "scope": ""}) is True
        client.update_project.assert_not_called()
        assert app.notices[-1][0] == "Nothing was changed"

    def test_update_project_details_changes_kind(self, client):
        DummyApp().update_project_details("proj-1", self._details(kind="Task"), {}, kind="StudyProject")
        client.update_project.assert_not_called()
        client.clear_project_as_task.assert_called_once_with("proj-1")
        client.set_project_as_study_project.assert_called_once_with("proj-1")

        client.reset_mock()
        DummyApp().update_project_details("proj-1", self._details(kind="Campaign"), {}, kind="Project")
        client.clear_project_as_campaign.assert_called_once_with("proj-1")
        assert not [c for c in client.method_calls if c[0].startswith("set_project_as_")]

    def test_update_project_details_failure(self, client):
        client.update_project.side_effect = PyegeriaException("boom")
        app = DummyApp()
        assert app.update_project_details("proj-1", self._details(), {"description": "New"}) is False
        assert app.notices[-1][1] == "error"
        assert not getattr(app, "projects_changed", False)

    def test_progress_title_and_text(self):
        assert project_handler.progress_title("2026-12-17", {"projectStatus": "Active", "projectPhase": "",
                                                             "projectHealth": "At Risk"}) \
            == "Progress 2026-12-17: Active, At Risk"
        assert project_handler.progress_title("2026-12-17", {}) == "Progress 2026-12-17"
        current = {"projectHealth": "On Track", "actualStartDate": ""}
        text = project_handler.progress_text("Vendor late", current,
                                             {"projectHealth": "At Risk", "actualStartDate": "2026-12-17"})
        assert text == ("Vendor late\n\nChanges:\nHealth: On Track -> At Risk\n"
                        "Actual Start: not set -> 2026-12-17")
        assert project_handler.progress_text("Just a note", current, {}) == "Just a note"
        assert project_handler.progress_text("", {"actualStartDate": "2026-01-02T00:00:00.000+00:00"},
                                             {"actualStartDate": "2026-12-17"}) \
            == "Changes:\nActual Start: 2026-01-02 -> 2026-12-17"

    def test_record_project_progress(self, client):
        client.get_element_by_unique_name.return_value = {"elementHeader": {"guid": "log-guid"}}
        client.create_note.return_value = "note-guid"
        app = DummyApp()
        with patch.object(project_handler, "by_unique_name",
                          return_value=MagicMock(found=True, guid="log-guid")):
            assert app.record_project_progress("proj-1", "Alpha", self._details(projectStatus="Active"),
                                               {"projectHealth": "At Risk"}, "Late") is True
        body = client.update_project.call_args.kwargs["body"]
        assert body["mergeUpdate"] is True and body["properties"]["projectHealth"] == "At Risk"
        post = client.create_note.call_args.kwargs["body"]
        assert post["displayName"].endswith(": Active, At Risk")
        assert post["description"] == "Late\n\nChanges:\nHealth: not set -> At Risk"
        # one message for the whole thing, not one per step
        assert [n for n in app.notices if n[1] == "information"] == [("Progress recorded on Alpha", "information")]
        assert app.projects_changed is True

    def test_record_project_progress_note_only(self, client):
        client.create_note.return_value = "note-guid"
        with patch.object(project_handler, "by_unique_name", return_value=MagicMock(found=True, guid="log-guid")):
            assert DummyApp().record_project_progress("proj-1", "Alpha", self._details(), {}, "Note") is True
        client.update_project.assert_not_called()
        assert client.create_note.call_args.kwargs["body"]["description"] == "Note"

    def test_record_project_progress_update_fails_posts_nothing(self, client):
        client.update_project.side_effect = PyegeriaException("boom")
        app = DummyApp()
        assert app.record_project_progress("proj-1", "Alpha", self._details(), {"projectHealth": "At Risk"},
                                           "Late") is False
        client.create_note.assert_not_called()
        assert app.notices[-1][1] == "error"

    def test_record_project_progress_post_fails(self, client):
        client.create_note.side_effect = PyegeriaException("boom")
        app = DummyApp()
        with patch.object(project_handler, "by_unique_name", return_value=MagicMock(found=True, guid="log-guid")):
            assert app.record_project_progress("proj-1", "Alpha", self._details(), {"projectHealth": "At Risk"},
                                               "Late") is False
        assert "updated, but the progress entry couldn't be posted" in app.notices[-1][0]

    def test_search_people_for_project(self, client):
        client.find_actor_profiles.return_value = [_element("e", "Person", "Erin"), _element("a", "Person", "Alice")]
        rows = DummyApp().search_people_for_project("")
        assert [r[0] for r in rows] == ["Alice", "Erin"]
        assert rows[0] == ("Alice", "Person::a", "a")
        kwargs = client.find_actor_profiles.call_args.kwargs
        assert kwargs["metadata_element_type"] == "Person" and kwargs["search_string"] == "*"

        client.find_actor_profiles.side_effect = PyegeriaException("boom")
        app = DummyApp()
        assert app.search_people_for_project("x") is None
        assert app.notices[-1][1] == "error"

    def test_add_change_and_remove_member(self, client):
        app = DummyApp()
        assert app.add_project_member("proj-1", "erin", "Erin", "Contributor") is True
        args = client.link_assignment_scope.call_args.args
        assert args[:2] == ("proj-1", "erin")
        assert args[2]["properties"]["assignmentType"] == "Contributor"
        # someone else's membership doesn't change the user's own projects
        assert not getattr(app, "projects_changed", False)

        # changing is another link: Egeria replaces the type on the one relationship
        assert app.change_member_assignment("proj-1", "erin", "Erin", "Observer") is True
        assert client.link_assignment_scope.call_args.args[2]["properties"]["assignmentType"] == "Observer"
        client.detach_assignment_scope.assert_not_called()

        assert app.remove_project_member("proj-1", "erin", "Erin") is True
        assert client.detach_assignment_scope.call_args.args[:2] == ("proj-1", "erin")
        assert app.notices[-1] == ("Erin has been removed from the project", "information")

    def test_team_change_to_self_refreshes_projects(self, client):
        app = DummyApp()
        app.remove_project_member("proj-1", app.user_GUID, "Gary")
        assert app.projects_changed is True

    def test_team_failures(self, client):
        client.link_assignment_scope.side_effect = PyegeriaException("boom")
        client.detach_assignment_scope.side_effect = PyegeriaException("boom")
        app = DummyApp()
        assert app.add_project_member("proj-1", "erin", "Erin", "Contributor") is False
        assert app.change_member_assignment("proj-1", "erin", "Erin", "Observer") is False
        assert app.remove_project_member("proj-1", "erin", "Erin") is False
        assert [n[1] for n in app.notices] == ["error"] * 3

    @staticmethod
    def _led_as(client, assignment_type, person="profile-guid"):
        client.get_project_by_guid.return_value = {
            "assignedActors": [_scope(_element(person, "Person", "Gary"), assignment_type)]}

    @pytest.mark.parametrize("assignment_type", ["Leader", "ProjectManager"])
    def test_delete_project(self, client, assignment_type):
        self._led_as(client, assignment_type)
        app = DummyApp()
        assert app.delete_project("proj-1", "Alpha") is True
        # a plain delete: Egeria deletes the anchored blog and comments with the project
        client.delete_project.assert_called_once_with("proj-1")
        assert app.projects_changed is True
        assert app.notices[-1] == ("Alpha has been deleted", "information")

    @pytest.mark.parametrize("assignment_type, person", [
        ("Contributor", "profile-guid"), ("", "profile-guid"), ("Leader", "someone-else")])
    def test_delete_project_is_for_its_leaders_only(self, client, assignment_type, person):
        self._led_as(client, assignment_type, person)
        app = DummyApp()
        assert app.delete_project("proj-1") is False
        client.delete_project.assert_not_called()
        assert app.notices == [("Only the project's leaders (Leader, ProjectManager) can delete it", "warning")]

    def test_a_leader_through_a_role_deletes_it(self, client):
        role = _role("lead-role", "PersonRole", "Lead", [_element("profile-guid", "Person", "Gary")])
        client.get_project_by_guid.return_value = {"assignedActors": [_scope(role, "Leader")]}
        client.get_actor_role_by_guid.side_effect = lambda guid, **kwargs: ROLE_PERFORMERS[guid]
        assert DummyApp().delete_project("proj-1") is True

    def test_delete_project_refused_if_its_members_cannot_be_read(self, client):
        client.get_project_by_guid.side_effect = PyegeriaException("boom")
        app = DummyApp()
        assert app.delete_project("proj-1") is False
        client.delete_project.assert_not_called()
        assert [n[1] for n in app.notices] == ["error"]

    def test_delete_project_failure(self, client):
        self._led_as(client, "Leader")
        client.delete_project.side_effect = PyegeriaException("boom")
        app = DummyApp()
        assert app.delete_project("proj-1", "Alpha") is False
        assert app.notices[-1][1] == "error"
        assert not getattr(app, "projects_changed", False)

    def test_get_project_roles(self, client):
        role = _role("r1", "PersonRole", "Data Engineer", [])
        shared = _role("r2", "GovernanceRole", "Steward", [])
        client.get_project_by_guid.return_value = {
            "assignedActors": [_scope(role, "Contributor"), _scope(shared, "Observer"),
                               _scope(_element("g", "Person", "Gary"), "Leader")]}
        anchored = {**role, "rolePerformers": [{"relatedElement": _element("e", "Person", "Erin")}]}
        anchored["elementHeader"] = {**role["elementHeader"],
                                     "anchor": {"classificationProperties": {"anchorGUID": "proj-1"}}}
        client.get_actor_role_by_guid.side_effect = lambda guid, **kw: anchored if guid == "r1" else shared
        roles = DummyApp().get_project_roles("proj-1")
        assert [(r["name"], r["assignment_type"], r["project_role"]) for r in roles] == [
            ("Data Engineer", "Contributor", True), ("Steward", "Observer", False)]
        assert roles[0]["holders"] == [("Erin", "Person::e", "e")]

    def test_get_project_roles_failure(self, client):
        client.get_project_by_guid.side_effect = PyegeriaException("boom")
        app = DummyApp()
        assert app.get_project_roles("proj-1") is None
        assert app.notices[-1][1] == "error"

    def test_create_project_role(self, client):
        client.create_actor_role.return_value = "r-new"
        app = DummyApp()
        assert app.create_project_role("proj-1", "Data Engineer", "Pipelines", "Contributor") == "r-new"
        body = client.create_actor_role.call_args.kwargs["body"]
        # anchored to the project, so it is deleted with it
        assert body["anchorGUID"] == "proj-1" and body["isOwnAnchor"] is False
        assert body["properties"]["qualifiedName"] == "PersonRole::proj-1::Data Engineer"
        assert body["properties"]["typeName"] == "PersonRole"
        args = client.link_assignment_scope.call_args.args
        assert args[:2] == ("proj-1", "r-new") and args[2]["properties"]["assignmentType"] == "Contributor"

    def test_create_project_role_duplicate(self, client):
        app = DummyApp()
        with patch.object(project_handler, "by_unique_name", return_value=MagicMock(found=True)):
            assert app.create_project_role("proj-1", "Data Engineer", "", "Contributor") is None
        client.create_actor_role.assert_not_called()
        assert "already has a role" in app.notices[-1][0]

    def test_create_project_role_link_fails_deletes_it(self, client):
        client.create_actor_role.return_value = "r-new"
        client.link_assignment_scope.side_effect = PyegeriaException("boom")
        app = DummyApp()
        assert app.create_project_role("proj-1", "Data Engineer", "", "Contributor") is None
        client.delete_actor_role.assert_called_once_with("r-new")
        assert app.notices[-1][1] == "error"

    @staticmethod
    def _project_role(**extra):
        role = {"guid": "r1", "name": "Data Engineer", "description": "Pipelines", "type": "PersonRole",
                "qualified_name": "PersonRole::proj-1::Data Engineer", "assignment_type": "Contributor",
                "project_role": True, "holders": [("Erin", "Person::e", "e")]}
        role.update(extra)
        return role

    def test_update_project_role(self, client):
        app = DummyApp()
        assert app.update_project_role("proj-1", self._project_role(), "Lead Engineer", "Pipelines",
                                       "ProjectManager") is True
        properties = client.update_actor_role.call_args.kwargs["body"]["properties"]
        assert properties["displayName"] == "Lead Engineer" and "description" not in properties
        assert client.link_assignment_scope.call_args.args[2]["properties"]["assignmentType"] == "ProjectManager"

        client.reset_mock()
        app.update_project_role("proj-1", self._project_role(), "Data Engineer", "Pipelines", "Contributor")
        client.update_actor_role.assert_not_called()
        client.link_assignment_scope.assert_not_called()

    def test_role_calls(self, client):
        app = DummyApp()
        role = self._project_role()
        assert app.delete_project_role(role) is True
        client.delete_actor_role.assert_called_once_with("r1")
        assert app.unlink_project_role("proj-1", role) is True
        assert client.detach_assignment_scope.call_args.args[:2] == ("proj-1", "r1")
        assert app.appoint_to_role(role, "p", "Peter") is True
        assert client.link_person_role_to_profile.call_args.args[:2] == ("r1", "p")
        assert app.end_role_appointment(role, "e", "Erin") is True
        assert client.detach_person_role_from_profile.call_args.args[:2] == ("r1", "e")
        assert not getattr(app, "projects_changed", False)    # none of these touched the user

        app.appoint_to_role(role, app.user_GUID, "Gary")
        assert app.projects_changed is True

    def test_role_call_failure(self, client):
        client.delete_actor_role.side_effect = PyegeriaException("boom")
        app = DummyApp()
        assert app.delete_project_role(self._project_role()) is False
        assert app.notices[-1][1] == "error"

    def test_join_and_leave_project(self, client):
        app = DummyApp()
        client.link_assignment_scope.return_value = "rel-guid"
        assert app.join_project("proj-1", "Contributor") is True
        assert getattr(app, "projects_changed", False) is True

        client.detach_assignment_scope.return_value = None
        assert app.leave_project("proj-1") is True
        assert any("You have left the project" in n[0] for n in app.notices)


ALL_PROJECTS = [
    ("Alpha Project", "Alpha description", "Project::alpha", "proj-1"),
    ("Beta Project", "Beta description", "Project::beta", "proj-2"),
    ("Privacy Review", "Privacy project", "Project::privacy", "proj-3"),
]
MY_PROJECT_ROWS = [
    ("Alpha Project", "Leader", DIRECT_LINK, "Alpha description", "proj-1"),
    ("Beta Project", "Contributor", "Role: Lead", "Beta description", "proj-2"),
]



def _link_row(guid, name, kind="Project", status="", health="", label="", description=""):
    return {"guid": guid, "name": name, "kind": kind, "status": status, "health": health, "label": label,
            "description": description}


# Test Project (proj-1) is part of Programme, has sub-projects Sub A (with Sub-sub below it, which the user may
# not read) and Sub B, and depends on Data Platform, which depends back on Test Project (a loop).
LINK_GRAPH = {
    "proj-1": {"name": "Test Project", "parents": [_link_row("prog", "Programme", kind="Campaign")],
               "children": [_link_row("sub-b", "Sub B", kind="Task"), _link_row("sub-a", "Sub A", status="Active")],
               "depends_on": [_link_row("dep", "Data Platform", label="data feed", description="Needs its pipelines")]},
    "prog": {"name": "Programme"},
    "sub-a": {"name": "Sub A", "children": [_link_row("sub-sub", "Sub-sub")]},
    "sub-sub": "refused",
    "dep": {"name": "Data Platform", "depends_on": [_link_row("proj-1", "Test Project")]},
}

class ProjectsHostApp(App):
    def __init__(self, rows=(), focus_search=False):
        super().__init__()
        self.rows = list(rows)
        self.focus_search = focus_search
        self.join_project = MagicMock(side_effect=self._join)
        self.leave_project = MagicMock(side_effect=self._leave)
        self.search_projects = MagicMock(return_value=list(ALL_PROJECTS))
        self.get_project_members = MagicMock(return_value=[("Gary", "Contributor", "Direct", "Person::g", "g")])
        self.posts = [("Second", "erin", "2026-10-20 13:27", "Again", "p2"),
                      ("First", "gary", "2026-10-01 09:00", "Hello", "p1")]
        self.comments = [("Why?", "Question", "gary", "2026-10-01 09:00", "c1")]
        self.get_project_blog_posts = MagicMock(side_effect=lambda guid: list(self.posts))
        self.get_project_comments = MagicMock(side_effect=lambda guid: list(self.comments))
        self.add_project_blog_post = MagicMock(side_effect=self._post)
        self.add_project_comment = MagicMock(side_effect=self._comment)
        self.create_project = MagicMock(side_effect=self._create)
        self.user_GUID = "g"
        self.resources = [("Software Servers", "DigitalProduct", IN_SCOPE, "Servers", "r1"),
                          ("Runbook", "ExternalReference", "Resource: Guidance", "How to", "r2")]
        self.get_project_resources = MagicMock(side_effect=lambda guid: list(self.resources))
        self.details = {key: "" for key in project_handler.PROJECT_DETAIL_KEYS}
        self.details.update({"displayName": "Test Project", "description": "About it", "kind": "Campaign",
                             "projectStatus": "Active", "plannedStartDate": "2026-12-17T00:00:00.000+00:00",
                             "properties": {}})
        self.get_project_details = MagicMock(side_effect=lambda guid: dict(self.details))
        self.get_project_valid_values = MagicMock(return_value=dict(project_handler.DEFAULT_VALID_VALUES))
        self.update_project_details = MagicMock(side_effect=self._update)
        self.record_project_progress = MagicMock(side_effect=self._progress)
        self.people = [("Erin Overview", "Person::erin", "e"), ("Gary", "Person::g", "g"),
                       ("Peter Profile", "Person::peter", "p")]
        self.search_people_for_project = MagicMock(side_effect=lambda search: list(self.people))
        self.add_project_member = MagicMock(side_effect=self._add_member)
        self.change_member_assignment = MagicMock(side_effect=self._change_member)
        self.remove_project_member = MagicMock(side_effect=self._remove_member)
        self.delete_project = MagicMock(return_value=True)
        self.roles = [
            {"guid": "r1", "name": "Data Engineer", "description": "Pipelines", "type": "PersonRole",
             "qualified_name": "PersonRole::proj-1::Data Engineer", "assignment_type": "Contributor",
             "project_role": True, "holders": [("Erin Overview", "Person::e", "e")]},
            {"guid": "r2", "name": "Shared Steward", "description": "", "type": "PersonRole", "qualified_name": "",
             "assignment_type": "Observer", "project_role": False, "holders": [("Tessa", "Person::t", "t")]},
        ]
        self.get_project_roles = MagicMock(side_effect=lambda guid: [dict(r) for r in self.roles])
        self.create_project_role = MagicMock(side_effect=self._create_role)
        self.update_project_role = MagicMock(return_value=True)
        self.delete_project_role = MagicMock(side_effect=lambda role: self._drop_role(role["guid"]))
        self.unlink_project_role = MagicMock(side_effect=lambda guid, role: self._drop_role(role["guid"]))
        self.appoint_to_role = MagicMock(return_value=True)
        self.end_role_appointment = MagicMock(return_value=True)
        self.link_graph = copy.deepcopy(LINK_GRAPH)
        self.get_project_links = MagicMock(side_effect=self._links)
        self.add_project_link = MagicMock(side_effect=self._add_link)
        self.remove_project_link = MagicMock(side_effect=self._remove_link)
        self.dismissed = None

    def _add_link(self, guid, name, direction, other_guid, other_name, label="", description=""):
        self.link_graph.setdefault(guid, {"name": name}).setdefault(direction, []).append(
            _link_row(other_guid, other_name, label=label, description=description))
        return True

    def _remove_link(self, guid, name, direction, other_guid, other_name):
        node = self.link_graph[guid]
        node[direction] = [r for r in node.get(direction, []) if r["guid"] != other_guid]
        return True

    def _links(self, guid, directions=tuple(project_handler.PROJECT_LINK_DIRECTIONS)):
        node = self.link_graph.get(guid, {})
        if node == "refused":
            return {"permitted": False, "reason": f"OPEN-METADATA-SECURITY-403-020 not authorized to Read {guid}"}
        return {"permitted": True, "name": node.get("name", guid), "status": "Active", "health": "On Track",
                "kind": "Project", "links": {d: [dict(r) for r in node.get(d, [])] for d in directions}}

    def _create_role(self, guid, name, description, assignment_type):
        self.roles.append({"guid": "r-new", "name": name, "description": description, "type": "PersonRole",
                           "qualified_name": "", "assignment_type": assignment_type, "project_role": True,
                           "holders": []})
        return "r-new"

    def _drop_role(self, role_guid):
        self.roles = [r for r in self.roles if r["guid"] != role_guid]
        return True

    def _members(self):
        return self.get_project_members.return_value

    def _add_member(self, guid, person_guid, name, assignment_type):
        self.get_project_members.return_value = self._members() + [
            (name, assignment_type, "Direct", f"Person::{person_guid}", person_guid)]
        return True

    def _change_member(self, guid, person_guid, name, assignment_type):
        self.get_project_members.return_value = [
            (r[0], assignment_type, *r[2:]) if r[4] == person_guid else r for r in self._members()]
        return True

    def _remove_member(self, guid, person_guid, name):
        self.get_project_members.return_value = [r for r in self._members() if r[4] != person_guid]
        return True

    def _progress(self, guid, name, details, changes, note):
        self.details.update(changes)
        self.posts.insert(0, ("Progress", "garygeeke", "2026-12-17 12:00", note, "p-progress"))
        return True

    def _update(self, guid, details, changes, kind=None):
        self.details.update(changes)
        if kind:
            self.details["kind"] = kind
        return True

    def _create(self, name, description, mission, assignment_type, project_type="Project"):
        self.search_projects.return_value.append((name, description, f"Project::{name}", "new-guid"))
        if assignment_type:
            self.rows.append((name, assignment_type, DIRECT_LINK, description, "new-guid"))
        return "new-guid"

    def _post(self, guid, name, title, text):
        self.posts.insert(0, (title, "garygeeke", "2026-10-28 12:00", text, "p-new"))
        return True

    def _comment(self, guid, text, comment_type):
        self.comments.insert(0, (text, comment_type, "garygeeke", "2026-10-28 12:00", "c-new"))
        return True

    def _join(self, guid, assignment_type="Contributor"):
        name = next(r[0] for r in ALL_PROJECTS if r[3] == guid)
        self.rows.append((name, assignment_type, DIRECT_LINK, "", guid))
        return True

    def _leave(self, guid):
        self.rows = [r for r in self.rows if r[4] != guid]
        return True

    def list_my_projects(self):
        return list(self.rows)

    async def on_mount(self):
        self.screen_under_test = ProjectsScreen(list(self.rows), focus_search=self.focus_search)
        await self.push_screen(self.screen_under_test, callback=lambda r: setattr(self, "dismissed", r))


class TestProjectsScreens:
    @pytest.mark.asyncio
    async def test_projects_screen_composition_and_tables(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test():
            screen = app.screen_under_test
            my_table = screen.query_one("#my_projects_table", DataTable)
            assert my_table.row_count == 2

            found_table = screen.query_one("#projects_found_table", DataTable)
            assert found_table.row_count == 1
            assert found_table.get_row_at(0)[3] == "proj-3"

    @pytest.mark.asyncio
    async def test_search_term(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test() as pilot:
            search = app.screen_under_test.query_one("#project_search_input", Input)
            search.value = "privacy"
            await search.action_submit()
            await pilot.pause()
            app.search_projects.assert_called_with("privacy")

    @pytest.mark.asyncio
    async def test_create_project_screen(self):
        screen = CreateProjectScreen()
        dismiss_val = None

        def on_dismiss(val):
            nonlocal dismiss_val
            dismiss_val = val

        app = App()
        async with app.run_test() as pilot:
            await app.push_screen(screen, callback=on_dismiss)
            await pilot.pause()

            screen.query_one("#project_name_input", Input).value = "Target Project"
            screen.query_one("#project_description_input", Input).value = "Project Description"
            screen.action_submit()
            await pilot.pause()

            assert dismiss_val is not None
            assert dismiss_val["name"] == "Target Project"
            assert dismiss_val["description"] == "Project Description"

    @pytest.mark.asyncio
    async def test_confirm_leave_project_screen(self):
        screen = ConfirmLeaveProjectScreen("Cancer Trial")
        dismiss_val = None

        def on_dismiss(val):
            nonlocal dismiss_val
            dismiss_val = val

        app = App()
        async with app.run_test() as pilot:
            await app.push_screen(screen, callback=on_dismiss)
            await pilot.pause()

            screen.query_one("#submit_leave_project_btn", Button).press()
            await pilot.pause()

            assert dismiss_val is True

    @pytest.mark.asyncio
    async def test_project_screen_composition(self):
        screen = ProjectScreen("proj-1", "Test Project")
        app = ProjectsHostApp(MY_PROJECT_ROWS)

        async with app.run_test() as pilot:
            await app.push_screen(screen)
            await pilot.pause()

            assert screen.query_one("#project_posts_table", DataTable).row_count == 2
            assert screen.query_one("#project_members_table", DataTable).row_count == 1
            assert screen.query_one("#project_resources_table", DataTable).row_count == 2
            assert screen.query_one("#project_comments_table", DataTable).row_count == 1
            assert screen.is_member is True

    @pytest.mark.asyncio
    async def test_project_screen_post_modal(self):
        post_screen = NewProjectBlogPostScreen("Test Project")
        post_dismiss = None

        def on_post_dismiss(val):
            nonlocal post_dismiss
            post_dismiss = val

        app = App()
        async with app.run_test() as pilot:
            await app.push_screen(post_screen, callback=on_post_dismiss)
            await pilot.pause()

            post_screen.query_one("#project_blog_post_title_input", Input).value = "Title 1"
            post_screen.query_one("#project_blog_post_text", TextArea).text = "Text 1"
            post_screen.action_submit()
            await pilot.pause()

            assert post_dismiss == {"title": "Title 1", "text": "Text 1"}

    @pytest.mark.asyncio
    async def test_headings_say_when_a_list_may_be_incomplete(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        app.get_project_blog_posts = MagicMock(return_value=PagedRows(app.posts, complete=False))
        app.get_project_comments = MagicMock(return_value=PagedRows([], complete=False))
        async with app.run_test(size=(140, 45)) as pilot:
            screen = ProjectScreen("proj-1", "Test Project")
            app.push_screen(screen)
            await pilot.pause()
            assert f"(at least {len(app.posts)})" in str(screen.query_one("#project_posts_heading", Static).render())
            assert "(none found in" in str(screen.query_one("#project_comments_heading", Static).render())

    @pytest.mark.asyncio
    async def test_project_screen_comment_modal(self):
        comment_screen = AddProjectCommentScreen("Test Project")
        comment_dismiss = None

        def on_comment_dismiss(val):
            nonlocal comment_dismiss
            comment_dismiss = val

        app = App()
        async with app.run_test() as pilot:
            await app.push_screen(comment_screen, callback=on_comment_dismiss)
            await pilot.pause()

            comment_screen.query_one("#project_comment_text", TextArea).text = "Comment text"
            comment_screen.action_submit()
            await pilot.pause()

            assert comment_dismiss == {"text": "Comment text", "comment_type": "STANDARD_COMMENT"}


class TestProjectEditing:
    def test_can_edit_project(self):
        assert can_edit_project([("Gary", "Contributor, Leader", "Direct", "q", "g")], "g") is True
        assert can_edit_project([("Gary", "ProjectManager", "Role: Lead", "q", "g")], "g") is True
        # anyone can join as ProjectManagement, so it doesn't make a leader
        assert can_edit_project([("Gary", "ProjectManagement", "Direct", "q", "g")], "g") is False
        assert can_edit_project([("Erin", "Leader", "Direct", "q", "e")], "g") is False
        assert can_edit_project(None, "g") is False

    @pytest.mark.asyncio
    async def test_details_shown_and_edit_for_leader(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        app.get_project_members.return_value = [("Gary", "Leader", "Direct", "Person::g", "g")]
        screen = ProjectScreen("proj-1", "Test Project")
        async with app.run_test() as pilot:
            await app.push_screen(screen)
            await pilot.pause()
            progress = str(screen.query_one("#project_details_progress", Static).render())
            assert "Campaign" in progress and "Active" in progress
            assert "2026-12-17" in str(screen.query_one("#project_details_dates", Static).render())
            assert screen.can_edit is True
            assert screen.query_one("#edit_project_btn", Button).disabled is False

            screen.action_edit_project()
            await pilot.pause()
            edit = app.screen
            assert isinstance(edit, EditProjectScreen)
            edit.query_one("#edit_project_displayName", Input).value = "Renamed"
            edit.action_submit()
            await pilot.pause()

            app.update_project_details.assert_called_once()
            assert app.update_project_details.call_args.args[2] == {"displayName": "Renamed"}
            assert screen.edited is True
            assert screen.project_name == "Renamed"   # the details were re-read

    @pytest.mark.asyncio
    async def test_edit_refused_for_non_leader(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)       # the user is a Contributor
        screen = ProjectScreen("proj-1", "Test Project")
        async with app.run_test() as pilot:
            await app.push_screen(screen)
            await pilot.pause()
            assert screen.can_edit is False
            assert screen.query_one("#edit_project_btn", Button).disabled is True
            screen.action_edit_project()
            await pilot.pause()
            assert app.screen is screen
            app.update_project_details.assert_not_called()

    @staticmethod
    async def _edit_screen(pilot, app, details):
        result = {}
        screen = EditProjectScreen("Alpha", details, dict(project_handler.DEFAULT_VALID_VALUES))
        await app.push_screen(screen, callback=lambda r: result.setdefault("value", r))
        await pilot.pause()
        return screen, result

    @pytest.mark.asyncio
    async def test_edit_screen_returns_only_changes(self):
        details = {"displayName": "Alpha", "description": "About", "kind": "Task", "priority": 2,
                   "projectStatus": "Not started",        # not a valid value: kept as an option, not changed
                   "plannedStartDate": "2026-12-17T00:00:00.000+00:00", "mission": "Win"}
        app = App()
        async with app.run_test() as pilot:
            screen, result = await self._edit_screen(pilot, app, details)
            assert screen.query_one("#edit_project_projectStatus", Select).value == "Not started"
            assert screen.query_one("#edit_project_plannedStartDate", Input).value == "2026-12-17"
            screen.query_one("#edit_project_priority", Input).value = "5"
            screen.query_one("#edit_project_mission", TextArea).text = ""
            screen.query_one("#edit_project_projectHealth", Select).value = "At Risk"
            screen.query_one("#edit_project_kind", Select).value = "Campaign"
            screen.action_submit()
            await pilot.pause()
            assert result["value"] == {"changes": {"priority": 5, "mission": "", "projectHealth": "At Risk"},
                                       "kind": "Campaign"}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("field, value", [("displayName", ""), ("priority", "high"),
                                              ("actualStartDate", "17/12/2026")])
    async def test_edit_screen_refuses_bad_input(self, field, value):
        app = App()
        async with app.run_test() as pilot:
            screen, result = await self._edit_screen(pilot, app, {"displayName": "Alpha", "description": "About"})
            screen.query_one(f"#edit_project_{field}", Input).value = value
            screen.action_submit()
            await pilot.pause()
            assert "value" not in result and app.screen is screen


class TestRecordProgress:
    @staticmethod
    async def _progress_screen(pilot, app, details):
        result = {}
        screen = ProjectProgressScreen("Alpha", details, dict(project_handler.DEFAULT_VALID_VALUES))
        await app.push_screen(screen, callback=lambda r: result.setdefault("value", r))
        await pilot.pause()
        return screen, result

    @pytest.mark.asyncio
    async def test_progress_screen_returns_changes_and_note(self):
        app = App()
        async with app.run_test() as pilot:
            screen, result = await self._progress_screen(
                pilot, app, {"projectStatus": "Active", "projectHealth": "On Track"})
            assert screen.query_one("#progress_projectHealth", Select).value == "On Track"
            screen.query_one("#progress_projectHealth", Select).value = "At Risk"
            screen.query_one("#progress_started", Switch).value = True
            screen.query_one("#progress_note", TextArea).text = "Vendor late"
            screen.action_submit()
            await pilot.pause()
            assert result["value"] == {"changes": {"projectHealth": "At Risk", "actualStartDate": today()},
                                       "note": "Vendor late"}

    @pytest.mark.asyncio
    async def test_progress_screen_refuses_nothing(self):
        app = App()
        async with app.run_test() as pilot:
            screen, result = await self._progress_screen(pilot, app, {"projectStatus": "Active"})
            screen.action_submit()
            await pilot.pause()
            assert "value" not in result and app.screen is screen

    @pytest.mark.asyncio
    async def test_progress_screen_dates_already_set(self):
        app = App()
        async with app.run_test() as pilot:
            screen, _ = await self._progress_screen(pilot, app, {
                "actualStartDate": "2026-01-02T00:00:00.000+00:00", "actualCompletionDate": ""})
            assert screen.query_one("#progress_started", Switch).disabled is True
            assert screen.query_one("#progress_completed", Switch).disabled is False

    @pytest.mark.asyncio
    async def test_record_progress_from_project_screen(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        app.get_project_members.return_value = [("Gary", "Leader", "Direct", "Person::g", "g")]
        screen = ProjectScreen("proj-1", "Test Project")
        async with app.run_test() as pilot:
            await app.push_screen(screen)
            await pilot.pause()
            await pilot.press("ctrl+e")
            await pilot.pause()
            progress = app.screen
            assert isinstance(progress, ProjectProgressScreen)
            progress.query_one("#progress_note", TextArea).text = "Halfway"
            progress.action_submit()
            await pilot.pause()
            app.record_project_progress.assert_called_once()
            assert app.record_project_progress.call_args.args[3:] == ({}, "Halfway")
            # the blog reloaded with the new entry
            assert screen.query_one("#project_posts_table", DataTable).get_row_at(0)[0] == "Progress"
            assert screen.edited is False          # a note alone doesn't change the project

    @pytest.mark.asyncio
    async def test_record_progress_refused_for_non_leader(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        screen = ProjectScreen("proj-1", "Test Project")
        async with app.run_test() as pilot:
            await app.push_screen(screen)
            await pilot.pause()
            assert screen.query_one("#record_progress_btn", Button).disabled is True
            screen.action_record_progress()
            await pilot.pause()
            assert app.screen is screen


LEADER_ROWS = [("Gary", "Leader", "Direct", "Person::g", "g"),
               ("Erin Overview", "Contributor", "Direct", "Person::e", "e"),
               ("Tessa", "Observer", "Role: Tester", "Person::t", "t")]


class TestTeamManagement:
    def test_leaves_no_leader(self):
        assert leaves_no_leader(LEADER_ROWS, "g", None) is True
        assert leaves_no_leader(LEADER_ROWS, "g", "Contributor") is True
        assert leaves_no_leader(LEADER_ROWS, "g", "ProjectManager") is False
        assert leaves_no_leader(LEADER_ROWS, "e", None) is False
        two_leaders = LEADER_ROWS + [("Peter", "ProjectManager", "Direct", "Person::p", "p")]
        assert leaves_no_leader(two_leaders, "g", None) is False

    @staticmethod
    def _host(rows=LEADER_ROWS):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        app.get_project_members.return_value = list(rows)
        return app

    @staticmethod
    async def _open(app, pilot):
        screen = ProjectScreen("proj-1", "Test Project")
        await app.push_screen(screen)
        await pilot.pause()
        return screen

    @staticmethod
    async def _select_member(screen, pilot, guid):
        table = screen.query_one("#project_members_table", DataTable)
        table.focus()
        table.move_cursor(row=table.get_row_index(guid))
        await pilot.pause()

    @pytest.mark.asyncio
    async def test_team_buttons_only_for_leaders(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)          # the user is a Contributor
        async with app.run_test() as pilot:
            screen = await self._open(app, pilot)
            assert screen.query_one("#project_team_buttons").display is False
            screen.action_remove_member()
            screen.action_add_member()
            await pilot.pause()
            assert app.screen is screen
            app.remove_project_member.assert_not_called()

    @pytest.mark.asyncio
    async def test_add_member_with_ctrl_n_on_members(self):
        app = self._host()
        async with app.run_test() as pilot:
            screen = await self._open(app, pilot)
            assert screen.query_one("#project_team_buttons").display is True
            screen.query_one("#project_members_table", DataTable).focus()
            await pilot.press("ctrl+n")
            await pilot.pause()
            add = app.screen
            assert isinstance(add, AddProjectMemberScreen)
            search = add.query_one("#member_search_input", Input)
            search.value = "*"
            await search.action_submit()
            await pilot.pause()
            people = add.query_one("#member_people_table", DataTable)
            # Gary and Erin are already members
            assert [people.get_row_at(i)[2] for i in range(people.row_count)] == ["p"]
            add.query_one("#member_assignment_type", Select).value = "Observer"
            add.action_submit()
            await pilot.pause()
            app.add_project_member.assert_called_once_with("proj-1", "p", "Peter Profile", "Observer")
            assert screen.query_one("#project_members_table", DataTable).row_count == 4
            assert screen.edited is True

    @pytest.mark.asyncio
    async def test_change_assignment_with_enter(self):
        app = self._host()
        async with app.run_test() as pilot:
            screen = await self._open(app, pilot)
            await self._select_member(screen, pilot, "e")
            await pilot.press("enter")
            await pilot.pause()
            change = app.screen
            assert isinstance(change, ChangeAssignmentScreen)
            assert change.query_one("#new_assignment_type", Select).value == "Contributor"
            change.query_one("#new_assignment_type", Select).value = "ProjectManager"
            change.action_submit()
            await pilot.pause()
            app.change_member_assignment.assert_called_once_with("proj-1", "e", "Erin Overview", "ProjectManager")

    @pytest.mark.asyncio
    async def test_only_leader_cannot_step_down_or_leave(self):
        app = self._host()
        async with app.run_test() as pilot:
            screen = await self._open(app, pilot)
            await self._select_member(screen, pilot, "g")
            screen.action_remove_member()
            await pilot.pause()
            assert app.screen is screen                     # refused before the confirmation
            screen.action_change_assignment()
            await pilot.pause()
            change = app.screen
            change.query_one("#new_assignment_type", Select).value = "Contributor"
            change.action_submit()
            await pilot.pause()
            app.change_member_assignment.assert_not_called()

    @pytest.mark.asyncio
    async def test_role_members_are_not_changed_here(self):
        app = self._host()
        async with app.run_test() as pilot:
            screen = await self._open(app, pilot)
            await self._select_member(screen, pilot, "t")
            screen.action_remove_member()
            screen.action_change_assignment()
            await pilot.pause()
            assert app.screen is screen

    @pytest.mark.asyncio
    async def test_remove_member_with_ctrl_d(self):
        app = self._host()
        async with app.run_test() as pilot:
            screen = await self._open(app, pilot)
            await self._select_member(screen, pilot, "e")
            await pilot.press("ctrl+d")
            await pilot.pause()
            confirm = app.screen
            assert isinstance(confirm, ConfirmRemoveMemberScreen)
            assert confirm.focused.id == "cancel_remove_member_btn"
            confirm.query_one("#submit_remove_member_btn", Button).press()
            await pilot.pause()
            app.remove_project_member.assert_called_once_with("proj-1", "e", "Erin Overview")
            assert screen.query_one("#project_members_table", DataTable).row_count == 2


class TestDeleteProject:
    @pytest.mark.asyncio
    async def test_confirm_needs_the_exact_name(self):
        result = {}
        app = App()
        async with app.run_test() as pilot:
            screen = ConfirmDeleteProjectScreen("Cancer Trial", member_count=3, post_count=1)
            await app.push_screen(screen, callback=lambda r: result.setdefault("value", r))
            await pilot.pause()
            delete = screen.query_one("#submit_delete_project_btn", Button)
            name = screen.query_one("#confirm_delete_project_name", Input)
            assert delete.disabled is True and screen.focused is name
            name.value = "cancer trial"                    # the case must match
            await pilot.pause()
            assert delete.disabled is True
            await name.action_submit()
            await pilot.pause()
            assert "value" not in result
            name.value = " Cancer Trial "
            await pilot.pause()
            assert delete.disabled is False
            delete.press()
            await pilot.pause()
            assert result["value"] is True

    @pytest.mark.asyncio
    async def test_escape_cancels(self):
        result = {}
        app = App()
        async with app.run_test() as pilot:
            await app.push_screen(ConfirmDeleteProjectScreen("Alpha"), callback=lambda r: result.setdefault("v", r))
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            assert result["v"] is False

    @pytest.mark.asyncio
    async def test_delete_from_project_screen_closes_it(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        app.get_project_members.return_value = list(LEADER_ROWS)
        closed = {}
        screen = ProjectScreen("proj-1", "Test Project")
        async with app.run_test() as pilot:
            await app.push_screen(screen, callback=lambda r: closed.setdefault("v", r))
            await pilot.pause()
            screen.query_one("#delete_project_btn", Button).press()
            await pilot.pause()
            confirm = app.screen
            assert isinstance(confirm, ConfirmDeleteProjectScreen)
            assert (confirm.member_count, confirm.post_count) == (3, 2)
            confirm.query_one("#confirm_delete_project_name", Input).value = "Test Project"
            await pilot.pause()
            confirm.query_one("#submit_delete_project_btn", Button).press()
            await pilot.pause()
            app.delete_project.assert_called_once_with("proj-1", "Test Project")
            assert screen.deleted is True and closed["v"] == 200

    @pytest.mark.asyncio
    async def test_delete_refused_for_non_leader(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)               # the user is a Contributor
        screen = ProjectScreen("proj-1", "Test Project")
        async with app.run_test() as pilot:
            await app.push_screen(screen)
            await pilot.pause()
            assert screen.query_one("#delete_project_btn", Button).disabled is True
            screen.action_delete_project()
            await pilot.pause()
            assert app.screen is screen

    @pytest.mark.asyncio
    async def test_projects_list_reloads_after_delete(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        app.get_project_members.return_value = list(LEADER_ROWS)
        async with app.run_test() as pilot:
            projects = app.screen_under_test
            projects.query_one("#my_projects_table", DataTable).focus()
            projects.action_open_project()
            await pilot.pause()
            project = app.screen
            app.rows = [r for r in app.rows if r[4] != project.project_guid]   # Egeria no longer lists it
            project.deleted = True
            project.dismiss(200)
            await pilot.pause()
            assert projects.query_one("#my_projects_table", DataTable).row_count == len(app.rows)


class TestProjectRoles:
    def test_role_change_leaves_no_leader(self):
        members = [("Gary", "Leader", "Role: Lead", "q", "g"), ("Erin", "Contributor", "Direct", "q", "e")]
        lead = {"assignment_type": "Leader", "holders": [("Gary", "q", "g")]}
        assert role_change_leaves_no_leader(members, lead) is True
        assert role_change_leaves_no_leader(members, lead, ["g"]) is True
        assert role_change_leaves_no_leader(members, lead, ["x"]) is False
        assert role_change_leaves_no_leader(members, {"assignment_type": "Contributor",
                                                      "holders": [("Erin", "q", "e")]}) is False
        members.append(("Peter", "ProjectManager", "Direct", "q", "p"))
        assert role_change_leaves_no_leader(members, lead) is False

    @staticmethod
    def _host(rows=LEADER_ROWS):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        app.get_project_members.return_value = list(rows)
        return app

    @staticmethod
    async def _open_roles(app, pilot):
        project = ProjectScreen("proj-1", "Test Project")
        await app.push_screen(project)
        await pilot.pause()
        await pilot.press("ctrl+a")
        await pilot.pause()
        assert isinstance(app.screen, ProjectRolesScreen)
        return project, app.screen

    @pytest.mark.asyncio
    async def test_roles_listed_with_holders(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)              # not a leader: read only
        async with app.run_test() as pilot:
            _, roles = await self._open_roles(app, pilot)
            table = roles.query_one("#project_roles_table", DataTable)
            assert table.row_count == 2
            assert table.get_row_at(1)[3] == "Elsewhere"
            assert roles.query_one("#role_holders_table", DataTable).get_row_at(0)[0] == "Erin Overview"
            assert roles.query_one("#project_roles_buttons").display is False
            table.move_cursor(row=1)
            await pilot.pause()
            assert roles.query_one("#role_holders_table", DataTable).get_row_at(0)[0] == "Tessa"
            roles.action_create_role()
            await pilot.pause()
            assert app.screen is roles

    @pytest.mark.asyncio
    async def test_create_role(self):
        app = self._host()
        async with app.run_test() as pilot:
            project, roles = await self._open_roles(app, pilot)
            await pilot.press("ctrl+n")
            await pilot.pause()
            form = app.screen
            assert isinstance(form, ProjectRoleFormScreen)
            form.query_one("#project_role_name", Input).value = "Tester"
            form.query_one("#project_role_assignment_type", Select).value = "Observer"
            form.action_submit()
            await pilot.pause()
            app.create_project_role.assert_called_once_with("proj-1", "Tester", "", "Observer")
            table = roles.query_one("#project_roles_table", DataTable)
            assert table.row_count == 3 and table.get_row_at(table.cursor_row)[0] == "Tester"
            assert roles.changed is True
            await pilot.press("escape")
            await pilot.pause()
            assert app.screen is project and project.edited is True

    @pytest.mark.asyncio
    async def test_edit_role(self):
        app = self._host()
        async with app.run_test() as pilot:
            _, roles = await self._open_roles(app, pilot)
            await pilot.press("ctrl+t")
            await pilot.pause()
            form = app.screen
            assert form.query_one("#project_role_name", Input).value == "Data Engineer"
            form.query_one("#project_role_description", Input).value = "Builds pipelines"
            form.action_submit()
            await pilot.pause()
            args = app.update_project_role.call_args.args
            assert args[1]["guid"] == "r1" and args[2:] == ("Data Engineer", "Builds pipelines", "Contributor")

    @pytest.mark.asyncio
    async def test_shared_role_is_only_removed(self):
        app = self._host()
        async with app.run_test() as pilot:
            _, roles = await self._open_roles(app, pilot)
            roles.query_one("#project_roles_table", DataTable).move_cursor(row=1)
            await pilot.pause()
            assert str(roles.query_one("#delete_role_btn", Button).label) == "Remove Role"
            roles.action_edit_role()
            roles.action_appoint()
            await pilot.pause()
            assert app.screen is roles                     # managed elsewhere
            roles.action_delete_role()
            await pilot.pause()
            confirm = app.screen
            assert isinstance(confirm, ConfirmRoleActionScreen) and confirm.button == "Remove"
            confirm.query_one("#submit_role_action_btn", Button).press()
            await pilot.pause()
            app.unlink_project_role.assert_called_once()
            app.delete_project_role.assert_not_called()
            assert roles.query_one("#project_roles_table", DataTable).row_count == 1

    @pytest.mark.asyncio
    async def test_delete_project_role(self):
        app = self._host()
        async with app.run_test() as pilot:
            _, roles = await self._open_roles(app, pilot)
            await pilot.press("ctrl+d")
            await pilot.pause()
            confirm = app.screen
            assert confirm.button == "Delete" and confirm.focused.id == "cancel_role_action_btn"
            confirm.query_one("#submit_role_action_btn", Button).press()
            await pilot.pause()
            assert app.delete_project_role.call_args.args[0]["guid"] == "r1"

    @pytest.mark.asyncio
    async def test_appoint_and_end_appointment(self):
        app = self._host()
        async with app.run_test() as pilot:
            _, roles = await self._open_roles(app, pilot)
            roles.query_one("#role_holders_table", DataTable).focus()
            await pilot.press("ctrl+n")
            await pilot.pause()
            pick = app.screen
            assert isinstance(pick, AddProjectMemberScreen) and pick.ask_assignment is False
            search = pick.query_one("#member_search_input", Input)
            search.value = "*"
            await search.action_submit()
            await pilot.pause()
            people = pick.query_one("#member_people_table", DataTable)
            # Erin already holds the role
            assert [people.get_row_at(i)[2] for i in range(people.row_count)] == ["g", "p"]
            people.move_cursor(row=1)
            pick.action_submit()
            await pilot.pause()
            assert app.appoint_to_role.call_args.args[1:] == ("p", "Peter Profile")

            roles.query_one("#role_holders_table", DataTable).focus()
            await pilot.press("ctrl+d")
            await pilot.pause()
            app.screen.query_one("#submit_role_action_btn", Button).press()
            await pilot.pause()
            assert app.end_role_appointment.call_args.args[1:] == ("e", "Erin Overview")

    @pytest.mark.asyncio
    async def test_leading_role_keeps_a_leader(self):
        rows = [("Gary", "Leader", "Role: Lead", "Person::g", "g")]
        app = self._host(rows)
        app.roles = [{"guid": "r1", "name": "Lead", "description": "", "type": "PersonRole", "qualified_name": "",
                      "assignment_type": "Leader", "project_role": True, "holders": [("Gary", "Person::g", "g")]}]
        async with app.run_test() as pilot:
            _, roles = await self._open_roles(app, pilot)
            roles.action_delete_role()
            await pilot.pause()
            assert app.screen is roles
            roles.query_one("#role_holders_table", DataTable).focus()
            roles.action_end_appointment()
            await pilot.pause()
            assert app.screen is roles
            app.delete_project_role.assert_not_called()
            app.end_role_appointment.assert_not_called()

    @pytest.mark.asyncio
    async def test_q_on_roles_goes_to_main_menu(self):
        app = self._host()
        closed = {}
        async with app.run_test() as pilot:
            project = ProjectScreen("proj-1", "Test Project")
            await app.push_screen(project, callback=lambda r: closed.setdefault("v", r))
            await pilot.pause()
            project.action_roles()
            await pilot.pause()
            await pilot.press("q")
            await pilot.pause()
            assert closed["v"] == 210


def _project_link(guid, name, status="", health="", description=None, kinds=None):
    """A linked-project entry as Egeria returns it in managingProjects, dependsOnProjects, ..."""
    element = _element(guid, "Project", name)
    element["properties"].update({k: v for k, v in (("projectStatus", status), ("projectHealth", health)) if v})
    if kinds:
        element["elementHeader"]["projectKinds"] = [
            {"classificationName": k, "type": {"typeName": k, "superTypeNames": ["ProjectKind"]}} for k in kinds]
    link = {"relationshipHeader": {"guid": f"rel-{guid}"}, "relatedElement": element}
    if description is not None:
        link["relationshipProperties"] = {"class": "ProjectDependencyProperties", "typeName": "ProjectDependency",
                                          "label": "data feed", "description": description}
    return link


def _forbidden(message="OPEN-METADATA-SECURITY-403-020 User garygeeke is not authorized to issue an operation "
                       "Read on Project element proj-x"):
    """The exception pyegeria raises when Egeria refuses the user access to an element (HTTP 403)."""
    return PyegeriaUnauthorizedException(MagicMock(status_code=200), additional_info={
        "relatedHTTPCode": 403, "exceptionErrorMessageId": "OPEN-METADATA-SECURITY-403-020",
        "exceptionErrorMessage": message})


LINKED_PROJECT = {
    **_element("proj-b", "Project", "Beta"),
    "managingProjects": [_project_link("proj-a", "Alpha", status="Active", health="On Track")],
    "managedProjects": [_project_link("proj-d", "delta"), _project_link("proj-c", "Charlie", kinds=["Task"]),
                        _project_link("proj-c", "Charlie", kinds=["Task"])],
    "dependsOnProjects": [_project_link("proj-e", "Echo", description="Needs Echo's data")],
}
LINKED_PROJECT["properties"].update({"projectStatus": "Planned", "projectHealth": "At Risk"})


class TestProjectLinks:
    def test_reads_all_four_directions(self, client):
        client.get_project_by_guid.return_value = LINKED_PROJECT
        links = DummyApp().get_project_links("proj-b")

        assert links["permitted"] is True
        assert (links["name"], links["status"], links["health"], links["kind"]) == ("Beta", "Planned", "At Risk",
                                                                                   "Project")
        assert set(links["links"]) == {"parents", "children", "depends_on", "needed_by"}
        assert links["links"]["parents"] == [{"guid": "proj-a", "name": "Alpha", "status": "Active",
                                              "health": "On Track", "kind": "Project", "label": "",
                                              "description": ""}]
        # sorted by name ignoring case, and a project linked twice is one row
        assert [(r["name"], r["kind"]) for r in links["links"]["children"]] == [("Charlie", "Task"),
                                                                                ("delta", "Project")]
        assert links["links"]["depends_on"][0]["label"] == "data feed"
        assert links["links"]["depends_on"][0]["description"] == "Needs Echo's data"
        assert links["links"]["needed_by"] == []                 # asked for but none: an empty list

        kwargs = client.get_project_by_guid.call_args.kwargs
        assert kwargs["graph_query_depth"] == 1
        assert kwargs["include_only_relationships"] == ["ProjectHierarchy", "ProjectDependency"]
        client.close_session.assert_called()

    def test_only_the_directions_asked_for(self, client):
        client.get_project_by_guid.return_value = LINKED_PROJECT
        links = DummyApp().get_project_links("proj-b", project_handler.HIERARCHY_DIRECTIONS)
        assert set(links["links"]) == {"parents", "children"}
        assert client.get_project_by_guid.call_args.kwargs["include_only_relationships"] == ["ProjectHierarchy"]

        links = DummyApp().get_project_links("proj-b", ("depends_on",))
        assert set(links["links"]) == {"depends_on"}
        assert client.get_project_by_guid.call_args.kwargs["include_only_relationships"] == ["ProjectDependency"]

    def test_unknown_direction_is_a_programming_error(self, client):
        with pytest.raises(ValueError):
            DummyApp().get_project_links("proj-b", ("siblings",))
        client.get_project_by_guid.assert_not_called()

    def test_refused_read_is_reported_not_notified(self, client):
        client.get_project_by_guid.side_effect = _forbidden()
        app = DummyApp()
        links = app.get_project_links("proj-x")
        assert links["permitted"] is False
        assert "not authorized" in links["reason"]
        assert app.notices == []                                 # the screen shows it; no error pop-up
        client.close_session.assert_called()

    def test_bad_token_is_an_error_not_a_refusal(self, client):
        # A 401 means the sign-in failed, not that Egeria refused this project
        client.get_project_by_guid.side_effect = PyegeriaUnauthorizedException(MagicMock(status_code=401))
        app = DummyApp()
        assert app.get_project_links("proj-x") is None
        assert app.notices[-1][1] == "error"

    def test_other_failures(self, client):
        client.get_project_by_guid.side_effect = PyegeriaException("boom")
        app = DummyApp()
        assert app.get_project_links("proj-b") is None
        assert app.notices[-1][1] == "error"

        client.get_project_by_guid.side_effect = None
        client.get_project_by_guid.return_value = "No elements found"
        assert app.get_project_links("proj-b") is None
        assert len(app.notices) == 2

    def test_linked_projects_with_no_guid_are_skipped(self, client):
        client.get_project_by_guid.return_value = {**_element("proj-b", "Project", "Beta"),
                                                   "managedProjects": [{"relatedElement": {}}]}
        assert DummyApp().get_project_links("proj-b")["links"]["children"] == []


def _label(node):
    return str(node.label)


def _find(tree, guid=None, branch=None):
    """The first tree node for the project GUID (or the branch direction), searching the whole tree."""
    def walk(node):
        data = node.data or {}
        if (guid and (data.get("row") or {}).get("guid") == guid and node is not tree.root) or \
                (branch and data.get("branch") == branch):
            return node
        for child in node.children:
            found = walk(child)
            if found:
                return found
        return None
    return walk(tree.root)


class TestLinkedProjects:
    @staticmethod
    async def _open_links(app, pilot):
        project = ProjectScreen("proj-1", "Test Project")
        await app.push_screen(project)
        await pilot.pause()
        await pilot.press("ctrl+l")
        await pilot.pause()
        assert isinstance(app.screen, ProjectLinksScreen)
        return project, app.screen, app.screen.query_one("#project_links_tree", Tree)

    @pytest.mark.asyncio
    async def test_tree_shows_all_four_directions(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test() as pilot:
            _, links, tree = await self._open_links(app, pilot)
            assert "Test Project" in _label(tree.root) and "Active · On Track" in _label(tree.root)
            assert [_label(n).split("  ")[0] for n in tree.root.children] == [
                "⬆ Part of", "⬇ Sub-projects", "➡ Depends on", "⬅ Needed by"]
            assert "Programme" in _label(_find(tree, "prog")) and "Campaign" in _label(_find(tree, "prog"))
            children = _find(tree, branch="children").children
            assert [_label(n).split("  ")[0] for n in children] == ["Sub B", "Sub A"]   # the handler's order
            assert "none" in _label(_find(tree, branch="needed_by"))
            assert _find(tree, branch="needed_by").allow_expand is False
            # one read, for every direction, until something is expanded
            app.get_project_links.assert_called_once_with("proj-1", ("parents", "children", "depends_on",
                                                                     "needed_by"))

    @pytest.mark.asyncio
    async def test_expanding_follows_the_chain_to_a_refusal(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test() as pilot:
            _, links, tree = await self._open_links(app, pilot)
            sub_a = _find(tree, "sub-a")
            sub_a.expand()
            await pilot.pause()
            app.get_project_links.assert_called_with("sub-a", ("children",))     # same direction only
            sub_sub = _find(tree, "sub-sub")
            assert sub_sub is not None and sub_sub.parent is sub_a
            sub_sub.expand()
            await pilot.pause()
            assert "Not permitted" in _label(sub_sub)
            assert sub_sub.allow_expand is False and not sub_sub.children
            detail = str(links.query_one("#project_link_text", Static).render())
            assert "Not permitted" in detail and "403-020" in detail
            # expanding again doesn't read again
            calls = app.get_project_links.call_count
            sub_a.collapse()
            sub_a.expand()
            await pilot.pause()
            assert app.get_project_links.call_count == calls

    @pytest.mark.asyncio
    async def test_nothing_further_and_loops(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test() as pilot:
            _, _, tree = await self._open_links(app, pilot)
            programme = _find(tree, "prog")
            programme.expand()
            await pilot.pause()
            assert "nothing further" in _label(programme) and programme.allow_expand is False

            platform = _find(tree, "dep")
            platform.expand()
            await pilot.pause()
            loop = platform.children[0]
            assert "↻" in _label(loop) and "already in this chain" in _label(loop)
            assert loop.allow_expand is False
            calls = app.get_project_links.call_count
            loop.expand()
            await pilot.pause()
            assert app.get_project_links.call_count == calls                    # never re-read

    @pytest.mark.asyncio
    async def test_switches_choose_hierarchy_and_dependencies(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test() as pilot:
            _, links, tree = await self._open_links(app, pilot)
            await pilot.press("ctrl+g")                                          # hierarchy off
            await pilot.pause()
            assert [n.data["branch"] for n in tree.root.children] == ["depends_on", "needed_by"]
            await pilot.press("ctrl+k")                                          # dependencies off too
            await pilot.pause()
            assert not tree.root.children
            assert "Turn on" in str(links.query_one("#project_link_text", Static).render())
            await pilot.press("ctrl+g")
            await pilot.pause()
            assert [n.data["branch"] for n in tree.root.children] == ["parents", "children"]
            app.get_project_links.assert_called_once()                           # rebuilt from what was read

    @pytest.mark.asyncio
    async def test_selecting_a_project_opens_it_on_top(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test() as pilot:
            project, _, tree = await self._open_links(app, pilot)
            tree.move_cursor(_find(tree, "sub-a"))
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            opened = app.screen
            assert isinstance(opened, ProjectScreen) and opened is not project
            assert opened.project_guid == "sub-a"
            opened.joined = True                                                 # e.g. the user joins it
            await pilot.press("escape")
            await pilot.pause()
            assert app.screen is project                                         # back where they came from
            assert project.others_changed is True

    @pytest.mark.asyncio
    async def test_open_button_and_root(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test() as pilot:
            _, links, tree = await self._open_links(app, pilot)
            button = links.query_one("#open_linked_project_btn", Button)
            assert button.disabled is True                                       # the root is highlighted
            links.action_open_project()                                          # enter on the root: stays
            await pilot.pause()
            assert app.screen is links
            tree.move_cursor(_find(tree, "dep"))
            await pilot.pause()
            assert button.disabled is False
            assert "Needs its pipelines" in str(links.query_one("#project_link_text", Static).render())
            button.press()
            await pilot.pause()
            assert isinstance(app.screen, ProjectScreen) and app.screen.project_guid == "dep"

    @pytest.mark.asyncio
    async def test_q_from_a_linked_project_reaches_the_main_screen(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test() as pilot:
            project, _, tree = await self._open_links(app, pilot)
            tree.move_cursor(_find(tree, "prog"))
            await pilot.press("enter")
            await pilot.pause()
            assert app.screen.project_guid == "prog"
            await pilot.press("q")
            await pilot.pause()
            assert not isinstance(app.screen, (ProjectScreen, ProjectLinksScreen))

    @pytest.mark.asyncio
    async def test_escape_and_q_from_the_links_screen(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test() as pilot:
            project, _, _ = await self._open_links(app, pilot)
            await pilot.press("escape")
            await pilot.pause()
            assert app.screen is project
            await pilot.press("ctrl+l")
            await pilot.pause()
            await pilot.press("q")
            await pilot.pause()
            assert not isinstance(app.screen, (ProjectScreen, ProjectLinksScreen))

    @pytest.mark.asyncio
    async def test_refused_project_shows_not_permitted(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        app.link_graph["proj-1"] = "refused"
        async with app.run_test() as pilot:
            _, links, tree = await self._open_links(app, pilot)
            assert "Not permitted" in _label(tree.root)
            assert not tree.root.children
            assert "403-020" in str(links.query_one("#project_link_text", Static).render())

    @pytest.mark.asyncio
    async def test_read_failure_marks_branches(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        app.get_project_links = MagicMock(return_value=None)                     # the handler has notified
        async with app.run_test() as pilot:
            _, _, tree = await self._open_links(app, pilot)
            assert all("could not be read" in _label(n) for n in tree.root.children)

    def test_labels(self):
        from ProjectLinksScreen import project_label, project_text
        assert project_label({"guid": "g", "name": "A", "kind": "Project"}).plain == "A"
        assert project_label({"guid": "g", "name": "A", "kind": "Task", "status": "Active"}).plain == \
            "A  Task · Active"
        text = project_text({"guid": "g", "name": "A", "label": "feed", "description": "Needs B"}, "depends_on").plain
        assert "➡ Depends on" in text and "Link label: feed" in text and "Link description: Needs B" in text
        assert "GUID: g" in text

    @pytest.mark.asyncio
    async def test_following_links_from_a_linked_project(self):
        # Test Project -> Data Platform -> (its links) -> Test Project again: three Project screens stacked
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test() as pilot:
            project, _, tree = await self._open_links(app, pilot)
            tree.move_cursor(_find(tree, "dep"))
            await pilot.press("enter")
            await pilot.pause()
            platform = app.screen
            await pilot.press("ctrl+l")
            await pilot.pause()
            tree = app.screen.query_one("#project_links_tree", Tree)
            tree.move_cursor(_find(tree, "proj-1"))
            await pilot.press("enter")
            await pilot.pause()
            again = app.screen
            assert again.project_guid == "proj-1" and again is not project
            assert len({s.id for s in app.screen_stack}) == len(app.screen_stack)   # every id unique
            await pilot.press("escape")
            await pilot.pause()
            assert app.screen is platform
            await pilot.press("escape")
            await pilot.pause()
            assert app.screen is project


class TestProjectLinkEditing:
    # --- the handler ------------------------------------------------------------

    @pytest.mark.parametrize("direction,method,ends,sentence", [
        ("parents", "set_project_hierarchy", ("proj-1", "other"), "Alpha is now part of Other"),
        ("children", "set_project_hierarchy", ("other", "proj-1"), "Other is now part of Alpha"),
        ("depends_on", "set_project_dependency", ("proj-1", "other"), "Alpha now depends on Other"),
        ("needed_by", "set_project_dependency", ("other", "proj-1"), "Other now depends on Alpha"),
    ])
    def test_add_link_ends_and_message(self, client, direction, method, ends, sentence):
        client.get_project_by_guid.return_value = _element("child", "Project", "No parent yet")
        app = DummyApp()
        assert app.add_project_link("proj-1", "Alpha", direction, "other", "Other") is True
        call = getattr(client, method).call_args
        assert call.args == ends and call.kwargs["body"] is None           # no label or description: no body
        assert app.notices[-1] == (sentence, None)
        client.close_session.assert_called()

    def test_add_link_with_label_and_description(self, client):
        DummyApp().add_project_link("proj-1", "Alpha", "depends_on", "other", "Other", "feed", "Needs its data")
        assert client.set_project_dependency.call_args.kwargs["body"] == {
            "class": "NewRelationshipRequestBody",
            "properties": {"class": "ProjectDependencyProperties", "label": "feed", "description": "Needs its data"}}
        client.get_project_by_guid.return_value = _element("proj-1", "Project", "Alpha")
        DummyApp().add_project_link("proj-1", "Alpha", "parents", "other", "Other", description="Programme")
        assert client.set_project_hierarchy.call_args.kwargs["body"]["properties"] == {
            "class": "ProjectHierarchyProperties", "description": "Programme"}

    @staticmethod
    def _part_of(client, guid, name):
        """Make Egeria say the project being moved is part of this one."""
        client.get_project_by_guid.return_value = {**_element("child", "Project", "Child"),
                                                   "managingProjects": [_project_link(guid, name)]}

    @pytest.mark.parametrize("direction,child,new_parent,messages", [
        ("parents", "proj-1", "other", ["Alpha is now part of Other", "Alpha is no longer part of Old"]),
        ("children", "other", "proj-1", ["Other is now part of Alpha", "Other is no longer part of Old"])])
    def test_moving_a_project_removes_its_old_link(self, client, direction, child, new_parent, messages):
        """Egeria would keep it, hidden behind the new one."""
        self._part_of(client, "old", "Old")
        app = DummyApp()
        assert app.add_project_link("proj-1", "Alpha", direction, "other", "Other") is True
        assert client.get_project_by_guid.call_args.args[0] == child
        changes = [call for call in client.method_calls if "project_hierarchy" in call[0]]
        assert [(call[0], call.args) for call in changes] == [("set_project_hierarchy", (child, new_parent)),
                                                              ("clear_project_hierarchy", (child, "old"))]
        assert [message for message, _ in app.notices] == messages

    def test_linking_to_the_same_parent_keeps_the_link(self, client):
        self._part_of(client, "other", "Other")
        assert DummyApp().add_project_link("proj-1", "Alpha", "parents", "other", "Other") is True
        client.clear_project_hierarchy.assert_not_called()

    def test_nothing_changes_when_the_parent_cannot_be_read(self, client):
        client.get_project_by_guid.side_effect = PyegeriaException("boom")
        assert DummyApp().add_project_link("proj-1", "Alpha", "parents", "other", "Other") is False
        client.set_project_hierarchy.assert_not_called()

    def test_failed_move_keeps_the_old_link(self, client):
        self._part_of(client, "old", "Old")
        client.set_project_hierarchy.side_effect = PyegeriaException("boom")
        assert DummyApp().add_project_link("proj-1", "Alpha", "parents", "other", "Other") is False
        client.clear_project_hierarchy.assert_not_called()

    def test_old_link_that_stays_is_reported(self, client):
        self._part_of(client, "old", "Old")
        client.clear_project_hierarchy.side_effect = PyegeriaException("boom")
        app = DummyApp()
        assert app.add_project_link("proj-1", "Alpha", "parents", "other", "Other") is True   # the new link was made
        assert app.notices[-1][0].startswith("Could not remove the link") and app.notices[-1][1] == "error"

    def test_add_link_to_itself_is_refused(self, client):
        app = DummyApp()
        assert app.add_project_link("proj-1", "Alpha", "depends_on", "proj-1", "Alpha") is False
        client.set_project_dependency.assert_not_called()
        assert app.notices[-1][1] == "warning"

    def test_add_link_failures(self, client):
        app = DummyApp()
        client.set_project_dependency.side_effect = _forbidden()
        assert app.add_project_link("proj-1", "Alpha", "depends_on", "other", "Other") is False
        assert "didn't permit" in app.notices[-1][0] and app.notices[-1][1] == "error"
        client.set_project_dependency.side_effect = PyegeriaException("boom")
        assert app.add_project_link("proj-1", "Alpha", "depends_on", "other", "Other") is False
        assert app.notices[-1][0].startswith("Could not add the link")

    @pytest.mark.parametrize("direction,method,ends,sentence", [
        ("parents", "clear_project_hierarchy", ("proj-1", "other"), "Alpha is no longer part of Other"),
        ("children", "clear_project_hierarchy", ("other", "proj-1"), "Other is no longer part of Alpha"),
        ("depends_on", "clear_project_dependency", ("proj-1", "other"), "Alpha no longer depends on Other"),
        ("needed_by", "clear_project_dependency", ("other", "proj-1"), "Other no longer depends on Alpha"),
    ])
    def test_remove_link(self, client, direction, method, ends, sentence):
        app = DummyApp()
        assert app.remove_project_link("proj-1", "Alpha", direction, "other", "Other") is True
        assert getattr(client, method).call_args.args == ends
        assert app.notices[-1] == (sentence, None)

    def test_remove_link_failures(self, client):
        app = DummyApp()
        client.clear_project_hierarchy.side_effect = _forbidden()
        assert app.remove_project_link("proj-1", "Alpha", "children", "other", "Other") is False
        assert "didn't permit" in app.notices[-1][0]
        client.clear_project_hierarchy.side_effect = PyegeriaException("boom")
        assert app.remove_project_link("proj-1", "Alpha", "children", "other", "Other") is False
        assert app.notices[-1][0].startswith("Could not remove the link")

    # --- the screens ------------------------------------------------------------

    @staticmethod
    async def _open_links(app, pilot, leader=True):
        if leader:
            app.get_project_members.return_value = list(LEADER_ROWS)
        project = ProjectScreen("proj-1", "Test Project")
        await app.push_screen(project)
        await pilot.pause()
        await pilot.press("ctrl+l")
        await pilot.pause()
        links = app.screen
        assert isinstance(links, ProjectLinksScreen)
        return links, links.query_one("#project_links_tree", Tree)

    @staticmethod
    async def _choose(app, pilot, direction, guid, label="", description=""):
        """On the Add Link form: pick the direction, find every project, highlight one and fill the details."""
        form = app.screen
        assert isinstance(form, AddProjectLinkScreen)
        form.query_one("#link_direction", Select).value = direction
        form.query_one("#link_search_input", Input).value = "*"
        form.query_one("#link_search_input", Input).focus()
        await pilot.press("enter")
        await pilot.pause()
        table = form.query_one("#link_projects_table", DataTable)
        table.move_cursor(row=table.get_row_index(guid))
        form.query_one("#link_label_input", Input).value = label
        form.query_one("#link_description_input", Input).value = description
        return form, table

    @pytest.mark.asyncio
    async def test_non_leader_cannot_change_links(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test() as pilot:
            links, _ = await self._open_links(app, pilot, leader=False)
            assert links.query_one("#project_link_buttons").display is False
            assert "leaders" in str(links.query_one("#project_link_edit_text", Static).render())
            await pilot.press("ctrl+n")
            await pilot.pause()
            assert app.screen is links
            await pilot.press("ctrl+d")
            await pilot.pause()
            assert app.screen is links
            app.add_project_link.assert_not_called()

    @pytest.mark.asyncio
    async def test_leader_adds_a_dependency(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test() as pilot:
            links, tree = await self._open_links(app, pilot)
            assert links.query_one("#project_link_buttons").display is True
            tree.move_cursor(_find(tree, branch="depends_on"))
            await pilot.pause()
            await pilot.press("ctrl+n")
            await pilot.pause()
            form = app.screen
            assert form.query_one("#link_direction", Select).value == "depends_on"   # the highlighted branch's
            form, table = await self._choose(app, pilot, "depends_on", "proj-2", "feed", "Needs Beta")
            assert "proj-1" not in [table.get_row_at(i)[2] for i in range(table.row_count)]   # not itself
            await pilot.press("ctrl+s")
            await pilot.pause()
            app.add_project_link.assert_called_once_with("proj-1", "Test Project", "depends_on", "proj-2",
                                                         "Beta Project", "feed", "Needs Beta")
            assert app.screen is links and links.changed is True
            assert _find(tree, "proj-2") is not None                                # reread and rebuilt

    @pytest.mark.asyncio
    async def test_existing_link_is_refused_in_the_form(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        app.link_graph["proj-1"]["depends_on"].append(_link_row("proj-2", "Beta Project"))
        async with app.run_test() as pilot:
            await self._open_links(app, pilot)
            await pilot.press("ctrl+n")
            await pilot.pause()
            form, _ = await self._choose(app, pilot, "depends_on", "proj-2")
            await pilot.press("ctrl+s")
            await pilot.pause()
            assert app.screen is form
            app.add_project_link.assert_not_called()

    @pytest.mark.asyncio
    async def test_new_parent_replaces_the_old_one_once_confirmed(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test() as pilot:
            links, _ = await self._open_links(app, pilot)
            await pilot.press("ctrl+n")
            await pilot.pause()
            form, _ = await self._choose(app, pilot, "parents", "proj-2")
            note = str(form.query_one("#link_direction_note", Static).render())
            assert "already part of Programme" in note and "replaces it" in note
            await pilot.press("ctrl+s")
            await pilot.pause()
            confirm = app.screen
            assert isinstance(confirm, ConfirmRoleActionScreen) and "Programme" in confirm.explanation
            await pilot.press("escape")                                              # cancel: nothing changes
            await pilot.pause()
            assert app.screen is links
            app.add_project_link.assert_not_called()

            await pilot.press("ctrl+n")
            await pilot.pause()
            await self._choose(app, pilot, "parents", "proj-2")
            await pilot.press("ctrl+s")
            await pilot.pause()
            app.screen.query_one("#submit_role_action_btn", Button).press()
            await pilot.pause()
            app.add_project_link.assert_called_once()
            assert app.add_project_link.call_args.args[2:4] == ("parents", "proj-2")

    @pytest.mark.asyncio
    async def test_new_sub_project_that_has_a_parent_moves_once_confirmed(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        app.link_graph["proj-2"] = {"name": "Beta Project", "parents": [_link_row("prog", "Programme")]}
        async with app.run_test() as pilot:
            await self._open_links(app, pilot)
            await pilot.press("ctrl+n")
            await pilot.pause()
            await self._choose(app, pilot, "children", "proj-2")
            await pilot.press("ctrl+s")
            await pilot.pause()
            confirm = app.screen
            assert isinstance(confirm, ConfirmRoleActionScreen) and "moves it from Programme" in confirm.explanation
            confirm.query_one("#submit_role_action_btn", Button).press()
            await pilot.pause()
            assert app.add_project_link.call_args.args[2:4] == ("children", "proj-2")

    @pytest.mark.asyncio
    async def test_new_sub_project_with_no_parent_needs_no_confirmation(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test() as pilot:
            links, _ = await self._open_links(app, pilot)
            await pilot.press("ctrl+n")
            await pilot.pause()
            await self._choose(app, pilot, "children", "proj-3")
            await pilot.press("ctrl+s")
            await pilot.pause()
            assert app.screen is links
            assert app.add_project_link.call_args.args[2:4] == ("children", "proj-3")

    @pytest.mark.asyncio
    async def test_remove_an_own_link_once_confirmed(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test() as pilot:
            links, tree = await self._open_links(app, pilot)
            tree.move_cursor(_find(tree, "sub-b"))
            await pilot.pause()
            await pilot.press("ctrl+d")
            await pilot.pause()
            confirm = app.screen
            assert isinstance(confirm, ConfirmRoleActionScreen)
            assert "Sub B is no longer part of Test Project" in confirm.explanation
            confirm.query_one("#submit_role_action_btn", Button).press()
            await pilot.pause()
            app.remove_project_link.assert_called_once_with("proj-1", "Test Project", "children", "sub-b", "Sub B")
            assert app.screen is links and _find(tree, "sub-b") is None

    @pytest.mark.asyncio
    async def test_only_own_links_can_be_removed(self):
        app = ProjectsHostApp(MY_PROJECT_ROWS)
        async with app.run_test() as pilot:
            links, tree = await self._open_links(app, pilot)
            _find(tree, "sub-a").expand()
            await pilot.pause()
            for node in (_find(tree, "sub-sub"), tree.root, _find(tree, branch="children")):
                tree.move_cursor(node)
                await pilot.pause()
                await pilot.press("ctrl+d")
                await pilot.pause()
                assert app.screen is links
            app.remove_project_link.assert_not_called()
