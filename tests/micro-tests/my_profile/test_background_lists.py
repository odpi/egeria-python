"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   Tests that a team, project or community shows before its blog, comments and resources are read.

   Author: Peter Coldicott
"""

import asyncio
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from textual._wait import wait_for_idle
from textual.app import App
from textual.widgets import Static

import background_lists
from background_lists import read_on_daemon_thread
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
# Quits while a read that would take a minute is under way
QUIT_DURING_A_READ = """
import time
from textual.app import App
from textual.screen import Screen
from background_lists import BackgroundLists
from plain_text import DataTable

class Lists(BackgroundLists, Screen):
    def compose(self):
        yield DataTable(id="rows")
    def on_mount(self):
        self.load_list("rows", self.read, print)
    def read(self):
        self.app.call_from_thread(self.app.exit)
        time.sleep(60)

class Host(App):
    def on_mount(self):
        self.push_screen(Lists())

Host().run(headless=True)
print("quit")
"""
# The same for Shop for Data's catalogs, all five of them
QUIT_SHOPPING = """
import threading, time
from textual.app import App
import shop_for_data_handler as shop

started = []

class Host(App, shop.ShopForDataMixin):
    user_name, user_password, view_server, platform_url = "u", "p", "v", "https://127.0.0.1:1"
    async def on_mount(self):
        await self.handle_shop_for_data_option()

def read(**kwargs):
    started.append(kwargs["format_set_name"])
    if len(started) == 5:
        app.call_from_thread(app.exit)
    time.sleep(60)

shop.exec_report_spec = read
app = Host()
app.run(headless=True)
print(len(set(started)), "quit")
"""
KINDS = ["team", "project", "community"]


class Reads:
    """Reads that wait until they are released; each returns what rows holds for it by then."""

    def __init__(self):
        self.release, self.rows, self.threads = threading.Event(), {}, []
        # What decides what the user may do; not held up unless a test clears it
        self.first = threading.Event()
        self.first.set()

    def make_first(self, result):
        """A read of the element or its members, returning result."""
        def read(guid):
            """Wait to be released, and return the result."""
            assert self.first.wait(10)
            return result

        return MagicMock(side_effect=read)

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
        self.get_team = self.reads.make_first(TEAM)
        self.get_project_details = MagicMock(return_value=None)
        self.get_project_members = self.get_community_members = self.reads.make_first([LEADER])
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
    host.reads.first.set()


class TestReadOnDaemonThread:
    async def test_returns_the_rows_or_raises(self):
        assert await read_on_daemon_thread(lambda: [1]) == [1]
        with pytest.raises(ZeroDivisionError):
            await read_on_daemon_thread(lambda: 1 / 0)

    @pytest.mark.parametrize("script", [QUIT_DURING_A_READ, QUIT_SHOPPING])
    def test_quitting_does_not_wait_for_a_read(self, script):
        ended = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=30,
                               cwd=Path(background_lists.__file__).parent)
        assert (ended.returncode, ended.stdout.strip()[-4:], ended.stderr) == (0, "quit", "")

    @pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")
    def test_a_read_that_ends_after_the_app_is_harmless(self):
        release, threads = threading.Event(), []

        def read():
            """Outlive the loop that asked."""
            threads.append(threading.current_thread())
            release.wait(10)

        async def leave():
            """Stop waiting for the read."""
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(read_on_daemon_thread(read), 0.1)

        asyncio.run(leave())
        release.set()
        threads[0].join(10)
        assert not threads[0].is_alive()


class TestOpening:
    """Before what decides what the user may do has been read."""
    ACTIONS = {"team": ["join", "edit_team", "add_member", "remove_member", "change_member", "roles", "hierarchy",
                        "new_blog_post", "add_comment"],
               "project": ["join", "edit_project", "record_progress", "add_member", "remove_member",
                           "change_assignment", "roles", "linked_projects", "delete_project"],
               "community": ["join"]}
    CONTROLS = {"team": ["team_member_buttons", "team_join_controls"],
                "project": ["project_team_buttons", "project_join_controls"], "community": ["community_join_controls"]}

    async def test_actions_wait_for_it(self, app):
        app.reads.first.clear()
        async with app.run_test(size=(140, 50)) as pilot:
            await wait_for_idle(0)
            screen = app.screen
            assert all(app.table(name).loading for name in ["members", *app.lists])
            screen.query_one("#post_feedback_btn" if app.kind == "community" else f"#{app.kind}_post_feedback_btn").press()
            await until(lambda: app.told)
            assert app.told.pop() == "The blog posts are still being read; try again in a moment"
            assert not any(screen.query_one(f"#{name}").display for name in self.CONTROLS[app.kind])
            assert all(button.disabled for button in screen.query("#edit_team_btn, #delete_team_btn, #team_roles_btn, "
                                                                  "#edit_project_btn, #record_progress_btn, #delete_project_btn"))
            for action in self.ACTIONS[app.kind]:
                getattr(screen, f"action_{action}")()
                assert app.told.pop() == f"The {app.kind} is still being read; try again in a moment", action
            await wait_for_idle(0)
            assert app.screen is screen and not app.told
            app.reads.first.set()
            app.reads.release.set()
            await pilot.pause()
            assert app.table("members").row_count == 1 and not screen.still_opening()
            if app.kind != "community":
                assert not screen.query_one(f"#delete_{app.kind}_btn").disabled
                assert screen.query_one(f"#{self.CONTROLS[app.kind][0]}").display

    async def test_the_screen_can_be_closed(self, app):
        app.reads.first.clear()
        async with app.run_test(size=(140, 50)) as pilot:
            await wait_for_idle(0)
            await pilot.press("escape")
            await until(lambda: len(app.screen_stack) == 1)
            app.reads.first.set()
            await pilot.pause()

    @pytest.mark.parametrize("app", ["team"], indirect=True)
    @pytest.mark.parametrize("moved_to", [None, "team_hierarchy_btn"])
    async def test_the_members_list_is_selected_unless_the_user_moved(self, app, moved_to):
        app.reads.first.clear()
        app.reads.release.set()
        async with app.run_test(size=(140, 50)) as pilot:
            await wait_for_idle(0)
            if moved_to:
                app.screen.query_one(f"#{moved_to}").focus()
            await wait_for_idle(0)
            app.reads.first.set()
            await pilot.pause()
            assert app.focused.id == (moved_to or "team_members_table")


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
            for button, what in self._feedback_buttons(app):
                app.screen.query_one(button).press()
                await until(lambda: app.told)
                assert app.told.pop() == f"The {what} are still being read; try again in a moment"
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

    @pytest.mark.parametrize("app", ["team", "project"], indirect=True)
    async def test_delete_prompt_does_not_use_an_old_count(self, app):
        app.reads.rows["posts"] = []
        app.reads.release.set()
        async with app.run_test(size=(140, 50)) as pilot:
            await pilot.pause()
            app.reads.release.clear()
            app.screen._load_posts()   # as after adding a post
            app.screen.query_one(f"#delete_{app.kind}_btn").press()
            await until(lambda: isinstance(app.screen, ConfirmDeleteProjectScreen))
            assert "hasn't been read" in app.screen._what_goes()
            app.reads.release.set()

    async def test_feedback_after_a_failed_read(self, app):
        app.reads.rows["posts"] = app.reads.rows["resources"] = None
        app.reads.release.set()
        async with app.run_test(size=(140, 50)) as pilot:
            await pilot.pause()
            for button, what in self._feedback_buttons(app):
                app.screen.query_one(button).press()
                await pilot.pause()
                assert app.told.pop() == f"The {what} couldn't be read"

    async def test_rows_stay_usable_if_reading_them_again_fails(self, app):
        app.reads.release.set()
        async with app.run_test(size=(140, 50)) as pilot:
            await pilot.pause()
            app.reads.rows["posts"] = None
            app.screen._load_posts()
            await pilot.pause()
            assert app.table("posts").row_count == 2
            assert app.screen.list_unavailable(f"{app.kind}_posts_table", "blog posts") is False and not app.told

    @staticmethod
    def _feedback_buttons(app):
        """The screen's feedback buttons, with what each one's list holds."""
        prefix = "" if app.kind == "community" else f"{app.kind}_"
        buttons = [(f"#{prefix}post_feedback_btn", "blog posts"), (f"#{prefix}resource_feedback_btn", "resources")]
        return buttons[:1] if app.kind == "team" else buttons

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

    @pytest.mark.parametrize("held", ["first", "release"])
    async def test_reads_that_end_while_the_screen_closes_are_dropped(self, app, held):
        """The tables leave the screen a moment before its reads are cancelled, so end the reads at each moment."""
        gate = getattr(app.reads, held)
        app.reads.release.set()
        async with app.run_test(size=(140, 50)):
            await wait_for_idle(0)
            open_screen = type(app.screen)
            await app.pop_screen()
            for turns in range(20):
                gate.clear()
                await app.push_screen(open_screen("guid", "IT"))
                await until(lambda: app.table("members").loading if held == "first" else
                            app.table("posts").loading and not app.table("members").loading)
                threads = [thread for thread in threading.enumerate() if thread.name == "my-egeria-read"]
                assert threads
                closed = app.pop_screen()
                for _ in range(turns):
                    await asyncio.sleep(0)
                gate.set()
                for thread in threads:
                    thread.join(10)
                await closed
                await wait_for_idle(0)
                assert not app.workers and app.is_running, f"closing stopped the app after {turns} turns"
