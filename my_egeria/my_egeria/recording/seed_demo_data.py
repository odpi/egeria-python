"""
SPDX-License-Identifier: Apache-2.0
Copyright Contributors to the ODPi Egeria project.

Give Callie Quartile's profile the everyday content the My Profile video shows.

On a freshly loaded Coco Pharmaceuticals quickstart, calliequartile has a profile, roles, a team and a
project, but no to-dos, blog or journal entries, collections, network or bookmarks, so the main screen
would be mostly empty on camera. Run this once before recording (the test instance is reloaded weekly,
so run it again after a reload). It creates each item through the same code the app's own screens and
handlers use, and is safe to re-run: items that already exist are reported and left alone.

Some scenes change Egeria on camera (a new to-do, joining a community, liking a post, a new project or team,
a new person in the network, a subscription). --reset removes those again, so every take of a scene starts
from the same state; each scene's tape runs it first. --study-project does the same and then creates the
study project, for the scene where Callie leads the project she created in the scene before.

Usage:
    uv run python my_egeria/my_egeria/recording/seed_demo_data.py            # seed (safe to repeat)
    uv run python my_egeria/my_egeria/recording/seed_demo_data.py --reset    # undo the on-camera changes
    uv run python my_egeria/my_egeria/recording/seed_demo_data.py --study-project   # and create the study project
    EGERIA_USER=calliequartile EGERIA_USER_PASSWORD=secret uv run python .../seed_demo_data.py

Author: Peter Coldicott
"""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

APP_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = APP_DIR.parents[1]
for p in (str(REPO_ROOT), str(APP_DIR.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

from pyegeria import Egeria, PyegeriaException  # noqa: E402

from my_egeria.AddToElementsScreens import (  # noqa: E402
    AddBlogEntryScreen,
    AddCollectionScreen,
    AddJournalEntryScreen,
    AddTodoScreen,
)
from my_egeria.bookmarks_handler import BookmarksMixin  # noqa: E402
from my_egeria.community_handler import CommunitiesMixin  # noqa: E402
from my_egeria.network_handler import NetworkMixin  # noqa: E402
from my_egeria.project_handler import ProjectsMixin  # noqa: E402
from my_egeria.team_handler import TeamsMixin  # noqa: E402

USER = os.environ.get("EGERIA_USER", "calliequartile")
PASSWORD = os.environ.get("EGERIA_USER_PASSWORD", "secret")
PLATFORM_URL = os.environ.get("EGERIA_PLATFORM_URL", "https://localhost:9443")
VIEW_SERVER = os.environ.get("EGERIA_VIEW_SERVER", "qs-view-server")

TODOS = [
    {"todo_name": "Verify hospital cohort schema with Peter Profile",
     "todo_description": "Check the partner hospital cohort columns against the clinical data dictionary",
     "todo_priority": "2"},
    {"todo_name": "Review GHG calculator emission factors",
     "todo_description": "Confirm the scope 3 factors before the sustainability report run",
     "todo_priority": "1"},
]
BLOGS = [
    {"blog_entry_name": "First results from the treatment efficacy model",
     "blog_entry_text": "The oncology cohort model is now reproducible end to end on governed data.",
     "blog_entry_situation": "AI Pilot"},
]
JOURNALS = [
    {"journal_entry_title": "Clinical trials stand-up notes",
     "journal_entry_text": "Tessa asked for confidence intervals on the week 12 response rates.",
     "journal_entry_situation": "Clinical Trials"},
]
COLLECTIONS = [
    {"collection_name": "Oncology Research Datasets",
     "collection_description": "Data sets and glossaries I use for the oncology treatment response models",
     "collection_category": "Research"},
]
PEERS = [
    ("Tessa Tube", "Tessa", "Lead researcher for the clinical trials I model"),
    ("Peter Profile", "Peter", "Information analyst who curates our clinical data definitions"),
]

# Content other Coco Pharmaceuticals people add to Callie's community, project and team, so she has posts to read,
# like and rate on camera. Each entry: (user, title or comment text, post text or comment type).
COMMUNITY = "Data Science special interest group"
COMMUNITY_POSTS = [
    ("erinoverview", "A shared feature store for clinical models",
     "We now publish the cohort features as a governed data product, so every model starts from the same "
     "definitions. Subscribe from Shop for Data."),
]
COMMUNITY_COMMENTS = [
    ("tessatube", "Can the clinical trials team reuse the cohort feature definitions for the week 12 analysis?",
     "QUESTION"),
]
# (user, star rating, review, like?) given to the community's first seeded post
COMMUNITY_POST_FEEDBACK = [
    ("tessatube", "FOUR_STARS", "Saves us days on every new study", True),
]
PROJECT = "Implement the GHG Calculators"
PROJECT_POSTS = [
    ("erinoverview", "Emission factor sources agreed",
     "The scope 3 factors now come from the governed sustainability glossary, so the calculators and the "
     "annual report use the same values."),
]
TEAM = "Clinical Trials Team (NA)"
TEAM_POSTS = [
    ("tessatube", "Week 12 results are in",
     "All the hospitals have reported. Thank you, everyone: the cohort is complete and ready for modelling."),
]
TEAM_COMMENTS = [
    ("peterprofile", "The data definitions for week 12 are now in the clinical glossary.", "STANDARD_COMMENT"),
]
# What the scenes create on camera; the tapes type these exact names and --reset removes them by name.
VIDEO_TODO = "Book the patient cohort review"
VIDEO_JOINED_COMMUNITY = "Open Metadata Observability special interest group"
VIDEO_PROJECT = "Oncology Treatment Response Study"
VIDEO_PROJECT_ABOUT = "Model how patients respond to treatment"
VIDEO_PROJECT_MISSION = "Build and validate the response model"
VIDEO_TEAM = "Oncology Modelling Team"
VIDEO_PEER = "Faith Broker"
VIDEO_SUBSCRIPTION = "Clinical trial data products"

PROJECT_COMMENTS = [
    ("tessatube", "Please add the laboratory energy usage to the next calculator run.", "REQUIREMENT"),
]


class SeedHost(NetworkMixin, BookmarksMixin, CommunitiesMixin, ProjectsMixin, TeamsMixin):
    """Just enough of MyProfileApp for the handler mixins: identity, connection and notify()."""

    def __init__(self, user_guid: str = "", user_name: str = USER, password: str = PASSWORD):
        """Hold the connection details the mixins read and the user's profile GUID."""
        self.user_name, self.user_password = user_name, password
        self.platform_url, self.view_server = PLATFORM_URL, VIEW_SERVER
        self.user_GUID = user_guid

    def notify(self, message: str, timeout: int = 0, severity: str = "information") -> None:
        """Print the message a screen would have shown as a toast."""
        print(f"    [{severity}] {message}")


def create_each(client: Egeria, screen_cls, items: list[dict], label: str) -> None:
    """Create each item with the Add screen's own create_element; an item Egeria refuses is reported, not fatal."""
    screen = SimpleNamespace(user_name=USER)
    for values in items:
        name = next(iter(values.values()))
        try:
            guid = screen_cls.create_element(screen, client, values)
            print(f"  + {label}: {name} ({guid})")
        except PyegeriaException as e:
            print(f"  = {label}: {name} not created (probably already there): {str(e).splitlines()[0][:120]}")


def find_guid(rows, name: str, kind: str) -> str | None:
    """The GUID of the search row (name, description, qualified name, GUID) whose name is name, or None."""
    guid = next((row[3] for row in rows or [] if row[0] == name), None)
    if guid is None:
        print(f"  ! {kind} {name!r} not found; its posts and comments were skipped")
    return guid


def seed_discussion(kind: str, name: str, guid: str, posts, comments, read_posts, add_post, read_comments,
                    add_comment) -> None:
    """Add each post and comment (as the user named in it) unless one with the same title or text is there."""
    reader = SeedHost()
    titles = {row[0] for row in read_posts(reader)(guid) or []}
    for user, title, text in posts:
        if title in titles:
            print(f"  = {kind} post: {title} already there")
            continue
        print(f"  {kind} post by {user}: {title}")
        add_post(SeedHost(user_name=user))(guid, name, title, text)
    texts = {row[0] for row in read_comments(reader)(guid) or []}
    for user, text, comment_type in comments:
        if text in texts:
            print(f"  = {kind} comment: {text[:50]} already there")
            continue
        print(f"  {kind} comment by {user}: {text[:50]}")
        add_comment(SeedHost(user_name=user))(guid, text, comment_type)


def seed_discussions() -> None:
    """Seed the community's, project's and team's blog posts and comments, and the feedback on the community post."""
    host = SeedHost()
    community_guid = find_guid(host.search_communities(COMMUNITY), COMMUNITY, "community")
    if community_guid:
        seed_discussion("community", COMMUNITY, community_guid, COMMUNITY_POSTS, COMMUNITY_COMMENTS,
                        lambda h: h.get_community_blog_posts, lambda h: h.add_community_blog_post,
                        lambda h: h.get_community_comments,
                        lambda h: lambda g, text, ctype: h.add_community_comment(g, text, ctype))
        post_guid = next((row[4] for row in host.get_community_blog_posts(community_guid) or []
                          if row[0] == COMMUNITY_POSTS[0][1]), None)
        for user, stars, review, like in COMMUNITY_POST_FEEDBACK if post_guid else []:
            rater = SeedHost(user_name=user)
            print(f"  feedback by {user} on {COMMUNITY_POSTS[0][1]!r}: {stars}{', like' if like else ''}")
            rater.rate_element(post_guid, stars, review)   # replaces any earlier rating by the same person
            if like and not (rater.get_element_feedback(post_guid) or {}).get("i_like"):
                rater.like_element(post_guid)
    project_guid = find_guid(host.search_projects(PROJECT), PROJECT, "project")
    if project_guid:
        seed_discussion("project", PROJECT, project_guid, PROJECT_POSTS, PROJECT_COMMENTS,
                        lambda h: h.get_project_blog_posts, lambda h: h.add_project_blog_post,
                        lambda h: h.get_project_comments,
                        lambda h: lambda g, text, ctype: h.add_project_comment(g, text, ctype))
    # teams found are (name, kind, description, qualified name, GUID) rows, so find_guid can't read them
    team_guid = next((row[-1] for row in host.search_teams(TEAM) or [] if row[0] == TEAM), None)
    if team_guid:
        seed_discussion("team", TEAM, team_guid, TEAM_POSTS, TEAM_COMMENTS,
                        lambda h: h.get_team_blog_posts, lambda h: h.add_team_blog_post,
                        lambda h: h.get_team_comments,
                        lambda h: lambda g, text, ctype: h.add_element_comment(g, text, ctype))
    else:
        print(f"  ! team {TEAM!r} not found; its posts and comments were skipped")


def reset_video_state(client: Egeria, user_guid: str) -> None:
    """Remove what the scenes create on camera, so the next take starts from the seeded state."""
    host = SeedHost(user_guid)
    print(f"Resetting the on-camera changes for {USER}")

    todos = client.get_my_to_dos(report_spec="My-User-ToDos", graph_query_depth=0, output_format="DICT")
    for todo in todos if isinstance(todos, list) else []:
        if isinstance(todo, dict) and todo.get("Name") == VIDEO_TODO and todo.get("GUID"):
            # its comment and bookmark membership are anchored to it, so they go with it
            client.delete_metadata_element(todo["GUID"], cascade_delete=True)
            print(f"  - to-do: {VIDEO_TODO}")

    for name, _, linked, _, guid in host.list_my_communities() or []:
        if name == VIDEO_JOINED_COMMUNITY and linked == "Your profile":
            host.leave_community(guid)
            print(f"  - left community: {name}")

    community_guid = find_guid(host.search_communities(COMMUNITY), COMMUNITY, "community")
    post_guid = next((row[4] for row in host.get_community_blog_posts(community_guid) or []
                      if row[0] == COMMUNITY_POSTS[0][1]), None) if community_guid else None
    feedback = (host.get_element_feedback(post_guid) or {}) if post_guid else {}
    if feedback.get("i_like"):
        host.unlike_element(post_guid)
        print(f"  - like on: {COMMUNITY_POSTS[0][1]}")
    if feedback.get("my_rating"):
        client.remove_rating_from_element(post_guid)
        print(f"  - rating on: {COMMUNITY_POSTS[0][1]}")

    for name, _, _, guid in host.search_projects(VIDEO_PROJECT) or []:
        if name == VIDEO_PROJECT:
            client.delete_project(guid, cascade=True)
            print(f"  - project: {name}")

    for row in host.search_teams(VIDEO_TEAM) or []:
        if row[0] == VIDEO_TEAM and host.delete_team(row[-1]):
            print(f"  - team: {VIDEO_TEAM}")

    for _, display_name, _, _, guid, _ in host.list_my_peers() or []:
        if display_name == VIDEO_PEER:
            host.unlink_peer(guid)
            print(f"  - peer: {display_name}")

    subscriptions = client.find_collections(VIDEO_SUBSCRIPTION, metadata_element_type="DigitalSubscription",
                                            output_format="JSON", graph_query_depth=0)
    for sub in subscriptions if isinstance(subscriptions, list) else []:
        props = sub.get("properties") or {}
        if props.get("displayName") == VIDEO_SUBSCRIPTION:
            client.delete_collection(sub["elementHeader"]["guid"])
            print(f"  - subscription: {VIDEO_SUBSCRIPTION}")


def main() -> int:
    """Seed the demo content for the configured user; returns a process exit code."""
    print(f"Seeding My Profile demo content for {USER} on {PLATFORM_URL} ({VIEW_SERVER})")
    client = Egeria(view_server=VIEW_SERVER, platform_url=PLATFORM_URL, user_id=USER, user_pwd=PASSWORD)
    try:
        client.create_egeria_bearer_token(USER, PASSWORD)
        profile = client.get_my_profile()
        if not isinstance(profile, dict):
            print(f"No profile found for {USER}: {profile}")
            return 1
        user_guid = profile["elementHeader"]["guid"]
        if {"--reset", "--study-project"} & set(sys.argv[1:]):
            reset_video_state(client, user_guid)
            if "--study-project" in sys.argv[1:]:
                SeedHost(user_guid).create_project(VIDEO_PROJECT, VIDEO_PROJECT_ABOUT, project_type="StudyProject",
                                                   mission=VIDEO_PROJECT_MISSION)
            return 0

        # the same read as the main screen's To-Dos table; matching on the name text is enough here
        current = str(client.get_my_to_dos(report_spec="My-User-ToDos", graph_query_depth=0, output_format="DICT"))
        existing_todos = {t["todo_name"] for t in TODOS if t["todo_name"] in current}
        create_each(client, AddTodoScreen, [t for t in TODOS if t["todo_name"] not in existing_todos], "to-do")
        for name in existing_todos:
            print(f"  = to-do: {name} already there")
        # blog and journal entries come back in the profile's note logs, as on the main screen
        profile_text = str(profile)
        for screen_cls, items, key, label in ((AddBlogEntryScreen, BLOGS, "blog_entry_name", "blog entry"),
                                              (AddJournalEntryScreen, JOURNALS, "journal_entry_title", "journal entry")):
            for values in items:
                if values[key] in profile_text:
                    print(f"  = {label}: {values[key]} already there")
                else:
                    create_each(client, screen_cls, [values], label)

        for values in COLLECTIONS:
            found = client.find_collections(values["collection_name"], output_format="JSON")
            if isinstance(found, list) and found:
                print(f"  = collection: {values['collection_name']} already there")
            else:
                create_each(client, AddCollectionScreen, [values], "collection")

        host = SeedHost(user_guid)
        for display_name, nickname, description in PEERS:
            matches = host.search_people(display_name) or []
            match = next((m for m in matches if m[0] == display_name), None)
            if match is None:
                print(f"  = peer: {display_name} not offered by the search (already in the network, or not found)")
                continue
            print(f"  peer: {display_name}")
            host.link_peer(match[1], nickname, description)

        seed_discussions()
        return 0
    except PyegeriaException as e:
        print(f"Seeding stopped: {e}")
        return 1
    finally:
        client.close_session()


if __name__ == "__main__":
    sys.exit(main())
