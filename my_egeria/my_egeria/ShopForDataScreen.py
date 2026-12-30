"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides a set of report specification related functions for my_egeria.

   Author: Peter Coldicott
"""

from typing import Any

from pyegeria import load_app_config, settings
from textual import on
from textual.app import ComposeResult
from textual.containers import ScrollableContainer
from textual.events import Action
from textual.screen import Screen
from textual.widgets import Header, Static, Footer
from plain_text import DataTable
from profile_utils import set_screen_heading


class ShopForDataScreen(Screen):
    """ Screen to Present a choice of different data sources to the user."""
    BINDINGS = [("escape", "back", "Back"),
                # Opened straight from the main screen, so back and main menu are the same place
                ("q", "back", "Main Menu"),
                ("ctrl+l", "sample_data_source", "Sample Data"),
                ("ctrl+u", "subscribe_to_data_source", "Subscribe"),
                ("ctrl+g", "search_for_term", "Search Glossary Terms"),
                ("ctrl+k", "bookmark_row", "Bookmark Row"),
                ("ctrl+b", "bookmarks", "Bookmarks")]

    CSS_PATH = "my_profile.tcss"

    def __init__(
        self,
        glossary_table: DataTable | None = None,
        digital_product_catalog_table: DataTable | None = None,
        data_dictionary_table: DataTable | None = None,
        business_domain_table: DataTable | None = None,
        root_collection_table: DataTable | None = None,
        user_name: str | None = None,
        user_password: str | None = None,
        view_server: str | None = None,
        platform_url: str | None = None,
        *args,
        **kwargs,
    ):
        """Set up the screen with the five data source tables, creating an empty table for any not supplied.
        Connection details default to the app config."""
        super().__init__(*args, **kwargs)

        load_app_config()
        app_config = settings.Environment
        app_user = settings.User_Profile

        self.user_name = user_name or app_user.user_name or "garygeeke"
        self.user_password = user_password or app_user.user_pwd or "secret"
        self.view_server = view_server or app_config.egeria_view_server or "qs-view-server"
        self.platform_url = platform_url or app_config.egeria_platform_url or "https://127.0.0.1:9443"

        self._default_glossary = glossary_table is None
        self._default_product = digital_product_catalog_table is None
        self._default_dictionary = data_dictionary_table is None
        self._default_domain = business_domain_table is None
        self._default_root = root_collection_table is None

        self.glossary_table = (
            glossary_table if glossary_table is not None else DataTable(id="glossary_table")
        )
        self.digital_product_catalog_table = (
            digital_product_catalog_table
            if digital_product_catalog_table is not None
            else DataTable(id="digital_product_catalog_table")
        )
        self.data_dictionary_table = (
            data_dictionary_table if data_dictionary_table is not None else DataTable(id="data_dictionary_table")
        )
        self.business_domain_table = (
            business_domain_table if business_domain_table is not None else DataTable(id="business_domain_table")
        )
        self.root_collection_table = (
            root_collection_table if root_collection_table is not None else DataTable(id="root_collection_table")
        )

        self.row_highlighted = None
        self.cursor_row_highlighted = None
        self.data_table_highlighted = None

    def compose(self) -> ComposeResult:
        """ Compose the UI components for the ShopForDataScreen screen."""
        yield Header(show_clock=True)
        # A Static, not a TextArea: a focused TextArea swallows the screen's letter key bindings (b, q, s, ...)
        yield Static("\nPlease click on a line to select a data source, or press Escape to go back:")
        yield ScrollableContainer(
            Static("Glossary"),
            self.glossary_table)
        yield ScrollableContainer(
            Static("Digital Product Catalog"),
            self.digital_product_catalog_table)
        yield ScrollableContainer(
            Static("Data Dictionary"),
            self.data_dictionary_table)
        yield ScrollableContainer(
            Static("Business Domain"),
            self.business_domain_table)
        yield ScrollableContainer(
            Static("Root Collection"),
            self.root_collection_table)
        yield Footer()


    def on_mount(self) -> None:
        """Set the headings and add columns, row cursor and zebra stripes to each table this screen created itself."""
        set_screen_heading(self, "Shop for Data")
        self.header = f"Egeria Data Sources for user {self.user_name}"
        self.sub_header = "Shop for Data"

        if self._default_glossary and self.glossary_table and not getattr(self.glossary_table, "columns", None):
            self.glossary_table.add_columns("Glossary Name", "Description", "Qualified Name")
            self.glossary_table.cursor_type = "row"
            self.glossary_table.zebra_stripes = True

        if self._default_product and self.digital_product_catalog_table and not getattr(self.digital_product_catalog_table, "columns", None):
            self.digital_product_catalog_table.add_columns(
                "Digital Product Catalog Name", "Description", "Qualified Name", "GUID"
            )
            self.digital_product_catalog_table.cursor_type = "row"
            self.digital_product_catalog_table.zebra_stripes = True

        if self._default_dictionary and self.data_dictionary_table and not getattr(self.data_dictionary_table, "columns", None):
            self.data_dictionary_table.add_columns(
                "Data Dictionary Name", "Description", "Qualified Name", "GUID"
            )
            self.data_dictionary_table.cursor_type = "row"
            self.data_dictionary_table.zebra_stripes = True

        if self._default_domain and self.business_domain_table and not getattr(self.business_domain_table, "columns", None):
            self.business_domain_table.add_columns("Business Area Name", "Type Name", "GUID")
            self.business_domain_table.cursor_type = "row"
            self.business_domain_table.zebra_stripes = True

        if self._default_root and self.root_collection_table and not getattr(self.root_collection_table, "columns", None):
            self.root_collection_table.add_columns("Root Collection Name", "Description", "GUID")
            self.root_collection_table.cursor_type = "row"
            self.root_collection_table.zebra_stripes = True

    @on(DataTable.RowSelected, "#glossary_table")
    def handle_glossary_table_selection(self, event: DataTable.RowSelected):
        """A glossary row was selected: dismiss with ["glossary", qualified name, display name]."""
        row_selected = event.row_key
        row_values = self.glossary_table.get_row(row_selected)
        row_display_name = row_values[0]
        row_description = row_values[1]
        row_qualified_name = row_values[2]
        # self.log(f"Row selected: {row_selected}, values: {row_values}, display name: {row_display_name}, description: {row_description}, qualified name: {row_qualified_name}")
        self.dismiss (["glossary", row_qualified_name, row_display_name])

    @on(DataTable.RowSelected, "#digital_product_catalog_table")
    def handle_digital_product_catalog_table_selection(self, event: DataTable.RowSelected):
        """A digital product catalog row was selected: dismiss with ["catalog", qualified name, display name, GUID]."""
        row_selected = event.row_key
        # self.log(f"Digital product row selected: {row_selected}, event: {event}")
        row_values = self.query_one("#digital_product_catalog_table", DataTable).get_row(event.row_key)
        # self.log(f"Digital product row values: {row_values}")
        row_display_name = row_values[0]
        row_description = row_values[1]
        row_qualified_name = row_values[2]
        row_guid = row_values[3] if len(row_values) > 3 else None
        # self.log(f"Row selected: {row_selected}, values: {row_values}, display name: {row_display_name}, description: {row_description}, qualified name: {row_qualified_name}, guid: {row_guid}")
        self.dismiss(["catalog", row_qualified_name, row_display_name, row_guid])

    @on(DataTable.RowSelected, "#data_dictionary_table")
    def handle_data_dictionary_table_selection(self, event: DataTable.RowSelected):
        """A data dictionary row was selected: dismiss with ["dictionary", qualified name, display name]."""
        row_selected = event.row_key
        row_values = self.query_one("#data_dictionary_table", DataTable).get_row(event.row_key)
        row_display_name = row_values[0]
        row_description = row_values[1]
        row_qualified_name = row_values[2]
        # self.log(f"Row selected: {row_selected}, values: {row_values}, display name: {row_display_name}, description: {row_description}, qualified name: {row_qualified_name}")
        self.dismiss (["dictionary", row_qualified_name, row_display_name])

    @on(DataTable.RowSelected, "#business_domain_table")
    def handle_business_domain_table_selection(self, event: DataTable.RowSelected):
        """A business domain row was selected: dismiss with ["domain", name, type name]."""
        row_selected = event.row_key
        row_values = self.query_one("#business_domain_table", DataTable).get_row(event.row_key)
        row_qualified_name = row_values[0]
        row_type_name = row_values[1]
        row_guid = row_values[2]
        # self.log(f"Row selected: {row_selected}, values: {row_values}, qualified name: {row_qualified_name}, type name: {row_type_name}, guid: {row_guid}")
        self.dismiss (["domain", row_qualified_name, row_type_name])

    @on (DataTable.RowSelected, "#root_collection_table")
    def handle_root_collection_table_selection(self, event: DataTable.RowSelected):
        """A root collection row was selected: dismiss with ["collection", name, description]."""
        row_selected = event.row_key
        row_values = self.query_one("#root_collection_table", DataTable).get_row(event.row_key)
        row_qualified_name = row_values[0]
        row_description = row_values[1]
        row_GUID = row_values[2]
        # self.log(f"Row selected: {row_selected}, values: {row_values}, qualified name: {row_qualified_name}, description: {row_description}, GUID: {row_GUID}")
        self.dismiss (["collection", row_qualified_name, row_description])

    @on(DataTable.RowHighlighted)
    def handle_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        """Handle the highlighting of a row in any DataTable."""
        self.row_highlighted = event.row_key
        self.cursor_row_highlighted = event.cursor_row
        self.data_table_highlighted = event.data_table.id
        # self.log(f"Table {self.data_table_highlighted} Row highlighted: {self.row_highlighted}, cursor: {self.cursor_row_highlighted}")

    def _highlighted_table_and_row(self) -> tuple[DataTable | None, Any]:
        """ The focused (or last highlighted) table and the row under its cursor, if any """
        table = self.focused if isinstance(self.focused, DataTable) else None
        if table is None and getattr(self, "data_table_highlighted", None):
            table = self.query_one(f"#{self.data_table_highlighted}", DataTable)
        if table is None or table.row_count == 0:
            return table, None
        return table, table.coordinate_to_cell_key(table.cursor_coordinate).row_key

    def action_bookmarks(self) -> None:
        """ Manages BookMarks for the currently logged in user
            The GUID of the highlighted row, if any, is pre-filled as the target of a new bookmark"""
        table, row_key = self._highlighted_table_and_row()
        self.app.show_my_bookmarks(self.app.get_row_guid(table, row_key))

    def action_bookmark_row(self) -> None:
        """ Add the element in the highlighted row to the user's bookmarks """
        table, row_key = self._highlighted_table_and_row()
        if row_key is None:
            self.notify("Please highlight a row to bookmark.", timeout=5, severity="warning")
            return
        self.app.bookmark_table_row(table, row_key)

    def action_back(self) -> None:
        """ The back option in the footer has been selected. Dismiss the screen."""
        self.dismiss([200])

    def action_search_for_term(self) -> None:
        """ The search for term option in the footer has been selected. Dismiss the screen."""
        self.dismiss([201])

    def action_quit(self) -> None:
        """ The quit option in the footer has been selected. Dismiss the screen."""
        self.dismiss([210])

    def action_sample_data_source(self):
        """ The sample data source option in the footer has been selected."""
        tables = [
            self.digital_product_catalog_table,
            self.glossary_table,
            self.data_dictionary_table,
            self.business_domain_table,
            self.root_collection_table,
        ]
        # The focused table comes first: every table reports a highlighted row as it loads, so
        # data_table_highlighted alone is often just the last table to finish loading
        target_table = None
        if target_table is None:
            focused = getattr(self, "focused", None)
            if isinstance(focused, DataTable):
                target_table = focused
                self.data_table_highlighted = getattr(focused, "id", None)
                self.cursor_row_highlighted = focused.cursor_row
                try:
                    self.row_highlighted = list(focused.rows.keys())[focused.cursor_row] if focused.cursor_row is not None and focused.cursor_row < len(focused.rows) else None
                except Exception:
                    self.row_highlighted = None

        if target_table is None and getattr(self, "data_table_highlighted", None):
            for t in tables:
                if t is not None and getattr(t, "id", None) == self.data_table_highlighted:
                    target_table = t
                    break

        if target_table is None:
            for t in tables:
                if t is not None and getattr(t, "row_count", 0) > 0:
                    target_table = t
                    self.data_table_highlighted = getattr(t, "id", None)
                    self.cursor_row_highlighted = t.cursor_row
                    try:
                        self.row_highlighted = list(t.rows.keys())[t.cursor_row] if t.cursor_row is not None and t.cursor_row < len(t.rows) else None
                    except Exception:
                        self.row_highlighted = None
                    break

        row_data = []
        if target_table is not None and getattr(target_table, "row_count", 0) > 0:
            try:
                if getattr(self, "row_highlighted", None) is not None and hasattr(target_table, "rows") and self.row_highlighted in target_table.rows:
                    row_data = list(target_table.get_row(self.row_highlighted))
                elif getattr(self, "cursor_row_highlighted", None) is not None and target_table.row_count > self.cursor_row_highlighted:
                    row_data = list(target_table.get_row_at(self.cursor_row_highlighted))
                elif target_table.cursor_row is not None and target_table.row_count > target_table.cursor_row:
                    row_data = list(target_table.get_row_at(target_table.cursor_row))
                else:
                    row_data = list(target_table.get_row_at(0))
            except Exception as e:
                pass
                # self.log(f"Error getting row data from table: {e}")

        self.dismiss([
            212,
            getattr(self, "row_highlighted", None),
            getattr(self, "cursor_row_highlighted", None),
            getattr(self, "data_table_highlighted", None),
            row_data,
        ])

    def action_subscribe_to_data_source(self):
        """ The subscribe to data source option in the footer has been selected."""
        tables = [
            self.digital_product_catalog_table,
            self.glossary_table,
            self.data_dictionary_table,
            self.business_domain_table,
            self.root_collection_table,
        ]
        # The focused table comes first: every table reports a highlighted row as it loads, so
        # data_table_highlighted alone is often just the last table to finish loading
        target_table = None
        if target_table is None:
            focused = getattr(self, "focused", None)
            if isinstance(focused, DataTable):
                target_table = focused
                self.data_table_highlighted = getattr(focused, "id", None)
                self.cursor_row_highlighted = focused.cursor_row
                try:
                    self.row_highlighted = list(focused.rows.keys())[focused.cursor_row] if focused.cursor_row is not None and focused.cursor_row < len(focused.rows) else None
                except Exception:
                    self.row_highlighted = None

        if target_table is None and getattr(self, "data_table_highlighted", None):
            for t in tables:
                if t is not None and getattr(t, "id", None) == self.data_table_highlighted:
                    target_table = t
                    break

        if target_table is None:
            for t in tables:
                if t is not None and getattr(t, "row_count", 0) > 0:
                    target_table = t
                    self.data_table_highlighted = getattr(t, "id", None)
                    self.cursor_row_highlighted = t.cursor_row
                    try:
                        self.row_highlighted = list(t.rows.keys())[t.cursor_row] if t.cursor_row is not None and t.cursor_row < len(t.rows) else None
                    except Exception:
                        self.row_highlighted = None
                    break

        row_data = []
        if target_table is not None and getattr(target_table, "row_count", 0) > 0:
            try:
                if getattr(self, "row_highlighted", None) is not None and hasattr(target_table, "rows") and self.row_highlighted in target_table.rows:
                    row_data = list(target_table.get_row(self.row_highlighted))
                elif getattr(self, "cursor_row_highlighted", None) is not None and target_table.row_count > self.cursor_row_highlighted:
                    row_data = list(target_table.get_row_at(self.cursor_row_highlighted))
                elif target_table.cursor_row is not None and target_table.row_count > target_table.cursor_row:
                    row_data = list(target_table.get_row_at(target_table.cursor_row))
                else:
                    row_data = list(target_table.get_row_at(0))
            except Exception as e:
                pass
                # self.log(f"Error getting row data from table: {e}")

        self.dismiss([
            211,
            getattr(self, "row_highlighted", None),
            getattr(self, "cursor_row_highlighted", None),
            getattr(self, "data_table_highlighted", None),
            row_data,
        ])

    def action_subscribe(self):
        """ Alias for action_subscribe_to_data_source."""
        self.action_subscribe_to_data_source()

    def action_subscribe_data_source(self):
        """ Alias for action_subscribe_to_data_source."""
        self.action_subscribe_to_data_source()