"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   Unit tests for the Teams mixin and the Team screen (a person belongs to a team
   through a role, which an AssignmentScope relationship links to the team).

   Author: Peter Coldicott
"""

from unittest.mock import MagicMock, patch

import pytest
from textual.app import App
from textual.widgets import Button, DataTable, Input, Select, Static, TextArea, Tree

from pyegeria import PyegeriaException
from paging_support import PagedRows
from team_handler import TEAM_LEADER, TEAM_MEMBER, TeamsMixin, create_team_role, shared_team_role
from CommunityScreen import ElementFeedbackScreen
from ProjectScreen import AddProjectCommentScreen, NewProjectBlogPostScreen
from project_handler import ProjectsMixin
from TeamScreen import TeamScreen, can_lead_team, joinable_roles, leaves_no_leader
from ProjectManageScreens import AddProjectMemberScreen, ChangeAssignmentScreen, ConfirmRemoveMemberScreen
from ProjectRolesScreen import ConfirmRoleActionScreen, ProjectRoleFormScreen
from TeamHierarchyScreen import FindTeamScreen, TeamHierarchyScreen
from TeamManageScreens import ConfirmDeleteTeamScreen, CreateTeamScreen, EditTeamScreen
from TeamRolesScreen import TeamRolesScreen
from TeamsScreen import ConfirmLeaveTeamScreen, TeamsScreen

ROLE_SUPERTYPES = ["ActorRole", "Actor", "Referenceable", "OpenMetadataRoot"]


def _element(guid, type_name, name=None, supertypes=(), **properties):
    return {"elementHeader": {"guid": guid, "type": {"typeName": type_name, "superTypeNames": list(supertypes)}},
            "properties": {"displayName": name, "qualifiedName": f"{type_name}::{guid}", **properties}}


def _link(element, assignment_type=None):
    return {"relationshipProperties": {"assignmentType": assignment_type}, "relatedElement": element}


def _role(guid, name, people, type_name="PersonRole", anchor=None, scopes=()):
    role = _element(guid, type_name, name, ROLE_SUPERTYPES)
    if anchor:
        role["elementHeader"]["anchor"] = {"classificationProperties": {"anchorGUID": anchor}}
    return {**role, "rolePerformers": [_link(person) for person in people], "assignmentScope": [_link(s) for s in scopes]}


GARY = _element("gary", "Person", "Gary Geeke")
ERIN = _element("erin", "Person", "Erin Overview")
PETER = _element("peter", "Person", "Peter Profile")
# As in the sample data, the leader role has no display name
LEADERS = _role("lead-role", None, [GARY])
MEMBERS = _role("member-role", "Members of IT", [PETER, ERIN, GARY], "TeamMember", anchor="team")
ROLES = {"lead-role": LEADERS, "member-role": MEMBERS}


def _team(*links, **extra):
    return {**_element("team", "Team", "IT", description="Runs IT", teamType="Dept"), "assignedActors": list(links), **extra}


# The member role is linked without an assignment type, as Add Team once did
IT_TEAM = _team(_link(LEADERS, "Leader"), _link(MEMBERS), _link(_element("other", "Project", "A project")),
                superTeam=_link(_element("board", "Team", "Board")),
                subTeams=[_link(_element("s2", "Team", "Support")), _link(_element("s1", "Team", "Network"))])


class DummyApp(TeamsMixin):
    view_server, platform_url = "qs-view-server", "https://127.0.0.1:9443"
    user_name, user_password, user_GUID = "garygeeke", "secret", "gary"

    def __init__(self):
        self.notices, self.pushed, self.later = [], [], []

    def notify(self, message, **kwargs):
        self.notices.append((message, kwargs.get("severity")))

    def push_screen(self, screen, callback=None):
        self.pushed.append(screen)

    def call_later(self, callback):
        self.later.append(callback)

    def action_refresh(self):
        pass


@pytest.fixture
def client():
    with patch("team_handler.Egeria") as egeria:
        client = egeria.return_value
        client.get_actor_profile_by_guid.return_value = IT_TEAM
        client.get_actor_role_by_guid.side_effect = lambda guid, **kwargs: ROLES[guid]
        client.__create_qualified_name__ = MagicMock(side_effect=lambda type_name, name: f"{type_name}::{name}")
        client.get_element_by_unique_name.return_value = "No elements found"
        yield client


class TestTeamsMixin:
    def test_get_team(self, client):
        team = DummyApp().get_team("team")
        assert (team["displayName"], team["teamType"], team["identifier"], team["type"]) == ("IT", "Dept", "", "Team")
        assert (team["super_team"], team["sub_teams"], team["complete"]) == ("Board", ["Network", "Support"], True)
        # One row per person; the TeamMember role's missing assignment type is taken from its type
        assert [row[:3] for row in team["members"]] == [
            ("Erin Overview", "Contributor", "Role: Members of IT"),
            ("Gary Geeke", "Leader, Contributor", "Role: PersonRole::lead-role; Role: Members of IT"),
            ("Peter Profile", "Contributor", "Role: Members of IT")]
        assert [(r["name"], r["assignment_type"], r["team_role"], len(r["holders"])) for r in team["roles"]] == [
            ("Members of IT", "Contributor", True, 3), ("PersonRole::lead-role", "Leader", False, 1)]
        client.close_session.assert_called_once()

    def test_directly_linked_person_is_a_member(self, client):
        client.get_actor_profile_by_guid.return_value = _team(_link(ERIN, "Observer"))
        assert DummyApp().get_team("team")["members"] == [
            ("Erin Overview", "Observer", "Direct", "Person::erin", "erin")]

    def test_unreadable_role_is_reported_not_hidden(self, client):
        def read(guid, **kwargs):
            if guid == "member-role":
                raise PyegeriaException(context={"reason": "refused"})
            return ROLES[guid]
        client.get_actor_role_by_guid.side_effect = read
        app = DummyApp()
        team = app.get_team("team")
        assert team["complete"] is False
        assert [row[0] for row in team["members"]] == ["Gary Geeke"]
        assert len(team["roles"]) == 2
        assert "Members of IT" in app.notices[0][0] and app.notices[0][1] == "warning"

    @pytest.mark.parametrize("answer", ["No elements found", PyegeriaException(context={"reason": "down"})])
    def test_unreadable_team(self, client, answer):
        client.get_actor_profile_by_guid.side_effect = [answer]
        app = DummyApp()
        assert app.get_team("team") is None
        assert app.notices[0][1] == "error"

    @pytest.mark.parametrize("members, leads", [
        ([("Gary", "Leader, Contributor", "", "", "gary")], True),
        ([("Gary", "Contributor", "", "", "gary"), ("Erin", "Leader", "", "", "erin")], False),
        ([("Gary", "Deputy Leader", "", "", "gary")], False), ([], False), (None, False)])
    def test_can_lead_team(self, members, leads):
        assert can_lead_team(members, "gary") is leads

    def test_open_team_row(self):
        app, table = DummyApp(), MagicMock()
        table.get_row.return_value = ["Leader", "IT", "Runs IT", "team"]
        app.open_team_row(table, "k")
        assert (app.pushed[0].team_guid, app.pushed[0].team_name) == ("team", "IT")
        table.get_row.return_value = ["", "No teams", "", ""]
        app.open_team_row(table, "k")
        assert len(app.pushed) == 1

    def test_open_team_for_role(self, client):
        teams = [_element("t2", "Team", "Support"), _element("p", "Project", "A project"), _element("t1", "Team", "IT")]
        client.get_actor_role_by_guid.side_effect = [_role("r", "Lead", [], scopes=teams)]
        app = DummyApp()
        app.open_team_for_role("r", "Lead")
        assert app.pushed[0].team_guid == "t1"
        assert "Support" in app.notices[0][0]

    @pytest.mark.parametrize("answer, severity", [
        (_role("r", "Steward", [], scopes=[_element("p", "Project", "A project")]), "warning"),
        ("No elements found", "warning"), (PyegeriaException(context={"reason": "down"}), "error")])
    def test_open_team_for_role_without_a_team(self, client, answer, severity):
        client.get_actor_role_by_guid.side_effect = [answer]
        app = DummyApp()
        app.open_team_for_role("r", "Steward")
        assert app.pushed == []
        assert "Steward" in app.notices[0][0] and app.notices[0][1] == severity

    @pytest.mark.parametrize("kind, type_name, qualified_name", [
        (TEAM_LEADER, "TeamLeader", "TeamLeader::Team::IT"), (TEAM_MEMBER, "TeamMember", "TeamMembers::Team::IT")])
    def test_create_team_role(self, client, kind, type_name, qualified_name):
        client.create_actor_role.return_value = "new-role"
        assert create_team_role(client, "team", "IT", "Team::IT", kind) == "new-role"
        body = client.create_actor_role.call_args.kwargs["body"]
        assert (body["anchorGUID"], body["isOwnAnchor"]) == ("team", False)
        assert (body["properties"]["typeName"], body["properties"]["qualifiedName"]) == (type_name, qualified_name)

    def test_role_that_cannot_be_linked_is_deleted(self, client):
        client.create_actor_role.return_value = "new-role"
        client.link_assignment_scope.side_effect = PyegeriaException(context={"reason": "refused"})
        with pytest.raises(PyegeriaException):
            create_team_role(client, "team", "IT", "Team::IT", TEAM_LEADER)
        client.delete_actor_role.assert_called_once_with("new-role")


def _roles(client, *roles):
    """Make the team consist of these (role, assignment type) links."""
    client.get_actor_profile_by_guid.return_value = _team(*(_link(role, kind) for role, kind in roles))
    by_guid = {role["elementHeader"]["guid"]: role for role, _ in roles}
    client.get_actor_role_by_guid.side_effect = lambda guid, **kwargs: by_guid[guid]


def _shared(kind, people=()):
    """The team's shared leader or member role, linked only to it."""
    name, type_name = ("TeamLeader",) * 2 if kind == TEAM_LEADER else ("TeamMembers", "TeamMember")
    role = _role(f"{name}-guid", name, people, type_name, anchor="team", scopes=[_element("team", "Team", "IT")])
    role["properties"]["qualifiedName"] = f"{name}::Team::team"
    return role


class TestTeamMembership:
    def test_list_my_teams(self, client):
        it, ops = _element("it", "Team", "IT", description="Runs IT"), _element("ops", "Organization", "Acme", ["Team"])
        client.get_my_profile.return_value = {
            "assignmentScope": [_link(ops, "Observer"), _link(_element("p", "Project", "A project"), "Leader")],
            "performsRoles": [
                {"relatedElement": _element("r1", "TeamLeader", "Lead"), "nestedElements": [_link(it, "Leader")]},
                {"relatedElement": _element("r2", "TeamMember", "Members"), "nestedElements": [_link(it)]},
                {"relatedElement": _element("r3", "PersonRole", "Tester")}]}
        assert DummyApp().list_my_teams() == [
            ("Acme", "Observer", "Your profile", "", "ops"),
            ("IT", "Leader, Contributor", "Role: Lead; Role: Members", "Runs IT", "it")]

    @pytest.mark.parametrize("profile, expected", [("No elements found", []), (PyegeriaException(context={}), None)])
    def test_list_my_teams_without_a_profile(self, client, profile, expected):
        client.get_my_profile.side_effect = [profile]
        assert DummyApp().list_my_teams() == expected

    def test_search_matches_anywhere_in_the_name(self, client):
        client.find_actor_profiles.side_effect = lambda **kw: (
            [_element("s", "Team", "Support", teamType="Dept"), _element("a", "Organization", "Acme")]
            if kw["start_from"] == 0 else "No elements found")
        rows = DummyApp().search_teams("finance")
        assert [(row[0], row[1], row[4]) for row in rows] == [("Acme", "Organization", "a"), ("Support", "Dept", "s")]
        sent = client.find_actor_profiles.call_args_list[0].kwargs
        assert (sent["search_string"], sent["starts_with"], sent["metadata_element_type"]) == ("finance", False, "Team")

    def test_search_failure(self, client):
        client.find_actor_profiles.side_effect = PyegeriaException(context={"reason": "down"})
        app = DummyApp()
        assert app.search_teams("x") is None
        assert app.notices[0][1] == "error"

    def test_create_team_and_lead_it(self, client):
        client.create_actor_profile.return_value = "new-team"
        client.create_actor_role.return_value = "lead-role"
        app = DummyApp()
        assert app.create_team("Ops", "Runs ops", "Dept", "") == "new-team"
        properties = client.create_actor_profile.call_args.kwargs["body"]["properties"]
        assert (properties["qualifiedName"], properties["teamType"]) == ("Team::Ops", "Dept")
        assert "identifier" not in properties
        assert client.create_actor_role.call_args.kwargs["body"]["properties"]["typeName"] == "TeamLeader"
        client.link_person_role_to_profile.assert_called_once_with("lead-role", "gary")
        assert app.teams_changed is True

    def test_create_team_without_joining(self, client):
        app = DummyApp()
        assert app.create_team("Ops", "Runs ops", lead=False)
        client.create_actor_role.assert_not_called()
        assert "no leader" in app.notices[0][0]

    def test_created_team_whose_leader_failed_is_still_returned(self, client):
        client.create_actor_profile.return_value = "new-team"
        client.link_person_role_to_profile.side_effect = PyegeriaException(context={"reason": "refused"})
        app = DummyApp()
        assert app.create_team("Ops", "Runs ops") == "new-team"
        assert app.notices[0][1] == "warning"

    @pytest.mark.parametrize("answer", [_element("dup", "Team", "Ops"), {"odd": 1}])
    def test_create_refuses_a_duplicate_or_unclear_name(self, client, answer):
        client.get_element_by_unique_name.return_value = answer
        app = DummyApp()
        assert app.create_team("Ops", "Runs ops") is None
        client.create_actor_profile.assert_not_called()
        assert app.notices[0][1] == "warning"

    def test_join_uses_the_shared_member_role(self, client):
        _roles(client, (_shared(TEAM_MEMBER), "Contributor"))
        app = DummyApp()
        assert app.join_team("team") is True
        client.create_actor_role.assert_not_called()
        client.link_person_role_to_profile.assert_called_once_with("TeamMembers-guid", "gary")
        assert app.teams_changed is True

    def test_join_creates_the_member_role_when_the_team_has_none(self, client):
        _roles(client, (_shared(TEAM_LEADER, [ERIN]), "Leader"))
        client.create_actor_role.return_value = "new-role"
        assert DummyApp().join_team("team") is True
        assert (client.create_actor_role.call_args.kwargs["body"]["properties"]["qualifiedName"]
                == "TeamMembers::Team::team")
        client.link_person_role_to_profile.assert_called_once_with("new-role", "gary")

    def test_member_role_that_was_unlinked_is_linked_again(self, client):
        client.get_element_by_unique_name.return_value = _element("old-role", "TeamMember", "Members")
        team = {"roles": [], "qualifiedName": "Team::team", "displayName": "IT"}
        assert shared_team_role(client, "team", team, TEAM_MEMBER) == "old-role"
        assert client.link_assignment_scope.call_args.args[:2] == ("team", "old-role")
        client.create_actor_role.assert_not_called()

    def test_join_changes_nothing_when_the_role_lookup_is_unclear(self, client):
        _roles(client)
        client.get_element_by_unique_name.return_value = {"odd": 1}
        app = DummyApp()
        assert app.join_team("team") is False
        client.create_actor_role.assert_not_called()
        client.link_person_role_to_profile.assert_not_called()

    @pytest.mark.parametrize("role_guid, joined", [("tester", True), ("gone", False)])
    def test_join_in_a_named_role(self, client, role_guid, joined):
        _roles(client, (_role("tester", "Tester", []), "Contributor"))
        app = DummyApp()
        assert app.join_team("team", role_guid) is joined
        assert client.link_person_role_to_profile.called is joined
        assert "Tester" in app.notices[0][0] or not joined

    def test_leave_ends_every_role_and_direct_link(self, client):
        client.get_actor_profile_by_guid.return_value = _team(
            _link(_shared(TEAM_LEADER), "Leader"), _link(_shared(TEAM_MEMBER)), _link(GARY, "Observer"))
        by_guid = {"TeamLeader-guid": _shared(TEAM_LEADER, [GARY, ERIN]), "TeamMembers-guid": _shared(TEAM_MEMBER, [GARY])}
        client.get_actor_role_by_guid.side_effect = lambda guid, **kwargs: by_guid[guid]
        app = DummyApp()
        assert app.leave_team("team") is True
        assert {c.args[0] for c in client.detach_person_role_from_profile.call_args_list} == set(by_guid)
        assert client.detach_assignment_scope.call_args.args[:2] == ("team", "gary")
        assert app.notices == [("You have left IT", None)]

    def test_only_leader_cannot_leave(self, client):
        _roles(client, (_shared(TEAM_LEADER, [GARY]), "Leader"), (_shared(TEAM_MEMBER, [ERIN]), "Contributor"))
        app = DummyApp()
        assert app.leave_team("team") is False
        client.detach_person_role_from_profile.assert_not_called()
        assert "only leader" in app.notices[0][0]

    def test_role_shared_with_other_work_is_kept(self, client):
        cio = _role("cio", "CIO", [GARY], scopes=[_element("team", "Team", "IT"), _element("p", "Project", "Cloud move")])
        _roles(client, (cio, "Contributor"))
        app = DummyApp()
        assert app.leave_team("team") is False
        client.detach_person_role_from_profile.assert_not_called()
        assert "CIO (also for Cloud move)" in app.notices[0][0]

    def test_leave_failure(self, client):
        _roles(client, (_shared(TEAM_MEMBER, [GARY]), "Contributor"))
        client.detach_person_role_from_profile.side_effect = PyegeriaException(context={"reason": "refused"})
        app = DummyApp()
        assert app.leave_team("team") is False
        assert [severity for _, severity in app.notices] == ["error"]

    @pytest.mark.parametrize("members, alone", [
        ([("G", "Leader", "", "", "gary")], True),
        ([("G", "Leader", "", "", "gary"), ("E", "Contributor", "", "", "erin")], True),
        ([("G", "Leader", "", "", "gary"), ("E", "Leader", "", "", "erin")], False)])
    def test_leaves_no_leader(self, members, alone):
        assert leaves_no_leader(members, "gary") is alone

    def test_joinable_roles_leave_out_leaders_and_the_shared_member_role(self, client):
        _roles(client, (_shared(TEAM_LEADER), "Leader"), (_shared(TEAM_MEMBER), "Contributor"),
               (_role("tester", "Tester", []), "Contributor"))
        assert joinable_roles(DummyApp().get_team("team")) == [("Member", ""), ("Tester", "tester")]

    def test_show_teams_waits_for_the_profile(self, client):
        client.get_my_profile.return_value = {}
        app = DummyApp()
        app.show_teams(find=True)
        assert app.pushed[0].focus_search is True
        app.user_GUID = ""
        app.show_teams()
        assert len(app.pushed) == 1

    def test_main_screen_refreshes_only_after_a_change(self):
        app = DummyApp()
        app.team_callback(200)
        assert app.later == []
        app.teams_changed = True
        app.team_callback(200)
        assert app.later == [app.action_refresh] and app.teams_changed is False


class TestManagingATeam:
    """Leaders edit the team and manage its members; Egeria doesn't stop anyone else, so the app must."""

    @staticmethod
    def _it(client, leaders=(GARY,), members=(PETER,), *more):
        _roles(client, (_shared(TEAM_LEADER, leaders), "Leader"), (_shared(TEAM_MEMBER, members), "Contributor"), *more)
        return DummyApp()

    @pytest.mark.parametrize("call", [
        lambda app: app.update_team("team", {"displayName": "New"}),
        lambda app: app.set_team_member("team", "erin", "Erin", TEAM_MEMBER),
        lambda app: app.remove_team_member("team", "peter", "Peter"),
        lambda app: app.delete_team("team"),
        lambda app: app.create_named_role("team", "Tester", "", TEAM_MEMBER) is not None,
        lambda app: app.update_named_role("team", "TeamMembers-guid", "Crew", "", TEAM_MEMBER),
        lambda app: app.remove_named_role("team", "TeamMembers-guid"),
        lambda app: app.appoint_to_team_role("team", "TeamMembers-guid", "erin", "Erin"),
        lambda app: app.end_team_appointment("team", "TeamMembers-guid", "peter", "Peter")])
    def test_only_leaders_manage(self, client, call):
        app = self._it(client, leaders=[ERIN], members=[GARY, PETER])
        assert call(app) is False
        for method in (client.update_actor_profile, client.link_person_role_to_profile,
                       client.detach_person_role_from_profile, client.delete_actor_profile, client.create_actor_role,
                       client.update_actor_role, client.delete_actor_role, client.link_assignment_scope):
            method.assert_not_called()
        assert "Only a leader of IT" in app.notices[0][0]

    def test_update_sends_only_the_changes(self, client):
        app = self._it(client)
        assert app.update_team("team", {"description": "New", "teamType": "Dept"}) is True
        guid, body = client.update_actor_profile.call_args.args
        assert (guid, body["mergeUpdate"]) == ("team", True)
        assert body["properties"] == {"class": "TeamProperties", "typeName": "Team", "qualifiedName": "Team::team",
                                      "description": "New"}
        client.update_actor_role.assert_not_called()

    def test_clearing_a_detail_resends_the_rest(self, client):
        app = self._it(client)
        assert app.update_team("team", {"teamType": ""}) is True
        body = client.update_actor_profile.call_args.args[1]
        assert body["mergeUpdate"] is False
        assert "teamType" not in body["properties"]
        assert (body["properties"]["displayName"], body["properties"]["description"]) == ("IT", "Runs IT")

    def test_nothing_changed(self, client):
        app = self._it(client)
        assert app.update_team("team", {"displayName": "IT"}) is False
        client.update_actor_profile.assert_not_called()

    def test_rename_renames_roles_named_after_the_team(self, client):
        leader, members = _shared(TEAM_LEADER, [GARY]), _shared(TEAM_MEMBER)
        leader["properties"]["displayName"] = "Leader of IT"
        members["properties"]["displayName"] = "The crew"   # renamed by someone, so left alone
        _roles(client, (leader, "Leader"), (members, "Contributor"))
        client.update_actor_role.side_effect = PyegeriaException(context={"reason": "refused"})
        app = DummyApp()
        assert app.update_team("team", {"displayName": "Tech"}) is True
        client.update_actor_role.assert_called_once()
        assert client.update_actor_role.call_args.args[1]["properties"]["displayName"] == "Leader of Tech"
        assert [severity for _, severity in app.notices] == ["warning", None]

    def test_add_member(self, client):
        app = self._it(client)
        assert app.set_team_member("team", "erin", "Erin", TEAM_MEMBER) is True
        client.link_person_role_to_profile.assert_called_once_with("TeamMembers-guid", "erin")
        client.detach_person_role_from_profile.assert_not_called()
        assert not getattr(app, "teams_changed", False)   # the user's own teams are as they were

    def test_promote_appoints_before_ending_the_old_role(self, client):
        app = self._it(client)
        assert app.set_team_member("team", "peter", "Peter", TEAM_LEADER) is True
        names = [call[0] for call in client.method_calls if "person_role" in call[0]]
        assert names == ["link_person_role_to_profile", "detach_person_role_from_profile"]
        assert client.link_person_role_to_profile.call_args.args == ("TeamLeader-guid", "peter")
        assert client.detach_person_role_from_profile.call_args.args[:2] == ("TeamMembers-guid", "peter")

    @pytest.mark.parametrize("leaders, done", [([GARY], False), ([GARY, ERIN], True)])
    def test_last_leader_is_neither_demoted_nor_removed(self, client, leaders, done):
        app = self._it(client, leaders=leaders)
        assert app.set_team_member("team", "gary", "Gary", TEAM_MEMBER) is done
        assert app.remove_team_member("team", "gary", "Gary") is done
        assert client.detach_person_role_from_profile.called is done
        assert ("only leader" in app.notices[0][0]) is not done

    def test_demoted_person_who_leads_through_another_role_is_reported(self, client):
        app = self._it(client, [GARY, ERIN], [], (_role("chief", "Chief", [ERIN]), "Leader"))
        assert app.set_team_member("team", "erin", "Erin", TEAM_MEMBER) is True
        assert "still leads the team through Chief" in app.notices[0][0]

    def test_direct_link_is_replaced_by_the_role(self, client):
        self._it(client)
        client.get_actor_profile_by_guid.return_value["assignedActors"].append(_link(ERIN, "Observer"))
        assert DummyApp().set_team_member("team", "erin", "Erin", TEAM_MEMBER) is True
        assert client.detach_assignment_scope.call_args.args[:2] == ("team", "erin")

    def test_remove_member(self, client):
        app = self._it(client)
        assert app.remove_team_member("team", "peter", "Peter") is True
        assert client.detach_person_role_from_profile.call_args.args[:2] == ("TeamMembers-guid", "peter")
        assert app.notices == [("Peter has been removed from IT", None)]

    def test_failure_is_reported(self, client):
        app = self._it(client)
        client.link_person_role_to_profile.side_effect = PyegeriaException(context={"reason": "refused"})
        assert app.set_team_member("team", "peter", "Peter", TEAM_LEADER) is False
        client.detach_person_role_from_profile.assert_not_called()
        assert app.notices[0][1] == "error"


class TestNamedRoles:
    """The team's leaders create named roles, appoint people to them and delete them."""

    TESTER = _role("tester", "Tester", [PETER], anchor="team")
    CHIEF = _role("chief", "Chief", [ERIN], anchor="team")
    ELSEWHERE = _role("elsewhere", "Auditor", [ERIN], scopes=[_element("p", "Project", "Audit")])

    def _it(self, client, *more, leaders=(GARY,)):
        _roles(client, (_shared(TEAM_LEADER, leaders), "Leader"), (_shared(TEAM_MEMBER), "Contributor"), *more)
        client.create_actor_role.return_value = "new-role"
        return DummyApp()

    def test_create(self, client):
        app = self._it(client)
        assert app.create_named_role("team", "Tester", "Tests", TEAM_MEMBER) == "new-role"
        body = client.create_actor_role.call_args.kwargs["body"]
        # isOwnAnchor must be False, or the role outlives the team
        assert (body["anchorGUID"], body["isOwnAnchor"]) == ("team", False)
        assert body["properties"] == {"class": "PersonRoleProperties", "typeName": "PersonRole",
                                      "qualifiedName": "PersonRole::team::Tester", "displayName": "Tester",
                                      "description": "Tests"}
        guid, role_guid, link = client.link_assignment_scope.call_args.args
        assert (guid, role_guid, link["properties"]["assignmentType"]) == ("team", "new-role", TEAM_MEMBER)

    def test_create_refuses_a_name_in_use(self, client):
        app = self._it(client, (self.TESTER, "Contributor"))
        assert app.create_named_role("team", "tester", "", TEAM_MEMBER) is None
        client.get_element_by_unique_name.return_value = _element("old", "PersonRole", "Renamed")
        assert app.create_named_role("team", "Original", "", TEAM_MEMBER) is None
        client.create_actor_role.assert_not_called()
        assert "renamed since" in app.notices[1][0]

    def test_role_that_cannot_be_linked_is_deleted(self, client):
        app = self._it(client)
        client.link_assignment_scope.side_effect = PyegeriaException(context={"reason": "refused"})
        assert app.create_named_role("team", "Tester", "", TEAM_MEMBER) is None
        client.delete_actor_role.assert_called_once_with("new-role")
        assert app.notices[0][1] == "error"

    def test_update_sends_only_the_changes(self, client):
        app = self._it(client, (self.TESTER, "Contributor"))
        assert app.update_named_role("team", "tester", "QA", "", TEAM_MEMBER) is True
        properties = client.update_actor_role.call_args.args[1]["properties"]
        assert properties["displayName"] == "QA" and "description" not in properties
        client.link_assignment_scope.assert_not_called()
        client.update_actor_role.reset_mock()
        assert app.update_named_role("team", "tester", "Tester", "", TEAM_LEADER) is True
        client.update_actor_role.assert_not_called()
        assert client.link_assignment_scope.call_args.args[2]["properties"]["assignmentType"] == TEAM_LEADER

    def test_shared_role_keeps_its_type_and_is_not_deleted(self, client):
        app = self._it(client)
        assert app.update_named_role("team", "TeamMembers-guid", "Crew", "", TEAM_LEADER) is True
        client.link_assignment_scope.assert_not_called()
        assert app.remove_named_role("team", "TeamMembers-guid") is False
        client.delete_actor_role.assert_not_called()

    def test_unanchored_shared_roles_are_managed_here(self, client):
        """As in the sample teams."""
        members = _shared(TEAM_MEMBER)
        del members["elementHeader"]["anchor"]
        _roles(client, (_shared(TEAM_LEADER, [GARY]), "Leader"), (members, "Contributor"))
        assert DummyApp().appoint_to_team_role("team", "TeamMembers-guid", "erin", "Erin") is True
        client.link_person_role_to_profile.assert_called_once_with("TeamMembers-guid", "erin")

    def test_other_works_role_is_only_unlinked(self, client):
        app = self._it(client, (self.ELSEWHERE, "Contributor"))
        assert app.appoint_to_team_role("team", "elsewhere", "peter", "Peter") is False
        assert app.end_team_appointment("team", "elsewhere", "erin", "Erin") is False
        assert app.update_named_role("team", "elsewhere", "X", "", TEAM_MEMBER) is False
        assert app.remove_named_role("team", "elsewhere") is True
        assert client.detach_assignment_scope.call_args.args[:2] == ("team", "elsewhere")
        client.delete_actor_role.assert_not_called()

    def test_role_no_longer_linked(self, client):
        app = self._it(client)
        assert app.remove_named_role("team", "gone") is False
        assert "no longer linked" in app.notices[0][0]

    @pytest.mark.parametrize("user", ["gary", "erin"])
    def test_appointing_and_ending_mark_only_the_users_own_teams(self, client, user):
        app = self._it(client, (self.CHIEF, "Leader"))
        assert app.appoint_to_team_role("team", "chief", user, "Someone") is True
        assert app.end_team_appointment("team", "chief", user, "Someone") is True
        assert getattr(app, "teams_changed", False) is (user == "gary")

    def test_failure_is_reported(self, client):
        app = self._it(client, (self.TESTER, "Contributor"))
        client.delete_actor_role.side_effect = PyegeriaException(context={"reason": "refused"})
        assert app.remove_named_role("team", "tester") is False
        assert app.notices[0][1] == "error"

    @pytest.mark.parametrize("change", [
        lambda app: app.remove_named_role("team", "chief"),
        lambda app: app.end_team_appointment("team", "chief", "gary", "Gary"),
        lambda app: app.update_named_role("team", "chief", "Chief", "", TEAM_MEMBER)])
    @pytest.mark.parametrize("others, done", [((), False), ((ERIN,), True)])
    def test_team_keeps_a_leader(self, client, change, others, done):
        app = self._it(client, (_role("chief", "Chief", [GARY], anchor="team"), "Leader"), leaders=others)
        assert change(app) is done
        assert ("with no leader" in app.notices[0][0]) is not done

    def test_someone_who_leads_twice_can_give_up_one_role(self, client):
        app = self._it(client, (_role("chief", "Chief", [GARY], anchor="team"), "Leader"))
        assert app.end_team_appointment("team", "chief", "gary", "Gary") is True

    def test_a_direct_leader_counts(self, client):
        app = self._it(client, (_role("chief", "Chief", [GARY], anchor="team"), "Leader"), leaders=())
        client.get_actor_profile_by_guid.return_value["assignedActors"].append(_link(ERIN, "Leader"))
        assert app.remove_named_role("team", "chief") is True


class TestDeletingATeam:
    def _it(self, client, scopes=()):
        """A team whose shared leader role isn't anchored to it, as in the sample data."""
        leader = _shared(TEAM_LEADER, [GARY])
        del leader["elementHeader"]["anchor"]
        leader["assignmentScope"] += [_link(scope) for scope in scopes]
        _roles(client, (leader, "Leader"), (_shared(TEAM_MEMBER), "Contributor"),
               (TestNamedRoles.ELSEWHERE, "Contributor"))
        return DummyApp()

    def test_shared_roles_go_with_the_team(self, client):
        """Left behind, they would stop a new team with the same name having its own."""
        app = self._it(client)
        assert app.delete_team("team") is True
        client.delete_actor_profile.assert_called_once_with("team")
        # Egeria deletes the anchored member role itself; the role that belongs to other work stays
        client.delete_actor_role.assert_called_once_with("TeamLeader-guid")
        assert app.teams_changed is True and app.notices == [("IT has been deleted", None)]

    def test_shared_role_with_another_use_is_kept(self, client):
        assert self._it(client, [_element("p", "Project", "Audit")]).delete_team("team") is True
        client.delete_actor_role.assert_not_called()

    def test_role_left_behind_is_reported(self, client):
        app = self._it(client)
        client.delete_actor_role.side_effect = PyegeriaException(context={"reason": "refused"})
        assert app.delete_team("team") is True
        assert app.notices == [("IT has been deleted, but not its roles TeamLeader", "warning")]

    def test_failure_leaves_the_roles_alone(self, client):
        app = self._it(client)
        client.delete_actor_profile.side_effect = PyegeriaException(context={"reason": "refused"})
        assert app.delete_team("team") is False
        client.delete_actor_role.assert_not_called()
        assert app.notices[0][1] == "error" and not getattr(app, "teams_changed", False)


def _teams(client, **parents):
    """Make Egeria hold these teams, all led by Gary: name -> the name of the team it is part of, or None."""
    leader = _shared(TEAM_LEADER, [GARY])
    client.get_actor_role_by_guid.side_effect = lambda guid, **kwargs: leader

    def read(guid, **kwargs):
        if guid not in parents:
            raise PyegeriaException(context={"reason": "refused"})
        team = {**_element(guid, "Team", guid, description=f"Does {guid}"), "assignedActors": [_link(leader, "Leader")],
                "subTeams": [_link(_element(sub, "Team", sub)) for sub, parent in parents.items() if parent == guid]}
        if parents[guid]:
            team["superTeam"] = _link(_element(parents[guid], "Team", parents[guid]))
        return team

    client.get_actor_profile_by_guid.side_effect = read


class TestTeamHierarchy:
    def test_chain_runs_from_the_team_to_the_top(self, client):
        _teams(client, board=None, it="board", network="it", support="it")
        chain, complete = DummyApp().get_team_chain("network")
        assert complete is True and [team["name"] for team in chain] == ["network", "it", "board"]
        assert [sub["name"] for sub in chain[1]["subs"]] == ["network", "support"]
        assert (chain[1]["parent"]["guid"], chain[2]["parent"]) == ("board", None)
        client.close_session.assert_called_once()

    def test_chain_stops_at_a_loop(self, client):
        _teams(client, a="b", b="c", c="a")
        chain, complete = DummyApp().get_team_chain("a")
        assert complete is True and [team["name"] for team in chain] == ["a", "b", "c"]

    def test_unreadable_teams_are_reported(self, client):
        _teams(client, it="secret")
        app = DummyApp()
        chain, complete = app.get_team_chain("it")
        assert complete is False and len(chain) == 1
        assert "the team it is part of" in app.notices[0][0]
        assert app.get_team_chain("secret") is None and app.get_team_links("secret") is None

    @pytest.mark.parametrize("parent, sub, answer, words", [
        ("sales", "it", (True, "board"), None),
        ("it", "sales", (True, None), None),
        ("network", "board", (False, None), "already below"),
        ("it", "it", (False, None), "part of itself"),
        ("board", "it", (False, None), "already part of"),
        ("lost", "it", (False, None), "Couldn't check every team above"),
        ("sales", "gone", (False, None), "Could not retrieve")])
    def test_check_sub_team(self, client, parent, sub, answer, words):
        _teams(client, board=None, it="board", network="it", sales=None, lost="secret")
        app = DummyApp()
        allowed, old_parent = app.check_sub_team(parent, parent, sub, sub)
        assert (allowed, old_parent and old_parent["guid"]) == answer
        assert any(words in message for message, _ in app.notices) if words else app.notices == []

    def test_moving_a_team_removes_its_old_link(self, client):
        """Egeria would keep it, hidden behind the new one."""
        _teams(client, board=None, it="board", sales=None)
        app = DummyApp()
        assert app.link_sub_team("it", "sales", "Sales", "it", "IT") is True
        changes = [call for call in client.method_calls if "team_structure" in call[0]]
        assert [(call[0], call.args[:2]) for call in changes] == [
            ("link_team_structure", ("sales", "it")), ("detach_team_structure", ("board", "it"))]
        assert changes[0].args[2]["properties"] == {"class": "TeamStructureProperties"}
        assert [message for message, _ in app.notices] == ["IT is now part of Sales", "IT is no longer part of board"]

    def test_old_link_that_stays_is_reported(self, client):
        _teams(client, board=None, it="board", sales=None)
        client.detach_team_structure.side_effect = PyegeriaException(context={"reason": "refused"})
        app = DummyApp()
        assert app.link_sub_team("it", "sales", "Sales", "it", "IT") is True
        assert "still linked to board" in app.notices[1][0] and app.notices[1][1] == "error"

    def test_failed_link_keeps_the_old_one(self, client):
        _teams(client, board=None, it="board", sales=None)
        client.link_team_structure.side_effect = PyegeriaException(context={"reason": "refused"})
        assert DummyApp().link_sub_team("it", "sales", "Sales", "it", "IT") is False
        client.detach_team_structure.assert_not_called()

    def test_unlink(self, client):
        _teams(client, board=None, it="board")
        app = DummyApp()
        assert app.unlink_sub_team("it", "board", "Board", "it", "IT") is True
        assert client.detach_team_structure.call_args.args[:2] == ("board", "it")
        assert app.notices == [("IT is no longer part of Board", None)]

    def test_loop_is_refused_when_linking(self, client):
        _teams(client, board=None, it="board")
        assert DummyApp().link_sub_team("board", "it", "IT", "board", "Board") is False
        client.link_team_structure.assert_not_called()

    def test_only_leaders_change_links(self, client):
        _teams(client, board=None, it="board", sales=None)
        app = DummyApp()
        app.user_GUID = "erin"
        assert app.link_sub_team("it", "sales", "Sales", "it", "IT") is False
        assert app.unlink_sub_team("it", "board", "Board", "it", "IT") is False
        assert not (client.link_team_structure.called or client.detach_team_structure.called)

    def test_failure_is_reported(self, client):
        _teams(client, board=None, it="board")
        client.detach_team_structure.side_effect = PyegeriaException(context={"reason": "refused"})
        app = DummyApp()
        assert app.unlink_sub_team("it", "board", "Board", "it", "IT") is False
        assert app.notices[0][1] == "error"


POSTS = [("Release 2", "erin", "2026-12-02 09:00", "It [works]", "p2"),
         ("Release 1", "gary", "2026-12-01 09:00", "First one", "p1")]


class TeamHostApp(App):
    def __init__(self, team, user_GUID="gary"):
        super().__init__()
        self.team, self.user_GUID, self.result = team, user_GUID, None
        self.join_team = MagicMock(return_value=True)
        self.update_team = MagicMock(return_value=True)
        self.set_team_member = MagicMock(return_value=True)
        self.remove_team_member = MagicMock(return_value=True)
        self.create_named_role = MagicMock(return_value="chief")
        self.update_named_role = MagicMock(return_value=True)
        self.remove_named_role = MagicMock(return_value=True)
        self.appoint_to_team_role = MagicMock(return_value=True)
        self.end_team_appointment = MagicMock(return_value=True)
        self.delete_team = MagicMock(return_value=True)
        self.search_people_for_project = MagicMock(return_value=[("Erin Overview", "q", "erin"), ("Tom", "q", "tom")])

        self.posts, self.comments = list(POSTS), [("Well done", "Comment", "erin", "2026-12-01 09:00", "c1")]
        self.get_team_blog_posts = MagicMock(side_effect=lambda guid: self.posts)
        self.get_team_comments = MagicMock(side_effect=lambda guid: self.comments)
        self.add_team_blog_post = MagicMock(return_value=True)
        self.add_element_comment = MagicMock(return_value=True)
        self.get_element_feedback = MagicMock(return_value=None)

    def get_team(self, guid):
        return self.team

    def leads_team(self, team):
        return can_lead_team(team["members"], self.user_GUID)

    team_loses_lead = staticmethod(TeamsMixin.team_loses_lead)

    def on_mount(self):
        self.push_screen(TeamScreen("team", "Old name"), callback=lambda result: setattr(self, "result", result))


class TestTeamScreen:
    @staticmethod
    def _text(app, widget_id):
        return str(app.screen.query_one(widget_id, Static).render())

    @pytest.mark.parametrize("key, result", [("escape", 200), ("q", 210)])
    async def test_shows_the_team(self, client, key, result):
        app = TeamHostApp(DummyApp().get_team("team"))
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            assert self._text(app, "#team_title") == "IT"
            assert "Dept" in self._text(app, "#team_details_about")
            place = self._text(app, "#team_details_place")
            assert "Part of: Board" in place and "Network, Support" in place
            assert app.screen.query_one("#team_members_table", DataTable).row_count == 3
            assert app.screen.query_one("#team_roles_table", DataTable).get_row("lead-role")[1:3] == ["Leader", "1 person"]
            assert "Leader, Contributor" in self._text(app, "#team_membership_text")
            await pilot.press(key)
            await pilot.pause()
            assert app.result == result

    @pytest.mark.parametrize("width", [120, 150, 172, 220])
    @pytest.mark.parametrize("user", ["gary", "erin"])
    async def test_the_lists_are_right_below_the_details(self, client, user, width):
        """Also for erin, who sees the note about leaders."""
        app = TeamHostApp(DummyApp().get_team("team"), user_GUID=user)
        async with app.run_test(size=(width, 45)) as pilot:
            await pilot.pause()
            details, members = (app.screen.query_one(f"#team_{name}_container").region for name in ("details", "members"))
            assert members.y - details.bottom <= 4 and members.height >= 8

    @pytest.mark.parametrize("complete, expected", [
        (True, "The team has no members. You are not a member of this team"),
        (False, "You are not in the members that could be read")])
    async def test_no_members(self, client, complete, expected):
        client.get_actor_profile_by_guid.return_value = _team()
        app = TeamHostApp({**DummyApp().get_team("team"), "complete": complete})
        async with app.run_test() as pilot:
            await pilot.pause()
            assert self._text(app, "#team_membership_text") == expected

    async def test_unreadable_team(self):
        app = TeamHostApp(None)
        async with app.run_test() as pilot:
            await pilot.pause()
            assert "could not be read" in self._text(app, "#team_details_about")
            assert self._text(app, "#team_title") == "Old name"

    async def test_join_controls_are_for_people_outside_the_team(self, client):
        _roles(client, (_shared(TEAM_LEADER, [ERIN]), "Leader"), (_role("tester", "Tester", []), "Contributor"))
        outside = DummyApp().get_team("team")
        app = TeamHostApp(outside)
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            controls = app.screen.query_one("#team_join_controls")
            assert controls.display is True
            app.screen.query_one("#team_join_role", Select).value = "tester"
            _roles(client, (_role("tester", "Tester", [GARY]), "Contributor"))
            app.team = DummyApp().get_team("team")
            await pilot.press("ctrl+w")
            await pilot.pause()
            app.join_team.assert_called_once_with("team", "tester")
            assert app.screen.joined is True and controls.display is False
            await pilot.press("ctrl+w")
            assert app.join_team.call_count == 1


class ProjectsAndTeams(DummyApp, ProjectsMixin):
    """Like the app, where TeamsMixin uses ProjectsMixin's blog and comment methods."""


class TestTeamBlogAndComments:
    @pytest.fixture
    def blog(self):
        with patch("project_handler.Egeria") as egeria:
            client = egeria.return_value
            client.get_element_by_unique_name.return_value = "No elements found"
            client.create_note_log.return_value = "log"
            client.get_attached_note_logs.return_value = [_element("log", "NoteLog", "IT Blog")]
            yield client

    def test_first_post_creates_the_blog(self, blog):
        app = ProjectsAndTeams()
        assert app.add_team_blog_post("team", "IT", "Hello", "Text") is True
        created = blog.create_note_log.call_args.kwargs
        assert created["element_guid"] == "team"
        assert created["body"]["properties"]["qualifiedName"] == "NoteLog::team::TeamBlog"
        assert created["body"]["properties"]["displayName"] == "IT Blog"
        assert blog.create_note.call_args.args[0] == "log"
        assert "added to the IT blog" in app.notices[0][0]

    def test_posts_and_comments_are_read(self, blog):
        blog.get_notes_for_note_log.return_value = [_element("p", "BlogEntry", "Hello", description="Text")]
        blog.get_attached_comments.return_value = [_element("c", "Comment", description="Nice")]
        app = ProjectsAndTeams()
        assert [(row[0], row[3], row[4]) for row in app.get_team_blog_posts("team")] == [("Hello", "Text", "p")]
        assert [(row[0], row[4]) for row in app.get_team_comments("team")] == [("Nice", "c")]

    @pytest.mark.parametrize("ending, warnings", [("null, then empty pages", 0), ("never", 2)])
    def test_warns_only_if_the_read_stopped_early(self, blog, ending, warnings):
        """Egeria never confirms the end of these lists. When it returned nothing more, the headings' "at least"
        is enough; when the app stopped reading first, there really may be more."""
        def page(name, type_name):
            def read(*args, start_from=0, **kwargs):
                if start_from and ending != "never":
                    return "No elements found"
                return [_element(f"{name}{start_from}", type_name, name)]
            return read
        blog.get_notes_for_note_log.side_effect = page("post", "BlogEntry")
        blog.get_attached_comments.side_effect = page("comment", "Comment")
        blog.get_attached_note_logs.side_effect = lambda *args, start_from=0, **kwargs: (
            "No elements found" if start_from else [_element("log", "NoteLog", "IT Blog")])
        app = ProjectsAndTeams()
        posts, comments = app.get_team_blog_posts("team"), app.get_team_comments("team")
        assert posts and comments and not (posts.complete or comments.complete)
        assert [severity for _, severity in app.notices] == ["warning"] * warnings

    def test_failures_name_the_team(self, blog):
        for method in ("get_attached_note_logs", "get_attached_comments", "create_note"):
            getattr(blog, method).side_effect = PyegeriaException(context={"reason": "down"})
        app = ProjectsAndTeams()
        assert app.get_team_blog_posts("team") is None and app.get_team_comments("team") is None
        assert app.add_team_blog_post("team", "IT", "Hello", "Text") is False
        assert all("the team's" in message and severity == "error" for message, severity in app.notices)
        assert len(app.notices) == 3


class TestTeamBlogAndCommentsOnScreen:
    """Anyone can post and comment; erin doesn't lead the team."""

    async def _list(self, app, pilot, table_id):
        await pilot.pause()
        table = app.screen.query_one(table_id, DataTable)
        table.focus()
        await pilot.pause()
        return app.screen, table

    async def test_shows_the_posts_and_comments(self, client):
        app = TeamHostApp(DummyApp().get_team("team"), user_GUID="erin")
        async with app.run_test(size=(140, 45)) as pilot:
            screen, table = await self._list(app, pilot, "#team_posts_table")
            assert table.row_count == 2 and screen.query_one("#team_comments_table", DataTable).row_count == 1
            text = screen.query_one("#team_post_text", Static)
            assert str(text.render()) == "It [works]"
            await pilot.press("down")
            await pilot.pause()
            assert str(text.render()) == "First one"

    @pytest.mark.parametrize("posts, comments, posts_say, comments_say", [
        (PagedRows(POSTS, complete=False), PagedRows([], complete=False), "notes (at least 2)", "Comments (none found in"),
        (PagedRows(POSTS), PagedRows([]), "notes  with", "Comments  with")])
    async def test_headings_say_when_a_list_may_be_incomplete(self, client, posts, comments, posts_say, comments_say):
        app = TeamHostApp(DummyApp().get_team("team"))
        app.posts, app.comments = posts, comments
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            assert posts_say in str(app.screen.query_one("#team_posts_heading", Static).render())
            assert comments_say in str(app.screen.query_one("#team_comments_heading", Static).render())

    @pytest.mark.parametrize("complete, words", [(True, "No posts on the blog yet"), (False, "in what Egeria returned")])
    async def test_no_posts(self, client, complete, words):
        app = TeamHostApp(DummyApp().get_team("team"))
        app.posts = PagedRows([], complete=complete)
        async with app.run_test(size=(140, 45)) as pilot:
            screen, _ = await self._list(app, pilot, "#team_posts_table")
            assert words in str(screen.query_one("#team_post_text", Static).render())
            await pilot.press("ctrl+o")
            assert app.screen is screen

    @pytest.mark.parametrize("saved, reads", [(True, 2), (False, 1)])
    async def test_new_post(self, client, saved, reads):
        app = TeamHostApp(DummyApp().get_team("team"), user_GUID="erin")
        app.add_team_blog_post.return_value = saved
        async with app.run_test(size=(140, 45)) as pilot:
            await self._list(app, pilot, "#team_posts_table")
            await pilot.press("ctrl+n")
            await pilot.pause()
            assert isinstance(app.screen, NewProjectBlogPostScreen) and app.screen.area == "Teams"
            app.screen.query_one("#project_blog_post_title_input", Input).value = "News"
            app.screen.query_one("#project_blog_post_text", TextArea).text = "All well"
            await pilot.press("ctrl+s")
            await pilot.pause()
            app.add_team_blog_post.assert_called_once_with("team", "IT", "News", "All well")
            assert app.get_team_blog_posts.call_count == reads

    @pytest.mark.parametrize("key", ["ctrl+n", "enter"])
    async def test_new_comment(self, client, key):
        app = TeamHostApp(DummyApp().get_team("team"), user_GUID="erin")
        async with app.run_test(size=(140, 45)) as pilot:
            await self._list(app, pilot, "#team_comments_table")
            await pilot.press(key)
            await pilot.pause()
            assert isinstance(app.screen, AddProjectCommentScreen) and app.screen.area == "Teams"
            app.screen.query_one("#project_comment_text", TextArea).text = "Thanks"
            await pilot.press("ctrl+s")
            await pilot.pause()
            app.add_element_comment.assert_called_once_with("team", "Thanks", "STANDARD_COMMENT")
            assert app.get_team_comments.call_count == 2

    @pytest.mark.parametrize("button, screen_cls", [
        ("#new_team_blog_post_btn", NewProjectBlogPostScreen), ("#add_team_comment_btn", AddProjectCommentScreen),
        ("#team_post_feedback_btn", ElementFeedbackScreen)])
    async def test_buttons(self, client, button, screen_cls):
        app = TeamHostApp(DummyApp().get_team("team"), user_GUID="erin")
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            app.screen.query_one(button, Button).press()
            await pilot.pause()
            assert isinstance(app.screen, screen_cls)
            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, TeamScreen)
            assert not (app.add_team_blog_post.called or app.add_element_comment.called)

    @pytest.mark.parametrize("key", ["enter", "ctrl+o"])
    async def test_feedback_on_the_highlighted_post(self, client, key):
        app = TeamHostApp(DummyApp().get_team("team"), user_GUID="erin")
        async with app.run_test(size=(140, 45)) as pilot:
            await self._list(app, pilot, "#team_posts_table")
            await pilot.press("down", key)
            await pilot.pause()
            assert isinstance(app.screen, ElementFeedbackScreen)
            app.get_element_feedback.assert_called_with("p1")

    async def test_unreadable_team(self):
        app = TeamHostApp(None)
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            screen = app.screen
            for button in ("#new_team_blog_post_btn", "#add_team_comment_btn"):
                screen.query_one(button, Button).press()
                await pilot.pause()
            assert app.screen is screen
            app.get_team_blog_posts.assert_not_called()


MINE = [("IT", "Leader", "Role: Lead", "Runs IT", "it")]
FOUND = [("IT", "Dept", "", "Team::it", "it"), ("Sales", "Dept", "", "Team::sales", "sales")]


class TeamsHostApp(App):
    def __init__(self, focus_search=False, mine=MINE, found=FOUND):
        super().__init__()
        self.user_GUID, self.result, self.messages = "gary", None, []
        self.search_teams = MagicMock(return_value=found)
        self.list_my_teams = MagicMock(return_value=mine)
        self.get_team = MagicMock(return_value=None)
        self.join_team = MagicMock(return_value=True)
        self.leave_team = MagicMock(return_value=True)
        self.create_team = MagicMock(return_value="new")
        self.teams = TeamsScreen(mine, focus_search)

    def on_mount(self):
        self.push_screen(self.teams, callback=lambda result: setattr(self, "result", result))

    def notify(self, message, **kwargs):
        self.messages.append(message)


class TestTeamsScreen:
    async def test_lists_and_joins(self):
        app = TeamsHostApp()
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            assert app.teams.query_one("#my_teams_table", DataTable).row_count == 1
            found = app.teams.query_one("#teams_found_table", DataTable)
            assert [found.get_row_at(i)[4] for i in range(found.row_count)] == ["sales"]   # not the user's own
            await pilot.press("ctrl+n")
            app.join_team.assert_called_once_with("sales")
            app.list_my_teams.assert_called_once()
            await pilot.press("escape")
            await pilot.pause()
            assert app.result == 200

    async def test_find_team_starts_in_the_search(self):
        app = TeamsHostApp(focus_search=True)
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            assert app.focused.id == "team_search_input"
            await pilot.press(*"fin", "enter")
            app.search_teams.assert_called_with("fin")
            await pilot.press("ctrl+o")   # opens from the found list
            await pilot.pause()
            assert (app.screen.team_guid, app.screen.team_name) == ("sales", "Sales")

    @pytest.mark.parametrize("complete, words", [(True, "No other teams found matching *"), (False, "in what Egeria returned")])
    async def test_empty_search(self, complete, words):
        app = TeamsHostApp(mine=[], found=PagedRows([], complete=complete))
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            assert any(words in message for message in app.messages)
            for key in ("ctrl+n", "ctrl+d", "ctrl+o"):
                await pilot.press(key)
            assert isinstance(app.screen, TeamsScreen)
            app.join_team.assert_not_called()

    @pytest.mark.parametrize("key, flag, reloads, closed", [
        ("escape", "joined", 1, None), ("escape", "edited", 1, None), ("escape", "deleted", 1, None),
        ("q", "joined", 0, 200)])
    async def test_opening_a_team(self, key, flag, reloads, closed):
        app = TeamsHostApp()
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, TeamScreen) and app.screen.team_guid == "it"
            setattr(app.screen, flag, True)
            await pilot.press(key)
            await pilot.pause()
            assert (app.list_my_teams.call_count, app.result) == (reloads, closed)

    async def test_create(self):
        app = TeamsHostApp()
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            await pilot.press("ctrl+t")
            await pilot.pause()
            await pilot.press("ctrl+s")   # nothing entered
            assert isinstance(app.screen, CreateTeamScreen)
            for field, text in (("name", "Ops"), ("description", "Runs ops"), ("type", "Dept")):
                app.screen.query_one(f"#team_{field}_input", Input).value = text
            app.screen.query_one("#team_creator_leads", Select).value = False
            await pilot.press("ctrl+s")
            await pilot.pause()
            app.create_team.assert_called_once_with(name="Ops", description="Runs ops", team_type="Dept",
                                                    identifier="", lead=False)
            app.list_my_teams.assert_called_once()

    @pytest.mark.parametrize("button, leaves", [("#submit_leave_team_btn", True), ("#cancel_leave_team_btn", False)])
    async def test_leave_asks_first(self, button, leaves):
        app = TeamsHostApp()
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            await pilot.press("ctrl+d")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmLeaveTeamScreen)
            assert app.focused.id == "cancel_leave_team_btn"
            app.screen.query_one(button, Button).press()
            await pilot.pause()
            assert app.leave_team.called is leaves


class TestLeadingATeamOnScreen:
    async def _open(self, app, pilot, key, screen_cls):
        await pilot.pause()
        app.team_screen = app.screen
        await pilot.press(key)
        await pilot.pause()
        assert isinstance(app.screen, screen_cls)
        return app.screen

    async def test_controls_are_for_leaders(self, client):
        app = TeamHostApp(DummyApp().get_team("team"), user_GUID="erin")
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            assert app.screen.query_one("#edit_team_btn", Button).disabled is True
            assert app.screen.query_one("#team_member_buttons").display is False
            for key in ("ctrl+t", "ctrl+n", "ctrl+d", "enter"):
                await pilot.press(key)
            assert isinstance(app.screen, TeamScreen)

    async def test_edit(self, client):
        app = TeamHostApp(DummyApp().get_team("team"))
        async with app.run_test(size=(140, 45)) as pilot:
            form = await self._open(app, pilot, "ctrl+t", EditTeamScreen)
            assert form.query_one("#team_type_input", Input).value == "Dept"
            assert form.query_one("#team_creator_leads").display is False
            form.query_one("#team_name_input", Input).value = "Tech"
            form.query_one("#team_type_input", Input).value = ""
            await pilot.press("ctrl+s")
            await pilot.pause()
            app.update_team.assert_called_once_with("team", {"displayName": "Tech", "teamType": ""})
            assert app.team_screen.edited is True

    async def test_add_offers_only_people_outside_the_team(self, client):
        app = TeamHostApp(DummyApp().get_team("team"))
        async with app.run_test(size=(140, 45)) as pilot:
            form = await self._open(app, pilot, "ctrl+n", AddProjectMemberScreen)
            await pilot.press("*", "enter")
            assert form.query_one("#member_people_table", DataTable).row_count == 1
            await pilot.press("ctrl+s")
            await pilot.pause()
            app.set_team_member.assert_called_once_with("team", "tom", "Tom", "Contributor")

    async def test_change_and_remove(self, client):
        app = TeamHostApp(DummyApp().get_team("team"))
        async with app.run_test(size=(140, 45)) as pilot:
            form = await self._open(app, pilot, "enter", ChangeAssignmentScreen)   # the first row, Erin
            form.query_one("#new_assignment_type", Select).value = "Leader"
            await pilot.press("ctrl+s")
            await pilot.pause()
            app.set_team_member.assert_called_once_with("team", "erin", "Erin Overview", "Leader")
            prompt = await self._open(app, pilot, "ctrl+d", ConfirmRemoveMemberScreen)
            assert any("the team is removed" in str(text.render()) for text in prompt.query(Static))
            prompt.query_one("#submit_remove_member_btn", Button).press()
            await pilot.pause()
            app.remove_team_member.assert_called_once_with("team", "erin", "Erin Overview")

    async def test_cancelling_changes_nothing(self, client):
        app = TeamHostApp(DummyApp().get_team("team"))
        async with app.run_test(size=(140, 45)) as pilot:
            for key, screen_cls in (("ctrl+t", EditTeamScreen), ("ctrl+n", AddProjectMemberScreen),
                                    ("enter", ChangeAssignmentScreen), ("ctrl+d", ConfirmRemoveMemberScreen)):
                await self._open(app, pilot, key, screen_cls)
                await pilot.press("escape")
            await pilot.pause()
            assert not (app.update_team.called or app.set_team_member.called or app.remove_team_member.called)
            assert app.screen.edited is False


class TestTeamRolesScreen:
    """Team Roles, opened from the Team screen. The team is led by Gary through its shared role."""

    @staticmethod
    def _app(client, user_GUID="gary", leaders=(GARY,)):
        _roles(client, (_shared(TEAM_LEADER, leaders), "Leader"), (_shared(TEAM_MEMBER, [PETER]), "Contributor"),
               (TestNamedRoles.TESTER, "Contributor"), (TestNamedRoles.ELSEWHERE, "Contributor"))
        return TeamHostApp(DummyApp().get_team("team"), user_GUID)

    @staticmethod
    async def _open(app, pilot, role_guid):
        """Open the roles from the Team screen's list, on the given role."""
        await pilot.pause()
        app.team_screen = app.screen
        table = app.screen.query_one("#team_roles_table", DataTable)
        table.focus()
        table.move_cursor(row=table.get_row_index(role_guid))
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, TeamRolesScreen)
        assert app.screen._selected_role()["guid"] == role_guid
        return app.screen

    async def test_shows_what_is_managed_here(self, client):
        app = self._app(client)
        async with app.run_test(size=(140, 45)) as pilot:
            roles = await self._open(app, pilot, "tester")
            table = roles.query_one("#project_roles_table", DataTable)
            assert {table.get_row_at(i)[0]: table.get_row_at(i)[3] for i in range(4)} == {
                "Auditor": "Elsewhere", "TeamLeader": "Here", "TeamMembers": "Here", "Tester": "Here"}
            assert roles.query_one("#role_holders_table", DataTable).get_row_at(0)[0] == "Peter Profile"

    @pytest.mark.parametrize("user, shown", [("gary", True), ("peter", False)])
    async def test_buttons_are_for_leaders(self, client, user, shown):
        app = self._app(client, user)
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            await pilot.press("ctrl+a")
            await pilot.pause()
            roles = app.screen
            assert roles.query_one("#project_roles_buttons").display is shown
            if not shown:
                for key in ("ctrl+n", "ctrl+t", "ctrl+d"):
                    await pilot.press(key)
                assert app.screen is roles

    async def test_create(self, client):
        app = self._app(client)
        async with app.run_test(size=(140, 45)) as pilot:
            await self._open(app, pilot, "tester")
            await pilot.press("ctrl+n")
            await pilot.pause()
            form = app.screen
            assert isinstance(form, ProjectRoleFormScreen)
            select = form.query_one("#project_role_assignment_type", Select)
            assert [value for _, value in select._options] == ["Contributor", "Leader"] and select.value == "Contributor"
            form.query_one("#project_role_name", Input).value = "Chief"
            select.value = "Leader"
            await pilot.press("ctrl+s")
            await pilot.pause()
            app.create_named_role.assert_called_once_with("team", "Chief", "", "Leader")
            await pilot.press("escape")
            await pilot.pause()
            assert app.screen is app.team_screen and app.team_screen.edited is True

    async def test_shared_role_keeps_its_type_and_cannot_be_deleted(self, client):
        app = self._app(client)
        async with app.run_test(size=(140, 45)) as pilot:
            roles = await self._open(app, pilot, "TeamMembers-guid")
            await pilot.press("ctrl+d")
            await pilot.pause()
            assert app.screen is roles
            await pilot.press("ctrl+t")
            await pilot.pause()
            assert [value for _, value in app.screen.query_one(Select)._options] == ["Contributor"]
            app.screen.query_one("#project_role_name", Input).value = "Crew"
            await pilot.press("ctrl+s")
            await pilot.pause()
            app.update_named_role.assert_called_once_with("team", "TeamMembers-guid", "Crew", "", "Contributor")

    @pytest.mark.parametrize("role", ["tester", "elsewhere"])
    async def test_delete_or_remove(self, client, role):
        app = self._app(client)
        async with app.run_test(size=(140, 45)) as pilot:
            await self._open(app, pilot, role)
            await pilot.press("ctrl+d")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmRoleActionScreen)
            app.screen.query_one("#submit_role_action_btn", Button).press()
            await pilot.pause()
            app.remove_named_role.assert_called_once_with("team", role)

    async def test_appoint_and_end(self, client):
        app = self._app(client)
        async with app.run_test(size=(140, 45)) as pilot:
            roles = await self._open(app, pilot, "tester")
            roles.query_one("#role_holders_table", DataTable).focus()
            await pilot.press("ctrl+n")
            await pilot.pause()
            await pilot.press("*", "enter")
            await pilot.press("ctrl+s")
            await pilot.pause()
            app.appoint_to_team_role.assert_called_once_with("team", "tester", "erin", "Erin Overview")
            roles.query_one("#role_holders_table", DataTable).focus()
            await pilot.press("ctrl+d")
            await pilot.pause()
            app.screen.query_one("#submit_role_action_btn", Button).press()
            await pilot.pause()
            app.end_team_appointment.assert_called_once_with("team", "tester", "peter", "Peter Profile")

    async def test_last_leader_cannot_end_their_appointment(self, client):
        app = self._app(client)
        async with app.run_test(size=(140, 45)) as pilot:
            roles = await self._open(app, pilot, "TeamLeader-guid")
            roles.query_one("#role_holders_table", DataTable).focus()
            await pilot.press("ctrl+d")
            await pilot.pause()
            assert app.screen is roles
            app.end_team_appointment.assert_not_called()

    async def test_giving_up_the_lead_takes_the_buttons_away(self, client):
        app = self._app(client, leaders=(ERIN, GARY))
        async with app.run_test(size=(140, 45)) as pilot:
            roles = await self._open(app, pilot, "TeamLeader-guid")
            holders = roles.query_one("#role_holders_table", DataTable)
            holders.focus()
            holders.move_cursor(row=holders.get_row_index("gary"))
            await pilot.press("ctrl+d")
            await pilot.pause()
            self._app(client, leaders=(ERIN,))
            app.team = DummyApp().get_team("team")
            app.screen.query_one("#submit_role_action_btn", Button).press()
            await pilot.pause()
            assert roles.can_edit is False and roles.query_one("#role_holders_buttons").display is False
            await pilot.press("q")
            await pilot.pause()
            assert app.result == 210


class TestDeletingATeamOnScreen:
    async def test_name_must_be_typed(self, client):
        app = TeamHostApp(DummyApp().get_team("team"))
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            team_screen = app.screen
            team_screen.query_one("#delete_team_btn", Button).press()
            await pilot.pause()
            prompt = app.screen
            assert isinstance(prompt, ConfirmDeleteTeamScreen)
            assert any("3 members keep their profiles" in str(text.render()) for text in prompt.query(Static))
            assert any("The blog has 2 posts that will be lost" in str(text.render()) for text in prompt.query(Static))
            delete = prompt.query_one("#submit_delete_project_btn", Button)
            await pilot.press("I", "enter")
            assert delete.disabled is True and app.screen is prompt
            await pilot.press("T", "enter")
            await pilot.pause()
            app.delete_team.assert_called_once_with("team")
            assert team_screen.deleted is True and app.result == 200

    @pytest.mark.parametrize("answer", ["cancelled", "refused"])
    async def test_team_that_stays(self, client, answer):
        app = TeamHostApp(DummyApp().get_team("team"))
        app.delete_team.return_value = False
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            team_screen = app.screen
            team_screen.query_one("#delete_team_btn", Button).press()
            await pilot.pause()
            await pilot.press(*(["escape"] if answer == "cancelled" else ["I", "T", "enter"]))
            await pilot.pause()
            assert app.screen is team_screen and team_screen.deleted is False
            assert app.delete_team.called is (answer == "refused")

    async def test_only_leaders(self, client):
        app = TeamHostApp(DummyApp().get_team("team"), user_GUID="erin")
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            assert app.screen.query_one("#delete_team_btn", Button).disabled is True

    def test_prompt_names_roles_other_work_uses(self, client):
        role = _role("lead", "Lead", [GARY], anchor="team", scopes=[_element("p", "Project", "Audit")])
        _roles(client, (role, "Leader"))
        assert "Lead (also for Audit)" in ConfirmDeleteTeamScreen(DummyApp().get_team("team"))._what_goes()


class HierarchyHostApp(DummyApp, App):
    """The real TeamsMixin with a fake client, showing IT's Team screen."""
    get_team_blog_posts = get_team_comments = lambda self, guid: []


    def __init__(self, user_GUID="gary"):
        App.__init__(self)
        self.notices, self.user_GUID, self.result = [], user_GUID, None
        self.search_teams = MagicMock(return_value=[(n, "Team", "", f"Team::{n}", n)
                                                    for n in ("board", "it", "network", "sales", "support")])

    push_screen, call_later = App.push_screen, App.call_later

    def on_mount(self):
        self.push_screen(TeamScreen("it", "it"), callback=lambda result: setattr(self, "result", result))


class TestTeamHierarchyScreen:
    TEAMS = {"board": None, "it": "board", "network": "it", "routers": "network", "sales": "board", "support": "it"}

    @staticmethod
    async def _open(app, pilot):
        await pilot.pause()
        app.team_screen = app.screen
        await pilot.press("ctrl+l")
        await pilot.pause()
        await pilot.pause()
        assert isinstance(app.screen, TeamHierarchyScreen)
        return app.screen.query_one("#team_hierarchy_tree", Tree)

    @staticmethod
    def _names(node):
        return [child.data["team"]["name"] for child in node.children]

    @staticmethod
    async def _highlight(pilot, tree, name):
        def find(node):
            return node if node.data["team"]["name"] == name else next(filter(None, map(find, node.children)), None)
        tree.move_cursor(find(tree.root))
        await pilot.pause()

    @staticmethod
    async def _choose(app, pilot, key, name):
        """Open the Find Team form with key, and choose the named team. Returns the teams it offered."""
        await pilot.press(key)
        await pilot.pause()
        assert isinstance(app.screen, FindTeamScreen)
        await pilot.press("*", "enter")
        table = app.screen.query_one("#find_team_table", DataTable)
        offered = [table.get_row_at(i)[0] for i in range(table.row_count)]
        table.move_cursor(row=table.get_row_index(name))
        await pilot.press("ctrl+s")
        await pilot.pause()
        return offered

    @staticmethod
    async def _answer(app, pilot, button="#submit_role_action_btn"):
        assert isinstance(app.screen, ConfirmRoleActionScreen)
        app.screen.query_one(button, Button).press()
        await pilot.pause()
        await pilot.pause()

    async def test_tree_shows_the_team_in_its_place(self, client):
        _teams(client, **self.TEAMS)
        app = HierarchyHostApp()
        async with app.run_test(size=(140, 45)) as pilot:
            tree = await self._open(app, pilot)
            assert tree.root.data["team"]["name"] == "board" and self._names(tree.root) == ["it", "sales"]
            it = tree.root.children[0]
            assert tree.cursor_node is it and "this team" in str(it.label)
            assert self._names(it) == ["network", "support"]
            await self._highlight(pilot, tree, "network")
            assert "Does" not in str(app.screen.query_one("#team_hierarchy_text", Static).render())
            await pilot.press("space")
            await pilot.pause()
            assert self._names(it.children[0]) == ["routers"]
            await self._highlight(pilot, tree, "support")
            await pilot.press("space")
            await pilot.pause()
            assert "no sub-teams" in str(it.children[1].label)

    async def test_loop_already_in_egeria_is_marked(self, client):
        _teams(client, it="top", top="it")
        app = HierarchyHostApp()
        async with app.run_test(size=(140, 45)) as pilot:
            tree = await self._open(app, pilot)
            assert "already above" in str(tree.root.children[0].children[0].label)

    async def test_opening_teams_stacks_them(self, client):
        _teams(client, **self.TEAMS)
        app = HierarchyHostApp()
        async with app.run_test(size=(140, 45)) as pilot:
            tree = await self._open(app, pilot)
            await pilot.press("enter")                    # the current team: nothing to open
            await pilot.pause()
            assert app.screen.query_one("#team_hierarchy_tree") is tree
            await self._highlight(pilot, tree, "board")
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, TeamScreen) and app.screen.team_guid == "board"
            app.screen.edited = True
            await pilot.press("escape")
            await pilot.pause()
            assert app.screen is app.team_screen and app.screen.edited is True
            await self._highlight(pilot, await self._open(app, pilot), "sales")
            await pilot.press("enter")
            await pilot.pause()
            await pilot.press("q")
            await pilot.pause()
            assert app.result == 210

    async def test_new_parent_is_confirmed_when_it_replaces_one(self, client):
        _teams(client, **self.TEAMS)
        app = HierarchyHostApp()
        async with app.run_test(size=(140, 45)) as pilot:
            await self._open(app, pilot)
            assert await self._choose(app, pilot, "ctrl+t", "sales") == ["sales"]   # not itself, its parent or subs
            await self._answer(app, pilot, "#cancel_role_action_btn")
            client.link_team_structure.assert_not_called()
            await self._choose(app, pilot, "ctrl+t", "sales")
            await self._answer(app, pilot)
            assert client.link_team_structure.call_args.args[:2] == ("sales", "it")
            await pilot.press("escape")
            await pilot.pause()
            assert app.team_screen.edited is True

    async def test_add_sub_team(self, client):
        _teams(client, **{**self.TEAMS, "sales": None})
        app = HierarchyHostApp()
        async with app.run_test(size=(140, 45)) as pilot:
            await self._open(app, pilot)
            assert await self._choose(app, pilot, "ctrl+n", "sales") == ["sales"]   # not the teams above it
            await pilot.pause()
            assert client.link_team_structure.call_args.args[:2] == ("it", "sales")

    @pytest.mark.parametrize("highlight, link", [
        ("it", ("board", "it")), ("board", ("board", "it")), ("support", ("it", "support")), ("sales", None)])
    async def test_remove_link(self, client, highlight, link):
        _teams(client, **self.TEAMS)
        app = HierarchyHostApp()
        async with app.run_test(size=(140, 45)) as pilot:
            await self._highlight(pilot, await self._open(app, pilot), highlight)
            await pilot.press("ctrl+d")
            await pilot.pause()
            if link:
                await self._answer(app, pilot)
                assert client.detach_team_structure.call_args.args[:2] == link
            else:
                assert "isn't linked to it directly" in app.notices[-1][0]

    async def test_removing_with_no_parent(self, client):
        _teams(client, it=None)
        app = HierarchyHostApp()
        async with app.run_test(size=(140, 45)) as pilot:
            await self._open(app, pilot)
            await pilot.press("ctrl+d")
            await pilot.pause()
            assert "isn't part of another team" in app.notices[-1][0]

    async def test_only_leaders_change_it(self, client):
        _teams(client, **self.TEAMS)
        app = HierarchyHostApp("erin")
        async with app.run_test(size=(140, 45)) as pilot:
            await self._open(app, pilot)
            hierarchy = app.screen
            assert hierarchy.query_one("#team_hierarchy_buttons").display is False
            for key in ("ctrl+t", "ctrl+n", "ctrl+d"):
                await pilot.press(key)
            assert app.screen is hierarchy

    async def test_unreadable_team(self, client):
        _teams(client)
        app = HierarchyHostApp()
        async with app.run_test(size=(140, 45)) as pilot:
            tree = await self._open(app, pilot)
            assert "could not be read" in str(tree.root.label)
            await pilot.press("enter", "space", "escape")
            await pilot.pause()
            assert app.screen is app.team_screen
