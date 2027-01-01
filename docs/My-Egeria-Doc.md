<!-- SPDX-License-Identifier: CC-BY-4.0 -->
<!-- Copyright Contributors to the ODPi Egeria project. -->

# My Profile Application: Reference Guide

This guide explains how the **My Profile Application** (`my_profile.py`) is put together: its screens, the handler mixins behind them, the Egeria calls each flow makes, and the codes screens use to talk to the app. To learn how to *use* the app (configuration, starting it, keys), see the [My Profile App User Manual](my_egeria_manual.md).

All source files named here are in `my_egeria/my_egeria/`.

---

## Source Layout

| File | Contents |
| :--- | :--- |
| `my_profile.py` | `MyProfileApp`: startup, profile loading, table population, menu dispatch, comments-from-main |
| `MainScreen.py` | The dashboard: tables, Other Functions menu, row-selection tracking |
| `SplashScreen.py` | Welcome card; its Change User button opens `ChangeUserScreen` |
| `ChangeUserScreen.py` | Collects a new user and password and checks Egeria accepts them |
| `ConnectionErrorScreen.py` | Shown when the profile can't be loaded; retries until Egeria accepts the credentials |
| `CreateProfileScreen.py` | First-time profile creation |
| `elements_crud_handler.py` | `ElementsCrudMixin`: add/edit/delete routing, comments screen routing |
| `AddToElementsScreens.py` | `BaseAddScreen` and every Add screen |
| `EditElementsScreens.py` | `BaseEditScreen`, `ConfirmDeleteScreen`, per-table edit screens, `EditProfileScreen` |
| `AddCommentScreen.py`, `ShowCommentsScreen.py` | Commenting on a row; viewing and replying to comment threads |
| `feedback_handler.py`, `FeedbackScreens.py` | `FeedbackMixin`, `FeedbackScreen`, `FeedbackLogScreen` |
| `shop_for_data_handler.py` | `ShopForDataMixin`: catalog loading, sampling, subscriptions |
| `catalog_handler.py` | `CatalogMixin`: what is inside a glossary, catalog, dictionary, business domain or root collection, and a product's sample data, for the overview |
| `ShopForDataScreen.py`, `SelectionOverviewScreen.py`, `GenericDataViewScreen.py`, `CreateSubscriptionRequestScreen.py`, `SearchForTermScreen.py` | Shop for Data screens |
| `ViewSubscriptionsScreen.py` | Subscriptions menu entry |
| `tech_types_handler.py`, `TechnologyTypeScreens.py` | `TechTypesMixin` and the technology type screens |
| `team_handler.py`, `TeamsScreen.py`, `TeamScreen.py` | `TeamsMixin` (team membership through roles; finding, creating, joining and leaving teams), `TeamsScreen` with `ConfirmLeaveTeamScreen`, and `TeamScreen` (one team's details, members, roles, blog and comments; joining it; and, for its leaders, editing it, managing its members and deleting it) |
| `TeamManageScreens.py` | `CreateTeamScreen`, `EditTeamScreen`, the same form filled with a team's details, and `ConfirmDeleteTeamScreen` |
| `TeamRolesScreen.py` | `TeamRolesScreen` (a team's roles and who holds them), built on `ProjectRolesScreen` |
| `TeamHierarchyScreen.py` | `TeamHierarchyScreen` (a tree of the teams above and below a team), `TeamTree` and `FindTeamScreen` |
| `team_roles_handler.py` | `TeamRolesMixin` (selecting a role, glossary term callbacks) |
| `bookmarks_handler.py`, `MyBookMarksScreen.py` | `BookmarksMixin` (bookmarks kept in a personal collection) and the bookmarks screen |
| `network_handler.py`, `MyNetworkScreen.py` | `NetworkMixin` (peers linked by `Peer` relationships), `MyNetworkScreen` and `ConfirmRemovePeerScreen` |
| `community_handler.py`, `CommunitiesScreen.py` | `CommunitiesMixin` (community membership through `AssignmentScope` relationships, resources, feedback on posts and resources), `CommunitiesScreen`, `CreateCommunityScreen` and `ConfirmLeaveCommunityScreen` |
| `CommunityScreen.py` | `CommunityScreen` (one community's members, blog, resources and comments, and joining it), `NewBlogPostScreen`, `AddCommunityCommentScreen`, `ElementFeedbackScreen` (likes, ratings and comments on a blog post or resource) and `RateElementScreen` |
| `project_handler.py`, `ProjectsScreen.py` | `ProjectsMixin` (project membership through `AssignmentScope` relationships, details and progress, team members and roles, resources, linked projects, blog notes, comments), `ProjectsScreen`, `CreateProjectScreen` and `ConfirmLeaveProjectScreen` |
| `ProjectScreen.py` | `ProjectScreen` (one project's details, members, blog, resources and comments; joining it; and, for its leaders, editing, recording progress, managing the team and deleting it), `NewProjectBlogPostScreen` and `AddProjectCommentScreen` |
| `ProjectManageScreens.py` | The leader-only project forms: `EditProjectScreen`, `ProjectProgressScreen`, `AddProjectMemberScreen`, `ChangeAssignmentScreen`, `ConfirmRemoveMemberScreen` and `ConfirmDeleteProjectScreen`, plus `can_edit_project` |
| `ProjectRolesScreen.py` | `ProjectRolesScreen` (a project's roles and who holds them), `ProjectRoleFormScreen` and `ConfirmRoleActionScreen` |
| `ProjectLinksScreen.py` | `ProjectLinksScreen` (a tree of the project's hierarchy and dependency links), `LinksTree`, `AddProjectLinkScreen` and `link_sentence` |
| `serve.py` | Serves the app in a web browser through `textual-serve` (the `serve_my_profile` console script) |
| `paging_support.py` | Egeria's paging contract as the handlers use it: `read_all`/`PagedRows`, the "at least" and "none" words, and the found / absent / unknown guards that writes check first (see [Paging and write guards](#paging-and-write-guards)) |
| `background_lists.py` | `BackgroundLists`, for a screen that reads its element and lists after it appears. `read_on_daemon_thread` runs a read so that quitting doesn't wait for it (use it only to read, as Python stops the thread at exit); Shop for Data's catalogs use it too. `load_first` reads what decides what the user may do, and `still_opening` tells the user when an action needs that. `load_list` reads one list with its table marked as loading, `list_read` says whether its latest read succeeded, and `list_unavailable` tells the user when an action needs a list that isn't in yet or couldn't be read |
| `plain_text.py` | Shows text from Egeria or a person as typed: the `DataTable` and `Tree` to use instead of Textual's own, `styled` for our own markup with such text in it, and `plain_options` for a Select. Where a Static or Label shows only such text, pass `markup=False` |
| `UserIdentitiesScreen.py` | Read-only user identity table |
| `StatusScreen.py` | Result message with copy-GUID |
| `profile_utils.py` | Environment check, Egeria access check (`check_egeria_access`), the shared screen heading (`set_screen_heading`) and data clean-up helpers |
| `my_profile.tcss` | Layout and theme |
| `RETURN_CODES.md`, `catalog_api_calls.md` | Return-code list and Shop for Data API notes |

---

## Application Structure

```mermaid
classDiagram
    class App
    class MyProfileApp {
        SCREENS
        BINDINGS: q, ctrl+r, ctrl+f, f3
        on_mount()
        mainline(splash_return)
        change_user() / change_user_callback()
        connection_error_callback()
        _load_profile_and_populate()
        _after_profile_load()
        _process_profile_data()
        _populate_tables()
        handle_option_selected()
        add_comment() / add_comment_callback()
        _load_my_collections()
        check_action()
    }
    class TechTypesMixin
    class ShopForDataMixin
    class TeamRolesMixin
    class ElementsCrudMixin
    class FeedbackMixin
    class BookmarksMixin {
        show_my_bookmarks()
        list_my_bookmarks()
        add_my_bookmark() / delete_my_bookmark()
    }
    class NetworkMixin {
        show_my_network()
        list_my_peers()
        search_people()
        link_peer() / unlink_peer()
        get_peer_details()
    }
    class CommunitiesMixin {
        show_communities(find)
        open_community_row()
        list_my_communities()
        search_communities()
        get_community_members()
        get_community_resources()
        create_community()
        join_community() / leave_community()
        get_community_blog_posts() / add_community_blog_post()
        get_community_comments() / add_community_comment()
        get_element_feedback() / add_element_comment()
        like_element() / unlike_element() / rate_element()
    }
    class ProjectsMixin {
        show_projects(find)
        open_project_row()
        list_my_projects()
        search_projects()
        get_project_members()
        get_project_resources()
        get_project_details() / get_project_valid_values()
        update_project_details() / record_project_progress()
        search_people_for_project()
        add_project_member() / change_member_assignment() / remove_project_member()
        get_project_roles() / create_project_role() / update_project_role()
        delete_project_role() / unlink_project_role()
        appoint_to_role() / end_role_appointment()
        get_project_links() / add_project_link() / remove_project_link()
        delete_project()
        create_project()
        join_project() / leave_project()
        get_project_blog_posts() / add_project_blog_post()
        get_project_comments() / add_project_comment()
    }
    class TeamsMixin {
        show_teams(find)
        open_team_row() / open_team_for_role()
        list_my_teams() / search_teams()
        get_team()
        create_team()
        join_team() / leave_team()
        update_team()
        set_team_member() / remove_team_member()
        create_named_role() / update_named_role() / remove_named_role()
        appoint_to_team_role() / end_team_appointment()
        delete_team()
        get_team_blog_posts() / add_team_blog_post()
        get_team_comments()
        get_team_chain() / get_team_links()
        check_sub_team() / link_sub_team() / unlink_sub_team()
    }
    App <|-- MyProfileApp
    TechTypesMixin <|-- MyProfileApp
    ShopForDataMixin <|-- MyProfileApp
    TeamRolesMixin <|-- MyProfileApp
    ElementsCrudMixin <|-- MyProfileApp
    FeedbackMixin <|-- MyProfileApp
    BookmarksMixin <|-- MyProfileApp
    NetworkMixin <|-- MyProfileApp
    CommunitiesMixin <|-- MyProfileApp
    ProjectsMixin <|-- MyProfileApp
    TeamsMixin <|-- MyProfileApp
```

- **App bindings:**
  - `q` quits with `200`.
  - `ctrl+r` re-runs the profile load and table population.
  - `ctrl+f` (feedback) and `f3` (feedback log) are *priority* bindings. Textual ignores ordinary App bindings while a modal screen is active, and priority bindings get round that.
- **`check_action`** hides and disables `view_feedback_log` unless the current user is the feedback owner (`garygeeke`).
- **Screen registration:** the screens that need no arguments are registered by name in `SCREENS`. Every screen that's built with data (the community, project, network, bookmarks, feedback and confirmation screens, among others) is pushed as an instance instead.
- **Mixins and `@on`:** the mixins are plain Python classes, not Textual message pumps. Textual only collects `@on(...)`-decorated handlers from classes built with its own metaclass, so an `@on` handler defined on a mixin is never dispatched. Put any `@on` handler on `MyProfileApp` itself and have it delegate to the mixin, as `_on_roles_row_selected` and `_on_associations_row_selected` do. Handlers found by name (`on_worker_state_changed`, `action_*`) and callbacks passed to `push_screen` work on mixins.
- **Screen headings:** every screen with a header calls `set_screen_heading(screen, context)` from `on_mount`. It sets the title to `Egeria - <context>` (just `Egeria` on the main screen) and the sub-title to `User: <user>, Karma Points: <points>`, read from the app's `user_name` and `karma_points`. The app passes `app=self` when it sets the main screen's heading itself, because `screen.app` isn't always available then. It does that in `_process_profile_data`, once the Karma Points are known, and in `change_user`. Screens opened later read the current values when they mount.
- **Diagnostic logging is off.** The app's `self.log(...)` and `self.app.log(...)` calls are commented out across every module, so the Textual developer console shows only Textual's own messages. Uncomment the ones you need to trace a problem. Where commenting one out would have left a block empty, a `pass` was added. The two "Unexpected table name" messages in `elements_crud_handler.py` are still logged, and also shown to the user with `notify`.
- **Entry point:** `main()` runs the app. It is the target of the `my_profile` console script.

---

## Paging and write guards

Egeria returns a list one page at a time. An empty page can mean the page was filtered empty rather than the end, and on some paths even a null page isn't reliably the end. `paging_support.py` (from pyegeria 6.2.42) wraps pyegeria's pager (`pyegeria.core.paging`) so the handlers follow one rule: never treat one page as the whole set, and never show a total or "none" unless Egeria confirmed the end.

- **Reading a list.** `read_all(fetch, method=...)` pages `fetch(start, size)` (up to `DISPLAY_MAX_PAGES`, 20) and returns a `PageResult`. `paged_rows(rows, read, what)` wraps the rows a handler builds as `PagedRows`, a plain list that also carries `complete` and, when the end wasn't confirmed, a `note` ("Showing at least N ..."). Every list's heading carries `heading_count(rows)`, such as " (at least 3)"; the note pops up only when `early_stop_note(rows)` returns it, which is when the read stopped before Egeria's end. Screens show `count_text(rows)` ("N" or "at least N") and `none_words(...)` ("No X found", or "No X found in what Egeria returned; Egeria didn't confirm there are no more").
- **Which reads can be confirmed.** pyegeria's pager decides per method (`TRUSTED_END_METHODS`, `GATED_TRUSTED_METHODS` in `pyegeria.core.paging`). A method in neither pages as "suspect", which is never confirmed. Of the reads My Profile makes, only My Network's `get_related_elements` can be confirmed, and only on a platform carrying odpi/egeria #9454 (Egeria 6.3.0 or later). Everything else is suspect: `find_communities`, `find_collections`, `find_actor_profiles`, `get_collection_members`, and the attached-element reads (comments, likes, ratings, note logs, blog notes). So on most screens the list carries an "at least" note, which the screen shows as a warning, and an empty list says "none found in what Egeria returned" rather than "none".
- **Guards before a write, by qualified name.** Before creating something that must be unique (the bookmarks collection, the feedback log, a community, a community's blog), the handler asks Egeria's exact unique-name read through `by_unique_name` / `async_by_unique_name`. **found** reuses the element; **absent** (Egeria's specific not-found) lets the create go ahead; **unknown** (any other answer or error) refuses with `unique_refusal(...)` words ("Couldn't confirm whether Egeria already holds ... Nothing was created; try again later.") and writes nothing. A handler that refuses inside a write raises `LookupUnconfirmed` and reports its message as a warning.
- **Guards before a write, by GUID.** "Is this already a member/peer?" checks (adding a bookmark, adding someone to My Network) page with `lookup(...)`, which also answers found / absent / unknown; only absent goes on to write, and unknown is refused with `refusal(...)` words.

---

## Startup and Profile Loading

```mermaid
flowchart TD
    START(["Launch"]) --> CHECK_ENV{"pydantic &gt;= 2.12.3?"}
    CHECK_ENV -- "No" --> EXIT430(["exit(430)"])
    CHECK_ENV -- "Yes" --> PUSH_MAIN["push_screen('main')"]
    PUSH_MAIN --> TASK["start task: _load_profile_and_populate()"]
    PUSH_MAIN --> SPLASH["push_screen('splash', callback=mainline)"]
    SPLASH -- "Continue to App: dismiss()" --> MAINLINE{"mainline(result)"}
    SPLASH -- "Change User → ChangeUserScreen:<br/>dismiss([user, pwd])" --> MAINLINE
    MAINLINE -- "list (user changed)" --> RELOAD["cancel task,<br/>change_user(user, pwd)"]
    MAINLINE -- "None" --> AWAIT["await task"]
    TASK --> GET["MyProfile._async_get_my_profile(JSON)<br/>formatted locally as 'My-User-MD' (DICT)"]
    GET -- "PyegeriaConnectionException" --> ERR["set load_error,<br/>return False"]
    GET -- "PyegeriaException" --> ACCESS["check_egeria_access()<br/>for the reason"] --> ERR
    GET --> PROC["_process_profile_data()<br/>• 'User-Identities' formatted from the same JSON<br/>• get_my_to_dos('My-User-ToDos')<br/>• resolve user GUID (fallback: 'Actor-Profiles')"]
    PROC --> POP["_populate_tables()"]
    AWAIT --> AFTER{"_after_profile_load()"}
    RELOAD --> AFTER
    AFTER -- "load_error set" --> CES["ConnectionErrorScreen(load_error)<br/>callback=connection_error_callback"]
    CES -- "200 (Egeria accepts credentials)" --> RELOAD2["_load_or_create_profile()"] --> AFTER
    CES -- "201 Change User" --> CUS["ChangeUserScreen<br/>callback=change_user_callback"]
    CUS -- "[user, pwd]" --> RELOAD
    CUS -- "200 (cancelled)" --> AFTER
    CES -- "402 Quit" --> EXIT402(["exit(402)"])
    AFTER -- "no error" --> FOUND{"Profile found?"}
    FOUND -- "Yes" --> DASH["Main dashboard"]
    FOUND -- "No" --> CPS["CreateProfileScreen<br/>callback=new_profile_return"]
    CPS -- "200" --> REREAD["re-read 'My-User-MD', populate"] --> DASH
    CPS -- "not 200" --> EXIT403(["exit(403)"])
```

- **One profile read.** The profile is read once, as JSON, and the `My-User-MD` and `User-Identities` views are both formatted from it locally with `_generate_my_profile_output(raw, "My", "MyProfile", "DICT", <report spec>)`. Only if the raw profile isn't a dict are the identities read separately, with `get_my_profile(report_spec="User-Identities", output_format="DICT")`.
- **Parallel loading.** The profile load starts as soon as the app mounts, while the splash screen is still showing. If the user switches account, the background task is cancelled and the load is repeated for the new user.
- **Escape on the splash screen** dismisses it, the same as **Continue to App**. It must dismiss rather than `pop_screen`, because `pop_screen` discards the pushed screen's callback, so `mainline` (and the missing-profile check) would never run.
- **Load failures don't exit.** `_load_profile_and_populate` catches the error, records a message in `self.load_error` and returns `False`. `_after_profile_load` (shared by the startup path and `_load_or_create_profile`) checks `load_error` *before* the missing-profile check, so an unreachable Egeria never sends the user to Create Profile. A `PyegeriaConnectionException` gives a fixed "Unable to connect to the Egeria platform at …" message; any other `PyegeriaException` calls `check_egeria_access` for the reason, because `str(e)` is often empty (for example on a 401).
- **`ConnectionErrorScreen`** retries every `RETRY_INTERVAL` (10) seconds from a 1-second `set_interval` countdown, or on **Retry Now** (`r`). Each attempt calls `check_egeria_access` with the user in `settings.User_Profile`, and updates the reason shown if it changed. It dismisses with `200` once Egeria accepts the credentials, `201` for **Change User** (`u`) and `402` for **Quit** (`q`), stopping the timer each time. `connection_error_callback` reloads the profile on `200`, pushes `ChangeUserScreen` on `201`, and otherwise calls `exit(402)`.
- **`check_egeria_access(view_server, platform_url, user, password)`** returns `None` if Egeria is reachable and accepts the credentials, otherwise a message. The `Egeria` constructor checks the platform answers; the token request then checks the credentials. A successful `create_egeria_bearer_token()` is not proof on its own: on a 401 it returns Egeria's JSON error body as if it were the token, so a token starting with `{` is treated as a rejection and its `exceptionErrorMessage` is reported.
- **Change User** is reached three ways: the splash screen's button, the **Change User** menu option, and the connection error screen. All three push `ChangeUserScreen`, which validates the new credentials with `check_egeria_access` before dismissing with `[user, password]`; on a failure it shows the reason and stays open. It dismisses with `200` on Cancel or `Escape`. From the splash screen, a cancel leaves the splash showing; a list is passed on through the splash's own `dismiss` to `mainline`.
- **`change_user(user, pwd)`** does the switch. It sets the app's user and password, writes them into pyegeria's cached `settings.User_Profile` (screens read the user from there, so every screen opened afterwards runs its Egeria calls as the new user), and exports `EGERIA_USER` / `EGERIA_USER_PASSWORD` so pyegeria clients, commands and subprocesses started from the app use them too. It then resets `karma_points` to 0 and resets the main screen's heading (the new user's points arrive with their profile), clears `my_profile_data`, calls `refresh_bindings()` (the feedback-log binding depends on the user) and runs `_load_or_create_profile()`.
- **`change_user_callback`** handles the menu and connection-error routes. If `ChangeUserScreen` is cancelled while `load_error` is set, it calls `_after_profile_load(False)`, which puts the connection error screen back; otherwise a cancel does nothing.
- **What `_process_profile_data` extracts** from the first `My-User-MD` record:
  - Contribution Record, which supplies the Karma Points (the main screen's heading is updated with them straight away);
  - Projects, Teams, Communities and Roles;
  - Note Logs, split into blogs and journal by their `class`.

### Create Profile

`CreateProfileScreen` builds a `NewElementRequestBody` from its fields and calls `MyProfile.add_my_profile(body)`:
- the qualified name is made from "Person", the employee ID, the country and the given and family names;
- `initials` is set to `"PAT"` and `employeeType` to `"Full-Time"`.

It returns `200` on success and `401` on failure.

---

## Main Screen Data Sources

| Table id | Source | Notes |
| :--- | :--- | :--- |
| `associations_table` | Communities from `My-User-MD` | `Enter` on a row opens that community: `_on_associations_row_selected` → `open_community_row` → `CommunityScreen` |
| `my_collections_table` | `Egeria.find_collections("*", JSON)`, paged with `read_all`, keeping those whose `elementHeader.versions.createdBy` is the current user, minus the bookmarks collection (`_load_my_collections`) | |
| `roles_table` | Roles from `My-User-MD` | `Enter` on a role linked to a team opens [that team](#team-and-role-exploration) |
| `teams_table` | Teams from `My-User-MD` (the team's name is in its `Name` column) | `Enter` on a row opens that team: `_on_teams_row_selected` → `open_team_row` → `TeamScreen` |
| `blogs_table`, `journal_table` | Note Logs from `My-User-MD` | |
| `todos_table` | `MyProfile.get_my_to_dos(report_spec="My-User-ToDos")` | |
| `user_identity_table` | `User-Identities`, formatted from the profile JSON already read | |
| `projects_table` | Projects from `My-User-MD` | `Enter` on a row opens that project: `_on_projects_row_selected` → `open_project_row` → `ProjectScreen` |

`communities_table` is not on the main screen (communities show in User Associations); `_populate_tables_sync` skips any table that isn't composed.

`MainScreen` tracks the selected table and row through focus, highlight, select and cell events. It uses them for `ctrl+t` (edit table), `ctrl+n` (add comment), `ctrl+o` (show comments), `ctrl+k` (bookmark the row) and `ctrl+b` (bookmarks), and `Enter` on a User Associations or Projects row opens that community or project.

### Other Functions menu dispatch (`handle_option_selected`)

| Option | Action |
| :--- | :--- |
| Catalogs/Shop for Data | `handle_shop_for_data_option()` |
| Edit Profile | `EditProfileScreen(karma_points, user_profile, user_GUID)` |
| Subscriptions | `ViewSubscriptionsScreen()` |
| Technology Types | `handle_technology_types_option()` |
| User Bookmarks | `show_my_bookmarks()` |
| My Network | `show_my_network()` |
| Work with Communities | `show_communities()` |
| Find Community | `show_communities(find=True)`: the same screen, with focus on the search input |
| Work with Projects | `show_projects()` |
| Find Project | `show_projects(find=True)`: the same screen, with focus on the search input |
| Work with Teams | `show_teams()` |
| Find Team | `show_teams(find=True)`: the same screen, with focus on the search input |
| Change User | `ChangeUserScreen()`, callback `change_user_callback` |
| Leave Feedback | `action_feedback()` |
| Feedback Log | `action_view_feedback_log()` (owner only) |

---

## Element Management (Add, Edit, Delete)

Three routing tables in `elements_crud_handler.py` drive everything, all keyed by the main-screen table id:

| Table id | Edit screen | Add screen | Delete call |
| :--- | :--- | :--- | :--- |
| `associations_table` | `EditAssociationsScreen` | `AddAssociationScreen` | `delete_community` |
| `blogs_table` | `EditBlogsScreen` | `AddBlogEntryScreen` | `delete_metadata_element` |
| `communities_table` | `EditCommunitiesScreen` | `AddCommunityScreen` | `delete_community` |
| `journal_table` | `EditJournalScreen` | `AddJournalEntryScreen` | `delete_metadata_element` |
| `my_collections_table` | `EditCollectionsScreen` | `AddCollectionScreen` | `delete_collection` |
| `projects_table` | `EditProjectsScreen` | `AddProjectScreen` | `ProjectsMixin.delete_project`, for the project's leaders only |
| `roles_table` | `EditRolesScreen` | `AddRoleScreen` | `delete_actor_role` |
| `teams_table` | `EditTeamsScreen` | `AddTeamScreen` | `TeamsMixin.delete_team`, for the team's leaders only |
| `todos_table` | `EditTodosScreen` | `AddTodoScreen` | `delete_metadata_element` |
| `user_identity_table` | `EditIdentitiesScreen` | `AddUserIdentityScreen` | `delete_user_identity` |

These are `EDIT_TABLE_ROUTES`, `ADD_TABLE_ROUTES` and `DELETE_METHODS`. Blogs, journal entries and to-dos have no bespoke SDK delete, so they use the generic `delete_metadata_element`. It takes only a GUID, so it cannot get the element's type wrong.

### Edit screens (`BaseEditScreen`)

- **On mount:** each subclass names its `SOURCE_TABLE`, and the screen copies that table's columns and rows from the main screen.
- **`ctrl+n` (add row):** calls `app.add_to_tables(SOURCE_TABLE, row)`, which pushes the Add screen from `ADD_TABLE_ROUTES`.
- **`ctrl+d` (delete row):** takes the GUID from the row's last column and pushes `ConfirmDeleteScreen`. If the user confirms, it calls `app.delete_element(SOURCE_TABLE, guid)`, which looks up `DELETE_METHODS` and calls Egeria (for a project or team, it calls `delete_project` or `delete_team` instead). The row is removed only if that returns `True`.
- **`Escape`:** dismisses with `[(row_key, row_values), ...]`. The table's edit callback then writes those rows back to the main table through `_write_back_rows()`.

### Add screens

The newer Add screens subclass **`BaseAddScreen`**. A subclass declares its form and implements only the Egeria calls:

```python
class AddCollectionScreen(BaseAddScreen):
    SCREEN_ID = "add_collection_screen"
    ELEMENT_NAME = "Collection"
    FIELDS = [("collection_name", "Name of Collection", True), ...]   # (input id, label, required)
    LINK_LABEL = None             # set to show a "link to my profile" switch

    def create_element(self, client, values) -> str: ...   # returns the new GUID
    def link_element(self, client, guid) -> None: ...      # only needed if LINK_LABEL is set
```

`BaseAddScreen` provides:
- connection settings;
- the form layout;
- required-field validation, which names the missing fields;
- the `Egeria` client lifecycle, including bearer token, session close and error notices;
- the optional link to the user's profile, skipped with a warning if the profile GUID is unknown;
- clearing the form after a successful add (a failed add keeps the input so it can be corrected);
- the Add button (`ctrl+s`) and `Escape` to go back.

The screen stays open for repeated adds and dismisses with `200`.

| Add screen | Base | Egeria calls |
| :--- | :--- | :--- |
| `AddCollectionScreen` | `BaseAddScreen` | `create_collection(display_name, description, category)` |
| `AddUserIdentityScreen` | `BaseAddScreen` | `create_user_identity(body)` with `UserIdentityProperties`; `link_identity_to_profile(identity_guid, profile_guid)` |
| `AddTodoScreen` | `BaseAddScreen` | `create_my_todo(todo_name, description, priority, activity_status="REQUESTED")` |
| `AddBlogEntryScreen` | `BaseAddScreen` | `blog_my_activity(body)` with `BlogEntryProperties` (attached to the user's blog) |
| `AddJournalEntryScreen` | `BaseAddScreen` | `journal_my_activity(body)` with `JournalEntryProperties` (attached to the user's journal) |
| `AddProjectScreen` | `BaseAddScreen` | `create_project(...)`; link: `add_to_project_team(project_guid, actor_guid=profile GUID, assignment_type="Leader")` |
| `AddCommunityScreen` | `BaseAddScreen` | `create_community(body)` with `CommunityProperties` |
| `AddRoleScreen` | `BaseAddScreen` | `create_actor_role(body)` with `PersonRoleProperties`; link: `link_person_role_to_profile(role_guid, profile_guid)` |
| `AddTeamScreen` | `BaseAddScreen` | `create_actor_profile(body)` with `TeamProperties`; join as leader: `create_team_role` (`create_actor_role` and `link_assignment_scope`), then `link_person_role_to_profile(role, profile)` |
| `AddAssociationScreen` | `ModalScreen` | None: a chooser that dismisses with `"project"` or `"community"`. `add_association_callback` then pushes `AddProjectScreen` or `AddCommunityScreen`. |

`BaseAddScreen.validate(values)` lets a subclass reject values before any Egeria call. To-Do checks that its priority is a whole number; Project checks its kind and its `YYYY-MM-DD` dates.

A person who creates a team becomes its leader, by being appointed to its shared leader role: see [Team and Role Exploration](#team-and-role-exploration). `link_element()` can read the form values through `self.last_values`. Communities have no "link to me" step; the user joins a community separately from [Work with Communities](#work-with-communities).

When any Add screen closes, its `add_*_callback` calls `_after_add()`. That pops back to the main screen, which drops the edit screen's stale rows, and schedules `action_refresh()` so the new element appears.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant Main as MainScreen
    participant Crud as ElementsCrudMixin
    participant Edit as Edit screen (BaseEditScreen)
    participant Add as Add screen
    participant Egeria as pyegeria Egeria client

    User->>Main: select table, ctrl+t
    Main->>Crud: edit_tables(table)
    Crud->>Edit: push_screen(EDIT_TABLE_ROUTES[table])
    alt add a row (ctrl+n)
        Edit->>Crud: add_to_tables(table, row)
        Crud->>Add: push_screen(ADD_TABLE_ROUTES[table](table, user_GUID))
        User->>Add: fill form, Add
        Add->>Egeria: create (and optionally link to profile)
        Egeria-->>Add: new GUID
        User->>Add: Quit
        Add->>Crud: dismiss(200) → add_*_callback → _after_add()
        Crud->>Main: pop to main, action_refresh()
    else delete a row (ctrl+d)
        Edit->>User: ConfirmDeleteScreen
        User->>Edit: Delete
        Edit->>Crud: delete_element(table, guid)
        Crud->>Egeria: DELETE_METHODS[table](guid)
        Egeria-->>Crud: ok / PyegeriaException
        Crud-->>Edit: True / False (row removed only on True)
    end
    User->>Edit: Escape
    Edit->>Crud: dismiss(rows) → _write_back_rows(table, rows)
    Crud->>Main: main screen
```

### Edit Profile

`EditProfileScreen` pre-fills the person properties and calls `Egeria.update_actor_profile(user_GUID, UpdateElementRequestBody{PersonProperties})`. It returns `200` on success and `401` on failure.

Its `ctrl+g`, `ctrl+l`, `ctrl+r` and `ctrl+t` keys return `"community"`, `"identity"`, `"role"` or `"team"`. `edit_profile_callback` then opens the matching edit screen.

---

## Comments and Threaded Responses

There are two ways to comment.

**1. From the main screen (`ctrl+n`).**
1. `app.add_comment(table, row)` finds the row's GUID column, falling back to a "Qualified Name" column.
2. It pushes `AddCommentScreen`, which dismisses with `[comment, type, guid]`.
3. `add_comment_callback` calls `Egeria.add_comment_to_element(guid, comment, TYPE)`.

**2. From the comments screen (`ctrl+o`).** `ShowCommentsScreen` handles both viewing comments and replying to them:

```mermaid
flowchart TD
    MAIN["MainScreen: select row, ctrl+o"] --> SHOW["show_comments(table, row)"]
    SHOW --> SCS["ShowCommentsScreen(table, row,<br/>selected_comment_guid=None)"]
    SCS --> LOAD["exec_report_spec('Comment-by-Element',<br/>element_guid = row GUID or comment GUID)"]
    LOAD --> LIST["Comment table: Comment, GUID, Qualified Name, Name"]
    LIST -- "ctrl+n" --> ADD["inline comment + type inputs →<br/>EgeriaTech.add_comment_to_element()"]
    ADD -- "dismiss(200)" --> CB
    LIST -- "ctrl+o on a comment" --> RESP["dismiss([250, comment_guid])"]
    RESP --> CB["show_comments_callback"]
    CB -- "[250, guid]" --> SHOW2["show_comments(selected_comment_guid=guid)"]
    SHOW2 --> SCS
    CB -- "200 / None" --> MAIN
```

A response is a comment whose anchor is another comment. Each `ctrl+o` re-opens the screen with the highlighted comment as its target, and `ctrl+n` there adds a response, so threads can nest to any depth. `q` and `Escape` on the comments screen call `app.pop_screen`.

---

## Feedback Mechanism

`FeedbackMixin` lets any user leave feedback from any screen.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant App as MyProfileApp (FeedbackMixin)
    participant FS as FeedbackScreen
    participant Egeria as Egeria (note logs)

    User->>App: ctrl+f (any screen) or "Leave Feedback"
    App->>App: record current screen class and title
    App->>FS: push_screen(FeedbackScreen(screen, title))
    User->>FS: category + text, Submit (ctrl+s)
    FS-->>App: {screen, screen_title, category, text}
    App->>Egeria: unique-name read of "NoteLog::garygeeke::My-Profile-App-Feedback"
    alt absent (Egeria's not-found)
        App->>Egeria: _async_create_note_log(...)
    else unknown
        App-->>User: warning, nothing written
    end
    App->>Egeria: _async_create_note(log_guid, note body)
```

Each note records:
- `qualifiedName`: `Note::{log_guid}::{user}::{timestamp}`
- `displayName`: `"{category} - {screen}"`
- `description`: the feedback text
- `additionalProperties`: `category`, `screen`, `screenTitle`, `submittedBy` and `submittedAt`

**Finding the log.** The log is found by Egeria's exact unique-name read (`async_by_unique_name`) and created only when that read says not-found. On any other answer the feedback isn't saved, and the user gets the "Couldn't confirm ..." warning, because a second log would split the feedback.

**Viewing the log.** `F3` or "Feedback Log" pages the notes with `_async_get_notes_for_note_log` (`async_read_all`), sorts them newest first and shows them in `FeedbackLogScreen`. The heading shows the count as "N entries", or "at least N entries" when Egeria didn't confirm the end.

**Privacy.** Only the owner (`FEEDBACK_LOG_OWNER = "garygeeke"`) can open the log. The app enforces this, not Egeria.

---

## Team and Role Exploration

A person belongs to a team through a role: a `PersonRole` they are appointed to (`PersonRoleAppointment`), linked to the team by an `AssignmentScope` relationship whose `assignmentType` says how its holders take part. Egeria also accepts a direct link from a person to a team, but then leaves the team out of their profile, so the app always uses roles.

Each team has one shared leader role (`Leader`) and one shared member role (`Contributor`), however many people hold them. Their qualified names are `TeamLeader::<team qualified name>` and `TeamMembers::<team qualified name>`, as in the Coco Pharmaceuticals sample data. `shared_team_role(client, team_guid, team, assignment_type)` in `team_handler.py` finds one by its qualified name, creating it the first time it is needed. `create_team_role` creates it, anchored to the team so that it is deleted with it, and deletes it again if it can't be linked.

`TeamScreen` opens from `TeamsScreen`, and from two main-screen tables:
- **From the Teams table:** `_on_teams_row_selected` → `open_team_row` → `TeamScreen`.
- **From the Roles table:** `_on_roles_row_selected` → `TeamRolesMixin.handle_roles_table_row_selection` → `open_team_for_role(role_guid, role_name)`, which reads the role and opens the team in its `assignmentScope`. The role's name doesn't matter. A role with no team gets a warning.

| `TeamsMixin` method | What it does |
| :--- | :--- |
| `get_team(guid)` | Reads `get_actor_profile_by_guid(guid, JSON, graph_query_depth=1)`, then each role in `assignedActors` with `get_actor_role_by_guid`. Returns the details, `super_team`, `sub_teams`, `roles` (with their holders), `members` (one row per person) and `complete`, which is `False` if a role couldn't be read. A role linked without an `assignmentType` takes the one its type (`TeamLeader`, `TeamMember`) implies |
| `list_my_teams()` | The user's teams, from `get_my_profile(JSON)`: through the roles they perform, or linked directly |
| `search_teams(text)` | `find_actor_profiles` for type `Team` (which includes `Organization`), paged with `read_all`. It passes `starts_with=False`, because the default only matches the start of a property |
| `create_team(name, description, team_type, identifier, lead)` | Refuses a duplicate name (`by_unique_name`), creates the team and, if `lead`, its shared leader role with the user appointed to it |
| `join_team(guid, role_guid)` | Appoints the user to the given role, or to the shared member role |
| `leave_team(guid)` | Ends the user's appointments to the team's roles, and any direct link. Refuses if they are the only leader (`leaves_no_leader`). Keeps a role that is also linked to something else (`also_for`), and says so |
| `update_team(guid, changes)` | Leaders only. Sends only the changes, as a merge update; clearing a property needs a full replace that resends the rest. A rename also renames the shared roles that still have the names the app gave them; the qualified names don't change |
| `set_team_member(guid, person, name, type)` | Leaders only. Adds a person, or changes their part, by appointing them to the shared role for `Leader` or `Contributor` and then ending their appointment to the other one. It replaces a direct link too. Refuses to demote the only leader |
| `remove_team_member(guid, person, name)` | Leaders only. The same as leaving, for someone else |
| `get_team_blog_posts(guid)` / `add_team_blog_post(guid, name, title, text)` / `get_team_comments(guid)` | Call the project methods `get_project_blog_posts`, `add_project_blog_post` and `get_project_comments` with `kind="team"`, which names the blog `NoteLog::<guid>::TeamBlog` and words the messages for a team. Not just for members |
| `create_named_role(guid, name, description, type)` | Leaders only. Creates a `PersonRole` anchored to the team (qualified name `PersonRole::<team GUID>::<name>`) and links it with the assignment type. Refuses a name already used in the team. If the link fails the role is deleted again |
| `update_named_role(guid, role, name, description, type)` | Leaders only. Sends only what changed. A shared role keeps its assignment type |
| `remove_named_role(guid, role)` | Leaders only. Deletes a role anchored to the team; only unlinks one that belongs to other work. Refuses a shared role |
| `appoint_to_team_role(...)` / `end_team_appointment(...)` | Leaders only. `link_person_role_to_profile` / `detach_person_role_from_profile` |
| `delete_team(guid)` | Leaders only. Deletes the team, and Egeria deletes the roles, blog, posts and comments anchored to it. The sample teams' shared roles aren't anchored, so they are deleted here, unless they are linked to something else too. Left behind, they would stay in their holders' profiles, and a new team with the same name couldn't have its own. `delete_element` calls this for a `teams_table` row |
| `get_team_links(guid)` / `get_team_chain(guid)` | A team with its parent and sub-teams / the same for the team and every team above it, and whether the top was reached. Both read `get_actor_profile_by_guid` at depth 1, once per team |
| `check_sub_team(parent, parent_name, sub, sub_name)` | Whether one team can become part of another, and the team it would leave. Refuses a loop, a link that exists, and a parent whose own parents can't all be read |
| `link_sub_team(...)` / `unlink_sub_team(...)` | Leaders of either team, whichever is being changed. `link_team_structure`, after `check_sub_team`, then `detach_team_structure` for the team it leaves / `detach_team_structure` |

Egeria lets any user change or delete a team, so the app has the only check. `can_lead_team(members, user_GUID)` in `TeamScreen.py` is `True` when the user's own member row includes `Leader`. The screen uses it to show or hide the leaders' controls, and `_team_to_manage` reads the team again and repeats it before every change.

`TeamScreen` shows the details, members, roles, latest blog posts and comments, and offers **Join Team** (`ctrl+w`) to anyone who isn't a member, as a plain member or in one of the team's other roles (`joinable_roles` leaves out leading roles). Its leaders also get **Edit Team** (`ctrl+t`), **Add Member** (`ctrl+n` with the members or roles list selected), **Change Type** (`Enter`) and **Remove** (`ctrl+d`). The last three reuse the project forms `AddProjectMemberScreen`, `ChangeAssignmentScreen` and `ConfirmRemoveMemberScreen`, with `area="Teams"` and their own assignment types. Anyone can post to the blog and comment: `ctrl+n` with that list selected opens `NewProjectBlogPostScreen` or `AddProjectCommentScreen`, also with `area="Teams"`. `Enter` or `ctrl+o` on a post opens `ElementFeedbackScreen`. `Escape` returns `200` and `q` returns `210`, which `TeamsScreen` passes on by closing too. Changes set `teams_changed`, and `team_callback` refreshes the main screen when the last team screen closes.

**Team Roles** (`ctrl+a`, or `Enter` on a role) opens `TeamRolesScreen(guid, team, can_edit, role_guid)`. It is [`ProjectRolesScreen`](#project-roles) with the same keys: it replaces the wording (`OWNER`, `AREA`, `LEADER_TYPES`, `ROLE_TYPES`) and the methods that call the app. It manages the roles anchored to the team, and its shared roles even when they aren't. `team_loses_lead` refuses a change that would leave the team with no leader. A leader who gives up their own lead there loses the leaders' buttons straight away.

**Hierarchy** (`ctrl+l`) opens `TeamHierarchyScreen(guid, name, can_edit)`: a tree from the top team down to this one, with the other sub-teams at each level. Other teams are read when they are expanded. Selecting a team dismisses with `{"guid", "name"}`, and `TeamScreen` opens it on top of itself, with its own screen id. Leaders get **Set Parent** (`ctrl+t`), **Add Sub-team** (`ctrl+n`) and **Remove Link** (`ctrl+d`). A team is part of only one other, so the screen asks before moving it. Egeria accepts a second parent and shows only the newer one: the old link stays, and reappears if the newer one is removed. So `link_sub_team` removes the old link itself. Egeria also accepts loops, so `check_sub_team` refuses them.

**Delete Team** is a button with no key. `ConfirmDeleteTeamScreen` is the project prompt, where the name must be typed, with a team's wording.

---

## Shop for Data and Catalog Exploration

```mermaid
flowchart TD
    MENU["Other Functions → Catalogs/Shop for Data"] --> HSO["handle_shop_for_data_option()"]
    HSO --> SFDS["push ShopForDataScreen<br/>(5 tables, loading spinners)"]
    HSO --> W["5 thread workers → exec_report_spec:<br/>• Glossaries<br/>• Digital-Product-Catalog-MyE<br/>• Data-Dictionaries<br/>• BusinessCapabilities<br/>• BasicCollections ('RootCollection')"]
    W --> WSC["on_worker_state_changed() fills tables"]
    SFDS -- "Enter on row: pushed on top" --> SOS["SelectionOverviewScreen"]
    SOS --> CAT["CatalogMixin<br/>get_catalog_item / get_catalog_members / get_catalog_sample"]
    SFDS -- "ctrl+l: [212, ...]" --> CB["shop_for_data_callback"]
    SFDS -- "ctrl+u: [211, ...]" --> CB
    CB -- "212" --> SAMPLE["request_to_sample_data_source()"] --> GDV["GenericDataViewScreen"]
    CB -- "211" --> SUB["request_to_subscribe_data_source()"] --> CSRS["CreateSubscriptionRequestScreen"]
    SFDS -- "ctrl+g: [201]" --> CB
    CB -- "201" --> SFT["SearchForTermScreen"]
    SOS -- "ctrl+u: pushed on top" --> CSRS
    GDV -- "ctrl+u: [211, name, qname]" --> GDVC["generic_data_view_callback"] --> CSRS
    CSRS -- "dict" --> CSC["create_subscription_callback → _create_subscription()<br/>• create_digital_subscription(body)<br/>• link_agreement_item(sub, item)<br/>• link_subscriber(profile, sub)"]
```

### Selection overview

`SelectionOverviewScreen(category, guid, name, qualified_name)` opens on top of Shop for Data (`OPENS` says which columns of each table hold these), so `Escape` (`200`) comes back to the same row; `q` returns `210`. It uses `CatalogMixin`, whose methods all run on background threads:

| Method | Does |
| :--- | :--- |
| `get_catalog_item(guid, qualified_name)` | The element at the top of the tree, by GUID (`get_element_by_guid`), or by Egeria's unique-name read for a glossary, whose table lists no GUID |
| `get_catalog_members(guid)` | What is directly inside: pages `get_collection_members(guid, graph_query_depth=0)`, which works for all five kinds. Items that open (`Collection`s and `BusinessCapability`s) come first |
| `get_catalog_sample(item)` | The first 10 rows of a digital product's data: its `TabularDataSet` or `TabularDataSetCollection` member, read with `get_tabular_data_set`. Columns with nothing in them are left out, GUID columns come last and long values are cut short (`sample_table`). Returns `{"message": ...}` when the product publishes none, there is no data yet, or Egeria can't read it |

- **Tree.** Each folder is read the first time it is opened. Digital products aren't opened: what is inside them is how they are built. A `DigitalProductFamily` is, although Egeria makes it a kind of product. A folder that couldn't be read is tried again the next time it is opened. Egeria doesn't confirm the end of a collection's members, so an open folder's label says "(at least N)", and an empty one says none were found in what Egeria returned; "Nothing inside" is only for a confirmed end.
- **Details.** The highlighted item's properties came with the tree, so moving through it reads nothing more. A product's sample data is read once it has been highlighted for `SAMPLE_DELAY`. `get_catalog_sample` pages through the product's members until it finds a data set (`lookup`).
- **Subscribing.** `ctrl+u` opens `CreateSubscriptionRequestScreen` on top, so the tree is still there afterwards.

### Sampling

Only digital products have real sample data. For other rows the sample view shows the element's attributes as Key/Value pairs. `GenericDataViewScreen` can parse several formats: tabular data set reports, `{"data": [...]}`, `dataRecords`/`columnDescriptions`, dicts, lists and strings.

### Subscriptions

- **Form result.** `CreateSubscriptionRequestScreen` returns `{externalSourceGUID, guid, GUID, displayName, description, identifier, Status}`. An invalid status becomes `DRAFT`.
- **Creating the subscription.** All three subscribe paths (shop table, overview, sample view) open `CreateSubscriptionRequestScreen`. Its result goes to `create_subscription_callback`, which calls `_create_subscription()`. That:
  1. calls `ProductManager.create_digital_subscription(body)` with `DigitalSubscriptionProperties`; `contentStatus` is the status from the form, and the qualified name includes the user and a timestamp, so names can repeat;
  2. calls `link_agreement_item(subscription, item)` to link the subscription to the chosen item;
  3. calls `link_subscriber(profile, subscription)` to link the user's profile as subscriber.
  If a link fails, the subscription is kept and the user gets a warning naming what couldn't be linked.
- **Viewing subscriptions.** `ViewSubscriptionsScreen` pages `Egeria.find_collections(search_string="*", metadata_element_type_name="DigitalSubscription", JSON)` with `read_all`. It lists those the user created: name, status, description and GUID.

### Glossary term search

`SearchForTermScreen` runs `exec_report_spec("Glossary-Terms", output_format="MD")` with `starts_with=True` and renders the Markdown, so the terms that start with the search are shown in full. A second search with `starts_with=False` (DICT) adds a table of the other terms that mention it; in full they would crowd out the terms named after a common word, because the report stops at 100. If nothing starts with the search, the terms that mention it are shown in full instead. `ctrl+g` on `ShopForDataScreen` returns `[201]`, which opens it. Going back from it (`Escape`, result `201`) re-runs `handle_shop_for_data_option()`, so the catalog tables are reloaded rather than shown empty.

---

## Technology Types

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant App as TechTypesMixin
    participant TTS as TechnologyTypesScreen
    participant TTOS as TechnologyTypeOptionsScreen
    participant Form as Templates / Processes screen
    participant AC as AutomatedCuration
    participant Status as StatusScreen

    User->>App: Other Functions → Technology Types
    App->>AC: _async_get_tech_type_hierarchy(filter_string="*")
    App->>TTS: push(tree of displayName / subTypes)
    User->>TTS: select a type
    TTS-->>App: label
    App->>AC: get_tech_type_detail(filter_string=label, JSON)
    App->>TTOS: push(templates, processes)
    User->>TTOS: Select Template / Select Process
    TTOS-->>App: ["template" | "process", name]
    App->>Form: push(placeholders / request parameters)
    User->>Form: fill values, Submit
    Form-->>App: ["input", {field: value}, spec]
    alt template
        App->>AC: create_elem_from_template(TemplateRequestBody)
        App->>Status: push(result message)
    else process
        App->>AC: initiate_gov_action_process(process qualifiedName, request_parameters)
        App->>Status: push(process GUID)
    end
```

- **Template validity dates.** Template requests use the fixed dates `effectiveFrom: 2026-01-01` and `effectiveTo: 2030-12-31`.
- **After the status screen** closes, `status_callback` returns to the main screen.
- **Process parameters.** `TechnologyTypeProcessesScreen` records each input's real parameter name (`parameter_names`), so names containing spaces or underscores are sent unchanged. Only non-empty values are sent. A process with no `qualifiedName` can't be started; the user is told why.
- **No technology types.** If the hierarchy comes back empty, the user gets a notice and stays on the main screen.
- **Fetch failure.** If the hierarchy can't be fetched, the app exits with `416`.

---

## Bookmarks

pyegeria has no favourites API, so `BookmarksMixin` (`bookmarks_handler.py`) keeps a user's bookmarks as the members of a personal collection. Its qualified name is `Bookmarks::<user>` and its display name is "My Bookmarks".

| Function | What it does |
| :--- | :--- |
| `list_my_bookmarks()` | Finds the collection with Egeria's unique-name read (`by_unique_name`), then pages `get_collection_members(guid, JSON, graph_query_depth=0)` → `(name, type, GUID)` rows as `PagedRows`; `[]` if the collection doesn't exist yet, `None` if Egeria can't be reached |
| `show_my_bookmarks()` | Pushes `MyBookMarksScreen(rows)` |
| `add_my_bookmark(guid)` | Creates the collection on first use (`create_collection`), only when the unique-name read says not-found. Checks with `lookup` that the element isn't already a member: found is a "already bookmarked" warning, unknown is refused, and only absent goes on to `add_to_collection(collection, guid)` |
| `delete_my_bookmark(guid)` | `remove_from_collection(collection, guid)`; if the collection's unique-name read is neither found nor not-found, nothing is removed and the user is told why |
| `bookmark_table_row(table, row_key)` | Gets the row's GUID through `_resolve_row`: it reads the row's GUID column (labelled `GUID` or ending ` GUID`) with `profile_utils.row_identity()`, and if there's no GUID, resolves the row's `Qualified Name` with Egeria's exact unique-name read, `get_element_guid_by_unique_name`. A failed read is reported as a failed read, not as a row with no identity. Then it calls `add_my_bookmark`. Used by `ctrl+k` on `MainScreen` and on `ShopForDataScreen`. |

`MyBookMarksScreen` lists the rows:
- `ctrl+n` adds a bookmark by GUID;
- `ctrl+d` removes the highlighted bookmark;
- `q` closes the screen.

After each change it re-reads the list through the app. The lookup is Egeria's exact unique-name read, so another user's "My Bookmarks" collection is never used. `profile_utils.element_summary()` flattens raw JSON elements for both bookmarks and My Collections, including member results wrapped in `relatedElement`.

---

## My Network

A user's network is the set of people linked to their profile by a `Peer` relationship. `NetworkMixin` (`network_handler.py`) makes the Egeria calls; `MyNetworkScreen` only drives it through `self.app`. Each call builds a fresh `Egeria` client with a bearer token (`_network_client()`) and closes its session afterwards.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant App as NetworkMixin
    participant MNS as MyNetworkScreen
    participant Confirm as ConfirmRemovePeerScreen
    participant EG as Egeria

    User->>App: Other Functions → My Network
    App->>EG: get_related_elements(user_GUID, "Peer"), paged
    App->>MNS: push(peer rows)
    opt view details (ctrl+o)
        MNS->>App: get_peer_details(peer GUID)
        App->>EG: get_actor_profile_by_guid(JSON)
        App->>App: _generate_my_profile_output(DICT, "My-User")
        App-->>MNS: (contact methods, communities)
    end
    opt add (search, select, Add to Network)
        MNS->>App: search_people(name)
        App->>EG: find_actor_profiles(DICT, "User-Identities"), paged 25 at a time
        App-->>MNS: (name, GUID, qualified name) rows
        MNS->>App: link_peer(GUID, nickname, description)
        App->>EG: get_related_elements(user_GUID, "Peer"): is GUID already a peer?
        App->>EG: link_peer_person(user_GUID, GUID, PeerProperties) only if not
        MNS->>App: list_my_peers()
    end
    opt remove (ctrl+d)
        MNS->>Confirm: push(peer name)
        Confirm-->>MNS: True / False
        MNS->>App: unlink_peer(GUID)
        App->>EG: unlink_peer_person(user_GUID, GUID)
        MNS->>App: list_my_peers()
    end
```

| Function | What it does |
| :--- | :--- |
| `show_my_network()` | Refuses (with a notice) if `user_GUID` isn't set yet, i.e. the profile hasn't loaded; otherwise pushes `MyNetworkScreen(list_my_peers())` |
| `list_my_peers()` | `get_related_elements(user_GUID, "Peer")`, paged with `read_all` (confirmable on Egeria 6.3.0 or later), keeping only elements whose properties are `PersonProperties`. Returns `(qualified name, display name, full name, pronouns, GUID, description)` rows; the GUID comes from the peer's `elementHeader` and the description from `relationshipProperties`. `[]` when Egeria finds none, `None` if Egeria can't be reached |
| `search_people(search_string)` | `find_actor_profiles(..., starts_with=False, ignore_case=True, report_spec="User-Identities", query_depth=0)`, paged `PEOPLE_PAGE` (25) at a time with `read_all` → `(display name, GUID, qualified name)` rows, excluding the current user. The screen also drops anyone already in the network |
| `link_peer(guid, nickname, description)` | First checks with `lookup` over the user's `Peer` links that the person isn't already a peer, because the search only hides peers as far as the network list was read. Found is a warning and unknown is refused; only absent goes on to `link_peer_person(user_GUID, guid, NewRelationshipRequestBody)` with `PeerProperties` (`peer_relationship_name` = nickname, `description`) |
| `unlink_peer(guid)` | `unlink_peer_person(user_GUID, guid, DeleteRelationshipRequestBody)`, using the same GUID order as `link_peer_person` |
| `get_peer_details(guid)` | `get_actor_profile_by_guid(guid, JSON)`, then `_generate_my_profile_output(..., report_spec="My-User")`. Returns the `Contact Methods` and `Communities` lists, or `None` with a notice if there are no details |

- **Removing only unlinks.** The peer's profile is never changed. If the details panel is showing the person just removed, it is hidden.
- **Refresh.** After a successful add or remove the screen re-reads the network with `list_my_peers()`.
- **Errors.** Every Egeria failure is reported with `notify(...)` and the screen stays open; none of them exit the app.
- **Return code.** `MyNetworkScreen` dismisses with `200` on `q`; `my_network_callback` just logs it.

---

## Work with Communities

A user belongs to a community when an actor is linked to it by an `AssignmentScope` relationship, whose `assignmentType` says how they take part. The actor is either the user's own profile or a role they are appointed to. A community's blog is a `NoteLog` attached to it holding `BlogEntry` notes, and comments are attached to the community directly. Its resources are the elements it lists with `ResourceList` relationships and the elements `ScopedBy` it. `CommunitiesMixin` (`community_handler.py`) makes the Egeria calls; `CommunitiesScreen`, `CommunityScreen` and `ElementFeedbackScreen` only drive it through `self.app`. Each call builds a fresh `Egeria` client with a bearer token (`_community_client()`) and closes its session afterwards.

There are three ways in:
- **Work with Communities** on the Other Functions menu: `show_communities()`.
- **Find Community** on the same menu: `show_communities(find=True)`, which opens the same screen with focus on the search input (`CommunitiesScreen(..., focus_search=True)`).
- **`Enter` on a User Associations row** on the main screen: `_on_associations_row_selected` → `open_community_row(table, row_key)`, which reads the row's name and GUID columns and pushes `CommunityScreen` directly, with `community_callback`.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant App as CommunitiesMixin
    participant CS as CommunitiesScreen
    participant Create as CreateCommunityScreen
    participant Confirm as ConfirmLeaveCommunityScreen
    participant EG as Egeria

    User->>App: Other Functions → Work with Communities / Find Community
    App->>EG: get_my_profile(JSON)
    App->>CS: push(my community rows, focus_search)
    CS->>App: search_communities("*")
    App->>EG: find_communities(JSON, graph_query_depth=0), paged
    opt open a community (Enter / ctrl+o) — see the next diagram
        CS->>CS: push CommunityScreen(GUID, name)
        Note over CS: on return, re-read both lists if the user joined from inside it
    end
    opt join (ctrl+n)
        CS->>App: join_community(GUID, assignment type)
        App->>EG: link_assignment_scope(GUID, user_GUID, AssignmentScopeProperties)
        CS->>App: list_my_communities() and search again
    end
    opt create (ctrl+t)
        CS->>Create: push
        Create-->>CS: {name, description, mission, assignment type} / None
        CS->>App: create_community(name, description, mission, assignment type)
        App->>EG: unique-name read of the qualified name
        App->>EG: create_community(NewElementRequestBody, CommunityProperties) only on not-found
        App->>EG: link_assignment_scope(new GUID, user_GUID, AssignmentScopeProperties) unless "Don't join"
        CS->>App: list_my_communities() and search again, then highlight the new community
    end
    opt leave (ctrl+d)
        CS->>Confirm: push(community name)
        Confirm-->>CS: True / False
        CS->>App: leave_community(GUID)
        App->>EG: detach_assignment_scope(GUID, user_GUID)
        CS->>App: list_my_communities() and search again
    end
```

| Function | What it does |
| :--- | :--- |
| `show_communities(find=False)` | Refuses (with a notice) if `user_GUID` isn't set yet; otherwise pushes `CommunitiesScreen(list_my_communities(), focus_search=find)` |
| `open_community_row(table, row_key)` | Opens the community in a main-screen User Associations row `(type, name, description, GUID)`; warns and does nothing if the row has no GUID |
| `list_my_communities()` | `get_my_profile(JSON)`, then reads the profile's own `assignmentScope` links and each `performsRoles` appointment's `nestedElements`, keeping only `Community` elements. Returns one `(name, assignment types, linked through, description, GUID)` row per community; "linked through" is `Your profile` and/or `Role: <name>`. `None` if Egeria can't be reached |
| `search_communities(search_string)` | Pages `find_communities(..., starts_with=False, ignore_case=True, graph_query_depth=0)` with `read_all` → `(name, description, qualified name, GUID)` rows as `PagedRows`. The screen drops communities the user already belongs to, and shows "at least N" in the heading, or says "none found in what Egeria returned", when the end wasn't confirmed |
| `join_community(guid, assignment_type)` | `link_assignment_scope(guid, user_GUID, NewRelationshipRequestBody)` with `AssignmentScopeProperties`. Both screens offer only `Contributor` and `Observer` (`JOIN_ASSIGNMENT_TYPES`) |
| `create_community(name, description, mission, assignment_type)` | Builds the qualified name with `__create_qualified_name__("Community", name)` and asks Egeria's unique-name read (`by_unique_name`) whether it exists, because Egeria answers a duplicate qualified name only with a server error. Found is a "find it below to join it" warning; an unclear answer is refused with the "Couldn't confirm ..." words. Both return `None` and create nothing. On not-found it calls `create_community(NewElementRequestBody)` with `CommunityProperties` (`mission` only when given), then, unless `assignment_type` is empty, links the user's profile exactly as `join_community` does. Returns the new GUID; a failed link is a warning and still returns the GUID, because the community exists. The form offers `Leader` (the default), `Contributor`, `Observer` and "Don't join" (`NOT_JOINING`, an empty string) |
| `leave_community(guid)` | `detach_assignment_scope(guid, user_GUID, DeleteRelationshipRequestBody)`, using the same GUID order as `link_assignment_scope` (scope first, actor second) |

- **Leaving only unlinks the profile.** The screen refuses to leave a community reached only through a role, because the role may be shared and belongs to whoever manages it.
- **Refresh.** After a successful create, join or leave the screen re-reads the user's communities and repeats the last search. After a create it also moves the cursor to the new community, in whichever list it appears.
- **The main screen.** A successful join, leave, or create-and-join sets `communities_changed`. When the user returns to the main screen, `communities_callback` or `community_callback` sees the flag, clears it and calls `call_later(action_refresh)`, so User Associations is current. Nothing is refreshed if no membership changed.
- **Two ways to create a community.** The User Associations edit screen's `AddCommunityScreen` also creates communities, but doesn't check for a duplicate name or link the user. Work with Communities' **Create Community** does both.
- **Errors.** Every Egeria failure is reported with `notify(...)` and the screen stays open; none of them exit the app.
- **Return code.** `CommunitiesScreen` dismisses with `200` on `q`.

### A community: members, blog, resources and comments

`CommunityScreen(guid, name)` shows at once and reads the members (`BackgroundLists.load_first`), blog, resources and comments (`load_list`) at the same time in the background. Join is off until the members are in. It reloads a list after a successful add. `ctrl+n` opens `AddCommunityCommentScreen` when the comments table has focus, otherwise `NewBlogPostScreen`; each form dismisses with a dict, or `None` on cancel. `Enter` on a blog post or resource, or `ctrl+o` (the resources table when it has focus, otherwise the highlighted post), opens [`ElementFeedbackScreen`](#feedback-on-a-blog-post-or-resource) for it.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant CoS as CommunityScreen
    participant App as CommunitiesMixin
    participant EG as Egeria

    CoS->>App: get_community_members(GUID)
    App->>EG: get_community_by_guid(JSON, graph_query_depth=1)
    App->>EG: get_actor_role_by_guid(role, include_only_relationships=[PersonRoleAppointment]) for each role
    CoS->>App: get_community_blog_posts(GUID)
    App->>EG: get_attached_note_logs(GUID), paged
    App->>EG: get_notes_for_note_log(log, "BlogEntry") for each log, paged
    CoS->>App: get_community_resources(GUID)
    App->>EG: get_community_by_guid(JSON, graph_query_depth=1, include_only_relationships=[ResourceList, ScopedBy])
    CoS->>App: get_community_comments(GUID)
    App->>EG: get_attached_comments(GUID), paged
    opt join (ctrl+w), shown only when the user isn't a member
        CoS->>App: join_community(GUID, assignment type)
        CoS->>App: get_community_members(GUID)
    end
    opt new blog post (NewBlogPostScreen)
        CoS->>App: add_community_blog_post(GUID, name, title, text)
        App->>EG: unique-name read of NoteLog::<GUID>::CommunityBlog
        App->>EG: create_note_log(GUID, NewAttachmentRequestBody) only on not-found
        App->>EG: create_note(log, BlogEntryProperties)
    end
    opt add comment (AddCommunityCommentScreen)
        CoS->>App: add_community_comment(GUID, text, type)
        App->>EG: add_comment_to_element(GUID, text, type)
    end
```

| Function | What it does |
| :--- | :--- |
| `get_community_members(guid)` | People only. Reads `assignedActors` from `get_community_by_guid(guid, JSON, graph_query_depth=1)`. A `Person` actor is a direct member. For an actor whose type is or inherits `ActorRole` (checked through `superTypeNames`), it calls `get_actor_role_by_guid(..., graph_query_depth=1, include_only_relationships=["PersonRoleAppointment"])` and takes the `Person` elements in `rolePerformers`. Other actors, such as teams, are skipped. Returns one `(name, assignment types, member through, qualified name, GUID)` row per person, sorted by name; "member through" is `Direct` and/or `Role: <name>`. A role that can't be read is skipped and reported with one warning; `None` if the community itself can't be read |
| `get_community_blog_posts(guid)` | Pages the `BlogEntry` notes from every note log attached to the community, so posts written by other tools are included and the notifications some sample communities' logs hold are not. Returns the `LATEST_POSTS` (20) newest as `(title, author, posted, text, GUID)` rows; author and time come from the element header's `versions`. When any read stopped before Egeria returned nothing more, it warns that newer posts may be missing; when Egeria only didn't confirm the end, the heading says "at least N" (`heading_count`). An empty blog says "none found in what Egeria returned" rather than "No posts yet" |
| `add_community_blog_post(guid, name, title, text)` | Finds the blog note log, qualified name `NoteLog::<guid>::CommunityBlog`, with Egeria's unique-name read. It creates the log (attached, display name "_name_ Blog") only when that read says not-found, then `create_note(log, BlogEntryProperties)`. On any other answer nothing is created or posted (`LookupUnconfirmed`, a warning), because a second blog would split the posts |
| `get_community_resources(guid)` | `get_community_by_guid(guid, JSON, graph_query_depth=1, include_only_relationships=["ResourceList", "ScopedBy"])`. Takes `resourceList` (linked as `Resource`, or `Resource: <resourceUse or label>`) and `relevantToScopes` (linked as `In scope`); `resourceListUsers`, the other end of a `ResourceList` where the community is itself someone's resource, is left out. Returns one `(name, type, linked as, description, GUID)` row per element, sorted by name; `None` if the read fails |
| `get_community_comments(guid)` | Pages `get_attached_comments(guid, graph_query_depth=0)` → `(comment, type, author, posted, GUID)` rows, newest first, as `PagedRows` (via the shared `_comment_rows`); warns, or shows "at least N" in the heading, in the same way as the blog |
| `add_community_comment(guid, text, type)` | `add_element_comment(guid, text, type)`; the form offers pyegeria's `COMMENT_TYPES` |

- **Joining from here.** `_load_members` sets `is_member` when the app's `user_GUID` is among the members (directly or through a role) and shows the join controls (`community_join_controls`: `Contributor`/`Observer` and **Join Community**, `ctrl+w`) only when it is `False`. If the members can't be read, `is_member` stays `None` and joining isn't offered. After a successful join the screen sets `joined`, so `CommunitiesScreen` re-reads both lists when it comes back.
- **Return codes.** `CommunityScreen` dismisses with `200` on `Escape` (back to the communities list, or the main screen if opened from there) and `210` on `q`; on `210` `CommunitiesScreen` dismisses itself too, so `q` reaches the main screen.
- **Why the role lookups are filtered.** Without `include_only_relationships`, one role can return hundreds of unrelated links. One sample role had 284 `assignmentScope` entries. With the filter, the Sustainability Community's 40 roles resolve in under a second. Asking `get_community_by_guid` for `graph_query_depth=2` instead, to get the appointments in one call, timed out after 30 seconds on the sample data. The resources read is filtered to its two relationship types for the same reason.
- **Names.** People, roles, resources and communities are named by `displayName`, then `fullName`, then `identifier`, then `qualifiedName`. Some sample community roles have only an `identifier`, such as "Community Leader of Data Science special interest group".
- **Membership isn't checked.** Anyone can read and add to a community's blog, comments and feedback; Egeria's quickstart deployment enforces no access rules here either.
- **Sample data.** Several of the sample special interest groups (Observability, for example) have only `PersonRole` actors with nobody appointed, so their members list is empty even though they have many roles.

### Feedback on a blog post or resource

`ElementFeedbackScreen(guid, name, kind)` shows the feedback on one element: a summary (how many people like it and whether the user does, the average star rating, the comment count), a ratings table `(stars, review, rated by, rated)` and a comments table `(comment, type, author, posted, GUID)`. `kind` ("Blog post" or "Resource") is only for the heading. It reloads after every successful action.

| Function | What it does |
| :--- | :--- |
| `get_element_feedback(guid)` | Pages `get_attached_comments`, `get_attached_likes` and `get_attached_ratings` (all `graph_query_depth=0`, through `_read_attached`). Returns `comments`, `likes` (count), `i_like` (a like whose `createdBy` is the user), `ratings` (newest first), `average` (mean stars, leaving out `NOT_RECOMMENDED`; `None` if none), `my_rating` (the user's own `(StarRating, review)`), and `complete`/`note`. `complete` is `True` only when all three reads reached a confirmed end; otherwise the screen shows each count as "at least N" and the note underneath. `None` if any read fails |
| `like_element(guid)` | `add_like_to_element(guid, body=...)` with an explicit `NewAttachmentRequestBody`/`LikeProperties` (`emoji` = `LIKE_EMOJI`), because pyegeria's `add_like_to_element`, given an emoji, sent a placeholder emoji and a fixed `ZoneMembership` instead (reported upstream) |
| `unlike_element(guid)` | `remove_like_from_element(guid)` |
| `rate_element(guid, star_rating, review)` | `add_rating_to_element(guid, True, NewAttachmentRequestBody)` with `RatingProperties` (`starRating`, and `review` only when given). Egeria keeps one rating per user, so this replaces any earlier one |
| `add_element_comment(guid, text, type)` | `add_comment_to_element(guid, text, type)`, for any element |

- **Keys.** `ctrl+l` like/unlike (the button reads **Unlike** when `i_like`), `ctrl+r` rate (`RateElementScreen`, which starts from `my_rating` and dismisses with `{star_rating, review}` or `None`; the button reads **Change Rating** once the user has rated), `ctrl+n` comment (`AddCommunityCommentScreen`).
- **One like and one rating per user.** Confirmed against a live server: liking twice leaves one like, and rating again updates the user's rating in place (its create time is kept).
- **Stars.** `STAR_VALUES` maps Egeria's `StarRating` names (`FIVE_STARS` … `ONE_STAR`, `NOT_RECOMMENDED`) to 5…0; `star_label` shows them as `★★★★☆`, or "No recommendation".
- **Return codes.** `200` on `Escape` (back to the community) and `210` on `q`, which `CommunityScreen` passes on as `210` so `q` reaches the main screen.

---

## Work with Projects

A user belongs to a project when an actor is linked to it by an `AssignmentScope` relationship, whose `assignmentType` says how they take part. The actor is either the user's own profile or a role they are appointed to. A project's blog is a `NoteLog` attached to it holding `BlogEntry` notes, and comments are attached to the project directly. Its resources are the elements it lists with `ResourceList` relationships and the elements `ScopedBy` it. Its links to other projects (`ProjectHierarchy` and `ProjectDependency`) are not resources: they have their own screen (see [Linked projects](#linked-projects)). `ProjectsMixin` (`project_handler.py`) makes the Egeria calls; `ProjectsScreen` and `ProjectScreen` drive it through `self.app`. Each call builds a fresh `Egeria` client with a bearer token (`_project_client()`) and closes its session afterwards.

There are three ways in:
- **Work with Projects** on the Other Functions menu: `show_projects()`.
- **Find Project** on the same menu: `show_projects(find=True)`, which opens the same screen with focus on the search input (`ProjectsScreen(..., focus_search=True)`).
- **`Enter` on a Projects row** on the main screen: `_on_projects_row_selected` → `open_project_row(table, row_key)`, which reads the row's name and GUID columns and pushes `ProjectScreen` directly, with `project_callback`.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant App as ProjectsMixin
    participant PS as ProjectsScreen
    participant Create as CreateProjectScreen
    participant Confirm as ConfirmLeaveProjectScreen
    participant EG as Egeria

    User->>App: Other Functions → Work with Projects / Find Project
    App->>EG: get_my_profile(JSON)
    App->>PS: push(my project rows, focus_search)
    PS->>App: search_projects("*")
    App->>EG: find_projects(JSON, graph_query_depth=0), paged
    opt open a project (Enter / ctrl+o) — see the next diagram
        PS->>PS: push ProjectScreen(GUID, name)
        Note over PS: on return, re-read both lists if the user joined from inside it
    end
    opt join (ctrl+n)
        PS->>App: join_project(GUID, assignment type)
        App->>EG: link_assignment_scope(GUID, user_GUID, AssignmentScopeProperties)
        PS->>App: list_my_projects() and search again
    end
    opt create (ctrl+t)
        PS->>Create: push
        Create-->>PS: {name, description, mission, project_type, assignment type} / None
        PS->>App: create_project(name, description, mission, project_type, assignment type)
        App->>EG: unique-name read of the qualified name
        App->>EG: create_project(NewElementRequestBody, ProjectProperties) only on not-found
        App->>EG: link_assignment_scope(new GUID, user_GUID, AssignmentScopeProperties) unless "Don't join"
        PS->>App: list_my_projects() and search again, then highlight the new project
    end
    opt leave (ctrl+d)
        PS->>Confirm: push(project name)
        Confirm-->>PS: True / False
        PS->>App: leave_project(GUID)
        App->>EG: detach_assignment_scope(GUID, user_GUID)
        PS->>App: list_my_projects() and search again
    end
```

| Function | What it does |
| :--- | :--- |
| `show_projects(find=False)` | Refuses (with a notice) if `user_GUID` isn't set yet; otherwise pushes `ProjectsScreen(list_my_projects(), focus_search=find)` |
| `open_project_row(table, row_key)` | Opens the project in a main-screen Projects row `(type, name, description, GUID)`; warns and does nothing if the row has no GUID |
| `list_my_projects()` | `get_my_profile(JSON)`, then reads the profile's own `assignmentScope` links and each `performsRoles` appointment's `nestedElements`, keeping only `Project` and subtype elements. Returns one `(name, assignment types, linked through, description, GUID)` row per project; "linked through" is `Your profile` and/or `Role: <name>`. `None` if Egeria can't be reached |
| `search_projects(search_string)` | Pages `find_projects(..., starts_with=False, ignore_case=True, graph_query_depth=0)` with `read_all` → `(name, description, qualified name, GUID)` rows as `PagedRows`. The screen drops projects the user already belongs to, and shows "at least N" in the heading, or says "none found in what Egeria returned", when the end wasn't confirmed |
| `join_project(guid, assignment_type)` | `link_assignment_scope(guid, user_GUID, NewRelationshipRequestBody)` with `AssignmentScopeProperties`. Offers `Contributor`, `Observer` and `ProjectManagement` (`JOIN_ASSIGNMENT_TYPES`): a user can't make themselves a leader of someone else's project |
| `create_project(name, description, mission, project_type, assignment_type)` | Builds the qualified name with `__create_qualified_name__(project_type, name)` and asks Egeria's unique-name read (`by_unique_name`) whether it exists. Found is a "find it below to join it" warning; an unclear answer is refused with the "Couldn't confirm ..." words. Both return `None` and create nothing. On not-found it calls `create_project(NewElementRequestBody)` with `ProjectProperties` (`mission` only when given), then, unless `assignment_type` is empty, links the user's profile. Returns the new GUID. The form offers the `Project`, `Campaign`, `Task`, `PersonalProject`, `StudyProject`, `Experiment` and `Investigation` types, and `Leader` (the default), `ProjectManager`, `Contributor`, `Observer`, `ProjectManagement` and "Don't join" (`CREATOR_ASSIGNMENT_TYPES`) |
| `leave_project(guid)` | `detach_assignment_scope(guid, user_GUID, DeleteRelationshipRequestBody)`, using the same GUID order as `link_assignment_scope` (scope first, actor second) |

- **Leaving only unlinks the profile.** The screen refuses to leave a project reached only through a role, because the role may be shared and belongs to whoever manages it.
- **Refresh.** After a successful create, join or leave the screen re-reads the user's projects and repeats the last search. After a create it also moves the cursor to the new project, in whichever list it appears.
- **The main screen.** A successful join, leave, or create-and-join sets `projects_changed`. When the user returns to the main screen, `projects_callback` or `project_callback` sees the flag, clears it and calls `call_later(action_refresh)`, so Projects is current. Nothing is refreshed if no membership changed.
- **Return code.** `ProjectsScreen` dismisses with `200` on `q`.

### A project: details, team members, blog, resources and comments

`ProjectScreen(guid, name)` shows at once and reads everything at the same time in the background. The project's details (`get_project_details`) and members decide what the user may do (`BackgroundLists.load_first`), so until they are in, the leaders' buttons and Join are off and an action that needs them says the project is still being read. The blog, resources and comments use `BackgroundLists.load_list`. `TeamScreen` does the same with the team, and reads its blog and comments once the team is in. After a change, the details and members are read again before the screen goes on. It reloads a list after a successful add; loading a list again, or closing the screen, drops a read still under way. While the blog is being read, or if it couldn't be, the delete prompt says its posts aren't counted. `ctrl+n` opens `AddProjectCommentScreen` when the comments table has focus, otherwise `NewProjectBlogPostScreen`; each form dismisses with a dict, or `None` on cancel. `Enter` on a blog post or resource, or `ctrl+o` (the resources table when it has focus, otherwise the highlighted post), opens [`ElementFeedbackScreen`](#feedback-on-a-blog-post-or-resource) for it.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant PrS as ProjectScreen
    participant App as ProjectsMixin
    participant EG as Egeria

    PrS->>App: get_project_members(GUID)
    App->>EG: get_project_by_guid(JSON, graph_query_depth=1)
    App->>EG: get_actor_role_by_guid(role, include_only_relationships=[PersonRoleAppointment]) for each role
    PrS->>App: get_project_blog_posts(GUID)
    App->>EG: get_attached_note_logs(GUID), paged
    App->>EG: get_notes_for_note_log(log, "BlogEntry") for each log, paged
    PrS->>App: get_project_resources(GUID)
    App->>EG: get_project_by_guid(JSON, graph_query_depth=1, include_only_relationships=[ResourceList, ScopedBy])
    PrS->>App: get_project_comments(GUID)
    App->>EG: get_attached_comments(GUID), paged
    opt join (ctrl+w), shown only when the user isn't a member
        PrS->>App: join_project(GUID, assignment type)
        PrS->>App: get_project_members(GUID)
    end
    opt new blog post (NewProjectBlogPostScreen)
        PrS->>App: add_project_blog_post(GUID, name, title, text)
        App->>EG: unique-name read of NoteLog::<GUID>::ProjectBlog
        App->>EG: create_note_log(GUID, NewAttachmentRequestBody) only on not-found
        App->>EG: create_note(log, BlogEntryProperties)
    end
    opt add comment (AddProjectCommentScreen)
        PrS->>App: add_project_comment(GUID, text, type)
        App->>EG: add_comment_to_element(GUID, text, type)
    end
```

| Function | What it does |
| :--- | :--- |
| `get_project_members(guid)` | People only. Reads `assignedActors`, `projectTeam`, and `resourceListUsers` from `get_project_by_guid(guid, JSON, graph_query_depth=1)`. A `Person` actor is a direct member. For an actor whose type is or inherits `ActorRole`, it calls `get_actor_role_by_guid(..., graph_query_depth=1, include_only_relationships=["PersonRoleAppointment"])` and takes the `Person` elements in `rolePerformers`. Other actors are skipped. Returns one `(name, assignment types, member through, qualified name, GUID)` row per person, sorted by name; "member through" is `Direct` and/or `Role: <name>`. A role that can't be read is skipped and reported with one warning; `None` if the project itself can't be read |
| `get_project_blog_posts(guid)` | Pages the `BlogEntry` notes from every note log attached to the project, so posts written by other tools are included. Returns the `LATEST_POSTS` (20) newest as `(title, author, posted, text, GUID)` rows; author and time come from the element header's `versions`. When any read stopped before Egeria returned nothing more, it warns that newer posts may be missing; when Egeria only didn't confirm the end, the heading says "at least N" (`heading_count`) |
| `add_project_blog_post(guid, name, title, text)` | Finds the blog note log, qualified name `NoteLog::<guid>::ProjectBlog`, with Egeria's unique-name read. It creates the log (attached, display name "_name_ Blog") only when that read says not-found, then `create_note(log, BlogEntryProperties)`. On any other answer nothing is created or posted (`LookupUnconfirmed`, a warning) |
| `get_project_resources(guid)` | `get_project_by_guid(guid, JSON, graph_query_depth=1, include_only_relationships=["ResourceList", "ScopedBy"])` (`RESOURCE_RELATIONSHIPS`). Takes `resourceList` (linked as `Resource`, or `Resource: <use>`) and `relevantToScopes` (`In scope`); an element linked both ways is one row. Returns one `(name, type, linked as, description, GUID)` row per element, sorted by name; `None` if the read fails |
| `get_project_comments(guid)` | Pages `get_attached_comments(guid, graph_query_depth=0)` → `(comment, type, author, posted, GUID)` rows, newest first, as `PagedRows` (via the shared `_comment_rows`); warns, or shows "at least N" in the heading, in the same way as the blog |
| `add_project_comment(guid, text, type)` | `add_element_comment(guid, text, type)`; the form offers pyegeria's `COMMENT_TYPES` |

- **Joining from here.** `_load_members` sets `is_member` when the app's `user_GUID` is among the members (directly or through a role) and shows the join controls (`project_join_controls`: `Leader`/`Contributor`/`Observer` and **Join Project**, `ctrl+w`) only when it is `False`.
- **Return codes.** `ProjectScreen` dismisses with `200` on `Escape` (back to the projects list, the main screen, or the project it was opened from) and `210` on `q`; on `210` every screen beneath it passes `210` on too, so `q` reaches the main screen.
- **`ctrl+n`** adds to whichever list was last active: a comment, a member (leaders only), or otherwise a blog post.

### Leaders: editing, progress, the team and deleting

Only a project's leaders may change it: `can_edit_project(members, user_GUID)` is `True` when one of the user's own member rows has an assignment type in `EDITOR_ASSIGNMENT_TYPES` (`Leader`, `ProjectManager`). `ProjectScreen` works it out after loading the members and sets `can_edit`. `_show_edit_access` then enables **Edit Project**, **Record Progress** and **Delete Project** and shows the team buttons for a leader, and tells anyone else why they're disabled. Each action also checks `_may_manage` first, so a key binding can't get round a disabled button.

| Key / button | Screen | Function |
| :--- | :--- | :--- |
| `ctrl+t` Edit Project | `EditProjectScreen` | `update_project_details(guid, current, changes)` |
| `ctrl+e` Record Progress | `ProjectProgressScreen` | `record_project_progress(guid, name, current, changes, note)` |
| `ctrl+n` on the members list | `AddProjectMemberScreen` | `search_people_for_project(text)`, then `add_project_member(guid, person, name, type)` |
| `Enter` on a member | `ChangeAssignmentScreen` | `change_member_assignment(guid, person, name, type)` |
| `ctrl+d` Remove Member | `ConfirmRemoveMemberScreen` | `remove_project_member(guid, person, name)` |
| `ctrl+a` Project Roles | `ProjectRolesScreen` | see [Project roles](#project-roles) |
| Delete Project | `ConfirmDeleteProjectScreen` (type the project's name) | `delete_project(guid, name)` |

| Function | What it does |
| :--- | :--- |
| `get_project_details(guid)` | `get_project_by_guid(guid, JSON, graph_query_depth=0)` → `{"kind", "properties", ...PROJECT_DETAIL_KEYS}`; `kind` is the `ProjectKind` classification name, or `Project`. Every property Egeria returned is kept, so an edit that clears a field can resend the rest |
| `get_project_valid_values()` | Egeria's valid metadata values for `projectStatus`, `projectPhase` and `projectHealth` (`get_valid_metadata_values`), read once per session; `DEFAULT_VALID_VALUES` when Egeria has none or can't be read |
| `update_project_details(guid, current, changes)` | `update_project`. With nothing cleared, only the changed properties are sent, as a merge update. Clearing a property needs a full replace, because a merge leaves alone what it doesn't mention: every property Egeria returned is resent, minus the cleared ones. A changed kind clears the old `ProjectKind` classification and sets the new one (`set_project_as_<kind>` / `clear_project_as_<kind>`) |
| `record_project_progress(guid, name, current, changes, note)` | Updates status, phase, health and the actual dates, then posts a progress entry to the project's blog, titled `Progress <date>: <status>, <phase>, <health>` and holding the note and the list of changes. Nothing is posted if the update fails |
| `search_people_for_project(text)` | Pages `find_actor_profiles`, keeping only `Person` profiles → `(name, qualified name, GUID)` rows |
| `add_project_member` / `change_member_assignment` | `link_assignment_scope(guid, person, AssignmentScopeProperties)`; Egeria replaces the type on an existing link |
| `remove_project_member(guid, person, name)` | `detach_assignment_scope(guid, person)` |
| `delete_project(guid, name)` | Leaders only: reads the members again and checks `can_edit_project`, because Egeria lets any user delete a project. Then `delete_project`; Egeria deletes the anchored blog, posts and comments with it. `ProjectScreen` then closes |

A leader gives a member any of `MEMBER_ASSIGNMENT_TYPES` (`Leader`, `ProjectManager`, `Contributor`, `Observer`, `ProjectManagement`). A change that would leave the project with no leader is refused (`leaves_no_leader` for members, `role_change_leaves_no_leader` for roles), and removing yourself is confirmed with a warning that you won't be able to manage the project any more.

### Project roles

`ProjectRolesScreen(guid, name, can_edit, members)` lists the roles linked to the project and who holds each. Everyone can see them; only leaders can change them.

| Key | Action |
| :--- | :--- |
| `ctrl+n` | New role (`ProjectRoleFormScreen`), or, when the holders list was last active, appoint a person (`AddProjectMemberScreen`) |
| `ctrl+t` | Edit the highlighted role |
| `ctrl+d` | Delete the role (or, for a role anchored elsewhere, remove it from the project), or, when the holders list was last active, end the highlighted appointment |
| `Escape` / `q` | `200` back to the project / `210` to the main screen |

| Function | What it does |
| :--- | :--- |
| `get_project_roles(guid)` | `get_project_by_guid(guid, JSON, graph_query_depth=1)`, then `get_actor_role_by_guid` for each linked role → `{"guid", "name", "description", "type", "assignment_type", "project_role", "holders"}`. `project_role` is `True` for a role anchored to this project, which is the only kind managed here |
| `create_project_role(guid, name, description, type)` | `create_actor_role` (a `PersonRole` anchored to the project, qualified name `PersonRole::<project GUID>::<name>`), then `link_assignment_scope`. If the link fails the role is deleted again |
| `update_project_role(guid, role, ...)` | `update_actor_role` and, if the assignment type changed, `link_assignment_scope`; only what changed is sent |
| `delete_project_role(role)` / `unlink_project_role(guid, role)` | `delete_actor_role` (its appointments and link go with it) / `detach_assignment_scope` (the role itself is unchanged) |
| `appoint_to_role(role, person, name)` / `end_role_appointment(...)` | `link_person_role_to_profile` / `detach_person_role_from_profile` |

Each confirmation uses `ConfirmRoleActionScreen`. When a change affects the user's own membership, `projects_changed` is set, so the main screen's Projects list is refreshed on return. `ProjectScreen` reloads its members when the roles screen reports `changed`.

### Linked projects

`ctrl+l` (or **Linked Projects**) on `ProjectScreen` opens `ProjectLinksScreen(guid, name, can_edit)`: a tree with the project at its root and up to four branches, each optional through two switches.

| Direction | Branch | Egeria key | Relationship |
| :--- | :--- | :--- | :--- |
| `parents` | Part of | `managingProjects` | `ProjectHierarchy` (end 1 is the parent) |
| `children` | Sub-projects | `managedProjects` | `ProjectHierarchy` |
| `depends_on` | Depends on | `dependsOnProjects` | `ProjectDependency` (end 1 is the dependent project) |
| `needed_by` | Needed by | `dependentProjects` | `ProjectDependency` |

- **Reading.** `get_project_links(guid, directions)` calls `get_project_by_guid(guid, JSON, graph_query_depth=1, include_only_relationships=<the directions' types>)` and returns each linked project's name, kind, status and health with the link's own `label` and `description`. The tree reads one project's links in one direction the first time its node is expanded (`space`), so a chain is followed only as far as the user goes. A project already on the path from the root is shown with `↻` and not expanded again.
- **Refused access.** If Egeria refuses to let the user read a project (HTTP 403; `_not_permitted` ignores a 401, which is a sign-in failure), `get_project_links` returns `{"permitted": False, "reason": ...}` and the tree shows `🔒 Not permitted` with Egeria's message. Egeria silently leaves out linked projects the user may not read, and everything behind them, so the lock can only appear on a project read directly. The screen says so in a note.
- **Opening a project.** `Enter` on a linked project dismisses with `{"guid", "name"}`. `ProjectScreen._open_linked_project` pushes that project's own `ProjectScreen` on top (with the id `project_screen_<depth>`, since Textual won't stack two screens with one id), so `Escape` comes back. Changes made there set `others_changed`, so the projects list reloads on return.
- **Changing links (leaders).** `ctrl+n` opens `AddProjectLinkScreen`, which searches projects with `search_projects` (leaving out the current one), offers the direction of the highlighted branch first, and takes an optional label and description; it refuses a link that already exists. `ctrl+d` removes the highlighted link, but only the current project's own links, listed straight under a branch. Both are confirmed with `ConfirmRoleActionScreen`, worded by `link_sentence`. `add_project_link` calls `set_project_hierarchy(child, parent)` or `set_project_dependency(dependent, upstream)`, and `remove_project_link` the matching `clear_project_*`.
- **Egeria's rules.** A project is meant to have one parent. Egeria accepts a second and shows only the newer one: the old link stays, and reappears if the newer one is removed. So `add_project_link` reads the parent the project has, makes the new link, then removes the old one. The app asks first, both for a new parent and for a new sub-project that is already part of another project. Egeria accepts a link from a project to itself, so the app refuses that. Linking twice leaves one link, and removing a link that's gone does nothing.
- **Keys.** `Escape` (`200`, back to the project), `q` (`210`, to the main screen), `Enter` Open Project, `space` Expand/Collapse, `ctrl+g` Hierarchy On/Off, `ctrl+k` Dependencies On/Off, `ctrl+n` Add Link, `ctrl+d` Remove Link.

---

## Status Screen

`StatusScreen(message)` shows a read-only message:
- `ctrl+y` copies the first `'...'`-quoted substring (normally a GUID) to the clipboard with pyegeria's `copy_to_clipboard`;
- `Enter`, `Escape` and `q` return `200`;
- `ctrl+x` (Bad Result) returns `400`.

The app's `status_callback` then returns to the main screen.

---

## Report Specs and Clients

| Report spec | Used by |
| :--- | :--- |
| `My-User-MD` | Profile load and reload |
| `User-Identities` | User identity table; My Network people search |
| `My-User` | My Network peer details (contact methods, communities) |
| `My-User-ToDos` | To-dos table |
| `Actor-Profiles` | User GUID fallback |
| `Comment-by-Element` | Comments screen |
| `Team-Members` | Team roster |
| `Glossaries`, `Digital-Product-Catalog-MyE`, `Data-Dictionaries`, `BusinessCapabilities`, `BasicCollections` | Shop for Data tables |
| `Glossary-Terms` | Term search |

| Client | Used for |
| :--- | :--- |
| `MyProfile` | Profile, identities, to-dos, `add_my_profile` |
| `Egeria` | Element create, link and delete; comments from main; bookmarks; My Network; communities; feedback note logs; tabular data; `update_actor_profile`; `find_collections` |
| `EgeriaTech` | Comments screen |
| `AutomatedCuration` | Technology types |
| `ProductManager` | Digital subscriptions |

Report specs are run with `exec_report_spec(...)`.

---

## Screen Return Codes

Screens tell the app what to do next through their `dismiss(...)` value:

| Code | Meaning |
| :--- | :--- |
| `200` | Done / back |
| `201` | Alternative navigation (Change User, from the connection error screen) |
| `210` | Quit to main |
| `211` | Subscribe |
| `212` | Sample data |
| `250` | Show responses to a comment |

Failures use codes from the `4xx` range, and some of them exit the app. The [user manual](my_egeria_manual.md#exit-and-return-codes) lists the common ones, and `RETURN_CODES.md` has the full list.

---

## Testing

The suite in `tests/micro-tests/my_profile/` has one module per handler and screen group.

**Fake mode (default).** Tests run against in-memory fakes. An autouse fixture blocks real HTTP, so any un-mocked Egeria call fails the test. Mark a test `@pytest.mark.allow_network` to opt out.

**Live mode (`PYEG_LIVE_EGERIA=1`).**
- `egeria_backend.py` swaps the fakes for mocks that wrap the real SDK. Call assertions therefore hold in both modes; only assertions about returned data differ.
- Connection details come from `PYEG_PLATFORM_URL`, `PYEG_SERVER_NAME`, `PYEG_USER_ID` and `PYEG_USER_PWD`.
- Live mode writes to the server: it creates subscriptions and template elements, and may create a profile.

**Running the whole app in a test.** Tests that run `MyProfileApp.run_test()` stub the profile client with `stub_profile_client()`.

**My Network.** `test_network_handler.py` covers `NetworkMixin` and `MyNetworkScreen`, including the remove confirmation; `test_my_egeria.py` checks the menu routing. The feature has also been tested by hand against a live server.

**Work with Communities.** `test_community_handler.py` covers `CommunitiesMixin`, `CommunitiesScreen`, `CommunityScreen` and `ElementFeedbackScreen`. That includes:
- memberships through roles, the leave confirmation, and refusing to leave a role membership;
- creating a community: leading it by default, not joining, a duplicate name (found by the unique-name read), a failed create and a failed link;
- the Create Community form: validation, cancel, and highlighting the new community;
- members as people only, direct and through roles, merged per person, with an unreadable role skipped;
- creating the blog on the first post and reusing it afterwards, and the post and comment forms;
- resources: `ResourceList` and `ScopedBy` merged per element, the reverse `ResourceList` end left out;
- joining from the community screen (offered only to non-members, not offered when the members can't be read), and the found list moving the community to the user's own list afterwards;
- feedback: paged comment/like/rating reads, "at least" counts, the explicit like body, rating with and without a review, like/unlike, rate (starting from the user's rating), comment, and `Escape`/`q` navigation;
- opening a community from a main-screen row, Find Community starting in the search box, and the main-screen refresh after a membership change (and not otherwise).

`test_my_egeria.py` checks the menu routing, including **Find Community**. The blog and comment functions were run against a live server on 2026-10-28. Listing and finding communities, `create_community` (with and without joining, and the duplicate check) and `get_community_members` were run there on 2026-10-30. Joining and leaving, `get_community_resources`, and liking, unliking, rating and commenting on a blog post and a resource were run there on 2026-11-17, and the community and feedback screens were rendered against live data. The screens haven't yet been driven by hand end to end on a live server.

**Work with Projects.** `test_project_handler.py` covers `ProjectsMixin`, `ProjectsScreen`, `ProjectScreen`, `ProjectRolesScreen`, `ProjectLinksScreen`, and dialogs. That includes:
- memberships direct and through roles, the leave confirmation, and refusing to leave a role membership;
- creating a project: the project kinds (set as a `ProjectKind` classification), the creator assignment types and "Don't join", duplicate name checks via unique-name reads, failed create, and failed link handling;
- the Create Project form: validation, cancellation, and highlighting the newly created project;
- members as people only, direct and through roles, merged per person;
- creating the project blog note log on the first post and reusing it on subsequent posts, and the blog post and comment forms;
- resources: `ResourceList` and `ScopedBy` merged per element, with project dependencies kept out of the list;
- joining from the project screen, and moving the project from the found list to the user's project list;
- opening a project from a main-screen `projects_table` row, Find Project starting with search focus, and main-screen auto-refresh on return after membership changes;
- details and editing (`TestProjectEditing`): the valid values and their fallback, merge updates, clearing a property by full replace, changing the kind, and only leaders getting the controls;
- recording progress (`TestRecordProgress`): the entry's title and text, and posting nothing when the update fails;
- the team (`TestTeamManagement`) and roles (`TestProjectRoles`): adding, changing and removing members, creating, editing and deleting roles and appointments, a role that couldn't be linked being deleted again, and refusing a change that would leave the project with no leader;
- deleting a project (`TestDeleteProject`), confirmed by typing its name;
- linked projects (`TestProjectLinks`, `TestLinkedProjects`, `TestProjectLinkEditing`): all four directions, a refused read (403) shown as not permitted but a bad token (401) as an error, following chains and loops, opening a linked project on top, and adding and removing links, including a self-link being refused.

**Teams.** `test_team_handler.py` covers `TeamsMixin` and `TeamScreen`: members through roles merged per person, a role without an assignment type, a role or team that can't be read, opening a team from its row or from a role, creating a shared role (and deleting it if it can't be linked), listing, finding, creating, joining and leaving teams, refusing to let the only leader leave, keeping roles shared with other work, and leaders editing the team and adding, changing and removing members. `TestNamedRoles`, `TestTeamRolesScreen` and the two `TestDeletingATeam` classes cover named roles and deleting a team, and `TestTeamHierarchy` and `TestTeamHierarchyScreen` the hierarchy. `TestTeamBlogAndComments` and `TestTeamBlogAndCommentsOnScreen` cover the blog and comments, which were also run against a live server on 2026-12-29, along with their deletion with the team. The rest, except leaving with a role shared with other work, was also run against a live server on 2026-12-28.

**Text as typed.** `test_plain_text.py` shows square brackets and ordinary text on each kind of screen and checks that they appear as typed, that our own headings keep their formatting, and that selecting a row still works.

**Key bindings.** `test_key_bindings.py` guards the app-wide convention on every screen: `escape` goes back one level, `q` is the only plain-letter key (and is left off text-entry forms), and every other action is a `ctrl` key with one meaning.

**Strict bodies.** `test_my_profile_strict_bodies.py` builds the project, network and bookmarks create bodies with the real handlers and checks that they send only properties their class declares, because strict Egeria refuses any other (`OPEN-METADATA-400-028`).

**Lists read in the background.** `test_background_lists.py` holds the reads open to check that a team, project or community shows before it and its lists are read, that no action goes ahead before what the user may do is known, that quitting doesn't wait for a read, that feedback and the delete prompt allow for a list that isn't in yet, and that a dropped read does no harm. In every other test `pilot.pause()` waits for these reads (`pause_waits_for_lists` in `conftest.py`).

**Paging.** `test_paging_contract.py` checks the handlers against Egeria's paging contract: no total or "none" without a confirmed end, and no write when a guard's answer is unknown.

**Screen headings.** `test_profile_utils.py::TestSetScreenHeading` covers `set_screen_heading`. `test_my_egeria.py` checks that the main screen's heading shows the Karma Points once the profile has loaded, and resets them to 0 on `change_user`.

**Live checks that depend on sample data.** A live check must not assume data a real user might not have. For example, a user needn't hold any roles, so `test_app_on_mount_success` accepts zero roles. Tests that run the whole app must `await app._load_task` before checking what was loaded. A live profile load takes several seconds, and a single `pilot.pause()` sees it only half done.

**Connection errors and Change User.** `test_connection_and_change_user.py` covers `check_egeria_access` (good credentials, unreachable platform, a 401 body returned as the token), `ConnectionErrorScreen` (retry, countdown, buttons), `ChangeUserScreen`, the splash screen's Change User button, and the app's callbacks: reload when Egeria comes back, change user from the error screen and the menu, cancel back to the error screen, and quit with `402`. `test_my_egeria.py` checks that a failed profile load shows the connection error screen instead of exiting, and that `change_user` updates `settings`, the environment and the main screen heading.

**Add screens.** `test_screens.py::TestBaseAddScreen` covers the `BaseAddScreen` flow: required-field checks, create, link or no link, and keeping the form after a failed create.

---

## Known Gaps

The user-visible limitations are listed in the [user manual](my_egeria_manual.md#known-limitations). Other internal gaps:

- `get_data_product_catalog_table`, `get_guid_for_qualified_name`, `display_glossary_term_details`, `tech_type_processes_details`, `unpack_egeria_data` and `display_selected_data_specification` are defined but never called.
- Bookmarks, My Collections, subscription links and starting processes have only been tested against fakes; they haven't yet been run against a live Egeria server.
- Work with Communities: every handler function has been run against a live server; the screens have been rendered against live data but only driven end to end against fakes.
- Two Add paths create communities: `AddCommunityScreen` on the User Associations edit screen, and `CreateCommunityScreen` in Work with Communities. Only the second checks for a duplicate name and links the user.

---
License: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/),
Copyright Contributors to the ODPi Egeria project.
