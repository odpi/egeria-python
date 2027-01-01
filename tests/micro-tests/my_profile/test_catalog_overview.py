"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   Tests for the Shop for Data overview: CatalogMixin's reads and SelectionOverviewScreen.

   Author: Peter Coldicott
"""

import threading
from unittest.mock import MagicMock

import pytest
from textual._wait import wait_for_idle
from textual.app import App
from textual.widgets import Static

import catalog_handler
import paging_support
from catalog_handler import SAMPLE_WIDTH, CatalogMixin, catalog_item, sample_table
from CreateSubscriptionRequestScreen import CreateSubscriptionRequestScreen
from plain_text import DataTable, Tree
from pyegeria import PyegeriaException
from pyegeria.core import paging
from pyegeria.core._globals import NO_ELEMENTS_FOUND
from pyegeria.core.paging import PageResult
from SelectionOverviewScreen import SelectionOverviewScreen
from ShopForDataScreen import OPENS, ShopForDataScreen

COLLECTION = ["Collection", "Referenceable"]


def element(guid, type_name, name="", supers=(), **properties):
    """An Egeria element."""
    return {"elementHeader": {"guid": guid, "type": {"typeName": type_name, "superTypeNames": list(supers)}},
            "properties": {"class": f"{type_name}Properties", "displayName": name, "qualifiedName": f"{type_name}::{guid}",
                           **properties}}


CATALOG = element("cat", "DigitalProductCatalog", "Coco [catalog]", COLLECTION, description="All of [it]")
FAMILY = element("fam", "DigitalProductFamily", "Sites", ["DigitalProduct", *COLLECTION])
PRODUCT = element("prod", "DigitalProduct", "Locations", COLLECTION, productName="Locations", authors=["Erin", "Peter"],
                  introductionDate="2026-12-02T14:05:25.568+00:00", purpose="")
TERM = element("term", "GlossaryTerm", "Height")
DATA_SET = element("data", "TabularDataSet", "Data for Locations")
REPORT = {"recordCount": 39, "columnDescriptions": [{"columnName": n} for n in ("Unique Identifier (GUID)", "Name", "Notes")],
          "dataRecords": {"0": ["g1", "Austin", None], "1": ["g2", "x" * 99, None]}}


@pytest.fixture
def client(monkeypatch):
    """A fake Egeria client; its inside dict says what is in each element."""
    fake = MagicMock()
    fake.inside = {"cat": [TERM, PRODUCT, FAMILY], "fam": [PRODUCT], "prod": [element("s", "SolutionComponent"), DATA_SET]}
    fake.get_element_by_guid.side_effect = lambda guid, **kwargs: CATALOG
    fake.get_element_by_unique_name.side_effect = lambda name, *args, **kwargs: CATALOG

    def members(guid, start_from=0, page_size=100, **kwargs):
        """A page of what is in the element, then the end."""
        found = fake.inside.get(guid, [])
        if isinstance(found, Exception):
            raise found
        return found[start_from:start_from + page_size] or NO_ELEMENTS_FOUND

    fake.get_collection_members.side_effect = members
    fake.get_tabular_data_set.side_effect = lambda *args, **kwargs: REPORT
    monkeypatch.setattr(catalog_handler, "Egeria", MagicMock(return_value=fake))
    return fake


def confirmed(monkeypatch):
    """Make Egeria's end one that can be trusted."""
    monkeypatch.setattr(paging_support, "paging_for", lambda method, client=None: {"end_policy": "trusted"})
    monkeypatch.setattr(paging, "paging_for", lambda method, client=None: {"end_policy": "trusted"})


class Reader(CatalogMixin):
    """The mixin with somewhere to keep its messages."""
    view_server, platform_url, user_name, user_password = "v", "https://url", "erin", "secret"

    def __init__(self):
        super().__init__()
        self.told = []

    def notify(self, message, **kwargs):
        """Keep each message."""
        self.told.append(message)


class TestCatalogReads:
    @pytest.mark.parametrize("what, opens, sampled", [
        (CATALOG, True, False), (FAMILY, True, False), (PRODUCT, False, True), (TERM, False, False),
        (DATA_SET, False, True), (element("b", "BusinessCapability"), True, False)])
    def test_what_opens_and_what_has_samples(self, what, opens, sampled):
        item = catalog_item(what)
        assert (item["opens"], item["sampled"]) == (opens, sampled)

    def test_an_item_without_a_name_has_its_qualified_name(self):
        assert catalog_item(element("t", "GlossaryTerm"))["name"] == "GlossaryTerm::t"

    @pytest.mark.parametrize("guid, call", [("cat", "get_element_by_guid"), ("", "get_element_by_unique_name")])
    def test_an_item_is_read_by_guid_or_qualified_name(self, client, guid, call):
        assert Reader().get_catalog_item(guid, "Catalog::cat")["name"] == "Coco [catalog]"
        assert getattr(client, call).call_count == 1 and client.close_session.called

    def test_members_that_open_come_first(self, client):
        assert [item["name"] for item in Reader().get_catalog_members("cat")] == ["Sites", "Height", "Locations"]

    def test_failures_are_said(self, client):
        reader = Reader()
        client.inside["cat"] = client.get_element_by_guid.side_effect = PyegeriaException(context={"reason": "down"})
        assert reader.get_catalog_members("cat") is None and reader.get_catalog_item("cat") is None
        client.get_element_by_unique_name.side_effect = lambda *args, **kwargs: NO_ELEMENTS_FOUND
        assert reader.get_catalog_item("", "gone") is None and len(reader.told) == 3

    def test_sample_table(self):
        table = sample_table(REPORT)
        assert table["columns"] == ["Name", "Unique Identifier (GUID)"] and table["count"] == 39
        assert table["rows"][0] == ["Austin", "g1"] and len(table["rows"][1][0]) == SAMPLE_WIDTH

    def test_a_product_is_sampled_through_its_data_set(self, client):
        assert Reader().get_catalog_sample(catalog_item(PRODUCT))["count"] == 39
        assert client.get_tabular_data_set.call_args.args == ("data",)
        Reader().get_catalog_sample(catalog_item(element("own", "TabularDataSet")))
        assert client.get_tabular_data_set.call_args.args == ("own",)

    def test_a_data_set_past_the_first_page_is_found(self, client):
        parts = [element(f"s{i}", "SolutionComponent") for i in range(150)]
        client.inside["prod"] = [*parts, DATA_SET]
        assert Reader().get_catalog_sample(catalog_item(PRODUCT))["count"] == 39
        # and the read goes no further than the page it is on
        client.inside["prod"] = [DATA_SET, *parts]
        client.get_collection_members.reset_mock()
        Reader().get_catalog_sample(catalog_item(PRODUCT))
        assert client.get_collection_members.call_count == 1

    def test_no_sample_is_only_certain_at_a_confirmed_end(self, client, monkeypatch):
        client.inside["prod"] = []
        product = catalog_item(PRODUCT)
        assert "No sample data found in what Egeria returned" in Reader().get_catalog_sample(product)["message"]
        confirmed(monkeypatch)
        assert Reader().get_catalog_sample(product)["message"] == "This product doesn't publish sample data"

    def test_a_read_that_stops_early_with_no_rows_has_no_pop_up(self, client, monkeypatch):
        reader = Reader()
        for rows, told in (([], 0), ([TERM], 1)):
            stopped = PageResult(items=rows, end="capped", note="stopped", pages_read=1, positions_read=100,
                                 end_reason="max_pages")
            monkeypatch.setattr(catalog_handler, "read_all", lambda *args, **kwargs: stopped)
            assert len(reader.get_catalog_members("cat")) == len(rows) and len(reader.told) == told

    @pytest.mark.parametrize("inside, report, says", [
        ([], REPORT, "No sample data found"), ([DATA_SET], {"recordCount": 0}, "no data in it yet"),
        ([DATA_SET], PyegeriaException(context={"reason": "no database"}), "couldn't be read")])
    def test_why_there_is_no_sample(self, client, inside, report, says):
        client.inside["prod"] = inside
        client.get_tabular_data_set.side_effect = [report]
        reader = Reader()
        assert says in reader.get_catalog_sample(catalog_item(PRODUCT))["message"] and not reader.told

    def test_a_data_set_after_the_first_page_is_found(self, client):
        pages = {0: [], 100: [DATA_SET]}   # the first page is filtered empty, which isn't the end
        client.get_collection_members.side_effect = \
            lambda guid, start_from=0, **kwargs: pages.get(start_from, NO_ELEMENTS_FOUND)
        assert Reader().get_catalog_sample(catalog_item(PRODUCT))["count"] == 39


class HostApp(Reader, App):
    """Opens Shop for Data with one catalog in it."""
    create_subscription_callback = MagicMock()

    def __init__(self, guid="cat"):
        App.__init__(self)
        self.told, self.guid, self.result = [], guid, None

    def on_mount(self):
        """Show Shop for Data."""
        self.push_screen(ShopForDataScreen(), callback=lambda result: setattr(self, "result", result))

    async def open(self, pilot):
        """Open the catalog, and return the overview."""
        await pilot.pause()
        table = self.screen.query_one("#digital_product_catalog_table", DataTable)
        table.add_row("Coco", "", "Catalog::cat" if self.guid else "", self.guid)
        table.focus()
        await pilot.press("enter")
        await pilot.pause()
        return self.screen


def shown(tree):
    """The labels of the tree's rows."""
    return [str(node.label) for node in walk(tree.root)]


def walk(node):
    """A node and the open nodes under it."""
    yield node
    if node.is_expanded:
        for child in node.children:
            yield from walk(child)


class TestSelectionOverviewScreen:
    async def test_folders_open_and_products_show_their_data(self, client):
        app = HostApp()
        async with app.run_test(size=(150, 45)) as pilot:
            screen = await app.open(pilot)
            tree, text = screen.query_one("#catalog_tree", Tree), screen.query_one("#catalog_item_text", Static)
            assert str(screen.query_one("#catalog_overview_title", Static).render()) == "Coco [catalog]"
            assert "All of [it]" in str(text.render()) and app.focused is tree
            assert shown(tree) == ["Coco [catalog] (at least 3)  Digital Product Catalog", "Sites  Digital Product Family",
                                   "Height  Glossary Term", "Locations  Digital Product"]
            await pilot.press("down", "enter")
            await pilot.pause()
            assert shown(tree)[1:3] == ["Sites (at least 1)  Digital Product Family", "Locations  Digital Product"]
            await pilot.press("down")
            await pilot.pause(0.5)
            await pilot.pause()
            details = str(text.render())
            assert "Authors: Erin, Peter" in details and "Introduction Date: 2026-12-02" in details
            assert "GUID: prod" in details and "Purpose" not in details
            table = screen.query_one("#catalog_sample_table", DataTable)
            assert table.display and table.row_count == 2 and not table.loading
            assert "the first 2 of 39 rows" in str(screen.query_one("#catalog_sample_heading", Static).render())
            # closing the folder and opening it again doesn't read it again
            await pilot.press("up", "enter", "enter")
            await pilot.pause()
            assert table.display is False
            first_pages = [call.args[0] for call in client.get_collection_members.call_args_list
                           if call.kwargs["start_from"] == 0]
            assert first_pages.count("fam") == 1

    async def test_moving_past_a_product_does_not_read_its_data(self, client):
        client.inside["cat"] = [PRODUCT, TERM]
        app = HostApp()
        async with app.run_test(size=(150, 45)) as pilot:
            await app.open(pilot)
            await pilot.press("down", "down", "up")
            await pilot.pause(0.5)
            await pilot.pause()
            client.get_tabular_data_set.assert_not_called()

    async def test_a_folder_that_failed_can_be_tried_again(self, client):
        client.inside["fam"] = PyegeriaException(context={"reason": "down"})
        app = HostApp()
        async with app.run_test(size=(150, 45)) as pilot:
            screen = await app.open(pilot)
            await pilot.press("down", "enter")
            await pilot.pause()
            tree = screen.query_one("#catalog_tree", Tree)
            assert "It could not be read" in shown(tree)
            client.inside["fam"] = []
            await pilot.press("enter", "enter")
            await pilot.pause()
            assert any(label.startswith("No items found in what Egeria returned") for label in shown(tree))
            assert "It could not be read" not in shown(tree) and "Nothing inside" not in shown(tree)

    async def test_a_confirmed_end_is_said_plainly(self, client, monkeypatch):
        confirmed(monkeypatch)
        client.inside["fam"] = []
        app = HostApp()
        async with app.run_test(size=(150, 45)) as pilot:
            screen = await app.open(pilot)
            await pilot.press("down", "enter")
            await pilot.pause()
            labels = shown(screen.query_one("#catalog_tree", Tree))
            assert labels[:3] == ["Coco [catalog]  Digital Product Catalog", "Sites  Digital Product Family",
                                  "Nothing inside"]

    async def test_subscribing_to_the_highlighted_item_comes_back_here(self, client):
        app = HostApp()
        async with app.run_test(size=(150, 45)) as pilot:
            screen = await app.open(pilot)
            await pilot.press("down", "down", "ctrl+u")
            await pilot.pause()
            assert isinstance(app.screen, CreateSubscriptionRequestScreen) and app.screen.selected_item == "term"
            assert app.selected_item == "term"
            await pilot.press("escape")
            await pilot.pause()
            assert app.screen is screen

    @pytest.mark.parametrize("key, back", [("escape", True), ("q", False)])
    async def test_going_back(self, client, key, back):
        app = HostApp()
        async with app.run_test(size=(150, 45)) as pilot:
            await app.open(pilot)
            await pilot.press(key)
            await pilot.pause()
            assert isinstance(app.screen, ShopForDataScreen) is back and app.result == (None if back else [210])

    async def test_an_item_that_cannot_be_read(self, client):
        client.get_element_by_guid.side_effect = PyegeriaException(context={"reason": "down"})
        app = HostApp()
        async with app.run_test(size=(150, 45)) as pilot:
            screen = await app.open(pilot)
            assert "could not be read" in str(screen.query_one("#catalog_item_text", Static).render())
            await pilot.press("ctrl+u")
            assert app.screen is screen and "nothing here to subscribe to" in app.told[-1]

    async def test_a_row_that_says_there_are_none_does_not_open(self, client):
        app = HostApp(guid="")
        async with app.run_test(size=(150, 45)) as pilot:
            assert isinstance(await app.open(pilot), ShopForDataScreen)
            assert app.told == ["There is nothing to open here"]

    async def test_it_can_be_closed_while_reading(self, client):
        release = threading.Event()
        client.get_element_by_guid.side_effect = lambda guid, **kwargs: release.wait(10) and CATALOG
        app = HostApp()
        async with app.run_test(size=(150, 45)) as pilot:
            await wait_for_idle(0)
            await app.push_screen(SelectionOverviewScreen("Catalog", "cat", "Coco"))
            await wait_for_idle(0)
            screen = app.screen
            screen.action_subscribe()
            assert app.told == ["The item is still being read; try again in a moment"]
            await pilot.press("escape")
            release.set()
            await pilot.pause()
            assert app.screen is not screen and not app.workers

    def test_every_table_opens(self):
        assert set(OPENS) == {"glossary_table", "digital_product_catalog_table", "data_dictionary_table",
                              "business_domain_table", "root_collection_table"}
