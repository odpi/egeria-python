"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides the Team view screen (details, members, roles, blog posts and
   comments) for My Profile.

   Author: Peter Coldicott
"""
from textual import events, on
from textual.app import ComposeResult
from textual.containers import Horizontal, ScrollableContainer, Vertical
from textual.content import Content
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Select, Static

from background_lists import BackgroundLists
from CommunityScreen import COMMENTS_HEADING, ElementFeedbackScreen
from paging_support import heading_count, is_complete, none_words
from plain_text import DataTable, plain_options, styled
from profile_utils import set_screen_heading
from ProjectManageScreens import AddProjectMemberScreen, ChangeAssignmentScreen, ConfirmRemoveMemberScreen
from ProjectScreen import AddProjectCommentScreen, NewProjectBlogPostScreen
from TeamHierarchyScreen import TeamHierarchyScreen
from TeamManageScreens import ConfirmDeleteTeamScreen, EditTeamScreen
from TeamRolesScreen import TeamRolesScreen

# The blog list's heading; count is heading_count's words
POSTS_HEADING = ("[b]Latest blog posts / notes[/b]{count}  [dim]with this list selected, ctrl+n adds a post; Enter or "
                 "ctrl+o gives feedback on one[/dim]")
# The assignment type that lets a member manage the team
LEADER_ASSIGNMENT_TYPE = "Leader"
# The "Join as" choice for a member with no role of their own: the team's shared member role
PLAIN_MEMBER = ""
# The parts a leader can give someone in the team
MEMBER_TYPES = ["Contributor", LEADER_ASSIGNMENT_TYPE]
# The qualified name of a team's shared member role
MEMBER_ROLE_QN = "TeamMembers::{team_qualified_name}"


def can_lead_team(members: list | None, user_guid: str) -> bool:
    """True if the user is one of the team's leaders.

    members holds the (name, assignment types, member through, qualified name, GUID) rows that get_team
    returns, where assignment types is a ", "-separated list.
    """
    return any(row[4] == user_guid and LEADER_ASSIGNMENT_TYPE in str(row[1]).split(", ") for row in members or [])


def leaves_no_leader(members: list, person_guid: str) -> bool:
    """True if the team would have no leader without this person."""
    return not any(can_lead_team([row], row[4]) for row in members if row[4] != person_guid)


def joinable_roles(team: dict) -> list[tuple[str, str]]:
    """The "Join as" choices as (label, role GUID): a plain member, then each of the team's other roles. Leading
    roles are left out, because a team's leaders choose its leaders; so is the shared member role, which is what
    a plain member gets."""
    shared = MEMBER_ROLE_QN.format(team_qualified_name=team["qualifiedName"])
    return [("Member", PLAIN_MEMBER)] + [
        (role["name"], role["guid"]) for role in team["roles"]
        if role["assignment_type"] != LEADER_ASSIGNMENT_TYPE and role["qualified_name"] != shared]


def team_columns(team: dict) -> tuple[Content, Content]:
    """The Details panel's two columns: what the team is, and its description and place in the
    hierarchy."""
    def line(label: str, value: str) -> Content:
        """One 'Label: value' line, with an unset value shown dimmed."""
        return styled(f"[b]{label}:[/b] $value" if value else f"[b]{label}:[/b] [dim]not set[/dim]", value=value)

    about = [line("Kind", team["type"]), line("Team Type", team["teamType"]), line("Identifier", team["identifier"]),
             line("Qualified Name", team["qualifiedName"])]
    place = [line("Description", team["description"]), line("Part of", team["super_team"] or "no other team"),
             line("Sub-teams", ", ".join(team["sub_teams"]) or "none")]
    return Content("\n").join(about), Content("\n").join(place)


class TeamScreen(BackgroundLists, ModalScreen):
    """One team: its details, members, roles, blog and comments; joining it; posting to its blog and commenting on
    it; and, for its leaders, editing its details, adding, changing and removing members, and deleting it. Team Roles opens a TeamRolesScreen, where they manage
    its named roles, and Hierarchy a TeamHierarchyScreen, where they manage the teams it is linked to.

    The Egeria work is done by the app's TeamsMixin (get_team, join_team, update_team, set_team_member,
    remove_team_member, delete_team, get_team_blog_posts, add_team_blog_post, get_team_comments) and
    add_element_comment; this screen only drives it. The team is read once the screen is up, then its blog and comments. Dismisses with 200 to go back to the teams list,
    or 210 to go on to the main screen. joined is True once the user has joined the team from this screen, edited
    once they have changed its details, members, roles or links to other teams, and deleted once they have deleted it.
    """

    BINDINGS = [
        ("escape", "back", "Back"),
        ("q", "quit", "Main Menu"),
        ("ctrl+w", "join", "Join Team"),
        ("ctrl+t", "edit_team", "Edit Team"),
        ("ctrl+n", "add_item", "New Member / Post / Comment"),
        ("ctrl+d", "remove_member", "Remove Member"),
        ("ctrl+a", "roles", "Team Roles"),
        ("ctrl+l", "hierarchy", "Hierarchy"),
        ("ctrl+o", "post_feedback", "Feedback on Post"),
    ]

    CSS_PATH = "my_profile.tcss"
    ELEMENT = "team"
    # The members list takes the focus once it is read
    AUTO_FOCUS = ""

    def __init__(self, team_guid: str, team_name: str, *args, **kwargs):
        """Store the GUID and name of the team to show."""
        kwargs.setdefault("id", "team_screen")
        super().__init__(*args, **kwargs)
        self.team_guid = team_guid
        self.team_name = team_name
        # The team as get_team returned it; None until read, or if it couldn't be
        self.team: dict | None = None
        self.joined = False
        self.edited = False
        self.deleted = False
        # Full text of each blog post, by GUID, shown below the posts table
        self.post_text: dict[str, str] = {}
        # The table last focused, which decides what ctrl+n adds
        self.last_active_table = "team_members_table"

    def compose(self) -> ComposeResult:
        """Build the details, members, roles, blog posts and comments sections."""
        yield Header(show_clock=True)
        yield Static(self.team_name, classes="span-3", id="team_title", markup=False)
        yield Vertical(
            Static("[b]Details[/b]  [dim]ctrl+t edits them (team leaders only); ctrl+l shows the teams above and "
                   "below it[/dim]"),
            Horizontal(
                Static("", id="team_details_about", classes="team_details_column"),
                Static("", id="team_details_place", classes="team_details_column"),
                id="team_details_columns",
            ),
            Horizontal(
                Button("Hierarchy", id="team_hierarchy_btn", variant="primary"),
                Button("Edit Team", id="edit_team_btn", variant="primary", disabled=True),
                Button("Delete Team", id="delete_team_btn", variant="error", disabled=True),
                Static("", id="team_edit_text"),
                id="team_details_buttons",
            ),
            id="team_details_container",
        )
        yield ScrollableContainer(
            Static("[b]Members[/b]  [dim](everyone who holds one of the team's roles; leaders: with this list selected "
                   "ctrl+n adds, Enter changes, ctrl+d removes)[/dim]"),
            DataTable(id="team_members_table", zebra_stripes=True, cursor_type="row"),
            Static("", id="team_membership_text", markup=False),
            Horizontal(
                Select([("Member", PLAIN_MEMBER)], value=PLAIN_MEMBER, allow_blank=False, id="team_join_role"),
                Button("Join Team", id="team_join_btn", variant="primary"),
                id="team_join_controls",
            ),
            Horizontal(
                Button("Add Member", id="add_team_member_btn", variant="primary"),
                Button("Change Type", id="change_team_member_btn", variant="primary"),
                Button("Remove", id="remove_team_member_btn", variant="error"),
                id="team_member_buttons",
            ),
            id="team_members_container",
        )
        yield ScrollableContainer(
            Static("[b]Roles[/b]  [dim](linked to the team; Enter or ctrl+a shows who holds them, and lets leaders "
                   "manage them)[/dim]"),
            DataTable(id="team_roles_table", zebra_stripes=True, cursor_type="row"),
            Button("Team Roles", id="team_roles_btn", variant="primary"),
            id="team_roles_container",
        )
        yield ScrollableContainer(
            Static(POSTS_HEADING.format(count=""), id="team_posts_heading"),
            DataTable(id="team_posts_table", zebra_stripes=True, cursor_type="row"),
            Static("", id="team_post_text", markup=False),
            Horizontal(
                Button("New Blog Post", id="new_team_blog_post_btn", variant="primary"),
                Button("Feedback on Post", id="team_post_feedback_btn", variant="primary"),
                id="team_blog_buttons",
            ),
            id="team_blog_container",
        )
        yield ScrollableContainer(
            Static(COMMENTS_HEADING.format(count=""), id="team_comments_heading"),
            DataTable(id="team_comments_table", zebra_stripes=True, cursor_type="row"),
            Button("Add Comment", id="add_team_comment_btn", variant="primary"),
            id="team_comments_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading, add each table's columns, and start reading the team."""
        set_screen_heading(self, f"Team - {self.team_name}")
        self.query_one("#team_members_table", DataTable).add_columns(
            "Name", "Assignment Type", "Member Through", "Qualified Name", "GUID")
        self.query_one("#team_roles_table", DataTable).add_columns(
            "Role", "Assignment Type", "Held By", "Type", "GUID")
        self.query_one("#team_posts_table", DataTable).add_columns("Title", "Author", "Posted", "GUID")
        self.query_one("#team_comments_table", DataTable).add_columns("Comment", "Type", "Author", "Posted", "GUID")
        # What the user may do isn't known until the team is read
        self.query_one("#team_details_about", Static).update("[dim]Reading the team...[/dim]")
        self.query_one("#team_roles_btn", Button).disabled = True
        self.query_one("#team_member_buttons", Horizontal).display = False
        self.query_one("#team_join_controls", Horizontal).display = False
        # The blog and comments are read after the team, but they are on their way too
        self.load_first(["team_members_table", "team_roles_table", "team_posts_table", "team_comments_table"],
                        [lambda: self.app.get_team(self.team_guid)], self._show_first)

    def _show_first(self, team: dict | None) -> None:
        """Show the team, start reading its blog and comments, and select the members list unless the user has
        already moved to something else."""
        self._show_team(team)
        if team is not None:
            self._load_posts()
            self._load_comments()
        if self.focused is None:
            self.query_one("#team_members_table", DataTable).focus()

    def _load_team(self) -> None:
        """Read the team again after a change, and show it."""
        self._show_team(self.app.get_team(self.team_guid))

    def _show_team(self, team: dict | None) -> None:
        """Show the team's details, members and roles, or say it couldn't be read, and offer a leader's controls
        to its leaders."""
        self.team = team
        leads = self.team is not None and can_lead_team(self.team["members"], self.app.user_GUID)
        for button in ("#edit_team_btn", "#delete_team_btn"):
            self.query_one(button, Button).disabled = not leads
        self.query_one("#team_roles_btn", Button).disabled = self.team is None
        self.query_one("#team_member_buttons", Horizontal).display = leads
        self.query_one("#team_edit_text", Static).update(
            "" if leads else "[dim]Only the team's leaders can edit it or manage its members[/dim]")
        if self.team is None:
            self.query_one("#team_details_about", Static).update("[dim]The team could not be read[/dim]")
            self.query_one("#team_join_controls", Horizontal).display = False
            return
        if self.team["displayName"] and self.team["displayName"] != self.team_name:
            self.team_name = self.team["displayName"]
            self.query_one("#team_title", Static).update(self.team_name)
            set_screen_heading(self, f"Team - {self.team_name}")
        about, place = team_columns(self.team)
        self.query_one("#team_details_about", Static).update(about)
        self.query_one("#team_details_place", Static).update(place)

        members_table = self.query_one("#team_members_table", DataTable)
        members_table.clear()
        for row in self.team["members"]:
            members_table.add_row(*row, key=row[4])
        roles_table = self.query_one("#team_roles_table", DataTable)
        roles_table.clear()
        for role in self.team["roles"]:
            held_by = len(role["holders"])
            roles_table.add_row(role["name"], role["assignment_type"], f"{held_by} {'person' if held_by == 1 else 'people'}",
                                role["type"], role["guid"], key=role["guid"])
        self.query_one("#team_membership_text", Static).update(self._membership_text())
        self.query_one("#team_join_controls", Horizontal).display = self._my_row() is None
        self.query_one("#team_join_role", Select).set_options(plain_options(joinable_roles(self.team)))

    def _my_row(self) -> tuple | None:
        """The user's own members row, or None if they aren't a member."""
        return next((row for row in self.team["members"] if row[4] == self.app.user_GUID), None)

    def _membership_text(self) -> str:
        """How the user takes part in the team, allowing for members that couldn't be read."""
        mine = self._my_row()
        if mine:
            text = f"You are a member with assignment type: {mine[1] or 'not set'}"
        elif self.team["complete"]:
            text = "You are not a member of this team"
        else:
            text = "You are not in the members that could be read"
        return text if self.team["members"] or not self.team["complete"] else f"The team has no members. {text}"

    def action_back(self) -> None:
        """Escape goes back, dismissing with 200."""
        self.dismiss(200)

    def action_quit(self) -> None:
        """q goes straight back to the main screen, dismissing with 210."""
        self.dismiss(210)

    def action_join(self) -> None:
        """Join the team in the chosen role (Ctrl+W or the Join Team button), then show its new members."""
        if self.still_opening():
            return
        if self.team is None:
            self.notify("The team could not be read, so you can't join it from here", timeout=5, severity="warning")
        elif self._my_row():
            self.notify("You are already a member of this team", timeout=5, severity="warning")
        elif self.app.join_team(self.team_guid, self.query_one("#team_join_role", Select).value):
            self.joined = True
            self._load_team()

    @on(Button.Pressed, "#team_join_btn")
    def handle_join_button(self, event: Button.Pressed) -> None:
        """Join the team when the Join Team button is pressed."""
        self.action_join()

    # --- its blog and comments ----------------------------------------------------

    def _load_posts(self) -> None:
        """Read the team's latest blog posts in the background, then show them."""
        self.load_list("team_posts_table", lambda: self.app.get_team_blog_posts(self.team_guid), self._show_posts)

    def _show_posts(self, posts: list) -> None:
        """Show the posts and the newest one's text, or say there are none (or none in what Egeria returned, if it
        didn't confirm the end)."""
        # With no posts, the text under the list says so
        self.query_one("#team_posts_heading", Static).update(
            POSTS_HEADING.format(count=heading_count(posts) if posts else ""))
        table = self.query_one("#team_posts_table", DataTable)
        table.clear()
        self.post_text = {guid: text for _, _, _, text, guid in posts}
        for title, author, posted, _, guid in posts:
            table.add_row(title, author, posted, guid, key=guid)
        if posts:
            text = posts[0][3]
        else:
            text = "No posts on the blog yet" if is_complete(posts) else none_words("blog posts", complete=False)
        self.query_one("#team_post_text", Static).update(text)

    def _load_comments(self) -> None:
        """Read the comments on the team in the background, then show them."""
        self.load_list("team_comments_table", lambda: self.app.get_team_comments(self.team_guid), self._show_comments)

    def _show_comments(self, comments: list) -> None:
        """Show the comments on the team."""
        self.query_one("#team_comments_heading", Static).update(COMMENTS_HEADING.format(count=heading_count(comments)))
        table = self.query_one("#team_comments_table", DataTable)
        table.clear()
        for row in comments:
            table.add_row(*row, key=row[4])

    def on_descendant_focus(self, event: events.DescendantFocus) -> None:
        """Note which table was last focused, so ctrl+n knows what to add."""
        if isinstance(event.widget, DataTable):
            self.last_active_table = event.widget.id

    def action_add_item(self) -> None:
        """Ctrl+N adds a blog post or a comment if that list was last active, and otherwise a member."""
        if self.last_active_table == "team_posts_table":
            self.action_new_blog_post()
        elif self.last_active_table == "team_comments_table":
            self.action_add_comment()
        else:
            self.action_add_member()

    @on(DataTable.RowHighlighted, "#team_posts_table")
    def handle_post_highlighted(self, event: DataTable.RowHighlighted) -> None:
        """Show the highlighted post's text."""
        self.query_one("#team_post_text", Static).update(self.post_text.get(event.row_key.value, ""))

    @on(Button.Pressed, "#new_team_blog_post_btn")
    def action_new_blog_post(self) -> None:
        """Write a post for the team's blog (Ctrl+N in the posts list or the New Blog Post button). Not just for
        members, as with projects."""
        if self.still_opening():
            return
        if self.team is None:
            self.notify("The team could not be read, so you can't post to its blog", timeout=5, severity="warning")
            return

        def on_post(post: dict | None) -> None:
            """Add the post via the app, unless cancelled, and show it."""
            if post and self.app.add_team_blog_post(self.team_guid, self.team_name, post["title"], post["text"]):
                self._load_posts()

        self.app.push_screen(NewProjectBlogPostScreen(self.team_name, area="Teams"), callback=on_post)

    @on(DataTable.RowSelected, "#team_posts_table")
    @on(Button.Pressed, "#team_post_feedback_btn")
    def action_post_feedback(self) -> None:
        """Open the feedback on the highlighted blog post (Enter, Ctrl+O or the Feedback on Post button)."""
        if self.list_unavailable("team_posts_table", "blog posts"):
            return
        table = self.query_one("#team_posts_table", DataTable)
        if table.row_count == 0:
            self.notify("There are no blog posts on this team yet", timeout=5, severity="warning")
            return
        title, _, _, guid = table.get_row_at(table.cursor_row)
        self.app.push_screen(ElementFeedbackScreen(guid, f"Blog post: {title}", "BlogEntry"))

    @on(DataTable.RowSelected, "#team_comments_table")
    @on(Button.Pressed, "#add_team_comment_btn")
    def action_add_comment(self) -> None:
        """Comment on the team (Ctrl+N or Enter in the comments list, or the Add Comment button)."""
        if self.still_opening():
            return
        if self.team is None:
            self.notify("The team could not be read, so you can't comment on it", timeout=5, severity="warning")
            return

        def on_comment(comment: dict | None) -> None:
            """Add the comment via the app, unless cancelled, and show it."""
            if comment and self.app.add_element_comment(self.team_guid, comment["text"], comment["comment_type"]):
                self._load_comments()

        self.app.push_screen(AddProjectCommentScreen(self.team_name, area="Teams"), callback=on_comment)

    # --- leading the team -------------------------------------------------------

    def _may_manage(self, doing: str) -> bool:
        """True if the user leads the team; otherwise warns them. doing completes "Only the team's leaders can"."""
        if self.still_opening():
            return False
        if self.team is not None and can_lead_team(self.team["members"], self.app.user_GUID):
            return True
        self.notify(f"Only the team's leaders can {doing}", timeout=5, severity="warning")
        return False

    def _changed(self) -> None:
        """Note that the user changed the team, and show it as it now is."""
        self.edited = True
        self._load_team()

    def action_edit_team(self) -> None:
        """Edit the team's details (Ctrl+T or the Edit Team button)."""
        if not self._may_manage("edit it"):
            return

        def on_edit(changes: dict | None) -> None:
            """Save the changes via the app, unless cancelled."""
            if changes is not None and self.app.update_team(self.team_guid, changes):
                self._changed()

        self.app.push_screen(EditTeamScreen(self.team), callback=on_edit)

    def action_add_member(self) -> None:
        """Find a person and add them to the team (Ctrl+N, unless the posts or comments list is in use, or the Add Member button)."""
        if not self._may_manage("add members"):
            return

        def on_add(result: dict | None) -> None:
            """Add the person via the app, unless cancelled."""
            if result and self.app.set_team_member(self.team_guid, result["guid"], result["name"],
                                                   result["assignment_type"]):
                self._changed()

        self.app.push_screen(
            AddProjectMemberScreen(self.team_name, {row[4] for row in self.team["members"]},
                                   assignment_types=MEMBER_TYPES, area="Teams"), callback=on_add)

    def _highlighted_member(self) -> list:
        """The members row under the cursor. A leader is a member, so there is always one when a leader asks."""
        table = self.query_one("#team_members_table", DataTable)
        return table.get_row_at(table.cursor_row)

    def action_change_member(self) -> None:
        """Make the highlighted member a leader, or a leader a plain member (Enter or the Change Type button)."""
        if not self._may_manage("change members"):
            return
        name, current, _, _, guid = self._highlighted_member()

        def on_change(assignment_type: str | None) -> None:
            """Make the change via the app, unless cancelled."""
            if assignment_type and self.app.set_team_member(self.team_guid, guid, name, assignment_type):
                self._changed()

        self.app.push_screen(ChangeAssignmentScreen(self.team_name, name, current, assignment_types=MEMBER_TYPES,
                                                    area="Teams"), callback=on_change)

    def action_remove_member(self) -> None:
        """Remove the highlighted member after confirmation (Ctrl+D or the Remove button)."""
        if not self._may_manage("remove members"):
            return
        name, _, _, _, guid = self._highlighted_member()

        def on_confirm(proceed: bool | None) -> None:
            """Remove them via the app once confirmed."""
            if proceed and self.app.remove_team_member(self.team_guid, guid, name):
                self._changed()

        self.app.push_screen(ConfirmRemoveMemberScreen(self.team_name, name, guid == self.app.user_GUID,
                                                       area="Teams"), callback=on_confirm)

    @on(DataTable.RowSelected, "#team_members_table")
    def handle_member_selected(self, event: DataTable.RowSelected) -> None:
        """Change the selected member, for a leader; for anyone else selecting a member does nothing."""
        if can_lead_team(self.team["members"], self.app.user_GUID):
            self.action_change_member()

    @on(Button.Pressed, "#edit_team_btn")
    def handle_edit_button(self, event: Button.Pressed) -> None:
        """Edit the team when the Edit Team button is pressed."""
        self.action_edit_team()

    @on(Button.Pressed, "#add_team_member_btn")
    def handle_add_member_button(self, event: Button.Pressed) -> None:
        """Add a member when the Add Member button is pressed."""
        self.action_add_member()

    @on(Button.Pressed, "#change_team_member_btn")
    def handle_change_member_button(self, event: Button.Pressed) -> None:
        """Change the highlighted member when the Change Type button is pressed."""
        self.action_change_member()

    @on(Button.Pressed, "#remove_team_member_btn")
    def handle_remove_member_button(self, event: Button.Pressed) -> None:
        """Remove the highlighted member when the Remove button is pressed."""
        self.action_remove_member()

    # --- its roles, its hierarchy, and deleting it ----------------------------------

    def _open_roles(self, role_guid: str = "") -> None:
        """Open the Team Roles screen, on the given role if there is one, and reload the team if any changed."""
        if self.still_opening():
            return
        if self.team is None:
            self.notify("The team could not be read, so its roles can't be shown", timeout=5, severity="warning")
            return
        roles_screen = TeamRolesScreen(self.team_guid, self.team, can_lead_team(self.team["members"], self.app.user_GUID),
                                       role_guid)

        def on_close(result: int | None) -> None:
            """Reload the team if a role or appointment changed; q there goes on to the main screen."""
            if roles_screen.changed:
                self._changed()
            if result == 210:
                self.dismiss(210)

        self.app.push_screen(roles_screen, callback=on_close)

    def action_roles(self) -> None:
        """Open the Team Roles screen (Ctrl+A or the Team Roles button)."""
        self._open_roles()

    @on(Button.Pressed, "#team_roles_btn")
    def handle_roles_button(self, event: Button.Pressed) -> None:
        """Open the Team Roles screen when the Team Roles button is pressed."""
        self._open_roles()

    @on(DataTable.RowSelected, "#team_roles_table")
    def handle_role_selected(self, event: DataTable.RowSelected) -> None:
        """Open the Team Roles screen on the selected role."""
        self._open_roles(event.row_key.value)

    def action_hierarchy(self) -> None:
        """Open the Team Hierarchy screen (Ctrl+L or the Hierarchy button), and reload the team if its links changed.
        A team chosen there opens on top of this one, so escape comes back here; q goes on to the main screen."""
        if self.still_opening():
            return
        leads = self.team is not None and can_lead_team(self.team["members"], self.app.user_GUID)
        hierarchy = TeamHierarchyScreen(self.team_guid, self.team_name, leads)

        def on_close(result: int | dict | None) -> None:
            """Reload the team if its links changed, then open the chosen team or go on to the main screen."""
            if hierarchy.changed:
                self._changed()
            if result == 210:
                self.dismiss(210)
            elif isinstance(result, dict):
                # Screens open at the same time need different ids
                depth = sum(isinstance(screen, TeamScreen) for screen in self.app.screen_stack)
                other = TeamScreen(result["guid"], result["name"], id=f"team_screen_{depth}")
                self.app.push_screen(other, callback=lambda closed: self._other_team_closed(other, closed))

        self.app.push_screen(hierarchy, callback=on_close)

    def _other_team_closed(self, other: "TeamScreen", result: int | None) -> None:
        """Reload this team if the one opened from the hierarchy was changed; q there goes on to the main screen."""
        if other.joined or other.edited or other.deleted:
            self._changed()
        if result == 210:
            self.dismiss(210)

    @on(Button.Pressed, "#team_hierarchy_btn")
    def handle_hierarchy_button(self, event: Button.Pressed) -> None:
        """Open the Team Hierarchy screen when the Hierarchy button is pressed."""
        self.action_hierarchy()

    @on(Button.Pressed, "#delete_team_btn")
    def handle_delete_button(self, event: Button.Pressed) -> None:
        """Delete the team once the user has typed its name to confirm (the Delete Team button), then close this
        screen."""
        if not self._may_manage("delete it"):
            return

        def on_confirm(proceed: bool | None) -> None:
            """Delete the team via the app once confirmed, and close this screen if it went."""
            if proceed and self.app.delete_team(self.team_guid):
                self.deleted = True
                self.dismiss(200)

        posts = len(self.post_text) if self.list_read("team_posts_table") else None
        self.app.push_screen(ConfirmDeleteTeamScreen(self.team, posts), callback=on_confirm)
