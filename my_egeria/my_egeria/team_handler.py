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
   team, so they are deleted with it. A shared role is created the first time it is
   needed (shared_team_role).

   Joining a team is being appointed to one of its roles: the shared member role
   unless the user picks another. Leaving ends the user's appointments to the team's
   roles. A role that is also linked to something else is left alone, because ending
   that appointment would take away more than the team. Appointing someone twice, or
   ending an appointment they don't have, does nothing (confirmed against a live
   server).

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
from paging_support import by_unique_name, paged_rows, read_all, unique_refusal
from TeamScreen import TeamScreen, can_lead_team, leaves_no_leader, LEADER_ASSIGNMENT_TYPE, MEMBER_ROLE_QN
from TeamsScreen import TeamsScreen

TEAM_TYPE = "Team"
PERSON_TYPE = "Person"
ROLE_TYPE = "ActorRole"
# The assignment types of a team's two shared roles
TEAM_LEADER = LEADER_ASSIGNMENT_TYPE
TEAM_MEMBER = "Contributor"
# Each shared role's Egeria type, qualified name and display name, by assignment type
TEAM_ROLE_TYPES = {TEAM_LEADER: "TeamLeader", TEAM_MEMBER: "TeamMember"}
TEAM_ROLE_QN = {TEAM_LEADER: "TeamLeader::{team_qualified_name}", TEAM_MEMBER: MEMBER_ROLE_QN}
TEAM_ROLE_NAMES = {TEAM_LEADER: "Leader of {team_name}", TEAM_MEMBER: "Members of {team_name}"}
# The "Member Through" value of a person linked to a team directly, rather than through a role
MEMBER_DIRECT = "Direct"
# The "Through" value of a team the user's own profile is linked to directly
PROFILE_DIRECT = "Your profile"
END_LINK = {"class": "DeleteRelationshipRequestBody"}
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


def _scope_body(assignment_type: str) -> dict:
    """The body linking a role to a team with assignment_type."""
    return {"class": "NewRelationshipRequestBody",
            "properties": {"class": "AssignmentScopeProperties", "assignmentType": assignment_type}}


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
        client.link_assignment_scope(team_guid, role_guid, _scope_body(assignment_type))
    except PyegeriaException:
        try:
            client.delete_actor_role(role_guid)
        except PyegeriaException:
            pass
        raise
    return role_guid


def shared_team_role(client: Egeria, team_guid: str, team: dict, assignment_type: str) -> str | None:
    """The GUID of the team's shared leader or member role, creating the role if the team has none.

    team is the team as get_team returned it. A role that has the right qualified name but isn't linked to the
    team is linked to it. Returns None, having changed nothing, if Egeria can't say whether the role exists.
    """
    qualified_name = TEAM_ROLE_QN[assignment_type].format(team_qualified_name=team["qualifiedName"])
    for role in team["roles"]:
        if role["qualified_name"] == qualified_name:
            return role["guid"]
    existing = by_unique_name(client, qualified_name)
    if existing.found:
        client.link_assignment_scope(team_guid, existing.guid, _scope_body(assignment_type))
        return existing.guid
    if existing.answer != "absent":
        return None
    return create_team_role(client, team_guid, team["displayName"], team["qualifiedName"], assignment_type)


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
        "roles": [{"guid", "name", "qualified_name", "description", "type", "assignment_type", "team_role": True if
        anchored to the team, "also_for": [the name of everything else the role is linked to, ...],
        "holders": [(name, qualified name, GUID), ...]}, ...],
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
                "guid": guid, "name": _name(role), "qualified_name": properties.get("qualifiedName") or "",
                "description": properties.get("description") or "",
                "type": _type_name(role), "assignment_type": _assignment_type(link, role),
                "team_role": anchor.get("anchorGUID") == team_guid,
                "also_for": sorted(_name(scope) for scope in ((link.get("relatedElement") or {})
                                                              for link in role.get("assignmentScope") or [])
                                   if _guid(scope) != team_guid),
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

    # --- listing and finding -----------------------------------------------------

    def list_my_teams(self) -> list[tuple[str, str, str, str, str]] | None:
        """The teams the user belongs to, as (name, assignment types, through, description, GUID) rows in name
        order, or None if they could not be retrieved."""
        client = None
        try:
            client = self._team_client()
            profile = client.get_my_profile(output_format="JSON")
        except PyegeriaException as e:
            self.notify(f"Could not retrieve your teams: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        if not isinstance(profile, dict):
            return []

        # (link to the team, the role it is from or {} for the user's profile, how it is shown)
        links = [(link, {}, PROFILE_DIRECT) for link in profile.get("assignmentScope") or []]
        for role_link in profile.get("performsRoles") or []:
            role = role_link.get("relatedElement") or {}
            links += [(link, role, f"Role: {_name(role)}") for link in role_link.get("nestedElements") or []]
        teams: dict[str, dict] = {}
        for link, role, through in links:
            team = link.get("relatedElement") or {}
            if not _guid(team) or not _has_type(team, TEAM_TYPE):
                continue
            entry = teams.setdefault(_guid(team), {
                "name": _name(team), "description": (team.get("properties") or {}).get("description") or "",
                "types": [], "through": []})
            assignment_type = _assignment_type(link, role)
            if assignment_type and assignment_type not in entry["types"]:
                entry["types"].append(assignment_type)
            if through not in entry["through"]:
                entry["through"].append(through)
        return sorted(((t["name"], ", ".join(t["types"]), "; ".join(t["through"]), t["description"], guid)
                       for guid, t in teams.items()), key=lambda row: row[0].lower())

    def search_teams(self, search_string: str) -> list[tuple[str, str, str, str, str]] | None:
        """Teams with search_string anywhere in them, as (name, team type, description, qualified name, GUID)
        rows in name order, or None if the search could not be run."""
        client = None
        try:
            client = self._team_client()

            def fetch(start: int, size: int):
                """Read one page of teams matching the search."""
                return client.find_actor_profiles(search_string=search_string or "*", starts_with=False,
                                                  ignore_case=True, metadata_element_type=TEAM_TYPE,
                                                  output_format="JSON", graph_query_depth=0,
                                                  start_from=start, page_size=size)

            read = read_all(fetch, method="find_actor_profiles", client=client)
        except PyegeriaException as e:
            self.notify(f"Searching for teams failed: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        rows = []
        for team in read.items:
            if isinstance(team, dict):
                properties = team.get("properties") or {}
                rows.append((_name(team), properties.get("teamType") or _type_name(team),
                             properties.get("description") or "", properties.get("qualifiedName") or "", _guid(team)))
        return paged_rows(sorted(rows, key=lambda row: row[0].lower()), read, "teams")

    def show_teams(self, find: bool = False) -> None:
        """Open the Work with Teams screen, with the search focused for Find Team."""
        if not self.user_GUID:
            self.notify("Please wait for your profile to load before working with teams", timeout=5,
                        severity="warning")
            return
        my_teams = self.list_my_teams()
        if my_teams is not None:
            self.push_screen(TeamsScreen(my_teams, focus_search=find), callback=self.team_callback)

    # --- creating, joining and leaving ---------------------------------------------

    def create_team(self, name: str, description: str, team_type: str = "", identifier: str = "",
                    lead: bool = True) -> str | None:
        """Create a team and, if lead, make the user its leader.

        Returns the new team's GUID, or None if it could not be created. If only making the user its leader fails,
        the GUID is still returned, because the team exists.
        """
        client = None
        try:
            client = self._team_client()
            qualified_name = client.__create_qualified_name__("Team", name)
            existing = by_unique_name(client, qualified_name)
            if existing.found:
                self.notify(f"A team called {name} already exists - find it below to join it", timeout=10,
                            severity="warning")
                return None
            if existing.answer != "absent":
                self.notify(unique_refusal(f"a team called {name}", existing), timeout=10, severity="warning")
                return None
            properties = {"class": "TeamProperties", "typeName": TEAM_TYPE, "qualifiedName": qualified_name,
                          "displayName": name, "description": description}
            properties.update({key: value for key, value in (("teamType", team_type), ("identifier", identifier))
                               if value})
            team_guid = client.create_actor_profile(body={"class": "NewElementRequestBody", "isOwnAnchor": True,
                                                          "properties": properties})
            if not lead:
                self.notify(f"Team {name} created. It has no leader, so nobody can manage it from here", timeout=10)
                return team_guid
            try:
                role_guid = create_team_role(client, team_guid, name, qualified_name, TEAM_LEADER)
                client.link_person_role_to_profile(role_guid, self.user_GUID)
            except PyegeriaException as e:
                self.notify(f"Team {name} created, but making you its leader failed: {e}", timeout=10,
                            severity="warning")
                return team_guid
            self.teams_changed = True
            self.notify(f"Team {name} created, and you are its leader", timeout=10)
            return team_guid
        except PyegeriaException as e:
            self.notify(f"Creating the team failed: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()

    def join_team(self, team_guid: str, role_guid: str = "") -> bool:
        """Appoint the user to one of the team's roles or, with no role_guid, to its shared member role.
        Returns True on success."""
        team = self.get_team(team_guid)
        if team is None:
            return False
        role = next((r for r in team["roles"] if r["guid"] == role_guid), None)
        if role_guid and role is None:
            self.notify("That role is no longer linked to the team", timeout=10, severity="warning")
            return False
        client = None
        try:
            client = self._team_client()
            role_guid = role_guid or shared_team_role(client, team_guid, team, TEAM_MEMBER)
            if role_guid is None:
                self.notify("Joining the team failed: Egeria couldn't confirm whether it has a member role. "
                            "Nothing was changed; try again later.", timeout=10, severity="warning")
                return False
            client.link_person_role_to_profile(role_guid, self.user_GUID)
        except PyegeriaException as e:
            self.notify(f"Joining the team failed: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()
        self.teams_changed = True
        as_role = f" as {role['name']}" if role else ""
        self.notify(f"You have joined {team['displayName']}{as_role}", timeout=10)
        return True

    def leave_team(self, team_guid: str) -> bool:
        """End the user's part in the team, unless that would leave it with no leader. Returns True if anything
        was changed. A role that is also linked to something else is kept, and the user told."""
        team = self.get_team(team_guid)
        if team is None:
            return False
        name = team["displayName"] or "the team"
        if can_lead_team(team["members"], self.user_GUID) and leaves_no_leader(team["members"], self.user_GUID):
            self.notify(f"You are the only leader of {name}, so leaving would leave nobody to manage it. "
                        "Make someone else a leader first, or delete the team.", timeout=10, severity="warning")
            return False
        held = [role for role in team["roles"] if any(h[2] == self.user_GUID for h in role["holders"])]
        kept = [role for role in held if role["also_for"]]
        direct = any(row[4] == self.user_GUID and MEMBER_DIRECT in row[2].split("; ") for row in team["members"])
        changed, client = False, None
        try:
            client = self._team_client()
            for role in held:
                if not role["also_for"]:
                    client.detach_person_role_from_profile(role["guid"], self.user_GUID, END_LINK)
                    changed = True
            if direct:
                client.detach_assignment_scope(team_guid, self.user_GUID, END_LINK)
                changed = True
        except PyegeriaException as e:
            self.notify(f"Leaving {name} failed: {e}", timeout=10, severity="error")
        else:
            if kept:
                roles = "; ".join(f"{role['name']} (also for {', '.join(role['also_for'])})" for role in kept)
                self.notify(f"You still belong to {name} through {roles}. Leaving would end more than your part in "
                            "this team, so that role was kept.", timeout=15, severity="warning")
            elif changed:
                self.notify(f"You have left {name}", timeout=10)
            else:
                self.notify(f"You hold no role in {name} that could be ended", timeout=10, severity="warning")
        finally:
            if client:
                client.close_session()
        self.teams_changed = changed or getattr(self, "teams_changed", False)
        return changed

    # --- opening a team ----------------------------------------------------------

    def open_team_row(self, table, row_key) -> None:
        """Open the team in a main-screen Teams row: (assignment type, name, description, GUID)."""
        try:
            _, name, _, guid = table.get_row(row_key)
        except Exception:
            # The row has gone, or is a message rather than a team
            return
        if guid:
            self.push_screen(TeamScreen(guid, name), callback=self.team_callback)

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
        self.push_screen(TeamScreen(_guid(teams[0]), _name(teams[0])), callback=self.team_callback)

    def team_callback(self, result: Any) -> None:
        """Called when a team screen opened from the main screen closes; refreshes the main screen if the user's
        teams changed."""
        if getattr(self, "teams_changed", False):
            self.teams_changed = False
            self.call_later(self.action_refresh)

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
