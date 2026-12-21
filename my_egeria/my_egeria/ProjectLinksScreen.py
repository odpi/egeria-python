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

   Author: Peter Coldicott
"""

from textual import on
from textual.binding import Binding
from textual.app import ComposeResult
from textual.containers import Horizontal, ScrollableContainer
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Static, Switch, Tree
from textual.widgets.tree import TreeNode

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
HIDDEN_NOTE = ("[dim]Egeria leaves out any project you are not permitted to see, and anything linked "
               "beyond it[/dim]")


def project_label(row: dict) -> str:
    """A linked project's tree label: its name, then its kind (unless a plain Project), status and health."""
    facts = [fact for fact in (row.get("kind") if row.get("kind") != "Project" else "", row.get("status"),
                               row.get("health")) if fact]
    name = row.get("name") or row.get("guid") or "(no name)"
    return f"{name}  [dim]{' · '.join(facts)}[/dim]" if facts else name


def project_text(row: dict, direction: str | None) -> str:
    """The details panel text for a project in the tree."""
    lines = [f"[b]{row.get('name') or '(no name)'}[/b]"]
    if direction:
        lines.append(f"[dim]{BRANCHES[direction]}[/dim]")
    for label, key in (("Kind", "kind"), ("Status", "status"), ("Health", "health"),
                       ("Dependency", "summary")):
        if row.get(key):
            lines.append(f"{label}: {row[key]}")
    if row.get("not_permitted"):
        lines.append(f"\n{NOT_PERMITTED}: Egeria won't let you see this project or anything linked beyond it.")
        if row.get("reason"):
            lines.append(f"[dim]{row['reason']}[/dim]")
    lines.append(f"\n[dim]GUID: {row.get('guid', '')}[/dim]")
    return "\n".join(lines)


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
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, project_guid: str, project_name: str, *args, **kwargs):
        """Store the project whose links to show."""
        super().__init__(id="project_links_screen", *args, **kwargs)
        self.project_guid = project_guid
        self.project_name = project_name
        # What get_project_links returned, by (project GUID, direction); a refused read is stored per direction
        self._links: dict[tuple[str, str], dict] = {}
        # The current project as a row, for the tree's root
        self.root_row: dict = {"guid": project_guid, "name": project_name}

    def compose(self) -> ComposeResult:
        """Build the switches and tree, and the panel showing the highlighted project."""
        yield Header(show_clock=True)
        yield Static(f"{self.project_name} - Linked Projects", classes="span-3", id="project_links_title")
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
            id="project_link_detail_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading, read the project's links in every direction and build the tree."""
        set_screen_heading(self, f"Project - {self.project_name} - Linked Projects")
        tree = self.query_one("#project_links_tree", Tree)
        tree.auto_expand = False
        tree.show_root = True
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
        tree.root.set_label(project_label(self.root_row) + (f"  {NOT_PERMITTED}" if root_refused else ""))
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
                branch.set_label(f"{BRANCHES[direction]}  [dim]could not be read[/dim]")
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
                parent.set_label(f"{BRANCHES[direction]}  [dim]none[/dim]")
            return
        for row in rows:
            if row["guid"] in path:
                parent.add_leaf(f"{LOOP} {project_label(row)}  [dim](already in this chain)[/dim]",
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
            node.set_label(f"{project_label(row)}  [dim]nothing further[/dim]")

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
            text += "\n\n[dim]This is the current project[/dim]"
        elif data.get("loop"):
            text += "\n\n[dim]Already in this chain, nearer the current project; it isn't expanded again[/dim]"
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
