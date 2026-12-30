"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   Work with Projects handler mixin for My Profile Textual App.

   A person belongs to a project when an actor is linked to it by an
   AssignmentScope relationship, whose assignmentType says how they take part
   (https://egeria-project.org/types/1/0120-Assignment-Scopes/). The actor is
   either the person's own profile, or a role they are appointed to.

   Creating a project makes it with create_project and, unless the user
   chooses not to join, links their profile to it (as its Leader by default).
   Joining links the user's profile to the project with link_assignment_scope,
   and leaving removes that link with detach_assignment_scope. Memberships held
   through a role are listed but not removed here: the role may be shared, and
   changing it is a job for whoever manages the role.

   A project's blog is a NoteLog attached to the project, holding BlogEntry
   notes. The app creates the log (qualified name BLOG_LOG_QN) on the first post;
   posts are read from every note log attached to the project, so entries
   written by other tools are shown too. Comments are attached to the project
   directly.

   A project's resources are the elements it lists with ResourceList
   relationships (https://egeria-project.org/types/0/0019-More-Information/) and
   those scoped to it with ScopedBy relationships (such as datasets or deliverables
   the project looks after). The other end of a ResourceList - where the project is
   itself someone else's resource - is not shown. Other projects aren't resources:
   project dependencies and the project hierarchy are shown by get_project_links.

   A project's details are its ProjectProperties and its kind, a ProjectKind
   classification (Campaign, Task, ...). Its leaders edit them: changed properties
   are sent as a merge update, and an edit that clears one resends all of them as a
   full replace, because a merge update leaves an unmentioned property alone. A
   change of kind clears the old classification and sets the new one. Recording
   progress updates the status, phase, health and actual dates the same way, and
   posts a progress entry to the project's blog saying what changed.

   A project's leaders manage its team: adding a person links them to the project
   with link_assignment_scope, and removing them detaches that link. Egeria keeps
   one AssignmentScope relationship per actor and scope - linking again replaces
   its assignment type (confirmed against a live server) - so changing a member's
   assignment type is another link, never a remove-then-add.

   A project role is a PersonRole anchored to the project (qualified name
   PROJECT_ROLE_QN) and linked to it by an AssignmentScope relationship, whose
   assignmentType is the part its holders take; people hold it through
   PersonRoleAppointment relationships, so they appear in the members list as
   "Role: <name>". Because it is anchored to the project, it is deleted with the
   project. Roles linked to the project but anchored elsewhere may be shared with
   other work: they are listed, and a leader can unlink them from the project, but
   their appointments and the roles themselves are left to whoever manages them.

   Deleting a project is a plain delete_project, with no cascade (so ISSUE-132,
   the cascade flag older servers ignored, doesn't arise): Egeria deletes the
   elements anchored to the project - its blog, blog posts and comments - with it,
   and only unlinks elements that stand on their own, such as its members' profiles,
   resources and sub-projects (confirmed against a live server).
   Projects link to each other in two ways: a ProjectHierarchy relationship puts a
   project under a parent, and a ProjectDependency relationship records that one
   project depends on another. get_project_links reads one project's links, one
   level at a time, so a screen can follow a chain as far as the user is allowed.
   Egeria silently leaves out a linked project the user may not read; it only
   reports a refusal (HTTP 403) when the user asks for that project itself.
   A project's leaders add and remove links (add_project_link, remove_project_link).
   A project is meant to have only one parent. Egeria accepts a second one, though,
   and then shows only the newer: the old link stays, and reappears if the newer one
   is removed. So add_project_link removes the old link itself. Egeria also accepts
   a link from a project to itself, which is refused here (both confirmed against a
   live server).

   Feedback on a blog post or a resource is its comments, likes and star ratings.
   Egeria keeps one like and one rating per user on an element: liking or rating
   again replaces the user's earlier one.

   Author: Peter Coldicott
"""

import sys
from datetime import datetime
from pathlib import Path
from typing import Any

# Ensure project root is on sys.path
root_path = Path(__file__).resolve().parents[2]
if str(root_path) not in sys.path:
    sys.path.append(str(root_path))

current_dir = Path(__file__).resolve().parent
if str(current_dir) not in sys.path:
    sys.path.append(str(current_dir))

from pyegeria import Egeria, PyegeriaException, PyegeriaUnauthorizedException
from paging_support import (LookupUnconfirmed, PagedRows, by_unique_name, combine, paged_rows, read_all,
                            unique_refusal)
from ProjectsScreen import ProjectsScreen, DIRECT_LINK, JOIN_ASSIGNMENT_TYPES, CREATOR_ASSIGNMENT_TYPES, PROJECT_TYPES
from ProjectScreen import ProjectScreen, comment_type_label, star_label, STAR_VALUES
from ProjectManageScreens import EDITOR_ASSIGNMENT_TYPES, LATEST_POSTS, can_edit_project
from ProjectLinksScreen import link_sentence

PROJECT_TYPE = "Project"
PERSON_TYPE = "Person"
ROLE_TYPE = "ActorRole"
# The relationship between a role and the people appointed to it
APPOINTMENT_TYPE = "PersonRoleAppointment"
# The "Member Through" value of a person linked to a project directly, rather than through a role
MEMBER_DIRECT = "Direct"
# The qualified name of the blog the app creates, by the kind of element it belongs to: teams use this code too
BLOG_LOG_QN = {"project": "NoteLog::{guid}::ProjectBlog", "team": "NoteLog::{guid}::TeamBlog"}
# A project role's qualified name: unique within the project, whatever other projects call their roles
PROJECT_ROLE_QN = "PersonRole::{project_guid}::{role_name}"
# The relationships that link a project to its resources, and the "Linked As" text of a scoped element.
# Every name must be a relationship type Egeria knows: one unknown name (SupportedProject was one)
# makes Egeria refuse the whole request, so no resources are listed at all. ProjectDependency isn't one:
# linked projects are read by get_project_links (they were once listed here under a key Egeria never
# returns, so they never appeared).
RESOURCE_RELATIONSHIPS = ["ResourceList", "ScopedBy"]
# The four ways a project links to other projects: direction -> (the key Egeria returns the links under, the
# relationship type, the label shown). ProjectHierarchy's end 1 is the parent project; ProjectDependency's end 1
# is the dependent project and end 2 the project it depends on (Egeria's AttributedElementConverterBase,
# confirmed against a live server).
PROJECT_LINK_DIRECTIONS = {
    "parents": ("managingProjects", "ProjectHierarchy", "Part of"),
    "children": ("managedProjects", "ProjectHierarchy", "Sub-projects"),
    "depends_on": ("dependsOnProjects", "ProjectDependency", "Depends on"),
    "needed_by": ("dependentProjects", "ProjectDependency", "Needed by"),
}
HIERARCHY_DIRECTIONS = ("parents", "children")
DEPENDENCY_DIRECTIONS = ("depends_on", "needed_by")
IN_SCOPE = "In scope"
LIKE_EMOJI = "👍"
# The ProjectProperties keys the Details panel shows and Edit Project changes. Every one is a property Egeria's
# ProjectProperties reads (confirmed against a live 6.x server); a key it doesn't read is silently dropped.
PROJECT_DETAIL_KEYS = ("displayName", "description", "identifier", "projectStatus", "projectPhase",
                       "projectHealth", "priority", "plannedStartDate", "actualStartDate", "plannedCompletionDate",
                       "actualCompletionDate", "mission", "scope", "successCriteria")
# The properties with valid metadata values, and the values to offer if Egeria has none defined
VALID_VALUE_PROPERTIES = ("projectStatus", "projectPhase", "projectHealth")
DEFAULT_VALID_VALUES = {
    "projectStatus": ["Proposed", "Approved", "Planned", "Activating", "Active", "On Hold", "Stalled",
                      "Completed", "Cancelled"],
    "projectPhase": ["Define", "Plan", "Run", "Handover", "Done"],
    "projectHealth": ["Not Started", "On Track", "At Risk", "Off Track", "No Activity"],
}
# The SDK method suffix that sets or clears each project kind (set_project_as_<suffix> / clear_project_as_<suffix>)
KIND_METHOD_SUFFIX = {"Campaign": "campaign", "Task": "task", "PersonalProject": "personal_project",
                      "StudyProject": "study_project", "Experiment": "experiment", "Investigation": "investigation",
                      "GlossaryProject": "glossary_project", "GovernanceProject": "governance_project"}


def _type_name(element: dict) -> str:
    """The type name from an element's header, or "" if it has none."""
    return ((element.get("elementHeader") or {}).get("type") or {}).get("typeName") or ""


def _is_role(element: dict) -> bool:
    """True for an ActorRole, or any of its subtypes (PersonRole, GovernanceRole, ...)."""
    element_type = (element.get("elementHeader") or {}).get("type") or {}
    return ROLE_TYPE == element_type.get("typeName") or ROLE_TYPE in (element_type.get("superTypeNames") or [])


def _is_project(element: dict) -> bool:
    """True for a Project, or any of its subtypes (Campaign, Task, StudyProject, PersonalProject, ...)."""
    element_type = (element.get("elementHeader") or {}).get("type") or {}
    type_name = element_type.get("typeName") or ""
    super_types = element_type.get("superTypeNames") or []
    return type_name in PROJECT_TYPES or PROJECT_TYPE in super_types or "Project" in type_name


def _guid(element: dict) -> str:
    """The GUID from an element's header, or "" if it has none."""
    return (element.get("elementHeader") or {}).get("guid") or ""


def _name(properties: dict) -> str:
    """A display name from an element's properties: displayName, else fullName, identifier, name or qualifiedName."""
    return (properties.get("displayName") or properties.get("fullName") or properties.get("identifier")
            or properties.get("name") or properties.get("qualifiedName") or "")


def _created(element: dict) -> tuple[str, str]:
    """(created by, create time) from an element's header; the time is ISO 8601 text."""
    versions = (element.get("elementHeader") or {}).get("versions") or {}
    return versions.get("createdBy") or "", str(versions.get("createTime") or "")


def _posted(create_time: str) -> str:
    """'2026-10-23T13:27:27.750+00:00' -> '2026-10-23 13:27'"""
    return create_time[:16].replace("T", " ")


# The labels used in a progress entry for each property Record Progress can change
PROGRESS_LABELS = {"projectStatus": "Status", "projectPhase": "Phase", "projectHealth": "Health",
                   "actualStartDate": "Actual Start", "actualCompletionDate": "Actual Completion"}


def progress_title(date: str, values: dict) -> str:
    """A progress entry's title: 'Progress 2026-12-17: Active, Run, On Track' (unset values left out)."""
    parts = [str(values[key]) for key in VALID_VALUE_PROPERTIES if values.get(key)]
    return f"Progress {date}: {', '.join(parts)}" if parts else f"Progress {date}"


def progress_text(note: str, current: dict, changes: dict) -> str:
    """A progress entry's text: the note, then one 'Label: old -> new' line per change."""
    lines = [f"{PROGRESS_LABELS.get(key, key)}: {_shown(current.get(key))} -> {_shown(value)}"
             for key, value in changes.items()]
    if not lines:
        return note
    return "\n\n".join(part for part in (note, "Changes:\n" + "\n".join(lines)) if part)


def _shown(value: Any) -> str:
    """A value as a progress entry shows it: a date as YYYY-MM-DD, an unset value as 'not set'."""
    if value in (None, ""):
        return "not set"
    text = str(value)
    return text[:10] if len(text) > 10 and text[4:5] == "-" and text[10:11] == "T" else text


def _blank_to_none(value: Any) -> Any:
    """None for an unset value ("" or None), the value otherwise; so "" and None compare equal."""
    return None if value is None or value == "" else value


def _project_kind(element: dict) -> str:
    """The project's kind (Campaign, Task, ...) from its ProjectKind classification, or "Project" if it has none."""
    header = element.get("elementHeader") or {}
    for classification in (header.get("projectKinds") or []) + (header.get("otherClassifications") or []):
        if not isinstance(classification, dict):
            continue
        type_info = classification.get("type") or {}
        name = classification.get("classificationName") or type_info.get("typeName") or ""
        if name in KIND_METHOD_SUFFIX or "ProjectKind" in (type_info.get("superTypeNames") or []):
            return name
    return PROJECT_TYPE


def _not_permitted(error: Exception) -> str | None:
    """Egeria's message if the error is Egeria refusing the user access (HTTP 403), otherwise None.

    A 401 (a bad or expired bearer token) is a sign-in failure, not a refusal, so it doesn't count.
    """
    if isinstance(error, PyegeriaUnauthorizedException) and str(error.related_http_code) == "403":
        info = getattr(error, "additional_info", None) or {}
        return str(info.get("exceptionErrorMessage") or "") or "Egeria refused access"
    return None


def _linked_project(link: dict) -> dict | None:
    """One linked project as {"guid", "name", "status", "health", "kind", "label", "description"}, or None if it
    has no GUID. label and description are the link's own: both relationship types carry them (their properties
    classes extend LabeledRelationshipProperties)."""
    element = link.get("relatedElement") or {}
    guid = _guid(element)
    if not guid:
        return None
    properties = element.get("properties") or {}
    link_properties = link.get("relationshipProperties") or {}
    return {"guid": guid, "name": _name(properties), "status": properties.get("projectStatus") or "",
            "health": properties.get("projectHealth") or "", "kind": _project_kind(element),
            "label": link_properties.get("label") or "", "description": link_properties.get("description") or ""}


def _link_ends(direction: str, project_guid: str, other_guid: str) -> tuple[str, str, str]:
    """The relationship a link in this direction is, and its two ends: ("ProjectHierarchy", child, parent) or
    ("ProjectDependency", dependent project, project depended on)."""
    if direction not in PROJECT_LINK_DIRECTIONS:
        raise ValueError(f"Unknown project link direction: {direction}")
    if direction == "parents":
        return "ProjectHierarchy", project_guid, other_guid
    if direction == "children":
        return "ProjectHierarchy", other_guid, project_guid
    if direction == "depends_on":
        return "ProjectDependency", project_guid, other_guid
    return "ProjectDependency", other_guid, project_guid



class ProjectsMixin:
    """Mixin class providing the Work with Projects feature for MyProfileApp."""

    def _project_client(self) -> Egeria:
        """An Egeria client for the app's user, with a bearer token already created; callers close its session."""
        client = Egeria(view_server=self.view_server, platform_url=self.platform_url,
                        user_id=self.user_name, user_pwd=self.user_password)
        client.create_egeria_bearer_token(self.user_name, self.user_password)
        return client

    # --- listing and navigating ------------------------------------------------

    def list_my_projects(self) -> list[tuple[str, str, str, str, str]] | None:
        """The projects the user belongs to, as (name, assignment type, linked through, description,
           GUID) rows, or None if they could not be retrieved."""
        client = None
        try:
            client = self._project_client()
            profile = client.get_my_profile(output_format="JSON")
        except PyegeriaException as e:
            # self.log(f"Retrieving user profile for projects failed: {e}")
            self.notify(f"Could not retrieve your projects: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        if not isinstance(profile, dict):
            return []

        memberships = []
        for scope in profile.get("assignmentScope") or []:
            element = scope.get("relatedElement") or {}
            if _is_project(element):
                memberships.append((element, (scope.get("relationshipProperties") or {}).get("assignmentType") or "",
                                    DIRECT_LINK))

        for role_link in profile.get("performsRoles") or []:
            role = role_link.get("relatedElement") or {}
            role_name = _name(role.get("properties") or {})
            for scope in role_link.get("nestedElements") or []:
                element = scope.get("relatedElement") or {}
                if _is_project(element):
                    memberships.append((element,
                                        (scope.get("relationshipProperties") or {}).get("assignmentType") or "",
                                        f"Role: {role_name}"))

        projects: dict[str, dict] = {}
        for element, assignment_type, linked_through in memberships:
            guid = _guid(element)
            if not guid:
                continue
            properties = element.get("properties") or {}
            entry = projects.setdefault(guid, {"name": _name(properties),
                                               "description": properties.get("description") or "",
                                               "assignment_types": [], "linked_through": []})
            if assignment_type and assignment_type not in entry["assignment_types"]:
                entry["assignment_types"].append(assignment_type)
            if linked_through not in entry["linked_through"]:
                entry["linked_through"].append(linked_through)

        return sorted(((p["name"], ", ".join(p["assignment_types"]), "; ".join(p["linked_through"]),
                        p["description"], guid)
                       for guid, p in projects.items()), key=lambda row: row[0].lower())

    def show_projects(self, find: bool = False) -> None:
        """Open the Work with Projects screen."""
        if not self.user_GUID:
            self.notify("Please wait for your profile to load before working with projects",
                        timeout=5, severity="warning")
            return
        my_projects = self.list_my_projects()
        if my_projects is None:
            return
        self.push_screen(ProjectsScreen(my_projects, focus_search=find), callback=self.projects_callback)

    def projects_callback(self, result: Any) -> None:
        """Called when the Work with Projects screen closes; refreshes the main screen if projects changed."""
        self._refresh_if_projects_changed()

    def open_project_row(self, table, row_key) -> None:
        """Open the project in a main-screen Projects row: (status_or_type, name, description, GUID)."""
        try:
            row = table.get_row(row_key)
            if len(row) == 4:
                _, name, _, guid = row
            elif len(row) >= 5:
                name, _, _, _, guid = row[:5]
            else:
                return
            if not guid:
                return
        except Exception:
            return
        self.push_screen(ProjectScreen(guid, name), callback=self.project_callback)

    def project_callback(self, result: Any) -> None:
        """Called when a Project screen opened from the main screen closes; refreshes the main screen if projects changed."""
        self._refresh_if_projects_changed()

    def _projects_changed(self) -> None:
        """Record that the user joined, left or created a project so the main screen reloads on return."""
        self.projects_changed = True

    def _refresh_if_projects_changed(self) -> None:
        """Schedule a main-screen refresh if a project was joined, left or created, and clear the flag."""
        if getattr(self, "projects_changed", False):
            self.projects_changed = False
            self.call_later(self.action_refresh)

    # --- finding, members, resources, blog, comments --------------------------

    def search_projects(self, search_string: str) -> list[tuple[str, str, str, str]] | None:
        """Find projects with search_string anywhere in them, as (name, description, qualified name, GUID) rows,
           or None if the search could not be run."""
        client = None
        try:
            client = self._project_client()
            search = search_string or "*"

            def fetch(start: int, size: int):
                """Read one page of projects matching the search."""
                return client.find_projects(search_string=search, starts_with=False, ignore_case=True,
                                            output_format="JSON",
                                            graph_query_depth=0, start_from=start, page_size=size)

            read = read_all(fetch, method="find_projects", client=client)
        except PyegeriaException as e:
            # self.log(f"Finding projects matching {search_string} failed: {e}")
            self.notify(f"Searching for projects failed: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()

        rows = []
        for project in read.items:
            if not isinstance(project, dict):
                continue
            properties = project.get("properties") or {}
            rows.append((_name(properties), properties.get("description") or "",
                         properties.get("qualifiedName") or "", _guid(project)))
        return paged_rows(sorted(rows, key=lambda row: row[0].lower()), read, "projects")

    def get_project_members(self, project_guid: str) -> list[tuple[str, str, str, str, str]] | None:
        """The people linked to the project, as (name, assignment type, member through, qualified name,
           GUID) rows, or None if they could not be retrieved. A person linked both directly and through a
           role is one row."""
        client = None
        try:
            client = self._project_client()
            project = client.get_project_by_guid(project_guid, output_format="JSON", graph_query_depth=1)
        except PyegeriaException as e:
            # self.log(f"Retrieving the members of project {project_guid} failed: {e}")
            self.notify(f"Could not retrieve the project's members: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        if not isinstance(project, dict):
            return []

        members = []
        role_links: list[tuple[dict, str]] = []
        for link in (project.get("assignedActors") or []) + (project.get("projectTeam") or []) + (project.get("resourceListUsers") or []):
            actor = link.get("relatedElement") or {}
            assignment_type = (link.get("relationshipProperties") or {}).get("assignmentType") or ""
            if _type_name(actor) == PERSON_TYPE:
                members.append((actor, assignment_type, MEMBER_DIRECT))
            elif _is_role(actor):
                role_links.append((actor, assignment_type))

        if role_links:
            client = None
            try:
                client = self._project_client()
                for role, assignment_type in role_links:
                    role_guid = _guid(role)
                    if not role_guid:
                        continue
                    actor_role = client.get_actor_role_by_guid(role_guid, output_format="JSON", graph_query_depth=1)
                    if not isinstance(actor_role, dict):
                        continue
                    role_name = _name(role.get("properties") or {})
                    for link in actor_role.get("rolePerformers") or []:
                        person = link.get("relatedElement") or {}
                        if _type_name(person) == PERSON_TYPE:
                            members.append((person, assignment_type, f"Role: {role_name}"))
            except PyegeriaException as e:
                # self.log(f"Retrieving members through roles for project {project_guid} failed: {e}")
                self.notify(f"Could not retrieve some members through their roles: {e}", timeout=10, severity="warning")
            finally:
                if client:
                    client.close_session()

        people: dict[str, dict] = {}
        for person, assignment_type, member_through in members:
            guid = _guid(person)
            if not guid:
                continue
            properties = person.get("properties") or {}
            entry = people.setdefault(guid, {"name": _name(properties),
                                             "qualified_name": properties.get("qualifiedName") or "",
                                             "assignment_types": [], "member_through": []})
            if assignment_type and assignment_type not in entry["assignment_types"]:
                entry["assignment_types"].append(assignment_type)
            if member_through not in entry["member_through"]:
                entry["member_through"].append(member_through)
        return sorted(((p["name"], ", ".join(p["assignment_types"]), "; ".join(p["member_through"]),
                        p["qualified_name"], guid)
                       for guid, p in people.items()), key=lambda row: row[0].lower())

    def get_project_resources(self, project_guid: str) -> list[tuple[str, str, str, str, str]] | None:
        """The resources linked to the project, as (name, type, linked as, description, GUID) rows,
           or None if they could not be retrieved. An element linked both ways is one row."""
        client = None
        try:
            client = self._project_client()
            project = client.get_project_by_guid(project_guid, output_format="JSON", graph_query_depth=1,
                                                 include_only_relationships=RESOURCE_RELATIONSHIPS)
        except PyegeriaException as e:
            # self.log(f"Retrieving the resources of project {project_guid} failed: {e}")
            self.notify(f"Could not retrieve the project's resources: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        if not isinstance(project, dict):
            return []

        links = []
        # resourceList is the project's own list; resourceListUsers, the other end, is left out
        for link in project.get("resourceList") or []:
            link_properties = link.get("relationshipProperties") or {}
            use = link_properties.get("resourceUse") or link_properties.get("label") or ""
            links.append((link, f"Resource: {use}" if use else "Resource"))
        links += [(link, IN_SCOPE) for link in project.get("relevantToScopes") or []]

        resources: dict[str, dict] = {}
        for link, linked_as in links:
            element = link.get("relatedElement") or {}
            guid = _guid(element)
            if not guid:
                continue
            properties = element.get("properties") or {}
            entry = resources.setdefault(guid, {"name": _name(properties), "type": _type_name(element),
                                                "description": properties.get("description") or "",
                                                "linked_as": []})
            if linked_as not in entry["linked_as"]:
                entry["linked_as"].append(linked_as)
        return sorted(((r["name"], r["type"], "; ".join(r["linked_as"]), r["description"], guid)
                       for guid, r in resources.items()), key=lambda row: row[0].lower())

    def get_project_blog_posts(self, project_guid: str, kind: str = "project") -> list[tuple[str, str, str, str, str]] | None:
        """The project's latest blog posts/notes, newest first, as (title, author, posted, text, GUID) rows,
           or None if they could not be retrieved."""
        client = None
        posts = []
        try:
            client = self._project_client()
            logs = self._read_note_logs(client, project_guid)
            reads = [logs]
            for log in logs.items:
                log_guid = _guid(log) if isinstance(log, dict) else ""
                if not log_guid:
                    continue

                def fetch(start: int, size: int, log_guid=log_guid):
                    """Read one page of the BlogEntry notes in this note log."""
                    return client.get_notes_for_note_log(log_guid, metadata_element_type_name="BlogEntry",
                                                         graph_query_depth=0, start_from=start, page_size=size)

                entries = read_all(fetch, method="get_notes_for_note_log", client=client)
                reads.append(entries)
                posts += [entry for entry in entries.items if isinstance(entry, dict)]
        except PyegeriaException as e:
            # self.log(f"Retrieving the blog of project {project_guid} failed: {e}")
            self.notify(f"Could not retrieve the {kind}'s blog: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        rows = []
        for post in posts:
            properties = post.get("properties") or {}
            author, create_time = _created(post)
            rows.append((create_time, (_name(properties), author, _posted(create_time),
                                       properties.get("description") or "", _guid(post))))
        rows.sort(key=lambda r: r[0], reverse=True)
        latest = [row for _, row in rows[:LATEST_POSTS]]
        if combine(*reads):   # every read reached a confirmed end
            return PagedRows(latest, complete=True)
        note = (f"Showing the newest of at least {len(rows)} posts read; Egeria didn't confirm there are no more, "
                f"so newer posts may be missing")
        reached_end = all(read.reached_end for read in reads)
        if not reached_end:   # otherwise the screen's "at least" is enough
            self.notify(note, timeout=10, severity="warning")
        return PagedRows(latest, complete=False, reached_end=reached_end, note=note)

    def _read_note_logs(self, client: Egeria, project_guid: str):
        """Every note log attached to the project, paged to Egeria's end (a PageResult)."""
        def fetch(start: int, size: int):
            """Read one page of the note logs attached to the project."""
            return client.get_attached_note_logs(project_guid, graph_query_depth=0, start_from=start,
                                                 page_size=size)

        return read_all(fetch, method="get_attached_note_logs", client=client)

    def _project_blog_log(self, client: Egeria, project_guid: str, project_name: str, kind: str) -> str:
        """The GUID of the project's (or team's) blog note log, which is created on first use."""
        qualified_name = BLOG_LOG_QN[kind].format(guid=project_guid)
        found = by_unique_name(client, qualified_name, "NoteLog")
        if found.found:
            return found.guid
        if found.answer != "absent":
            raise LookupUnconfirmed(unique_refusal(f"a blog for {project_name}", found,
                                                   "No blog was created and nothing was posted"))
        body = {
            "class": "NewAttachmentRequestBody",
            "properties": {
                "class": "NoteLogProperties",
                "typeName": "NoteLog",
                "qualifiedName": qualified_name,
                "displayName": f"{project_name} Blog",
                "description": f"Blog for the team members of {project_name}.",
            }
        }
        log_guid = client.create_note_log(element_guid=project_guid, body=body)
        # self.log(f"Created blog for project {project_guid}: {log_guid}")
        return log_guid

    def add_project_blog_post(self, project_guid: str, project_name: str, title: str, text: str,
                              announce: bool = True, kind: str = "project") -> bool:
        """Post to the project's blog, creating the blog if it doesn't exist yet. Returns True on success.
        announce=False leaves the success message to the caller; failures are always reported. kind is "team" for
        a team's blog."""
        client = None
        try:
            client = self._project_client()
            log_guid = self._project_blog_log(client, project_guid, project_name, kind)
            properties = {
                "class": "BlogEntryProperties",
                "typeName": "BlogEntry",
                "qualifiedName": client.make_feedback_qn("BlogEntry", project_guid, title),
                "displayName": title,
                "description": text,
            }
            post_guid = client.create_note(log_guid, body=properties)
            # self.log(f"Posted to the blog of project {project_guid}: {post_guid}")
            if announce:
                self.notify(f"Your post '{title}' has been added to the {project_name} blog", timeout=10,
                            severity="information")
            return True
        except LookupUnconfirmed as e:
            self.notify(str(e), timeout=10, severity="warning")
            return False
        except PyegeriaException as e:
            # self.log(f"Posting to the blog of project {project_guid} failed: {e}")
            self.notify(f"Posting to the {kind}'s blog failed: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()

    @staticmethod
    def _comment_rows(read) -> PagedRows:
        """(comment, type, author, posted, GUID) rows, newest first, from a paged read of comments"""
        rows = []
        for comment in read.items:
            if not isinstance(comment, dict):
                continue
            properties = comment.get("properties") or {}
            author, create_time = _created(comment)
            comment_type = comment_type_label(properties.get("commentType") or "")
            rows.append((create_time, (properties.get("description") or "", comment_type, author,
                                       _posted(create_time), _guid(comment))))
        rows.sort(key=lambda r: r[0], reverse=True)
        return paged_rows([row for _, row in rows], read, "comments")

    @staticmethod
    def _read_attached(client: Egeria, method: str, element_guid: str):
        """Every comment, like or rating on an element, paged to Egeria's end (a PageResult)."""
        def fetch(start: int, size: int):
            """Read one page of the element's attachments using the named client method."""
            return getattr(client, method)(element_guid, graph_query_depth=0, start_from=start, page_size=size)

        return read_all(fetch, method=method, client=client)

    def get_project_comments(self, project_guid: str, kind: str = "project") -> list[tuple[str, str, str, str, str]] | None:
        """The comments attached to the project, newest first, as (comment, type, author, posted, GUID) rows,
           or None if they could not be retrieved."""
        client = None
        try:
            client = self._project_client()
            read = self._read_attached(client, "get_attached_comments", project_guid)
        except PyegeriaException as e:
            # self.log(f"Retrieving the comments on project {project_guid} failed: {e}")
            self.notify(f"Could not retrieve the {kind}'s comments: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        result = self._comment_rows(read)
        if result.note and not result.reached_end:   # otherwise the screen's "at least" is enough
            self.notify(result.note, timeout=10, severity="warning")
        return result

    def add_project_comment(self, project_guid: str, text: str, comment_type: str) -> bool:
        """Attach a comment to the project. Returns True on success."""
        return self.add_element_comment(project_guid, text, comment_type)

    # --- details and editing ----------------------------------------------------

    def get_project_details(self, project_guid: str) -> dict | None:
        """The project's details, or None if they could not be retrieved.

        Returns {"kind": the ProjectKind classification name or "Project", "properties": every property
        Egeria returned (kept so an edit that clears a field can resend the rest), and each of
        PROJECT_DETAIL_KEYS, "" when not set}.
        """
        client = None
        try:
            client = self._project_client()
            project = client.get_project_by_guid(project_guid, output_format="JSON", graph_query_depth=0)
        except PyegeriaException as e:
            # self.log(f"Retrieving the details of project {project_guid} failed: {e}")
            self.notify(f"Could not retrieve the project's details: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        if not isinstance(project, dict):
            self.notify("Could not retrieve the project's details: Egeria didn't return the project",
                        timeout=10, severity="error")
            return None
        properties = project.get("properties") or {}
        details = {key: "" if properties.get(key) is None else properties.get(key) for key in PROJECT_DETAIL_KEYS}
        details["kind"] = _project_kind(project)
        details["properties"] = dict(properties)
        return details

    def get_project_links(self, project_guid: str,
                          directions: tuple[str, ...] = tuple(PROJECT_LINK_DIRECTIONS)) -> dict | None:
        """The projects linked to this one in each of the given directions (keys of PROJECT_LINK_DIRECTIONS).

        Returns {"permitted": True, "name", "status", "health", "kind" of the project itself, and "links":
        {direction: [{"guid", "name", "status", "health", "kind", "label", "description"}, ...]}}, every requested
        direction
        present and each list sorted by name; {"permitted": False, "reason": Egeria's message} if Egeria refuses
        to let the user read the project; or None if it could not be retrieved for any other reason.

        Egeria leaves a linked project the user may not read out of these lists without saying so (it treats it
        as not retrieved: confirmed against a live server), and so the rest of the chain behind it too. Only a
        refused read of the project asked for can be reported.
        """
        unknown = [d for d in directions if d not in PROJECT_LINK_DIRECTIONS]
        if unknown:
            raise ValueError(f"Unknown project link direction(s): {unknown}")
        relationship_types = list(dict.fromkeys(PROJECT_LINK_DIRECTIONS[d][1] for d in directions))
        client = None
        try:
            client = self._project_client()
            project = client.get_project_by_guid(project_guid, output_format="JSON", graph_query_depth=1,
                                                 include_only_relationships=relationship_types)
        except PyegeriaException as e:
            reason = _not_permitted(e)
            if reason is not None:
                return {"permitted": False, "reason": reason}
            # self.log(f"Retrieving the linked projects of project {project_guid} failed: {e}")
            self.notify(f"Could not retrieve the linked projects: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        if not isinstance(project, dict):
            self.notify("Could not retrieve the linked projects: Egeria didn't return the project",
                        timeout=10, severity="error")
            return None

        links = {}
        for direction in directions:
            rows: dict[str, dict] = {}
            for link in project.get(PROJECT_LINK_DIRECTIONS[direction][0]) or []:
                row = _linked_project(link)
                if row is not None:
                    rows.setdefault(row["guid"], row)
            links[direction] = sorted(rows.values(), key=lambda row: row["name"].lower())
        properties = project.get("properties") or {}
        return {"permitted": True, "name": _name(properties), "status": properties.get("projectStatus") or "",
                "health": properties.get("projectHealth") or "", "kind": _project_kind(project), "links": links}

    def add_project_link(self, project_guid: str, project_name: str, direction: str, other_guid: str,
                         other_name: str, label: str = "", description: str = "") -> bool:
        """Link the project to another in the given direction (a PROJECT_LINK_DIRECTIONS key), with the link's
        optional label and description; True if Egeria made the link.

        A project has only one parent, so linking it under another also removes its link to the parent it had;
        callers confirm that first. The new link is made before the old one is removed, so a failure never leaves the
        project without a parent. Nothing is changed if the parent it has can't be read. A link from a project to
        itself is refused. Linking twice leaves one link.
        """
        if other_guid == project_guid:
            self.notify("A project can't be linked to itself", timeout=5, severity="warning")
            return False
        relationship, end1, end2 = _link_ends(direction, project_guid, other_guid)
        old_parents = []
        if relationship == "ProjectHierarchy":
            child = self.get_project_links(end1, ("parents",))
            if child is None:
                return False
            old_parents = [row for row in (child.get("links") or {}).get("parents", []) if row["guid"] != end2]
        body = None
        if label or description:
            properties = {"class": f"{relationship}Properties"}
            properties.update({k: v for k, v in (("label", label), ("description", description)) if v})
            body = {"class": "NewRelationshipRequestBody", "properties": properties}
        client = None
        try:
            client = self._project_client()
            if relationship == "ProjectHierarchy":
                client.set_project_hierarchy(end1, end2, body=body)
            else:
                client.set_project_dependency(end1, end2, body=body)
        except PyegeriaException as e:
            reason = _not_permitted(e)
            # self.log(f"Linking project {project_guid} ({direction}) to {other_guid} failed: {e}")
            self.notify(f"Egeria didn't permit the link: {reason}" if reason is not None
                        else f"Could not add the link: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()
        self.notify(link_sentence(direction, project_name, other_name), timeout=5)
        for parent in old_parents:
            self.remove_project_link(end1, project_name if direction == "parents" else other_name, "parents",
                                     parent["guid"], parent["name"])
        return True

    def remove_project_link(self, project_guid: str, project_name: str, direction: str, other_guid: str,
                            other_name: str) -> bool:
        """Remove the project's link to another in the given direction; True if Egeria removed it (removing a
        link that is already gone does nothing). Both projects stay."""
        relationship, end1, end2 = _link_ends(direction, project_guid, other_guid)
        client = None
        try:
            client = self._project_client()
            if relationship == "ProjectHierarchy":
                client.clear_project_hierarchy(end1, end2)
            else:
                client.clear_project_dependency(end1, end2)
        except PyegeriaException as e:
            reason = _not_permitted(e)
            # self.log(f"Unlinking project {project_guid} ({direction}) from {other_guid} failed: {e}")
            self.notify(f"Egeria didn't permit removing the link: {reason}" if reason is not None
                        else f"Could not remove the link to {other_name}: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()
        self.notify(link_sentence(direction, project_name, other_name, now=False), timeout=5)
        return True

    def get_project_valid_values(self) -> dict[str, list[str]]:
        """The values to offer for projectStatus, projectPhase and projectHealth, read once per session.

        Each list is Egeria's valid metadata values for that ProjectProperties property, in ordinal order,
        or DEFAULT_VALID_VALUES when Egeria has none defined or can't be read.
        """
        cached = getattr(self, "_project_valid_values", None)
        if cached is not None:
            return cached
        values = {name: list(defaults) for name, defaults in DEFAULT_VALID_VALUES.items()}
        client = None
        read_all_lists = True
        try:
            client = self._project_client()
            for name in VALID_VALUE_PROPERTIES:
                try:
                    found = client.get_valid_metadata_values(name, PROJECT_TYPE)
                except PyegeriaException:
                    read_all_lists = False
                    continue
                if not isinstance(found, list):
                    continue
                # Egeria gives most of these values the same ordinal, so ties keep the order of the defaults
                # (a project's lifecycle) rather than whatever order Egeria returned them in
                defaults = DEFAULT_VALID_VALUES[name]
                ordered = sorted((v for v in found if isinstance(v, dict) and not v.get("isDeprecated")),
                                 key=lambda v: (v.get("ordinal") or 0,
                                                defaults.index(v.get("preferredValue"))
                                                if v.get("preferredValue") in defaults else len(defaults)))
                preferred = [v.get("preferredValue") for v in ordered if v.get("preferredValue")]
                if preferred:
                    values[name] = preferred
        except PyegeriaException:
            read_all_lists = False
        finally:
            if client:
                client.close_session()
        if read_all_lists:
            # Keep the answer for the session; a failed read is retried next time
            self._project_valid_values = values
        return values

    def update_project_details(self, project_guid: str, current: dict, changes: dict,
                               kind: str | None = None, announce: bool = True) -> bool:
        """Apply an Edit Project form's changes to the project. Returns True if everything was applied.
        announce=False leaves the success messages to the caller; failures are always reported.

        current is the dict get_project_details returned; changes maps PROJECT_DETAIL_KEYS to new values,
        where "" (or None) clears the property. If nothing is cleared, only the changed properties are sent,
        as a merge update. Egeria leaves a property alone when a merge update doesn't mention it, so
        clearing one needs a full replace: every property Egeria returned is resent, with the changes
        applied and the cleared ones left out. kind, when it differs from current["kind"], replaces the
        project's ProjectKind classification.
        """
        changed = {key: value for key, value in changes.items()
                   if key in PROJECT_DETAIL_KEYS and _blank_to_none(value) != _blank_to_none(current.get(key))}
        kind_changed = bool(kind) and kind != current.get("kind")
        if not changed and not kind_changed:
            if announce:
                self.notify("Nothing was changed", timeout=5)
            return True

        name = changes.get("displayName") or current.get("displayName") or "the project"
        client = None
        try:
            client = self._project_client()
            if changed:
                cleared = [key for key, value in changed.items() if _blank_to_none(value) is None]
                if cleared:
                    properties = {key: value for key, value in (current.get("properties") or {}).items()
                                  if key not in cleared}
                    properties.update({k: v for k, v in changed.items() if k not in cleared})
                    merge_update = False
                else:
                    properties = dict(changed)
                    merge_update = True
                properties["class"] = "ProjectProperties"
                properties.setdefault("typeName", (current.get("properties") or {}).get("typeName") or PROJECT_TYPE)
                if (current.get("properties") or {}).get("qualifiedName"):
                    properties.setdefault("qualifiedName", current["properties"]["qualifiedName"])
                client.update_project(project_guid, body={"class": "UpdateElementRequestBody",
                                                          "mergeUpdate": merge_update, "properties": properties})
            if kind_changed:
                self._change_project_kind(client, project_guid, current.get("kind") or PROJECT_TYPE, kind)
        except PyegeriaException as e:
            # self.log(f"Updating project {project_guid} failed: {e}")
            self.notify(f"Updating {name} failed: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()
        self._projects_changed()
        if announce:
            self.notify(f"{name} has been updated", timeout=10, severity="information")
        return True

    def record_project_progress(self, project_guid: str, project_name: str, current: dict, changes: dict,
                                note: str) -> bool:
        """Apply a Record Progress form: update the project's status, phase, health and actual dates, then post
        a progress entry to its blog. Returns True if both were done.

        The post is titled with the date and the project's status, phase and health as they now are, and holds
        the note followed by the list of changes, so the blog keeps a history of the project's progress that
        every member can read. If the update fails nothing is posted, because the post would describe changes
        that weren't made.
        """
        if changes and not self.update_project_details(project_guid, current, changes, announce=False):
            return False
        now = {key: changes.get(key, current.get(key)) for key in VALID_VALUE_PROPERTIES}
        title = progress_title(datetime.now().strftime("%Y-%m-%d"), now)
        if not self.add_project_blog_post(project_guid, project_name, title, progress_text(note, current, changes),
                                          announce=False):
            if changes:
                self.notify(f"{project_name} has been updated, but the progress entry couldn't be posted",
                            timeout=10, severity="warning")
            return False
        self.notify(f"Progress recorded on {project_name}", timeout=10, severity="information")
        return True

    @staticmethod
    def _change_project_kind(client: Egeria, project_guid: str, old_kind: str, new_kind: str) -> None:
        """Replace the project's ProjectKind classification: clear old_kind (unless plain Project), then set
        new_kind (unless plain Project)."""
        if old_kind in KIND_METHOD_SUFFIX:
            getattr(client, f"clear_project_as_{KIND_METHOD_SUFFIX[old_kind]}")(project_guid)
        if new_kind in KIND_METHOD_SUFFIX:
            getattr(client, f"set_project_as_{KIND_METHOD_SUFFIX[new_kind]}")(project_guid)

    # --- the team ---------------------------------------------------------------

    def search_people_for_project(self, search_string: str) -> list[tuple[str, str, str]] | None:
        """People (Person profiles only, as the members list shows only people) matching search_string, as
           (name, qualified name, GUID) rows in name order, or None if the search could not be run."""
        client = None
        try:
            client = self._project_client()
            search = search_string or "*"

            def fetch(start: int, size: int):
                """Read one page of Person profiles matching the search."""
                return client.find_actor_profiles(search_string=search, starts_with=False, ignore_case=True,
                                                  metadata_element_type=PERSON_TYPE, output_format="JSON",
                                                  graph_query_depth=0, start_from=start, page_size=size)

            read = read_all(fetch, method="find_actor_profiles", client=client)
        except PyegeriaException as e:
            # self.log(f"Finding people matching {search_string} failed: {e}")
            self.notify(f"Searching for people failed: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        rows = []
        for person in read.items:
            if not isinstance(person, dict) or not _guid(person):
                continue
            properties = person.get("properties") or {}
            rows.append((_name(properties), properties.get("qualifiedName") or "", _guid(person)))
        return paged_rows(sorted(rows, key=lambda row: row[0].lower()), read, "people")

    def _link_member(self, project_guid: str, person_guid: str, assignment_type: str, done: str,
                     failed: str) -> bool:
        """Link the person to the project with assignment_type (adding them, or replacing their type).
           Notifies done on success, or failed with the error. Returns True on success."""
        body = {"class": "NewRelationshipRequestBody",
                "properties": {"class": "AssignmentScopeProperties", "assignmentType": assignment_type}}
        client = None
        try:
            client = self._project_client()
            client.link_assignment_scope(project_guid, person_guid, body)
        except PyegeriaException as e:
            # self.log(f"Linking {person_guid} to project {project_guid} failed: {e}")
            self.notify(f"{failed}: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()
        if person_guid == self.user_GUID:
            self._projects_changed()
        self.notify(done, timeout=10, severity="information")
        return True

    def add_project_member(self, project_guid: str, person_guid: str, person_name: str,
                           assignment_type: str) -> bool:
        """Add a person to the project with assignment_type. Returns True on success."""
        return self._link_member(project_guid, person_guid, assignment_type,
                                 f"{person_name} has been added to the project as {assignment_type}",
                                 f"Adding {person_name} to the project failed")

    def change_member_assignment(self, project_guid: str, person_guid: str, person_name: str,
                                 assignment_type: str) -> bool:
        """Change a direct member's assignment type. Egeria replaces the type on the existing link.
           Returns True on success."""
        return self._link_member(project_guid, person_guid, assignment_type,
                                 f"{person_name} is now {assignment_type} on the project",
                                 f"Changing {person_name}'s assignment failed")

    def remove_project_member(self, project_guid: str, person_guid: str, person_name: str) -> bool:
        """Remove the link between a person and the project. Returns True on success."""
        client = None
        try:
            client = self._project_client()
            client.detach_assignment_scope(project_guid, person_guid, {"class": "DeleteRelationshipRequestBody"})
        except PyegeriaException as e:
            # self.log(f"Removing {person_guid} from project {project_guid} failed: {e}")
            self.notify(f"Removing {person_name} from the project failed: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()
        if person_guid == self.user_GUID:
            self._projects_changed()
        self.notify(f"{person_name} has been removed from the project", timeout=10, severity="information")
        return True

    def delete_project(self, project_guid: str, project_name: str = "The project") -> bool:
        """Delete the project, for its leaders only; Egeria deletes its anchored blog, posts and comments with it.
        Returns True on success.

        Egeria lets any user delete a project, so the members are read again here to check that the user leads it.
        """
        members = self.get_project_members(project_guid)
        if members is None:
            return False  # get_project_members has already said why
        if not can_edit_project(members, self.user_GUID):
            self.notify(f"Only the project's leaders ({', '.join(EDITOR_ASSIGNMENT_TYPES)}) can delete it",
                        timeout=10, severity="warning")
            return False
        client = None
        try:
            client = self._project_client()
            client.delete_project(project_guid)
        except PyegeriaException as e:
            # self.log(f"Deleting project {project_guid} failed: {e}")
            self.notify(f"Deleting {project_name} failed: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()
        # The project may be in the user's own lists, so the main screen reloads either way
        self._projects_changed()
        self.notify(f"{project_name} has been deleted", timeout=10, severity="information")
        return True

    # --- project roles ----------------------------------------------------------

    def get_project_roles(self, project_guid: str) -> list[dict] | None:
        """The roles linked to the project, in name order, or None if they could not be retrieved.

        Each is {"guid", "name", "description", "type", "assignment_type", "project_role": True if anchored to
        this project (and so managed here), "holders": [(name, qualified name, GUID), ...] in name order}.
        """
        client = None
        try:
            client = self._project_client()
            project = client.get_project_by_guid(project_guid, output_format="JSON", graph_query_depth=1)
            if not isinstance(project, dict):
                return []
            links = [link for link in (project.get("assignedActors") or []) + (project.get("projectTeam") or [])
                     if _is_role(link.get("relatedElement") or {})]
            roles: dict[str, dict] = {}
            for link in links:
                role_element = link.get("relatedElement") or {}
                role_guid = _guid(role_element)
                if not role_guid or role_guid in roles:
                    continue
                actor_role = client.get_actor_role_by_guid(role_guid, output_format="JSON", graph_query_depth=1)
                actor_role = actor_role if isinstance(actor_role, dict) else role_element
                properties = actor_role.get("properties") or role_element.get("properties") or {}
                anchor = (((actor_role.get("elementHeader") or {}).get("anchor") or {})
                          .get("classificationProperties") or {})
                holders = []
                for performer in actor_role.get("rolePerformers") or []:
                    person = performer.get("relatedElement") or {}
                    if _guid(person):
                        person_properties = person.get("properties") or {}
                        holders.append((_name(person_properties), person_properties.get("qualifiedName") or "",
                                        _guid(person)))
                roles[role_guid] = {
                    "guid": role_guid, "name": _name(properties), "description": properties.get("description") or "",
                    "type": _type_name(actor_role) or _type_name(role_element),
                    "qualified_name": properties.get("qualifiedName") or "",
                    "assignment_type": (link.get("relationshipProperties") or {}).get("assignmentType") or "",
                    "project_role": anchor.get("anchorGUID") == project_guid,
                    "holders": sorted(holders, key=lambda h: h[0].lower()),
                }
        except PyegeriaException as e:
            # self.log(f"Retrieving the roles of project {project_guid} failed: {e}")
            self.notify(f"Could not retrieve the project's roles: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        return sorted(roles.values(), key=lambda r: r["name"].lower())

    @staticmethod
    def _scope_body(assignment_type: str) -> dict:
        """The body linking an actor to the project with assignment_type."""
        return {"class": "NewRelationshipRequestBody",
                "properties": {"class": "AssignmentScopeProperties", "assignmentType": assignment_type}}

    def create_project_role(self, project_guid: str, name: str, description: str, assignment_type: str) -> str | None:
        """Create a PersonRole anchored to the project and link it to the project with assignment_type.
           Returns the role's GUID, or None if it was not created (or was created but couldn't be linked, in
           which case it is deleted again so no unlinked role is left on the project)."""
        qualified_name = PROJECT_ROLE_QN.format(project_guid=project_guid, role_name=name)
        client = None
        try:
            client = self._project_client()
            existing = by_unique_name(client, qualified_name)
            if existing.found:
                self.notify(f"The project already has a role called {name}", timeout=10, severity="warning")
                return None
            if existing.answer != "absent":
                self.notify(unique_refusal(f"a role called {name} on this project", existing), timeout=10,
                            severity="warning")
                return None
            role_guid = client.create_actor_role(body={
                "class": "NewElementRequestBody", "anchorGUID": project_guid, "isOwnAnchor": False,
                "properties": {"class": "PersonRoleProperties", "typeName": "PersonRole",
                               "qualifiedName": qualified_name, "displayName": name, "description": description}})
            try:
                client.link_assignment_scope(project_guid, role_guid, self._scope_body(assignment_type))
            except PyegeriaException as e:
                # self.log(f"Linking new role {role_guid} to project {project_guid} failed: {e}")
                try:
                    client.delete_actor_role(role_guid)
                except PyegeriaException:
                    pass
                self.notify(f"Creating the role {name} failed: it couldn't be linked to the project: {e}",
                            timeout=10, severity="error")
                return None
        except PyegeriaException as e:
            # self.log(f"Creating role {name} for project {project_guid} failed: {e}")
            self.notify(f"Creating the role {name} failed: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()
        self.notify(f"Role {name} created; its holders take part as {assignment_type}", timeout=10,
                    severity="information")
        return role_guid

    def update_project_role(self, project_guid: str, role: dict, name: str, description: str,
                            assignment_type: str) -> bool:
        """Change a project role's name, description and assignment type (sending only what changed).
           role is a dict get_project_roles returned. Returns True if everything changed was applied."""
        client = None
        try:
            client = self._project_client()
            if name != role["name"] or description != role["description"]:
                properties = {"class": "PersonRoleProperties", "typeName": role.get("type") or "PersonRole"}
                if name != role["name"]:
                    properties["displayName"] = name
                if description != role["description"]:
                    properties["description"] = description
                if role.get("qualified_name"):
                    properties["qualifiedName"] = role["qualified_name"]
                client.update_actor_role(role["guid"], body={"class": "UpdateElementRequestBody",
                                                             "mergeUpdate": True, "properties": properties})
            if assignment_type != role["assignment_type"]:
                # Egeria keeps one AssignmentScope per actor and scope: linking again replaces the type
                client.link_assignment_scope(project_guid, role["guid"], self._scope_body(assignment_type))
        except PyegeriaException as e:
            # self.log(f"Updating role {role['guid']} failed: {e}")
            self.notify(f"Updating the role {role['name']} failed: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()
        if any(h[2] == self.user_GUID for h in role["holders"]):
            self._projects_changed()
        self.notify(f"Role {name} has been updated", timeout=10, severity="information")
        return True

    def _role_call(self, call, done: str, failed: str, affects_user: bool) -> bool:
        """Run call(client); notify done, or failed with the error. Returns True on success."""
        client = None
        try:
            client = self._project_client()
            call(client)
        except PyegeriaException as e:
            # self.log(f"{failed}: {e}")
            self.notify(f"{failed}: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()
        if affects_user:
            self._projects_changed()
        self.notify(done, timeout=10, severity="information")
        return True

    def delete_project_role(self, role: dict) -> bool:
        """Delete a project role (one anchored to the project); its appointments and link go with it."""
        return self._role_call(lambda client: client.delete_actor_role(role["guid"]),
                               f"Role {role['name']} has been deleted", f"Deleting the role {role['name']} failed",
                               any(h[2] == self.user_GUID for h in role["holders"]))

    def unlink_project_role(self, project_guid: str, role: dict) -> bool:
        """Remove the link between the project and a role anchored elsewhere; the role itself is unchanged."""
        return self._role_call(
            lambda client: client.detach_assignment_scope(project_guid, role["guid"],
                                                          {"class": "DeleteRelationshipRequestBody"}),
            f"Role {role['name']} is no longer linked to the project",
            f"Removing the role {role['name']} from the project failed",
            any(h[2] == self.user_GUID for h in role["holders"]))

    def appoint_to_role(self, role: dict, person_guid: str, person_name: str) -> bool:
        """Appoint a person to a project role."""
        body = {"class": "NewRelationshipRequestBody", "properties": {"class": "PersonRoleAppointmentProperties"}}
        return self._role_call(lambda client: client.link_person_role_to_profile(role["guid"], person_guid, body),
                               f"{person_name} now holds the role {role['name']}",
                               f"Appointing {person_name} to {role['name']} failed", person_guid == self.user_GUID)

    def end_role_appointment(self, role: dict, person_guid: str, person_name: str) -> bool:
        """End a person's appointment to a project role."""
        return self._role_call(
            lambda client: client.detach_person_role_from_profile(role["guid"], person_guid,
                                                                  {"class": "DeleteRelationshipRequestBody"}),
            f"{person_name} no longer holds the role {role['name']}",
            f"Ending {person_name}'s appointment to {role['name']} failed", person_guid == self.user_GUID)

    # --- creating, joining, leaving --------------------------------------------

    def create_project(self, name: str, description: str, mission: str = "",
                       assignment_type: str = CREATOR_ASSIGNMENT_TYPES[0],
                       project_type: str = PROJECT_TYPES[0]) -> str | None:
        """Create a project, then link the user's profile to it with assignment_type (none if empty).
           Returns the new project's GUID, or None if it could not be created; a failed link still
           returns the GUID, because the project exists."""
        if project_type not in PROJECT_TYPES:
            project_type = PROJECT_TYPES[0]
        # Only Project is an entity type; Campaign, Task, StudyProject and the rest are ProjectKind
        # classifications on it, so Egeria refuses them as a typeName
        properties = {
            "class": "ProjectProperties",
            "typeName": "Project",
            "displayName": name,
            "description": description,
        }
        body = {"class": "NewElementRequestBody", "isOwnAnchor": True, "properties": properties}
        if project_type != "Project":
            body["initialClassifications"] = {project_type: {"class": f"{project_type}Properties"}}
        if mission:
            properties["mission"] = mission
        client = None
        try:
            client = self._project_client()
            qualified_name = client.__create_qualified_name__(project_type, name)

            existing = by_unique_name(client, qualified_name)
            if existing.found:
                self.notify(f"A project called {name} already exists - find it below to join it",
                            timeout=10, severity="warning")
                return None
            if existing.answer != "absent":
                self.notify(unique_refusal(f"a project called {name}", existing), timeout=10, severity="warning")
                return None
            properties["qualifiedName"] = qualified_name
            project_guid = client.create_project(body=body)
            if not assignment_type:
                self.notify(f"Project {name} created", timeout=10, severity="information")
                return project_guid
            try:
                client.link_assignment_scope(project_guid, self.user_GUID, {
                    "class": "NewRelationshipRequestBody",
                    "properties": {"class": "AssignmentScopeProperties", "assignmentType": assignment_type},
                })
            except PyegeriaException as e:
                # self.log(f"Joining new project {project_guid} failed: {e}")
                self.notify(f"Project {name} created, but joining it failed: {e}", timeout=10, severity="warning")
                return project_guid
            self._projects_changed()
            self.notify(f"Project {name} created, and you have joined it as its {assignment_type}",
                        timeout=10, severity="information")
            return project_guid
        except PyegeriaException as e:
            # self.log(f"Creating project {name} failed: {e}")
            self.notify(f"Creating the project failed: {e}", timeout=10, severity="error")
            return None
        finally:
            if client:
                client.close_session()

    def join_project(self, project_guid: str, assignment_type: str = JOIN_ASSIGNMENT_TYPES[0]) -> bool:
        """Link the user's profile to the project. Returns True on success."""
        body = {
            "class": "NewRelationshipRequestBody",
            "properties": {
                "class": "AssignmentScopeProperties",
                "assignmentType": assignment_type,
            }
        }
        client = None
        try:
            client = self._project_client()
            client.link_assignment_scope(project_guid, self.user_GUID, body)
            self._projects_changed()
            self.notify(f"You have joined the project as a {assignment_type}", timeout=10,
                        severity="information")
            return True
        except PyegeriaException as e:
            # self.log(f"Joining project {project_guid} failed: {e}")
            self.notify(f"Joining the project failed: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()

    def leave_project(self, project_guid: str) -> bool:
        """Remove the link between the user's profile and the project. Returns True on success."""
        client = None
        try:
            client = self._project_client()
            client.detach_assignment_scope(project_guid, self.user_GUID, {"class": "DeleteRelationshipRequestBody"})
            self._projects_changed()
            self.notify("You have left the project", timeout=10, severity="information")
            return True
        except PyegeriaException as e:
            # self.log(f"Leaving project {project_guid} failed: {e}")
            self.notify(f"Leaving the project failed: {e}", timeout=10, severity="error")
            return False
        finally:
            if client:
                client.close_session()
