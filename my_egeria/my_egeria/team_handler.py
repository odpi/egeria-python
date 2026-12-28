"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   Teams handler mixin for My Profile Textual App.

   A person belongs to a team through a role: a PersonRole they are appointed to
   (PersonRoleAppointment), which is linked to the team by an AssignmentScope
   relationship whose assignmentType says how its holders take part
   (https://egeria-project.org/types/1/0115-Teams/). A person can also be linked to
   a team directly, as they can to a project, but Egeria then leaves the team out of
   their profile (confirmed against a live server), so the app always uses roles.

   A team has one shared role for its leaders and one for its members, however many
   people hold them. Their qualified names are TEAM_ROLE_QN, the names the Coco
   Pharmaceuticals sample teams use. The roles the app creates are anchored to the
   team, so they are deleted with it.

   Egeria lets any user change a team, so leaders-only actions are checked here
   (can_lead_team).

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

from pyegeria import Egeria, PyegeriaException
from TeamScreen import TeamScreen, can_lead_team

TEAM_TYPE = "Team"
PERSON_TYPE = "Person"
ROLE_TYPE = "ActorRole"
# The assignment types of a team's two shared roles
TEAM_LEADER = "Leader"
TEAM_MEMBER = "Contributor"
# Each shared role's Egeria type, qualified name and display name, by assignment type
TEAM_ROLE_TYPES = {TEAM_LEADER: "TeamLeader", TEAM_MEMBER: "TeamMember"}
TEAM_ROLE_QN = {TEAM_LEADER: "TeamLeader::{team_qualified_name}", TEAM_MEMBER: "TeamMembers::{team_qualified_name}"}
TEAM_ROLE_NAMES = {TEAM_LEADER: "Leader of {team_name}", TEAM_MEMBER: "Members of {team_name}"}
# The "Member Through" value of a person linked to a team directly, rather than through a role
MEMBER_DIRECT = "Direct"
TEAM_DETAIL_KEYS = ("displayName", "description", "identifier", "teamType", "qualifiedName")


def _has_type(element: dict, type_name: str) -> bool:
    """True if the element is of the named type, or any of its subtypes."""
    element_type = (element.get("elementHeader") or {}).get("type") or {}
    return type_name == element_type.get("typeName") or type_name in (element_type.get("superTypeNames") or [])


def _type_name(element: dict) -> str:
    """The type name from an element's header, or "" if it has none."""
    return ((element.get("elementHeader") or {}).get("type") or {}).get("typeName") or ""


def _guid(element: dict) -> str:
    """The GUID from an element's header, or "" if it has none."""
    return (element.get("elementHeader") or {}).get("guid") or ""


def _name(element: dict) -> str:
    """An element's display name, else its full name or qualified name (the sample team roles have only that)."""
    properties = element.get("properties") or {}
    return properties.get("displayName") or properties.get("fullName") or properties.get("qualifiedName") or ""


def _assignment_type(link: dict, role: dict) -> str:
    """How a role's holders take part in the team: the link's assignmentType or, if it has none, the one its
    role type implies (Add Team used to create TeamMember roles without one)."""
    assignment_type = (link.get("relationshipProperties") or {}).get("assignmentType")
    if assignment_type:
        return assignment_type
    return next((kind for kind, role_type in TEAM_ROLE_TYPES.items() if _type_name(role) == role_type), "")


def create_team_role(client: Egeria, team_guid: str, team_name: str, team_qualified_name: str,
                     assignment_type: str) -> str:
    """Create a team's shared leader (TEAM_LEADER) or member (TEAM_MEMBER) role, anchored to the team and linked
    to it, and return its GUID. If it can't be linked it is deleted again, and the error raised."""
    role_guid = client.create_actor_role(body={
        "class": "NewElementRequestBody", "anchorGUID": team_guid, "isOwnAnchor": False,
        "properties": {"class": "PersonRoleProperties", "typeName": TEAM_ROLE_TYPES[assignment_type],
                       "qualifiedName": TEAM_ROLE_QN[assignment_type].format(team_qualified_name=team_qualified_name),
                       "displayName": TEAM_ROLE_NAMES[assignment_type].format(team_name=team_name)}})
    try:
        client.link_assignment_scope(team_guid, role_guid, {
            "class": "NewRelationshipRequestBody",
            "properties": {"class": "AssignmentScopeProperties", "assignmentType": assignment_type}})
    except PyegeriaException:
        try:
            client.delete_actor_role(role_guid)
        except PyegeriaException:
            pass
        raise
    return role_guid


class TeamsMixin:
    """Mixin class providing the Teams feature for MyProfileApp."""

    def _team_client(self) -> Egeria:
        """An Egeria client for the app's user, with a bearer token already created; callers close its session."""
        client = Egeria(view_server=self.view_server, platform_url=self.platform_url,
                        user_id=self.user_name, user_pwd=self.user_password)
        client.create_egeria_bearer_token(self.user_name, self.user_password)
        return client

    def get_team(self, team_guid: str) -> dict | None:
        """The team with its roles and members, or None if it could not be retrieved.

        Returns {each of TEAM_DETAIL_KEYS ("" when not set), "type": Team or a subtype, "properties": every
        property Egeria returned, "super_team": the parent team's name or "", "sub_teams": [name, ...],
        "roles": [{"guid", "name", "description", "type", "assignment_type", "team_role": True if anchored to
        the team, "holders": [(name, qualified name, GUID), ...]}, ...],
        "members": [(name, assignment types, member through, qualified name, GUID), ...],
        "complete": False if a role could not be read, so members may be missing}, with lists in name order.
        A person who belongs in several ways is one members row.
        """
        client = None
        try:
            client = self._team_client()
            team = client.get_actor_profile_by_guid(team_guid, output_format="JSON", graph_query_depth=1)
            if not isinstance(team, dict):
                self.notify("Could not retrieve the team: Egeria didn't return it", timeout=10, severity="error")
                return None
            roles, direct, complete = self._read_team_actors(client, team_guid, team)
        except PyegeriaException as e:
            self.notify(f"Could not retrieve the team: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()

        properties = team.get("properties") or {}
        details: dict[str, Any] = {key: properties.get(key) or "" for key in TEAM_DETAIL_KEYS}
        details.update(
            type=_type_name(team) or TEAM_TYPE, properties=dict(properties),
            super_team=_name((team.get("superTeam") or {}).get("relatedElement") or {}),
            sub_teams=sorted((_name(link.get("relatedElement") or {}) for link in team.get("subTeams") or []),
                             key=str.lower),
            roles=roles, members=self._team_members(roles, direct), complete=complete)
        return details

    def _read_team_actors(self, client: Egeria, team_guid: str, team: dict) -> tuple[list[dict], list[tuple], bool]:
        """(the team's roles with their holders, its directly linked people as (holder, assignment type), whether
        every role could be read). Warns the user about roles that couldn't be."""
        roles: dict[str, dict] = {}
        direct: list[tuple] = []
        unread = []
        for link in team.get("assignedActors") or []:
            actor = link.get("relatedElement") or {}
            guid = _guid(actor)
            if not guid or guid in roles:
                continue
            if _has_type(actor, PERSON_TYPE):
                direct.append((self._holder(actor), (link.get("relationshipProperties") or {}).get("assignmentType") or ""))
                continue
            if not _has_type(actor, ROLE_TYPE):
                continue
            try:
                role = client.get_actor_role_by_guid(guid, output_format="JSON", graph_query_depth=1)
            except PyegeriaException:
                role = None
            if not isinstance(role, dict):
                unread.append(_name(actor))
                role = {**actor, "rolePerformers": []}
            properties = role.get("properties") or {}
            anchor = ((role.get("elementHeader") or {}).get("anchor") or {}).get("classificationProperties") or {}
            people = [performer.get("relatedElement") or {} for performer in role.get("rolePerformers") or []]
            roles[guid] = {
                "guid": guid, "name": _name(role), "description": properties.get("description") or "",
                "type": _type_name(role), "assignment_type": _assignment_type(link, role),
                "team_role": anchor.get("anchorGUID") == team_guid,
                "holders": sorted((self._holder(p) for p in people if _guid(p) and _has_type(p, PERSON_TYPE)),
                                  key=lambda h: h[0].lower()),
            }
        if unread:
            self.notify(f"Could not read who holds {', '.join(unread)}, so some members may be missing",
                        timeout=10, severity="warning")
        return sorted(roles.values(), key=lambda r: r["name"].lower()), direct, not unread

    @staticmethod
    def _holder(person: dict) -> tuple[str, str, str]:
        """A person as (name, qualified name, GUID)."""
        return _name(person), (person.get("properties") or {}).get("qualifiedName") or "", _guid(person)

    @staticmethod
    def _team_members(roles: list[dict], direct: list[tuple]) -> list[tuple[str, str, str, str, str]]:
        """One (name, assignment types, member through, qualified name, GUID) row per person, in name order.
        A person's leading role is listed before their others."""
        links = [(holder, assignment_type, MEMBER_DIRECT) for holder, assignment_type in direct]
        links += [(holder, role["assignment_type"], f"Role: {role['name']}")
                  for role in sorted(roles, key=lambda r: r["assignment_type"] != TEAM_LEADER)
                  for holder in role["holders"]]
        people: dict[str, dict] = {}
        for (name, qualified_name, guid), assignment_type, through in links:
            person = people.setdefault(guid, {"name": name, "qualified_name": qualified_name, "types": [], "through": []})
            if assignment_type and assignment_type not in person["types"]:
                person["types"].append(assignment_type)
            if through not in person["through"]:
                person["through"].append(through)
        return sorted(((p["name"], ", ".join(p["types"]), "; ".join(p["through"]), p["qualified_name"], guid)
                       for guid, p in people.items()), key=lambda row: row[0].lower())

    # --- opening a team ----------------------------------------------------------

    def open_team_row(self, table, row_key) -> None:
        """Open the team in a main-screen Teams row: (assignment type, name, description, GUID)."""
        try:
            _, name, _, guid = table.get_row(row_key)
        except Exception:
            # The row has gone, or is a message rather than a team
            return
        if guid:
            self.push_screen(TeamScreen(guid, name))

    def open_team_for_role(self, role_guid: str, role_name: str) -> None:
        """Open the team a role is linked to, or tell the user it isn't linked to one."""
        client = None
        try:
            client = self._team_client()
            role = client.get_actor_role_by_guid(role_guid, output_format="JSON", graph_query_depth=1)
        except PyegeriaException as e:
            self.notify(f"Could not retrieve the team for {role_name}: {e}", timeout=10, severity="error")
            return
        finally:
            if client:
                client.close_session()
        scopes = [link.get("relatedElement") or {}
                  for link in (role.get("assignmentScope") or [] if isinstance(role, dict) else [])]
        teams = sorted((scope for scope in scopes if _has_type(scope, TEAM_TYPE) and _guid(scope)),
                       key=lambda team: _name(team).lower())
        if not teams:
            self.notify(f"'{role_name}' is not a team role, so there is no team to show. "
                        "Select a role that is linked to a team.", timeout=5, severity="warning")
            return
        if len(teams) > 1:
            self.notify(f"{role_name} is also linked to: {', '.join(_name(team) for team in teams[1:])}", timeout=10)
        self.push_screen(TeamScreen(_guid(teams[0]), _name(teams[0])))

    def may_delete_team(self, team_guid: str) -> bool:
        """True if the user leads the team; otherwise tells them why they can't delete it."""
        team = self.get_team(team_guid)
        if team is None:
            return False
        if can_lead_team(team["members"], self.user_GUID):
            return True
        self.notify(f"Only a leader of {team['displayName'] or 'this team'} can delete it", timeout=10,
                    severity="warning")
        return False
