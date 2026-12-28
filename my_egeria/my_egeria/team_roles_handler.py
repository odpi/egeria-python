"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   Team and Roles search and term details handler mixin for My Profile Textual App.

   Author: Peter Coldicott
"""

import sys
from pathlib import Path
from typing import Any

# Ensure project root is on sys.path
root_path = Path(__file__).resolve().parents[2]
if str(root_path) not in sys.path:
    sys.path.append(str(root_path))

current_dir = Path(__file__).resolve().parent
if str(current_dir) not in sys.path:
    sys.path.append(str(current_dir))

from textual.widgets import DataTable, Static
from textual.containers import ScrollableContainer
from pyegeria import exec_report_spec, PyegeriaException, print_basic_exception, load_app_config, settings
from StatusScreen import StatusScreen
from paging_support import report_empty_words


class TeamRolesMixin:
    """Mixin class providing Team and Roles interactions for MyProfileApp."""

    def __init__(self, *args, **kwargs) -> None:
        """Initialise the mixin, filling in the Egeria user and server settings from the app config if not already set."""
        try:
            super().__init__(*args, **kwargs)
        except Exception:
            pass
        load_app_config()
        app_config = settings.Environment
        app_user = settings.User_Profile
        if not hasattr(self, "user_name") or not self.user_name:
            self.user_name = app_user.user_name or "garygeeke"
            self.user_password = app_user.user_pwd or "secret"
            self.view_server = app_config.egeria_view_server or "qs-view-server"
            self.platform_url = app_config.egeria_platform_url or "https://127.0.0.1:9443"

    def handle_roles_table_row_selection(self, event: DataTable.RowSelected) -> None:
        """Open the team that the selected role is linked to.

        Called from MyProfileApp's roles_table RowSelected handler. The team is found from the role's
        AssignmentScope link rather than its name, so it works whatever the role is called.
        """
        role_name, _, _, role_guid = event.data_table.get_row(event.row_key)
        if role_guid:
            self.open_team_for_role(role_guid, role_name)

    def find_team_members(self, role_name: str) -> list[Any]:
        """Common routine for finding team members given a role name.

        Extracts the Department::nnn from the name to use as the search key.
        """
        selected_role_name = role_name
        team_members_list: list = []
        self.team_members = []

        search_key_parts = selected_role_name.split("::")
        role_search_key = "::".join(search_key_parts[1:])
        # self.log(f"Role search key: {role_search_key}")
        try:
            team_member_data: dict = exec_report_spec(
                format_set_name="Team-Members",
                output_format="DICT",
                params={"search_string": role_search_key},
                view_server=self.view_server,
                view_url=self.platform_url,
                user=self.user_name,
                user_pass=self.user_password,
            )
        except PyegeriaException as e:
            print_basic_exception(e)
            # self.log(f"Error retrieving team members: {e!s}")
            self.notify(f"Could not retrieve the team members from Egeria: {e!s}", timeout=20, severity="error")
            return [[], None, None, None, None]

        # self.log(f"team_member_data: {team_member_data}")
        if team_member_data.get("kind") != "empty":
            team_members_data_struct = team_member_data.get("data") or []
            # self.log(f"team members data extracted: {team_members_data_struct}")
        else:
            # self.log(f"No team members found for role: {role_search_key}")
            error_category = "Team Members"
            error_message = report_empty_words("team members", team_member_data)
            # self.log(f"Error retrieving team members: {error_category}, {error_message}")
            self.push_screen(StatusScreen(f"{error_category}: {error_message}"), callback=self.status_callback)
            return [[], None, None, None, None]

        team_members_list.clear()
        team_display_name: str = ""
        team_qualified_name: str = ""
        team_category: str = ""
        team_description: str = ""
        for team_member in team_members_data_struct:
            team_display_name = team_member.get("Display Name", "")
            team_qualified_name = team_member.get("Qualified Name", "")
            team_category = team_member.get("Category", "")
            team_description = team_member.get("Description", "")
            team_member_structure: list[dict] = team_member.get("Members", [])

            if team_member_structure is not None:
                for entry in team_member_structure:
                    team_members_list.append(entry)

        if not team_members_list and not team_display_name:
            error_category = "Team Member Details"
            error_message = "No team member details found"
            # self.log(f"Error retrieving team member details: {error_category}, {error_message}")
            self.push_screen(StatusScreen(f"{error_category}: {error_message}"), callback=self.status_callback)
            return [[], None, None, None, None]

        return [team_members_list, team_display_name, team_qualified_name, team_category, team_description]

    def my_team_callback(self, status: Any) -> None:
        """Called when the My Team screen is dismissed; returns to the main screen whatever the status."""
        # self.log(f"Callback received with status: {status}")
        if status == 200:
            pass
            # self.log("MyTeam screen completed successfully")
        else:
            pass
            # self.log(f"Error in MyTeam screen: {status}")
        self._show_main_screen()

    def search_for_term_callback(self, status: Any) -> None:
        """Called when the Search for Term screen is dismissed.

        200 returns to the main screen, 201 reopens Shop for Data (reloading its tables),
        anything else shows an error status screen.
        """
        # self.log(f"Callback received with status: {status}")
        if status == 200:
            # self.log("Search for term screen completed successfully")
            self._show_main_screen()
        elif status == 201:
            # self.log("Search for term: back to Shop for Data")
            # Reopen through the handler so the catalog tables are reloaded, not left empty
            self.call_later(self.handle_shop_for_data_option)
        else:
            # self.log(f"Error in Search for term screen: {status}")
            error_category = "Search for Term"
            error_message = "Error retrieving Term details"
            # self.log(f"Error retrieving team member details: {error_category}, {error_message}")
            self.push_screen(StatusScreen(f"{error_category}: {error_message}"), callback=self.status_callback)

    def display_glossary_term_details(self, term: str) -> int:
        """Displays the details of a GlossaryTerm item."""
        self.target_term = term
        try:
            self.term_details = exec_report_spec(
                format_set_name="Glossary-Terms",
                output_format="JSON",
                params={"search_string": self.target_term, "filter_string": self.target_term,
                        "graph_query_depth": 0},  # term properties only
                view_server=self.view_server,
                view_url=self.platform_url,
                user=self.user_name,
                user_pass=self.user_password,
            )
        except PyegeriaException as e:
            print_basic_exception(e)
            # self.log(f"Error retrieving term details: {e!s}")
            self.exit(440)
            return 440

        # self.log(f"term_details: {self.term_details}")
        if not self.term_details:
            error_category = "Glossary Term Details"
            error_message = "No glossary term details found"
            # self.log(f"Error retrieving glossary term details: {error_category}, {error_message}")
            self.push_screen(StatusScreen(f"{error_category}: {error_message}"), callback=self.status_callback)
            return 440
        elif self.term_details.get("kind") == "empty":
            # self.log(f"No glossary term details found for qualified name: {self.target_term}")
            error_category = "Glossary Term Details"
            error_message = report_empty_words("glossary term details", self.term_details)
            # self.log(f"Error retrieving glossary term details: {error_category}, {error_message}")
            self.push_screen(StatusScreen(f"{error_category}: {error_message}"), callback=self.status_callback)
            return 440

        self.term_details_data = self.term_details.get("data")

        if not self.term_details_data:
            error_category = "Glossary Term Details"
            error_message = "No glossary term details found or the data dict entry is missing"
            # self.log(f"Error retrieving glossary term details: {error_category}, {error_message}")
            self.push_screen(StatusScreen(f"{error_category}: {error_message}"), callback=self.status_callback)
            return 440
        else:
            self.term_details_container: ScrollableContainer = self.screen.query_one(DataTable)
            if isinstance(self.term_details_data, dict):
                for data_item_key, data_item_value in self.term_details_data.items():
                    self.term_details_container.mount(Static(f"Field: {data_item_key}, Value: {data_item_value}"))
        return 200
