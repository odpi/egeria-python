"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides the Work with Teams screen for My Profile.

   Author: Peter Coldicott
"""
from textual import events, on
from textual.app import ComposeResult
from textual.containers import Horizontal, ScrollableContainer
from textual.markup import escape
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Footer, Header, Input, Select, Static

from paging_support import is_complete, none_words
from profile_utils import set_screen_heading
from TeamScreen import TeamScreen


class CreateTeamScreen(ModalScreen):
    """Collect the details of a new team, and whether the user leads it.

    Dismisses with {"name", "description", "team_type", "identifier", "lead"}, or None if cancelled.
    """

    BINDINGS = [
        ("escape", "cancel", "Back"),
        ("ctrl+s", "submit", "Create"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, *args, **kwargs):
        """Create the screen with its fixed id."""
        super().__init__(*args, **kwargs, id="create_team_screen")

    def compose(self) -> ComposeResult:
        """Build the form: name, description, team type, identifier, the user's part in it, and the buttons."""
        yield Header(show_clock=True)
        yield Static("Create Team", classes="span-3", id="create_team_title")
        yield ScrollableContainer(
            Horizontal(
                Input(placeholder="Name of the team *", id="team_name_input"),
                Input(placeholder="What the team does *", id="team_description_input"),
            ),
            Horizontal(
                Input(placeholder="Team type, such as Dept", id="team_type_input"),
                Input(placeholder="Identifier, such as a department number", id="team_identifier_input"),
            ),
            Select([("Lead the team", True), ("Don't join (the team will have no leader)", False)], value=True,
                   allow_blank=False, id="team_creator_leads"),
            Horizontal(
                Button("Create", id="submit_create_team_btn", variant="primary"),
                Button("Cancel", id="cancel_create_team_btn", variant="warning"),
            ),
            id="create_team_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading and focus the name input."""
        set_screen_heading(self, "Teams - Create Team")
        self.query_one("#team_name_input", Input).focus()

    def action_submit(self) -> None:
        """Dismiss with the team's details, or warn if the name or description is empty (Ctrl+S or Create)."""
        values = {key: self.query_one(f"#team_{key}_input", Input).value.strip()
                  for key in ("name", "description", "type", "identifier")}
        if not values["name"] or not values["description"]:
            self.notify("Please enter both a name and a description for the team", timeout=5, severity="warning")
            return
        self.dismiss({"name": values["name"], "description": values["description"], "team_type": values["type"],
                      "identifier": values["identifier"],
                      "lead": self.query_one("#team_creator_leads", Select).value})

    def action_cancel(self) -> None:
        """Dismiss with None (Escape or the Cancel button)."""
        self.dismiss(None)

    @on(Button.Pressed, "#submit_create_team_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """Submit the team when the Create button is pressed."""
        self.action_submit()

    @on(Button.Pressed, "#cancel_create_team_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """Cancel when the Cancel button is pressed."""
        self.action_cancel()


class ConfirmLeaveTeamScreen(ModalScreen[bool]):
    """Confirmation prompt shown before the user leaves a team. Dismisses with True to leave, False to cancel."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, team_name: str, through: str, *args, **kwargs):
        """Store the team's name and what makes the user a member ("; "-separated roles)."""
        super().__init__(*args, **kwargs, id="confirm_leave_team_screen")
        self.team_name = team_name
        self.through = through

    def compose(self) -> ComposeResult:
        """Build the prompt with Leave and Cancel buttons."""
        yield Header(show_clock=True)
        yield Static("Leave Team", classes="span-3", id="confirm_leave_team_title")
        yield ScrollableContainer(
            Static(f"[b]Leave {escape(self.team_name)}?[/b]"),
            Static(f"This ends your part in it through: {self.through}", markup=False),
            Static("The team and its roles are not changed, only your part in them."),
            Horizontal(
                Button("Leave", id="submit_leave_team_btn", variant="error"),
                Button("Cancel", id="cancel_leave_team_btn", variant="primary"),
            ),
            id="confirm_leave_team_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading and focus Cancel, so leaving needs a deliberate choice."""
        set_screen_heading(self, f"Teams - Leave {self.team_name}")
        self.query_one("#cancel_leave_team_btn", Button).focus()

    def action_cancel(self) -> None:
        """Dismiss with False when Escape is pressed."""
        self.dismiss(False)

    @on(Button.Pressed, "#submit_leave_team_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """Dismiss with True when the Leave button is pressed."""
        self.dismiss(True)

    @on(Button.Pressed, "#cancel_leave_team_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """Dismiss with False when the Cancel button is pressed."""
        self.dismiss(False)


class TeamsScreen(ModalScreen):
    """The user's teams and the means to find, join, create and leave teams.

    The Egeria work is done by the app's TeamsMixin (list_my_teams, search_teams, create_team, join_team,
    leave_team); this screen only drives it. Joining here makes the user a plain member; a team's other roles are
    offered on its own screen. Dismisses with 200.
    """

    BINDINGS = [
        ("escape", "quit", "Back"),
        ("q", "quit", "Main Menu"),
        ("ctrl+o", "open_team", "Open Team"),
        ("ctrl+n", "join_team", "Join Team"),
        ("ctrl+t", "create_team", "Create Team"),
        ("ctrl+d", "leave_team", "Leave Team"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, my_teams: list[tuple[str, str, str, str, str]], focus_search: bool = False, *args, **kwargs):
        """Store the user's teams, as list_my_teams returned them, and whether to start in the search input."""
        super().__init__(*args, id="teams_screen", **kwargs)
        self.my_teams = my_teams
        self.focus_search = focus_search
        self.search_string = "*"
        self.last_active_table = "teams_found_table" if focus_search else "my_teams_table"

    def compose(self) -> ComposeResult:
        """Build the user's teams list with its buttons, and the find-teams search and results."""
        yield Header(show_clock=True)
        yield Static("Teams", classes="span-3", id="teams_title")
        yield ScrollableContainer(
            Static("[b]The teams you belong to[/b]  [dim]Enter or ctrl+o opens one (details, members and roles); "
                   "ctrl+d leaves; ctrl+t creates a new team[/dim]"),
            DataTable(id="my_teams_table", zebra_stripes=True, cursor_type="row"),
            Horizontal(
                Button("Open Team", id="open_my_team_btn", variant="primary"),
                Button("Create Team", id="create_team_btn", variant="primary"),
                Button("Leave Team", id="leave_team_btn", variant="error"),
                id="my_teams_buttons",
            ),
            id="my_teams_container",
        )
        yield ScrollableContainer(
            Static("[b]Find other teams[/b]  [dim]enter a search term ('*' for all) and press return; ctrl+n joins "
                   "the highlighted team as a member; Enter or ctrl+o opens it, to join in another role[/dim]"),
            Input(placeholder="Search term or *", id="team_search_input"),
            DataTable(id="teams_found_table", zebra_stripes=True, cursor_type="row"),
            Horizontal(
                Button("Join Team", id="join_team_btn", variant="primary"),
                Button("Open Team", id="open_found_team_btn", variant="primary"),
                id="found_teams_buttons",
            ),
            id="find_teams_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading, add the tables' columns, fill the user's teams and list the others."""
        set_screen_heading(self, "Teams")
        self.query_one("#my_teams_table", DataTable).add_columns(
            "Name", "Assignment Type", "Through", "Description", "GUID")
        self.query_one("#teams_found_table", DataTable).add_columns(
            "Name", "Type", "Description", "Qualified Name", "GUID")
        self._fill_my_table()
        self._search()
        self.query_one("#team_search_input" if self.focus_search else "#my_teams_table").focus()

    def _fill_my_table(self) -> None:
        """Fill the user's teams table, telling them if they belong to none."""
        table = self.query_one("#my_teams_table", DataTable)
        table.clear()
        for row in self.my_teams:
            table.add_row(*row, key=row[4])
        if not self.my_teams:
            self.notify("You don't belong to any teams yet - find one to join", timeout=5)

    def _search(self) -> None:
        """Run the current search, listing only teams the user doesn't already belong to."""
        found = self.app.search_teams(self.search_string)
        if found is None:
            return
        table = self.query_one("#teams_found_table", DataTable)
        table.clear()
        mine = {row[4] for row in self.my_teams}
        for row in found:
            if row[4] not in mine:
                table.add_row(*row, key=row[4])
        if table.row_count == 0:
            self.notify(none_words("other teams", complete=is_complete(found), matching=self.search_string),
                        timeout=10, severity="warning")
        elif getattr(found, "note", None):
            self.notify(found.note, timeout=10, severity="warning")

    def _reload(self) -> None:
        """Re-read the user's teams, refill their table and re-run the search."""
        rows = self.app.list_my_teams()
        if rows is not None:
            self.my_teams = rows
            self._fill_my_table()
        self._search()

    def _highlighted(self, table_id: str, nothing: str) -> list | None:
        """The row under the named table's cursor; if the table is empty, None, having warned with nothing."""
        table = self.query_one(f"#{table_id}", DataTable)
        if table.row_count:
            return table.get_row_at(table.cursor_row)
        self.notify(nothing, timeout=5, severity="warning")
        return None

    def on_descendant_focus(self, event: events.DescendantFocus) -> None:
        """Track which list was last active, for Ctrl+O. The search input counts as the found list."""
        if isinstance(event.widget, DataTable):
            self.last_active_table = event.widget.id
        elif event.widget.id == "team_search_input":
            self.last_active_table = "teams_found_table"

    def action_quit(self) -> None:
        """Close the screen (Escape or q), dismissing with 200."""
        self.dismiss(200)

    # --- opening ---------------------------------------------------------------

    def _open(self, table_id: str) -> None:
        """Open a Team screen for the named table's highlighted row."""
        row = self._highlighted(table_id, "There is no team to open")
        if row is None:
            return
        team_screen = TeamScreen(row[4], row[0])

        def on_close(result) -> None:
            """Go on to the main screen if the user pressed q there; reload the lists if they joined the team."""
            if result == 210:
                self.dismiss(200)
            elif team_screen.joined:
                self._reload()

        self.app.push_screen(team_screen, callback=on_close)

    def action_open_team(self) -> None:
        """Open the highlighted team in whichever list was last active."""
        self._open(self.last_active_table)

    @on(DataTable.RowSelected)
    def handle_team_selected(self, event: DataTable.RowSelected) -> None:
        """Open a team when its row is selected in either list."""
        self._open(event.data_table.id)

    @on(Button.Pressed, "#open_my_team_btn")
    def handle_open_mine_button(self, event: Button.Pressed) -> None:
        """Open the highlighted one of the user's teams."""
        self._open("my_teams_table")

    @on(Button.Pressed, "#open_found_team_btn")
    def handle_open_found_button(self, event: Button.Pressed) -> None:
        """Open the highlighted found team."""
        self._open("teams_found_table")

    # --- finding and joining -----------------------------------------------------

    @on(Input.Submitted, "#team_search_input")
    def handle_search_submitted(self, event: Input.Submitted) -> None:
        """Run the search when return is pressed in the search input."""
        self.search_string = event.value.strip() or "*"
        self._search()

    def action_join_team(self) -> None:
        """Join the highlighted found team as a plain member (Ctrl+N or the Join Team button)."""
        row = self._highlighted("teams_found_table", "There is no team to join - try another search")
        if row is not None and self.app.join_team(row[4]):
            self._reload()

    @on(Button.Pressed, "#join_team_btn")
    def handle_join_button(self, event: Button.Pressed) -> None:
        """Join the highlighted found team when the Join Team button is pressed."""
        self.action_join_team()

    # --- creating and leaving ------------------------------------------------------

    def action_create_team(self) -> None:
        """Open the Create Team screen and create the team it returns (Ctrl+T or the Create Team button)."""
        def on_create(team: dict | None) -> None:
            """Create the team via the app and reload the lists if it succeeded."""
            if team and self.app.create_team(**team):
                self._reload()

        self.app.push_screen(CreateTeamScreen(), callback=on_create)

    @on(Button.Pressed, "#create_team_btn")
    def handle_create_button(self, event: Button.Pressed) -> None:
        """Open the Create Team screen when the Create Team button is pressed."""
        self.action_create_team()

    def action_leave_team(self) -> None:
        """Leave the highlighted one of the user's teams after confirmation (Ctrl+D or the Leave Team button)."""
        row = self._highlighted("my_teams_table", "There is no team to leave")
        if row is None:
            return

        def on_confirm(proceed: bool | None) -> None:
            """Leave the team via the app once confirmed, and reload the lists if anything changed."""
            if proceed and self.app.leave_team(row[4]):
                self._reload()

        self.app.push_screen(ConfirmLeaveTeamScreen(row[0], row[2]), callback=on_confirm)

    @on(Button.Pressed, "#leave_team_btn")
    def handle_leave_button(self, event: Button.Pressed) -> None:
        """Leave the highlighted team when the Leave Team button is pressed."""
        self.action_leave_team()
