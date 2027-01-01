"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   What is inside a glossary, digital product catalog, data dictionary, business domain or root collection,
   for the Shop for Data overview.

   Egeria holds all five as collections (or as an element with collection members), so one read lists what is
   in any of them.

   Author: Peter Coldicott
"""

from typing import Any

from pyegeria import Egeria, PyegeriaException

from paging_support import (PagedRows, by_unique_name, early_stop_note, lookup, none_words, paged_rows, read_all,
                            unique_refusal)

# Rows of sample data to show, and how much of a long value
SAMPLE_ROWS = 10
SAMPLE_WIDTH = 60
# Types whose members the overview opens in its tree
OPENED_TYPES = {"Collection", "BusinessCapability"}
# Types that have sample data, or lead to it, and so are shown without what is inside them
SAMPLED_TYPES = {"DigitalProduct", "TabularDataSet", "TabularDataSetCollection"}
DATA_SET_TYPES = {"TabularDataSet", "TabularDataSetCollection"}


def catalog_item(element: dict) -> dict:
    """An Egeria element as the overview uses it: {"guid", "type", "name", "properties", "opens" (whether it can
    have items inside), "sampled" (whether to look for sample data)}."""
    header = element.get("elementHeader") or {}
    element_type = header.get("type") or {}
    type_name = element_type.get("typeName") or ""
    types = {type_name, *(element_type.get("superTypeNames") or [])}
    properties = element.get("properties") or {}
    # A family is a kind of product in Egeria's types, but it holds the products
    sampled = bool(types & SAMPLED_TYPES) and type_name != "DigitalProductFamily"
    return {"guid": header.get("guid") or "", "type": type_name,
            "name": properties.get("displayName") or properties.get("qualifiedName") or type_name,
            "properties": properties, "opens": bool(types & OPENED_TYPES) and not sampled, "sampled": sampled}


def member_item(element: dict) -> dict:
    """A member of a collection, as catalog_item returns it."""
    return catalog_item(element.get("relatedElement") or element)


def sample_table(report: Any) -> dict:
    """A tabular data set report as {"columns", "rows", "count" (all the rows it has)}. Columns that are empty in
    every row shown are left out, columns of GUIDs come last, and a long value is cut short."""
    report = report if isinstance(report, dict) else {}
    records = report.get("dataRecords") or {}
    rows = list(records.values()) if isinstance(records, dict) else list(records)
    names = [column.get("columnName") or "" for column in report.get("columnDescriptions") or []]
    cells = [["" if value is None else str(value) for value in (row or [])][:len(names)] for row in rows[:SAMPLE_ROWS]]
    cells = [[text if len(text) <= SAMPLE_WIDTH else text[:SAMPLE_WIDTH - 1] + "…" for text in row] for row in cells]
    cells = [row + [""] * (len(names) - len(row)) for row in cells]
    kept = sorted((i for i in range(len(names)) if any(row[i] for row in cells)), key=lambda i: "GUID" in names[i])
    return {"columns": [names[i] for i in kept], "rows": [[row[i] for i in kept] for row in cells],
            "count": report.get("recordCount") or len(rows)}


class CatalogMixin:
    """Mixin class for MyProfileApp that reads what the Shop for Data overview shows. Each method can run on a
    background thread."""

    def _catalog_client(self) -> Egeria:
        """An Egeria client for the app's user, with a bearer token already created; callers close its session."""
        client = Egeria(view_server=self.view_server, platform_url=self.platform_url,
                        user_id=self.user_name, user_pwd=self.user_password)
        client.create_egeria_bearer_token(self.user_name, self.user_password)
        return client

    def get_catalog_item(self, guid: str, qualified_name: str = "") -> dict | None:
        """The element with this GUID, or this qualified name if the GUID isn't known, as catalog_item returns it;
        None, after telling the user, if it couldn't be read."""
        client = None
        try:
            client = self._catalog_client()
            if guid:
                element = client.get_element_by_guid(guid, output_format="JSON", graph_query_depth=0)
            else:
                found = by_unique_name(client, qualified_name)
                if not found.found:
                    self.notify(unique_refusal("this item", found, "It can't be shown"), timeout=10, severity="error")
                    return None
                element = found.element
        except PyegeriaException as e:
            self.notify(f"Could not read this item: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        if not isinstance(element, dict):
            self.notify("Egeria didn't find this item", timeout=10, severity="error")
            return None
        return catalog_item(element)

    def get_catalog_members(self, guid: str) -> list[dict] | None:
        """What is directly inside an element: the items that open first, then the rest, each in name order, as
        PagedRows, so the tree can say if there may be more; None, after telling the user, if they couldn't be
        read."""
        client = None
        try:
            client = self._catalog_client()

            def fetch(start: int, size: int):
                """Read one page of the members."""
                return client.get_collection_members(guid, output_format="JSON", graph_query_depth=0,
                                                     start_from=start, page_size=size)

            read = read_all(fetch, method="get_collection_members", client=client)
        except PyegeriaException as e:
            self.notify(f"Could not read what is inside this item: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        items = [member_item(element) for element in read.items if isinstance(element, dict)]
        items.sort(key=lambda item: (not item["opens"], item["name"].lower()))
        members: PagedRows = paged_rows(items, read, "items")
        # With none read, the tree says so itself
        if members and early_stop_note(members):
            self.notify(members.note, timeout=10, severity="warning")
        return members

    def get_catalog_sample(self, item: dict) -> dict:
        """The first rows of a digital product's (or a data set's) data, as sample_table returns them, or
        {"message": why there are none}."""
        client = None
        try:
            client = self._catalog_client()
            data_set = item
            if item["type"] not in DATA_SET_TYPES:
                def fetch(start: int, size: int):
                    """Read one page of the product's members."""
                    return client.get_collection_members(item["guid"], output_format="JSON", graph_query_depth=0,
                                                         start_from=start, page_size=size)

                # Stops at the first data set, so most products need one page
                found = lookup(fetch, lambda e: isinstance(e, dict) and member_item(e)["type"] in DATA_SET_TYPES,
                               method="get_collection_members", client=client)
                if not found.found:
                    return {"message": "This product doesn't publish sample data" if found.read.complete
                            else none_words("sample data", complete=False)}
                data_set = member_item(found.matches[0])
            table = sample_table(client.get_tabular_data_set(data_set["guid"], start_from_row=0,
                                                             max_row_count=SAMPLE_ROWS))
        except PyegeriaException:
            return {"message": "The sample data couldn't be read: Egeria couldn't get it from where the data is kept"}
        finally:
            if client:
                client.close_session()
        return table if table["rows"] else {"message": "There is no data in it yet"}
