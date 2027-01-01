"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides the bookmarks screen for My Profile.

   Author: Peter Coldicott
"""
from textual import on
from textual.app import ComposeResult
from textual.containers import ScrollableContainer, Container, Horizontal
from textual.screen import ModalScreen
from textual.widgets import Header, Static, Footer, Input, Button
from paging_support import heading_count, is_complete, none_words
from plain_text import DataTable
from profile_utils import set_screen_heading


# The heading of the bookmarks; count is heading_count's words
HEADING = "Your bookmarks{count}. Ctrl+N adds one by GUID; Ctrl+D removes the highlighted one."


class MyBookMarksScreen(ModalScreen):
    """List, add and remove the current user's bookmarks.

    The Egeria work is done by the app's BookmarksMixin (add_my_bookmark,
    delete_my_bookmark, list_my_bookmarks); this screen only drives it.
    """

    BINDINGS = [
        ("escape", "quit", "Back"),
        ("q", "quit", "Main Menu"),
        ("ctrl+n", "new_bookmark", "Add Bookmark"),
        ("ctrl+d", "remove_bookmark", "Remove Bookmark"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, my_bookmarks, *args, target_guid: str | None = None, **kwargs):
        """Set up the screen with the user's bookmark rows of (name, type, GUID); target_guid, if given,
        pre-fills the GUID when adding a new bookmark."""
        super().__init__(id="bookmark_screen", *args, **kwargs)
        # Rows of (name, type, GUID)
        self.my_bookmarks_data = my_bookmarks if isinstance(my_bookmarks, list) else list(my_bookmarks or [])
        # False when Egeria didn't confirm these are all of them (see paging_support.PagedRows)
        self.my_bookmarks_complete = is_complete(my_bookmarks)
        # GUID of the row highlighted when the screen was opened, if any, used to pre-fill a new bookmark
        self.target_guid = target_guid or ""

    def compose(self) -> ComposeResult:
        """Lay out the bookmarks table and an empty container for the add-bookmark inputs."""
        yield Header(show_clock=True)
        yield ScrollableContainer(
            Static(HEADING.format(count=""), id="my_bookmarks_heading"),
            DataTable(id="my_bookmark_table", zebra_stripes=True, cursor_type="row"),
            id="bookmarks_table_container",
        )
        yield Container(id="action_bookmark_container")
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading, add the table columns and show the bookmarks."""
        set_screen_heading(self, "My Bookmarks")
        table = self.query_one("#my_bookmark_table", DataTable)
        table.add_columns("Name", "Type", "GUID")
        self._fill_table()

    def _fill_table(self) -> None:
        """Refill the table from my_bookmarks_data, saying so when there are none (or none confirmed)."""
        table = self.query_one("#my_bookmark_table", DataTable)
        table.clear()
        for name, element_type, guid in self.my_bookmarks_data:
            table.add_row(name, element_type, guid, key=guid)
        self.query_one("#my_bookmarks_heading", Static).update(
            HEADING.format(count=heading_count(self.my_bookmarks_data, table.row_count)))
        if not self.my_bookmarks_data:
            if self.my_bookmarks_complete:
                self.notify("You have no bookmarks yet - press Ctrl+N to add one", timeout=5)
            else:
                self.notify(none_words("bookmarks", complete=False), timeout=10, severity="warning")

    def _reload(self) -> None:
        """Re-read the user's bookmarks from Egeria and refill the table; leaves it as is if the read failed."""
        rows = self.app.list_my_bookmarks()
        if rows is not None:
            self.my_bookmarks_data = rows
            self.my_bookmarks_complete = is_complete(rows)
            self._fill_table()

    def action_quit(self) -> None:
        """ The user elects to quit the bookmarks function """
        self.dismiss(200)

    def action_new_bookmark(self) -> None:
        """ The user wants to add a bookmark"""
        input_container = self.query_one("#action_bookmark_container", Container)
        input_container.remove_children()
        input_container.mount(
            Input(value=self.target_guid, placeholder="GUID of the element to bookmark", id="add_bookmark_guid"),
            Horizontal(
                Button("Add New Bookmark", id="add_new_bookmark", variant="primary"),
                Button("Cancel", id="cancel_add_bookmark", variant="warning"),
                ),
            )
        self.query_one("#add_bookmark_guid", Input).focus()

    @on(Button.Pressed, "#add_new_bookmark")
    def handle_add_new_bookmark(self, event: Button.Pressed) -> None:
        """Add New Bookmark pressed: bookmark the GUID entered, then close the inputs and reload the table."""
        input_guid = self.query_one("#add_bookmark_guid", Input).value.strip()
        if not input_guid:
            self.notify("You must provide the GUID of the item you want to bookmark before you press the button!",
                        timeout=10, severity="warning")
            return
        if self.app.add_my_bookmark(input_guid):
            self.query_one("#action_bookmark_container", Container).remove_children()
            self._reload()

    @on(Button.Pressed, "#cancel_add_bookmark")
    def handle_cancel_add_bookmark(self, event: Button.Pressed) -> None:
        """Cancel pressed: remove the add-bookmark inputs without adding anything."""
        self.query_one("#action_bookmark_container", Container).remove_children()

    def action_remove_bookmark(self) -> None:
        """ The user wants to remove the highlighted bookmark"""
        table = self.query_one("#my_bookmark_table", DataTable)
        if table.row_count == 0:
            self.notify("There is no bookmark to remove", timeout=5, severity="warning")
            return
        guid = table.get_row_at(table.cursor_row)[2]
        if self.app.delete_my_bookmark(guid):
            self._reload()
