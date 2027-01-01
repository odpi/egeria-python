"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides the Team Hierarchy screen for My Profile: where a team sits
   among the teams it is part of and its sub-teams, shown as a tree from the top
   team down.

   The teams above the current one are opened up to show it, with the other
   sub-teams at each level. Any other team is read when it is expanded. Selecting a
   team makes it the current one: the screen dismisses with it, and the Team screen
   opens it on top of itself, so escape steps back through the teams visited.

   The team's leaders can choose the team it is part of, add a sub-team, and remove
   either link. A team is part of only one other, so the screen asks before moving it.
   A team above itself is refused (TeamsMixin.check_sub_team).

   Author: Peter Coldicott
"""
from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, ScrollableContainer
from textual.content import Content
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Input, Static
from textual.widgets.tree import TreeNode

from paging_support import early_stop_note, heading_count, is_complete, none_words
from plain_text import DataTable, Tree, styled
from profile_utils import set_screen_heading
from ProjectRolesScreen import ConfirmRoleActionScreen

LOOP = "↻"


def team_label(team: dict, current: bool = False) -> Text:
    """A team's tree label: its name and its type, marked if it is the current team."""
    name = team["name"] or team["guid"]
    return Text.assemble((name, "bold" if current else ""), "  ◀ this team" if current else "",
                         (f"  {team['type']}" if team["type"] else "", "dim"))


class FindTeamScreen(ModalScreen):
    """Find a team, to be the current one's parent or sub-team.

    Teams are found by the app's search_teams; those in exclude are left out. Dismisses with {"guid", "name"}, or
    None if cancelled.
    """

    BINDINGS = [
        ("escape", "cancel", "Back"),
        ("ctrl+s", "submit", "Choose"),
    ]

    CSS_PATH = "my_profile.tcss"
    # count is heading_count's words
    HEADING = ("[b]Find the team[/b]{count}  [dim]enter part of its name ('*' for all) and press return; highlight it "
               "and press ctrl+s or Enter[/dim]")

    def __init__(self, team_name: str, action: str, exclude: set[str], *args, **kwargs):
        """Store the current team's name, the action's name (the title and button text), and the GUIDs to leave
        out."""
        super().__init__(*args, id="find_team_screen", **kwargs)
        self.team_name = team_name
        self.action = action
        self.exclude = exclude

    def compose(self) -> ComposeResult:
        """Build the search, the teams found and the buttons."""
        yield Header(show_clock=True)
        yield Static(f"{self.action} - {self.team_name}", classes="span-3", id="find_team_title", markup=False)
        yield ScrollableContainer(
            Static(self.HEADING.format(count=""), id="find_team_heading"),
            Input(placeholder="Search term or *", id="find_team_input"),
            DataTable(id="find_team_table", zebra_stripes=True, cursor_type="row"),
            Horizontal(
                Button(self.action, id="submit_find_team_btn", variant="primary"),
                Button("Cancel", id="cancel_find_team_btn", variant="warning"),
            ),
            id="find_team_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading, add the table's columns and focus the search input."""
        set_screen_heading(self, f"Teams - {self.team_name} - {self.action}")
        self.query_one("#find_team_table", DataTable).add_columns("Name", "Type", "Description", "Qualified Name", "GUID")
        self.query_one("#find_team_input", Input).focus()

    @on(Input.Submitted, "#find_team_input")
    def handle_search_submitted(self, event: Input.Submitted) -> None:
        """List the teams matching the search when return is pressed in it."""
        search = event.value.strip() or "*"
        found = self.app.search_teams(search)
        if found is None:
            return
        table = self.query_one("#find_team_table", DataTable)
        table.clear()
        for row in found:
            if row[4] not in self.exclude:
                table.add_row(*row, key=row[4])
        self.query_one("#find_team_heading", Static).update(self.HEADING.format(count=heading_count(found, table.row_count)))
        if table.row_count:
            if early_stop_note(found):
                self.notify(found.note, timeout=10, severity="warning")
            table.focus()
        else:
            self.notify(none_words("other teams", complete=is_complete(found), matching=search), timeout=10,
                        severity="warning")

    @on(DataTable.RowSelected, "#find_team_table")
    def handle_team_selected(self, event: DataTable.RowSelected) -> None:
        """Choose a team when its row is selected."""
        self.action_submit()

    def action_submit(self) -> None:
        """Dismiss with the highlighted team, or warn if none is listed (Ctrl+S or the action's button)."""
        table = self.query_one("#find_team_table", DataTable)
        if table.row_count == 0:
            self.notify("Please find the team first", timeout=5, severity="warning")
            return
        row = table.get_row_at(table.cursor_row)
        self.dismiss({"guid": row[4], "name": row[0]})

    def action_cancel(self) -> None:
        """Dismiss with None (Escape or the Cancel button)."""
        self.dismiss(None)

    @on(Button.Pressed, "#submit_find_team_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """Choose the highlighted team when the action's button is pressed."""
        self.action_submit()

    @on(Button.Pressed, "#cancel_find_team_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """Cancel when the Cancel button is pressed."""
        self.action_cancel()


class TeamTree(Tree):
    """The hierarchy tree: Tree's own enter and space, but shown in the footer with what they do here."""

    BINDINGS = [
        Binding("enter", "select_cursor", "Open Team"),
        Binding("space", "toggle_node", "Expand / Collapse"),
    ]


class TeamHierarchyScreen(ModalScreen):
    """A team among the teams above it and its sub-teams, as a tree.

    The Egeria work is done by the app's TeamsMixin (get_team_chain, get_team_links, check_sub_team, link_sub_team,
    unlink_sub_team); this screen only drives it. The team's leaders (can_edit) can change its own links; links
    between other teams are changed from those teams.

    Dismisses with {"guid", "name"} to open another team, 200 to go back to the team, or 210 to go on to the main
    screen. changed is True once a link has been added or removed.
    """

    BINDINGS = [
        ("escape", "back", "Back"),
        ("q", "quit", "Main Menu"),
        ("ctrl+t", "set_parent", "Set Parent"),
        ("ctrl+n", "add_sub_team", "Add Sub-team"),
        ("ctrl+d", "remove_link", "Remove Link"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, team_guid: str, team_name: str, can_edit: bool = False, *args, **kwargs):
        """Store the team, and whether the user leads it (and so may change its links)."""
        super().__init__(*args, id="team_hierarchy_screen", **kwargs)
        self.team_guid = team_guid
        self.team_name = team_name
        self.can_edit = can_edit
        self.changed = False
        # The team and those above it, nearest first, as get_team_chain returned them; [] if it couldn't be read
        self.chain: list[dict] = []

    def compose(self) -> ComposeResult:
        """Build the tree, and the panel showing the highlighted team."""
        yield Header(show_clock=True)
        yield Static(f"{self.team_name} - Hierarchy", classes="span-3", id="team_hierarchy_title", markup=False)
        yield ScrollableContainer(
            Static("[b]Team Hierarchy[/b]  [dim]each team's sub-teams are below it; space expands a team, Enter "
                   "opens it[/dim]"),
            TeamTree("", id="team_hierarchy_tree"),
            id="team_hierarchy_container",
        )
        yield ScrollableContainer(
            Static("[b]Highlighted Team[/b]"),
            Static("", id="team_hierarchy_text"),
            Button("Open Team", id="open_hierarchy_team_btn", variant="primary"),
            Horizontal(
                Button("Set Parent", id="set_parent_btn", variant="primary"),
                Button("Add Sub-team", id="add_sub_team_btn", variant="primary"),
                Button("Remove Link", id="remove_team_link_btn", variant="error"),
                id="team_hierarchy_buttons",
            ),
            Static("", id="team_hierarchy_edit_text"),
            id="team_hierarchy_detail_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading, show what the user may do and build the tree."""
        set_screen_heading(self, f"Team - {self.team_name} - Hierarchy")
        self.query_one("#team_hierarchy_buttons", Horizontal).display = self.can_edit
        self.query_one("#team_hierarchy_edit_text", Static).update(
            "" if self.can_edit else "[dim]Only the team's leaders can change its place in the hierarchy[/dim]")
        tree = self.query_one("#team_hierarchy_tree", Tree)
        tree.auto_expand = False
        self._load()
        tree.focus()

    # --- the tree ---------------------------------------------------------------

    def _load(self) -> None:
        """Read the team and those above it, and build the tree from the top team down to the team's sub-teams."""
        chain = self.app.get_team_chain(self.team_guid)
        self.chain = chain[0] if chain else []
        tree = self.query_one("#team_hierarchy_tree", Tree)
        tree.clear()
        if not self.chain:
            tree.root.set_label("The team could not be read")
            tree.root.allow_expand = False
            return
        node, path = tree.root, ()
        for place, team in enumerate(reversed(self.chain)):
            if place:
                # A team can be missing from its parent's sub-teams if the hierarchy changed between the two reads
                node = (next((child for child in node.children if child.data["team"]["guid"] == team["guid"]), None)
                        or self._add_team(node, team, path))
            path += (team["guid"],)
            node.data = {"team": team, "path": path, "read": True}
            node.set_label(team_label(team, team["guid"] == self.team_guid))
            self._add_sub_teams(node, team, path)
            node.expand()
        # The new nodes have no line numbers until the tree is drawn again
        self.call_after_refresh(tree.move_cursor, node)
        self._show_highlighted(node)

    def _add_team(self, parent: TreeNode, team: dict, path: tuple[str, ...]) -> TreeNode:
        """Add a team under parent, not yet expanded. One already on the path from the top team is a loop."""
        if team["guid"] in path:
            return parent.add_leaf(Text.assemble(f"{LOOP} ", team_label(team), ("  (already above)", "dim")),
                                   data={"team": team, "path": path, "read": True})
        return parent.add(team_label(team), data={"team": team, "path": path + (team["guid"],), "read": False})

    def _add_sub_teams(self, node: TreeNode, links: dict, path: tuple[str, ...]) -> None:
        """Add a team's sub-teams below it."""
        for team in links["subs"]:
            self._add_team(node, team, path)
        node.allow_expand = bool(links["subs"])

    @on(Tree.NodeExpanded, "#team_hierarchy_tree")
    def handle_expand(self, event: Tree.NodeExpanded) -> None:
        """Read a team's sub-teams the first time it is expanded."""
        node, data = event.node, event.node.data or {}
        if data.get("read", True):
            return
        links = self.app.get_team_links(data["team"]["guid"])
        if links is None:
            node.collapse()                                  # couldn't be read; the app has said why
            return
        data["read"] = True
        self._add_sub_teams(node, links, data["path"])
        if not links["subs"]:
            node.set_label(Text.assemble(team_label(data["team"]), ("  - no sub-teams", "dim")))

    @on(Tree.NodeHighlighted, "#team_hierarchy_tree")
    def handle_highlight(self, event: Tree.NodeHighlighted) -> None:
        """Show the highlighted team's details."""
        self._show_highlighted(event.node)

    def _show_highlighted(self, node: TreeNode) -> None:
        """Fill the details panel for the node's team."""
        if not node.data:
            return
        team = node.data["team"]
        lines = [styled("[b]$name[/b]", name=team["name"])]
        lines += [Content(f"{label}: {value}") for label, value in (("Type", team["type"]),
                                                                   ("Description", team["description"])) if value]
        self.query_one("#team_hierarchy_text", Static).update(Content("\n").join(lines))
        self.query_one("#open_hierarchy_team_btn", Button).disabled = team["guid"] == self.team_guid

    # --- opening a team -----------------------------------------------------------

    @on(Tree.NodeSelected, "#team_hierarchy_tree")
    def handle_select(self, event: Tree.NodeSelected) -> None:
        """Open a team when it is selected."""
        self._open(event.node)

    @on(Button.Pressed, "#open_hierarchy_team_btn")
    def handle_open_button(self, event: Button.Pressed) -> None:
        """Open the highlighted team when the Open Team button is pressed."""
        self._open(self.query_one("#team_hierarchy_tree", Tree).cursor_node)

    def _open(self, node: TreeNode | None) -> None:
        """Dismiss with the node's team, to open it."""
        if node is None or not node.data:
            return
        team = node.data["team"]
        if team["guid"] == self.team_guid:
            self.notify("This is already the current team", timeout=4)
            return
        self.dismiss({"guid": team["guid"], "name": team["name"]})

    # --- changing the team's links (its leaders only) -------------------------------

    def _may_change(self) -> bool:
        """True if the user may change the team's links; otherwise False, having told them why not."""
        if not self.can_edit:
            self.notify("Only the team's leaders can change its place in the hierarchy", timeout=5, severity="warning")
        elif not self.chain:
            self.notify("The team could not be read, so its links can't be changed", timeout=5, severity="warning")
        return self.can_edit and bool(self.chain)

    def _confirm(self, question: str, explanation: str, button: str, go_ahead) -> None:
        """Ask before a change, calling go_ahead if the user agrees."""
        self.app.push_screen(ConfirmRoleActionScreen("Change Team Hierarchy", question, explanation, button,
                                                     area="Teams"),
                             callback=lambda agreed: go_ahead() if agreed else None)

    def _apply(self, change, parent: dict, sub: dict) -> None:
        """Make a change with the app's link_sub_team or unlink_sub_team, and rebuild the tree."""
        if change(self.team_guid, parent["guid"], parent["name"], sub["guid"], sub["name"]):
            self.changed = True
            self._load()

    def _link(self, parent: dict, sub: dict) -> None:
        """Make sub part of parent, asking first if that takes it out of another team."""
        allowed, old_parent = self.app.check_sub_team(parent["guid"], parent["name"], sub["guid"], sub["name"])
        if not allowed:
            return
        if not old_parent:
            self._apply(self.app.link_sub_team, parent, sub)
            return
        self._confirm(f"Move {sub['name']} from {old_parent['name']} to {parent['name']}?",
                      f"A team can be part of only one other, so {sub['name']} will no longer be part of "
                      f"{old_parent['name']}.",
                      "Move It", lambda: self._apply(self.app.link_sub_team, parent, sub))

    def action_set_parent(self) -> None:
        """Find the team this one is part of (Ctrl+T or the Set Parent button)."""
        if not self._may_change():
            return
        team = self.chain[0]
        exclude = {self.team_guid} | {sub["guid"] for sub in team["subs"]}
        if team["parent"]:
            exclude.add(team["parent"]["guid"])
        self.app.push_screen(FindTeamScreen(self.team_name, "Set Parent", exclude),
                             callback=lambda chosen: self._link(chosen, team) if chosen else None)

    def action_add_sub_team(self) -> None:
        """Find a team to be part of this one (Ctrl+N or the Add Sub-team button). The teams above this one aren't
        offered, because that would make a loop."""
        if not self._may_change():
            return
        team = self.chain[0]
        exclude = {above["guid"] for above in self.chain} | {sub["guid"] for sub in team["subs"]}
        self.app.push_screen(FindTeamScreen(self.team_name, "Add Sub-team", exclude),
                             callback=lambda chosen: self._link(team, chosen) if chosen else None)

    def action_remove_link(self) -> None:
        """Remove the highlighted sub-team or, on the team or its parent, take the team out of its parent (Ctrl+D or
        the Remove Link button). Asks first."""
        if not self._may_change():
            return
        team, parent = self.chain[0], self.chain[0]["parent"]
        node = self.query_one("#team_hierarchy_tree", Tree).cursor_node
        chosen = node.data["team"] if node is not None and node.data else team
        if any(sub["guid"] == chosen["guid"] for sub in team["subs"]):
            parent, sub = team, chosen
        elif chosen["guid"] in (self.team_guid, parent["guid"] if parent else ""):
            sub = team
        else:
            self.notify(f"{chosen['name']} isn't linked to {self.team_name} directly. Open it to change its links.",
                        timeout=8, severity="warning")
            return
        if parent is None:
            self.notify(f"{self.team_name} isn't part of another team. Highlight a sub-team to remove it.", timeout=8,
                        severity="warning")
            return
        self._confirm(f"Take {sub['name']} out of {parent['name']}?", "Only the link is removed: both teams stay.",
                      "Remove Link", lambda: self._apply(self.app.unlink_sub_team, parent, sub))

    @on(Button.Pressed, "#set_parent_btn")
    def handle_set_parent_button(self, event: Button.Pressed) -> None:
        """Set the parent when the Set Parent button is pressed."""
        self.action_set_parent()

    @on(Button.Pressed, "#add_sub_team_btn")
    def handle_add_sub_team_button(self, event: Button.Pressed) -> None:
        """Add a sub-team when the Add Sub-team button is pressed."""
        self.action_add_sub_team()

    @on(Button.Pressed, "#remove_team_link_btn")
    def handle_remove_link_button(self, event: Button.Pressed) -> None:
        """Remove the highlighted link when the Remove Link button is pressed."""
        self.action_remove_link()

    # --- leaving ------------------------------------------------------------------

    def action_back(self) -> None:
        """Escape goes back to the team, dismissing with 200."""
        self.dismiss(200)

    def action_quit(self) -> None:
        """q goes straight back to the main screen, dismissing with 210."""
        self.dismiss(210)
