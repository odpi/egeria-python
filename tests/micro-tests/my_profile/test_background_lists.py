"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   Tests that a team, project or community shows before its blog, comments and resources are read.

   Author: Peter Coldicott
"""

import asyncio
import threading
import time
from unittest.mock import MagicMock

import pytest
from textual._wait import wait_for_idle
from textual.app import App
from textual.widgets import Static

from CommunityScreen import CommunityScreen
from plain_text import DataTable
from ProjectManageScreens import ConfirmDeleteProjectScreen
from ProjectScreen import ProjectScreen
from TeamManageScreens import ConfirmDeleteTeamScreen
from TeamScreen import TeamScreen

POSTS = [("News", "gary", "2026-12-01 09:00", "All well", "p1"), ("Older", "erin", "2026-11-01 09:00", "Hi", "p0")]
COMMENTS = [("Nice", "Comment", "erin", "2026-12-01 09:00", "c1")]
RESOURCES = [("Servers", "DigitalProduct", "In scope", "", "r1")]
LEADER = ("Gary", "Leader", "Direct", "Person::g", "g")
TEAM = {"displayName": "IT", "qualifiedName": "Team::IT", "type": "Team", "teamType": "", "identifier": "",
        "description": "", "super_team": "", "sub_teams": [], "members": [LEADER], "roles": [], "complete": True}
KINDS = ["team", "project", "community"]


class Reads:
    """Reads that wait until they are released; each returns what rows holds for it by then."""

    def __init__(self):
        self.release, self.rows, self.threads = threading.Event(), {}, []

    def make(self, name, rows):
        """A read called name, returning rows unless a test changes them."""
        self.rows[name] = rows

        def read(guid):
            """Note the thread, wait to be released, and return the rows."""
            self.threads.append(threading.current_thread())
            rows = self.rows[name]
            assert self.release.wait(10)
            return rows

        return MagicMock(side_effect=read)


class HostApp(App):
    """Opens a team, project or community whose lists wait to be released."""

    def __init__(self, kind):
        super().__init__()
        self.kind, self.user_GUID, self.reads, self.told = kind, "g", Reads(), []
        self.get_team = MagicMock(return_value=TEAM)
        self.get_project_details = MagicMock(return_value=None)
        self.get_project_members = self.get_community_members = MagicMock(return_value=[LEADER])
        for name in KINDS:
            setattr(self, f"get_{name}_blog_posts", self.reads.make("posts", POSTS))
            setattr(self, f"get_{name}_comments", self.reads.make("comments", COMMENTS))
        self.get_project_resources = self.get_community_resources = self.reads.make("resources", RESOURCES)

    def notify(self, message, **kwargs):
        """Keep each message."""
        self.told.append(message)

    def on_mount(self):
        """Open the team, project or community."""
        screen = {"team": TeamScreen, "project": ProjectScreen, "community": CommunityScreen}[self.kind]
        self.push_screen(screen("guid", "IT"))

    def table(self, name):
        """The open screen's posts, comments, members or resources table."""
        return self.screen_stack[1].query_one(f"#{self.kind}_{name}_table", DataTable)

    @property
    def lists(self):
        """The names of the lists read in the background."""
        return ["posts", "comments"] + (["resources"] if self.kind != "team" else [])


async def until(condition):
    """Wait for condition() to be true."""
    end = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < end, "it never happened"
        await asyncio.sleep(0.01)
    await wait_for_idle(0)


@pytest.fixture(params=KINDS)
def app(request):
    """A host for each kind of screen; its reads are released at the end, so no thread is left waiting."""
    host = HostApp(request.param)
    yield host
    host.reads.release.set()


class TestBackgroundLists:
    async def test_the_screen_shows_before_its_lists(self, app):
        async with app.run_test(size=(140, 50)) as pilot:
            # every list is being read at once, each on its own thread and none on the screen's
            await until(lambda: len(app.reads.threads) == len(app.lists))
            assert len(set(app.reads.threads)) == len(app.lists)
            assert threading.current_thread() not in app.reads.threads
            assert app.table("members").row_count == 1
            assert all(app.table(name).loading and app.table(name).row_count == 0 for name in app.lists)
            app.reads.release.set()
            await pilot.pause()
            assert not any(app.table(name).loading for name in app.lists)
            assert [app.table(name).row_count for name in app.lists] == [2, 1, 1][:len(app.lists)]
            assert str(app.screen.query_one(f"#{app.kind}_post_text", Static).render()) == "All well"

    async def test_feedback_waits_for_the_posts(self, app):
        async with app.run_test(size=(140, 50)):
            await until(lambda: len(app.reads.threads) == len(app.lists))
            app.screen.query_one("#post_feedback_btn" if app.kind == "community" else f"#{app.kind}_post_feedback_btn").press()
            await until(lambda: app.told)
            assert app.told == ["The blog posts are still being read; try again in a moment"]
            if app.kind != "team":
                app.screen.query_one("#resource_feedback_btn" if app.kind == "community" else "#project_resource_feedback_btn").press()
                await until(lambda: len(app.told) > 1)
                assert app.told[1:] == ["The resources are still being read; try again in a moment"]
            app.reads.release.set()

    @pytest.mark.parametrize("app", ["team", "project"], indirect=True)   # communities can't be deleted here
    @pytest.mark.parametrize("posts, says", [(POSTS, "2 posts that will be lost"), (None, "hasn't been read")])
    async def test_delete_prompt_says_if_the_posts_are_not_counted(self, app, posts, says):
        app.reads.rows["posts"] = posts
        async with app.run_test(size=(140, 50)) as pilot:
            await until(lambda: len(app.reads.threads) == len(app.lists))
            button = app.screen.query_one(f"#delete_{app.kind}_btn")
            button.press()
            await until(lambda: isinstance(app.screen, ConfirmDeleteProjectScreen))
            assert isinstance(app.screen, ConfirmDeleteTeamScreen) is (app.kind == "team")
            assert "hasn't been read" in app.screen._what_goes()
            app.screen.dismiss(False)
            app.reads.release.set()
            await pilot.pause()
            assert not app.table("posts").loading
            button.press()
            await pilot.pause()
            assert says in app.screen._what_goes()

    async def test_reading_again_drops_the_older_read(self, app):
        async with app.run_test(size=(140, 50)) as pilot:
            await until(lambda: len(app.reads.threads) == len(app.lists))
            app.reads.rows["posts"] = [("Newest", "gary", "2026-12-02 09:00", "Just in", "p2"), *POSTS]
            app.screen._load_posts()
            await until(lambda: len(app.reads.threads) == len(app.lists) + 1)
            assert app.table("posts").loading
            app.reads.release.set()
            await pilot.pause()
            assert app.table("posts").row_count == 3 and not app.table("posts").loading

    async def test_closing_the_screen_drops_the_reads(self, app):
        async with app.run_test(size=(140, 50)) as pilot:
            await until(lambda: len(app.reads.threads) == len(app.lists))
            screen = app.screen
            await pilot.press("escape")
            await until(lambda: app.screen is not screen)
            app.reads.release.set()
            await pilot.pause()
            assert not app.workers and len(app.screen_stack) == 1
