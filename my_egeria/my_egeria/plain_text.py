"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   Shows text that came from Egeria or a person as it was typed.

   Textual reads a plain string as markup, so square brackets in a name or a post would be taken as formatting.
   Use these wherever such text is shown:

   - ``DataTable`` and ``Tree``: Textual's own, except that a string cell, column heading or node label is shown as
     typed. Cells read back (``get_row_at`` and so on) are still the strings that were added.
   - ``styled``: our own markup with ``$name`` placeholders for the text to show as typed, for a Static.
   - ``plain_options``: the choices of a Select, with their labels shown as typed.

   A Static or Label that shows only such text takes ``markup=False``, and MyProfileApp shows every notification
   as typed.
"""

from __future__ import annotations

from typing import Any, Iterable, TypeVar

from rich.text import Text
from textual.content import Content
from textual.widgets import DataTable as TextualDataTable, Tree as TextualTree

CellType = TypeVar("CellType")
TreeDataType = TypeVar("TreeDataType")


class DataTable(TextualDataTable[CellType]):
    """A DataTable that shows string cells and column headings as typed.

    Don't use update_cell's update_width with it: Textual measures the new cell as markup there.
    """

    _drawing = False

    def add_column(self, label, **kwargs):
        """Add a column, with its heading shown as typed."""
        return super().add_column(Text(label) if isinstance(label, str) else label, **kwargs)

    def _compute_row_renderables(self, row_index: int):
        """Textual's method, which reads the row with get_row_at and formats each cell."""
        self._drawing = True
        try:
            return super()._compute_row_renderables(row_index)
        finally:
            self._drawing = False

    def get_row_at(self, row_index: int) -> list[Any]:
        """The row's cells: as they were added, or while the row is being drawn, with strings as plain Text."""
        row = super().get_row_at(row_index)
        if not self._drawing:
            return row
        one_line = self.ordered_rows[row_index].height == 1
        return [_cell_text(cell, one_line) if isinstance(cell, str) else cell for cell in row]


def _cell_text(cell: str, one_line: bool) -> Text:
    """The cell as Text, laid out as DataTable lays out a string: a row one line high shows only the first line."""
    if one_line:
        cell = next(iter(cell.splitlines()), "")
    return Text(cell, no_wrap=one_line, end="")


class Tree(TextualTree[TreeDataType]):
    """A Tree that shows string labels as typed. Pass a rich Text for a label with formatting."""

    def process_label(self, label) -> Text:
        """Textual's method, without reading a string as markup."""
        return super().process_label(Text(label) if isinstance(label, str) else label)


def styled(markup: str, **values: Any) -> Content:
    """Our own markup, with each $name in it replaced by that value as typed."""
    return Content.from_markup(markup, **{name: str(value) for name, value in values.items()})


def plain_options(options: Iterable[tuple[str, Any]]) -> list[tuple[Text, Any]]:
    """A Select's (label, value) choices, with the labels shown as typed."""
    return [(Text(str(label)), value) for label, value in options]
