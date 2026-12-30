"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   This file provides the Project view screen (details, team members, blog
   posts/notes, resources and comments) for My Profile.

   Author: Peter Coldicott
"""
from textual import events, on
from textual.app import ComposeResult
from textual.containers import ScrollableContainer, Horizontal, Vertical
from textual.content import Content
from textual.screen import ModalScreen
from textual.widgets import Header, Static, Footer, Input, Button, Select, TextArea

from background_lists import BackgroundLists
from CommunityScreen import (COMMENTS_HEADING, ElementFeedbackScreen, RateElementScreen, comment_type_label,
                             star_label, STAR_VALUES, COMMENT_TYPES)
from paging_support import heading_count, is_complete, none_words
from ProjectManageScreens import (EditProjectScreen, ProjectProgressScreen, AddProjectMemberScreen,
                                  ChangeAssignmentScreen, ConfirmRemoveMemberScreen, ConfirmDeleteProjectScreen, can_edit_project, date_text,
                                  is_direct_member, leaves_no_leader, EDITOR_ASSIGNMENT_TYPES,
                                  JOIN_ASSIGNMENT_TYPES)
from ProjectRolesScreen import ProjectRolesScreen
from ProjectLinksScreen import ProjectLinksScreen
from plain_text import DataTable, styled
from profile_utils import set_screen_heading


# The blog list's heading; count is heading_count's words
POSTS_HEADING = ("[b]Latest blog posts / notes[/b]{count}  [dim]ctrl+n adds a post; Enter or ctrl+o gives feedback on "
                 "one[/dim]")


class NewProjectBlogPostScreen(ModalScreen):
    """Collect the title and text of a new blog post / note on a project, or on a team with area="Teams".

    Dismisses with {"title", "text"}, or None if cancelled.
    """

    BINDINGS = [
        ("escape", "cancel", "Back"),
        ("ctrl+s", "submit", "Post"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, project_name: str, *args, area: str = "Projects", **kwargs):
        """Store the name of the project the post is for, and the area named in the heading."""
        super().__init__(*args, **kwargs, id="new_project_blog_post_screen")
        self.area = area
        self.project_name = project_name

    def compose(self) -> ComposeResult:
        """Build the form with a title input, a text area for the post and Post/Cancel buttons."""
        yield Header(show_clock=True)
        yield Static("New Blog Post", classes="span-3", id="new_project_blog_post_title")
        yield ScrollableContainer(
            Static(styled("[b]Post to $name Blog[/b]", name=self.project_name)),
            Static("Title *"),
            Input(placeholder="Title of the post", id="project_blog_post_title_input"),
            Static("Post *"),
            TextArea(id="project_blog_post_text"),
            Horizontal(
                Button("Post", id="submit_project_blog_post_btn", variant="primary"),
                Button("Cancel", id="cancel_project_blog_post_btn", variant="warning"),
            ),
            id="new_project_blog_post_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading and focus the title input when the screen is mounted."""
        set_screen_heading(self, f"{self.area} - New Blog Post")
        self.query_one("#project_blog_post_title_input", Input).focus()

    def action_submit(self) -> None:
        """Dismiss with the post's title and text, or warn if either is empty (Ctrl+S or the Post button)."""
        title = self.query_one("#project_blog_post_title_input", Input).value.strip()
        text = self.query_one("#project_blog_post_text", TextArea).text.strip()
        if not title or not text:
            self.notify("Please enter both a title and text for the blog post", timeout=5,
                        severity="warning")
            return
        self.dismiss({"title": title, "text": text})

    def action_cancel(self) -> None:
        """Dismiss with None (Escape or the Cancel button)."""
        self.dismiss(None)

    @on(Button.Pressed, "#submit_project_blog_post_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """Submit the post when the Post button is pressed."""
        self.action_submit()

    @on(Button.Pressed, "#cancel_project_blog_post_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """Cancel when the Cancel button is pressed."""
        self.action_cancel()


class AddProjectCommentScreen(ModalScreen):
    """Collect the text and type of a comment on a project, or on a team with area="Teams".

    Dismisses with {"text", "comment_type"}, or None if cancelled.
    """

    BINDINGS = [
        ("escape", "cancel", "Back"),
        ("ctrl+s", "submit", "Add Comment"),
    ]

    CSS_PATH = "my_profile.tcss"

    def __init__(self, project_name: str, *args, area: str = "Projects", **kwargs):
        """Store the name of the project the comment is for, and the area named in the heading."""
        super().__init__(*args, **kwargs, id="add_project_comment_screen")
        self.area = area
        self.project_name = project_name

    def compose(self) -> ComposeResult:
        """Build the form with a comment-type selector, a text area for the comment and Add/Cancel buttons."""
        yield Header(show_clock=True)
        yield Static("Add Comment", classes="span-3", id="add_project_comment_title")
        yield ScrollableContainer(
            Static(styled("[b]Comment on $name[/b]", name=self.project_name)),
            Static("Comment type"),
            Select([(comment_type_label(t), t) for t in COMMENT_TYPES], value=COMMENT_TYPES[0],
                   allow_blank=False, id="project_comment_type"),
            Static("Comment"),
            TextArea(id="project_comment_text"),
            Horizontal(
                Button("Add Comment", id="submit_project_comment_btn", variant="primary"),
                Button("Cancel", id="cancel_project_comment_btn", variant="warning"),
            ),
            id="add_project_comment_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading and focus the comment text area when the screen is mounted."""
        set_screen_heading(self, f"{self.area} - Add Comment")
        self.query_one("#project_comment_text", TextArea).focus()

    def action_submit(self) -> None:
        """Dismiss with the comment's text and type, or warn if the text is empty (Ctrl+S or the Add Comment button)."""
        text = self.query_one("#project_comment_text", TextArea).text.strip()
        if not text:
            self.notify("Please enter a comment", timeout=5, severity="warning")
            return
        self.dismiss({"text": text, "comment_type": self.query_one("#project_comment_type", Select).value})

    def action_cancel(self) -> None:
        """Dismiss with None (Escape or the Cancel button)."""
        self.dismiss(None)

    @on(Button.Pressed, "#submit_project_comment_btn")
    def handle_submit_button(self, event: Button.Pressed) -> None:
        """Submit the comment when the Add Comment button is pressed."""
        self.action_submit()

    @on(Button.Pressed, "#cancel_project_comment_btn")
    def handle_cancel_button(self, event: Button.Pressed) -> None:
        """Cancel when the Cancel button is pressed."""
        self.action_cancel()


def details_columns(details: dict) -> tuple[Content, Content, Content]:
    """The Details panel's three columns: kind and progress, dates, and mission/scope."""
    def line(label: str, value) -> Content:
        """One 'Label: value' line, with an unset value shown dimmed."""
        text = "" if value is None else str(value)
        return styled(f"[b]{label}:[/b] $value" if text else f"[b]{label}:[/b] [dim]not set[/dim]", value=text)

    progress = [line("Kind", details.get("kind")), line("Identifier", details.get("identifier")),
                line("Status", details.get("projectStatus")), line("Phase", details.get("projectPhase")),
                line("Health", details.get("projectHealth")), line("Priority", details.get("priority"))]
    dates = [line("Planned Start", date_text(details.get("plannedStartDate"))),
             line("Planned Completion", date_text(details.get("plannedCompletionDate"))),
             line("Actual Start", date_text(details.get("actualStartDate"))),
             line("Actual Completion", date_text(details.get("actualCompletionDate")))]
    about = [line("Description", details.get("description")), line("Mission", details.get("mission")),
             line("Scope", details.get("scope")), line("Success Criteria", details.get("successCriteria"))]
    return Content("\n").join(progress), Content("\n").join(dates), Content("\n").join(about)


class ProjectScreen(BackgroundLists, ModalScreen):
    """One project: its details, team members, the latest posts on its blog/notes, its resources and its comments.

    The Egeria work is done by the app's ProjectsMixin (get_project_details, update_project_details,
    get_project_valid_values, record_project_progress, get_project_members, search_people_for_project,
    add_project_member, change_member_assignment, remove_project_member, delete_project, get_project_blog_posts, add_project_blog_post,
    get_project_resources, get_project_comments, add_project_comment, join_project); this screen
    only drives it. Everything is read once the screen is up. Feedback on a
    blog post or resource opens an ElementFeedbackScreen. Edit Project
    and Record Progress, adding, changing and removing members, and Delete Project are offered to the
    project's leaders only (see can_edit_project). Project Roles opens a ProjectRolesScreen, where
    anyone can see the project's roles and their holders and leaders can manage them. Delete Project has a button but no key, so a
    destructive action can't be set off by a stray key press.

    Dismisses with 200 to go back to the projects list, or 210 to go on to the main screen.
    joined is True once the user has joined the project from this screen, and edited once they
    have changed its details or its team. deleted is True once they have deleted it; the screen
    then closes with 200.
    """

    BINDINGS = [
        ("escape", "back", "Back"),
        ("q", "quit", "Main Menu"),
        ("ctrl+n", "add_item", "New Post / Comment / Member"),
        ("ctrl+d", "remove_member", "Remove Member"),
        ("ctrl+a", "roles", "Project Roles"),
        ("ctrl+o", "feedback", "Feedback on Post / Resource"),
        ("enter", "feedback", "Feedback on Post / Resource"),
        ("ctrl+w", "join", "Join Project"),
        ("ctrl+t", "edit_project", "Edit Project"),
        ("ctrl+e", "record_progress", "Record Progress"),
        ("ctrl+l", "linked_projects", "Linked Projects"),
    ]

    CSS_PATH = "my_profile.tcss"
    ELEMENT = "project"

    def __init__(self, project_guid: str, project_name: str, *args, **kwargs):
        """Store the GUID and name of the project to show. A Project screen opened on top of another (from its
        linked projects) is given its own id, since Textual won't stack two screens with the same one."""
        kwargs.setdefault("id", "project_screen")
        super().__init__(*args, **kwargs)
        self.project_guid = project_guid
        self.project_name = project_name
        # Full text of each blog post, by GUID, shown below the posts table
        self.post_text: dict[str, str] = {}
        # Whether the user is a member (directly or through a role); None until the members are read
        self.is_member: bool | None = None
        self.joined = False
        # Whether the user leads the project, and so may edit it; False until the members are read
        self.can_edit = False
        self.edited = False
        self.deleted = False
        # Whether the user joined, edited or deleted another project opened from this one's linked projects
        self.others_changed = False
        # The project's details as get_project_details returned them; None until read, or if they couldn't be
        self.details: dict | None = None
        # The members rows as get_project_members returned them; empty until read
        self.members: list = []
        self.last_active_table: str = "project_posts_table"

    def compose(self) -> ComposeResult:
        """Build the details, blog posts, members (with join controls), resources and comments sections."""
        yield Header(show_clock=True)
        yield Static(self.project_name, classes="span-3", id="project_title", markup=False)
        yield Vertical(
            Static("[b]Details[/b]  [dim]ctrl+t edits them; ctrl+e records progress (project leaders only); "
                   "ctrl+l shows the linked projects[/dim]"),
            Horizontal(
                Static("", id="project_details_progress", classes="project_details_column"),
                Static("", id="project_details_dates", classes="project_details_column"),
                Static("", id="project_details_about", classes="project_details_about"),
                id="project_details_columns",
            ),
            Horizontal(
                Button("Edit Project", id="edit_project_btn", variant="primary", disabled=True),
                Button("Record Progress", id="record_progress_btn", variant="primary", disabled=True),
                Button("Delete Project", id="delete_project_btn", variant="error", disabled=True),
                Button("Linked Projects", id="linked_projects_btn", variant="primary"),
                Static("", id="project_edit_text"),
                id="project_details_buttons",
            ),
            id="project_details_container",
        )
        yield ScrollableContainer(
            Static(POSTS_HEADING.format(count=""), id="project_posts_heading"),
            DataTable(id="project_posts_table", zebra_stripes=True, cursor_type="row"),
            Static("", id="project_post_text", markup=False),
            Horizontal(
                Button("New Blog Post", id="new_project_blog_post_btn", variant="primary"),
                Button("Feedback on Post", id="project_post_feedback_btn", variant="primary"),
                id="project_blog_buttons",
            ),
            id="project_blog_container",
        )
        yield ScrollableContainer(
            Static("[b]Members / Team[/b]  [dim](people linked to the project, directly or through a role they hold; "
                   "leaders: with this list selected ctrl+n adds, Enter changes, ctrl+d removes; "
                   "ctrl+a shows the project's roles)[/dim]"),
            DataTable(id="project_members_table", zebra_stripes=True, cursor_type="row"),
            Static("", id="project_membership_text", markup=False),
            Button("Project Roles", id="project_roles_btn", variant="primary"),
            Horizontal(
                Button("Add Member", id="add_member_btn", variant="primary"),
                Button("Change Type", id="change_assignment_btn", variant="primary"),
                Button("Remove", id="remove_member_btn", variant="error"),
                id="project_team_buttons",
            ),
            Vertical(
                Select([(t, t) for t in JOIN_ASSIGNMENT_TYPES], value=JOIN_ASSIGNMENT_TYPES[0],
                       allow_blank=False, id="project_join_assignment_type"),
                Button("Join Project", id="project_join_btn", variant="primary"),
                id="project_join_controls",
            ),
            id="project_members_container",
        )
        yield ScrollableContainer(
            Static("[b]Resources[/b]  [dim](elements the project lists or looks after; "
                   "Enter or ctrl+o gives feedback on one)[/dim]"),
            DataTable(id="project_resources_table", zebra_stripes=True, cursor_type="row"),
            Button("Feedback on Resource", id="project_resource_feedback_btn", variant="primary"),
            id="project_resources_container",
        )
        yield ScrollableContainer(
            Static(COMMENTS_HEADING.format(count=""), id="project_comments_heading"),
            DataTable(id="project_comments_table", zebra_stripes=True, cursor_type="row"),
            Button("Add Comment", id="add_project_comment_btn", variant="primary"),
            id="project_comments_container",
        )
        yield Footer()

    def on_mount(self) -> None:
        """Set the heading, add each table's columns, and start reading the project's details and members, and
        its posts, resources and comments."""
        set_screen_heading(self, f"Project - {self.project_name}")
        self.query_one("#project_posts_table", DataTable).add_columns("Title", "Author", "Posted", "GUID")
        self.query_one("#project_members_table", DataTable).add_columns(
            "Name", "Assignment Type", "Member Through", "Qualified Name", "GUID")
        self.query_one("#project_resources_table", DataTable).add_columns(
            "Name", "Type", "Linked As", "Description", "GUID")
        self.query_one("#project_comments_table", DataTable).add_columns(
            "Comment", "Type", "Author", "Posted", "GUID")
        # What the user may do isn't known until the members are read
        self.query_one("#project_details_progress", Static).update("[dim]Reading the project...[/dim]")
        self.query_one("#project_team_buttons", Horizontal).display = False
        self.query_one("#project_join_controls", Vertical).display = False
        self.load_first(["project_members_table"],
                        [lambda: self.app.get_project_details(self.project_guid),
                         lambda: self.app.get_project_members(self.project_guid)], self._show_first)
        self._load_posts()
        self._load_resources()
        self._load_comments()

    def _show_first(self, details: dict | None, members: list | None) -> None:
        """Show the project's details and members, once both are read."""
        self._show_details(details)
        self._show_members(members)

    def _load_details(self) -> None:
        """Read the project's details again after a change, and show them."""
        self._show_details(self.app.get_project_details(self.project_guid))

    def _show_details(self, details: dict | None) -> None:
        """Show the project's details, or say they couldn't be read."""
        self.details = details
        if self.details is None:
            self.query_one("#project_details_progress", Static).update("[dim]The details could not be read[/dim]")
            return
        name = self.details.get("displayName")
        if name and name != self.project_name:
            self.project_name = name
            self.query_one("#project_title", Static).update(name)
            set_screen_heading(self, f"Project - {name}")
        progress, dates, about = details_columns(self.details)
        self.query_one("#project_details_progress", Static).update(progress)
        self.query_one("#project_details_dates", Static).update(dates)
        self.query_one("#project_details_about", Static).update(about)

    def _show_edit_access(self) -> None:
        """Enable Edit Project and Record Progress, and show the team buttons, for a leader; say why they're
        disabled for anyone else."""
        self.query_one("#edit_project_btn", Button).disabled = not self.can_edit
        self.query_one("#record_progress_btn", Button).disabled = not self.can_edit
        self.query_one("#delete_project_btn", Button).disabled = not self.can_edit
        self.query_one("#project_team_buttons", Horizontal).display = self.can_edit
        self.query_one("#project_edit_text", Static).update(
            "" if self.can_edit else f"[dim]Only the project's leaders ({', '.join(EDITOR_ASSIGNMENT_TYPES)}) "
                                     f"can edit, record progress on or delete it[/dim]")

    def _load_members(self) -> None:
        """Read the project's members again after a change, and show them."""
        self._show_members(self.app.get_project_members(self.project_guid))

    def _show_members(self, members: list | None) -> None:
        """Fill the members table and work out whether the user is a member, and a leader.

        Shows how the user takes part, or offers the join controls if they are
        not a member. If the members could not be read the join controls are hidden
        and editing is not offered.
        """
        self.members = list(members or [])
        if members is None:
            self.query_one("#project_join_controls", Vertical).display = False
            self.can_edit = False
            self._show_edit_access()
            return
        table = self.query_one("#project_members_table", DataTable)
        table.clear()
        self.is_member = False
        for row in members:
            table.add_row(*row, key=row[4])
            if row[4] == self.app.user_GUID:
                self.is_member = True
                through = f" (through {row[2]})" if row[2] != "Direct" else ""
                self.query_one("#project_membership_text", Static).update(
                    f"You are a member{through} with assignment type: {row[1]}")
        self.query_one("#project_join_controls", Vertical).display = not self.is_member
        if not self.is_member:
            self.query_one("#project_membership_text", Static).update("You are not a member of this project")
        self.can_edit = can_edit_project(members, self.app.user_GUID)
        self._show_edit_access()

    def _load_posts(self) -> None:
        """Read the project's latest blog posts in the background, then show them."""
        self.load_list("project_posts_table", lambda: self.app.get_project_blog_posts(self.project_guid),
                       self._show_posts)

    def _show_posts(self, posts: list) -> None:
        """Fill the posts table and show the newest post's text.

        With no posts, says so, or that the list may be incomplete when Egeria didn't confirm the end.
        """
        # With no posts, the text under the list says so
        self.query_one("#project_posts_heading", Static).update(
            POSTS_HEADING.format(count=heading_count(posts) if posts else ""))
        table = self.query_one("#project_posts_table", DataTable)
        table.clear()
        self.post_text = {}
        for row in posts:
            table.add_row(row[0], row[1], row[2], row[4], key=row[4])
            self.post_text[row[4]] = row[3]
        if posts:
            # Show the newest post's text straight away
            self.query_one("#project_post_text", Static).update(self.post_text.get(posts[0][4], ""))
        else:
            self.query_one("#project_post_text", Static).update(
                "No posts on the blog yet" if is_complete(posts) else none_words("blog posts", complete=False))

    def _load_resources(self) -> None:
        """Read the project's resources in the background, then show them."""
        self.load_list("project_resources_table", lambda: self.app.get_project_resources(self.project_guid),
                       self._show_resources)

    def _show_resources(self, resources: list) -> None:
        """Fill the resources table, notifying the user if the project has none."""
        table = self.query_one("#project_resources_table", DataTable)
        table.clear()
        for row in resources:
            table.add_row(*row, key=row[4])
        if not resources:
            self.notify("This project has no resources listed or scoped to it", timeout=5)

    def _load_comments(self) -> None:
        """Read the project's comments in the background, then show them."""
        self.load_list("project_comments_table", lambda: self.app.get_project_comments(self.project_guid),
                       self._show_comments)

    def _show_comments(self, comments: list) -> None:
        """Fill the comments table with the project's comments."""
        self.query_one("#project_comments_heading", Static).update(COMMENTS_HEADING.format(count=heading_count(comments)))
        table = self.query_one("#project_comments_table", DataTable)
        table.clear()
        for row in comments:
            table.add_row(*row, key=row[4])

    # --- selection and display ------------------------------------------------

    def on_descendant_focus(self, event: events.DescendantFocus) -> None:
        """Track which DataTable was last focused."""
        if isinstance(event.widget, DataTable):
            self.last_active_table = event.widget.id or self.last_active_table

    @on(DataTable.RowHighlighted, "#project_posts_table")
    def handle_posts_table_highlighted(self, event: DataTable.RowHighlighted) -> None:
        """Display the highlighted blog post's text."""
        self.query_one("#project_post_text", Static).update(self.post_text.get(str(event.row_key.value), ""))

    @on(DataTable.RowSelected, "#project_posts_table")
    def handle_posts_table_selected(self, event: DataTable.RowSelected) -> None:
        """Open feedback on a blog post when its row is selected."""
        self.action_post_feedback()

    @on(DataTable.RowSelected, "#project_resources_table")
    def handle_resources_table_selected(self, event: DataTable.RowSelected) -> None:
        """Open feedback on a resource when its row is selected."""
        self.action_resource_feedback()

    @on(DataTable.RowSelected, "#project_comments_table")
    def handle_comments_table_selected(self, event: DataTable.RowSelected) -> None:
        """Open the Add Comment screen when a comment row is selected."""
        self.action_add_comment()

    # --- blog -----------------------------------------------------------------

    def action_new_blog_post(self) -> None:
        """Open the New Blog Post screen and post the result to the project's blog."""
        def on_post(post_data: dict | None) -> None:
            """Add the post to the project's blog and reload the posts if it succeeded."""
            if not post_data:
                return
            if self.app.add_project_blog_post(self.project_guid, self.project_name,
                                              post_data["title"], post_data["text"]):
                self._load_posts()

        self.app.push_screen(NewProjectBlogPostScreen(self.project_name), callback=on_post)

    @on(Button.Pressed, "#new_project_blog_post_btn")
    def handle_new_post_button(self, event: Button.Pressed) -> None:
        """Open the New Blog Post screen when the New Blog Post button is pressed."""
        self.action_new_blog_post()

    def action_post_feedback(self) -> None:
        """Open the feedback screen for the highlighted blog post, or warn if there are none."""
        if self.list_unavailable("project_posts_table", "blog posts"):
            return
        table = self.query_one("#project_posts_table", DataTable)
        if table.row_count == 0:
            self.notify("There are no blog posts on this project yet", timeout=5, severity="warning")
            return
        row = table.get_row_at(table.cursor_row)
        self.app.push_screen(ElementFeedbackScreen(row[3], f"Blog post: {row[0]}", "BlogEntry"))

    @on(Button.Pressed, "#project_post_feedback_btn")
    def handle_post_feedback_button(self, event: Button.Pressed) -> None:
        """Open feedback on the highlighted post when the Feedback on Post button is pressed."""
        self.action_post_feedback()

    # --- editing --------------------------------------------------------------

    def _may_manage(self, doing: str) -> bool:
        """True if the user may change the project; otherwise warns why not. doing completes 'can ...'."""
        if self.still_opening():
            return False
        if not self.can_edit:
            self.notify(f"Only the project's leaders ({', '.join(EDITOR_ASSIGNMENT_TYPES)}) can {doing}",
                        timeout=5, severity="warning")
            return False
        if self.details is None:
            self.notify(f"The project's details could not be read, so you can't {doing}", timeout=5,
                        severity="warning")
            return False
        return True

    def action_edit_project(self) -> None:
        """Open the Edit Project screen and apply its changes (Ctrl+T or the Edit Project button).

        Warns instead if the user doesn't lead the project, or its details couldn't be read.
        """
        if not self._may_manage("edit it"):
            return
        details = self.details

        def on_edit(result: dict | None) -> None:
            """Apply the changes via the app, then re-read the details."""
            if not result:
                return
            if self.app.update_project_details(self.project_guid, details, result["changes"], result["kind"]):
                self.edited = True
            # Re-read even after a failure: part of the change (the properties, not the kind) may have been made
            self._load_details()

        self.app.push_screen(EditProjectScreen(self.project_name, details, self.app.get_project_valid_values()),
                             callback=on_edit)

    @on(Button.Pressed, "#edit_project_btn")
    def handle_edit_project_button(self, event: Button.Pressed) -> None:
        """Open the Edit Project screen when the Edit Project button is pressed."""
        self.action_edit_project()

    def action_record_progress(self) -> None:
        """Open the Record Progress screen, apply its changes and post the progress entry (Ctrl+E or the
        Record Progress button). Warns instead if the user doesn't lead the project, or its details couldn't be read.
        """
        if not self._may_manage("record progress"):
            return
        details = self.details

        def on_progress(result: dict | None) -> None:
            """Record the progress via the app, then re-read the details and the blog."""
            if not result:
                return
            if result["changes"]:
                # Set before the call: even if posting fails, the update itself may have been made
                self.edited = True
            self.app.record_project_progress(self.project_guid, self.project_name, details, result["changes"],
                                             result["note"])
            self._load_details()
            self._load_posts()

        self.app.push_screen(ProjectProgressScreen(self.project_name, details, self.app.get_project_valid_values()),
                             callback=on_progress)

    @on(Button.Pressed, "#record_progress_btn")
    def handle_record_progress_button(self, event: Button.Pressed) -> None:
        """Open the Record Progress screen when the Record Progress button is pressed."""
        self.action_record_progress()

    def action_linked_projects(self) -> None:
        """Open the Linked Projects screen (ctrl+l or the Linked Projects button), where a leader can also change
        the links. A project chosen there opens on top of this one, so escape comes back here; 210 from either
        goes on to the main screen."""
        if self.still_opening():
            return
        def on_close(result) -> None:
            """Open the chosen project, or pass a 'main screen' request on."""
            if result == 210:
                self.dismiss(210)
            elif isinstance(result, dict) and result.get("guid"):
                self._open_linked_project(result["guid"], result.get("name") or "")

        self.app.push_screen(ProjectLinksScreen(self.project_guid, self.project_name, self.can_edit), callback=on_close)

    def _open_linked_project(self, project_guid: str, project_name: str) -> None:
        """Open a linked project's own Project screen on top of this one, passing on what happens there."""
        depth = sum(isinstance(screen, ProjectScreen) for screen in self.app.screen_stack)
        linked_screen = ProjectScreen(project_guid, project_name, id=f"project_screen_{depth}")

        def on_close(result) -> None:
            """Note any change for the projects list to reload, and pass a 'main screen' request on."""
            if (linked_screen.joined or linked_screen.edited or linked_screen.deleted
                    or linked_screen.others_changed):
                self.others_changed = True
            if result == 210:
                self.dismiss(210)

        self.app.push_screen(linked_screen, callback=on_close)

    @on(Button.Pressed, "#linked_projects_btn")
    def handle_linked_projects_button(self, event: Button.Pressed) -> None:
        """Open the Linked Projects screen when the Linked Projects button is pressed."""
        self.action_linked_projects()

    def action_delete_project(self) -> None:
        """Delete the project once the user has typed its name to confirm (the Delete Project button), then close
        this screen. Leaders only."""
        if self.still_opening():
            return
        if not self.can_edit:
            self.notify(f"Only the project's leaders ({', '.join(EDITOR_ASSIGNMENT_TYPES)}) can delete it",
                        timeout=5, severity="warning")
            return

        def on_confirm(proceed: bool) -> None:
            """Delete the project via the app once confirmed, and close this screen if it went."""
            if proceed and self.app.delete_project(self.project_guid, self.project_name):
                self.deleted = True
                self.dismiss(200)

        posts = len(self.post_text) if self.list_read("project_posts_table") else None
        self.app.push_screen(ConfirmDeleteProjectScreen(self.project_name, len(self.members), posts),
                             callback=on_confirm)

    @on(Button.Pressed, "#delete_project_btn")
    def handle_delete_project_button(self, event: Button.Pressed) -> None:
        """Start deleting the project when the Delete Project button is pressed."""
        self.action_delete_project()

    # --- the team -------------------------------------------------------------

    def _highlighted_member(self, doing: str):
        """The members row under the cursor if the user may manage the team and it can be changed here,
        otherwise None after warning why not. doing completes 'can ...'."""
        if self.still_opening():
            return None
        if not self.can_edit:
            self.notify(f"Only the project's leaders ({', '.join(EDITOR_ASSIGNMENT_TYPES)}) can {doing}",
                        timeout=5, severity="warning")
            return None
        table = self.query_one("#project_members_table", DataTable)
        if table.row_count == 0:
            self.notify("This project has no members to select", timeout=5, severity="warning")
            return None
        row = table.get_row_at(table.cursor_row)
        if not is_direct_member(row):
            self.notify(f"{row[0]} belongs to the project through a role ({row[2]}), not directly: change the "
                        f"role's appointments in Project Roles (ctrl+a) instead", timeout=10, severity="warning")
            return None
        return row

    def _team_changed(self) -> None:
        """Re-read the members after a change to the team, and note that the project changed."""
        self.edited = True
        self._load_members()

    def action_add_member(self) -> None:
        """Open the Add Member screen and add the person it returns (ctrl+n on the members list, or the
        Add Member button). Leaders only."""
        if self.still_opening():
            return
        if not self.can_edit:
            self.notify(f"Only the project's leaders ({', '.join(EDITOR_ASSIGNMENT_TYPES)}) can add members",
                        timeout=5, severity="warning")
            return

        def on_add(result: dict | None) -> None:
            """Add the person via the app and reload the members if it succeeded."""
            if result and self.app.add_project_member(self.project_guid, result["guid"], result["name"],
                                                      result["assignment_type"]):
                self._team_changed()

        self.app.push_screen(AddProjectMemberScreen(self.project_name, {row[4] for row in self.members}),
                             callback=on_add)

    @on(Button.Pressed, "#add_member_btn")
    def handle_add_member_button(self, event: Button.Pressed) -> None:
        """Open the Add Member screen when the Add Member button is pressed."""
        self.action_add_member()

    def action_change_assignment(self) -> None:
        """Change the highlighted member's assignment type (Enter on the members list, or the Change Type
        button). Refused if it would leave the project without a leader."""
        row = self._highlighted_member("change members' assignments")
        if row is None:
            return
        name, current, _, _, guid = row

        def on_change(assignment_type: str | None) -> None:
            """Apply the new assignment type via the app, unless it would leave no leader."""
            if not assignment_type:
                return
            if leaves_no_leader(self.members, guid, assignment_type):
                self.notify(f"{name} is the project's only leader: make someone else a "
                            f"{' or '.join(EDITOR_ASSIGNMENT_TYPES)} first", timeout=10, severity="warning")
                return
            if self.app.change_member_assignment(self.project_guid, guid, name, assignment_type):
                self._team_changed()

        self.app.push_screen(ChangeAssignmentScreen(self.project_name, name, current), callback=on_change)

    @on(Button.Pressed, "#change_assignment_btn")
    def handle_change_assignment_button(self, event: Button.Pressed) -> None:
        """Change the highlighted member's assignment when the Change Type button is pressed."""
        self.action_change_assignment()

    @on(DataTable.RowSelected, "#project_members_table")
    def handle_members_table_selected(self, event: DataTable.RowSelected) -> None:
        """Selecting a member's row changes their assignment type, for a leader (for anyone else it does nothing,
        as before leaders could manage the team)."""
        if self.can_edit:
            self.action_change_assignment()

    def action_remove_member(self) -> None:
        """Remove the highlighted member after confirmation (ctrl+d or the Remove button). Refused if it
        would leave the project without a leader."""
        row = self._highlighted_member("remove members")
        if row is None:
            return
        name, _, _, _, guid = row
        if leaves_no_leader(self.members, guid, None):
            self.notify(f"{name} is the project's only leader: make someone else a "
                        f"{' or '.join(EDITOR_ASSIGNMENT_TYPES)} first", timeout=10, severity="warning")
            return

        def on_confirm(proceed: bool) -> None:
            """Remove the member via the app once confirmed, and reload the members if it succeeded."""
            if proceed and self.app.remove_project_member(self.project_guid, guid, name):
                self._team_changed()

        self.app.push_screen(ConfirmRemoveMemberScreen(self.project_name, name, guid == self.app.user_GUID),
                             callback=on_confirm)

    @on(Button.Pressed, "#remove_member_btn")
    def handle_remove_member_button(self, event: Button.Pressed) -> None:
        """Remove the highlighted member when the Remove button is pressed."""
        self.action_remove_member()

    def action_roles(self) -> None:
        """Open the Project Roles screen (ctrl+a or the Project Roles button); reload the members if a role or
        appointment changed there, and go on to the main screen if it asked to (210)."""
        if self.still_opening():
            return
        roles_screen = ProjectRolesScreen(self.project_guid, self.project_name, self.can_edit, self.members)

        def on_close(result) -> None:
            """Pick up changes made on the roles screen, and pass a 'main screen' request on."""
            if roles_screen.changed:
                self._team_changed()
            if result == 210:
                self.dismiss(210)

        self.app.push_screen(roles_screen, callback=on_close)

    @on(Button.Pressed, "#project_roles_btn")
    def handle_project_roles_button(self, event: Button.Pressed) -> None:
        """Open the Project Roles screen when the Project Roles button is pressed."""
        self.action_roles()

    # --- joining --------------------------------------------------------------

    def action_join(self) -> None:
        """Join the project with the selected assignment type and reload the members (Ctrl+W or the Join button).

        Warns instead if the user is already a member.
        """
        if self.still_opening():
            return
        if self.is_member:
            self.notify("You are already a member of this project", timeout=5, severity="warning")
            return
        assignment_type = self.query_one("#project_join_assignment_type", Select).value
        if self.app.join_project(self.project_guid, assignment_type):
            self.joined = True
            self._load_members()

    @on(Button.Pressed, "#project_join_btn")
    def handle_join_button(self, event: Button.Pressed) -> None:
        """Join the project when the Join Project button is pressed."""
        self.action_join()

    # --- resources ------------------------------------------------------------

    def action_resource_feedback(self) -> None:
        """Open the feedback screen for the highlighted resource, or warn if there are none."""
        if self.list_unavailable("project_resources_table", "resources"):
            return
        table = self.query_one("#project_resources_table", DataTable)
        if table.row_count == 0:
            self.notify("This project has no resources listed or scoped to it", timeout=5, severity="warning")
            return
        row = table.get_row_at(table.cursor_row)
        self.app.push_screen(ElementFeedbackScreen(row[4], f"{row[1]}: {row[0]}", row[1]))

    @on(Button.Pressed, "#project_resource_feedback_btn")
    def handle_resource_feedback_button(self, event: Button.Pressed) -> None:
        """Open feedback on the highlighted resource when the Feedback on Resource button is pressed."""
        self.action_resource_feedback()

    # --- comments -------------------------------------------------------------

    def action_add_comment(self) -> None:
        """Open the Add Comment screen and attach the result to the project."""
        def on_comment(comment: dict | None) -> None:
            """Add the comment to the project and reload the comments if it succeeded."""
            if not comment:
                return
            if self.app.add_project_comment(self.project_guid, comment["text"], comment["comment_type"]):
                self._load_comments()

        self.app.push_screen(AddProjectCommentScreen(self.project_name), callback=on_comment)

    @on(Button.Pressed, "#add_project_comment_btn")
    def handle_add_comment_button(self, event: Button.Pressed) -> None:
        """Open the Add Comment screen when the Add Comment button is pressed."""
        self.action_add_comment()

    # --- general actions (bindings) -------------------------------------------

    def action_feedback(self) -> None:
        """ctrl+o or Enter gives feedback on whichever of a post or a resource was last active."""
        resources_table = self.query_one("#project_resources_table", DataTable)
        if self.focused is resources_table or self.last_active_table == "project_resources_table":
            self.action_resource_feedback()
        else:
            self.action_post_feedback()

    def action_add_item(self) -> None:
        """ctrl+n adds a comment when the comments list was last active, a member when the members list was,
        and a blog post otherwise."""
        if self.last_active_table == "project_comments_table":
            self.action_add_comment()
        elif self.last_active_table == "project_members_table":
            self.action_add_member()
        else:
            self.action_new_blog_post()

    def action_back(self) -> None:
        """Escape goes back to the projects list, dismissing with 200."""
        self.dismiss(200)

    def action_quit(self) -> None:
        """q goes straight back to the main screen, dismissing the projects list too."""
        self.dismiss(210)
