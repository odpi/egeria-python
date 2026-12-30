"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides the forms that create a team and edit its details, and the prompt
   that confirms deleting one, for My Profile.

   Author: Peter Coldicott
"""
from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, ScrollableContainer
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Input, Select, Static

from profile_utils import set_screen_heading
from ProjectManageScreens import ConfirmDeleteProjectScreen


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
        self.dismiss(self._result(values))

    def _result(self, values: dict[str, str]) -> dict:
        """What to dismiss with for the form's values (keyed name, description, type and identifier)."""
        return {"name": values["name"], "description": values["description"], "team_type": values["type"],
                "identifier": values["identifier"], "lead": self.query_one("#team_creator_leads", Select).value}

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


class EditTeamScreen(CreateTeamScreen):
    """The Create Team form, filled with an existing team's details.

    Dismisses with {property: new value, ...} for the fields the user changed ("" for one they cleared), or None
    if cancelled.
    """

    BINDINGS = [
        ("escape", "cancel", "Back"),
        ("ctrl+s", "submit", "Save"),
    ]

    # Each input's name in the form, and the team property it edits
    FIELDS = {"name": "displayName", "description": "description", "type": "teamType", "identifier": "identifier"}

    def __init__(self, team: dict, *args, **kwargs):
        """Store the team, as get_team returned it."""
        super().__init__(*args, **kwargs)
        self.team = team

    def on_mount(self) -> None:
        """Turn the form into an edit form: its heading, button and values, without the choice of who leads."""
        super().on_mount()
        set_screen_heading(self, f"Teams - Edit {self.team['displayName']}")
        self.query_one("#create_team_title", Static).update("Edit Team")
        self.query_one("#submit_create_team_btn", Button).label = "Save"
        self.query_one("#team_creator_leads", Select).display = False
        for field, key in self.FIELDS.items():
            self.query_one(f"#team_{field}_input", Input).value = str(self.team[key])

    def _result(self, values: dict[str, str]) -> dict:
        """The team's properties that the form changes, with their new values."""
        return {key: values[field] for field, key in self.FIELDS.items() if values[field] != str(self.team[key])}


class ConfirmDeleteTeamScreen(ConfirmDeleteProjectScreen):
    """Confirmation shown before a leader deletes a team: Delete stays disabled until the team's name is typed
    exactly.

    Dismisses with True to delete it, False to cancel.
    """

    KIND = "Team"

    def __init__(self, team: dict, post_count: int | None = 0, *args, **kwargs):
        """Store the team, as get_team returned it, and how many blog posts it has (None if they
        haven't been read)."""
        super().__init__(team["displayName"], len(team["members"]), post_count, *args, **kwargs)
        self.team = team

    def _what_goes(self) -> str:
        """What is deleted with the team, and what isn't."""
        text = (f"The team's own roles, its blog and its comments are deleted with it. Its {self._plural(self.member_count, 'member')} keep "
                f"their profiles, and its sub-teams are not deleted: only their links to the team are removed.{self._posts_lost()}")
        shared = [f"{role['name']} (also for {', '.join(role['also_for'])})" for role in self.team["roles"]
                  if role["team_role"] and role["also_for"]]
        return text + (f" That includes roles other work uses: {'; '.join(shared)}." if shared else "")
