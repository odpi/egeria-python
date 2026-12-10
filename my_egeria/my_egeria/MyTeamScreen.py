"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides a set of report specification related functions for my_egeria.

   Author: Peter Coldicott
"""

from textual.app import ComposeResult
from textual.containers import ScrollableContainer
from textual.screen import ModalScreen
from textual.widgets import Header, Footer, Static, DataTable

from pyegeria import Egeria, load_app_config, settings
from profile_utils import set_screen_heading


class MyTeam(ModalScreen):
    """ Display a list of team Members for a Team Leader """

    BINDINGS = [
        ("escape", "back", "Back"),
        ("q", "quit", "Main Menu"),
        ]
    CSS_PATH = "my_profile.tcss"

    def __init__(
        self,
        my_team: list | None = None,
        my_team_properties: list | None = None,
        leader_name: str | None = None,
        *args,
        **kwargs,
    ):
        """Store the team members and team properties to display.

        my_team holds rows of (name, role, GUID), or a single ("Selection Error...", description)
        row; my_team_properties is (display name, qualified name, category, description), padded
        to four entries. leader_name defaults to the configured user.
        """
        super().__init__(*args, **kwargs)
        load_app_config()
        app_user = settings.User_Profile
        self.my_team = my_team or []
        props = list(my_team_properties) if my_team_properties is not None else ["", "", "", ""]
        while len(props) < 4:
            props.append("")
        self.my_team_display_name = props[0]
        self.my_team_qualified_name = props[1]
        self.my_team_category = props[2]
        self.my_team_description = props[3]
        self.leader_name = leader_name or app_user.user_name or "garygeeke"
        self.team_table: DataTable = DataTable(id="team_table")

    def on_mount(self) -> None:
        """When the screen is mounted, fill the team table with the members, or with an error row if there are none."""
        set_screen_heading(self, "My Team")
        if self.my_team:
            if "Selection Error" in self.my_team[0][0]:
                self.team_table.add_column("Error")
                self.team_table.add_column("Description")
                self.team_table.add_row(self.my_team[0][0], self.my_team[0][1])
            else:
                self.team_table.add_column("Name")
                self.team_table.add_column("Role")
                self.team_table.add_column("GUID")
                self.team_table.border_title = f"{self.leader_name}: My Team "
                self.team_table.zebra_stripes = True
                self.team_table.cursor_type = "row"
                for member in self.my_team:
                    self.team_table.add_row(member[0], member[1], member[2])
        else:
            # self.log(f"No team member data for MyTeam Screen", { "my_team": self.my_team})
            self.team_table.add_column("Error")
            self.team_table.add_column("Description")
            self.team_table.add_row("No team members found", "No team members returned from Egeria for this team")

        self.team_table.refresh()

    def compose(self) -> ComposeResult:
        """Lay out the header, the team summary line and the team members table."""
        yield Header()
        yield ScrollableContainer(
            Static(f"Team Members of: {self.my_team_display_name}, {self.my_team_qualified_name}, {self.my_team_category}, {self.my_team_description}"),
            self.team_table
            )
        yield Footer()

    def action_quit(self) -> None:
        """On 'q', close the screen with "200" to return to the main menu."""
        self.dismiss("200")

    def action_back(self) -> None:
        """On escape, close the screen with "201" to go back."""
        self.dismiss(
            "201")

