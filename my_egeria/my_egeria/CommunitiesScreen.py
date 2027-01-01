"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides the Work with Communities screen for My Profile.

   Author: Peter Coldicott
"""
from textual import events, on
from textual.app import ComposeResult
from textual.containers import ScrollableContainer, Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Header, Static, Footer, Input, Button, Select, TextArea

from CommunityScreen import CommunityScreen, JOIN_ASSIGNMENT_TYPES
from paging_support import early_stop_note, heading_count, is_complete, none_words
from plain_text import DataTable
from profile_utils import set_screen_heading

# The "Linked Through" value of a membership held by the user's own profile, which they can leave
DIRECT_LINK = "Your profile"
# Whoever creates a community manages it, so they may also lead it
CREATOR_ASSIGNMENT_TYPES = ["Leader"] + JOIN_ASSIGNMENT_TYPES
# The "Your part in it" choice for a creator who doesn't join their new community
NOT_JOINING = ""


def is_direct_membership(row) -> bool:
    """True if a my-communities row includes a link from the user's own profile."""
    return DIRECT_LINK in row[2].split("; ")


# The heading of the communities found; count is heading_count's words
FIND_HEADING = "Find other communities{count}: enter a search term ('*' for all) and press return"


class CreateCommunityScreen(ModalScreen):
    """Collect the details of a new community, and the part the user will take in it.

    Dismisses with {"name", "description", "mission", "assignment_type"}, where an empty
    assignment_type means the user doesn't join, or None if cancelled.
    """

    BINDINGS = [
        ("escape", "cancel", "Back"),
        ("ctrl+s", "submit", "Create"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, *args, **kwargs):
        """Create the screen with its fixed id."""
        super().__init__(*args, **kwargs, id="create_community_screen")

    def compose(self) -> ComposeResult:
        """Lay out the name, description, assignment type and mission inputs with Create and Cancel buttons."""
        yield Header(show_clock=True)
        yield Static("Create Community", classes="span-3", id="create_community_title")
        yield ScrollableContainer(
            Horizontal(
                Input(placeholder="Name of the community *", id="community_name_input"),
                Input(placeholder="What the community is about *", id="community_description_input"),
            ),
            Horizontal(
                Select([(t, t) for t in CREATOR_ASSIGNMENT_TYPES] + [("Don't join", NOT_JOINING)],
                       value=CREATOR_ASSIGNMENT_TYPES[0], allow_blank=False, id="creator_assignment_type"),
            ),
            Static("Mission"),
            TextArea(id="community_mission_text"),
            Horizontal(
                Button("Create", id="submit_create_community_btn", variant="primary"),
                Button("Cancel", id="cancel_create_community_btn", variant="warning"),
            ),
            id="create_community_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """When the screen is mounted, set the screen heading and focus the name input."""
        set_screen_heading(self, "Communities - Create Community")
        self.query_one("#community_name_input", Input).focus()

    def action_submit(self) -> None:
        """On ctrl+s (or the Create button), dismiss with the entered details if a name and description were given."""
        name = self.query_one("#community_name_input", Input).value.strip()
        description = self.query_one("#community_description_input", Input).value.strip()
        if not name or not description:
            self.notify("Please enter both a name and a description for the community", timeout=5,
                        severity="warning")
            return
        self.dismiss({"name": name, "description": description,
                      "mission": self.query_one("#community_mission_text", TextArea).text.strip(),
                      "assignment_type": self.query_one("#creator_assignment_type", Select).value})

    def action_cancel(self) -> None:
        """On escape (or the Cancel button), dismiss with None."""
        self.dismiss(None)

    @on(Button.Pressed, "#submit_create_community_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """On the Create button, submit the details."""
        self.action_submit()

    @on(Button.Pressed, "#cancel_create_community_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """On the Cancel button, cancel creation."""
        self.action_cancel()


class ConfirmLeaveCommunityScreen(ModalScreen[bool]):
    """Confirmation prompt shown before the user leaves a community.

    Dismisses with True to proceed with leaving, False to cancel.
    """

    BINDINGS = [("escape", "cancel", "Cancel")]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, community_name: str, *args, **kwargs):
        """Remember the name of the community the user is confirming they will leave."""
        super().__init__(*args, **kwargs, id="confirm_leave_community_screen")
        self.community_name = community_name

    def compose(self) -> ComposeResult:
        """Lay out the confirmation question with Leave and Cancel buttons."""
        yield Header(show_clock=True)
        yield Static("Confirm Leaving", classes="span-3", id="confirm_leave_community_title")
        yield ScrollableContainer(
            Static(f"Leave {self.community_name}?", markup=False),
            Static("The community is not changed, only the link between you and it."),
            Horizontal(
                Button("Leave", id="confirm_leave_community_btn", variant="error"),
                Button("Cancel", id="cancel_leave_community_btn", variant="primary"),
            ),
            id="confirm_leave_community_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """When the screen is mounted, set the screen heading."""
        set_screen_heading(self, "Communities - Confirm Leaving")

    @on(Button.Pressed, "#confirm_leave_community_btn")
    def handle_confirm_button(self, event: Button.Pressed) -> None:
        """On the Leave button, dismiss with True so the user leaves the community."""
        self.dismiss(True)

    @on(Button.Pressed, "#cancel_leave_community_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """On the Cancel button, dismiss with False so the user stays."""
        self.dismiss(False)

    def action_cancel(self) -> None:
        """On escape, dismiss with False so the user stays."""
        self.dismiss(False)


class CommunitiesScreen(ModalScreen):
    """List the communities the current user belongs to, find others to join, open a
    community (members, blog and comments), create a new community and leave a community.

    The Egeria work is done by the app's CommunitiesMixin (list_my_communities,
    search_communities, create_community, join_community, leave_community); this
    screen only drives it.
    """

    BINDINGS = [
        ("escape", "quit", "Back"),
        ("q", "quit", "Main Menu"),
        ("ctrl+o", "open_community", "Open Community"),
        ("enter", "open_community", "Open Community"),
        ("ctrl+n", "join_community", "Join Community"),
        ("ctrl+t", "create_community", "Create Community"),
        ("ctrl+d", "leave_community", "Leave Community"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, my_communities, *args, focus_search: bool = False, **kwargs):
        """Store the user's communities and the initial search state.

        my_communities holds rows of (name, assignment type, linked through, description, GUID);
        focus_search starts the user in the search box instead of their own list.
        """
        super().__init__(id="communities_screen", *args, **kwargs)
        # Rows of (name, assignment type, linked through, description, GUID)
        self.my_communities_data = list(my_communities or [])
        # Start in the search box (the Find Community menu option) rather than the user's own list
        self.focus_search = focus_search
        # The last search, repeated after joining or leaving so the found list stays current
        self.search_string = "*"
        self.last_active_table: str = "communities_found_table" if focus_search else "my_communities_table"

    def compose(self) -> ComposeResult:
        """Lay out the user's communities table with its buttons and the find-and-join panel."""
        yield Header(show_clock=True)
        yield Static("Communities", classes="span-3", id="communities_title")
        yield ScrollableContainer(
            Static("The communities you belong to. Enter or ctrl+o opens one (members, blog, resources and "
                   "comments); "
                   "ctrl+d leaves; ctrl+t creates a new community."),
            DataTable(id="my_communities_table", zebra_stripes=True, cursor_type="row"),
            Horizontal(
                Button("Open Community", id="open_my_community_btn", variant="primary"),
                Button("Create Community", id="create_community_btn", variant="primary"),
                Button("Leave Community", id="leave_community_btn", variant="error"),
                id="my_communities_buttons",
            ),
            id="my_communities_container",
        )
        yield ScrollableContainer(
            Static(FIND_HEADING.format(count=""), id="communities_found_heading"),
            Input(value=self.search_string, placeholder="Search term, or * for all", id="community_search_input"),
            DataTable(id="communities_found_table", zebra_stripes=True, cursor_type="row"),
            Vertical(
                Select([(t, t) for t in JOIN_ASSIGNMENT_TYPES], value=JOIN_ASSIGNMENT_TYPES[0],
                       allow_blank=False, id="join_assignment_type"),
                Horizontal(
                    Button("Join Community", id="join_community_btn", variant="primary"),
                    Button("Open Community", id="open_found_community_btn", variant="primary"),
                    id="found_communities_buttons_row",
                ),
                id="found_communities_buttons",
            ),
            id="find_communities_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """When the screen is mounted, add the table columns, fill both tables and focus the search box if asked to."""
        set_screen_heading(self, "Communities")
        self.query_one("#my_communities_table", DataTable).add_columns(
            "Name", "Assignment Type", "Linked Through", "Description", "GUID")
        self.query_one("#communities_found_table", DataTable).add_columns(
            "Name", "Description", "Qualified Name", "GUID")
        self._fill_my_table()
        self._search()
        if self.focus_search:
            self.query_one("#community_search_input", Input).focus()

    def _fill_my_table(self) -> None:
        """Refill the user's communities table from my_communities_data."""
        table = self.query_one("#my_communities_table", DataTable)
        table.clear()
        for row in self.my_communities_data:
            table.add_row(*row, key=row[4])
        if not self.my_communities_data:
            self.notify("You don't belong to any communities yet - find one to join", timeout=5)

    def _search(self) -> None:
        """Run the current search, listing only communities the user doesn't already belong to."""
        found = self.app.search_communities(self.search_string)
        if found is None:
            return
        table = self.query_one("#communities_found_table", DataTable)
        table.clear()
        mine = {row[4] for row in self.my_communities_data}
        for row in found:
            if row[3] not in mine:
                table.add_row(*row, key=row[3])
        self.query_one("#communities_found_heading", Static).update(FIND_HEADING.format(count=heading_count(found, table.row_count)))
        if table.row_count == 0:
            if is_complete(found):
                self.notify(f"No other communities found matching {self.search_string}", timeout=5,
                            severity="warning")
            else:
                self.notify(none_words("other communities", complete=False, matching=self.search_string),
                            timeout=10, severity="warning")
        elif early_stop_note(found):
            self.notify(found.note, timeout=10, severity="warning")

    def _reload(self) -> None:
        """Re-read the user's communities from Egeria, refill their table and repeat the last search."""
        rows = self.app.list_my_communities()
        if rows is not None:
            self.my_communities_data = rows
            self._fill_my_table()
        self._search()

    @staticmethod
    def _highlighted(table: DataTable) -> list | None:
        """Return the highlighted row of table, or None if the table is empty."""
        if table.row_count == 0:
            return None
        return table.get_row_at(table.cursor_row)

    def action_quit(self) -> None:
        """ The user elects to quit the communities function """
        self.dismiss(200)

    # --- opening a community ----------------------------------------------

    def _open(self, community_guid: str, community_name: str) -> None:
        """Open the Community screen for the given community."""
        community_screen = CommunityScreen(community_guid, community_name)

        def on_close(result) -> None:
            """Called when the Community screen closes; goes on to the main screen on 'q', or reloads if the user joined."""
            # q on the community screen goes on to the main screen
            if result == 210:
                self.dismiss(200)
            elif community_screen.joined:
                # Joined from inside the community: it moves from the found list to the user's own
                self._reload()

        self.app.push_screen(community_screen, callback=on_close)

    def on_descendant_focus(self, event: events.DescendantFocus) -> None:
        """Track which DataTable was last focused."""
        if isinstance(event.widget, DataTable):
            self.last_active_table = event.widget.id or self.last_active_table

    def action_open_community(self) -> None:
        """Open the highlighted community in whichever list was last active or focused."""
        found_table = self.query_one("#communities_found_table", DataTable)
        if self.focused is found_table or (self.focused is None and self.last_active_table == "communities_found_table"):
            self._open_found()
        else:
            self._open_mine()

    def _open_mine(self) -> None:
        """Open the highlighted community from the user's own list."""
        row = self._highlighted(self.query_one("#my_communities_table", DataTable))
        if row is None:
            self.notify("You don't belong to any communities to select", timeout=5, severity="warning")
            return
        self._open(row[4], row[0])

    def _open_found(self) -> None:
        """Open the highlighted community from the search results."""
        row = self._highlighted(self.query_one("#communities_found_table", DataTable))
        if row is None:
            self.notify("There are no communities found to select", timeout=5, severity="warning")
            return
        self._open(row[3], row[0])

    @on(Button.Pressed, "#open_my_community_btn")
    def handle_open_mine_button(self, event: Button.Pressed) -> None:
        """On the Open Community button under the user's list, open the highlighted community."""
        self._open_mine()

    @on(Button.Pressed, "#open_found_community_btn")
    def handle_open_found_button(self, event: Button.Pressed) -> None:
        """On the Open Community button under the search results, open the highlighted community."""
        self._open_found()

    @on(DataTable.RowSelected, "#my_communities_table")
    def handle_my_community_selected(self, event: DataTable.RowSelected) -> None:
        """When a row of the user's communities is selected, open that community."""
        self._open_mine()

    @on(DataTable.RowSelected, "#communities_found_table")
    def handle_found_community_selected(self, event: DataTable.RowSelected) -> None:
        """When a row of the search results is selected, open that community."""
        self._open_found()

    # --- finding and joining -------------------------------------------------

    @on(Input.Submitted, "#community_search_input")
    def handle_community_search(self, event: Input.Submitted) -> None:
        """When a search term is submitted, rerun the search ('*' if blank) and focus the results."""
        self.search_string = event.value.strip() or "*"
        self._search()
        found_table = self.query_one("#communities_found_table", DataTable)
        if found_table.row_count:
            found_table.focus()

    @on(Button.Pressed, "#join_community_btn")
    def handle_join_button(self, event: Button.Pressed) -> None:
        """On the Join Community button, join the highlighted found community."""
        self.action_join_community()

    def action_join_community(self) -> None:
        """ The user joins the highlighted found community, with the chosen assignment type """
        row = self._highlighted(self.query_one("#communities_found_table", DataTable))
        if row is None:
            self.notify("Find a community to join first", timeout=5, severity="warning")
            return
        assignment_type = self.query_one("#join_assignment_type", Select).value
        if self.app.join_community(row[3], assignment_type):
            self._reload()

    # --- creating -------------------------------------------------------------

    @on(Button.Pressed, "#create_community_btn")
    def handle_create_button(self, event: Button.Pressed) -> None:
        """On the Create Community button, start creating a community."""
        self.action_create_community()

    def action_create_community(self) -> None:
        """ The user creates a new community, joining it unless they chose not to """
        def on_details(details: dict | None) -> None:
            """Called when the Create Community screen closes; creates the community, reloads and highlights it."""
            if not details:
                return
            community_guid = self.app.create_community(details["name"], details["description"],
                                                       details["mission"], details["assignment_type"])
            if not community_guid:
                return
            self._reload()
            # Highlight the new community in whichever list it now appears in
            for table_id in ("#my_communities_table", "#communities_found_table"):
                table = self.query_one(table_id, DataTable)
                if community_guid in table.rows:
                    table.move_cursor(row=table.get_row_index(community_guid))
                    table.focus()
                    break

        self.app.push_screen(CreateCommunityScreen(), callback=on_details)

    # --- leaving -------------------------------------------------------------

    @on(Button.Pressed, "#leave_community_btn")
    def handle_leave_button(self, event: Button.Pressed) -> None:
        """On the Leave Community button, start leaving the highlighted community."""
        self.action_leave_community()

    def action_leave_community(self) -> None:
        """ The user wants to leave the highlighted community, after confirmation """
        row = self._highlighted(self.query_one("#my_communities_table", DataTable))
        if row is None:
            self.notify("You don't belong to any communities to leave", timeout=5, severity="warning")
            return
        community_name, community_guid = row[0], row[4]
        if not is_direct_membership(row):
            self.notify(f"You belong to {community_name} through a role ({row[2]}), so you can't leave it "
                        f"here; ask whoever manages that role", timeout=10, severity="warning")
            return

        def on_confirm(confirmed: bool | None) -> None:
            """Called when the leave confirmation closes; leaves the community if confirmed and reloads."""
            if not confirmed:
                self.notify(f"You are still a member of {community_name}", timeout=5)
                return
            if self.app.leave_community(community_guid):
                self._reload()

        self.app.push_screen(ConfirmLeaveCommunityScreen(community_name), callback=on_confirm)
