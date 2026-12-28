"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides the Team view screen (details, members and roles) for My Profile.

   Author: Peter Coldicott
"""
from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, ScrollableContainer, Vertical
from textual.markup import escape
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Footer, Header, Select, Static

from profile_utils import set_screen_heading

# The assignment type that lets a member manage the team
LEADER_ASSIGNMENT_TYPE = "Leader"
# The "Join as" choice for a member with no role of their own: the team's shared member role
PLAIN_MEMBER = ""
# The qualified name of a team's shared member role
MEMBER_ROLE_QN = "TeamMembers::{team_qualified_name}"


def can_lead_team(members: list | None, user_guid: str) -> bool:
    """True if the user is one of the team's leaders.

    members holds the (name, assignment types, member through, qualified name, GUID) rows that get_team
    returns, where assignment types is a ", "-separated list.
    """
    return any(row[4] == user_guid and LEADER_ASSIGNMENT_TYPE in str(row[1]).split(", ") for row in members or [])


def leaves_no_leader(members: list, person_guid: str) -> bool:
    """True if the team would have no leader without this person."""
    return not any(can_lead_team([row], row[4]) for row in members if row[4] != person_guid)


def joinable_roles(team: dict) -> list[tuple[str, str]]:
    """The "Join as" choices as (label, role GUID): a plain member, then each of the team's other roles. Leading
    roles are left out, because a team's leaders choose its leaders; so is the shared member role, which is what
    a plain member gets."""
    shared = MEMBER_ROLE_QN.format(team_qualified_name=team["qualifiedName"])
    return [("Member", PLAIN_MEMBER)] + [
        (role["name"], role["guid"]) for role in team["roles"]
        if role["assignment_type"] != LEADER_ASSIGNMENT_TYPE and role["qualified_name"] != shared]


def team_columns(team: dict) -> tuple[str, str]:
    """The Details panel's two columns of Rich text: what the team is, and its description and place in the
    hierarchy."""
    def line(label: str, value: str) -> str:
        """One 'Label: value' line, with an unset value shown dimmed."""
        return f"[b]{label}:[/b] {escape(str(value))}" if value else f"[b]{label}:[/b] [dim]not set[/dim]"

    about = [line("Kind", team["type"]), line("Team Type", team["teamType"]), line("Identifier", team["identifier"]),
             line("Qualified Name", team["qualifiedName"])]
    place = [line("Description", team["description"]), line("Part of", team["super_team"] or "no other team"),
             line("Sub-teams", ", ".join(team["sub_teams"]) or "none")]
    return "\n".join(about), "\n".join(place)


class TeamScreen(ModalScreen):
    """One team: its details, its members and its roles, and joining it.

    The Egeria work is done by the app's TeamsMixin (get_team, join_team); this screen only drives it.
    Dismisses with 200 to go back to the teams list, or 210 to go on to the main screen. joined is True once the
    user has joined the team from this screen.
    """

    BINDINGS = [
        ("escape", "back", "Back"),
        ("q", "quit", "Main Menu"),
        ("ctrl+w", "join", "Join Team"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, team_guid: str, team_name: str, *args, **kwargs):
        """Store the GUID and name of the team to show."""
        kwargs.setdefault("id", "team_screen")
        super().__init__(*args, **kwargs)
        self.team_guid = team_guid
        self.team_name = team_name
        # The team as get_team returned it; None until read, or if it couldn't be
        self.team: dict | None = None
        self.joined = False

    def compose(self) -> ComposeResult:
        """Build the details, members and roles sections."""
        yield Header(show_clock=True)
        yield Static(self.team_name, classes="span-3", id="team_title", markup=False)
        yield Vertical(
            Static("[b]Details[/b]"),
            Horizontal(
                Static("", id="team_details_about", classes="team_details_column"),
                Static("", id="team_details_place", classes="team_details_column"),
                id="team_details_columns",
            ),
            id="team_details_container",
        )
        yield ScrollableContainer(
            Static("[b]Members[/b]  [dim](everyone who holds one of the team's roles)[/dim]"),
            DataTable(id="team_members_table", zebra_stripes=True, cursor_type="row"),
            Static("", id="team_membership_text"),
            Horizontal(
                Select([("Member", PLAIN_MEMBER)], value=PLAIN_MEMBER, allow_blank=False, id="team_join_role"),
                Button("Join Team", id="team_join_btn", variant="primary"),
                id="team_join_controls",
            ),
            id="team_members_container",
        )
        yield ScrollableContainer(
            Static("[b]Roles[/b]  [dim](linked to the team)[/dim]"),
            DataTable(id="team_roles_table", zebra_stripes=True, cursor_type="row"),
            id="team_roles_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading, add each table's columns and load the team."""
        set_screen_heading(self, f"Team - {self.team_name}")
        self.query_one("#team_members_table", DataTable).add_columns(
            "Name", "Assignment Type", "Member Through", "Qualified Name", "GUID")
        self.query_one("#team_roles_table", DataTable).add_columns(
            "Role", "Assignment Type", "Held By", "Type", "GUID")
        self._load_team()
        self.query_one("#team_members_table", DataTable).focus()

    def _load_team(self) -> None:
        """Show the team's details, members and roles, or say it couldn't be read."""
        self.team = self.app.get_team(self.team_guid)
        if self.team is None:
            self.query_one("#team_details_about", Static).update("[dim]The team could not be read[/dim]")
            self.query_one("#team_join_controls", Horizontal).display = False
            return
        if self.team["displayName"] and self.team["displayName"] != self.team_name:
            self.team_name = self.team["displayName"]
            self.query_one("#team_title", Static).update(self.team_name)
            set_screen_heading(self, f"Team - {self.team_name}")
        about, place = team_columns(self.team)
        self.query_one("#team_details_about", Static).update(about)
        self.query_one("#team_details_place", Static).update(place)

        members_table = self.query_one("#team_members_table", DataTable)
        members_table.clear()
        for row in self.team["members"]:
            members_table.add_row(*row, key=row[4])
        roles_table = self.query_one("#team_roles_table", DataTable)
        roles_table.clear()
        for role in self.team["roles"]:
            held_by = len(role["holders"])
            roles_table.add_row(role["name"], role["assignment_type"], f"{held_by} {'person' if held_by == 1 else 'people'}",
                                role["type"], role["guid"], key=role["guid"])
        self.query_one("#team_membership_text", Static).update(self._membership_text())
        self.query_one("#team_join_controls", Horizontal).display = self._my_row() is None
        self.query_one("#team_join_role", Select).set_options(joinable_roles(self.team))

    def _my_row(self) -> tuple | None:
        """The user's own members row, or None if they aren't a member."""
        return next((row for row in self.team["members"] if row[4] == self.app.user_GUID), None)

    def _membership_text(self) -> str:
        """How the user takes part in the team, allowing for members that couldn't be read."""
        mine = self._my_row()
        if mine:
            text = f"You are a member with assignment type: {mine[1] or 'not set'}"
        elif self.team["complete"]:
            text = "You are not a member of this team"
        else:
            text = "You are not in the members that could be read"
        return text if self.team["members"] or not self.team["complete"] else f"The team has no members. {text}"

    def action_back(self) -> None:
        """Escape goes back, dismissing with 200."""
        self.dismiss(200)

    def action_quit(self) -> None:
        """q goes straight back to the main screen, dismissing with 210."""
        self.dismiss(210)

    def action_join(self) -> None:
        """Join the team in the chosen role (Ctrl+W or the Join Team button), then show its new members."""
        if self.team is None:
            self.notify("The team could not be read, so you can't join it from here", timeout=5, severity="warning")
        elif self._my_row():
            self.notify("You are already a member of this team", timeout=5, severity="warning")
        elif self.app.join_team(self.team_guid, self.query_one("#team_join_role", Select).value):
            self.joined = True
            self._load_team()

    @on(Button.Pressed, "#team_join_btn")
    def handle_join_button(self, event: Button.Pressed) -> None:
        """Join the team when the Join Team button is pressed."""
        self.action_join()
