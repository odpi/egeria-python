"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   Text from Egeria or a person is shown as typed, square brackets included, on each kind of screen: in tables,
   trees, headings, prompts, choices and notifications. Selecting a row still works with that text in it.
"""

from unittest.mock import MagicMock, patch

import pytest
from textual.app import App
from textual.widgets import DataTable as TextualDataTable, Input, Select, Static, Tree as TextualTree
from textual.widgets._toast import Toast

from my_egeria.my_egeria.my_profile import MyProfileApp
from CommunitiesScreen import ConfirmLeaveCommunityScreen
from CommunityScreen import (AddCommunityCommentScreen, CommunityScreen, ElementFeedbackScreen, NewBlogPostScreen,
                             RateElementScreen)
from ConnectionErrorScreen import ConnectionErrorScreen
from EditElementsScreens import ConfirmDeleteScreen
from FeedbackScreens import FeedbackScreen
from GenericDataViewScreen import GenericDataViewScreen
from MyNetworkScreen import ConfirmRemovePeerScreen
from plain_text import DataTable, Tree, plain_options, styled
from ProjectLinksScreen import AddProjectLinkScreen
from ProjectManageScreens import (ChangeAssignmentScreen, ConfirmDeleteProjectScreen, ConfirmRemoveMemberScreen,
                                  EditProjectScreen)
from ProjectRolesScreen import ConfirmRoleActionScreen, ProjectRolesScreen
from ProjectScreen import AddProjectCommentScreen, NewProjectBlogPostScreen, ProjectScreen
from ProjectsScreen import ConfirmLeaveProjectScreen
from ShowCommentsScreen import ShowCommentsScreen
from TeamHierarchyScreen import TeamHierarchyScreen
from TeamsScreen import ConfirmLeaveTeamScreen
from TeamScreen import TeamScreen
from TechnologyTypeScreens import TechnologyTypeOptionsScreen, TechnologyTypesScreen

from test_bookmarks_handler import BookmarksHostApp
from test_community_handler import CommunitiesHostApp
from test_network_handler import NetworkHostApp
from test_project_handler import ProjectsHostApp, _link_row
from test_team_handler import DummyApp as TeamsApp, TeamHostApp, TeamsHostApp, client  # noqa: F401

TEXTS = ["[/x]", "[b]x[/b]", "Ordinary text"]
# Text that is easy to lose: an unfinished tag, a backslash, a variable, an emoji code, a link
AWKWARD = ["[red", "ends with \\", "\\[b]q", "costs $5, $name [$primary]", ":smile:", "[@click=app.quit]z[/]", "a[/]b"]

each_text = pytest.mark.parametrize("text", TEXTS)


def cells(table):
    """Each row of the table as it is drawn."""
    return [[str(cell) for cell in table._compute_row_renderables(i).cells] for i in range(table.row_count)]


def labels(node):
    return [str(node.label)] + [label for child in node.children for label in labels(child)]


def shown(screen):
    """All the text the screen draws in its headings, tables and trees."""
    found = [str(static.render()) for static in screen.query(Static)]
    found += [cell for table in screen.query(TextualDataTable) for row in cells(table) for cell in row]
    found += [label for tree in screen.query(TextualTree) for label in labels(tree.root)]
    return "\n".join(found)


class HostApp(App):
    """Shows one screen, and keeps what it returns."""
    user_GUID = "g"

    def __init__(self, screen):
        super().__init__()
        self.under_test, self.result = screen, None

    def on_mount(self):
        self.push_screen(self.under_test, callback=lambda result: setattr(self, "result", result))


class TestHelpers:
    @pytest.mark.parametrize("text", TEXTS + AWKWARD)
    async def test_tables_and_trees(self, text):
        class Tables(App):
            def compose(self):
                yield DataTable(id="table", cursor_type="row")
                yield Tree(text, id="tree")

            def on_data_table_row_selected(self, event):
                picked.append(event.data_table.get_row(event.row_key))

        app, picked = Tables(), []
        async with app.run_test() as pilot:
            table = app.query_one("#table", DataTable)
            table.add_columns(text, "Number", "Nothing")
            table.add_row(text, 1.5, None, key="one")
            table.add_row("two", 2, None, key="two", height=None)
            app.query_one("#tree", Tree).root.add_leaf(text)
            table.focus()
            await pilot.pause()
            assert cells(table) == [[text, "1.50", ""], ["two", "2", ""]]
            assert [str(column.label) for column in table.columns.values()] == [text, "Number", "Nothing"]
            # Read back, a cell is what was added, not Text
            assert table.get_row_at(0) == table.get_row("one") == [text, 1.5, None]
            assert type(table.get_row_at(0)[0]) is str
            await pilot.press("enter")
            await pilot.pause()
            assert picked == [[text, 1.5, None]]
            assert labels(app.query_one("#tree", Tree).root) == [text, text]

    def test_take_a_type_as_textuals_own_do(self):
        # Used in signatures, which Python before 3.14 evaluates on import
        assert issubclass(Tree[str].__origin__, TextualTree) and issubclass(DataTable[str].__origin__, TextualDataTable)

    async def test_a_one_line_row_shows_the_first_line(self):
        class OneTable(App):
            def compose(self):
                yield DataTable()

        async with OneTable().run_test() as pilot:
            table = pilot.app.query_one(DataTable)
            table.add_columns("Text")
            table.add_row("first [1]\nsecond")
            table.add_row("first [1]\nsecond", height=2)
            await pilot.pause()
            assert cells(table) == [["first [1]"], ["first [1]\nsecond"]]

    @pytest.mark.parametrize("text", TEXTS + AWKWARD)
    def test_styled_formats_our_words_only(self, text):
        content = styled("[b]Leave $name?[/b] [dim]really[/dim]", name=text)
        assert content.plain == f"Leave {text}? really"
        assert [(span.start, str(span.style)) for span in content.spans] == [(0, "b"), (len(text) + 8, "dim")]

    @pytest.mark.parametrize("text", TEXTS + AWKWARD)
    async def test_choices(self, text):
        class Choices(App):
            def compose(self):
                yield Select(plain_options([(text, "value"), ("Other", "other")]), value="value", allow_blank=False)

        async with Choices().run_test() as pilot:
            select = pilot.app.query_one(Select)
            assert text in shown(select)
            select.focus()
            await pilot.press("enter", "down", "enter")
            await pilot.pause()
            assert select.value == "other"


@each_text
class TestNotifications:
    async def test_as_typed(self, text):
        with patch.object(MyProfileApp, "on_mount", return_value=None):
            app = MyProfileApp()
            async with app.run_test(notifications=True) as pilot:
                app.notify(f"{text} was created")
                app.screen.notify(f"{text} was deleted", severity="error", timeout=9)
                await pilot.pause()
                toasts = [str(toast.render()) for toast in app.screen.query(Toast)]
                assert toasts == [f"{text} was created", f"{text} was deleted"]


@each_text
class TestProjects:
    @staticmethod
    def _host(text):
        app = ProjectsHostApp([(text, text, "Direct", text, "proj-1")])
        app.search_projects.return_value = [(text, text, text, "proj-9")]
        app.posts = [(text, text, "2026-12-01 09:00", text, "p1"), ("Next", "erin", "2026-11-01 09:00", "More", "p2")]
        app.comments = [(text, "Question", text, "2026-12-01 09:00", "c1")]
        app.resources = [(text, "Asset", text, text, "r1")]
        app.details.update({"displayName": text, "description": text, "mission": text, "projectStatus": text})
        app.get_project_members.return_value = [(text, "Leader", text, text, "g")]
        app.get_element_feedback = MagicMock(return_value=None)
        for role in app.roles:
            role.update(name=text, description=text, holders=[(text, text, "e")])
        app.link_graph = {"proj-1": {"name": text, "children": [_link_row("sub", text, "Task", text, text, text, text)]},
                          "sub": {"name": text}}
        return app

    async def test_the_lists(self, text):
        app = self._host(text)
        async with app.run_test(size=(140, 60)) as pilot:
            await pilot.pause()
            app.screen.query_one("#project_search_input", Input).focus()
            await pilot.press("*", "enter")
            await pilot.pause()
            for table_id in ("#my_projects_table", "#projects_found_table"):
                assert cells(app.screen.query_one(table_id))[0][0] == text
            app.screen.query_one("#my_projects_table").focus()
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, ProjectScreen) and app.screen.project_guid == "proj-1"

    async def test_the_project(self, text):
        app = self._host(text)
        async with app.run_test(size=(140, 60)) as pilot:
            await app.push_screen(ProjectScreen("proj-1", "Old name"))
            await pilot.pause()
            screen = app.screen
            for table in ("posts", "members", "resources", "comments"):
                assert text in cells(screen.query_one(f"#project_{table}_table"))[0], table
            for static in ("title", "post_text"):
                assert str(screen.query_one(f"#project_{static}").render()) == text
            assert f"Description: {text}\nMission: {text}" in str(screen.query_one("#project_details_about").render())
            screen.query_one("#project_posts_table").focus()
            await pilot.press("down")
            await pilot.pause()
            assert str(screen.query_one("#project_post_text").render()) == "More"
            await pilot.press("up", "enter")
            await pilot.pause()
            assert isinstance(app.screen, ElementFeedbackScreen)
            assert (app.screen.element_guid, app.screen.element_name) == ("p1", f"Blog post: {text}")
            assert text in shown(app.screen)

    async def test_the_roles_and_links(self, text):
        app = self._host(text)
        async with app.run_test(size=(140, 60)) as pilot:
            await app.push_screen(ProjectScreen("proj-1", text))
            await pilot.pause()
            await pilot.press("ctrl+a")
            await pilot.pause()
            assert isinstance(app.screen, ProjectRolesScreen)
            assert cells(app.screen.query_one("#project_roles_table"))[0][0] == text
            assert cells(app.screen.query_one("#role_holders_table"))[0][0] == text
            assert str(app.screen.query_one("#project_role_text").render()).startswith(f"{text}: 1 holder(s)")
            await pilot.press("escape", "ctrl+l")
            await pilot.pause()
            tree = app.screen.query_one("#project_links_tree", Tree)
            sub = next(n for b in tree.root.children for n in b.children)
            assert str(sub.label) == f"{text}  Task · {text} · {text}"
            assert str(tree.root.label).startswith(text)
            tree.move_cursor(sub)
            await pilot.pause()
            assert f"Link description: {text}" in str(app.screen.query_one("#project_link_text").render())


@each_text
class TestCommunities:
    async def test_the_lists_and_the_community(self, text):
        app = CommunitiesHostApp([(text, text, "Direct", text, "comm-1")])
        app.posts = [(text, text, "2026-12-01 09:00", text, "p1")]
        app.comments = [(text, "Question", text, "2026-12-01 09:00", "c1")]
        app.resources = [(text, "Asset", text, text, "r1")]
        app.get_community_members.return_value = [(text, "Contributor", text, text, "g")]
        app.feedback.update(comments=[(text, "Question", text, "", "f1")], ratings=[("★", text, text, "")], note=text)
        async with app.run_test(size=(140, 60)) as pilot:
            await pilot.pause()
            assert cells(app.screen.query_one("#my_communities_table"))[0][0] == text
            app.screen.query_one("#my_communities_table").focus()
            await pilot.press("enter")
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, CommunityScreen) and screen.community_guid == "comm-1"
            for table in ("posts", "members", "resources", "comments"):
                assert text in cells(screen.query_one(f"#community_{table}_table"))[0], table
            for static in ("title", "post_text"):
                assert str(screen.query_one(f"#community_{static}").render()) == text
            screen.query_one("#community_posts_table").focus()
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, ElementFeedbackScreen) and app.screen.element_guid == "p1"
            for table in ("ratings", "comments"):
                assert text in cells(app.screen.query_one(f"#element_{table}_table"))[0], table
            assert str(app.screen.query_one("#feedback_summary").render()).endswith(f"\n{text}")


@each_text
class TestTeams:
    @staticmethod
    def _team(text):
        team = TeamsApp().get_team("team")
        team.update(displayName=text, description=text, teamType=text, super_team=text, sub_teams=[text])
        team["members"] = [(text, "Leader", text, text, "gary")]
        for role in team["roles"]:
            role["name"] = text
        return team

    async def test_the_team(self, client, text):  # noqa: F811
        app = TeamHostApp(self._team(text))
        app.posts = [(text, text, "2026-12-01 09:00", text, "p1")]
        app.comments = [(text, "Comment", text, "2026-12-01 09:00", "c1")]
        app.get_element_feedback.side_effect = None
        async with app.run_test(size=(140, 60)) as pilot:
            await pilot.pause()
            screen = app.screen
            for table in ("posts", "members", "roles", "comments"):
                assert text in cells(screen.query_one(f"#team_{table}_table"))[0], table
            for static in ("title", "post_text"):
                assert str(screen.query_one(f"#team_{static}").render()) == text
            assert f"Description: {text}\nPart of: {text}\nSub-teams: {text}" == \
                str(screen.query_one("#team_details_place").render())
            screen.query_one("#team_posts_table").focus()
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, ElementFeedbackScreen) and app.screen.element_guid == "p1"

    async def test_the_lists(self, text):
        app = TeamsHostApp(mine=[(text, text, text, text, "team-1")])
        async with app.run_test(size=(140, 60)) as pilot:
            await pilot.pause()
            assert text in cells(app.screen.query_one("#my_teams_table"))[0]
            app.screen.query_one("#my_teams_table").focus()
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, TeamScreen) and app.screen.team_guid == "team-1"

    async def test_the_hierarchy(self, text):
        team = {"guid": "it", "name": text, "type": text, "description": text}
        app = HostApp(TeamHierarchyScreen("it", text))
        app.get_team_chain = lambda guid: ([{**team, "subs": [{**team, "guid": "sub"}]}], True)
        app.get_team_links = lambda guid: {"subs": []}
        async with app.run_test(size=(140, 60)) as pilot:
            await pilot.pause()
            await pilot.pause()
            tree = app.screen.query_one("#team_hierarchy_tree", Tree)
            assert labels(tree.root) == [f"{text}  ◀ this team  {text}", f"{text}  {text}"]
            assert str(app.screen.query_one("#team_hierarchy_text").render()) == f"{text}\nType: {text}\nDescription: {text}"


@each_text
class TestOtherScreens:
    async def test_network(self, text):
        app = NetworkHostApp([(text, text, text, text, "peer-1", text)])
        app.search_people.return_value = [(text, "found-1", text)]
        app.get_peer_details.return_value = ([{"name": text}], [{"name": text}])
        async with app.run_test(size=(140, 60)) as pilot:
            await pilot.pause()
            screen = app.screen
            assert text in cells(screen.query_one("#my_network_table"))[0]
            screen.query_one("#my_network_table").focus()
            screen.action_view_details()
            await pilot.pause()
            assert str(screen.query_one("#peer_details_heading").render()) == f"Details for {text}"
            assert text in cells(screen.query_one("#peer_communities_table"))[0]
            screen.query_one("#people_search_input").focus()
            await pilot.press("*", "enter")
            await pilot.pause()
            screen.query_one("#people_found_table").focus()
            await pilot.press("enter")
            await pilot.pause()
            assert screen.selected_person == (text, "found-1")
            assert f"Add {text} ({text}) to your network" in shown(screen)

    async def test_bookmarks(self, text):
        app = BookmarksHostApp([(text, "Asset", "asset-1")])
        async with app.run_test() as pilot:
            await pilot.pause()
            assert cells(app.screen.query_one("#my_bookmark_table")) == [[text, "Asset", "asset-1"]]

    async def test_comments_and_responses(self, text):
        rows = {"kind": "json", "data": [{"Description": text, "Comment Guid": "c1", "Qualified Name": text,
                                          "Display Name": text}]}
        with patch("ShowCommentsScreen.exec_report_spec", return_value=rows):
            app = HostApp(ShowCommentsScreen(selected_comment_guid="c0"))
            async with app.run_test(size=(140, 60)) as pilot:
                await pilot.pause()
                table = app.screen.query_one("#show_comments_dt")
                assert cells(table) == [[text, "c1", text, text]]
                table.focus()
                await pilot.press("enter")
                await pilot.pause()
                assert app.screen.highlighted_comment_guid == "c1"

    async def test_sample_data(self, text):
        app = HostApp(GenericDataViewScreen({text: text}, text, text))
        async with app.run_test(size=(140, 60)) as pilot:
            await pilot.pause()
            assert cells(app.screen.query_one("#generic_data_view_table")) == [[text, text]]
            assert f"Qualified Name: {text}" in shown(app.screen)

    async def test_technology_types(self, text):
        app = HostApp(TechnologyTypeOptionsScreen("guid", text, text, "user", "pwd", 0, [{"displayName": text}],
                                                  [{"displayName": text}]))
        async with app.run_test(size=(140, 60)) as pilot:
            await pilot.pause()
            assert f"Description: {text}" in shown(app.screen) and f"Technology Type: {text}" in shown(app.screen)
            options = app.screen.query_one("#template_options")
            assert options.get_option_at_index(0).prompt == text
            assert text in "".join(segment.text for y in range(options.size.height) for segment in options.render_line(y))

    async def test_prompts(self, text):
        """The headings and questions of the smaller screens."""
        details = {"displayName": text, "kind": "Project", "projectStatus": text, "projectHealth": text}
        screens = [
            ConfirmLeaveCommunityScreen(text), NewBlogPostScreen(text), AddCommunityCommentScreen(text),
            RateElementScreen(text), ConfirmLeaveProjectScreen(text), NewProjectBlogPostScreen(text),
            AddProjectCommentScreen(text), ConfirmLeaveTeamScreen(text, text), ConfirmRemovePeerScreen(text),
            ConfirmDeleteScreen(text, "guid"), FeedbackScreen("Main", text), EditProjectScreen(text, details, {}),
            ChangeAssignmentScreen(text, text, text), ConfirmRemoveMemberScreen(text, text),
            ConfirmDeleteProjectScreen(text, 1, 1), ConfirmRoleActionScreen(text, text, text, "Delete"),
            AddProjectLinkScreen("p", text, {}, [text], "parents"), ConnectionErrorScreen(text),
        ]
        app = App()
        async with app.run_test(size=(140, 60)) as pilot:
            for screen in screens:
                await app.push_screen(screen)
                await pilot.pause()
                assert text in shown(screen), type(screen).__name__
                app.pop_screen()
