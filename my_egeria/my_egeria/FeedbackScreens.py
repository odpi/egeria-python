"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides the screens for the app-wide feedback mechanism in my_egeria:
   a form to leave feedback from any screen, and a viewer for the private feedback
   note log (see feedback_handler.py for the Egeria side).

   Author: Peter Coldicott
"""
from typing import Any

from textual import on
from textual.app import ComposeResult
from textual.containers import ScrollableContainer, Horizontal
from textual.screen import ModalScreen
from textual.widgets import Header, Static, Footer, Button, Select, TextArea
from paging_support import count_text, is_complete, none_words
from plain_text import DataTable, styled
from profile_utils import set_screen_heading

FEEDBACK_CATEGORIES = ["Bug", "Suggestion", "Question", "Praise", "Other"]


class FeedbackScreen(ModalScreen):
    """ Collect feedback about the screen the user was on when they pressed the feedback key """

    BINDINGS = [
        ("escape", "cancel", "Back"),
        ("ctrl+s", "submit", "Submit Feedback"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, screen_name: str, screen_title: str = "", *args, **kwargs):
        """Set up the form for feedback on screen_name (with its title, if any), defaulting the category to Suggestion."""
        super().__init__(*args, **kwargs)
        self.screen_name = screen_name
        self.screen_title = screen_title
        self.category = FEEDBACK_CATEGORIES[1]

    def on_mount(self):
        """Set the screen heading and put the cursor in the feedback text area."""
        set_screen_heading(self, "Leave Feedback")
        self.query_one("#feedback_text", TextArea).focus()

    def compose(self) -> ComposeResult:
        """This method composes the UI for the FeedbackScreen."""
        context = self.screen_name if not self.screen_title else f"{self.screen_name} ({self.screen_title})"
        yield Header(show_clock=True)
        yield Static("Leave Feedback", classes="span-3", id="feedback_title")
        yield ScrollableContainer(
            Static(styled("[b]Feedback on:[/b] $context", context=context)),
            Static("Category"),
            Select(
                [(category, category) for category in FEEDBACK_CATEGORIES],
                value=self.category,
                allow_blank=False,
                id="feedback_category",
            ),
            Static("Feedback"),
            TextArea(id="feedback_text"),
            Static("Your feedback is recorded in a private feedback log. Use Cancel to return to the previous screen"),
            Horizontal(
                Button("Submit", id="submit_feedback_button", variant="primary"),
                Button("Cancel", id="cancel_feedback_button", variant="warning"),
            ),
            id="feedback_container",
        )
        yield Footer()

    @on(Select.Changed, "#feedback_category")
    def handle_category_changed(self, event: Select.Changed):
        """Record the category picked from the Category drop-down."""
        self.category = str(event.value)

    def action_submit(self):
        """Ctrl+S: dismiss with a dict of screen, screen_title, category and text for the caller to record.
        Stays open with a warning if no feedback text was entered."""
        feedback_text = self.query_one("#feedback_text", TextArea).text.strip()
        if not feedback_text:
            self.notify("Please enter some feedback before submitting", timeout=5, severity="warning")
            return
        feedback_data = {
            "screen": self.screen_name,
            "screen_title": self.screen_title,
            "category": self.category,
            "text": feedback_text,
        }
        # self.log(f"Feedback data: {feedback_data} being returned from screen")
        self.dismiss(feedback_data)

    def action_cancel(self):
        """Escape key: leave without recording any feedback (returns None)."""
        self.dismiss(None)

    @on(Button.Pressed, "#submit_feedback_button")
    def handle_submit_button(self):
        """Submit button pressed: submit the feedback, as Ctrl+S does."""
        self.action_submit()

    @on(Button.Pressed, "#cancel_feedback_button")
    def handle_cancel_button(self):
        """Cancel button pressed: leave without recording any feedback."""
        self.action_cancel()


class FeedbackLogScreen(ModalScreen):
    """ Show the accumulated entries in the private feedback note log """

    BINDINGS = [
        ("escape", "quit", "Back"),
        ("q", "quit", "Main Menu"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, feedback_entries: list[dict[str, Any]], *args, **kwargs):
        """Set up the screen for feedback_entries (dicts of date, submitted_by, category, screen and text),
        noting whether Egeria confirmed they are all of them."""
        super().__init__(*args, **kwargs)
        self.feedback_entries = feedback_entries or []
        # False when Egeria didn't confirm these are all the entries (paging_support.PagedRows)
        self.complete = is_complete(feedback_entries)
        self.count_text = count_text(feedback_entries if feedback_entries is not None else [])

    def on_mount(self):
        """Set the heading with the entry count and fill the table with one row per feedback entry, or a
        single "none" row whose wording depends on whether the list is known to be complete."""
        set_screen_heading(self, f"Feedback Log ({self.count_text} entries)")
        table = self.query_one("#feedback_log_table", DataTable)
        table.add_columns("Date", "Submitted By", "Category", "Screen", "Feedback")
        table.zebra_stripes = True
        table.cursor_type = "row"
        if not self.feedback_entries:
            table.add_row("", "", "", "", "No feedback has been recorded yet" if self.complete
                          else none_words("feedback entries", complete=False))
        for entry in self.feedback_entries:
            table.add_row(
                str(entry.get("date", "")),
                str(entry.get("submitted_by", "")),
                str(entry.get("category", "")),
                str(entry.get("screen", "")),
                str(entry.get("text", "")),
            )
        table.focus()

    def compose(self) -> ComposeResult:
        """This method composes the UI for the FeedbackLogScreen."""
        yield Header(show_clock=True)
        yield Static("Feedback Log", classes="span-3", id="feedback_log_title")
        yield ScrollableContainer(
            DataTable(id="feedback_log_table"),
            id="feedback_log_container",
        )
        yield Footer()

    def action_quit(self):
        """Escape or q: close the feedback log (returns 200)."""
        self.dismiss(200)
