"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides the screens a project's leaders use to manage it from
   My Profile: Edit Project (its details and kind), Record Progress (its
   status, phase and health, actual start and completion, and a progress note),
   the team screens - Add Member, Change Assignment and Remove Member - and
   Delete Project.

   Only a project's leaders - members whose assignment type is one of
   EDITOR_ASSIGNMENT_TYPES, directly or through a role - are offered these.
   That is a guide for the user, not security: Egeria decides what each user
   may change, and refuses with an error that the app shows.

   Author: Peter Coldicott
"""
from datetime import datetime

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.containers import ScrollableContainer, Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Header, Static, Footer, Input, Button, Select, TextArea, Switch

from paging_support import early_stop_note, heading_count, is_complete, none_words
from plain_text import DataTable, plain_options, styled
from profile_utils import set_screen_heading

# The assignment types whose holders lead a project, and so may edit it. ProjectManagement is not one:
# anyone can join a project as ProjectManagement, so it would let anyone edit.
EDITOR_ASSIGNMENT_TYPES = ("Leader", "ProjectManager")
# Assignment types offered when a user joins an existing project
JOIN_ASSIGNMENT_TYPES = ["Contributor", "Observer", "ProjectManagement"]
# Assignment types a leader can give a member: leading ones first
MEMBER_ASSIGNMENT_TYPES = list(EDITOR_ASSIGNMENT_TYPES) + JOIN_ASSIGNMENT_TYPES
# The "Member Through" value of a person linked to the project directly, rather than through a role
DIRECT_MEMBER = "Direct"
# The project kinds offered when editing: Project, or one of the ProjectKind classifications
EDIT_PROJECT_KINDS = ["Project", "Campaign", "Task", "PersonalProject", "StudyProject", "Experiment",
                      "Investigation"]
DATE_FORMAT = "%Y-%m-%d"
# How many of a project's most recent blog posts are listed (so a count of this many may be more)
LATEST_POSTS = 20
# Edit Project's date fields: (property, label)
DATE_FIELDS = (("plannedStartDate", "Planned Start"), ("plannedCompletionDate", "Planned Completion"),
               ("actualStartDate", "Actual Start"), ("actualCompletionDate", "Actual Completion"))
# Edit Project's selects with valid values: (property, label)
VALUE_FIELDS = (("projectStatus", "Status"), ("projectPhase", "Phase"), ("projectHealth", "Health"))
# Edit Project's multi-line fields: (property, label)
TEXT_FIELDS = (("mission", "Mission"), ("scope", "Scope (what is in and out of the project)"),
               ("successCriteria", "Success Criteria"))


def can_edit_project(members: list | None, user_guid: str) -> bool:
    """True if the user is one of the project's leaders.

    members holds the (name, assignment types, member through, qualified name, GUID) rows that
    get_project_members returns, where assignment types is a ", "-separated list.
    """
    for row in members or []:
        if row[4] == user_guid:
            return any(t in EDITOR_ASSIGNMENT_TYPES for t in str(row[1]).split(", "))
    return False


def is_leader_row(row) -> bool:
    """True if a members row's assignment types include a leading one."""
    return any(t in EDITOR_ASSIGNMENT_TYPES for t in str(row[1]).split(", "))


def is_direct_member(row) -> bool:
    """True if a members row includes a direct link from the person to the project (not only through roles)."""
    return DIRECT_MEMBER in str(row[2]).split("; ")


def leaves_no_leader(members: list, person_guid: str, new_assignment_type: str | None) -> bool:
    """True if giving the person new_assignment_type (None: removing them) would leave the project with no leader.

    Members' assignment types are merged across their direct link and their roles, so a person who leads only
    through a role is counted as losing the lead too; the guard errs towards keeping a leader.
    """
    if new_assignment_type in EDITOR_ASSIGNMENT_TYPES:
        return False
    return not any(is_leader_row(row) for row in members if row[4] != person_guid)


def date_text(value) -> str:
    """The YYYY-MM-DD part of an Egeria date ('2026-12-17T09:30:00.000+00:00' -> '2026-12-17'), "" if unset."""
    return str(value)[:10] if value else ""


def today() -> str:
    """Today's date as YYYY-MM-DD."""
    return datetime.now().strftime(DATE_FORMAT)


def _field(label: str, widget, classes: str = "project_edit_field") -> Vertical:
    """A form field: its label above its widget."""
    return Vertical(Static(label, classes="project_edit_label", markup=False), widget, classes=classes)


def _value_options(values: list[str], current: str) -> list[tuple[Text, str]]:
    """Select options for a valid-values field, with the project's current value added if it isn't one of them,
    so opening the form never changes a value the user didn't touch."""
    options = list(values)
    if current and current not in options:
        options.append(current)
    return plain_options((v, v) for v in options)


class EditProjectScreen(ModalScreen):
    """Edit a project's details: name, description, identifier, kind, priority, status, phase, health, dates,
    mission, scope and success criteria.

    Opens filled from the details get_project_details returned. Dismisses with
    {"changes": {property: new value, ...}, "kind": kind}, holding only the fields the user changed
    ("" or None for one they cleared; kind is None if unchanged), or None if cancelled.
    """

    BINDINGS = [
        ("escape", "cancel", "Back"),
        ("ctrl+s", "submit", "Save"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, project_name: str, details: dict, valid_values: dict[str, list[str]], *args, **kwargs):
        """Store the project's name, its current details and the values to offer for status, phase and health."""
        super().__init__(*args, **kwargs, id="edit_project_screen")
        self.project_name = project_name
        self.details = details
        self.valid_values = valid_values
        # The text each field opened with, to tell which ones the user changed
        self.initial: dict[str, str] = {}

    def compose(self) -> ComposeResult:
        """Build the form, every field filled with the project's current value, and Save/Cancel buttons."""
        d = self.details
        kind = d.get("kind") or "Project"
        kinds = EDIT_PROJECT_KINDS + ([kind] if kind not in EDIT_PROJECT_KINDS else [])
        priority = "" if d.get("priority") in (None, "") else str(d.get("priority"))
        yield Header(show_clock=True)
        yield Static(f"Edit Project - {self.project_name}", classes="span-3", id="edit_project_title", markup=False)
        yield ScrollableContainer(
            Horizontal(
                _field("Name *", Input(value=str(d.get("displayName") or ""), id="edit_project_displayName")),
                _field("Identifier", Input(value=str(d.get("identifier") or ""), id="edit_project_identifier")),
            ),
            _field("Description *", Input(value=str(d.get("description") or ""), id="edit_project_description"),
                   classes="project_edit_field_wide"),
            Horizontal(
                _field("Kind", Select(plain_options((k, k) for k in kinds), value=kind, allow_blank=False,
                                      id="edit_project_kind")),
                _field("Priority (a whole number)", Input(value=priority, id="edit_project_priority")),
            ),
            Horizontal(*(
                _field(label, Select(_value_options(self.valid_values.get(key, []), str(d.get(key) or "")),
                                     value=str(d.get(key)) if d.get(key) else Select.NULL,
                                     allow_blank=True, prompt="(not set)", id=f"edit_project_{key}"))
                for key, label in VALUE_FIELDS)),
            Horizontal(*(
                _field(f"{label} (YYYY-MM-DD)", Input(value=date_text(d.get(key)), placeholder="YYYY-MM-DD",
                                                      id=f"edit_project_{key}"))
                for key, label in DATE_FIELDS)),
            *(_field(label, TextArea(str(d.get(key) or ""), id=f"edit_project_{key}", classes="project_edit_text"),
                     classes="project_edit_field_wide")
              for key, label in TEXT_FIELDS),
            Horizontal(
                Button("Save", id="submit_edit_project_btn", variant="primary"),
                Button("Cancel", id="cancel_edit_project_btn", variant="warning"),
            ),
            id="edit_project_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading, note each field's starting text and focus the name input."""
        set_screen_heading(self, f"Projects - Edit {self.project_name}")
        self.initial = self._form_values()
        self.query_one("#edit_project_displayName", Input).focus()

    def _form_values(self) -> dict[str, str]:
        """The text of every field, by property name ("" for an unset select)."""
        values = {}
        for key in ("displayName", "identifier", "description", "priority") + tuple(k for k, _ in DATE_FIELDS):
            values[key] = self.query_one(f"#edit_project_{key}", Input).value.strip()
        for key, _ in VALUE_FIELDS:
            value = self.query_one(f"#edit_project_{key}", Select).value
            values[key] = value if isinstance(value, str) else ""
        for key, _ in TEXT_FIELDS:
            values[key] = self.query_one(f"#edit_project_{key}", TextArea).text.strip()
        values["kind"] = self.query_one("#edit_project_kind", Select).value
        return values

    def _problem(self, values: dict[str, str]) -> str | None:
        """Why the form can't be saved, or None if it can."""
        if not values["displayName"] or not values["description"]:
            return "Please enter both a name and a description for the project"
        if values["priority"]:
            try:
                int(values["priority"])
            except ValueError:
                return "Priority must be a whole number"
        for key, label in DATE_FIELDS:
            if values[key]:
                try:
                    datetime.strptime(values[key], DATE_FORMAT)
                except ValueError:
                    return f"{label} must be a date in the form YYYY-MM-DD"
        return None

    def action_submit(self) -> None:
        """Dismiss with the changed fields, or warn about the first problem (Ctrl+S or the Save button)."""
        values = self._form_values()
        problem = self._problem(values)
        if problem:
            self.notify(problem, timeout=5, severity="warning")
            return
        changes = {}
        for key, value in values.items():
            if key == "kind" or value == self.initial.get(key):
                continue
            if key == "priority":
                changes[key] = int(value) if value else None
            else:
                changes[key] = value
        kind = values["kind"] if values["kind"] != self.initial.get("kind") else None
        self.dismiss({"changes": changes, "kind": kind})

    def action_cancel(self) -> None:
        """Dismiss with None (Escape or the Cancel button)."""
        self.dismiss(None)

    @on(Button.Pressed, "#submit_edit_project_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """Save the project when the Save button is pressed."""
        self.action_submit()

    @on(Button.Pressed, "#cancel_edit_project_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """Cancel when the Cancel button is pressed."""
        self.action_cancel()


class ProjectProgressScreen(ModalScreen):
    """Record progress on a project: its status, phase and health, that it started or completed today, and a note.

    Opens with the project's current status, phase and health. "Started today" is offered only while the project
    has no actual start date, and "Completed today" only while it has no actual completion date. Dismisses with
    {"changes": {property: new value, ...}, "note": text}, holding only what the user changed (an empty
    note if they wrote none), or None if cancelled. Saving with nothing changed and no note is refused.
    """

    BINDINGS = [
        ("escape", "cancel", "Back"),
        ("ctrl+s", "submit", "Save"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, project_name: str, details: dict, valid_values: dict[str, list[str]], *args, **kwargs):
        """Store the project's name, its current details and the values to offer for status, phase and health."""
        super().__init__(*args, **kwargs, id="project_progress_screen")
        self.project_name = project_name
        self.details = details
        self.valid_values = valid_values

    def compose(self) -> ComposeResult:
        """Build the form: status, phase and health, the started/completed switches, the note, Save/Cancel."""
        d = self.details
        started, completed = date_text(d.get("actualStartDate")), date_text(d.get("actualCompletionDate"))
        yield Header(show_clock=True)
        yield Static(f"Record Progress - {self.project_name}", classes="span-3", id="project_progress_title", markup=False)
        yield ScrollableContainer(
            Horizontal(*(
                _field(label, Select(_value_options(self.valid_values.get(key, []), str(d.get(key) or "")),
                                     value=str(d.get(key)) if d.get(key) else Select.NULL,
                                     allow_blank=True, prompt="(not set)", id=f"progress_{key}"))
                for key, label in VALUE_FIELDS)),
            Horizontal(
                Static(f"Started on {started}" if started else "Started today (sets the Actual Start date)",
                       classes="progress_switch_label", markup=False),
                Switch(value=False, id="progress_started", disabled=bool(started)),
                Static(f"Completed on {completed}" if completed
                       else "Completed today (sets the Actual Completion date)", classes="progress_switch_label",
                       markup=False),
                Switch(value=False, id="progress_completed", disabled=bool(completed)),
                classes="progress_switch_row",
            ),
            _field("Progress note (posted to the project blog, with what you changed)",
                   TextArea(id="progress_note", classes="project_edit_text"), classes="project_edit_field_wide"),
            Horizontal(
                Button("Save", id="submit_progress_btn", variant="primary"),
                Button("Cancel", id="cancel_progress_btn", variant="warning"),
            ),
            id="project_progress_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading and focus the note."""
        set_screen_heading(self, f"Projects - Record Progress on {self.project_name}")
        self.query_one("#progress_note", TextArea).focus()

    def action_submit(self) -> None:
        """Dismiss with what changed and the note, or warn if there's neither (Ctrl+S or the Save button)."""
        changes = {}
        for key, _ in VALUE_FIELDS:
            value = self.query_one(f"#progress_{key}", Select).value
            value = value if isinstance(value, str) else ""
            if value != str(self.details.get(key) or ""):
                changes[key] = value
        if self.query_one("#progress_started", Switch).value:
            changes["actualStartDate"] = today()
        if self.query_one("#progress_completed", Switch).value:
            changes["actualCompletionDate"] = today()
        note = self.query_one("#progress_note", TextArea).text.strip()
        if not changes and not note:
            self.notify("Please change the status, phase or health, or write a progress note", timeout=5,
                        severity="warning")
            return
        self.dismiss({"changes": changes, "note": note})

    def action_cancel(self) -> None:
        """Dismiss with None (Escape or the Cancel button)."""
        self.dismiss(None)

    @on(Button.Pressed, "#submit_progress_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """Save the progress when the Save button is pressed."""
        self.action_submit()

    @on(Button.Pressed, "#cancel_progress_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """Cancel when the Cancel button is pressed."""
        self.action_cancel()


class AddProjectMemberScreen(ModalScreen):
    """Find a person and add them to the project with an assignment type - or, with ask_assignment=False, just pick
    a person (to appoint them to a project role).

    People are found by the app's search_people_for_project; anyone in exclude_guids is left out of the results.
    Dismisses with {"guid", "name", "assignment_type"} (assignment_type None when not asked), or None if cancelled.
    """

    BINDINGS = [
        ("escape", "cancel", "Back"),
        ("ctrl+s", "submit", "Save"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, project_name: str, member_guids: set[str], *args, action: str = "Add Member",
                 ask_assignment: bool = True, assignment_types: list[str] | None = None, area: str = "Projects",
                 **kwargs):
        """Store the project's name, the GUIDs to leave out of the results, the action's name (the title and
        button text), whether to ask for an assignment type, the types to offer (the
        project ones if not given) and the area named in the heading. Teams uses this screen too."""
        super().__init__(*args, **kwargs, id="add_project_member_screen")
        self.project_name = project_name
        self.member_guids = set(member_guids)
        self.action = action
        self.ask_assignment = ask_assignment
        self.assignment_types = assignment_types or MEMBER_ASSIGNMENT_TYPES
        self.area = area

    def _heading(self, count: str = "") -> str:
        """The heading of the people found; count is heading_count's words."""
        choose = "choose their assignment type " if self.ask_assignment else ""
        return (f"[b]Find the person[/b]{count}  [dim]enter part of their name ('*' for everyone) and press return; "
                f"highlight them, {choose}and press ctrl+s[/dim]")

    def compose(self) -> ComposeResult:
        """Build the search, the people found, the assignment type and Add/Cancel buttons."""
        yield Header(show_clock=True)
        yield Static(f"{self.action} - {self.project_name}", classes="span-3", id="add_project_member_title", markup=False)
        yield ScrollableContainer(
            Static(self._heading(), id="member_people_heading"),
            Input(placeholder="Search term or *", id="member_search_input"),
            DataTable(id="member_people_table", zebra_stripes=True, cursor_type="row"),
            _field("Assignment type", Select([(t, t) for t in self.assignment_types],
                                             value=JOIN_ASSIGNMENT_TYPES[0], allow_blank=False,
                                             id="member_assignment_type")),
            Horizontal(
                Button(self.action, id="submit_add_member_btn", variant="primary"),
                Button("Cancel", id="cancel_add_member_btn", variant="warning"),
            ),
            id="add_project_member_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading, add the table's columns and focus the search input."""
        set_screen_heading(self, f"{self.area} - {self.project_name} - {self.action}")
        self.query_one("#member_people_table", DataTable).add_columns("Name", "Qualified Name", "GUID")
        if not self.ask_assignment:
            self.query_one("#member_assignment_type", Select).parent.display = False
        self.query_one("#member_search_input", Input).focus()

    def _search(self, search_string: str) -> None:
        """Fill the people table with the people matching search_string who aren't already members."""
        found = self.app.search_people_for_project(search_string)
        if found is None:
            return
        table = self.query_one("#member_people_table", DataTable)
        table.clear()
        for row in found:
            if row[2] not in self.member_guids:
                table.add_row(*row, key=row[2])
        self.query_one("#member_people_heading", Static).update(self._heading(heading_count(found, table.row_count)))
        if table.row_count == 0:
            if is_complete(found):
                self.notify(f"No one matches {search_string}, apart from anyone already listed", timeout=5,
                            severity="warning")
            else:
                self.notify(none_words("people", complete=False, matching=search_string), timeout=10,
                            severity="warning")
        else:
            if early_stop_note(found):
                self.notify(found.note, timeout=10, severity="warning")
            table.focus()

    @on(Input.Submitted, "#member_search_input")
    def handle_search_submitted(self, event: Input.Submitted) -> None:
        """Run the search when return is pressed in the search input."""
        self._search(event.value.strip() or "*")

    @on(DataTable.RowSelected, "#member_people_table")
    def handle_person_selected(self, event: DataTable.RowSelected) -> None:
        """Move on to the assignment type when a person's row is selected, or finish if none is asked for."""
        if self.ask_assignment:
            self.query_one("#member_assignment_type", Select).focus()
        else:
            self.action_submit()

    def action_submit(self) -> None:
        """Dismiss with the highlighted person and the assignment type, or warn if no one is listed."""
        table = self.query_one("#member_people_table", DataTable)
        if table.row_count == 0:
            self.notify("Please find the person first", timeout=5, severity="warning")
            return
        name, _, guid = table.get_row_at(table.cursor_row)
        assignment_type = self.query_one("#member_assignment_type", Select).value if self.ask_assignment else None
        self.dismiss({"guid": guid, "name": name, "assignment_type": assignment_type})

    def action_cancel(self) -> None:
        """Dismiss with None (Escape or the Cancel button)."""
        self.dismiss(None)

    @on(Button.Pressed, "#submit_add_member_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """Choose the highlighted person when the action's button is pressed."""
        self.action_submit()

    @on(Button.Pressed, "#cancel_add_member_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """Cancel when the Cancel button is pressed."""
        self.action_cancel()


class ChangeAssignmentScreen(ModalScreen):
    """Choose a new assignment type for a member of the project.

    Dismisses with the new assignment type, or None if cancelled or unchanged.
    """

    BINDINGS = [
        ("escape", "cancel", "Back"),
        ("ctrl+s", "submit", "Save"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, project_name: str, person_name: str, current_types: str, *args,
                 assignment_types: list[str] | None = None, area: str = "Projects", **kwargs):
        """Store the project's and person's names, the person's current assignment types (", "-separated), the
        types to offer (the project ones if not given) and the area named in the heading. Teams uses this too."""
        super().__init__(*args, **kwargs, id="change_assignment_screen")
        self.project_name = project_name
        self.person_name = person_name
        self.current_types = current_types
        self.assignment_types = assignment_types or MEMBER_ASSIGNMENT_TYPES
        self.area = area

    def compose(self) -> ComposeResult:
        """Build the prompt, the assignment type select and Save/Cancel buttons."""
        current = [t for t in str(self.current_types).split(", ") if t]
        start = next((t for t in current if t in self.assignment_types), JOIN_ASSIGNMENT_TYPES[0])
        options = self.assignment_types + [t for t in current if t not in self.assignment_types]
        yield Header(show_clock=True)
        yield Static(f"Change Assignment - {self.project_name}", classes="span-3", id="change_assignment_title", markup=False)
        yield ScrollableContainer(
            Static(styled("[b]$name[/b] is currently: $types", name=self.person_name,
                          types=self.current_types or "no assignment type")),
            _field("New assignment type", Select(plain_options((t, t) for t in options), value=start, allow_blank=False,
                                                 id="new_assignment_type")),
            Horizontal(
                Button("Save", id="submit_change_assignment_btn", variant="primary"),
                Button("Cancel", id="cancel_change_assignment_btn", variant="warning"),
            ),
            id="change_assignment_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading and focus the select."""
        set_screen_heading(self, f"{self.area} - Change {self.person_name}'s Assignment")
        self.query_one("#new_assignment_type", Select).focus()

    def action_submit(self) -> None:
        """Dismiss with the chosen type, or with None if it's the person's only current one."""
        chosen = self.query_one("#new_assignment_type", Select).value
        if chosen == self.current_types:
            self.notify(f"{self.person_name} is already {chosen}", timeout=5)
            self.dismiss(None)
            return
        self.dismiss(chosen)

    def action_cancel(self) -> None:
        """Dismiss with None (Escape or the Cancel button)."""
        self.dismiss(None)

    @on(Button.Pressed, "#submit_change_assignment_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """Save when the Save button is pressed."""
        self.action_submit()

    @on(Button.Pressed, "#cancel_change_assignment_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """Cancel when the Cancel button is pressed."""
        self.action_cancel()


class ConfirmRemoveMemberScreen(ModalScreen[bool]):
    """Confirmation prompt shown before a leader removes a member from the project.

    Dismisses with True to remove them, False to cancel.
    """

    BINDINGS = [("escape", "cancel", "Cancel")]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, project_name: str, person_name: str, is_self: bool = False, *args,
                 area: str = "Projects", **kwargs):
        """Store the names of the project and the person, whether the person is the user, and the area named in the
        heading. Teams uses this screen too."""
        super().__init__(*args, **kwargs, id="confirm_remove_member_screen")
        self.project_name = project_name
        self.person_name = person_name
        self.is_self = is_self
        self.area = area

    def compose(self) -> ComposeResult:
        """Build the prompt with Remove and Cancel buttons."""
        what = self.area.lower().removesuffix("s")
        who = "yourself" if self.is_self else self.person_name
        yield Header(show_clock=True)
        yield Static("Remove Member", classes="span-3", id="confirm_remove_member_title")
        yield ScrollableContainer(
            Static(styled("[b]Remove $who from $name?[/b]", who=who, name=self.project_name)),
            Static(f"Only the link between them and the {what} is removed; their profile is not changed."
                   + (f"\nYou will no longer be a member, so you won't be able to manage the {what}."
                      if self.is_self else "")),
            Horizontal(
                Button("Remove", id="submit_remove_member_btn", variant="error"),
                Button("Cancel", id="cancel_remove_member_btn", variant="primary"),
            ),
            id="confirm_remove_member_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading and focus Cancel, so removing needs a deliberate choice."""
        set_screen_heading(self, f"{self.area} - Remove {self.person_name}")
        self.query_one("#cancel_remove_member_btn", Button).focus()

    def action_cancel(self) -> None:
        """Dismiss with False when Escape is pressed."""
        self.dismiss(False)

    @on(Button.Pressed, "#submit_remove_member_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """Dismiss with True when the Remove button is pressed."""
        self.dismiss(True)

    @on(Button.Pressed, "#cancel_remove_member_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """Dismiss with False when the Cancel button is pressed."""
        self.dismiss(False)


class ConfirmDeleteProjectScreen(ModalScreen[bool]):
    """Confirmation shown before a leader deletes a project: Delete stays disabled until the project's name is
    typed exactly. ConfirmDeleteTeamScreen is this prompt for a team.

    Dismisses with True to delete it, False to cancel.
    """

    KIND = "Project"

    BINDINGS = [("escape", "cancel", "Cancel")]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, project_name: str, member_count: int = 0, post_count: int | None = 0, *args, **kwargs):
        """Store the project's name and how many members and blog posts it has, to show what goes."""
        super().__init__(*args, **kwargs, id="confirm_delete_project_screen")
        self.project_name = project_name
        self.member_count = member_count
        self.post_count = post_count

    def compose(self) -> ComposeResult:
        """Build the warning, the name input and Delete/Cancel buttons."""
        yield Header(show_clock=True)
        yield Static(f"Delete {self.KIND}", classes="span-3", id="confirm_delete_project_title")
        yield ScrollableContainer(
            Static(styled("[b]Delete $name?[/b]  This can't be undone from My Profile.", name=self.project_name)),
            Static(self._what_goes(), markup=False),
            _field(f"Type the {self.KIND.lower()}'s name to confirm", Input(placeholder=self.project_name,
                                                               id="confirm_delete_project_name"),
                   classes="project_edit_field_wide"),
            Horizontal(
                Button("Delete", id="submit_delete_project_btn", variant="error", disabled=True),
                Button("Cancel", id="cancel_delete_project_btn", variant="primary"),
            ),
            id="confirm_delete_project_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading and focus the name input."""
        set_screen_heading(self, f"{self.KIND}s - Delete {self.project_name}")
        self.query_one("#confirm_delete_project_name", Input).focus()

    @staticmethod
    def _plural(n: int, word: str) -> str:
        """'1 member', '3 members'"""
        return f"{n} {word}{'' if n == 1 else 's'}"

    def _posts_lost(self) -> str:
        """A sentence saying how many blog posts will be lost, or "" if there are none. A post_count of None means
        the blog hasn't been read."""
        if self.post_count is None:
            return " The blog hasn't been read, so any posts on it aren't counted here; they will be lost."
        return (f" The blog has {'at least ' if self.post_count >= LATEST_POSTS else ''}"
                f"{self._plural(self.post_count, 'post')} that will be lost." if self.post_count else "")

    def _what_goes(self) -> str:
        """What is deleted with the project, and what isn't."""
        return (f"Its blog, blog posts and comments are deleted with it. Its "
                f"{self._plural(self.member_count, 'member')} keep their profiles, and its resources and "
                f"sub-projects are not deleted: only their links to the project are removed.{self._posts_lost()}")

    def _confirmed(self) -> bool:
        """True once the name input holds the project's name exactly (surrounding spaces ignored)."""
        return self.query_one("#confirm_delete_project_name", Input).value.strip() == self.project_name

    @on(Input.Changed, "#confirm_delete_project_name")
    def handle_name_changed(self, event: Input.Changed) -> None:
        """Enable Delete only while the typed name matches."""
        self.query_one("#submit_delete_project_btn", Button).disabled = not self._confirmed()

    @on(Input.Submitted, "#confirm_delete_project_name")
    def handle_name_submitted(self, event: Input.Submitted) -> None:
        """Return in the name input deletes once the name matches, otherwise says what's needed."""
        if self._confirmed():
            self.dismiss(True)
        else:
            self.notify(f"Type {self.project_name} exactly to delete it", timeout=5, severity="warning")

    def action_cancel(self) -> None:
        """Dismiss with False when Escape is pressed."""
        self.dismiss(False)

    @on(Button.Pressed, "#submit_delete_project_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """Dismiss with True when the Delete button is pressed (it is enabled only once the name matches)."""
        if self._confirmed():
            self.dismiss(True)

    @on(Button.Pressed, "#cancel_delete_project_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """Dismiss with False when the Cancel button is pressed."""
        self.dismiss(False)
