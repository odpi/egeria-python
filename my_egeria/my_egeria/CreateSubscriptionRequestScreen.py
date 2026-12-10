"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides a Screen Layout and support functions for supporting a user
   creating a subscription to a digital data asset.

   Author: Peter Coldicott
"""
from textual import on
from textual.app import ComposeResult
from textual.containers import ScrollableContainer
from textual.screen import ModalScreen
from textual.widgets import Header, Static, Input, Footer
from profile_utils import set_screen_heading


class CreateSubscriptionRequestScreen(ModalScreen):
    """Collect the details of a new digital subscription to the selected data item.

    Dismisses with a dict of the entered values (see action_create_subscription), or 200 if abandoned."""

    BINDINGS = [
        ("escape", "quit", "Back"),
        ("ctrl+s", "create_subscription", "Create Subscription"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, selected_item: str = "", *args, **kwargs):
        """Set up the screen for selected_item (the GUID of the item being subscribed to), with DRAFT as the default status."""
        super().__init__(*args, **kwargs)
        self.selected_item = selected_item
        self.display_name = ""
        self.description = ""
        self.status = "DRAFT"
        self.identifier = ""
        self.response = {}
        self.valid_status = ["DRAFT",
                             "PROPOSED",
                             "ACTIVE",
                             "SUSPENDED",
                             "CANCELLED",
                             "EXPIRED",
                             "PREPARED",
                             "APPROVED",
                             "DISABLED",
                             "DEPRECATED",
                             "OTHER"]

    def compose(self) -> ComposeResult:
        """Lay out the inputs for display name, description, identifier and status."""
        yield Header(show_clock=True)
        yield Static(classes="empty")
        yield ScrollableContainer(
            Static(f"Please provide the following input as appropriate:"),
            Static("Display Name should be short but descriptive, it will also be used to create the Qualified Name as well"),
            Input("Display Name for the subscription", id = "sub_display_name"),
            Static(f"Description of this Subscription"),
            Input(placeholder="Please enter a description", id="sub_description"),
            Static(f"A short identifier for the subscription, e..g. MySub1"),
            Input(placeholder="Please enter an identifier", id="sub_ID"),
            Static("By default the user defined status for this subscription will be set to DRAFT, you can override"),
            Input("User defined Status - optional", id = "sub_status"),
            Static("When all input is completed please click the 'Create Subscription' (c) key"),
            id = "subscription_input_container")
        yield Footer()

    def on_mount(self) -> None:
        """Set the screen heading."""
        set_screen_heading(self, "Create Subscription Request")

    def action_quit(self):
        """Escape key: leave the screen without creating a subscription (returns 200)."""
        # self.log("Quitting Create Subscription Request screen")
        self.dismiss(200)

    @on(Input.Changed, "#sub_display_name")
    def handle_subscription_name_change(self, event):
        """Record the display name as the user types it."""
        self.display_name = event.value

    @on(Input.Changed, "#sub_status")
    def handle_subscription_status_change(self, event):
        """Record the status as the user types it, falling back to DRAFT while it isn't a valid status."""
        self.status = event.value
        if self.status not in self.valid_status:
            self.status = "DRAFT"

    @on(Input.Changed, "#sub_description")
    def handle_description_change(self, event):
        """Record the description as the user types it."""
        self.description = event.value or ""

    @on(Input.Changed, "#sub_ID")
    def handle_subscription_id_change(self, event):
        """Record the identifier as the user types it."""
        self.identifier = event.value

    def action_create_subscription(self):
        """Ctrl+S: dismiss with the entered values (GUID of the selected item, displayName, Status,
        description, identifier, each only when set) and return the same dict."""
        # self.log("Creating subscription request")
        self.response: dict = {}
        if self.selected_item:
            self.response["externalSourceGUID"] = self.selected_item
            self.response["guid"] = self.selected_item
            self.response["GUID"] = self.selected_item
        if self.display_name:
            self.response["displayName"] = self.display_name
        if self.status:
            self.response["Status"] = self.status
        if self.description:
            self.response["description"] = self.description
        if self.identifier:
            self.response["identifier"] = self.identifier
        self.dismiss(self.response)
        return self.response