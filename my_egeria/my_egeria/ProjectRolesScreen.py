"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides the Project Roles screen for My Profile: the roles linked to
   a project and the people who hold each one, and - for the project's leaders -
   creating, editing and deleting the project's own roles and appointing people
   to them.

   A project's own roles are anchored to it, so they are managed here. A role
   linked to the project but anchored elsewhere may be shared with other work: it
   is listed with its holders, and a leader can remove its link to the project,
   but not change the role or its appointments.

   Author: Peter Coldicott
"""
from textual import events, on
from textual.app import ComposeResult
from textual.containers import ScrollableContainer, Horizontal
from textual.screen import ModalScreen
from textual.widgets import DataTable, Header, Static, Footer, Input, Button, Select

from ProjectManageScreens import (AddProjectMemberScreen, EDITOR_ASSIGNMENT_TYPES, JOIN_ASSIGNMENT_TYPES,
                                  MEMBER_ASSIGNMENT_TYPES, _field, is_leader_row)
from profile_utils import set_screen_heading


def role_change_leaves_no_leader(members: list, role: dict, holders_losing: list[str] | None = None) -> bool:
    """True if a change to a leading role would leave the project with no leader.

    holders_losing names the GUIDs of the role's holders who lose it (all of them when None, as for deleting
    or unlinking the role, or changing its assignment type away from a leading one). A role that doesn't lead
    can't take the lead away. Members' assignment types are merged across their links, so anyone losing the
    role counts as losing the lead; the guard errs towards keeping a leader.
    """
    if role.get("assignment_type") not in EDITOR_ASSIGNMENT_TYPES:
        return False
    losing = set(holders_losing if holders_losing is not None else [h[2] for h in role.get("holders") or []])
    if not losing:
        return False
    return not any(is_leader_row(row) for row in members if row[4] not in losing)


class ProjectRoleFormScreen(ModalScreen):
    """Create a project role, or edit one: its name, description and the assignment type its holders take.

    Dismisses with {"name", "description", "assignment_type"}, or None if cancelled.
    """

    BINDINGS = [
        ("escape", "cancel", "Back"),
        ("ctrl+s", "submit", "Save"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, project_name: str, role: dict | None = None, *args, **kwargs):
        """Store the project's name, and the role being edited (None to create one)."""
        super().__init__(*args, **kwargs, id="project_role_form_screen")
        self.project_name = project_name
        self.role = role or {}

    def compose(self) -> ComposeResult:
        """Build the form, filled from the role when editing, with Save/Cancel buttons."""
        verb = "Edit Role" if self.role else "Create Role"
        current = self.role.get("assignment_type") or JOIN_ASSIGNMENT_TYPES[0]
        options = MEMBER_ASSIGNMENT_TYPES + ([current] if current not in MEMBER_ASSIGNMENT_TYPES else [])
        yield Header(show_clock=True)
        yield Static(f"{verb} - {self.project_name}", classes="span-3", id="project_role_form_title")
        yield ScrollableContainer(
            _field("Role name *", Input(value=self.role.get("name") or "", placeholder="e.g. Data Engineer",
                                        id="project_role_name"), classes="project_edit_field_wide"),
            _field("What the role does", Input(value=self.role.get("description") or "",
                                               id="project_role_description"), classes="project_edit_field_wide"),
            _field("Its holders take part in the project as",
                   Select([(t, t) for t in options], value=current, allow_blank=False,
                          id="project_role_assignment_type")),
            Horizontal(
                Button("Save", id="submit_project_role_btn", variant="primary"),
                Button("Cancel", id="cancel_project_role_btn", variant="warning"),
            ),
            id="project_role_form_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading and focus the name."""
        verb = "Edit Role" if self.role else "Create Role"
        set_screen_heading(self, f"Projects - {self.project_name} - {verb}")
        self.query_one("#project_role_name", Input).focus()

    def action_submit(self) -> None:
        """Dismiss with the role's details, or warn if the name is empty (Ctrl+S or the Save button)."""
        name = self.query_one("#project_role_name", Input).value.strip()
        if not name:
            self.notify("Please enter a name for the role", timeout=5, severity="warning")
            return
        self.dismiss({"name": name, "description": self.query_one("#project_role_description", Input).value.strip(),
                      "assignment_type": self.query_one("#project_role_assignment_type", Select).value})

    def action_cancel(self) -> None:
        """Dismiss with None (Escape or the Cancel button)."""
        self.dismiss(None)

    @on(Button.Pressed, "#submit_project_role_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """Save when the Save button is pressed."""
        self.action_submit()

    @on(Button.Pressed, "#cancel_project_role_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """Cancel when the Cancel button is pressed."""
        self.action_cancel()


class ConfirmRoleActionScreen(ModalScreen[bool]):
    """Confirmation prompt before deleting or unlinking a role or ending an appointment - or, from the Linked
    Projects screen, before changing a project link.

    Dismisses with True to go ahead, False to cancel.
    """

    BINDINGS = [("escape", "cancel", "Cancel")]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, title: str, question: str, explanation: str, button: str, *args, **kwargs):
        """Store the dialog's title, question, explanation and the go-ahead button's text."""
        super().__init__(*args, **kwargs, id="confirm_role_action_screen")
        self.title_text = title
        self.question = question
        self.explanation = explanation
        self.button = button

    def compose(self) -> ComposeResult:
        """Build the prompt with the go-ahead and Cancel buttons."""
        yield Header(show_clock=True)
        yield Static(self.title_text, classes="span-3", id="confirm_role_action_title")
        yield ScrollableContainer(
            Static(f"[b]{self.question}[/b]"),
            Static(self.explanation),
            Horizontal(
                Button(self.button, id="submit_role_action_btn", variant="error"),
                Button("Cancel", id="cancel_role_action_btn", variant="primary"),
            ),
            id="confirm_role_action_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading and focus Cancel, so going ahead needs a deliberate choice."""
        set_screen_heading(self, f"Projects - {self.title_text}")
        self.query_one("#cancel_role_action_btn", Button).focus()

    def action_cancel(self) -> None:
        """Dismiss with False when Escape is pressed."""
        self.dismiss(False)

    @on(Button.Pressed, "#submit_role_action_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """Dismiss with True when the go-ahead button is pressed."""
        self.dismiss(True)

    @on(Button.Pressed, "#cancel_role_action_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """Dismiss with False when the Cancel button is pressed."""
        self.dismiss(False)


class ProjectRolesScreen(ModalScreen):
    """The roles linked to a project, and the people holding the highlighted one.

    The Egeria work is done by the app's ProjectsMixin (get_project_roles, create_project_role,
    update_project_role, delete_project_role, unlink_project_role, appoint_to_role, end_role_appointment);
    this screen only drives it. Changes are offered to the project's leaders (can_edit), and only on the
    project's own roles - except removing a shared role's link to the project.

    Dismisses with 200 to go back to the project, or 210 to go on to the main screen. changed is True once
    any role or appointment has been changed.
    """

    BINDINGS = [
        ("escape", "back", "Back"),
        ("q", "quit", "Main Menu"),
        ("ctrl+n", "add_item", "New Role / Appointment"),
        ("ctrl+t", "edit_role", "Edit Role"),
        ("ctrl+d", "remove_item", "Delete Role / End Appointment"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, project_guid: str, project_name: str, can_edit: bool, members: list, *args, **kwargs):
        """Store the project, whether the user leads it, and its members rows (for the leader guard)."""
        super().__init__(id="project_roles_screen", *args, **kwargs)
        self.project_guid = project_guid
        self.project_name = project_name
        self.can_edit = can_edit
        self.members = list(members or [])
        self.roles: list[dict] = []
        self.changed = False
        self.last_active_table = "project_roles_table"

    def compose(self) -> ComposeResult:
        """Build the roles list with its buttons, and the highlighted role's holders with theirs."""
        yield Header(show_clock=True)
        yield Static(f"{self.project_name} - Roles", classes="span-3", id="project_roles_title")
        yield ScrollableContainer(
            Static("[b]Roles[/b]  [dim]the roles linked to the project; leaders: ctrl+n creates one, ctrl+t edits "
                   "the highlighted one, ctrl+d deletes it (or removes a shared role from the project)[/dim]"),
            DataTable(id="project_roles_table", zebra_stripes=True, cursor_type="row"),
            Static("", id="project_role_text"),
            Horizontal(
                Button("Create Role", id="create_role_btn", variant="primary"),
                Button("Edit Role", id="edit_role_btn", variant="primary"),
                Button("Delete Role", id="delete_role_btn", variant="error"),
                id="project_roles_buttons",
            ),
            id="project_roles_container",
        )
        yield ScrollableContainer(
            Static("[b]Holders[/b]  [dim]the people appointed to the highlighted role; with this list selected, "
                   "leaders: ctrl+n appoints someone, ctrl+d ends an appointment[/dim]"),
            DataTable(id="role_holders_table", zebra_stripes=True, cursor_type="row"),
            Horizontal(
                Button("Appoint", id="appoint_btn", variant="primary"),
                Button("End Appointment", id="end_appointment_btn", variant="error"),
                id="role_holders_buttons",
            ),
            id="role_holders_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading, add the tables' columns, load the roles and show what the user may do."""
        set_screen_heading(self, f"Project - {self.project_name} - Roles")
        self.query_one("#project_roles_table", DataTable).add_columns(
            "Role", "Holders Take Part As", "Holders", "Managed", "Description", "GUID")
        self.query_one("#role_holders_table", DataTable).add_columns("Name", "Qualified Name", "GUID")
        self.query_one("#project_roles_buttons", Horizontal).display = self.can_edit
        self.query_one("#role_holders_buttons", Horizontal).display = self.can_edit
        self._load_roles()

    def _load_roles(self, keep: str | None = None) -> None:
        """Fill the roles table, keeping the cursor on the role with GUID keep if it's still there."""
        roles = self.app.get_project_roles(self.project_guid)
        if roles is None:
            return
        self.roles = roles
        table = self.query_one("#project_roles_table", DataTable)
        table.clear()
        for role in roles:
            table.add_row(role["name"], role["assignment_type"], str(len(role["holders"])),
                          "Here" if role["project_role"] else "Elsewhere", role["description"], role["guid"],
                          key=role["guid"])
        if keep and any(r["guid"] == keep for r in roles):
            table.move_cursor(row=table.get_row_index(keep))
        self._show_holders()
        if not roles:
            self.query_one("#project_role_text", Static).update(
                "This project has no roles yet" + (" - ctrl+n creates one" if self.can_edit else ""))

    def _selected_role(self) -> dict | None:
        """The role under the roles table's cursor, or None if there are none."""
        table = self.query_one("#project_roles_table", DataTable)
        if table.row_count == 0:
            return None
        guid = table.get_row_at(table.cursor_row)[5]
        return next((r for r in self.roles if r["guid"] == guid), None)

    def _show_holders(self) -> None:
        """Fill the holders table for the highlighted role, and say whether it's managed here."""
        role = self._selected_role()
        table = self.query_one("#role_holders_table", DataTable)
        table.clear()
        if role is None:
            return
        for holder in role["holders"]:
            table.add_row(*holder, key=holder[2])
        self.query_one("#project_role_text", Static).update(
            f"[b]{role['name']}[/b]: {len(role['holders'])} holder(s), taking part as "
            f"{role['assignment_type'] or 'no assignment type'}." +
            ("" if role["project_role"] else "  [dim]This role belongs to other work, so its holders and details "
                                             "are managed there; it can only be removed from this project.[/dim]"))
        self.query_one("#delete_role_btn", Button).label = "Delete Role" if role["project_role"] else "Remove Role"

    def on_descendant_focus(self, event: events.DescendantFocus) -> None:
        """Track which DataTable was last focused."""
        if isinstance(event.widget, DataTable):
            self.last_active_table = event.widget.id or self.last_active_table

    @on(DataTable.RowHighlighted, "#project_roles_table")
    def handle_role_highlighted(self, event: DataTable.RowHighlighted) -> None:
        """Show the highlighted role's holders."""
        self._show_holders()

    @on(DataTable.RowSelected, "#project_roles_table")
    def handle_role_selected(self, event: DataTable.RowSelected) -> None:
        """Move to the holders of a role when its row is selected."""
        self.query_one("#role_holders_table", DataTable).focus()

    # --- checks -----------------------------------------------------------------

    def _managed_role(self, doing: str, shared_ok: bool = False) -> dict | None:
        """The highlighted role if the user may change it, otherwise None after warning why not.
        doing completes 'can ...'; shared_ok allows a role managed elsewhere."""
        if not self.can_edit:
            self.notify(f"Only the project's leaders ({', '.join(EDITOR_ASSIGNMENT_TYPES)}) can {doing}",
                        timeout=5, severity="warning")
            return None
        role = self._selected_role()
        if role is None:
            self.notify("This project has no roles to select", timeout=5, severity="warning")
            return None
        if not role["project_role"] and not shared_ok:
            self.notify(f"{role['name']} belongs to other work, so it is managed there, not here", timeout=10,
                        severity="warning")
            return None
        return role

    def _no_leader_warning(self, role: dict) -> None:
        """Warn that the change would leave the project without a leader."""
        self.notify(f"That would leave the project with no leader: make someone else a "
                    f"{' or '.join(EDITOR_ASSIGNMENT_TYPES)} first", timeout=10, severity="warning")

    def _done(self, keep: str | None = None) -> None:
        """Note the change, and reload the roles and the members (which the leader guard reads)."""
        self.changed = True
        members = self.app.get_project_members(self.project_guid)
        if members is not None:
            self.members = list(members)
        self._load_roles(keep)

    # --- roles ------------------------------------------------------------------

    def action_create_role(self) -> None:
        """Open the role form and create the role it returns (ctrl+n on the roles list, or Create Role)."""
        if not self.can_edit:
            self.notify(f"Only the project's leaders ({', '.join(EDITOR_ASSIGNMENT_TYPES)}) can create roles",
                        timeout=5, severity="warning")
            return

        def on_form(result: dict | None) -> None:
            """Create the role via the app and reload the roles, with the new one highlighted."""
            if not result:
                return
            guid = self.app.create_project_role(self.project_guid, result["name"], result["description"],
                                                result["assignment_type"])
            if guid:
                self._done(guid)

        self.app.push_screen(ProjectRoleFormScreen(self.project_name), callback=on_form)

    def action_edit_role(self) -> None:
        """Open the role form for the highlighted project role and apply its changes (ctrl+t or Edit Role)."""
        role = self._managed_role("edit roles")
        if role is None:
            return

        def on_form(result: dict | None) -> None:
            """Apply the changes via the app, unless they would leave the project with no leader."""
            if not result:
                return
            if (result["assignment_type"] not in EDITOR_ASSIGNMENT_TYPES
                    and role_change_leaves_no_leader(self.members, role)):
                self._no_leader_warning(role)
                return
            if self.app.update_project_role(self.project_guid, role, result["name"], result["description"],
                                            result["assignment_type"]):
                self._done(role["guid"])

        self.app.push_screen(ProjectRoleFormScreen(self.project_name, role), callback=on_form)

    def action_delete_role(self) -> None:
        """Delete the highlighted project role, or remove a shared role from the project, after confirmation
        (ctrl+d on the roles list, or Delete/Remove Role)."""
        role = self._managed_role("delete roles", shared_ok=True)
        if role is None:
            return
        if role_change_leaves_no_leader(self.members, role):
            self._no_leader_warning(role)
            return
        holders = f"Its {len(role['holders'])} holder(s) will no longer be members through it."
        if role["project_role"]:
            screen = ConfirmRoleActionScreen("Delete Role", f"Delete the role {role['name']}?",
                                             f"{holders} The role and its appointments are deleted.", "Delete")
        else:
            screen = ConfirmRoleActionScreen("Remove Role", f"Remove {role['name']} from {self.project_name}?",
                                             f"{holders} The role itself, which belongs to other work, is not "
                                             f"changed.", "Remove")

        def on_confirm(proceed: bool) -> None:
            """Delete or unlink the role via the app once confirmed, and reload the roles."""
            if not proceed:
                return
            done = (self.app.delete_project_role(role) if role["project_role"]
                    else self.app.unlink_project_role(self.project_guid, role))
            if done:
                self._done()

        self.app.push_screen(screen, callback=on_confirm)

    # --- appointments -----------------------------------------------------------

    def action_appoint(self) -> None:
        """Find a person and appoint them to the highlighted project role (ctrl+n on the holders list, or
        Appoint)."""
        role = self._managed_role("appoint people to roles")
        if role is None:
            return

        def on_pick(result: dict | None) -> None:
            """Appoint the person via the app and reload the roles."""
            if result and self.app.appoint_to_role(role, result["guid"], result["name"]):
                self._done(role["guid"])

        self.app.push_screen(AddProjectMemberScreen(self.project_name, {h[2] for h in role["holders"]},
                                                    action=f"Appoint to {role['name']}", ask_assignment=False),
                             callback=on_pick)

    def action_end_appointment(self) -> None:
        """End the highlighted holder's appointment to the highlighted project role after confirmation
        (ctrl+d on the holders list, or End Appointment)."""
        role = self._managed_role("end appointments")
        if role is None:
            return
        table = self.query_one("#role_holders_table", DataTable)
        if table.row_count == 0:
            self.notify(f"No one holds {role['name']}", timeout=5, severity="warning")
            return
        name, _, guid = table.get_row_at(table.cursor_row)
        if role_change_leaves_no_leader(self.members, role, [guid]):
            self._no_leader_warning(role)
            return

        def on_confirm(proceed: bool) -> None:
            """End the appointment via the app once confirmed, and reload the roles."""
            if proceed and self.app.end_role_appointment(role, guid, name):
                self._done(role["guid"])

        who = "you" if guid == self.app.user_GUID else name
        self.app.push_screen(ConfirmRoleActionScreen(
            "End Appointment", f"End {name}'s appointment to {role['name']}?",
            f"Only the appointment ends: {who} will no longer be a member through this role.", "End Appointment"),
            callback=on_confirm)

    # --- buttons and bindings ---------------------------------------------------

    @on(Button.Pressed, "#create_role_btn")
    def handle_create_role_button(self, event: Button.Pressed) -> None:
        """Create a role when the Create Role button is pressed."""
        self.action_create_role()

    @on(Button.Pressed, "#edit_role_btn")
    def handle_edit_role_button(self, event: Button.Pressed) -> None:
        """Edit the highlighted role when the Edit Role button is pressed."""
        self.action_edit_role()

    @on(Button.Pressed, "#delete_role_btn")
    def handle_delete_role_button(self, event: Button.Pressed) -> None:
        """Delete (or remove) the highlighted role when its button is pressed."""
        self.action_delete_role()

    @on(Button.Pressed, "#appoint_btn")
    def handle_appoint_button(self, event: Button.Pressed) -> None:
        """Appoint someone to the highlighted role when the Appoint button is pressed."""
        self.action_appoint()

    @on(Button.Pressed, "#end_appointment_btn")
    def handle_end_appointment_button(self, event: Button.Pressed) -> None:
        """End the highlighted appointment when the End Appointment button is pressed."""
        self.action_end_appointment()

    def action_add_item(self) -> None:
        """ctrl+n appoints someone when the holders list was last active, and creates a role otherwise."""
        if self.last_active_table == "role_holders_table":
            self.action_appoint()
        else:
            self.action_create_role()

    def action_remove_item(self) -> None:
        """ctrl+d ends an appointment when the holders list was last active, and deletes a role otherwise."""
        if self.last_active_table == "role_holders_table":
            self.action_end_appointment()
        else:
            self.action_delete_role()

    def action_back(self) -> None:
        """Escape goes back to the project, dismissing with 200."""
        self.dismiss(200)

    def action_quit(self) -> None:
        """q goes straight back to the main screen, dismissing with 210."""
        self.dismiss(210)
