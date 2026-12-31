"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   Fills a screen's lists after the screen appears, so opening it doesn't wait for them.

   Author: Peter Coldicott
"""

from __future__ import annotations

import asyncio
import contextvars
import threading
from typing import Any, Callable

from plain_text import DataTable


async def read_on_daemon_thread(read: Callable[[], Any]) -> Any:
    """Await read(), run on a thread of its own that doesn't hold up quitting the app.

    asyncio.to_thread and Textual's thread workers use threads that Python waits for when the app ends, and a
    request to Egeria can take up to its timeout. A daemon thread is stopped instead, so use this only to read.
    """
    loop = asyncio.get_running_loop()
    future = loop.create_future()

    def settle(rows: Any, error: BaseException | None) -> None:
        """Pass on the outcome, unless nothing is waiting for it any more."""
        if future.done():
            return
        if error is None:
            future.set_result(rows)
        else:
            future.set_exception(error)

    def run() -> None:
        """Read, and hand the outcome back to the app's thread."""
        rows, error = None, None
        try:
            rows = read()
        except BaseException as e:   # raised again where it is awaited
            error = e
        try:
            loop.call_soon_threadsafe(settle, rows, error)
        except RuntimeError:   # the app has ended, and its loop with it
            pass

    threading.Thread(target=contextvars.copy_context().run, args=(run,), name="my-egeria-read", daemon=True).start()
    return await future


class BackgroundLists:
    """For a screen that shows an element, named by ELEMENT, and reads it and its lists from Egeria in the
    background."""

    ELEMENT = "element"

    def __init__(self, *args, **kwargs):
        """Start with no list read."""
        super().__init__(*args, **kwargs)
        # The ids of the tables whose latest read succeeded
        self._lists_read: set[str] = set()
        # Whether what load_first reads is still to come
        self._opening = False

    def load_first(self, table_ids: list[str], reads: list[Callable[[], Any]], show: Callable[..., None]) -> None:
        """Run the reads at the same time, with the tables (or other widgets) marked as loading, then show(each one's result) on the
        screen. For what decides what the user may do: until it is in, still_opening is true. show is called even
        if a read failed, with that read's None."""
        tables = [self.query_one(f"#{table_id}") for table_id in table_ids]
        for table in tables:
            table.loading = True
        self._opening = True

        async def load() -> None:
            """Read everything, then show it."""
            results = await asyncio.gather(*(read_on_daemon_thread(read) for read in reads))
            if not all(table.is_attached for table in tables):   # the screen is closing
                return
            for table in tables:
                table.loading = False
            self._opening = False
            show(*results)

        self.run_worker(load(), group="first", exclusive=True)

    def still_opening(self) -> bool:
        """True, after telling the user, if what load_first reads is still to come."""
        if self._opening:
            self.notify(f"The {self.ELEMENT} is still being read; try again in a moment", timeout=5, severity="warning")
        return self._opening

    def load_list(self, table_id: str, read: Callable[[], Any], show: Callable[[Any], None]) -> None:
        """Run read() on a thread, with the table marked as loading, then show(rows) on the screen.

        read returns None if it failed, having told the user; the table then keeps what it had. Loading a table
        again drops a read still under way, so older rows can't replace newer ones; so does closing the screen.
        Quitting doesn't wait for it.
        """
        table = self.query_one(f"#{table_id}", DataTable)
        table.loading = True
        self._lists_read.discard(table_id)

        async def load() -> None:
            """Read the rows, then show them."""
            rows = await read_on_daemon_thread(read)
            if not table.is_attached:   # the screen is closing
                return
            table.loading = False
            if rows is not None:
                show(rows)
                self._lists_read.add(table_id)

        self.run_worker(load(), group=table_id, exclusive=True)

    def list_read(self, table_id: str) -> bool:
        """True if the table shows what its latest read returned: not while it is being read, or if that failed."""
        return table_id in self._lists_read

    def list_unavailable(self, table_id: str, what: str) -> bool:
        """True, after telling the user, if the table is being read, or is empty because it couldn't be read.
        what is the plural, e.g. "blog posts"."""
        table = self.query_one(f"#{table_id}", DataTable)
        if table.loading:
            message = f"The {what} are still being read; try again in a moment"
        elif table.row_count == 0 and not self.list_read(table_id):
            message = f"The {what} couldn't be read"
        else:
            return False
        self.notify(message, timeout=5, severity="warning")
        return True
