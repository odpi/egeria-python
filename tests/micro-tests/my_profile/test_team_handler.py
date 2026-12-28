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
from textual.widgets import Button, DataTable, Input, Select, Static

from pyegeria import PyegeriaException
from paging_support import PagedRows
from team_handler import TEAM_LEADER, TEAM_MEMBER, TeamsMixin, create_team_role, shared_team_role
from TeamScreen import TeamScreen, can_lead_team, joinable_roles, leaves_no_leader
from ProjectManageScreens import AddProjectMemberScreen, ChangeAssignmentScreen, ConfirmRemoveMemberScreen
from TeamManageScreens import CreateTeamScreen, EditTeamScreen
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

    @pytest.mark.parametrize("user, may", [("gary", True), ("erin", False)])
    def test_may_delete_team(self, client, user, may):
        app = DummyApp()
        app.user_GUID = user
        assert app.may_delete_team("team") is may
        assert bool(app.notices) is not may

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
        lambda app: app.remove_team_member("team", "peter", "Peter")])
    def test_only_leaders_manage(self, client, call):
        app = self._it(client, leaders=[ERIN], members=[GARY, PETER])
        assert call(app) is False
        for method in (client.update_actor_profile, client.link_person_role_to_profile,
                       client.detach_person_role_from_profile):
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


class TeamHostApp(App):
    def __init__(self, team, user_GUID="gary"):
        super().__init__()
        self.team, self.user_GUID, self.result = team, user_GUID, None
        self.join_team = MagicMock(return_value=True)
        self.update_team = MagicMock(return_value=True)
        self.set_team_member = MagicMock(return_value=True)
        self.remove_team_member = MagicMock(return_value=True)
        self.search_people_for_project = MagicMock(return_value=[("Erin Overview", "q", "erin"), ("Tom", "q", "tom")])

    def get_team(self, guid):
        return self.team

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

    @pytest.mark.parametrize("key, reloads, closed", [("escape", 1, None), ("q", 0, 200)])
    async def test_opening_a_team(self, key, reloads, closed):
        app = TeamsHostApp()
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, TeamScreen) and app.screen.team_guid == "it"
            app.screen.joined = True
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
