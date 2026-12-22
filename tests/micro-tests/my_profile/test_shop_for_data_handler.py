"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   Unit tests for shop_for_data_handler module.

   Tests marked `live_capable` run against fakes by default and against a real
   Egeria view server when PYEG_LIVE_EGERIA=1 is set.

   Author: Peter Coldicott
"""

from unittest.mock import MagicMock, AsyncMock, patch
import pytest

from textual.app import App
from shop_for_data_handler import ShopForDataMixin
from ShopForDataScreen import ShopForDataScreen
from SearchForTermScreen import SearchForTermScreen
from SelectionOverviewScreen import SelectionOverviewScreen
from CreateSubscriptionRequestScreen import CreateSubscriptionRequestScreen
from StatusScreen import StatusScreen
from pyegeria import PyegeriaException


ITEM_GUID = "7a9b2e4d-8abc-4391-8e85-df94a3000001"


class DummyShopApp(App, ShopForDataMixin):
    """Test harness implementing ShopForDataMixin."""

    def __init__(self, backend=None):
        super().__init__()
        self.pushed_screens = []
        self.started_workers = []
        self.exit_code = None
        self.shown_main_screen = False
        self.log_messages = []
        self.user_name = "garygeeke"
        self.user_password = "secret"
        self.view_server = "qs-view-server"
        self.platform_url = "https://127.0.0.1:9443"
        if backend is not None:
            backend.apply_connection(self)
        self.root_collection_table = MagicMock()
        self.collections = []
        self.selected_item = None
        self.selected_tree = None
        self.data_table_highlighted = "glossary_table"
        self.row_highlighted = "row1"
        self.cursor_row_highlighted = 0
        self.widgets = {}

    def log(self, msg, *args, **kwargs):
        self.log_messages.append(str(msg))

    def run_worker(self, work, name="", group="default", **kwargs):
        """Record the worker instead of starting it.

        This app is never run, so a real Textual worker would be scheduled on
        the test's event loop and fail on `app.log.worker` (the `log` override
        above has no `.worker`), printing a stray "Task exception was never
        retrieved" traceback whenever the loop got to it before the test ended.
        Tests call the worker bodies directly through `__wrapped__` instead.
        """
        self.started_workers.append((name, group))
        return MagicMock(name=f"worker:{name}")

    def _show_main_screen(self):
        self.shown_main_screen = True

    def push_screen(self, screen, callback=None):
        self.pushed_screens.append((screen, callback))
        async def _noop():
            pass
        return _noop()

    def exit(self, code=0, return_value=None):
        self.exit_code = code

    def status_callback(self, *args, **kwargs):
        pass

    def search_for_term_callback(self, *args, **kwargs):
        pass

    def notify(self, msg, *args, **kwargs):
        self.log_messages.append(f"Notify: {msg}")

    def query_one(self, selector, *args, **kwargs):
        if selector in self.widgets:
            return self.widgets[selector]
        mock_widget = MagicMock()
        return mock_widget


class TestShopForDataMixin:
    """Tests for ShopForDataMixin methods."""

    @pytest.mark.live_capable
    @pytest.mark.asyncio
    @patch("shop_for_data_handler.DataTable")
    async def test_handle_shop_for_data_option_success(self, mock_table_cls, backend):
        mock_table_cls.return_value = MagicMock()
        mock_exec = backend.patch(
            "shop_for_data_handler.exec_report_spec",
            returns={
                "kind": "data",
                "data": [
                    {
                        "Display Name": "Test Element",
                        "Description": "Test Desc",
                        "Qualified Name": "Test::QN",
                    }
                ],
            },
        )

        app = DummyShopApp(backend)
        await app.handle_shop_for_data_option()

        assert len(app.pushed_screens) == 1
        screen, cb = app.pushed_screens[0]
        assert isinstance(screen, ShopForDataScreen)
        assert cb == app.shop_for_data_callback

        # Test the underlying worker fetch methods directly. The call-args
        # assertions below hold in both modes: in live mode the patch wraps the
        # real exec_report_spec, so calls are recorded *and* reach Egeria.
        await ShopForDataMixin.get_digital_product_data.__wrapped__(app)
        catalog_calls = [
            call for call in mock_exec.call_args_list
            if call.kwargs.get("format_set_name") == "Digital-Product-Catalog-MyE"
        ]
        assert len(catalog_calls) == 1
        assert catalog_calls[0].kwargs.get("params") == {
            "search_string": "*",
            "metadata_element_type": "DigitalProductCatalog",
            "_type": "DigitalProductCatalog",
            "graph_query_depth": 0,
        }

    @pytest.mark.asyncio
    @patch("shop_for_data_handler.DataTable")
    async def test_handle_shop_for_data_option_empty_data(self, mock_table_cls, backend):
        # Always faked: an empty result set is not something a live server can
        # be asked for on demand.
        mock_table_cls.return_value = MagicMock()
        backend.always_fake("shop_for_data_handler.exec_report_spec", returns={"kind": "empty", "data": []})

        app = DummyShopApp(backend)
        await app.handle_shop_for_data_option()

        assert len(app.pushed_screens) == 1
        screen, cb = app.pushed_screens[0]
        assert isinstance(screen, ShopForDataScreen)
        # One background load per table, each in its own worker group.
        assert sorted(group for _, group in app.started_workers) == [
            "dictionary_group", "domain_group", "glossary_group", "product_group", "root_group",
        ]

    @pytest.mark.asyncio
    @patch("shop_for_data_handler.DataTable")
    async def test_handle_shop_for_data_option_exception(self, mock_table_cls, backend):
        # Always faked: injected failure, exercising the handler's fallback.
        mock_table_cls.return_value = MagicMock()
        backend.always_fake(
            "shop_for_data_handler.exec_report_spec", side_effect=PyegeriaException("Network Error")
        )

        app = DummyShopApp(backend)
        await app.handle_shop_for_data_option()
        res = await ShopForDataMixin.get_glossary_data.__wrapped__(app)
        assert res == ["No Data", "Returned by Egeria"]
        assert app.glossary_data == ["No Data", "Returned by Egeria"]

    @pytest.mark.asyncio
    async def test_shop_for_data_callback_exit_codes(self):
        app = DummyShopApp()
        res = await app.shop_for_data_callback(200)
        assert res == 200
        assert app.shown_main_screen is True

        app.shown_main_screen = False
        res = await app.shop_for_data_callback(210)
        assert res == 210
        assert app.shown_main_screen is True

        # go back (b / Escape) dismisses with [200]
        app.shown_main_screen = False
        res = await app.shop_for_data_callback([200])
        assert res == 200
        assert app.shown_main_screen is True

    @pytest.mark.asyncio
    async def test_shop_for_data_callback_search_for_term(self):
        app = DummyShopApp()
        res = await app.shop_for_data_callback(201)
        assert res == 200
        assert len(app.pushed_screens) == 1
        screen, cb = app.pushed_screens[0]
        assert isinstance(screen, SearchForTermScreen)

    @pytest.mark.asyncio
    async def test_shop_for_data_callback_sample_data_source(self):
        app = DummyShopApp()
        mock_table = MagicMock()
        mock_table.get_row.return_value = ["Item 1", "Desc 1", "QN 1"]
        app.widgets["#glossary_table"] = mock_table

        res = await app.shop_for_data_callback([212, "row1", 0, "glossary_table"])
        assert res == 200

    @pytest.mark.live_capable
    @pytest.mark.asyncio
    async def test_shop_for_data_callback_glossary_selection(self, backend):
        backend.patch(
            "shop_for_data_handler.exec_report_spec",
            returns={
                "kind": "data",
                "data": [
                    {
                        "Display Name": "Term 1",
                        "Description": "Term 1 description",
                        "Qualified Name": "GlossaryTerm::T1",
                    }
                ],
            },
        )

        app = DummyShopApp(backend)
        await app.shop_for_data_callback(["glossary", "Clinical Glossary", "Glossary::Clinical"])
        assert len(app.pushed_screens) == 1
        screen, cb = app.pushed_screens[0]
        assert isinstance(screen, SelectionOverviewScreen)
        assert cb == app.overview_callback

    @pytest.mark.live_capable
    @pytest.mark.asyncio
    async def test_shop_for_data_callback_dictionary_selection(self, backend):
        backend.patch(
            "shop_for_data_handler.exec_report_spec",
            returns={
                "kind": "data",
                "data": [
                    {
                        "Display Name": "Dict 1",
                        "Description": "Dict 1 desc",
                        "Qualified Name": "Dictionary::D1",
                    }
                ],
            },
        )

        app = DummyShopApp(backend)
        await app.shop_for_data_callback(["dictionary", "DataDict", "Dict::QN"])
        assert len(app.pushed_screens) == 1
        screen, cb = app.pushed_screens[0]
        assert isinstance(screen, SelectionOverviewScreen)

    @pytest.mark.live_capable
    @pytest.mark.asyncio
    async def test_shop_for_data_callback_domain_selection(self, backend):
        backend.patch(
            "shop_for_data_handler.exec_report_spec",
            returns={
                "kind": "data",
                "data": [
                    {
                        "Display Name": "Domain 1",
                        "Description": "Domain 1 desc",
                        "Qualified Name": "Domain::Dom1",
                    }
                ],
            },
        )

        app = DummyShopApp(backend)
        await app.shop_for_data_callback(["domain", "FinanceDomain", "Domain::Finance"])
        assert len(app.pushed_screens) == 1
        screen, cb = app.pushed_screens[0]
        assert isinstance(screen, SelectionOverviewScreen)

    @pytest.mark.live_capable
    @pytest.mark.asyncio
    async def test_shop_for_data_callback_catalog_selection(self, backend):
        backend.patch(
            "shop_for_data_handler.exec_report_spec",
            returns={
                "kind": "data",
                "data": [
                    {
                        "Display Name": "Cat 1",
                        "Description": "Cat 1 desc",
                        "Qualified Name": "Catalog::C1",
                    }
                ],
            },
        )

        app = DummyShopApp(backend)
        await app.shop_for_data_callback(["catalog", "ProductCat", "Catalog::Prod"])
        assert len(app.pushed_screens) == 1
        screen, cb = app.pushed_screens[0]
        assert isinstance(screen, SelectionOverviewScreen)

    @pytest.mark.asyncio
    async def test_shop_for_data_callback_collection_selection(self, backend):
        app = DummyShopApp(backend)
        app.collections = [{"Qualified Name": "Coll::Root", "Containing Members": "Folder1, Folder2"}]
        await app.shop_for_data_callback(["collection", "Coll::Root", "Root Collection"])
        assert len(app.pushed_screens) == 1
        screen, cb = app.pushed_screens[0]
        assert isinstance(screen, SelectionOverviewScreen)

    def test_overview_callback_error_codes(self):
        for err_code in [410, 411, 412, 413, 414, 415]:
            app = DummyShopApp()
            app.overview_callback(err_code)
            if err_code in [410, 411, 412, 413]:
                assert len(app.pushed_screens) == 1
                assert isinstance(app.pushed_screens[0][0], StatusScreen)

    def test_overview_callback_subscribe_success(self):
        app = DummyShopApp()
        app.overview_callback([211, "Item1", "Tree1"])
        assert len(app.pushed_screens) == 1
        screen, cb = app.pushed_screens[0]
        assert isinstance(screen, CreateSubscriptionRequestScreen)
        assert cb == app.create_subscription_callback

    def test_overview_callback_subscribe_failure(self):
        app = DummyShopApp()
        app.overview_callback([211, "Item1", "Tree1"])
        assert len(app.pushed_screens) == 1
        screen, cb = app.pushed_screens[0]
        assert isinstance(screen, CreateSubscriptionRequestScreen)

    @staticmethod
    def _fake_product_manager():
        """A fake ProductManager client whose create succeeds (used in fake mode only)."""
        client = MagicMock()
        client.create_digital_subscription.return_value = "created-sub-guid"
        return client

    def test_create_subscription_callback_cancelled(self):
        app = DummyShopApp()
        with patch("shop_for_data_handler.ProductManager") as product_manager:
            app.create_subscription_callback(None)
            app.create_subscription_callback(200)
        assert not product_manager.called
        assert app.log_messages == []

    @pytest.mark.live_capable
    def test_create_subscription_callback_success(self, backend):
        # Reaches ProductManager.create_digital_subscription: a real write when live.
        backend.patch("shop_for_data_handler.ProductManager", returns=self._fake_product_manager())
        app = DummyShopApp(backend)
        name = backend.unique("Sub-Result-123")
        app.create_subscription_callback(name)
        assert any(msg.startswith(f"Notify: Created digital subscription {name}") for msg in app.log_messages), \
            app.log_messages

    @pytest.mark.live_capable
    def test_create_subscription_callback_dict_with_guid(self, backend):
        backend.patch("shop_for_data_handler.ProductManager", returns=self._fake_product_manager())
        app = DummyShopApp(backend)
        app.selected_item = "fallback-guid"
        name = backend.unique("Test Sub")
        app.create_subscription_callback({
            "externalSourceGUID": "item-guid-123",
            "displayName": name,
            "Status": "ACTIVE",
            "description": "Test Desc",
            "identifier": "TS1",
        })
        assert any(msg.startswith(f"Notify: Created digital subscription {name}") for msg in app.log_messages), \
            app.log_messages

    def test_create_subscription_links_item_and_subscriber(self):
        app = DummyShopApp()
        app.user_GUID = "profile-guid-1"
        app.notify = MagicMock()
        with patch("shop_for_data_handler.ProductManager") as mock_pm_cls:
            client = mock_pm_cls.return_value
            client.create_digital_subscription.return_value = "sub-guid-1"
            app.create_subscription_callback({
                "guid": ITEM_GUID, "displayName": "Sales Feed", "Status": "PROPOSED",
                "description": "Daily", "identifier": "SF1",
            })
            body = client.create_digital_subscription.call_args.args[0]
            assert body["properties"]["contentStatus"] == "PROPOSED"
            assert body["properties"]["displayName"] == "Sales Feed"
            client.link_agreement_item.assert_called_once_with(
                agreement_guid="sub-guid-1", agreement_item_guid=ITEM_GUID)
            client.link_subscriber.assert_called_once_with(
                subscriber_guid="profile-guid-1", subscription_guid="sub-guid-1")
            client.close_session.assert_called_once()

    def test_create_subscription_reports_failed_link(self):
        app = DummyShopApp()
        app.user_GUID = "profile-guid-1"
        app.notify = MagicMock()
        with patch("shop_for_data_handler.ProductManager") as mock_pm_cls:
            client = mock_pm_cls.return_value
            client.create_digital_subscription.return_value = "sub-guid-1"
            client.link_agreement_item.side_effect = Exception("Egeria refused the link")
            assert app._create_subscription("Feed", "", "", "DRAFT", ITEM_GUID) == "sub-guid-1"
            assert app.notify.call_args.kwargs.get("severity") == "warning"

    def test_create_subscription_does_not_send_a_qualified_name_as_a_guid(self):
        # a data dictionary row has a qualified name but no GUID; Egeria rejects it as agreementItemGUID
        app = DummyShopApp()
        app.user_GUID = "profile-guid-1"
        app.notify = MagicMock()
        with patch("shop_for_data_handler.ProductManager") as mock_pm_cls:
            client = mock_pm_cls.return_value
            client.create_digital_subscription.return_value = "sub-guid-1"
            assert app._create_subscription("Feed", "", "", "DRAFT", "Some::QName") == "sub-guid-1"
            client.link_agreement_item.assert_not_called()
            assert "has no GUID" in app.notify.call_args.args[0]
            assert app.notify.call_args.kwargs.get("severity") == "warning"

    @pytest.mark.live_capable
    @pytest.mark.asyncio
    async def test_shop_for_data_callback_direct_subscribe(self, backend):
        backend.patch("shop_for_data_handler.ProductManager")
        app = DummyShopApp(backend)
        res = await app.shop_for_data_callback([
            211,
            "row1",
            0,
            "digital_product_catalog_table",
            ["Prod Name", "Prod Desc", "Prod::QN", "guid-prod-123"],
        ])
        assert res == 211
        assert len(app.pushed_screens) == 1
        screen, cb = app.pushed_screens[0]
        assert isinstance(screen, CreateSubscriptionRequestScreen)
        assert cb == app.create_subscription_callback
        assert app.selected_item == "guid-prod-123"

    @pytest.mark.live_capable
    @pytest.mark.asyncio
    async def test_request_to_subscribe_data_source_placeholder(self, backend):
        backend.patch("shop_for_data_handler.ProductManager")
        app = DummyShopApp(backend)
        app.handle_shop_for_data_option = AsyncMock()
        await app.request_to_subscribe_data_source(
            "row1",
            0,
            "digital_product_catalog_table",
            row_values=["No digital product catalogs found", "No data returned from Egeria", "", ""],
        )
        assert "Notify: No data element selected to subscribe" in app.log_messages
        assert app.handle_shop_for_data_option.called

    @pytest.mark.live_capable
    def test_create_subscription_callback_creates_subscription_with_client(self, backend):
        mock_pm_cls = backend.patch("shop_for_data_handler.ProductManager")
        if not backend.live:
            mock_client = MagicMock()
            mock_pm_cls.return_value = mock_client
            mock_client.create_digital_subscription.return_value = "created-sub-guid"

        app = DummyShopApp(backend)
        app.selected_item = "guid-prod-123"
        display_name = backend.unique("My Sub")
        app.create_subscription_callback({
            "displayName": display_name,
            "description": "Sub Desc",
            "Status": "ACTIVE",
            "identifier": "MS-01",
            "externalSourceGUID": "guid-prod-123",
        })

        # The request body is built before the client call, so it is only
        # inspectable via the mock in fake mode; live mode instead asserts the
        # real create reached Egeria without error.
        if backend.live:
            assert mock_pm_cls.called
            assert any(msg.startswith("Notify: Created digital subscription") for msg in app.log_messages), (
                f"live create_digital_subscription failed: {app.log_messages}"
            )
        else:
            assert mock_client.create_digital_subscription.called
            call_args = mock_client.create_digital_subscription.call_args[0][0]
            # DigitalSubscription is created via CollectionManager's generic create
            # (create_digital_subscription's own signature: body: dict | NewElementRequestBody,
            # collection_manager.py) -- NewAgreementRequestBody was never the right class here.
            assert call_args["class"] == "NewElementRequestBody"
            assert call_args["properties"]["contentStatus"] == "ACTIVE"
            assert call_args["properties"]["displayName"] == display_name
            assert any(msg.startswith("Notify: Created digital subscription") for msg in app.log_messages)

    def test_on_worker_state_changed_product_group(self):
        app = DummyShopApp()
        mock_table = MagicMock()
        app.digital_product_catalog_table = mock_table

        mock_worker = MagicMock()
        mock_worker.group = "product_group"
        mock_worker.result = {
            "kind": "data",
            "data": [
                {
                    "Display Name": "Catalog 1",
                    "Description": "Desc 1",
                    "Qualified Name": "Cat::1",
                    "GUID": "g-1",
                }
            ],
        }

        mock_event = MagicMock()
        mock_event.worker = mock_worker
        from textual.worker import WorkerState
        mock_event.state = WorkerState.SUCCESS

        app.on_worker_state_changed(mock_event)
        mock_table.add_row.assert_called_once_with("Catalog 1", "Desc 1", "Cat::1", "g-1")
        assert mock_table.loading is False

    def test_on_worker_state_changed_without_active_dom_nodes(self):
        """Verify that when query_one fails, on_worker_state_changed handles it cleanly via instance tables."""
        app = DummyShopApp()
        mock_table = MagicMock()
        app.digital_product_catalog_table = mock_table
        # query_one raises Exception simulating missing DOM node on Screen(id='_default')
        app.query_one = MagicMock(side_effect=Exception("No nodes match"))

        mock_worker = MagicMock()
        mock_worker.group = "product_group"
        mock_worker.result = {
            "kind": "data",
            "data": [
                {
                    "Display Name": "Catalog 1",
                    "Description": "Desc 1",
                    "Qualified Name": "Cat::1",
                    "GUID": "g-1",
                }
            ],
        }

        mock_event = MagicMock()
        mock_event.worker = mock_worker
        from textual.worker import WorkerState
        mock_event.state = WorkerState.SUCCESS

        app.on_worker_state_changed(mock_event)
        mock_table.add_row.assert_called_once_with("Catalog 1", "Desc 1", "Cat::1", "g-1")
        assert mock_table.loading is False

    def test_on_worker_state_changed_product_group_list_error(self):
        """Verify that when worker returns a list (e.g. error list ['No Data', 'Returned by Egeria']), no AttributeError is raised."""
        app = DummyShopApp()
        mock_table = MagicMock()
        app.digital_product_catalog_table = mock_table

        mock_worker = MagicMock()
        mock_worker.group = "product_group"
        mock_worker.result = ["No Data", "Returned by Egeria"]

        mock_event = MagicMock()
        mock_event.worker = mock_worker
        from textual.worker import WorkerState
        mock_event.state = WorkerState.SUCCESS

        app.on_worker_state_changed(mock_event)
        # the error sentinel is a failed read, not "none found"
        mock_table.add_row.assert_called_once_with("Couldn't retrieve digital product catalogs from Egeria",
                                                   "the read failed; see the log", "", "")
        assert mock_table.loading is False

    def test_on_worker_state_changed_all_groups_raw_list(self):
        """Verify raw list of dicts works for all groups."""
        from textual.worker import WorkerState

        app = DummyShopApp()
        glossary_table = MagicMock()
        dict_table = MagicMock()
        domain_table = MagicMock()
        root_table = MagicMock()

        app.glossary_table = glossary_table
        app.data_dictionary_table = dict_table
        app.business_domain_table = domain_table
        app.root_collection_table = root_table

        # Glossary group
        worker = MagicMock(group="glossary_group", result=[{"Display Name": "G1", "Description": "D1", "Qualified Name": "Q1"}])
        app.on_worker_state_changed(MagicMock(worker=worker, state=WorkerState.SUCCESS))
        glossary_table.add_row.assert_called_once_with("G1", "D1", "Q1")

        # Dictionary group
        worker = MagicMock(group="dictionary_group", result=[{"Display Name": "Dic1", "Description": "D1", "Qualified Name": "Q1", "GUID": "g1"}])
        app.on_worker_state_changed(MagicMock(worker=worker, state=WorkerState.SUCCESS))
        dict_table.add_row.assert_called_once_with("Dic1", "D1", "Q1", "g1")

        # Domain group
        worker = MagicMock(group="domain_group", result=[{"Qualified Name": "Dom1", "Type Name": "T1", "GUID": "g1"}])
        app.on_worker_state_changed(MagicMock(worker=worker, state=WorkerState.SUCCESS))
        domain_table.add_row.assert_called_once_with("Dom1", "T1", "g1")

        # Root group
        worker = MagicMock(group="root_group", result=[{"Root Collection Name": "RC1", "Description": "Desc1", "GUID": "g1"}])
        app.on_worker_state_changed(MagicMock(worker=worker, state=WorkerState.SUCCESS))
        root_table.add_row.assert_called_once_with("RC1", "Desc1", "g1")
