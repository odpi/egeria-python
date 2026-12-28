"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides the Team Roles screen for My Profile: the roles linked to a team
   and the people who hold each one, and - for the team's leaders - creating, editing
   and deleting the team's named roles and appointing people to them.

   It is the Project Roles screen with a team's roles. A team's roles are those anchored
   to it and its shared leader and member roles, which in the sample data aren't
   anchored. Every team needs its shared roles, so they can't be deleted, and the
   assignment type of their holders can't be changed.

   Author: Peter Coldicott
"""
from ProjectRolesScreen import ProjectRoleFormScreen, ProjectRolesScreen


class TeamRolesScreen(ProjectRolesScreen):
    """The roles linked to a team, and the people holding the highlighted one.

    The Egeria work is done by the app's TeamsMixin (get_team, create_named_role, update_named_role,
    remove_named_role, appoint_to_team_role, end_team_appointment), which also checks that the user leads the team
    and that it keeps a leader; this screen only drives it.

    Dismisses with 200 to go back to the team, or 210 to go on to the main screen. changed is True once any role
    or appointment has been changed.
    """

    OWNER = "team"
    AREA = "Teams"
    LEADER_TYPES = ["Leader"]
    ROLE_TYPES = ["Contributor", "Leader"]

    def __init__(self, team_guid: str, team: dict, can_edit: bool, role_guid: str = "", *args, **kwargs):
        """Store the team, as get_team returned it, whether the user leads it, and the role to highlight first."""
        super().__init__(team_guid, team["displayName"], can_edit, team["members"], *args, id="team_roles_screen",
                         **kwargs)
        self.team: dict | None = team
        self.first_role = role_guid

    def _load_roles(self, keep: str | None = None) -> None:
        """Fill the roles table, starting on the role the screen was opened for."""
        super()._load_roles(keep or self.first_role)
        self.first_role = ""

    def _read_members(self) -> None:
        """Read the team again, with its members and roles. The user may have ended their own lead, so offer the
        leaders' buttons only if they still lead it."""
        self.team = self.app.get_team(self.project_guid)
        if self.team is not None:
            self.members = self.team["members"]
            self.can_edit = self.app.leads_team(self.team)
            for buttons in ("#project_roles_buttons", "#role_holders_buttons"):
                self.query_one(buttons).display = self.can_edit

    def _read_roles(self) -> list[dict] | None:
        """The roles read with the team, or None if it couldn't be read."""
        return None if self.team is None else self.team["roles"]

    def _is_own(self, role: dict) -> bool:
        """True for a role anchored to the team, and for its shared roles even if they aren't."""
        return role["team_role"] or role["shared"]

    def _leaves_no_leader(self, role: dict, holders_losing: list[str] | None = None) -> bool:
        """True if the holders losing the role (all of them when None) would leave no leader."""
        return self.team is not None and self.app.team_loses_lead(self.team, role, holders_losing)

    def _role_form(self, role: dict | None = None) -> ProjectRoleFormScreen:
        """The role form, offering only the current assignment type for a shared role."""
        types = [role["assignment_type"]] if role and role["shared"] else self.ROLE_TYPES
        return ProjectRoleFormScreen(self.project_name, role, assignment_types=types, area=self.AREA)

    def action_delete_role(self) -> None:
        """Delete the highlighted role, or remove one that belongs to other work, after confirmation; not a shared
        role, which the team needs."""
        role = self._selected_role()
        if self.can_edit and role and role["shared"]:
            self.notify(f"{role['name']} is one of the team's two shared roles, so it can't be deleted. You can end "
                        "its holders' appointments instead.", timeout=10, severity="warning")
            return
        super().action_delete_role()

    def _create(self, name: str, description: str, assignment_type: str) -> str | None:
        """Create a named role in the team."""
        return self.app.create_named_role(self.project_guid, name, description, assignment_type)

    def _update(self, role: dict, name: str, description: str, assignment_type: str) -> bool:
        """Change one of the team's roles."""
        return self.app.update_named_role(self.project_guid, role["guid"], name, description, assignment_type)

    def _delete(self, role: dict) -> bool:
        """Delete a named role, or unlink one that belongs to other work."""
        return self.app.remove_named_role(self.project_guid, role["guid"])

    def _appoint(self, role: dict, person_guid: str, person_name: str) -> bool:
        """Appoint a person to one of the team's roles."""
        return self.app.appoint_to_team_role(self.project_guid, role["guid"], person_guid, person_name)

    def _end(self, role: dict, person_guid: str, person_name: str) -> bool:
        """End a person's appointment to one of the team's roles."""
        return self.app.end_team_appointment(self.project_guid, role["guid"], person_guid, person_name)
