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

   A team's leaders edit its details and manage its members: adding someone appoints
   them to the shared leader or member role, changing their part moves them from one
   to the other, and removing them ends their appointments, as leaving does.

   Leaders also manage the team's named roles, such as "Release Manager". These are
   anchored to the team and linked to it like the shared ones, and their assignment
   type says whether their holders lead the team too. A team keeps both shared roles
   for as long as it exists.

   Deleting a team deletes the roles anchored to it. The sample teams' shared roles
   aren't, so delete_team deletes those itself. Left behind, they would stay in their
   holders' profiles, and a new team with the same name couldn't have its own (both
   confirmed against a live server).

   Teams form a hierarchy through TeamStructure relationships. A team is meant to be
   part of only one other. Egeria accepts a second parent, though, and then shows only
   the newer one: the old link stays, and reappears if the newer one is removed. So
   link_sub_team removes the old link itself.
   Egeria also accepts a loop, such as a team being part of its own sub-team, so
   check_sub_team refuses those (all confirmed against a live server).

   A team has a blog and comments like a project's, read and written by the same
   ProjectsMixin methods. Anyone can read them and add to them. Egeria deletes them
   with the team (confirmed against a live server).

   Egeria lets any user change a team, so each leaders-only action reads the team
   again and checks that the user leads it (_team_to_manage).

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
# The qualified name of a named role: one the team's leaders create
NAMED_ROLE_QN = "PersonRole::{team_guid}::{role_name}"
TEAM_ROLE_NAMES = {TEAM_LEADER: "Leader of {team_name}", TEAM_MEMBER: "Members of {team_name}"}
# The "Member Through" value of a person linked to a team directly, rather than through a role
MEMBER_DIRECT = "Direct"
# The "Through" value of a team the user's own profile is linked to directly
PROFILE_DIRECT = "Your profile"
END_LINK = {"class": "DeleteRelationshipRequestBody"}
EDITABLE_KEYS = ("displayName", "description", "identifier", "teamType")
TEAM_DETAIL_KEYS = EDITABLE_KEYS + ("qualifiedName",)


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


def _is_shared_role(qualified_name: str, team_qualified_name: str) -> bool:
    """True if qualified_name is that of the team's shared leader or member role."""
    return qualified_name in [pattern.format(team_qualified_name=team_qualified_name)
                              for pattern in TEAM_ROLE_QN.values()]


def _scope_body(assignment_type: str) -> dict:
    """The body linking a role to a team with assignment_type."""
    return {"class": "NewRelationshipRequestBody",
            "properties": {"class": "AssignmentScopeProperties", "assignmentType": assignment_type}}


def create_team_role(client: Egeria, team_guid: str, team_name: str, team_qualified_name: str,
                     assignment_type: str) -> str:
    """Create a team's shared leader (TEAM_LEADER) or member (TEAM_MEMBER) role, and return its GUID
    (see _create_linked_role)."""
    return _create_linked_role(client, team_guid, assignment_type, {
        "typeName": TEAM_ROLE_TYPES[assignment_type],
        "qualifiedName": TEAM_ROLE_QN[assignment_type].format(team_qualified_name=team_qualified_name),
        "displayName": TEAM_ROLE_NAMES[assignment_type].format(team_name=team_name)})


def _create_linked_role(client: Egeria, team_guid: str, assignment_type: str, properties: dict) -> str:
    """Create a role anchored to the team and linked to it, and return its GUID. If it can't be linked it is
    deleted again, and the error raised."""
    role_guid = client.create_actor_role(body={
        "class": "NewElementRequestBody", "anchorGUID": team_guid, "isOwnAnchor": False,
        "properties": {"class": "PersonRoleProperties", **properties}})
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
        anchored to the team, "shared": True for its shared leader and member roles, "also_for": [the name of everything else the role is linked to, ...],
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
                "shared": _is_shared_role(properties.get("qualifiedName") or "",
                                          (team.get("properties") or {}).get("qualifiedName") or ""),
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
        """End the user's part in the team. Returns True if anything was changed (see _end_membership)."""
        team = self.get_team(team_guid)
        return team is not None and self._end_membership(team_guid, team, self.user_GUID, "")

    def _end_membership(self, team_guid: str, team: dict, person_guid: str, person_name: str) -> bool:
        """End a person's part in the team, unless that would leave it with no leader. Returns True if anything
        was changed. A role that is also linked to something else is kept, and the user told.
        person_name is "" for the user leaving the team themselves."""
        name = team["displayName"] or "the team"
        if self._is_last_leader(team, person_guid, person_name):
            return False
        held = [role for role in team["roles"] if any(h[2] == person_guid for h in role["holders"])]
        kept = [role for role in held if role["also_for"]]
        changed, client = False, None
        try:
            client = self._team_client()
            for role in held:
                if not role["also_for"]:
                    client.detach_person_role_from_profile(role["guid"], person_guid, END_LINK)
                    changed = True
            if self._is_direct(team, person_guid):
                client.detach_assignment_scope(team_guid, person_guid, END_LINK)
                changed = True
        except PyegeriaException as e:
            doing = f"Removing {person_name} from" if person_name else "Leaving"
            self.notify(f"{doing} {name} failed: {e}", timeout=10, severity="error")
        else:
            if kept:
                roles = "; ".join(f"{role['name']} (also for {', '.join(role['also_for'])})" for role in kept)
                who = f"{person_name} still belongs" if person_name else "You still belong"
                self.notify(f"{who} to {name} through {roles}. Ending that would take away more than this team, "
                            "so it was kept.", timeout=15, severity="warning")
            elif changed:
                self.notify(f"{person_name} has been removed from {name}" if person_name else f"You have left {name}",
                            timeout=10)
            else:
                self.notify(f"{person_name or 'You'} had no role in {name} to end", timeout=10, severity="warning")
        finally:
            if client:
                client.close_session()
        if changed and person_guid == self.user_GUID:
            self.teams_changed = True
        return changed

    def _is_last_leader(self, team: dict, person_guid: str, person_name: str = "") -> bool:
        """True, having told the user, if the person is the team's only leader.
        person_name is "" for the user themselves."""
        if not can_lead_team(team["members"], person_guid) or not leaves_no_leader(team["members"], person_guid):
            return False
        who = f"{person_name} is" if person_name else "You are"
        self.notify(f"{who} the only leader of {team['displayName'] or 'the team'}, so nobody would be left to manage "
                    "it. Make someone else a leader first, or delete the team.", timeout=10, severity="warning")
        return True

    @staticmethod
    def _is_direct(team: dict, person_guid: str) -> bool:
        """True if the person is linked to the team directly, whether or not they also hold a role in it."""
        return any(row[4] == person_guid and MEMBER_DIRECT in row[2].split("; ") for row in team["members"])

    # --- its blog and comments (ProjectsMixin does the work) --------------------------

    def get_team_blog_posts(self, team_guid: str) -> list[tuple[str, str, str, str, str]] | None:
        """The newest posts on the team's blog, as get_project_blog_posts returns them."""
        return self.get_project_blog_posts(team_guid, kind="team")

    def add_team_blog_post(self, team_guid: str, team_name: str, title: str, text: str) -> bool:
        """Post to the team's blog, creating the blog if it doesn't exist yet. Returns True on success."""
        return self.add_project_blog_post(team_guid, team_name, title, text, kind="team")

    def get_team_comments(self, team_guid: str) -> list[tuple[str, str, str, str, str]] | None:
        """The comments on the team, newest first, as get_project_comments returns them."""
        return self.get_project_comments(team_guid, kind="team")

    # --- managing a team (its leaders only) ----------------------------------------

    def _team_to_manage(self, team_guid: str, doing: str) -> dict | None:
        """The team, freshly read, if the user leads it; otherwise None, having told them why not.
        doing completes "Only a leader of <team> can ..."."""
        team = self.get_team(team_guid)
        if team is None:
            return None
        if can_lead_team(team["members"], self.user_GUID):
            return team
        self.notify(f"Only a leader of {team['displayName'] or 'this team'} can {doing}", timeout=10,
                    severity="warning")
        return None

    def leads_team(self, team: dict) -> bool:
        """True if the user leads the team, given as get_team returned it."""
        return can_lead_team(team["members"], self.user_GUID)

    def delete_team(self, team_guid: str) -> bool:
        """Delete the team and its roles, for its leaders only. Returns True if the team was deleted.

        Egeria deletes the roles anchored to it. Its shared roles are deleted here if they aren't anchored to it,
        unless they are linked to something else too. Sub-teams stay.
        """
        team = self._team_to_manage(team_guid, "delete it")
        if team is None:
            return False
        name, kept = team["displayName"] or "The team", []
        client = None
        try:
            client = self._team_client()
            client.delete_actor_profile(team_guid)
            for role in team["roles"]:
                if role["shared"] and not role["team_role"] and not role["also_for"]:
                    try:
                        client.delete_actor_role(role["guid"])
                    except PyegeriaException:
                        kept.append(role["name"])
        except PyegeriaException as e:
            self.notify(f"Deleting {name} failed: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()
        self.teams_changed = True
        if kept:
            self.notify(f"{name} has been deleted, but not its roles {', '.join(kept)}", timeout=10,
                        severity="warning")
        else:
            self.notify(f"{name} has been deleted", timeout=10)
        return True

    def update_team(self, team_guid: str, changes: dict) -> bool:
        """Change the team's details: changes maps EDITABLE_KEYS to new values, "" to clear one.

        Egeria leaves alone any property a merge update doesn't mention, so clearing one needs a full replace that
        resends the rest. Renaming the team also renames the shared roles that are named after it.
        Returns True if the team was updated.
        """
        team = self._team_to_manage(team_guid, "edit it")
        if team is None:
            return False
        changes = {key: value for key, value in changes.items() if key in EDITABLE_KEYS and value != team[key]}
        if not changes:
            self.notify("Nothing was changed", timeout=5)
            return False
        merge = all(changes.values())
        properties = {**({} if merge else team["properties"]), **changes,
                      "class": team["properties"].get("class") or "TeamProperties",
                      "typeName": team["type"], "qualifiedName": team["qualifiedName"]}
        client = None
        try:
            client = self._team_client()
            client.update_actor_profile(team_guid, {
                "class": "UpdateElementRequestBody", "mergeUpdate": merge,
                "properties": {key: value for key, value in properties.items() if value != ""}})
            self.teams_changed = True
            if changes.get("displayName"):
                self._rename_team_roles(client, team, changes["displayName"])
        except PyegeriaException as e:
            self.notify(f"Updating {team['displayName']} failed: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()
        self.notify(f"{changes.get('displayName') or team['displayName']} has been updated", timeout=10)
        return True

    def _rename_team_roles(self, client: Egeria, team: dict, new_name: str) -> None:
        """Rename the team's shared roles that still have the name the app gave them. The team has already been
        renamed, so a failure is only a warning."""
        for role in team["roles"]:
            pattern = TEAM_ROLE_NAMES.get(role["assignment_type"])
            if not role["team_role"] or not pattern or role["name"] != pattern.format(team_name=team["displayName"]):
                continue
            try:
                client.update_actor_role(role["guid"], {
                    "class": "UpdateElementRequestBody", "mergeUpdate": True,
                    "properties": {"class": "PersonRoleProperties", "typeName": role["type"],
                                   "displayName": pattern.format(team_name=new_name)}})
            except PyegeriaException as e:
                self.notify(f"The team was renamed, but its role {role['name']} was not: {e}", timeout=10,
                            severity="warning")

    def set_team_member(self, team_guid: str, person_guid: str, person_name: str, assignment_type: str) -> bool:
        """Add a person to the team as its leader (TEAM_LEADER) or a member (TEAM_MEMBER), or change which they
        are. Returns True on success.

        They are appointed to the matching shared role before leaving the other one, so a failure part way never
        drops them from the team. Any other roles they hold in the team are left alone.
        """
        team = self._team_to_manage(team_guid, "manage its members")
        if team is None:
            return False
        if assignment_type != TEAM_LEADER and self._is_last_leader(team, person_guid, person_name):
            return False
        other = TEAM_MEMBER if assignment_type == TEAM_LEADER else TEAM_LEADER
        other_role = TEAM_ROLE_QN[other].format(team_qualified_name=team["qualifiedName"])
        held = [role for role in team["roles"] if any(h[2] == person_guid for h in role["holders"])]
        client = None
        try:
            client = self._team_client()
            role_guid = shared_team_role(client, team_guid, team, assignment_type)
            if role_guid is None:
                self.notify(f"Egeria couldn't confirm whether the team has a role for a {assignment_type}. Nothing "
                            "was changed; try again later.", timeout=10, severity="warning")
                return False
            client.link_person_role_to_profile(role_guid, person_guid)
            for role in held:
                if role["qualified_name"] == other_role:
                    client.detach_person_role_from_profile(role["guid"], person_guid, END_LINK)
            if self._is_direct(team, person_guid):
                # The role replaces it: Egeria leaves a directly linked team out of the person's profile
                client.detach_assignment_scope(team_guid, person_guid, END_LINK)
        except PyegeriaException as e:
            self.notify(f"Making {person_name} a {assignment_type} of the team failed: {e}", timeout=10,
                        severity="error")
            return False
        finally:
            if client:
                client.close_session()
        if person_guid == self.user_GUID:
            self.teams_changed = True
        still = [role["name"] for role in held if role["qualified_name"] != other_role
                 and role["assignment_type"] == TEAM_LEADER]
        if assignment_type != TEAM_LEADER and still:
            self.notify(f"{person_name} still leads the team through {', '.join(still)}", timeout=10,
                        severity="warning")
        else:
            self.notify(f"{person_name} is now a {assignment_type} of {team['displayName']}", timeout=10)
        return True

    def remove_team_member(self, team_guid: str, person_guid: str, person_name: str) -> bool:
        """Remove a person from the team. Returns True if anything was changed (see _end_membership)."""
        team = self._team_to_manage(team_guid, "remove its members")
        return team is not None and self._end_membership(team_guid, team, person_guid, person_name)

    # --- a team's roles (its leaders only) -------------------------------------------

    @staticmethod
    def team_loses_lead(team: dict, role: dict, holders_losing: list[str] | None = None) -> bool:
        """True if the people in holders_losing (GUIDs; all the role's holders when None) losing the role would
        leave the team with no leader. They may still lead it through another role, or directly."""
        if role["assignment_type"] != TEAM_LEADER:
            return False
        holders = {holder[2] for holder in role["holders"]}
        losing = holders if holders_losing is None else holders & set(holders_losing)
        if not losing or holders - losing:
            return False
        return not (any(other["holders"] for other in team["roles"]
                        if other["guid"] != role["guid"] and other["assignment_type"] == TEAM_LEADER)
                    or any(can_lead_team([row], row[4]) and row[2] == MEMBER_DIRECT for row in team["members"]))

    def _keeps_a_leader(self, team: dict, role: dict, holders_losing: list[str] | None = None) -> bool:
        """True if the team would still have a leader (see team_loses_lead); otherwise False, having told the user."""
        if not self.team_loses_lead(team, role, holders_losing):
            return True
        self.notify(f"That would leave {team['displayName'] or 'the team'} with no leader. Make someone else a leader "
                    "first, or delete the team.", timeout=10, severity="warning")
        return False

    def _role_to_manage(self, team_guid: str, role_guid: str, doing: str,
                        others_ok: bool = False) -> tuple[dict, dict] | None:
        """(the team, one of its roles), freshly read, if the user may change the role; otherwise None, having told
        them why not. others_ok allows a role that belongs to other work."""
        team = self._team_to_manage(team_guid, doing)
        if team is None:
            return None
        role = next((r for r in team["roles"] if r["guid"] == role_guid), None)
        if role is None:
            self.notify("That role is no longer linked to the team", timeout=10, severity="warning")
            return None
        if not (role["team_role"] or role["shared"] or others_ok):
            self.notify(f"{role['name']} belongs to other work, so it is managed there, not here", timeout=10,
                        severity="warning")
            return None
        return team, role

    def _role_change(self, change, role: dict, done: str, failed: str, person_guid: str = "") -> bool:
        """Run change(client), then notify done, or failed with the error. The user's own teams are marked as changed
        if they are person_guid or, without one, if they hold the role. Returns True on success."""
        if not self._team_change(change, done, failed):
            return False
        if self.user_GUID in ([person_guid] if person_guid else [holder[2] for holder in role["holders"]]):
            self.teams_changed = True
        return True

    def create_named_role(self, team_guid: str, name: str, description: str, assignment_type: str) -> str | None:
        """Create a role in the team, whose holders take part as assignment_type. Returns its GUID, or None if it
        was not created."""
        team = self._team_to_manage(team_guid, "create roles")
        if team is None:
            return None
        if any(role["name"].lower() == name.lower() for role in team["roles"]):
            self.notify(f"The team already has a role called {name}", timeout=10, severity="warning")
            return None
        qualified_name = NAMED_ROLE_QN.format(team_guid=team_guid, role_name=name)
        client = None
        try:
            client = self._team_client()
            existing = by_unique_name(client, qualified_name)
            if existing.found:
                self.notify(f"A role in this team was created as {name} and renamed since, so choose another name",
                            timeout=10, severity="warning")
                return None
            if existing.answer != "absent":
                self.notify(unique_refusal(f"a role called {name} in this team", existing), timeout=10,
                            severity="warning")
                return None
            role_guid = _create_linked_role(client, team_guid, assignment_type, {
                "typeName": "PersonRole", "qualifiedName": qualified_name, "displayName": name,
                "description": description})
        except PyegeriaException as e:
            self.notify(f"Creating the role {name} failed: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        self.notify(f"Role {name} created; its holders take part as {assignment_type}", timeout=10)
        return role_guid

    def update_named_role(self, team_guid: str, role_guid: str, name: str, description: str,
                          assignment_type: str) -> bool:
        """Change a role's name, description and assignment type, sending only what changed. A shared role keeps
        its assignment type. Returns True if everything was applied."""
        found = self._role_to_manage(team_guid, role_guid, "edit its roles")
        if found is None:
            return False
        team, role = found
        retype = assignment_type != role["assignment_type"] and not role["shared"]
        if retype and assignment_type != TEAM_LEADER and not self._keeps_a_leader(team, role):
            return False
        changes = {key: value for key, value, old in (("displayName", name, role["name"]),
                                                      ("description", description, role["description"])) if value != old}

        def change(client: Egeria) -> None:
            """Update the role's properties, then its link to the team."""
            if changes:
                # A merge update leaves alone the properties it isn't sent; "" does clear a description
                client.update_actor_role(role_guid, {
                    "class": "UpdateElementRequestBody", "mergeUpdate": True,
                    "properties": {"class": "PersonRoleProperties", "typeName": role["type"],
                                   "qualifiedName": role["qualified_name"], **changes}})
            if retype:
                # Egeria keeps one link per role and team: linking again replaces its assignment type
                client.link_assignment_scope(team_guid, role_guid, _scope_body(assignment_type))

        return self._role_change(change, role, f"Role {name} has been updated",
                                 f"Updating the role {role['name']} failed")

    def remove_named_role(self, team_guid: str, role_guid: str) -> bool:
        """Delete one of the team's named roles, with its appointments, or unlink a role that belongs to other work.
        A shared role is refused. Returns True on success."""
        found = self._role_to_manage(team_guid, role_guid, "delete its roles", others_ok=True)
        if found is None:
            return False
        team, role = found
        if role["shared"]:
            self.notify(f"{role['name']} is one of the team's two shared roles, so it can't be deleted", timeout=10,
                        severity="warning")
            return False
        if not self._keeps_a_leader(team, role):
            return False
        if role["team_role"]:
            return self._role_change(lambda client: client.delete_actor_role(role_guid), role,
                                     f"Role {role['name']} has been deleted", f"Deleting the role {role['name']} failed")
        return self._role_change(lambda client: client.detach_assignment_scope(team_guid, role_guid, END_LINK), role,
                                 f"Role {role['name']} is no longer linked to the team",
                                 f"Removing the role {role['name']} from the team failed")

    def appoint_to_team_role(self, team_guid: str, role_guid: str, person_guid: str, person_name: str) -> bool:
        """Appoint a person to one of the team's roles. Returns True on success."""
        found = self._role_to_manage(team_guid, role_guid, "appoint people to its roles")
        if found is None:
            return False
        role = found[1]
        return self._role_change(lambda client: client.link_person_role_to_profile(role_guid, person_guid), role,
                                 f"{person_name} now holds the role {role['name']}",
                                 f"Appointing {person_name} to {role['name']} failed", person_guid)

    def end_team_appointment(self, team_guid: str, role_guid: str, person_guid: str, person_name: str) -> bool:
        """End a person's appointment to one of the team's roles, unless that would leave it with no leader.
        Returns True on success."""
        found = self._role_to_manage(team_guid, role_guid, "end appointments to its roles")
        if found is None or not self._keeps_a_leader(*found, [person_guid]):
            return False
        role = found[1]
        return self._role_change(
            lambda client: client.detach_person_role_from_profile(role_guid, person_guid, END_LINK), role,
            f"{person_name} no longer holds the role {role['name']}",
            f"Ending {person_name}'s appointment to {role['name']} failed", person_guid)

    # --- the team hierarchy ----------------------------------------------------------

    @staticmethod
    def _team_summary(team: dict) -> dict:
        """A team's {"guid", "name", "type": its team type or Egeria type, "description"}."""
        properties = team.get("properties") or {}
        return {"guid": _guid(team), "name": _name(team), "type": properties.get("teamType") or _type_name(team),
                "description": properties.get("description") or ""}

    def _read_team_links(self, client: Egeria, team_guid: str) -> dict | None:
        """The team's _team_summary, with "parent" (the _team_summary of the team it is part of, or None) and
        "subs" (its sub-teams', in name order). None if Egeria didn't return the team."""
        team = client.get_actor_profile_by_guid(team_guid, output_format="JSON", graph_query_depth=1)
        if not isinstance(team, dict):
            return None
        parent = (team.get("superTeam") or {}).get("relatedElement") or {}
        subs = [self._team_summary(link.get("relatedElement") or {}) for link in team.get("subTeams") or []]
        return {**self._team_summary(team), "parent": self._team_summary(parent) if _guid(parent) else None,
                "subs": sorted((sub for sub in subs if sub["guid"]), key=lambda sub: sub["name"].lower())}

    def get_team_links(self, team_guid: str) -> dict | None:
        """The team with its parent and sub-teams (see _read_team_links), or None, having told the user, if it could
        not be read."""
        chain = self._read_chain(team_guid, only_first=True)
        return chain[0][0] if chain else None

    def get_team_chain(self, team_guid: str) -> tuple[list[dict], bool] | None:
        """(the team and those above it, nearest first and each as get_team_links returns it, whether the top was
        reached), or None if the team itself could not be read. Tells the user about any team it couldn't read."""
        return self._read_chain(team_guid)

    def _read_chain(self, team_guid: str, only_first: bool = False) -> tuple[list[dict], bool] | None:
        """The work of get_team_chain; only_first stops after the team itself."""
        chain: list[dict] = []
        client, problem = None, ""
        next_guid = team_guid
        try:
            client = self._team_client()
            # A loop already in Egeria ends the chain
            while next_guid and next_guid not in [team["guid"] for team in chain]:
                links = self._read_team_links(client, next_guid)
                if links is None:
                    problem = "Egeria didn't return it"
                    break
                chain.append(links)
                next_guid = links["parent"]["guid"] if links["parent"] and not only_first else ""
        except PyegeriaException as e:
            problem = str(e)
        finally:
            if client:
                client.close_session()
        if problem:
            what = f"the team {chain[-1]['name']} is part of" if chain else "the team"
            self.notify(f"Could not retrieve {what}: {problem}", timeout=10, severity="error")
        return (chain, not problem) if chain else None

    def check_sub_team(self, parent_guid: str, parent_name: str, sub_guid: str, sub_name: str) -> tuple[bool, dict | None]:
        """(whether sub can become part of parent, the team it is part of now or None). When it can't, the user is told
        why: it would be above itself, it is part of parent already, or Egeria couldn't say."""
        above = self.get_team_chain(parent_guid)
        if above is None:
            return False, None
        chain, complete = above
        if any(team["guid"] == sub_guid for team in chain):
            reason = ("A team can't be part of itself" if sub_guid == parent_guid else
                      f"{parent_name} is already below {sub_name}, so {sub_name} can't be part of it")
        elif not complete:
            reason = f"Couldn't check every team above {parent_name}, so nothing was changed"
        else:
            sub = self.get_team_links(sub_guid)
            if sub is None:
                return False, None
            if not sub["parent"] or sub["parent"]["guid"] != parent_guid:
                return True, sub["parent"]
            reason = f"{sub_name} is already part of {parent_name}"
        self.notify(reason, timeout=10, severity="warning")
        return False, None

    def link_sub_team(self, team_guid: str, parent_guid: str, parent_name: str, sub_guid: str, sub_name: str) -> bool:
        """Make sub part of parent, instead of the team it is part of now. team_guid is whichever of the two the
        user is changing, which they must lead. Returns True on success.

        The new link is made before the old one is removed, so a failure never leaves the team without a parent.
        """
        if self._team_to_manage(team_guid, "change its place in the hierarchy") is None:
            return False
        allowed, old_parent = self.check_sub_team(parent_guid, parent_name, sub_guid, sub_name)
        if not allowed:
            return False
        body = {"class": "NewRelationshipRequestBody", "properties": {"class": "TeamStructureProperties"}}
        if not self._team_change(lambda client: client.link_team_structure(parent_guid, sub_guid, body),
                                 f"{sub_name} is now part of {parent_name}",
                                 f"Making {sub_name} part of {parent_name} failed"):
            return False
        if old_parent:
            self._team_change(lambda client: client.detach_team_structure(old_parent["guid"], sub_guid, END_LINK),
                              f"{sub_name} is no longer part of {old_parent['name']}",
                              f"{sub_name} is still linked to {old_parent['name']} too, because removing that failed")
        return True

    def unlink_sub_team(self, team_guid: str, parent_guid: str, parent_name: str, sub_guid: str,
                        sub_name: str) -> bool:
        """Take sub out of parent; both teams stay. team_guid is as for link_sub_team. Returns True on success."""
        if self._team_to_manage(team_guid, "change its place in the hierarchy") is None:
            return False
        return self._team_change(lambda client: client.detach_team_structure(parent_guid, sub_guid, END_LINK),
                                 f"{sub_name} is no longer part of {parent_name}",
                                 f"Taking {sub_name} out of {parent_name} failed")

    def _team_change(self, change, done: str, failed: str) -> bool:
        """Run change(client), then notify done, or failed with the error. Returns True on success."""
        client = None
        try:
            client = self._team_client()
            change(client)
        except PyegeriaException as e:
            self.notify(f"{failed}: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()
        self.notify(done, timeout=10)
        return True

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
