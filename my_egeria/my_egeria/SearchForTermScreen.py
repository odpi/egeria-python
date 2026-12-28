"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides a set of report specification related functions for my_egeria.

   Author: Peter Coldicott
"""
import os

from textual import on
from textual.app import ComposeResult
from textual.containers import ScrollableContainer, Horizontal
from textual.screen import ModalScreen
from textual.widgets import Header, Footer, Static, Input, Button, Markdown
from pyegeria import load_app_config, settings, PyegeriaException, exec_report_spec
from paging_support import none_words, report_empty_words, report_end_complete
from profile_utils import set_screen_heading


class SearchForTermScreen(ModalScreen):

    """Modal screen to search Egeria for glossary terms and show the matches as markdown.

    Dismisses with 200 on quit or 201 when the user goes back.
    """
    BINDINGS = [("escape", "go_back", "Back"),
                ]

    CSS_PATH = "my_profile.tcss"

    def __init__(
        self,
        user: str | None = None,
        password: str | None = None,
        view_server: str | None = None,
        platform_url: str | None = None,
        *args,
        **kwargs,
    ):
        """Record the user, password, view server and platform URL, falling back to the app config and then to demo defaults."""
        super().__init__(*args, **kwargs)
        load_app_config()
        app_config = settings.Environment
        app_user = settings.User_Profile
        self.search_term = ""
        self.user = user or app_user.user_name or "garygeeke"
        self.password = password or app_user.user_pwd or "secret"
        self.view_server = view_server or app_config.egeria_view_server or "qs-view-server"
        self.platform_url = platform_url or app_config.egeria_platform_url or "https://127.0.0.1:9443"

    def on_mount(self):
        """Set the screen heading when the screen is mounted."""
        set_screen_heading(self, "Search for Term")

    def compose(self) -> ComposeResult:
        """Build the search input and button alongside a result area that starts with a short hint."""
        yield Header(show_clock=True)
        yield (Horizontal
            (
            ScrollableContainer
                (
            Static("Search for term, please key in term to search for:"),
            Input(id="search_term_input"),
            Button("Search", id="search_term_btn"),
            id="search_term_input_container"
                ),
            ScrollableContainer
                (
            Static("Result:", id="search_for_term_result_header"),
            Static("[dim]Key in a term and press return, or Search[/dim]", id="search_term_result"),
            id="search_term_result_container"
                )))
        yield Footer()

    def action_quit(self) -> None:
        # self.log("User requested quit")
        """Quit action: dismiss the screen with 200."""
        self.dismiss(200)

    def action_go_back(self) -> None:
        # self.log("User requested go back")
        """Escape key: dismiss the screen with 201 to go back."""
        self.dismiss(201)

    @on(Input.Changed, "#search_term_input")
    def handle_search_term_input_changed(self, event: Input.Changed) -> None:
        """Search input changed: remember the current value as the search term."""
        self.search_term = event.value
        # self.log(f"Search term input changed: {self.search_term}")

    @on(Input.Submitted, "#search_term_input")
    @on(Button.Pressed, "#search_term_btn")
    async def handle_search_term(self) -> None:
        # self.log("User requested search term")
        """Return in the search input, or the Search button: run the search and replace the result area with the markdown it returns.

        With no search term, shows a "No Content Found" heading instead.
        """
        if self.search_term:
            # search for the term
            search_result = self.search_for_the_term(self.search_term)
            # self.log(f"Search result: {search_result}")
            my_placeholder = self.query_one("#search_term_result")
            await my_placeholder.remove()
            markdown = Markdown(search_result, id="search_term_result")
            markdown.code_indent_guides = False
            await self.query_one("#search_term_result_container", ScrollableContainer).mount(markdown)
        else:
            # self.log("No search term provided")
            my_placeholder = self.query_one("#search_term_result")
            await my_placeholder.remove()
            markdown = Markdown(f"# No Content Found for: {self.search_term}", id="search_term_result")
            markdown.code_indent_guides = False
            await self.query_one("#search_term_result_container", ScrollableContainer).mount(markdown)

    def _term_report(self, search_term: str, output_format: str, starts_with: bool) -> dict:
        """The glossary terms report for search_term: terms with a property that starts with it or, without
        starts_with, that has it anywhere. {} if the executor returned something other than a report."""
        report = exec_report_spec(format_set_name="Glossary-Terms", output_format=output_format,
                                  params={"search_string": search_term, "filter_string": search_term,
                                          "starts_with": starts_with, "graph_query_depth": 0},  # term properties only
                                  view_server=self.view_server, view_url=self.platform_url,
                                  user=self.user, user_pass=self.password)
        return report if isinstance(report, dict) else {}

    def search_for_the_term(self, search_term: str) -> str:
        """Search Egeria's glossaries for search_term and return the matches as markdown.

        The terms that start with it are shown in full, followed by a table of the others that mention it: a common
        word can match hundreds, which in full would crowd out the terms named after it. If none start with it, the
        terms that mention it are shown in full.
        """
        try:
            report = self._term_report(search_term, "MD", starts_with=True)
            starting = report.get("kind") != "empty"
            if not starting:
                report = self._term_report(search_term, "MD", starts_with=False)
        except PyegeriaException as e:
            # self.log(f"Error searching for term: {e}")
            return f"# Error searching for term: {e}"

        if report.get("kind") == "empty":
            # "none" only when Egeria confirmed the end; otherwise the search may have stopped short
            return f"# {report_empty_words('glossary terms', report, search_term)}"
        # the executor's key is "mime" ("mimeType" was never sent, so every found term read as none)
        if report.get("kind") != "text" or (report.get("mime") or report.get("mimeType")) != "text/markdown":
            return "# No Markdown content found for this glossary term"
        content = report.get("content") or ""
        return content + self._other_terms(search_term, content) if starting else content

    def _other_terms(self, search_term: str, shown: str) -> str:
        """A markdown table of the terms that mention search_term and aren't in shown, or "" if there are none."""
        try:
            report = self._term_report(search_term, "DICT", starts_with=False)
        except PyegeriaException as e:
            return f"\n\n_Could not search for other terms that mention {search_term}: {e}_"

        def cell(value) -> str:
            """A value on one line, with any | escaped so it stays in its column."""
            return " ".join(str(value or "").split()).replace("|", "\\|")

        terms = report.get("data")
        others = [term for term in terms if isinstance(term, dict) and term.get("GUID")
                  and term["GUID"] not in shown] if isinstance(terms, list) else []
        if not others:
            return ""
        rows = [f"| {cell(term.get('Display Name'))} | {cell(term.get('Summary') or term.get('Description'))} |"
                for term in others]
        notes = [f"_{note}_" for note in report.get("notes") or []]
        return "\n".join(["", "", f"# Other terms that mention {search_term}", "",
                          "Search for one by name to see it in full.", "",
                          "| Term | Summary |", "| :--- | :--- |", *rows, "", *notes])
