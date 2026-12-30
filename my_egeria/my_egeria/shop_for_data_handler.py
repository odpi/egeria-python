"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   Shop for Data and Catalog explorer handler mixin for My Profile Textual App.

   Author: Peter Coldicott
"""

import sys
import time
import re
import asyncio
from pathlib import Path
from typing import Any

from textual import work
from textual.app import App
from textual.widget import Widget
from textual.worker import Worker, WorkerState

# Ensure project root is on sys.path
root_path = Path(__file__).resolve().parents[2]
if str(root_path) not in sys.path:
    sys.path.append(str(root_path))

current_dir = Path(__file__).resolve().parent
if str(current_dir) not in sys.path:
    sys.path.append(str(current_dir))

from pyegeria import (
    PyegeriaException,
    print_basic_exception,
    exec_report_spec,
    ProductManager,
    Egeria,
    load_app_config,
    settings,
)
from pyegeria.view.output_formatter import value_names
from ShopForDataScreen import ShopForDataScreen
from SearchForTermScreen import SearchForTermScreen
from SelectionOverviewScreen import SelectionOverviewScreen
from CreateSubscriptionRequestScreen import CreateSubscriptionRequestScreen
from StatusScreen import StatusScreen
from GenericDataViewScreen import GenericDataViewScreen
from background_lists import read_on_daemon_thread
from plain_text import DataTable, Tree
from paging_support import NOT_CONFIRMED, lookup, report_empty_cells, report_empty_words

# An Egeria GUID; anything else (a qualified name, say) is refused by the GUID parameters
GUID_PATTERN = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

#: Rows per request when looking for a product's data set. Never 1: on Egeria builds before odpi/egeria #9453
#: a page of 1 can say "No elements found" though a match exists (the B5 bug), so the old page_size=1 lookup
#: could report a data set as missing.
DATA_SET_PAGE = 25


def find_data_set(client: Any, search_string: str):
    """The first tabular data set Egeria returns for search_string (its own starts-with search), as a
    paging.Exists: found (``matches[0]`` is the DICT row), absent (the read reached Egeria's end) or unknown.
    Paged per Egeria's contract, so an empty or filtered first page is not read as "none"."""
    def fetch(start: int, size: int):
        """Read one page of tabular data sets matching search_string, from start, of size rows, as a list."""
        page = client.find_tabular_data_sets(search_string=search_string, start_from=start, page_size=size,
                                             graph_query_depth=0,  # only the GUID of the first row is used
                                             output_format="DICT")
        return [page] if isinstance(page, dict) else page   # a single match may come back as a dict

    return lookup(fetch, lambda row: isinstance(row, dict) and bool(row.get("GUID")),
                  method="find_tabular_data_sets", client=client, fetch_page_size=DATA_SET_PAGE)


def data_set_absence_words(found: Any, name: str) -> str:
    """What to say when no data set was found for name: plain "none" only when the read reached the end."""
    if found.answer == "absent":
        return f"No metadata found for dataset {name}"
    return f"No metadata found for dataset {name} in what Egeria returned; {NOT_CONFIRMED}"

class ShopForDataMixin():
    """Mixin class providing Catalogs & Shop For Data functionality for MyProfileApp."""

    _app_instance: Any = None
    glossary_data: dict[str, Any] = {}
    glossary_data_extract: list[dict[str, Any]] = []
    selected_t_node: str = "*"
    selected_item: str = ""
    selected_tree: str = ""
    glossary_table: DataTable | None = None
    digital_product_catalog_table: DataTable | None = None
    data_dictionary_table: DataTable | None = None
    business_domain_table: DataTable | None = None
    root_collection_table: DataTable | None = None
    collections: Any = []

    def __init__(self, app_instance: Any = None, *args, **kwargs) -> None:
        """Set up the mixin, optionally bound to app_instance, with connection details from the app config and
        empty Shop for Data state."""
        try:
            super().__init__(*args, **kwargs)
        except Exception:
            pass
        self._app_instance = app_instance
        load_app_config()
        app_config = settings.Environment
        app_user = settings.User_Profile
        self.user_name = app_user.user_name or "garygeeke"
        self.user_password = app_user.user_pwd or "secret"
        self.view_server = app_config.egeria_view_server or "qs-view-server"
        self.platform_url = app_config.egeria_platform_url or "https://127.0.0.1:9443"
        self.glossary_data = {}
        self.glossary_data_extract = []
        self.selected_t_node = "*"
        self.selected_item = ""
        self.selected_tree = ""
        self.glossary_table = None
        self.digital_product_catalog_table = None
        self.data_dictionary_table = None
        self.business_domain_table = None
        self.root_collection_table = None
        self.collections = []

    @property
    def app(self) -> Any:
        """Return the bound app instance, falling back to self if mixed into an App."""
        return self._app_instance or self

    @app.setter
    def app(self, value: Any) -> None:
        """Bind the mixin to an app instance."""
        self._app_instance = value

    def show_main_screen(self) -> None:
        """Show main screen helper delegating to app instance or unwinding the stack."""
        if hasattr(self.app, "_show_main_screen"):
            self.app._show_main_screen()
        elif hasattr(self.app, "show_main_screen") and self.app.show_main_screen != self.show_main_screen:
            self.app.show_main_screen()
        elif hasattr(self.app, "pop_screen"):
            self.app.pop_screen()

    _show_main_screen = show_main_screen

    def _get_shop_table(self, attr_name: str, selector: str) -> DataTable | None:
        """Helper to get a shop data table reference, checking instance attribute first then app/screen DOM."""
        table = getattr(self, attr_name, None)
        if table is not None:
            return table
        try:
            return self.app.query_one(selector, DataTable)
        except Exception:
            try:
                return self.app.screen.query_one(selector, DataTable)
            except Exception:
                return None

    def _extract_report_data(self, raw_data: Any) -> list[dict[str, Any]]:
        """Safely extract a list of dict records from report results or worker output."""
        if not raw_data:
            return []
        if isinstance(raw_data, dict):
            data = raw_data.get("data")
            if isinstance(data, list):
                return [item for item in data if isinstance(item, dict)]
            elif isinstance(data, dict):
                return [data]
            return []
        if isinstance(raw_data, list):
            return [item for item in raw_data if isinstance(item, dict)]
        return []

    def _fetch_one(self, report_spec: str, qualified_name: str, graph_query_depth: int = 1) -> dict[str, Any] | None:
        """Fetch one element's row at the given depth, matched on its exact qualified name.

        The list tables load at graph_query_depth=0 (fast, properties only); detail views
        that show related elements (glossary folders, collection members) fetch just the
        selected element at depth 1 instead.
        """
        try:
            result = exec_report_spec(
                format_set_name=report_spec,
                output_format="DICT",
                dict_shape="native",  # R4: related elements as lists, read with value_names()
                params={"search_string": qualified_name, "graph_query_depth": graph_query_depth},
                view_server=self.view_server,
                view_url=self.platform_url,
                user=self.user_name,
                user_pass=self.user_password,
            )
        except Exception as e:
            # self.app.log(f"Error retrieving {report_spec} details for {qualified_name}: {e!s}")
            return None
        for row in self._extract_report_data(result):
            if row.get("Qualified Name") == qualified_name:
                return row
        return None

    async def handle_shop_for_data_option(self) -> Any:
        """Push new Screen, Show Glossaries, Digital Product Catalogs, Data Dictionaries and
        Business Domains, allow the user to select from one of the 4 categories and use that selection to
        display a list of available collections of the chosen type and allow the user to subscribe to the
        Data Products.

        Start by creating the tables to contain the shop for data data. The tables will be loaded
        from seperate threaded workers, the tables will display a loading indicator until the data
        has been retrieved from Egeria and loaded into the respective tables"""

        self.glossary_table = DataTable(id="glossary_table")
        self.glossary_table.add_columns("Glossary Name", "Description", "Qualified Name")
        self.glossary_table.cursor_type = "row"
        self.glossary_table.zebra_stripes = True
        self.glossary_table.loading = True
        # Start the data load thread for this table
        self.get_glossary_data()

        self.digital_product_catalog_table = DataTable(id="digital_product_catalog_table")
        self.digital_product_catalog_table.add_columns("Digital Product Catalog Name", "Description", "Qualified Name",
                                                       "GUID")
        self.digital_product_catalog_table.cursor_type = "row"
        self.digital_product_catalog_table.zebra_stripes = True
        self.digital_product_catalog_table.loading = True
        # Start the data load thread for this table
        self.get_digital_product_data()

        self.data_dictionary_table = DataTable(id="data_dictionary_table")
        self.data_dictionary_table.add_columns("Data Dictionary Name", "Description", "Qualified Name", "GUID")
        self.data_dictionary_table.cursor_type = "row"
        self.data_dictionary_table.zebra_stripes = True
        self.data_dictionary_table.loading = True
        # Start the data load thread for this table
        self.get_data_dictionary_data()

        self.business_domain_table = DataTable(id="business_domain_table")
        self.business_domain_table.add_columns("Business Area Name", "Type Name", "GUID")
        self.business_domain_table.cursor_type = "row"
        self.business_domain_table.zebra_stripes = True
        self.business_domain_table.loading = True
        # Start the data load thread for this table
        self.get_business_domain_data()

        self.root_collection_table = DataTable(id="root_collection_table")
        self.root_collection_table.add_columns("Root Collection Name", "Description", "GUID")
        self.root_collection_table.cursor_type = "row"
        self.root_collection_table.zebra_stripes = True
        self.root_collection_table.loading = True
        # Start the data load thread for this table
        self.get_root_collection_data()

        # Call the Screen for displaying the tables
        self.app.push_screen(
            ShopForDataScreen(
                glossary_table=self.glossary_table,
                digital_product_catalog_table=self.digital_product_catalog_table,
                data_dictionary_table=self.data_dictionary_table,
                business_domain_table=self.business_domain_table,
                root_collection_table=self.root_collection_table,
                user_name=self.user_name,
                user_password=self.user_password,
                view_server=self.view_server,
                platform_url=self.platform_url,
            ),
            callback=self.shop_for_data_callback,
        )

    def on_worker_state_changed(self, event: Worker.StateChanged) -> None:
        """ Handle tables as loaded and remove spinners """
        group_name = event.worker.group

        if event.state == WorkerState.SUCCESS:
            if group_name == "glossary_group":
                self.glossary_data = event.worker.result
                glossary_table = self._get_shop_table("glossary_table", "#glossary_table")
                # self.app.log(f"Glossary data returned: {self.glossary_data}")
                self.glossary_data_extract = self._extract_report_data(self.glossary_data)
                # self.app.log(f"Glossary data extracted: {self.glossary_data_extract}")
                if glossary_table is not None:
                    if not self.glossary_data_extract:
                        # self.app.log(f"No glossary data found for search string: {self.selected_t_node}")
                        glossary_table.add_row(*report_empty_cells("glossaries", self.glossary_data), "")
                    else:
                        for g in self.glossary_data_extract:
                            glossary_table.add_row(g.get("Display Name", ""), g.get("Description", ""), g.get("Qualified Name", ""))

            elif group_name == "product_group":
                self.digital_product_catalog_data = event.worker.result
                digital_product_catalog_table = self._get_shop_table("digital_product_catalog_table", "#digital_product_catalog_table")
                # self.app.log(f"Digital Product Catalog data returned: {self.digital_product_catalog_data}")
                self.digital_product_catalog_data_extract = self._extract_report_data(self.digital_product_catalog_data)
                # self.app.log(f"Digital Product Catalog data extracted: {self.digital_product_catalog_data_extract}")
                if digital_product_catalog_table is not None:
                    if not self.digital_product_catalog_data_extract:
                        # self.app.log(f"No digital product catalog data found for user: {self.user_name}")
                        digital_product_catalog_table.add_row(
                            *report_empty_cells("digital product catalogs", self.digital_product_catalog_data), "", "")
                    else:
                        for catalog_item in self.digital_product_catalog_data_extract:
                            digital_product_catalog_table.add_row(
                                catalog_item.get("Display Name", ""),
                                catalog_item.get("Description", ""),
                                catalog_item.get("Qualified Name", ""),
                                catalog_item.get("GUID", "")
                            )

            elif group_name == "dictionary_group":
                self.data_dictionary_data = event.worker.result
                data_dictionary_table = self._get_shop_table("data_dictionary_table", "#data_dictionary_table")
                # self.app.log(f"Data dictionary data returned: {self.data_dictionary_data}")
                self.data_dictionary_data_extract = self._extract_report_data(self.data_dictionary_data)
                # self.app.log(f"Data dictionary data extracted: {self.data_dictionary_data_extract}")
                if data_dictionary_table is not None:
                    if not self.data_dictionary_data_extract:
                        # self.app.log(f"No data dictionary details found for user: {self.user_name}")
                        data_dictionary_table.add_row(
                            *report_empty_cells("data dictionaries", self.data_dictionary_data), "", "")
                    else:
                        # self.app.log(
                        #     f"Found {len(self.data_dictionary_data_extract)} data dictionaries for user {self.user_name}")
                        for dictionary in self.data_dictionary_data_extract:
                            data_dictionary_table.add_row(
                                dictionary.get("Display Name", ""),
                                dictionary.get("Description", ""),
                                dictionary.get("Qualified Name", ""),
                                dictionary.get("GUID", "")
                            )

            elif group_name == "domain_group":
                self.business_domain_data = event.worker.result
                business_domain_table = self._get_shop_table("business_domain_table", "#business_domain_table")
                # self.app.log(f"Business domain data returned: {self.business_domain_data}")
                self.business_domain_data_extract = self._extract_report_data(self.business_domain_data)
                # self.app.log(f"Business domain data extracted: {self.business_domain_data_extract}")
                if business_domain_table is not None:
                    if not self.business_domain_data_extract:
                        # self.app.log(f"No business domains found for user {self.user_name}")
                        business_domain_table.add_row(*report_empty_cells("business domains", self.business_domain_data), "")
                    else:
                        # self.app.log(
                        #     f"Found {len(self.business_domain_data_extract)} business domains for user {self.user_name}")
                        for domain in self.business_domain_data_extract:
                            business_domain_table.add_row(
                                domain.get("Qualified Name", "") or domain.get("Display Name", ""),
                                domain.get("Type Name", ""),
                                domain.get("GUID", ""),
                            )

            elif group_name == "root_group":
                self.collections = event.worker.result
                root_collection_table = self._get_shop_table("root_collection_table", "#root_collection_table")
                # self.app.log(f"Root collections data returned: {self.collections}")
                root_extract = self._extract_report_data(self.collections)
                # self.app.log(f"Found {len(root_extract)} root collections for user {self.user_name}")
                if root_collection_table is not None:
                    if not root_extract:
                        root_collection_table.add_row(*report_empty_cells("root collections", self.collections), "")
                    else:
                        for collection in root_extract:
                            root_collection_table.add_row(
                                collection.get("Root Collection Name", "") or collection.get("Display Name", "") or collection.get("Qualified Name", ""),
                                collection.get("Description", "") or collection.get("Type Name", ""),
                                collection.get("GUID", ""),
                            )


        if event.state in (WorkerState.SUCCESS, WorkerState.ERROR, WorkerState.CANCELLED):
            if group_name == "glossary_group":
                tbl = self._get_shop_table("glossary_table", "#glossary_table")
                if tbl is not None:
                    tbl.loading = False
            elif group_name == "product_group":
                tbl = self._get_shop_table("digital_product_catalog_table", "#digital_product_catalog_table")
                if tbl is not None:
                    tbl.loading = False
            elif group_name == "dictionary_group":
                tbl = self._get_shop_table("data_dictionary_table", "#data_dictionary_table")
                if tbl is not None:
                    tbl.loading = False
            elif group_name == "domain_group":
                tbl = self._get_shop_table("business_domain_table", "#business_domain_table")
                if tbl is not None:
                    tbl.loading = False
            elif group_name == "root_group":
                tbl = self._get_shop_table("root_collection_table", "#root_collection_table")
                if tbl is not None:
                    tbl.loading = False

    @work(exclusive=False, group="glossary_group")
    async def get_glossary_data(self):
        """Worker: _read_glossary_data, on a thread that quitting the app doesn't wait for."""
        return await read_on_daemon_thread(self._read_glossary_data)

    def _read_glossary_data(self):
        """Read all glossaries with the Glossaries report spec; on error the result is a "No Data" list."""
        # glossaries
        try:
            self.glossary_data = exec_report_spec(
                format_set_name="Glossaries",
                output_format="DICT",
                params={"search_string": "*","graph_query_depth": 0},
                view_server=self.view_server,
                view_url=self.platform_url,
                user=self.user_name,
                user_pass=self.user_password,
            )
        except PyegeriaException as e:
            print_basic_exception(e)
            # self.app.log(f"Error retrieving glossary details: {e!s}")
            self.glossary_data = ["No Data", "Returned by Egeria"]
        except Exception as e:
            # self.app.log(f"Unexpected error retrieving glossary details: {e!s}")
            self.glossary_data = ["No Data", "Returned by Egeria"]
        return self.glossary_data

    @work(exclusive=False, group="product_group")
    async def get_digital_product_data(self):
        """Worker: _read_digital_product_data, on a thread that quitting the app doesn't wait for."""
        return await read_on_daemon_thread(self._read_digital_product_data)

    def _read_digital_product_data(self):
        """Read all digital product catalogs with the Digital-Product-Catalog-MyE report spec; on error
        the result is a "No Data" list."""
        # digital product catalog
        try:
            self.digital_product_catalog_data = exec_report_spec(
                format_set_name="Digital-Product-Catalog-MyE",
                output_format="DICT",
                params={
                    "search_string": "*",
                    "graph_query_depth": 0,
                    "metadata_element_type": "DigitalProductCatalog","_type":"DigitalProductCatalog"},
                view_server=self.view_server,
                view_url=self.platform_url,
                user=self.user_name,
                user_pass=self.user_password,
            )
        except PyegeriaException as e:
            # self.app.log(f"Error retrieving digital product catalog details: {e!s}")
            print_basic_exception(e)
            self.digital_product_catalog_data = ["No Data Returned by Egeria"]

        return self.digital_product_catalog_data

    @work(exclusive=False, group="dictionary_group")
    async def get_data_dictionary_data(self):
        """Worker: _read_data_dictionary_data, on a thread that quitting the app doesn't wait for."""
        return await read_on_daemon_thread(self._read_data_dictionary_data)

    def _read_data_dictionary_data(self):
        """Read all data dictionaries with the Data-Dictionaries report spec; on error the result is a
        "No Data" list."""
        # data dictionary
        try:
            self.data_dictionary_data = exec_report_spec(
                format_set_name="Data-Dictionaries",
                output_format="DICT",
                params={"search_string": "*", "graph_query_depth": 0},
                view_server=self.view_server,
                view_url=self.platform_url,
                user=self.user_name,
                user_pass=self.user_password,
            )
        except PyegeriaException as e:
            # self.app.log(f"Error retrieving data dictionary details: {e}")
            print_basic_exception(e)
            self.data_dictionary_data = ["No Data", "Returned by Egeria"]

        return self.data_dictionary_data

    @work(exclusive=False, group="domain_group")
    async def get_business_domain_data(self):
        """Worker: _read_business_domain_data, on a thread that quitting the app doesn't wait for."""
        return await read_on_daemon_thread(self._read_business_domain_data)

    def _read_business_domain_data(self):
        """Read all business domains with the BusinessCapabilities report spec; on error the result is a
        "No Data" list."""
        # Business Domains
        try:
            self.business_domain_data = exec_report_spec(
                format_set_name="BusinessCapabilities",
                output_format="DICT",
                params={"search_string": "*", "graph_query_depth": 0},
                view_server=self.view_server,
                view_url=self.platform_url,
                user=self.user_name,
                user_pass=self.user_password,
            )
        except PyegeriaException as e:
            # self.app.log(f"Error retrieving business domain details: {e!s}")
            print_basic_exception(e)
            self.business_domain_data = ["No Data", "Returned by Egeria"]

        return self.business_domain_data

    @work(exclusive=False, group="root_group")
    async def get_root_collection_data(self):
        """Worker: _read_root_collection_data, on a thread that quitting the app doesn't wait for."""
        return await read_on_daemon_thread(self._read_root_collection_data)

    def _read_root_collection_data(self):
        """Read the root collections with the BasicCollections report spec; on error the result is a
        list holding one error row."""
        # Root Collections
        try:
            self.collections = exec_report_spec(
                format_set_name="BasicCollections",
                output_format="DICT",
                params={"search_string": "RootCollection", "graph_query_depth": 0},
                view_server=self.view_server,
                view_url=self.platform_url,
                user=self.user_name,
                user_pass=self.user_password,
            )
        except PyegeriaException as e:
            print_basic_exception(e)
            self.collections = [{"Error": "Error retrieving collections:" + str(e)}]

        return self.collections

    async def shop_for_data_callback(self, result: Any) -> Any:
        """Callback for Shop For Data screen."""
        # self.app.log(f"Shop For Data screen returned: {result}, type: {type(result)}.")
        if not result:
            # self.app.log("Shop For Data screen returned empty result.")
            self.app.show_main_screen()
            return 200

        if isinstance(result, int):
            selection_type = result
            selection_parm_1 = None
            selection_parm_2 = None
            selection_parm_3 = None
        elif isinstance(result, (list, tuple)):
            selection_type = result[0]
            selection_parm_1 = result[1] if len(result) > 1 else None
            selection_parm_2 = result[2] if len(result) > 2 else None
            selection_parm_3 = result[3] if len(result) > 3 else None
            selection_parm_4 = result[4] if len(result) > 4 else None
        else:
            # self.app.log(f"Unexpected result type from Shop For Data screen: {type(result)}")
            self.show_main_screen()
            return 418

        if isinstance(selection_type, int):
            if selection_type == 200:
                # self.app.log("Shop For Data screen returned successfully.")
                self.show_main_screen()
                return 200
            elif selection_type == 201:
                # self.app.log(f"Shop For Data screen returned: {selection_type}, request to search for a term ")
                await self.app.push_screen(
                    SearchForTermScreen(),
                    callback=self.app.search_for_term_callback,
                )
                return 200
            elif selection_type == 211:
                # self.app.log(f"Shop For Data screen returned: {selection_type}, request to subscribe to data source ")
                await self.request_to_subscribe_data_source(
                    selection_parm_1, selection_parm_2, selection_parm_3, row_values=selection_parm_4
                )
                return 211
            elif selection_type == 212:
                # self.app.log(f"Shop For Data screen returned: {selection_type}, request to sample data source ")
                await self.request_to_sample_data_source(
                    selection_parm_1, selection_parm_2, selection_parm_3, row_values=selection_parm_4
                )
                return 200
            else:
                # self.app.log(f"Shop For Data screen returned: {selection_type}.")
                self.show_main_screen()
                return selection_type

        if selection_type == "dictionary":
            # self.app.log(f"Selected dictionary with qualified name: {selection_parm_1}")
            self.build_dictionary_details(selection_parm_1, selection_parm_2)
        elif selection_type == "domain":
            # self.app.log(f"Selected business domain with qualified name: {selection_parm_1}")
            self.build_domain_details(selection_parm_1, selection_parm_2)
        elif selection_type == "catalog":
            # self.app.log(f"Selected catalog with qualified name: {selection_parm_1}, guid: {selection_parm_3}")
            self.build_catalog_details(selection_parm_1, selection_parm_2, target_guid=selection_parm_3)
        elif selection_type == "glossary":
            # self.app.log(f"Selected glossary with qualified name: {selection_parm_2}")
            self.build_glossary_details(selection_parm_1, selection_parm_2)
        elif selection_type == "collection":
            # self.app.log(f"Selected Root Collection with qualified name: {selection_parm_1}")
            self.build_root_collection_details(selection_parm_1, selection_parm_2)
        else:
            # self.app.log(f"Unknown selection type: {selection_type}")
            return(429)

    def build_dictionary_details(self, target_qualified_name: str, target_display_name: str) -> Any:
        """Build the details object for a dictionary details screen."""
        # self.app.log(f"Building dictionary details for qualified name: {target_qualified_name}")
        self.dictionary_qualified_name = target_qualified_name
        self.dictionary_display_name = target_display_name
        build_structure: dict = {}

        try:
            self.dictionary_details = exec_report_spec(
                format_set_name="Data-Dictionaries",
                output_format="DICT",
                params={"search_string": self.dictionary_qualified_name,
                        "filter_string": self.dictionary_qualified_name,
                        "graph_query_depth": 0},
                view_server=self.view_server,
                view_url=self.platform_url,
                user=self.user_name,
                user_pass=self.user_password,
            )
        except PyegeriaException as e:
            print_basic_exception(e)
            # self.app.log(f"Error retrieving dictionary details: {e!s}")
            return 420

        # self.app.log(f"Dictionary Details: {self.dictionary_details}")
        if not self.dictionary_details:
            error_category = "Dictionary Details"
            error_message = "No dictionary details found"
            # self.app.log(f"Error retrieving dictionary details: {error_category}, {error_message}")
            self.app.push_screen(StatusScreen(f"{error_category}: {error_message}"), callback=self.app.status_callback)
        elif isinstance(self.dictionary_details, dict) and self.dictionary_details.get("kind") == "empty":
            dictionary_tree: Tree = Tree(label="Empty Dictionary", id="data_dictionary_tree")
            dictionary_tree.root.expand()
            dictionary_tree.root.content = report_empty_words("dictionary terms", self.dictionary_details) + " for this dictionary"
        else:
            dictionary_tree = Tree(label=self.dictionary_display_name, id="data_dictionary_tree")
            dictionary_tree.root.expand()
            dictionary_tree.auto_expand = True
            self.dictionary_details_data: list[dict] = self._extract_report_data(self.dictionary_details)

            for term in self.dictionary_details_data:
                # self.app.log(f"Dictionary term: {term} being processed")
                term_qualified_name = term.get("Qualified Name") or ""
                term_subject = term.get("Subject Area") or ""
                term_summary = term.get("Summary") or ""
                if term_subject not in build_structure:
                    build_structure[term_subject] = []
                build_structure[term_subject].append({term_qualified_name: term_summary})

            for term_subject, terms in build_structure.items():
                # self.app.log(f"Building tree for subject: {term_subject}, term: {terms}")
                dictionary_branch = dictionary_tree.root.add(term_subject)
                dictionary_branch.expand()
                for term_dict in terms:
                    # self.app.log(f"Adding term to tree: {term_dict}")
                    for term_qualified_name, term_summary in term_dict.items():
                        dictionary_branch.add_leaf(term_summary, data=term_qualified_name)
                dictionary_tree.root.expand()

        self.app.push_screen(
            SelectionOverviewScreen(
                category="dictionary",
                data_tree=dictionary_tree,
            ),
            callback=self.overview_callback,
        )

    def build_domain_details(self, target_qualified_name: str, target_type__name: str) -> Any:
        """Build the details object for a business domain details screen."""
        # self.app.log(f"Building domain details for qualified name: {target_qualified_name}")
        self.domain_qualified_name = target_qualified_name
        self.domain_type__name = target_type__name
        build_structure: dict = {}

        try:
            self.domain_details = exec_report_spec(
                format_set_name="BusinessCapabilities",
                output_format="DICT",
                dict_shape="native",  # R4
                params={"search_string": self.domain_qualified_name,
                        "filter_string": self.domain_qualified_name,
                        "graph_query_depth": 1
                        },
                view_server=self.view_server,
                view_url=self.platform_url,
                user=self.user_name,
                user_pass=self.user_password,
            )
        except PyegeriaException as e:
            print_basic_exception(e)
            # self.app.log(f"Error retrieving business domain details: {e!s}")
            return 420

        # self.app.log(f"domain_details: {self.domain_details}")
        if not self.domain_details:
            error_category = "Business Domain Details"
            error_message = "No domain details found"
            # self.app.log(f"Error retrieving business domain details: {error_category}, {error_message}")
            self.app.push_screen(StatusScreen(f"{error_category}: {error_message}"), callback=self.status_callback)
        elif isinstance(self.domain_details, dict) and self.domain_details.get("kind") == "empty":
            domain_tree: Tree = Tree(label="Empty Business Domain", id="business_domain_tree")
            domain_tree.root.expand()
            domain_tree.root.content = report_empty_words("domain details", self.domain_details) + " for this business domain"
        else:
            domain_items = self._extract_report_data(self.domain_details)
            self.domain_details_data = domain_items
            # self.app.log(f"domain_details_data: {self.domain_details_data}")
            if domain_items:
                self.domain_display_name = domain_items[0].get("Qualified Name") or target_type__name
            else:
                self.domain_display_name = target_type__name
            domain_tree = Tree(label=self.domain_display_name, id="business_domain_tree")
            domain_tree.root.expand()
            domain_tree.auto_expand = True
            for term in domain_items:
                if term is None:
                    continue
                term_qualified_name = term.get("Qualified Name") or ""
                term_type = term.get("Type Name") or ""
                term_GUID = term.get("GUID") or ""
                # R4: lists (native) or strings (flat); never iterated character by character
                term_members = value_names(term.get("Containing Members")) or None
                term_memberof = value_names(term.get("Member Of")) or None
                build_structure[term_qualified_name] = {
                    "term_type": term_type,
                    "term_GUID": term_GUID,
                    "term_members": term_members,
                    "term_memberof": term_memberof,
                }
            for qualified_name, details in build_structure.items():
                domain_branch = domain_tree.root.add(qualified_name, data=[details["term_type"], details["term_GUID"]])
                if details["term_members"] is not None:
                    domain_branch_members = domain_branch.add("Containing Members")
                    for member in details["term_members"]:
                        domain_branch_members.add_leaf(member)
                if details["term_memberof"] is not None:
                    for member in details["term_memberof"]:
                        domain_branch.add_leaf(member)
                domain_tree.root.expand()

        self.app.push_screen(
            SelectionOverviewScreen(
                category="domain",
                data_tree=domain_tree,
            ),
            callback=self.overview_callback,
        )

    def build_catalog_details(self, target_qualified_name: str, target_display_name: str, target_guid: str | None = None) -> Any:
        """Build the details object for a product catalog details screen."""
        # self.app.log(f"Building product catalog details for qualified name: {target_qualified_name}, guid: {target_guid}")
        self.catalog_qualified_name = target_qualified_name
        self.catalog_display_name = target_display_name
        self.catalog_guid = target_guid
        build_structure: dict = {}

        try:
            self.catalog_details = exec_report_spec(
                format_set_name="Digital-Product-Catalog",
                output_format="DICT",
                dict_shape="native",  # R4
                params={"search_string": self.catalog_qualified_name,
                        "filter_string": self.catalog_qualified_name,
                        "graph_query_depth": 1},
                view_server=self.view_server,
                view_url=self.platform_url,
                user=self.user_name,
                user_pass=self.user_password,
            )
        except PyegeriaException as e:
            print_basic_exception(e)
            # self.app.log(f"Error retrieving catalog details: {e!s}")
            return 420

        # self.app.log(f"catalog_details: {self.catalog_details}")
        if not self.catalog_details:
            error_category = "Catalog Details"
            error_message = "No catalog details found"
            # self.app.log(f"Error retrieving catalog details: {error_category}, {error_message}")
            self.app.push_screen(StatusScreen(f"{error_category}: {error_message}"), callback=self.status_callback)
            return
        elif isinstance(self.catalog_details, dict) and self.catalog_details.get("kind") == "empty":
            catalog_tree: Tree = Tree(label="Empty Catalog", id="digital_product_catalog_tree")
            catalog_tree.root.expand()
            catalog_tree.root.content = report_empty_words("catalog terms", self.catalog_details) + " for this catalog"
            sample_data: list = []
        else:
            catalog_tree = Tree(label=self.catalog_display_name, id="digital_product_catalog_tree")
            catalog_tree.root.expand()
            catalog_tree.auto_expand = True
            self.catalog_details_data = self._extract_report_data(self.catalog_details)
            # self.app.log(f"catalog_details_data: {self.catalog_details_data}")
            if not self.catalog_details_data:
                error_category = "Catalog Details"
                error_message = "No catalog details found or the data dict entry is missing"
                # self.app.log(f"Error retrieving catalog details: {error_category}, {error_message}")
                self.app.push_screen(StatusScreen(f"{error_category}: {error_message}"), callback=self.status_callback)
                return
            for product in self.catalog_details_data:
                # self.app.log(f"product: {product}")
                term_qualified_name = product.get("Qualified Name") or ""
                term_subject = product.get("Display Name") or ""
                term_summary = product.get("Description") or ""
                product_guid = product.get("GUID") or target_guid or term_qualified_name
                if term_subject not in build_structure:
                    build_structure[term_subject] = []
                build_structure[term_subject].append({term_qualified_name: (term_summary, product_guid)})
                # self.app.log(f"build_structure: {build_structure}")

            sample_data = []
            for instance, data_prods in build_structure.items():
                catalog_branch = catalog_tree.root.add(instance)
                for data_prod in data_prods:
                    for term_qualified_name, item_info in data_prod.items():
                        if isinstance(item_info, (tuple, list)):
                            term_summary, leaf_guid = item_info
                        else:
                            term_summary, leaf_guid = item_info, term_qualified_name
                        catalog_branch.add_leaf(term_summary, data=leaf_guid)
                        # self.app.log(f"term_qualified_name: {term_qualified_name}, term summary: {term_summary}, guid: {leaf_guid}")
                catalog_tree.root.expand()

            # get some sample data from the data source for each product
            for product in self.catalog_details_data:
                collection_memberships = product.get("Member Of")
                if collection_memberships:
                    collection_membership_list = value_names(collection_memberships)  # R4
                    # self.app.log(f"Membership List for product {product.get('Display Name')}: {collection_membership_list}")
                    for membership_qname in collection_membership_list:
                        # self.app.log(f"Processing collection membership: {membership_qname}")
                        if "DigitalProduct" in membership_qname:
                            # self.app.log(f"Processing dataset: {membership_qname}")
                            try:
                                dclient = Egeria(self.view_server, self.platform_url, self.user_name, self.user_password)
                                token = dclient.create_egeria_bearer_token(self.user_name, self.user_password)
                                data_set = find_data_set(dclient, membership_qname)
                                # self.app.log(f"Dataset lookup for {membership_qname}: {data_set.answer}")
                                if data_set.found:
                                    data_set_guid = data_set.matches[0].get("GUID")
                                    if data_set_guid:
                                        data_set_data = dclient.get_tabular_data_set(
                                            tabular_data_set_guid=data_set_guid,
                                            start_from_row=0,
                                            max_row_count=10,
                                            output_format="MD",
                                        )
                                        # self.app.log(f"Dataset data retrieved: {data_set_data}")
                                        sample_data.append(data_set_data)
                                    else:
                                        sample_data.append(f"No GUID found for dataset {membership_qname}")
                                else:
                                    sample_data.append(data_set_absence_words(data_set, membership_qname))
                            except PyegeriaException as e:
                                # self.app.log(f"Error retrieving dataset data: {e}")
                                print_basic_exception(e)
                    # self.app.log(f"Sample data after product {product.get('Display Name')}: {sample_data}")
            # self.app.log(f"Final sample data length: {len(sample_data)}")

        self.app.push_screen(
            SelectionOverviewScreen(
                category="catalog",
                data_tree=catalog_tree,
                data_samples=sample_data,
            ),
            callback=self.overview_callback,
        )

    def build_glossary_details(self, target_qualified_name: str, target_display_name: str) -> None:
        """Build the details object for a glossary details screen."""
        # self.app.log(f"Building glossary details for qualified name: {target_qualified_name}")
        self.glossary_qualified_name = target_qualified_name
        self.glossary_display_name = target_display_name

        glossary_tree: Tree = Tree(label=self.glossary_display_name, id="glossary_details_tree")

        # Folders are related elements: absent from the depth-0 list, so fetch this glossary at depth 1.
        selected = self._fetch_one("Glossaries", target_qualified_name)
        for glossary_instance in ([selected] if selected else self.glossary_data_extract):
            if glossary_instance.get("Qualified Name") == target_qualified_name:
                self.glossary_folders = glossary_instance.get("Folders") or None
                # self.app.log(f"glossary_folders: {self.glossary_folders}")
                if self.glossary_folders is not None:
                    glossary_tree.root.expand()
                    glossary_tree.auto_expand = True

                    folder_entries = value_names(self.glossary_folders)  # R4: a list or the ", " string
                    nodes = {(): glossary_tree.root}
                    prefixes = ["GlossaryCategory", "GlossaryTerm", "CollectionFolder"]

                    for entry in folder_entries:
                        parts = entry.split("::")
                        if len(parts) == 1:
                            parts = entry.split("/")

                        is_leaf = False
                        full_id = ""
                        if any(parts[0].startswith(p) for p in prefixes):
                            type_prefix = parts[0]
                            path_parts = parts[1:]
                            is_leaf = "Term" in type_prefix
                            if is_leaf:
                                full_id = path_parts[-1]
                        else:
                            path_parts = parts

                        current_path = ()
                        for i, part in enumerate(path_parts):
                            parent_path = current_path
                            current_path = current_path + (part,)

                            if current_path not in nodes:
                                parent_node = nodes[parent_path]
                                if is_leaf and i == len(path_parts) - 1:
                                    nodes[current_path] = parent_node.add_leaf(part, data=full_id)
                                else:
                                    new_node = parent_node.add(part, data=part)
                                    new_node.expand()
                                    nodes[current_path] = new_node

                    glossary_tree.refresh()
                else:
                    # self.app.log("No glossary folders found in the glossary data extract")
                    folder_category = "Empty Glossary"
                    category = glossary_tree.root.add(folder_category)
                    folder_term = "No glossary terms found for this glossary"
                    category.add_leaf(folder_term)

        self.app.push_screen(
            SelectionOverviewScreen(
                category="glossary",
                data_tree=glossary_tree,
            ),
            callback=self.overview_callback,
        )

    def build_root_collection_details(self, target_qualified_name: str, target_display_name: str) -> None:
        """Build the details object for a root collection details screen."""
        member_tree: Tree = Tree(label="Root Collection", id="root_collection_members_tree")
        member_tree.root.expand()
        member_tree.auto_expand = True

        # self.app.log(f"Building root collection details for qualified name: {target_qualified_name}")
        self.root_collection_qualified_name = target_qualified_name
        collection_branch = member_tree.root.add(self.root_collection_qualified_name, expand=True)
        # self.app.log(f"self_collections: {self.collections}")
        # Containing Members are related elements: absent from the depth-0 list, so fetch the
        # selected collection at depth 1 (this also works for any row, not just the first).
        collection = self._fetch_one("BasicCollections", target_qualified_name) or {}
        # self.app.log(f"collection: {collection}")
        if target_qualified_name == collection.get("Qualified Name"):
            root_collection_contains = collection.get("Containing Members") or ""
            # self.app.log(f"root_collection_contains: {root_collection_contains}")
            if root_collection_contains:
                folders = value_names(root_collection_contains)  # R4: a list, or a (link-wrapped) string
                for folder in folders:
                    collection_branch.add_leaf(folder)

        self.app.push_screen(
            SelectionOverviewScreen(
                category="collection",
                data_tree=member_tree,
            ),
            callback=self.overview_callback,
        )

    def overview_callback(self, r_code: Any) -> None:
        """Callback function for handling overview screen actions."""
        if isinstance(r_code, list):
            self.selected_item = r_code[1]
            self.selected_tree = r_code[2]
            r_code = r_code[0]
        if r_code == 410:
            error_category = "Collection Category"
            error_message = "Unknown collection category returned"
            # self.app.log(f"Error in selection overview processing: {error_category}, {error_message}")
            self.app.push_screen(StatusScreen(f"{error_category}: {error_message}"), callback=self.status_callback)
        elif r_code == 411:
            error_category = "Glossary"
            error_message = "query_one no matches found for glossary tree"
            # self.app.log(f"Error in selection overview processing: {error_category}, {error_message}")
            self.app.push_screen(StatusScreen(f"{error_category}: {error_message}"), callback=self.status_callback)
        elif r_code == 412:
            error_category = "Digital Product Catalog"
            error_message = "query_one no matches found for digital product catalog tree"
            # self.app.log(f"Error in selection overview processing: {error_category}, {error_message}")
            self.app.push_screen(StatusScreen(f"{error_category}: {error_message}"), callback=self.status_callback)
        elif r_code == 413:
            error_category = "Data Dictionary"
            error_message = "query_one no matches found for data dictionary tree"
            # self.app.log(f"Error in selection overview processing: {error_category}, {error_message}")
            self.app.push_screen(StatusScreen(f"{error_category}: {error_message}"), callback=self.status_callback)
        elif r_code == 414:
            error_category = "Business Domain"
            error_message = "query_one no matches fround for business domain tree"
            # self.app.log(f"Error in selection overview processing: {error_category}, {error_message}")
        elif r_code == 415:
            error_category = "Root Collections"
            error_message = "query_one no matches found for root collections tree"
            # self.app.log(f"Error in selection overview processing: {error_category}, {error_message}")
        else:
            # self.app.log(f"Overview screen callback, return code : {r_code}")
            if r_code == 211:
                # self.app.log(f"Subscribing to selected item: {self.selected_item} from {self.selected_tree}")
                self.app.push_screen(CreateSubscriptionRequestScreen(self.selected_item), callback=self.create_subscription_callback)

    def create_subscription_callback(self, result: Any) -> None:
        """Callback routine for create subscription request screen."""
        if result is None or result == 200:
            # self.app.log("User cancelled subscription creation")
            return
        # self.app.log(f"Subscription created: {result}")

        display_name = result.get("displayName", "") if isinstance(result, dict) else str(result)
        description = result.get("description", "") if isinstance(result, dict) else ""
        status = result.get("Status", "DRAFT") if isinstance(result, dict) else "DRAFT"
        identifier = result.get("identifier", "") if isinstance(result, dict) else ""
        item_guid = (
            result.get("externalSourceGUID")
            or result.get("guid")
            or result.get("GUID")
            or (self.selected_item if hasattr(self, "selected_item") else "")
            or ""
        ) if isinstance(result, dict) else (self.selected_item if hasattr(self, "selected_item") else "")

        self._create_subscription(display_name, description, identifier, status, item_guid)

    def _create_subscription(self, display_name: str, description: str, identifier: str,
                             status: str, item_guid: str) -> str | None:
        """Create a digital subscription to item_guid, owned by the current user.

        The subscription is linked to the item (AgreementItem) and to the user's profile
        (DigitalSubscriber). Returns the subscription GUID, or None if it couldn't be created.
        """
        display_name = display_name or f"Subscription to {item_guid}"
        body = {
            "class": "NewElementRequestBody",
            "isOwnAnchor": True,
            "properties": {
                "class": "DigitalSubscriptionProperties",
                "qualifiedName": f"DigitalSubscription::{self.user_name}::{display_name}::{int(time.time())}",
                "displayName": display_name,
                "description": description,
                "contentStatus": status or "DRAFT",
                "identifier": identifier,
                "supportLevel": "Community"
                }
            }
        s_client = None
        try:
            s_client = ProductManager(self.view_server, self.platform_url, self.user_name, self.user_password)
            s_client.create_egeria_bearer_token(self.user_name, self.user_password)
            subscription_guid = s_client.create_digital_subscription(body)
            # self.app.log(f"Created digital subscription successfully: {subscription_guid}")
        except Exception as e:
            # self.app.log(f"Error creating digital subscription in callback: {e}")
            self.app.notify(f"Error creating digital subscription: {e}", severity="error")
            if s_client:
                s_client.close_session()
            return None

        problems = []
        try:
            if item_guid and GUID_PATTERN.fullmatch(item_guid):
                s_client.link_agreement_item(agreement_guid=subscription_guid, agreement_item_guid=item_guid)
            elif item_guid:
                # e.g. a data dictionary row, which lists a qualified name but no GUID
                problems.append(f"the selected item has no GUID ({item_guid})")
            else:
                problems.append("no item was selected")
            user_guid = getattr(self, "user_GUID", "")
            if user_guid:
                s_client.link_subscriber(subscriber_guid=user_guid, subscription_guid=subscription_guid)
            else:
                problems.append("your profile GUID is unknown")
        except Exception as e:
            # self.app.log(f"Error linking digital subscription {subscription_guid}: {e}")
            problems.append(str(e))
        finally:
            s_client.close_session()

        if problems:
            self.app.notify(f"Created digital subscription {display_name}, but could not link it: "
                            f"{'; '.join(problems)}", severity="warning")
        else:
            self.app.notify(f"Created digital subscription {display_name}")
        return subscription_guid

    async def request_to_subscribe_data_source(
        self,
        selection_parm_1: Any = None,
        selection_parm_2: Any = None,
        selection_parm_3: Any = None,
        row_values: Any = None,
    ) -> None:
        """The user has requested to subscribe directly to the selected data source without sampling."""
        self.row_highlighted = selection_parm_1
        self.cursor_row_highlighted = selection_parm_2
        self.data_table_highlighted = selection_parm_3
        # self.app.log(
        #     f"Direct subscribe requested: row={selection_parm_1}, cursor_row={selection_parm_2}, data_table={selection_parm_3}, row_values={row_values}"
        # )

        item_content = []
        if row_values and isinstance(row_values, (list, tuple)) and len(row_values) > 0:
            item_content = list(row_values)
        else:
            # Fallback to query_one on app or active screen
            table_obj = None
            if self.data_table_highlighted:
                table_id = f"#{str(self.data_table_highlighted).lstrip('#')}"
                try:
                    table_obj = self.app.query_one(table_id, DataTable)
                except Exception:
                    try:
                        table_obj = self.app.screen.query_one(table_id, DataTable)
                    except Exception:
                        table_obj = None

            if table_obj:
                try:
                    if self.row_highlighted is not None and hasattr(table_obj, "get_row"):
                        item_content = list(table_obj.get_row(self.row_highlighted))
                    elif self.cursor_row_highlighted is not None and hasattr(table_obj, "get_row_at"):
                        item_content = list(table_obj.get_row_at(self.cursor_row_highlighted))
                    elif hasattr(table_obj, "get_row_at"):
                        item_content = list(table_obj.get_row_at(0))
                except Exception as e:
                    pass
                    # self.app.log(f"Error getting row from table fallback: {e}")

        element_name = "Selected Data Element"
        element_qname = ""
        element_desc = ""
        element_guid = ""

        if item_content and len(item_content) > 0:
            if self.data_table_highlighted in ["glossary_table", "digital_product_catalog_table", "data_dictionary_table"]:
                element_name = str(item_content[0]) if len(item_content) > 0 else ""
                element_desc = str(item_content[1]) if len(item_content) > 1 else ""
                element_qname = str(item_content[2]) if len(item_content) > 2 else ""
                element_guid = str(item_content[3]) if len(item_content) > 3 else ""
            else:
                element_name = str(item_content[0]) if len(item_content) > 0 else ""
                element_desc = str(item_content[1]) if len(item_content) > 1 else ""
                element_qname = str(item_content[0]) if len(item_content) > 0 else ""
                element_guid = str(item_content[2]) if len(item_content) > 2 else ""

        if element_guid:
            self.selected_item = element_guid
        elif element_qname:
            self.selected_item = element_qname
        elif element_name:
            self.selected_item = element_name

        is_placeholder = (
            not item_content
            or not element_name
            or element_name.startswith("No ")
            or element_desc == "No data returned from Egeria"
        )

        if is_placeholder:
            # self.app.log("No valid data element selected to subscribe")
            self.app.notify("No data element selected to subscribe", title="Shop for Data", severity="warning")
            await self.handle_shop_for_data_option()
            return

        target_subscription_item = element_guid or element_qname or self.selected_item
        # self.app.log(f"Direct subscription for item: {target_subscription_item} ({element_name})")

        push_res = self.app.push_screen(
            CreateSubscriptionRequestScreen(self.selected_item),
            callback=self.create_subscription_callback,
        )
        if asyncio.iscoroutine(push_res):
            await push_res
        

    async def request_to_sample_data_source(
        self,
        selection_parm_1: Any,
        selection_parm_2: Any,
        selection_parm_3: Any,
        row_values: Any = None,
    ) -> None:
        """The user has requested to see a sample of the data from the selected data source."""
        self.row_highlighted = selection_parm_1
        self.cursor_row_highlighted = selection_parm_2
        self.data_table_highlighted = selection_parm_3
        # self.app.log(
        #     f"Data selected: row={selection_parm_1}, cursor_row={selection_parm_2}, data_table={selection_parm_3}, row_values={row_values}"
        # )

        item_content = []
        if row_values and isinstance(row_values, (list, tuple)) and len(row_values) > 0:
            item_content = list(row_values)
        else:
            # Fallback to query_one on app or active screen
            table_obj = None
            if self.data_table_highlighted:
                table_id = f"#{str(self.data_table_highlighted).lstrip('#')}"
                try:
                    table_obj = self.app.query_one(table_id, DataTable)
                except Exception:
                    try:
                        table_obj = self.app.screen.query_one(table_id, DataTable)
                    except Exception:
                        table_obj = None

            if table_obj:
                try:
                    if self.row_highlighted is not None and hasattr(table_obj, "get_row"):
                        item_content = list(table_obj.get_row(self.row_highlighted))
                    elif self.cursor_row_highlighted is not None and hasattr(table_obj, "get_row_at"):
                        item_content = list(table_obj.get_row_at(self.cursor_row_highlighted))
                    elif hasattr(table_obj, "get_row_at"):
                        item_content = list(table_obj.get_row_at(0))
                except Exception as e:
                    pass
                    # self.app.log(f"Error getting row from table fallback: {e}")

        element_name = "Selected Data Element"
        element_qname = ""
        element_desc = ""
        element_guid = ""

        if item_content and len(item_content) > 0:
            if self.data_table_highlighted in ["glossary_table", "digital_product_catalog_table", "data_dictionary_table"]:
                element_name = str(item_content[0]) if len(item_content) > 0 else ""
                element_desc = str(item_content[1]) if len(item_content) > 1 else ""
                element_qname = str(item_content[2]) if len(item_content) > 2 else ""
                element_guid = str(item_content[3]) if len(item_content) > 3 else ""
            else:
                element_name = str(item_content[0]) if len(item_content) > 0 else ""
                element_desc = str(item_content[1]) if len(item_content) > 1 else ""
                element_qname = str(item_content[0]) if len(item_content) > 0 else ""
                element_guid = str(item_content[2]) if len(item_content) > 2 else ""

        if element_guid:
            self.selected_item = element_guid
        elif element_qname:
            self.selected_item = element_qname

        is_placeholder = (
            not item_content
            or not element_name
            or element_name.startswith("No ")
            or element_desc == "No data returned from Egeria"
        )

        if is_placeholder:
            # self.app.log("No valid data element selected to sample")
            self.app.notify("No data element selected to sample", title="Shop for Data", severity="warning")
            await self.handle_shop_for_data_option()
            return

        sample_data = None

        # Attempt to fetch sample data from Egeria backend
        if self.data_table_highlighted == "digital_product_catalog_table" and element_qname:
            try:
                dclient = Egeria(self.view_server, self.platform_url, self.user_name, self.user_password)
                dclient.create_egeria_bearer_token(self.user_name, self.user_password)
                data_set = find_data_set(dclient, element_qname)
                # Fall back to the display name only when the qualified-name read reached the end without a match
                if data_set.answer == "absent" and element_name:
                    data_set = find_data_set(dclient, element_name)
                if not data_set.found:
                    self.app.notify(data_set_absence_words(data_set, element_name or element_qname),
                                    title="Shop for Data", severity="warning")
                if data_set.found:
                    data_set_guid = data_set.matches[0].get("GUID")
                    if data_set_guid:
                        sample_data = dclient.get_tabular_data_set(
                            tabular_data_set_guid=data_set_guid,
                            start_from_row=0,
                            max_row_count=10,
                            output_format="DICT",
                        )
            except Exception as e:
                pass
                # self.app.log(f"Error fetching sample tabular data: {e}")

        if sample_data is None:
            # Provide structured element sample attributes
            sample_data = {
                "Display Name": element_name,
                "Qualified Name": element_qname,
                "Description": element_desc,
                "Data Category": str(self.data_table_highlighted).replace("_table", "").replace("_", " ").title() if self.data_table_highlighted else "Data Element",
                "Source Table": str(self.data_table_highlighted or ""),
            }

        push_res = self.app.push_screen(
            GenericDataViewScreen(
                sample_data=sample_data,
                data_element_name=element_name,
                data_element_qualified_name=element_qname,
            ),
            callback=self.generic_data_view_callback,
        )
        if asyncio.iscoroutine(push_res):
            await push_res

    async def generic_data_view_callback(self, result: Any) -> None:
        """Callback for Generic Data View screen."""
        # self.app.log(f"Generic Data View screen returned: {result}")
        if isinstance(result, list) and len(result) > 0 and result[0] == 211:
            element_qname = (
                result[2]
                if len(result) > 2 and result[2]
                else (result[1] if len(result) > 1 and result[1] else self.selected_item)
            )
            # self.app.log(f"Subscribing to data element from sample view: {element_qname}")
            # Same request form as the other subscribe paths, so the subscription is named and linked
            await self.app.push_screen(CreateSubscriptionRequestScreen(self.selected_item),
                                       callback=self.create_subscription_callback)
        elif isinstance(result, int) and result == 210:
            self.show_main_screen()
        else:
            await self.handle_shop_for_data_option()
