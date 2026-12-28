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
from textual.widgets import DataTable, Static

from pyegeria import PyegeriaException
from team_handler import TEAM_LEADER, TEAM_MEMBER, TeamsMixin, create_team_role
from TeamScreen import TeamScreen, can_lead_team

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
        self.notices, self.pushed = [], []

    def notify(self, message, **kwargs):
        self.notices.append((message, kwargs.get("severity")))

    def push_screen(self, screen, callback=None):
        self.pushed.append(screen)


@pytest.fixture
def client():
    with patch("team_handler.Egeria") as egeria:
        client = egeria.return_value
        client.get_actor_profile_by_guid.return_value = IT_TEAM
        client.get_actor_role_by_guid.side_effect = lambda guid, **kwargs: ROLES[guid]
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


class TeamHostApp(App):
    def __init__(self, team, user_GUID="gary"):
        super().__init__()
        self.team, self.user_GUID, self.result = team, user_GUID, None

    def get_team(self, guid):
        return self.team

    def on_mount(self):
        self.push_screen(TeamScreen("team", "Old name"), callback=lambda result: setattr(self, "result", result))


class TestTeamScreen:
    @staticmethod
    def _text(app, widget_id):
        return str(app.screen.query_one(widget_id, Static).render())

    @pytest.mark.parametrize("key", ["escape", "q"])
    async def test_shows_the_team(self, client, key):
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
            assert app.result == 200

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
