"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides the Shop for Data overview: what is inside a glossary, digital product catalog, data
   dictionary, business domain or root collection.

   Author: Peter Coldicott
"""

import re

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import ScrollableContainer
from textual.content import Content
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Static
from textual.widgets.tree import TreeNode

from background_lists import BackgroundLists, read_on_daemon_thread
from CreateSubscriptionRequestScreen import CreateSubscriptionRequestScreen
from paging_support import heading_count, is_complete, none_words
from plain_text import DataTable, Tree, styled
from profile_utils import set_screen_heading

# How long an item stays highlighted before its sample data is read, so that moving past one doesn't read it
SAMPLE_DELAY = 0.3
# Properties the details don't list: shown at the top, or of no use to a reader
NOT_LISTED = {"class", "typeName", "displayName", "description", "qualifiedName", "extendedProperties",
              "additionalProperties"}
SAMPLE_HEADING = "[b]Sample data[/b]  [dim]$note[/dim]"
SAMPLE_HINT = "highlight a digital product to see the first rows of its data"


def type_words(type_name: str) -> str:
    """An Egeria type name as words, e.g. "Digital Product"."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", type_name)


def item_details(item: dict) -> Content:
    """What is known about an item: its name, kind, description, other properties and identifiers."""
    properties = item["properties"]
    parts = [styled("[b]$name[/b]  [dim]$kind[/dim]", name=item["name"], kind=type_words(item["type"]))]
    if properties.get("description"):
        parts.append(styled("\n$text", text=properties["description"]))
    listed = []
    for key, value in properties.items():
        if key in NOT_LISTED or value in (None, "", [], {}):
            continue
        text = ", ".join(map(str, value)) if isinstance(value, list) else str(value)
        if re.fullmatch(r"\d{4}-\d\d-\d\dT.*", text):
            text = text[:10]
        label = type_words(key[0].upper() + key[1:])
        listed.append(styled("[b]$label:[/b] $value", label=label, value=text))
    if listed:
        parts += [Content(""), *listed]
    parts += [Content(""), styled("[dim]Qualified Name: $name\nGUID: $guid[/dim]",
                                  name=properties.get("qualifiedName") or "not set", guid=item["guid"])]
    return Content("\n").join(parts)


class CatalogTree(Tree):
    """The overview's tree: Tree's own enter and space, but shown in the footer with what they do here."""

    BINDINGS = [
        Binding("enter", "select_cursor", "Open / Close"),
        Binding("space", "toggle_node", "Open / Close", show=False),
    ]


class SelectionOverviewScreen(BackgroundLists, ModalScreen):
    """What is inside one of the items in Shop for Data, as a tree whose folders are read as they are opened, with
    the highlighted item's details and, for a digital product, the first rows of its data.

    The Egeria work is done by the app's CatalogMixin (get_catalog_item, get_catalog_members, get_catalog_sample);
    this screen only drives it, in the background. Subscribing opens CreateSubscriptionRequestScreen on top, and the
    app's create_subscription_callback creates the subscription.

    Dismisses with 200 to go back to Shop for Data, or 210 to go on to the main screen.
    """

    BINDINGS = [
        ("escape", "back", "Back"),
        ("q", "quit", "Main Menu"),
        ("ctrl+u", "subscribe", "Subscribe"),
    ]

    CSS_PATH = "my_profile.tcss"
    ELEMENT = "item"
    # The tree takes the focus once the item is read
    AUTO_FOCUS = ""

    def __init__(self, category: str = "", guid: str = "", name: str = "", qualified_name: str = "", *args, **kwargs):
        """Store what to show: its category (as the heading names it), and its GUID or, if that isn't known, its
        qualified name."""
        super().__init__(id="catalog_overview_screen", *args, **kwargs)
        self.category = category
        self.item_guid = guid
        self.item_name = name
        self.qualified_name = qualified_name
        # The highlighted item; None until the first is read
        self.item: dict | None = None
        self._sample_timer = None

    def compose(self) -> ComposeResult:
        """Build the tree, and the panels for the highlighted item's details and sample data."""
        yield Header(show_clock=True)
        yield Static(self.item_name, classes="span-3", id="catalog_overview_title", markup=False)
        yield ScrollableContainer(
            Static("[b]What's inside[/b]  [dim]Enter opens and closes a folder[/dim]"),
            CatalogTree(self.item_name, id="catalog_tree"),
            id="catalog_tree_container",
        )
        yield ScrollableContainer(
            Static("[dim]Reading...[/dim]", id="catalog_item_text"),
            Button("Subscribe", id="catalog_subscribe_btn", variant="primary"),
            id="catalog_item_container",
        )
        yield ScrollableContainer(
            Static(styled(SAMPLE_HEADING, note=SAMPLE_HINT), id="catalog_sample_heading"),
            DataTable(id="catalog_sample_table", zebra_stripes=True, cursor_type="row"),
            id="catalog_sample_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading and start reading the item."""
        set_screen_heading(self, f"Shop for Data - {self.category}" if self.category else "Shop for Data")
        self.query_one("#catalog_tree", Tree).auto_expand = False
        self.query_one("#catalog_sample_table", DataTable).display = False
        self.load_first(["catalog_tree"], [lambda: self.app.get_catalog_item(self.item_guid, self.qualified_name)],
                        self._show_first)

    def _show_first(self, item: dict | None) -> None:
        """Show the item at the top of the tree and open it, or say it couldn't be read."""
        if item is None:
            self.query_one("#catalog_item_text", Static).update("[dim]It could not be read[/dim]")
            return
        tree = self.query_one("#catalog_tree", Tree)
        tree.root.data = item
        self.query_one("#catalog_overview_title", Static).update(item["name"])
        tree.root.set_label(self._label(item))
        self._show_item(item)
        # Whatever kind it is, it was listed as something with items inside
        self._read_inside(tree.root)
        tree.root.expand()
        if self.focused is None:
            tree.focus()

    @staticmethod
    def _label(item: dict, count: str = "") -> Text:
        """An item's name and kind for the tree, and how many are inside if Egeria may have more: before the kind,
        which the tree may be too narrow to show."""
        return Text.assemble(item["name"], (f"{count}  {type_words(item['type'])}", "dim"))

    # --- the tree ---------------------------------------------------------------

    def _read_inside(self, node: TreeNode) -> None:
        """Read what is inside an item in the background, unless that has been done, and put it in the tree."""
        if node.data.get("read"):
            return
        node.data["read"] = True
        guid = node.data["guid"]
        node.remove_children()
        node.add_leaf(Text("Reading...", "dim"))

        async def load() -> None:
            """Read the items, then show them."""
            items = await read_on_daemon_thread(lambda: self.app.get_catalog_members(guid))
            if not self.is_attached or not node.tree.is_attached:   # the screen is closing
                return
            node.remove_children()
            if items is None:
                node.data["read"] = False   # opening it again tries again
                node.add_leaf(Text("It could not be read", "dim"))
            for item in items or []:
                if item["opens"]:
                    node.add(self._label(item), data=dict(item))
                else:
                    node.add_leaf(self._label(item), data=dict(item))
            if items:
                node.set_label(self._label(node.data, heading_count(items)))
            elif items is not None:
                node.add_leaf(Text("Nothing inside" if is_complete(items) else none_words("items", complete=False),
                                   "dim"))

        self.run_worker(load(), group="inside")

    @on(Tree.NodeExpanded, "#catalog_tree")
    def handle_node_expanded(self, event: Tree.NodeExpanded) -> None:
        """Read what is inside a folder the first time it is opened."""
        if event.node.data:
            self._read_inside(event.node)

    @on(Tree.NodeSelected, "#catalog_tree")
    def handle_node_selected(self, event: Tree.NodeSelected) -> None:
        """Enter or a click on a folder opens or closes it."""
        if event.node.allow_expand:
            event.node.toggle()

    @on(Tree.NodeHighlighted, "#catalog_tree")
    def handle_node_highlighted(self, event: Tree.NodeHighlighted) -> None:
        """Show the highlighted item."""
        if event.node.data:
            self._show_item(event.node.data)

    # --- the highlighted item ----------------------------------------------------

    def _show_item(self, item: dict) -> None:
        """Show an item's details, and read its sample data if it can have some."""
        if self.item is not None and item["guid"] == self.item["guid"]:
            return
        self.item = item
        self.query_one("#catalog_item_text", Static).update(item_details(item))
        self.query_one("#catalog_item_container", ScrollableContainer).scroll_home(animate=False)
        if self._sample_timer is not None:
            self._sample_timer.stop()
            self._sample_timer = None
        self.query_one("#catalog_sample_table", DataTable).display = False
        self._note_sample("reading it..." if item["sampled"] else SAMPLE_HINT)
        if item["sampled"]:
            self._sample_timer = self.set_timer(SAMPLE_DELAY, lambda: self._load_sample(item))

    def _note_sample(self, note: str) -> None:
        """Say something beside the sample data's heading."""
        self.query_one("#catalog_sample_heading", Static).update(styled(SAMPLE_HEADING, note=note))

    def _load_sample(self, item: dict) -> None:
        """Read an item's sample data in the background, then show it if the item is still highlighted."""
        table = self.query_one("#catalog_sample_table", DataTable)
        table.clear(columns=True)
        table.display = True

        def show(sample: dict) -> None:
            """Show the rows, or why there are none."""
            if self.item is not item:
                return
            table.display = "rows" in sample
            if "rows" not in sample:
                self._note_sample(sample["message"])
                return
            table.add_columns(*sample["columns"])
            table.add_rows(sample["rows"])
            shown, count = len(sample["rows"]), sample["count"]
            self._note_sample(f"{'all' if shown >= count else f'the first {shown} of'} {count} "
                              f"row{'' if count == 1 else 's'}; columns with nothing in them are left out")

        self.load_list("catalog_sample_table", lambda: self.app.get_catalog_sample(item), show)

    # --- actions ---------------------------------------------------------------

    @on(Button.Pressed, "#catalog_subscribe_btn")
    def action_subscribe(self) -> None:
        """Subscribe to the highlighted item (Ctrl+U or the Subscribe button)."""
        if self.still_opening():
            return
        if self.item is None:
            self.notify("There is nothing here to subscribe to", timeout=5, severity="warning")
            return
        self.app.selected_item = self.item["guid"]
        self.app.push_screen(CreateSubscriptionRequestScreen(self.item["guid"]),
                             callback=self.app.create_subscription_callback)

    def action_back(self) -> None:
        """Escape goes back to Shop for Data, dismissing with 200."""
        self.dismiss(200)

    def action_quit(self) -> None:
        """q goes on to the main screen, dismissing with 210."""
        self.dismiss(210)
