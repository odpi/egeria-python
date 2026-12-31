"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides the Work with Projects screen for My Profile.

   Author: Peter Coldicott
"""
from textual import events, on
from textual.app import ComposeResult
from textual.containers import ScrollableContainer, Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Header, Static, Footer, Input, Button, Select, TextArea

from ProjectScreen import ProjectScreen, JOIN_ASSIGNMENT_TYPES
from paging_support import early_stop_note, heading_count, is_complete, none_words
from plain_text import DataTable, styled
from profile_utils import set_screen_heading

# The "Linked Through" value of a membership held by the user's own profile, which they can leave
DIRECT_LINK = "Your profile"
# Whoever creates a project manages it, so they may also lead it
CREATOR_ASSIGNMENT_TYPES = ["Leader", "ProjectManager"] + JOIN_ASSIGNMENT_TYPES
PROJECT_TYPES = ["Project", "Campaign", "Task", "PersonalProject", "StudyProject", "Experiment", "Investigation"]
# The "Your part in it" choice for a creator who doesn't join their new project
NOT_JOINING = ""


def is_direct_membership(row) -> bool:
    """True if a my-projects row includes a link from the user's own profile."""
    return DIRECT_LINK in row[2].split("; ")


# The heading of the projects found; count is heading_count's words
FIND_HEADING = ("[b]Find other projects[/b]{count}  [dim]enter a search term ('*' for all) and press return; ctrl+n joins the "
                "highlighted project; Enter or ctrl+o opens it[/dim]")


class CreateProjectScreen(ModalScreen):
    """Collect the details of a new project, and the part the user will take in it.

    Dismisses with {"name", "description", "mission", "assignment_type", "project_type"}, where an empty
    assignment_type means the user doesn't join, or None if cancelled.
    """

    BINDINGS = [
        ("escape", "cancel", "Back"),
        ("ctrl+s", "submit", "Create"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, *args, **kwargs):
        """Create the screen with its fixed id."""
        super().__init__(*args, **kwargs, id="create_project_screen")

    def compose(self) -> ComposeResult:
        """Build the form: name, description, project type, the user's part in it, mission text and Create/Cancel buttons."""
        yield Header(show_clock=True)
        yield Static("Create Project", classes="span-3", id="create_project_title")
        yield ScrollableContainer(
            Horizontal(
                Input(placeholder="Name of the project *", id="project_name_input"),
                Input(placeholder="What the project is about *", id="project_description_input"),
            ),
            Horizontal(
                Select([(t, t) for t in PROJECT_TYPES], value=PROJECT_TYPES[0], allow_blank=False,
                       id="project_type_select"),
                Select([(t, t) for t in CREATOR_ASSIGNMENT_TYPES] + [("Don't join", NOT_JOINING)],
                       value=CREATOR_ASSIGNMENT_TYPES[0], allow_blank=False, id="project_creator_assignment_type"),
            ),
            Static("Mission / Planned Results"),
            TextArea(id="project_mission_text"),
            Horizontal(
                Button("Create", id="submit_create_project_btn", variant="primary"),
                Button("Cancel", id="cancel_create_project_btn", variant="warning"),
            ),
            id="create_project_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading and focus the name input when the screen is mounted."""
        set_screen_heading(self, "Projects - Create Project")
        self.query_one("#project_name_input", Input).focus()

    def action_submit(self) -> None:
        """Dismiss with the project's details, or warn if the name or description is empty (Ctrl+S or the Create button)."""
        name = self.query_one("#project_name_input", Input).value.strip()
        description = self.query_one("#project_description_input", Input).value.strip()
        if not name or not description:
            self.notify("Please enter both a name and a description for the project", timeout=5,
                        severity="warning")
            return
        self.dismiss({"name": name, "description": description,
                      "mission": self.query_one("#project_mission_text", TextArea).text.strip(),
                      "project_type": self.query_one("#project_type_select", Select).value,
                      "assignment_type": self.query_one("#project_creator_assignment_type", Select).value})

    def action_cancel(self) -> None:
        """Dismiss with None (Escape or the Cancel button)."""
        self.dismiss(None)

    @on(Button.Pressed, "#submit_create_project_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """Submit the project when the Create button is pressed."""
        self.action_submit()

    @on(Button.Pressed, "#cancel_create_project_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """Cancel when the Cancel button is pressed."""
        self.action_cancel()


class ConfirmLeaveProjectScreen(ModalScreen[bool]):
    """Confirmation prompt shown before the user leaves a project.

    Dismisses with True to proceed with leaving, False to cancel.
    """

    BINDINGS = [("escape", "cancel", "Cancel")]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, project_name: str, *args, **kwargs):
        """Store the name of the project the user is leaving."""
        super().__init__(*args, **kwargs, id="confirm_leave_project_screen")
        self.project_name = project_name

    def compose(self) -> ComposeResult:
        """Build the prompt with Leave and Cancel buttons."""
        yield Header(show_clock=True)
        yield Static("Leave Project", classes="span-3", id="confirm_leave_project_title")
        yield ScrollableContainer(
            Static(styled("[b]Leave $name?[/b]", name=self.project_name)),
            Static("The project is not changed, only the link between you and it."),
            Horizontal(
                Button("Leave", id="submit_leave_project_btn", variant="error"),
                Button("Cancel", id="cancel_leave_project_btn", variant="primary"),
            ),
            id="confirm_leave_project_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading and focus Cancel, so leaving needs a deliberate choice."""
        set_screen_heading(self, f"Projects - Leave {self.project_name}")
        self.query_one("#cancel_leave_project_btn", Button).focus()

    def action_cancel(self) -> None:
        """Dismiss with False when Escape is pressed."""
        self.dismiss(False)

    @on(Button.Pressed, "#submit_leave_project_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """Dismiss with True when the Leave button is pressed."""
        self.dismiss(True)

    @on(Button.Pressed, "#cancel_leave_project_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """Dismiss with False when the Cancel button is pressed."""
        self.dismiss(False)


class ProjectsScreen(ModalScreen):
    """The user's projects and the means to find, join, create and leave projects.

    The Egeria work is done by the app's ProjectsMixin (list_my_projects, search_projects,
    create_project, join_project, leave_project); this screen only drives it. Open Project
    opens a ProjectScreen for the highlighted row.
    """

    BINDINGS = [
        ("escape", "quit", "Back"),
        ("q", "quit", "Main Menu"),
        ("ctrl+o", "open_project", "Open Project"),
        ("enter", "open_project", "Open Project"),
        ("ctrl+n", "join_project", "Join Project"),
        ("ctrl+t", "create_project", "Create Project"),
        ("ctrl+d", "leave_project", "Leave Project"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, my_projects: list[tuple[str, str, str, str, str]], focus_search: bool = False,
                 *args, **kwargs):
        """Store the user's projects and whether to start with the search input focused.

        my_projects holds (name, assignment type, linked through, description, GUID) rows,
        as returned by the app's list_my_projects.
        """
        super().__init__(id="projects_screen", *args, **kwargs)
        self.my_projects_data = my_projects or []
        self.focus_search = focus_search
        self.search_string = "*"
        self.last_active_table: str = "projects_found_table" if focus_search else "my_projects_table"

    def compose(self) -> ComposeResult:
        """Build the user's projects list with its buttons, and the find-projects search, results and join controls."""
        yield Header(show_clock=True)
        yield Static("Projects", classes="span-3", id="projects_title")
        yield ScrollableContainer(
            Static("[b]The projects you belong to[/b]  [dim]Enter or ctrl+o opens one "
                   "(team, blog/notes, resources and comments); ctrl+d leaves; ctrl+t creates a new project[/dim]"),
            DataTable(id="my_projects_table", zebra_stripes=True, cursor_type="row"),
            Horizontal(
                Button("Open Project", id="open_my_project_btn", variant="primary"),
                Button("Create Project", id="create_project_btn", variant="primary"),
                Button("Leave Project", id="leave_project_btn", variant="error"),
                id="my_projects_buttons",
            ),
            id="my_projects_container",
        )
        yield ScrollableContainer(
            Static(FIND_HEADING.format(count=""), id="projects_found_heading"),
            Input(placeholder="Search term or *", id="project_search_input"),
            DataTable(id="projects_found_table", zebra_stripes=True, cursor_type="row"),
            Vertical(
                Select([(t, t) for t in JOIN_ASSIGNMENT_TYPES], value=JOIN_ASSIGNMENT_TYPES[0],
                       allow_blank=False, id="project_join_assignment_type"),
                Horizontal(
                    Button("Join Project", id="join_project_btn", variant="primary"),
                    Button("Open Project", id="open_found_project_btn", variant="primary"),
                    id="found_projects_buttons_row",
                ),
                id="found_projects_buttons",
            ),
            id="find_projects_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading, add the tables' columns, fill the user's projects and run the initial '*' search."""
        set_screen_heading(self, "Projects")
        self.query_one("#my_projects_table", DataTable).add_columns(
            "Name", "Assignment Type", "Linked Through", "Description", "GUID")
        self.query_one("#projects_found_table", DataTable).add_columns(
            "Name", "Description", "Qualified Name", "GUID")
        self._fill_my_table()
        self._search()
        if self.focus_search:
            self.query_one("#project_search_input", Input).focus()

    def _fill_my_table(self) -> None:
        """Fill the user's projects table, notifying them if they belong to none."""
        table = self.query_one("#my_projects_table", DataTable)
        table.clear()
        for row in self.my_projects_data:
            table.add_row(*row, key=row[4])
        if not self.my_projects_data:
            self.notify("You don't belong to any projects yet - find one to join", timeout=5)

    def _search(self) -> None:
        """Run the current search, listing only projects the user doesn't already belong to."""
        found = self.app.search_projects(self.search_string)
        if found is None:
            return
        table = self.query_one("#projects_found_table", DataTable)
        table.clear()
        mine = {row[4] for row in self.my_projects_data}
        for row in found:
            if row[3] not in mine:
                table.add_row(*row, key=row[3])
        self.query_one("#projects_found_heading", Static).update(FIND_HEADING.format(count=heading_count(found, table.row_count)))
        if table.row_count == 0:
            if is_complete(found):
                self.notify(f"No other projects found matching {self.search_string}", timeout=5,
                            severity="warning")
            else:
                self.notify(none_words("other projects", complete=False, matching=self.search_string),
                            timeout=10, severity="warning")
        elif early_stop_note(found):
            self.notify(found.note, timeout=10, severity="warning")

    def _reload(self) -> None:
        """Re-read the user's projects from Egeria, refill their table and re-run the search."""
        rows = self.app.list_my_projects()
        if rows is not None:
            self.my_projects_data = rows
            self._fill_my_table()
        self._search()

    @staticmethod
    def _highlighted(table: DataTable) -> list | None:
        """The row under the table's cursor, or None if the table is empty."""
        if table.row_count == 0:
            return None
        return table.get_row_at(table.cursor_row)

    def action_quit(self) -> None:
        """The user elects to quit the projects function."""
        self.dismiss(200)

    # --- opening a project ------------------------------------------------

    def _open(self, project_guid: str, project_name: str) -> None:
        """Open a Project screen for the project, handling its result when it closes."""
        project_screen = ProjectScreen(project_guid, project_name)

        def on_close(result) -> None:
            """Go on to the main screen if the Project screen asked to (210); reload if the user joined or
            edited the project from it."""
            # q on the project screen goes on to the main screen
            if result == 210:
                self.dismiss(200)
            elif (project_screen.joined or project_screen.edited or project_screen.deleted
                  or project_screen.others_changed):
                # Joined from inside the project, it moves from the found list to the user's own;
                # edited, its name or description may have changed; deleted, it leaves both lists
                self._reload()

        self.app.push_screen(project_screen, callback=on_close)

    def on_descendant_focus(self, event: events.DescendantFocus) -> None:
        """Track which DataTable was last focused."""
        if isinstance(event.widget, DataTable):
            self.last_active_table = event.widget.id or self.last_active_table

    def action_open_project(self) -> None:
        """Open the highlighted project in whichever list was last active or focused."""
        found_table = self.query_one("#projects_found_table", DataTable)
        if self.focused is found_table or (self.focused is None and self.last_active_table == "projects_found_table"):
            self._open_found()
        else:
            self._open_mine()

    def _open_mine(self) -> None:
        """Open the project highlighted in the user's projects list, or warn if there is none."""
        row = self._highlighted(self.query_one("#my_projects_table", DataTable))
        if row is None:
            self.notify("You don't belong to any projects to select", timeout=5, severity="warning")
            return
        self._open(row[4], row[0])

    def _open_found(self) -> None:
        """Open the project highlighted in the found list, or warn if there is none."""
        row = self._highlighted(self.query_one("#projects_found_table", DataTable))
        if row is None:
            self.notify("There are no projects found to select", timeout=5, severity="warning")
            return
        self._open(row[3], row[0])

    @on(Button.Pressed, "#open_my_project_btn")
    def handle_open_mine_button(self, event: Button.Pressed) -> None:
        """Open the highlighted project of the user's when its Open Project button is pressed."""
        self._open_mine()

    @on(Button.Pressed, "#open_found_project_btn")
    def handle_open_found_button(self, event: Button.Pressed) -> None:
        """Open the highlighted found project when its Open Project button is pressed."""
        self._open_found()

    @on(DataTable.RowSelected, "#my_projects_table")
    def handle_my_project_selected(self, event: DataTable.RowSelected) -> None:
        """Open a project of the user's when its row is selected."""
        self._open_mine()

    @on(DataTable.RowSelected, "#projects_found_table")
    def handle_found_project_selected(self, event: DataTable.RowSelected) -> None:
        """Open a found project when its row is selected."""
        self._open_found()

    # --- finding and joining -------------------------------------------------

    @on(Input.Changed, "#project_search_input")
    def handle_search_changed(self, event: Input.Changed) -> None:
        """Keep the search string in step with the search input ('*' when empty)."""
        self.search_string = event.value.strip() or "*"

    @on(Input.Submitted, "#project_search_input")
    def handle_search_submitted(self, event: Input.Submitted) -> None:
        """Run the search when return is pressed in the search input."""
        self.search_string = event.value.strip() or "*"
        self._search()

    def action_join_project(self) -> None:
        """Join the project highlighted in the found list."""
        self._join_found()

    def _join_found(self) -> None:
        """Join the highlighted found project with the selected assignment type, reloading the lists on success."""
        row = self._highlighted(self.query_one("#projects_found_table", DataTable))
        if row is None:
            self.notify("Please select a project to join from the list below", timeout=5, severity="warning")
            return
        assignment_type = self.query_one("#project_join_assignment_type", Select).value
        if self.app.join_project(row[3], assignment_type):
            self._reload()

    @on(Button.Pressed, "#join_project_btn")
    def handle_join_button(self, event: Button.Pressed) -> None:
        """Join the highlighted found project when the Join Project button is pressed."""
        self._join_found()

    # --- creating ------------------------------------------------------------

    def action_create_project(self) -> None:
        """Open the Create Project screen and create the project it returns (Ctrl+T or the Create Project button)."""
        def on_create(project_data: dict | None) -> None:
            """Create the project via the app and reload the lists if it succeeded."""
            if not project_data:
                return
            if self.app.create_project(project_data["name"], project_data["description"],
                                       project_data["mission"], project_data["assignment_type"],
                                       project_data.get("project_type", PROJECT_TYPES[0])):
                self._reload()

        self.app.push_screen(CreateProjectScreen(), callback=on_create)

    @on(Button.Pressed, "#create_project_btn")
    def handle_create_button(self, event: Button.Pressed) -> None:
        """Open the Create Project screen when the Create Project button is pressed."""
        self.action_create_project()

    # --- leaving -------------------------------------------------------------

    def action_leave_project(self) -> None:
        """Leave the highlighted project after confirmation (Ctrl+D or the Leave Project button).

        Only a direct membership can be left here; one held through a role is refused with a warning.
        """
        row = self._highlighted(self.query_one("#my_projects_table", DataTable))
        if row is None:
            self.notify("Please select a project to leave", timeout=5, severity="warning")
            return
        if not is_direct_membership(row):
            self.notify(f"You belong to {row[0]} through a role ({row[2]}), not directly: "
                        f"leaving is not possible from here", timeout=10, severity="warning")
            return

        def on_confirm(proceed: bool) -> None:
            """Leave the project via the app once confirmed, and reload the lists if it succeeded."""
            if proceed and self.app.leave_project(row[4]):
                self._reload()

        self.app.push_screen(ConfirmLeaveProjectScreen(row[0]), callback=on_confirm)

    @on(Button.Pressed, "#leave_project_btn")
    def handle_leave_button(self, event: Button.Pressed) -> None:
        """Leave the highlighted project when the Leave Project button is pressed."""
        self.action_leave_project()
