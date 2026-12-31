"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides a set of report specification related functions for my_egeria.

   Author: Peter Coldicott
"""
from typing import Any
from textual import events, on
from textual.app import ComposeResult
from textual.containers import Vertical, ScrollableContainer
from textual.coordinate import Coordinate
from textual.screen import Screen
from textual.widgets import OptionList, Header, Static, Footer
from textual.widgets._option_list import Option

from pyegeria import load_app_config, settings
from plain_text import DataTable
from profile_utils import set_screen_heading


class MainScreen(Screen):
    """Main Screen for My Profile App."""

    BINDINGS = [
        ("q", "app.quit", "Quit"),
        ("ctrl+t", "edit_table", "Edit Table"),
        ("ctrl+o", "show_comments", "Show Comments"),
        ("ctrl+n", "add_comment", "Add Comment"),
        ("ctrl+k", "bookmark_row", "Bookmark Row"),
        ("ctrl+b", "bookmarks", "Bookmarks"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, *args, **kwargs):
        """Set up the main screen, with no table or row selected yet, reading the user name from the app config."""
        super().__init__(id="main_screen", *args, **kwargs)
        self.title = "Egeria"
        self.other_function_list: OptionList = OptionList(id="other_function_list")
        self.selected_table = None
        self.selected_row = None
        load_app_config()
        app_user = settings.User_Profile
        self.user_name = app_user.user_name or "garygeeke"

    def on_mount(self) -> None:
        """Set the screen heading when the main screen is first shown."""
        # The app sets the heading again once the profile, and so the karma points, have loaded
        set_screen_heading(self)
        # self.log needs a running app, so it can't be called from __init__
        # self.log(f"Application Config: {settings.Environment}")
        # self.log(f"User Profile: {settings.User_Profile}")

    def compose(self) -> ComposeResult:
        """Lay out the main screen: the associations, collections, roles, teams, blogs, journal, to-do,
        identity and projects tables, plus the Other Functions list."""
        # place widgets into grid on screen, note sequence determines position!
        yield Header(show_clock=True, id="main_header")

        yield Vertical(
            Static("User Associations  [dim](Enter on a community: open it)[/dim]"),
            DataTable(id="associations_table"),
            id="main_associations_container"
        )
        yield Vertical(
            Static("My Collections", id="my_collections_heading"),
            DataTable(id=("my_collections_table")),
            id="my_collections_container"
        )
        yield Vertical(
            Static(f"Other Functions"),
            Static(f"[b]Select a function[/b]"),
            OptionList(
                # Option("[] User Identities"),
                Option("[] My Network"),
                Option("[] Work with Communities"),
                Option("[] Find Community"),
                Option("[] Work with Projects"),
                Option("[] Find Project"),
                Option("[] Work with Teams"),
                Option("[] Find Team"),
                Option("[] User Bookmarks"),
                Option("[] Leave Feedback"),
                Option("[] Feedback Log"),
                Option("[] Subscriptions"),
                Option("[] Catalogs/Shop for Data"),
                Option("[] Technology Types"),
                Option("[] Edit Profile"),
                Option("[] Change User"),
                id="other_function_list"
            ),
            id="other_function_container"
        )
        yield Vertical(
            Static("Roles  [dim](Enter on a team role: open its team)[/dim]"),
            DataTable(id="roles_table"),
            id="main_roles_container"
        )
        yield Vertical(
            Static("Teams  [dim](Enter on a team: open it)[/dim]"),
            DataTable(id="teams_table"),
            id="main_teams_container"
        )
        yield Vertical(
            Static("Blogs"),
            DataTable(id="blogs_table"),
            Static("Journal"),
            DataTable(id="journal_table"),
            Static("To-Dos"),
            DataTable(id="todos_table"),
            id="main_activities_container"
        )

        yield Vertical(
            Static("User Identity"),
            DataTable(id="user_identity_table"),
            id="main_identities_container"
        )
        yield Vertical(
            Static("Projects  [dim](Enter on a project: open it)[/dim]"),
            DataTable(id="projects_table"),
            id="main_projects_container"
        )

        yield Footer(id="main_footer")

    def on_descendant_focus(self, event: events.DescendantFocus) -> None:
        """Track which DataTable is currently focused when clicking or navigating into it."""
        if isinstance(event.widget, DataTable):
            self.selected_table = event.widget.id
            if event.widget.row_count > 0 and 0 <= event.widget.cursor_row < event.widget.row_count:
                try:
                    self.selected_row = event.widget.coordinate_to_cell_key(event.widget.cursor_coordinate).row_key
                except Exception:
                    self.selected_row = None
            else:
                self.selected_row = None
            # self.log(f"Focused Table: {self.selected_table}, Row: {self.selected_row}")

    @on(DataTable.RowHighlighted)
    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted):
        """ Collect row and table when the user highlights a row in a table """
        self.selected_row = event.row_key
        self.selected_table = event.data_table.id
        # self.log(f"Highlighted Table: {self.selected_table}, Row: {self.selected_row}")

    @on(DataTable.RowSelected)
    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        """ Collect row and table when the user selects a row in a table """
        self.selected_row = event.row_key
        self.selected_table = event.data_table.id
        # self.log(f"Selected Table: {self.selected_table}, Row: {self.selected_row}")

    @on(DataTable.CellHighlighted)
    def on_data_table_cell_highlighted(self, event: DataTable.CellHighlighted):
        """ Collect row and table when a cell is highlighted in a table """
        self.selected_row = event.cell_key.row_key
        self.selected_table = event.data_table.id
        # self.log(f"Cell Highlighted Table: {self.selected_table}, Row: {self.selected_row}")

    @on(DataTable.CellSelected)
    def on_data_table_cell_selected(self, event: DataTable.CellSelected):
        """ Collect row and table when a cell is selected in a table """
        self.selected_row = event.cell_key.row_key
        self.selected_table = event.data_table.id
        # self.log(f"Cell Selected Table: {self.selected_table}, Row: {self.selected_row}")

    @on(DataTable.HeaderSelected)
    def on_data_table_header_selected(self, event: DataTable.HeaderSelected):
        """ Collect table when header is selected in a table """
        self.selected_table = event.data_table.id
        # self.log(f"Header Selected Table: {self.selected_table}")

    def get_focused_table(self) -> DataTable | None:
        """Return the DataTable that currently has focus on this screen, or None if focus is elsewhere."""
        focused_widget = self.screen.focused

        # Check if the focused widget is a DataTable
        if isinstance(focused_widget, DataTable):
            return focused_widget

        return None

    def get_current_table_and_row(self) -> tuple[str | None, Any]:
        """Return the currently focused or selected table id and row key."""
        focused_table = self.get_focused_table()
        if focused_table is not None:
            table_id = focused_table.id
            row_key = None
            if focused_table.row_count > 0 and 0 <= focused_table.cursor_row < focused_table.row_count:
                try:
                    row_key = focused_table.coordinate_to_cell_key(Coordinate(focused_table.cursor_row, 0)).row_key
                except Exception:
                    try:
                        row_key = list(focused_table.rows.keys())[focused_table.cursor_row]
                    except Exception:
                        row_key = None
            if row_key is None and self.selected_table == table_id:
                row_key = self.selected_row
            return table_id, row_key
        table_id = self.selected_table or "associations_table"
        row_key = self.selected_row
        if table_id and row_key is None:
            try:
                table = self.query_one(f"#{table_id}", DataTable)
                if table.row_count > 0 and 0 <= table.cursor_row < table.row_count:
                    row_key = table.coordinate_to_cell_key(Coordinate(table.cursor_row, 0)).row_key
            except Exception:
                pass
        return table_id, row_key

    def action_edit_table(self):
        """ Edit the selected table """
        table_name, row_k = self.get_current_table_and_row()
        if table_name:
            self.selected_table = table_name
            self.selected_row = row_k
            # self.log(f"Editing Table: {table_name}, Row: {row_k}")
            self.app.edit_tables(table_name, row_k)
        else:
            self.notify("Please select at least a table, or a table and row to edit.", timeout=5, severity="warning")

    async def action_show_comments(self):
        """ Show comments for the selected table """
        table_name, row_k = self.get_current_table_and_row()
        if table_name and row_k:
            self.selected_table = table_name
            self.selected_row = row_k
            self.app.show_comments(table_name, row_k)
        else:
            self.notify("Please select a row and table to show comments.", timeout=5, severity="warning")

    async def action_add_comment(self):
        """ Add a comment to the selected table and row """
        table_name, row_k = self.get_current_table_and_row()
        if table_name and row_k:
            self.selected_table = table_name
            self.selected_row = row_k
            add_comment_return = self.app.add_comment(table_name, row_k)
            if add_comment_return:
                if add_comment_return == 200:
                    # self.log("Successfully added comment")
                    return
                else:
                    # self.log("Failed to add comment.")
                    self.notify("Failed to add comment.", timeout=20, severity="error")
        else:
            self.notify("Please select a row and table to add a comment.", timeout=5, severity="warning")

    async def action_add_to_table(self):
        """ Add to the selected table.

        Kept as a generic entry point; adding a row is normally reached from
        within the per-table edit screen (Edit Selected Table -> Add Row).
        """
        table_name, row_k = self.get_current_table_and_row()
        if table_name:
            self.selected_table = table_name
            self.selected_row = row_k
            await self.app.add_to_tables(table_name, row_k)
        else:
            self.notify("Please select a table to add to.", timeout=5, severity="warning")

    def action_bookmark_row(self):
        """ Add the element in the selected row to the user's bookmarks """
        table_name, row_k = self.get_current_table_and_row()
        if not (table_name and row_k):
            self.notify("Please select a row to bookmark.", timeout=5, severity="warning")
            return
        self.app.bookmark_table_row(self.query_one(f"#{table_name}", DataTable), row_k)

    def action_bookmarks(self):
        """ Manages BookMarks for the currently logged in user
            If a table row is selected, its GUID is pre-filled as the target of a new bookmark"""
        table_name, row_k = self.get_current_table_and_row()
        table = self.query_one("#" + table_name, DataTable) if table_name else None
        self.app.show_my_bookmarks(self.app.get_row_guid(table, row_k))

