"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   Fills a screen's lists after the screen appears, so opening it doesn't wait for them.

   Author: Peter Coldicott
"""

from __future__ import annotations

import asyncio
from typing import Any, Callable

from plain_text import DataTable


class BackgroundLists:
    """For a screen whose DataTables are read from Egeria in the background."""

    def load_list(self, table_id: str, read: Callable[[], Any], show: Callable[[Any], None]) -> None:
        """Run read() on a thread, with the table marked as loading, then show(rows) on the screen.

        read returns None if it failed, having told the user; the table then keeps what it had. Loading a table
        again drops a read still under way, so older rows can't replace newer ones; so does closing the screen.
        """
        table = self.query_one(f"#{table_id}", DataTable)
        table.loading = True

        async def load() -> None:
            """Read the rows, then show them."""
            rows = await asyncio.to_thread(read)
            table.loading = False
            if rows is not None:
                show(rows)

        self.run_worker(load(), group=table_id, exclusive=True)

    def still_loading(self, table_id: str, what: str) -> bool:
        """True, after telling the user, if the table is still being read. what is the plural, e.g. "blog posts"."""
        if not self.query_one(f"#{table_id}", DataTable).loading:
            return False
        self.notify(f"The {what} are still being read; try again in a moment", timeout=5, severity="warning")
        return True
