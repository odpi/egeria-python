"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides the Linked Projects screen for My Profile: the projects a
   project is linked to through the project hierarchy (the projects it is part of,
   and its sub-projects) and through dependencies (the projects it depends on, and
   those that depend on it), shown as a tree.

   Each linked project can be expanded to follow the chain further in the same
   direction - up or down the hierarchy, or along the dependencies - one level at a
   time, as far as Egeria lets the user see. Selecting a project makes it the
   current project: the screen dismisses with it, and the Project screen opens it
   on top of itself, so escape steps back through the projects visited.

   Egeria decides what the user may see. It leaves out a linked project the user
   may not read without saying so, and so the chain behind it; when it refuses to
   let the user read a project the screen asks for, the project is marked
   "Not permitted" in the tree.

   The project's leaders can add a link to another project, found by searching, and
   remove one of the project's own links. A project has only one parent, so linking a
   project under another moves it from the parent it had: the screen asks first.

   Author: Peter Coldicott
"""

from rich.text import Text
from textual import on
from textual.binding import Binding
from textual.app import ComposeResult
from textual.containers import Horizontal, ScrollableContainer
from textual.content import Content
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Input, Select, Static, Switch
from textual.widgets.tree import TreeNode

from paging_support import early_stop_note, heading_count, is_complete, none_words
from ProjectManageScreens import _field
from ProjectRolesScreen import ConfirmRoleActionScreen
from plain_text import DataTable, Tree, styled
from profile_utils import set_screen_heading

# The tree's branches, in the order shown: direction -> label. The directions are project_handler's
# PROJECT_LINK_DIRECTIONS keys; they are repeated here so the screen doesn't import the handler.
BRANCHES = {
    "parents": "⬆ Part of",
    "children": "⬇ Sub-projects",
    "depends_on": "➡ Depends on",
    "needed_by": "⬅ Needed by",
}
HIERARCHY = ("parents", "children")
DEPENDENCIES = ("depends_on", "needed_by")
LOCK = "🔒"
NOT_PERMITTED = f"{LOCK} Not permitted"
LOOP = "↻"
# What the project the user picks becomes, for each direction of a new link
LINK_ROLES = {
    "parents": "its parent",
    "children": "its sub-project",
    "depends_on": "one it depends on",
    "needed_by": "one that depends on it",
}
HIDDEN_NOTE = ("[dim]Egeria leaves out any project you are not permitted to see, and anything linked "
               "beyond it[/dim]")


def link_sentence(direction: str, project_name: str, other_name: str, now: bool = True) -> str:
    """What a link says, e.g. "Trial Analytics is part of Clinical Programme", or with now=False what removing it
    leaves, e.g. "Trial Analytics is no longer part of Clinical Programme"."""
    child, parent = (project_name, other_name) if direction in ("parents", "depends_on") else (other_name,
                                                                                              project_name)
    if direction in HIERARCHY:
        return f"{child} is {'now' if now else 'no longer'} part of {parent}"
    return f"{child} {'now depends' if now else 'no longer depends'} on {parent}"

def project_label(row: dict) -> Text:
    """A linked project's tree label: its name, then its kind (unless a plain Project), status and health."""
    facts = [fact for fact in (row.get("kind") if row.get("kind") != "Project" else "", row.get("status"),
                               row.get("health")) if fact]
    name = row.get("name") or row.get("guid") or "(no name)"
    return Text.assemble(name, (f"  {' · '.join(facts)}", "dim")) if facts else Text(name)


def project_text(row: dict, direction: str | None) -> Content:
    """The details panel text for a project in the tree."""
    lines = [styled("[b]$name[/b]", name=row.get("name") or "(no name)")]
    if direction:
        lines.append(styled("[dim]$branch[/dim]", branch=BRANCHES[direction]))
    for label, key in (("Kind", "kind"), ("Status", "status"), ("Health", "health"),
                       ("Link label", "label"), ("Link description", "description")):
        if row.get(key):
            lines.append(Content(f"{label}: {row[key]}"))
    if row.get("not_permitted"):
        lines.append(Content(f"\n{NOT_PERMITTED}: Egeria won't let you see this project or anything linked beyond it."))
        if row.get("reason"):
            lines.append(styled("[dim]$reason[/dim]", reason=row["reason"]))
    lines.append(styled("\n[dim]GUID: $guid[/dim]", guid=row.get("guid", "")))
    return Content("\n").join(lines)


# The heading of the projects found; count is heading_count's words
FIND_HEADING = ("[b]Find the project[/b]{count}  [dim]enter part of its name ('*' for all) and press return; highlight it and press "
                "ctrl+s[/dim]")


class AddProjectLinkScreen(ModalScreen):
    """Find a project and choose how to link the current project to it, with the link's optional label and
    description.

    Projects are found by the app's search_projects; the current project is left out of the results. linked holds
    the GUIDs already linked in each direction, so a link that already exists is refused; parent_names are the
    projects the current one is already part of, so the form can say a new parent replaces them.
    Dismisses with {"direction", "guid", "name", "label", "description"}, or None if cancelled.
    """

    BINDINGS = [
        ("escape", "cancel", "Back"),
        ("ctrl+s", "submit", "Add Link"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, project_guid: str, project_name: str, linked: dict[str, set[str]], parent_names: list[str],
                 direction: str = "depends_on", *args, **kwargs):
        """Store the current project, its existing links and parents, and the direction to offer first."""
        super().__init__(*args, **kwargs, id="add_project_link_screen")
        self.project_guid = project_guid
        self.project_name = project_name
        self.linked = {d: set(g) for d, g in linked.items()}
        self.parent_names = list(parent_names)
        self.direction = direction if direction in BRANCHES else "depends_on"

    def compose(self) -> ComposeResult:
        """Build the link type, the search, the projects found, the label and description, and the buttons."""
        yield Header(show_clock=True)
        yield Static(f"Add Link - {self.project_name}", classes="span-3", id="add_project_link_title", markup=False)
        yield ScrollableContainer(
            _field(f"How {self.project_name} links to the project", Select(
                [(f"{BRANCHES[d]} (the project you choose is {LINK_ROLES[d]})", d) for d in BRANCHES],
                value=self.direction, allow_blank=False, id="link_direction")),
            Static("", id="link_direction_note"),
            Static(FIND_HEADING.format(count=""), id="link_projects_heading"),
            Input(placeholder="Search term or *", id="link_search_input"),
            DataTable(id="link_projects_table", zebra_stripes=True, cursor_type="row"),
            Horizontal(
                _field("Link label (optional)", Input(id="link_label_input")),
                _field("Link description (optional)", Input(id="link_description_input")),
            ),
            Horizontal(
                Button("Add Link", id="submit_add_link_btn", variant="primary"),
                Button("Cancel", id="cancel_add_link_btn", variant="warning"),
            ),
            id="add_project_link_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading, add the table's columns, explain the chosen link type and focus the search."""
        set_screen_heading(self, f"Projects - {self.project_name} - Add Link")
        self.query_one("#link_projects_table", DataTable).add_columns("Name", "Description", "GUID")
        self._show_direction_note()
        self.query_one("#link_search_input", Input).focus()

    def _show_direction_note(self) -> None:
        """Say that a new parent replaces the current one, when the link type is Part of and there is one."""
        note = ""
        if self.query_one("#link_direction", Select).value == "parents" and self.parent_names:
            note = styled("[b]$name is already part of $parents.[/b] A project has only one parent, so this replaces it.",
                          name=self.project_name, parents=", ".join(self.parent_names))
        self.query_one("#link_direction_note", Static).update(note)

    @on(Select.Changed, "#link_direction")
    def handle_direction_changed(self, event: Select.Changed) -> None:
        """Update the note when the link type changes."""
        self._show_direction_note()

    def _search(self, search_string: str) -> None:
        """Fill the table with the projects matching search_string, apart from the current one."""
        found = self.app.search_projects(search_string)
        if found is None:
            return
        table = self.query_one("#link_projects_table", DataTable)
        table.clear()
        for name, description, _, guid in found:
            if guid != self.project_guid:
                table.add_row(name, description, guid, key=guid)
        self.query_one("#link_projects_heading", Static).update(FIND_HEADING.format(count=heading_count(found, table.row_count)))
        if table.row_count == 0:
            if is_complete(found):
                self.notify(f"No other project matches {search_string}", timeout=5, severity="warning")
            else:
                self.notify(none_words("projects", complete=False, matching=search_string), timeout=10,
                            severity="warning")
        else:
            if early_stop_note(found):
                self.notify(found.note, timeout=10, severity="warning")
            table.focus()

    @on(Input.Submitted, "#link_search_input")
    def handle_search_submitted(self, event: Input.Submitted) -> None:
        """Run the search when return is pressed in the search input."""
        self._search(event.value.strip() or "*")

    @on(DataTable.RowSelected, "#link_projects_table")
    def handle_project_selected(self, event: DataTable.RowSelected) -> None:
        """Move on to the link label when a project's row is selected."""
        self.query_one("#link_label_input", Input).focus()

    def action_submit(self) -> None:
        """Dismiss with the highlighted project and the link's details, unless there is no project or the link
        already exists."""
        table = self.query_one("#link_projects_table", DataTable)
        if table.row_count == 0:
            self.notify("Please find the project first", timeout=5, severity="warning")
            return
        name, _, guid = table.get_row_at(table.cursor_row)
        direction = self.query_one("#link_direction", Select).value
        if guid in self.linked.get(direction, set()):
            self.notify(f"{name} is already listed under {BRANCHES[direction]}", timeout=5, severity="warning")
            return
        self.dismiss({"direction": direction, "guid": guid, "name": name,
                      "label": self.query_one("#link_label_input", Input).value.strip(),
                      "description": self.query_one("#link_description_input", Input).value.strip()})

    def action_cancel(self) -> None:
        """Dismiss with None (Escape or the Cancel button)."""
        self.dismiss(None)

    @on(Button.Pressed, "#submit_add_link_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """Add the link when the Add Link button is pressed."""
        self.action_submit()

    @on(Button.Pressed, "#cancel_add_link_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """Cancel when the Cancel button is pressed."""
        self.action_cancel()


class LinksTree(Tree):
    """The linked-projects tree: Tree's own enter and space, but shown in the footer with what they do here."""

    BINDINGS = [
        Binding("enter", "select_cursor", "Open Project"),
        Binding("space", "toggle_node", "Expand / Collapse"),
    ]


class ProjectLinksScreen(ModalScreen):
    """A project's linked projects as a tree, with the hierarchy and dependencies each optional.

    The Egeria work is done by the app's ProjectsMixin.get_project_links; this screen only drives it, reading
    one project's links in one direction at a time as the user expands the tree.

    The project's leaders (can_edit) can add a link (app.add_project_link) and remove one of the project's own
    links (app.remove_project_link); links further along a chain belong to other projects. changed is True once
    a link has been added or removed.

    Dismisses with {"guid", "name"} to make a linked project the current one, 200 to go back to the project,
    or 210 to go on to the main screen.
    """

    BINDINGS = [
        ("escape", "back", "Back"),
        ("q", "quit", "Main Menu"),
        ("enter", "open_project", "Open Project"),
        ("space", "toggle_node", "Expand / Collapse"),
        ("ctrl+g", "toggle_hierarchy", "Hierarchy On / Off"),
        ("ctrl+k", "toggle_dependencies", "Dependencies On / Off"),
        ("ctrl+n", "add_link", "Add Link"),
        ("ctrl+d", "remove_link", "Remove Link"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, project_guid: str, project_name: str, can_edit: bool = False, *args, **kwargs):
        """Store the project whose links to show, and whether the user leads it (and so may change them)."""
        super().__init__(id="project_links_screen", *args, **kwargs)
        self.project_guid = project_guid
        self.project_name = project_name
        self.can_edit = can_edit
        self.changed = False
        # What get_project_links returned, by (project GUID, direction); a refused read is stored per direction
        self._links: dict[tuple[str, str], dict] = {}
        # The current project as a row, for the tree's root
        self.root_row: dict = {"guid": project_guid, "name": project_name}

    def compose(self) -> ComposeResult:
        """Build the switches and tree, and the panel showing the highlighted project."""
        yield Header(show_clock=True)
        yield Static(f"{self.project_name} - Linked Projects", classes="span-3", id="project_links_title", markup=False)
        yield ScrollableContainer(
            Static("[b]Linked Projects[/b]  [dim]space expands a project to follow the chain; enter makes the "
                   "highlighted project the current one[/dim]"),
            Horizontal(
                Static("Hierarchy", classes="progress_switch_label"),
                Switch(value=True, id="links_hierarchy_switch"),
                Static("Dependencies", classes="progress_switch_label"),
                Switch(value=True, id="links_dependencies_switch"),
                classes="progress_switch_row", id="project_links_switches",
            ),
            LinksTree(self.project_name, id="project_links_tree"),
            Static(HIDDEN_NOTE, id="project_links_note"),
            id="project_links_container",
        )
        yield ScrollableContainer(
            Static("[b]Highlighted Project[/b]"),
            Static("", id="project_link_text"),
            Button("Open Project", id="open_linked_project_btn", variant="primary"),
            Horizontal(
                Button("Add Link", id="add_link_btn", variant="primary"),
                Button("Remove Link", id="remove_link_btn", variant="error"),
                id="project_link_buttons",
            ),
            Static("", id="project_link_edit_text"),
            id="project_link_detail_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading, read the project's links in every direction and build the tree."""
        set_screen_heading(self, f"Project - {self.project_name} - Linked Projects")
        tree = self.query_one("#project_links_tree", Tree)
        tree.auto_expand = False
        tree.show_root = True
        self.query_one("#project_link_buttons", Horizontal).display = self.can_edit
        self.query_one("#project_link_edit_text", Static).update(
            "" if self.can_edit else "[dim]Only the project's leaders can add or remove its links[/dim]")
        self._read(self.project_guid, tuple(BRANCHES))
        self._build()
        tree.focus()

    # --- reading -------------------------------------------------------------

    def _read(self, guid: str, directions: tuple[str, ...]) -> None:
        """Read the project's links in the directions not already read, keeping what came back.

        Leaves nothing stored if the read failed, so a later expand tries again.
        """
        wanted = tuple(d for d in directions if (guid, d) not in self._links)
        if not wanted:
            return
        result = self.app.get_project_links(guid, wanted)
        if result is None:
            return
        for direction in wanted:
            if result.get("permitted"):
                self._links[(guid, direction)] = {"rows": result["links"].get(direction, [])}
            else:
                self._links[(guid, direction)] = {"not_permitted": True, "reason": result.get("reason", "")}
        if guid == self.project_guid and result.get("permitted"):
            self.root_row = {key: result.get(key, "") for key in ("name", "status", "health", "kind")}
            self.root_row["guid"] = guid

    def _shown_directions(self) -> tuple[str, ...]:
        """The directions the switches turn on, in BRANCHES order."""
        shown = []
        if self.query_one("#links_hierarchy_switch", Switch).value:
            shown += HIERARCHY
        if self.query_one("#links_dependencies_switch", Switch).value:
            shown += DEPENDENCIES
        return tuple(shown)

    # --- building the tree ---------------------------------------------------

    def _build(self) -> None:
        """Rebuild the tree from what has been read: the current project, then a branch per direction shown."""
        tree = self.query_one("#project_links_tree", Tree)
        tree.clear()
        root_refused = next((v for (g, _), v in self._links.items() if g == self.project_guid
                             and v.get("not_permitted")), None)
        if root_refused:
            self.root_row.update(not_permitted=True, reason=root_refused.get("reason", ""))
        tree.root.set_label(Text.assemble(project_label(self.root_row), f"  {NOT_PERMITTED}" if root_refused else ""))
        tree.root.data = {"row": self.root_row, "direction": None, "path": (self.project_guid,)}
        tree.root.expand()
        directions = self._shown_directions()
        if root_refused or not directions:
            tree.root.allow_expand = False
            self._show_highlighted(tree.root)
            if not directions:
                self.query_one("#project_link_text", Static).update(
                    "Turn on Hierarchy or Dependencies to see the linked projects")
            return
        for direction in directions:
            stored = self._links.get((self.project_guid, direction))
            branch = tree.root.add(BRANCHES[direction], data={"branch": direction}, expand=True)
            if stored is None:
                branch.set_label(Text.assemble(BRANCHES[direction], ("  could not be read", "dim")))
                branch.allow_expand = False
                continue
            self._add_rows(branch, stored.get("rows", []), direction, (self.project_guid,))
        tree.move_cursor(tree.root)
        self._show_highlighted(tree.root)

    def _add_rows(self, parent: TreeNode, rows: list[dict], direction: str, path: tuple[str, ...]) -> None:
        """Add the linked projects under parent; one already on the path from the current project is a loop."""
        if not rows:
            parent.allow_expand = False
            if parent.data and "branch" in parent.data:
                parent.set_label(Text.assemble(BRANCHES[direction], ("  none", "dim")))
            return
        for row in rows:
            if row["guid"] in path:
                parent.add_leaf(Text.assemble(f"{LOOP} ", project_label(row), ("  (already in this chain)", "dim")),
                                data={"row": row, "direction": direction, "path": path, "loop": True})
            else:
                parent.add(project_label(row), data={"row": row, "direction": direction,
                                                     "path": path + (row["guid"],)})

    # --- expanding -----------------------------------------------------------

    @on(Tree.NodeExpanded, "#project_links_tree")
    def handle_expand(self, event: Tree.NodeExpanded) -> None:
        """Read a linked project's own links in the same direction the first time it is expanded."""
        node = event.node
        data = node.data or {}
        if "row" not in data or node is node.tree.root or data.get("loop") or node.children or data.get("read"):
            return
        row, direction = data["row"], data["direction"]
        self._read(row["guid"], (direction,))
        stored = self._links.get((row["guid"], direction))
        if stored is None:
            node.collapse()                                  # couldn't be read; the handler has said why
            return
        data["read"] = True
        if stored.get("not_permitted"):
            row.update(not_permitted=True, reason=stored.get("reason", ""))
            node.set_label(f"{project_label(row)}  {NOT_PERMITTED}")
            node.allow_expand = False
            self._show_highlighted(node)
            return
        self._add_rows(node, stored["rows"], direction, data["path"])
        if not stored["rows"]:
            node.set_label(Text.assemble(project_label(row), ("  nothing further", "dim")))

    # --- highlighting and opening -----------------------------------------------

    @on(Tree.NodeHighlighted, "#project_links_tree")
    def handle_highlight(self, event: Tree.NodeHighlighted) -> None:
        """Show the highlighted project's details."""
        self._show_highlighted(event.node)

    def _show_highlighted(self, node: TreeNode) -> None:
        """Fill the details panel for the node, and enable Open Project for a project other than this one."""
        data = node.data or {}
        if "row" not in data and "branch" not in data:
            return                                           # a root from before the tree was rebuilt
        button = self.query_one("#open_linked_project_btn", Button)
        if "row" not in data:
            direction = data.get("branch")
            self.query_one("#project_link_text", Static).update(
                f"[b]{BRANCHES.get(direction, '')}[/b]\n[dim]space expands or collapses this branch[/dim]")
            button.disabled = True
            return
        text = project_text(data["row"], data.get("direction"))
        if node is node.tree.root:
            text += styled("\n\n[dim]This is the current project[/dim]")
        elif data.get("loop"):
            text += styled("\n\n[dim]Already in this chain, nearer the current project; it isn't expanded again[/dim]")
        self.query_one("#project_link_text", Static).update(text)
        button.disabled = node is node.tree.root

    @on(Tree.NodeSelected, "#project_links_tree")
    def handle_select(self, event: Tree.NodeSelected) -> None:
        """Enter or a click on a project opens it; on a branch, it expands or collapses the branch."""
        self._open(event.node)

    def _open(self, node: TreeNode | None) -> None:
        """Dismiss with the node's project to make it the current one; toggle a branch instead."""
        if node is None:
            return
        data = node.data or {}
        if "row" not in data:
            node.toggle()
            return
        if node is node.tree.root:
            self.notify("This is already the current project", timeout=4)
            return
        row = data["row"]
        self.dismiss({"guid": row["guid"], "name": row.get("name") or ""})

    def action_open_project(self) -> None:
        """Make the highlighted project the current one (enter when the tree isn't focused)."""
        self._open(self.query_one("#project_links_tree", Tree).cursor_node)

    @on(Button.Pressed, "#open_linked_project_btn")
    def handle_open_button(self, event: Button.Pressed) -> None:
        """Make the highlighted project the current one."""
        self.action_open_project()

    def action_toggle_node(self) -> None:
        """Expand or collapse the highlighted node (space when the tree isn't focused)."""
        node = self.query_one("#project_links_tree", Tree).cursor_node
        if node is not None and node.allow_expand:
            node.toggle()

    # --- adding and removing links ----------------------------------------------

    def _own_links(self, direction: str) -> list[dict]:
        """The current project's links in a direction, as read (empty if not read or refused)."""
        return list((self._links.get((self.project_guid, direction)) or {}).get("rows", []))

    def _reload(self) -> None:
        """Forget what was read and rebuild the tree from a fresh read of the current project's links."""
        self._links.clear()
        self._read(self.project_guid, tuple(BRANCHES))
        self._build()

    def action_add_link(self) -> None:
        """Find a project and link the current one to it (ctrl+n or Add Link). Leaders only.

        Offers first the direction of the highlighted branch or project. A new parent replaces the current one,
        and a new sub-project that is part of another project moves from it, so either is confirmed first.
        """
        if not self.can_edit:
            self.notify("Only the project's leaders can add or remove its links", timeout=5, severity="warning")
            return
        self._read(self.project_guid, tuple(BRANCHES))
        node = self.query_one("#project_links_tree", Tree).cursor_node
        data = (node.data if node else None) or {}
        direction = data.get("branch") or data.get("direction") or "depends_on"
        linked = {d: {row["guid"] for row in self._own_links(d)} for d in BRANCHES}
        parent_names = [row["name"] for row in self._own_links("parents")]

        def on_chosen(result) -> None:
            """Confirm a link that moves a project, then make it."""
            if not result:
                return
            if result["direction"] == "parents" and parent_names:
                self._confirm(f"{self.project_name} is part of {', '.join(parent_names)}",
                              f"A project has only one parent, so linking it under {result['name']} "
                              f"replaces {', '.join(parent_names)}.", "Move It", lambda: self._add(result))
                return
            if result["direction"] == "children":
                others = self.app.get_project_links(result["guid"], ("parents",))
                if others is None:
                    return                                   # couldn't check; the handler has said why
                current = [r["name"] for r in (others.get("links") or {}).get("parents", [])
                           if r["guid"] != self.project_guid]
                if current:
                    self._confirm(f"{result['name']} is part of {', '.join(current)}",
                                  f"A project has only one parent, so making it a sub-project of "
                                  f"{self.project_name} moves it from {', '.join(current)}.", "Move It",
                                  lambda: self._add(result))
                    return
            self._add(result)

        self.app.push_screen(AddProjectLinkScreen(self.project_guid, self.project_name, linked, parent_names,
                                                  direction), callback=on_chosen)

    def _confirm(self, question: str, explanation: str, button: str, go_ahead) -> None:
        """Ask before a change, calling go_ahead if the user agrees."""
        self.app.push_screen(ConfirmRoleActionScreen("Change Project Links", question, explanation, button),
                             callback=lambda agreed: go_ahead() if agreed else None)

    def _add(self, result: dict) -> None:
        """Make the chosen link and rebuild the tree."""
        if self.app.add_project_link(self.project_guid, self.project_name, result["direction"], result["guid"],
                                     result["name"], result.get("label", ""), result.get("description", "")):
            self.changed = True
            self._reload()

    def action_remove_link(self) -> None:
        """Remove the highlighted project's link to the current project, once confirmed (ctrl+d or Remove Link).

        Leaders only, and only the current project's own links - those listed straight under a branch. Both
        projects stay.
        """
        if not self.can_edit:
            self.notify("Only the project's leaders can add or remove its links", timeout=5, severity="warning")
            return
        node = self.query_one("#project_links_tree", Tree).cursor_node
        data = (node.data if node else None) or {}
        parent_data = (node.parent.data if node is not None and node.parent is not None else None) or {}
        if "row" not in data or "branch" not in parent_data:
            self.notify(f"Highlight one of {self.project_name}'s own links (listed straight under a branch) to "
                        f"remove it; to change a link further along, open that project", timeout=8,
                        severity="warning")
            return
        row, direction = data["row"], data["direction"]
        self._confirm(f"Remove the link to {row['name']}?",
                      f"{link_sentence(direction, self.project_name, row['name'], now=False)}. Only the link "
                      f"is removed: both projects stay.", "Remove Link", lambda: self._remove(direction, row))

    def _remove(self, direction: str, row: dict) -> None:
        """Remove the link and rebuild the tree."""
        if self.app.remove_project_link(self.project_guid, self.project_name, direction, row["guid"],
                                        row.get("name") or ""):
            self.changed = True
            self._reload()

    @on(Button.Pressed, "#add_link_btn")
    def handle_add_link_button(self, event: Button.Pressed) -> None:
        """Add a link when the Add Link button is pressed."""
        self.action_add_link()

    @on(Button.Pressed, "#remove_link_btn")
    def handle_remove_link_button(self, event: Button.Pressed) -> None:
        """Remove the highlighted link when the Remove Link button is pressed."""
        self.action_remove_link()

    # --- the switches ----------------------------------------------------------

    @on(Switch.Changed, "#links_hierarchy_switch")
    @on(Switch.Changed, "#links_dependencies_switch")
    def handle_switch(self, event: Switch.Changed) -> None:
        """Rebuild the tree with the hierarchy and dependencies the switches turn on."""
        self._read(self.project_guid, self._shown_directions())
        self._build()

    def action_toggle_hierarchy(self) -> None:
        """Turn the hierarchy branches on or off (ctrl+g)."""
        switch = self.query_one("#links_hierarchy_switch", Switch)
        switch.value = not switch.value

    def action_toggle_dependencies(self) -> None:
        """Turn the dependency branches on or off (ctrl+k)."""
        switch = self.query_one("#links_dependencies_switch", Switch)
        switch.value = not switch.value

    # --- leaving ------------------------------------------------------------------

    def action_back(self) -> None:
        """Escape goes back to the project, dismissing with 200."""
        self.dismiss(200)

    def action_quit(self) -> None:
        """q goes straight back to the main screen, dismissing the project screens too."""
        self.dismiss(210)
