<!-- SPDX-License-Identifier: CC-BY-4.0 -->
<!-- Copyright Contributors to the ODPi Egeria project. -->

# My Profile App User Manual

The **My Profile App** is a terminal user interface (TUI), built with [Textual](https://textual.textualize.io/) and the `pyegeria` SDK, that gives an Egeria user a personal dashboard: their profile, roles, teams, communities, projects, blogs, journal, to-dos and user identities, plus access to comments, feedback, data shopping, subscriptions, technology types and their network of peers.

This manual describes how to *use* the app. For how it works internally (screens, handlers, Egeria calls and flow diagrams) see the [My Profile Reference Guide](My-Egeria-Doc.md).

The app's source is in `my_egeria/my_egeria/`.

## Table of Contents

1. [Prerequisites](#prerequisites)
2. [Configuration](#configuration)
3. [Starting the App](#starting-the-app)
4. [The Splash Screen and Changing User](#the-splash-screen-and-changing-user)
5. [When Egeria Can't Be Reached](#when-egeria-cant-be-reached)
6. [Creating Your Profile](#creating-your-profile)
7. [The Main Screen](#the-main-screen)
8. [Adding and Deleting Elements](#adding-and-deleting-elements)
9. [Comments and Threaded Responses](#comments-and-threaded-responses)
10. [Leaving Feedback](#leaving-feedback)
11. [Other Functions Menu](#other-functions-menu)
12. [Keyboard Reference](#keyboard-reference)
13. [Exit and Return Codes](#exit-and-return-codes)
14. [Troubleshooting](#troubleshooting)
15. [Known Limitations](#known-limitations)
16. [Running the Tests](#running-the-tests)

---

## Prerequisites

- **Python 3.12 or 3.13** (Textual currently fails on 3.14; see below), with this repository's dependencies installed (`uv sync`, then `source .venv/bin/activate`).
- **pydantic 2.12.3 or later.** The app checks this at startup and exits with code `430` if an older version is found. This most often happens when the app is launched with a globally installed `textual` rather than the project's virtual environment.
- A running **Egeria platform** with a **view server** (for example `qs-view-server`), and a user ID and password for it.

## Configuration

The app uses the standard `pyegeria` configuration. Precedence is: environment variables, then a `.env` file, then `config.json`, then built-in defaults.

### Environment variables

```bash
EGERIA_PLATFORM_URL=https://localhost:9443
EGERIA_VIEW_SERVER=qs-view-server
EGERIA_USER=your_user_id
EGERIA_USER_PASSWORD=your_password
```

### `config.json`

`config.json` is looked for in `$PYEGERIA_CONFIG_DIRECTORY`, then `$PYEGERIA_ROOT_PATH`, then the current working directory. The file name can be changed with `PYEGERIA_CONFIG_FILE`.

```json
{
  "Environment": {
    "Egeria Platform URL": "https://localhost:9443",
    "Egeria View Server": "qs-view-server"
  },
  "User Profile": {
    "user_name": "your_user_id",
    "user_pwd": "your_password"
  }
}
```

If no user or server is configured, the app falls back to user `garygeeke`, password `secret`, view server `qs-view-server` and platform `https://localhost:9443`.

## Starting the App

From the repository root, inside the project's virtual environment:

```bash
my_profile                 # installed console script, runs from any directory
# or with python:
python -m my_egeria.my_profile
# or, with the Textual developer console (needs textual-dev, a dev dependency):
textual run --dev my_egeria/my_egeria/my_profile.py
```

Use Python 3.13: Textual currently fails on Python 3.14 (an assertion in `textual/rlock.py` at startup).

The app's own diagnostic messages (its `self.log(...)` and `self.app.log(...)` calls) are commented out, so the developer console shows mainly Textual's messages. To trace a problem, uncomment the ones you need in the source.

To serve the app in a web browser instead of a terminal:

```bash
serve_my_profile          # textual-serve on $MY_EGERIA_HOST:$MY_PROFILE_PORT (default 0.0.0.0:8020)
```

Behind a reverse proxy, set `MY_PROFILE_PUBLIC_URL` (or `MY_EGERIA_PUBLIC_URL`) to where the app is published, e.g. `https://localhost:8843/my-egeria`. Only its path (and default scheme) is used: the host in the page's asset and WebSocket URLs follows the address each browser actually used, so the same setting works from `localhost`, the machine's name or a demo hostname.

A portal can open My Egeria as the person its visitor picked there, if `MY_EGERIA_HANDOVER_URL` is set. My Egeria remembers that person for 12 hours, or until its server restarts. After that it asks you to open it from the portal again. Without a handover, it starts as `EGERIA_USER`.

With `MY_EGERIA_SIGN_IN_URL` set as well, My Egeria opens only from the portal: anyone else is sent to that sign-in page, and `EGERIA_USER` isn't used. If the portal has sign-ins, My Egeria closes within about half a minute after you sign out there, or when your sign-in ends. Anything you hadn't saved is lost.

## The Splash Screen and Changing User

When the app starts it shows a welcome card ("Welcome to My_Profile for Egeria Users, *user*!") while your profile loads from Egeria in the background.

- **Continue to App** (or `Escape`) closes the splash screen. If your profile was found, the main screen is already populated; if not, the app offers to create one (see below).
- **Change User** opens the **Change User** screen (below). If you cancel it you are back on the splash screen.

### The Change User screen

You can switch to a different Egeria user at any time: from the splash screen's **Change User** button, from **Change User** in the main screen's Other Functions menu, or from the [connection error screen](#when-egeria-cant-be-reached).

The screen shows who you are logged in as, with *User Name* and *Password* fields. Press `Enter` in the user name field to move to the password; `Enter` in the password field (or **Submit**) submits. Both fields are required.

Before switching, the app asks Egeria to log in with the new user and password. If Egeria can't be reached or rejects them, a message says why and you stay on the screen to correct them. Once Egeria accepts them, the app discards the current profile and reloads everything for the new user; the header shows the new user ID, with Karma Points of 0 until their profile has loaded. Every screen opened afterwards, and any pyegeria command started from the app, runs as the new user.

**Cancel** (or `Escape`) closes the screen without changing anything.

## When Egeria Can't Be Reached

If the app can't load your profile at startup, because the Egeria platform isn't running or doesn't answer, or because it rejects your user ID and password, it doesn't exit. It shows a **connection error screen** instead, with:

- the platform URL, view server and user it tried;
- the reason, in red (for example *Unable to connect to the Egeria platform at https://localhost:9443.*, or Egeria's own message when the credentials are rejected);
- a countdown to the next attempt and the number of attempts so far.

The app tries again every 10 seconds. As soon as Egeria accepts your credentials, the screen closes and your profile loads; if you have no profile yet, the app offers to create one. So you can start the app first and your Egeria instance afterwards.

| Button | Key | Action |
| :--- | :--- | :--- |
| **Retry Now** | `r` | Try again straight away |
| **Change User** | `u` | Open the [Change User screen](#the-change-user-screen). If you cancel it, you return to the connection error screen |
| **Quit** | `q` | Exit the app (code `402`) |

## Creating Your Profile

If Egeria has no profile for your user, the **Create Profile** screen opens. Fill in:

| Field | Example |
| :--- | :--- |
| Courtesy Title | `Dr.` |
| Given Names | `Gary` |
| Family Name | `Geeke` |
| Preferred Name | `Gary Geeke` |
| Pronouns | `they/them` |
| Job Title | `Lead Data Architect` |
| Description | `Responsible for enterprise data modelling` |
| Employee ID | `EMP-10492` |
| Preferred Language | `en-US` |
| Resident Country | `United Kingdom` |
| Time Zone | `Europe/London` |

Press **Create Profile**. Egeria creates your `Person` profile, and the app reloads and shows the main screen. If creation fails or is cancelled, the app exits (code `403`).

## The Main Screen

The header reads **Egeria — User: _your user ID_, Karma Points: _n_**. Karma Points are your contribution score in Egeria, and they show as 0 until your profile has loaded. Every other screen has the same header, with the screen's name after "Egeria", for example **Egeria - Communities — User: garygeeke, Karma Points: 135**. The panels are:

| Panel | Columns | Contents |
| :--- | :--- | :--- |
| **User Associations** | Status or Type, Name, Description, GUID | The communities you belong to. Press `Enter` on one (or click it a second time) to [open it](#a-community) |
| **My Collections** | Collection Name, Collection Description, Collection GUID | Collections you created (your bookmarks collection is not listed here) |
| **Other Functions** | – | A menu of further features ([below](#other-functions-menu)) |
| **Roles** | Role Name, Role Type, Description, GUID | Roles you have been appointed to. Press `Enter` on a role that is linked to a team (or click it a second time) to [open the team](#a-team) |
| **Teams** | Assignment Type, Team Name, Description, GUID | Teams you are a member of. Press `Enter` on one (or click it a second time) to [open it](#a-team) |
| **Blogs** | Blog Title, Date, Text, GUID | Your blog entries |
| **Journal** | Journal Entry, Date, Text, GUID | Your journal entries |
| **To-Dos** | To-Do Name, Activity Status, Description, GUID | Your to-dos |
| **User Identity** | Display Name, User ID, Distinguished Name, GUID | User identities linked to your profile |
| **Projects** | Status or Type, Name, Description, GUID | Projects you are involved in. Press `Enter` on one (or click it a second time) to [open it](#a-project) |

Click or move into a table to select it; the highlighted row is the "selected row" used by the shortcuts below. Press `ctrl+r` to reload everything from Egeria. The app also reloads automatically when you close an Add screen.

<a id="a-team"></a>**Seeing a team.** Press `Enter` on a team in the Teams table, or on a role in the Roles table that is linked to a team (for example `TeamLeader::Department::0010`), to open the **Team** screen. It shows:

- **Details:** the team's kind, type, identifier and description, the team it is part of, and its sub-teams. Press `ctrl+l` (or **Hierarchy**) to see the teams above and below it.
- **Members:** everyone who holds one of the team's roles, with their assignment type (`Leader` or `Contributor`) and the role they hold. Below the list it says how you take part.
- **Roles:** the roles linked to the team, and how many people hold each. Press `Enter` on one, or `ctrl+a` (or **Team Roles**), to see who holds it.
- **Latest blog posts:** the 20 newest, with title, author and date. The highlighted post's text is shown underneath.
- **Comments:** the comments on the team, newest first.

The screen shows at once; moving dots mark each list until it has been read, and what only leaders can do is off until the members are in.

Anyone can read and add to a team's blog and comments, not just its members:

- **New blog post:** select the posts list and press `ctrl+n` (or press **New Blog Post**), enter a title and the text, then press `ctrl+s`.
- **Add a comment:** select the comments list and press `ctrl+n` (or press **Add Comment**), choose its type, enter the text, then press `ctrl+s`.
- **Feedback on a post:** press `Enter` on it, or highlight it and press `ctrl+o` (or **Feedback on Post**), to like, rate or comment on it.

If you aren't a member, you can [join it](#work-with-teams) from here. Press `Escape` to go back, or `q` for the main screen. Selecting a role that isn't linked to a team shows a warning instead.

Main screen shortcuts:

| Key | Action |
| :--- | :--- |
| `ctrl+t` | **Edit Selected Table** – opens the edit screen for the selected table, where you add and delete rows |
| `ctrl+o` | **Show Comments** for the selected row |
| `ctrl+n` | **Add Comment** to the selected row |
| `ctrl+k` | **Bookmark** the element in the selected row |
| `ctrl+b` | **Manage Bookmarks** |
| `ctrl+r` | Refresh all data from Egeria |
| `ctrl+f` | Leave feedback (works on every screen) |
| `q` | Quit the app |

## Adding and Deleting Elements

Adding and deleting both go through the table's **edit screen**:

1. On the main screen, select a table and press `ctrl+t`.
2. The edit screen shows a copy of that table. Then:
   - `ctrl+n` – **Add Row**: opens the Add screen for that kind of element.
   - `ctrl+d` – **Delete Row**: asks you to confirm, then deletes the highlighted element from Egeria. The row is removed only if Egeria accepts the delete. You can delete one row at a time. Only a leader of a project or team can delete it.
   - `Escape` – back to the main screen.

Edit screens add and delete; they do not edit a row's values in place. To change your own details use **Edit Profile** from the Other Functions menu.

### Add screens

Every Add screen works the same way:
- Fill in the fields. Those marked \* are required.
- Press **Add** (or `ctrl+s`).
- Some screens have a switch that links the new element to you. It is on by default.

If a required field is missing or a value is invalid, the screen tells you which one. After a successful add the form is cleared, so you can add another; after a failed add your input is kept so you can correct it. Press **Quit** (or `Escape`) to close the screen. You go back to the main screen and the data is reloaded.

| Table | Fields | Link switch | Egeria result |
| :--- | :--- | :--- | :--- |
| To-Dos | Name\*, Description\*, Priority (whole number, default 0) | – | A to-do assigned to you, status `REQUESTED` |
| Blogs | Name\*, Text\*, Situation | – | An entry in your blog |
| Journal | Title\*, Text\*, Situation | – | An entry in your journal |
| User Associations | Choose **Project** or **Community**, then that screen opens | | |
| Projects | Name\*, Description\*, Kind (`Project`, `Campaign`, `StudyProject`, `Task`, `PersonalProject`; default `Project`), Identifier, Start Date and Planned End Date (`YYYY-MM-DD`) | Make yourself the project's leader | A project |
| Communities | Name\*, Description\* | – | A community. You are not made a member; to create a community and join it in one step, use **Create Community** in [Work with Communities](#work-with-communities) |
| Roles | Name\*, Description\* | Appoint yourself to this role | A person role |
| Teams | Name\*, Description\* | Join this team as its leader | A team. Joining creates the team's leader role and appoints you to it. If you don't join, the team has no leader, so nobody can delete it from this app |
| My Collections | Name\*, Description\*, Category | – | A standalone collection |
| User Identity | User ID\*, Display Name, Distinguished Name | Link to your profile | A user identity |

## Comments and Threaded Responses

Comments can be attached to any element in a main-screen table, and responses can be attached to comments to any depth.

**Add a comment from the main screen:** select a row, press `ctrl+n`, enter the comment and a comment type (`Question`, `Answer`, `Suggestion` or `Requirement`), then press **Submit** (`ctrl+s`).

**View and reply:** select a row and press `ctrl+o`. The comments screen lists the comments on that element.

- `ctrl+n` adds a new comment to the element being shown.
- `ctrl+o` on a highlighted comment re-opens the screen focused on *that comment*, showing its responses. Here `ctrl+n` adds a response. Repeat to go deeper into a thread.
- `Escape` or `q` closes the screen.

If an element has no comments yet, the screen tells you to use `ctrl+n`.

## Leaving Feedback

Press `ctrl+f` on **any** screen, or choose **Leave Feedback** from the Other Functions menu. Pick a category (Bug, Suggestion, Question, Praise, Other), type your feedback, and press **Submit** (`ctrl+s`). `Escape` cancels.

The app records which screen you were on, your user ID and the time, and stores the feedback as a note in a shared "My Profile App Feedback" note log in Egeria.

The **feedback log** (`F3`, or **Feedback Log** in the menu) lists all feedback, newest first. It is only available to the app's feedback owner, `garygeeke`; other users are told the log is private. This restriction is enforced by the app, not by Egeria.

## Other Functions Menu

### Catalogs/Shop for Data
Opens a screen with five tables, each loading in the background: **Glossaries**, **Digital Product Catalog**, **Data Dictionaries**, **Business Domains** and **Root Collections**.

- **Enter** (or click) on a row opens an **overview** of what is inside it, as a tree: a glossary's folders and terms, a catalog's folders, product families and products, a dictionary's fields, a business domain's teams, or what a collection holds. Press `Enter` on a folder to open or close it. An open folder shows "(at least N)" after its name when Egeria hasn't confirmed that there are no more items in it. The highlighted item's description and other details are shown beside the tree and, for a digital product, the first rows of its data below them. Columns with nothing in them are left out. If no sample data was found for a product, it has no rows yet, or Egeria can't read it, the screen says so.
- `ctrl+l` – show sample data for the highlighted row.
- `ctrl+u` – subscribe to the highlighted item.
- `ctrl+g` – search glossary terms. Terms that start with what you typed are shown in full, followed by a list of the others that mention it. `Escape` from the search returns to Shop for Data.
- `ctrl+k` – bookmark the highlighted item; `ctrl+b` – open bookmarks with its GUID ready to add.
- `Escape` or `q` – back to the main screen.

On the overview screen, `ctrl+u` (or **Subscribe**) subscribes to the highlighted item, `Escape` goes back to Shop for Data and `q` returns to the main screen. On a sample-data view, `ctrl+u` subscribes, `Escape` goes back to Shop for Data and `q` returns to the main screen.

**Subscribing**, from any of these screens, opens the **Create Subscription Request** form. It has Display Name, Description, Identifier and Status (`DRAFT`, `PROPOSED` or `ACTIVE`; an invalid value becomes `DRAFT`). Press `ctrl+s` to create the digital subscription in Egeria (`Escape` cancels). The subscription is linked to the item you chose and to you as its subscriber. If either link can't be made, a warning says so; the subscription itself is still created.

### Edit Profile
A form pre-filled with your profile details (courtesy title, job title, given names, surname, preferred name, pronouns, description, time zone, employee ID, preferred language, resident country). Press **Edit Profile** (or `ctrl+s`) to save. The screen also has shortcuts that open the Communities (`ctrl+g`), Identities (`ctrl+l`), Roles (`ctrl+r`) and Teams (`ctrl+t`) edit screens. Press `Escape` to return.

### Subscriptions
A table of the digital subscriptions you created: name, status, description and GUID. Press `Escape` or `q` to return.

### Technology Types
Browse the technology type hierarchy as a tree. Selecting a type shows its **catalog templates** and **governance action processes**:

- **Templates:** pick one and press **Select Template**. Fill in its placeholder values and submit. Egeria creates a new element from the template, and a **status screen** shows the result.
- **Processes:** pick one and press **Select Process**, then fill in its request parameters and submit. Only the parameters you fill in are sent. Egeria starts the governance action process, and a **status screen** shows its GUID.

On the status screen, `ctrl+y` copies the GUID shown to your clipboard, and `Enter`, `Escape` or `q` closes it and returns you to the main screen.

### User Bookmarks
Opens the bookmarks screen (also `ctrl+b` on the main screen and on Shop for Data). It lists your bookmarks (name, type, GUID).

The easiest way to add a bookmark is from a table: select a row and press `ctrl+k` on the main screen, or highlight a row and press `ctrl+k` on Shop for Data. Any row that has a GUID can be bookmarked, and so can a glossary row, which is identified by its qualified name. Bookmarking something that is already bookmarked just tells you so.

On the bookmarks screen:
- `ctrl+n` shows a field for the GUID of an element to bookmark. If you opened the screen with `ctrl+b` while a row was highlighted, that row's GUID is already filled in; otherwise copy a GUID from any table, or with `ctrl+y` on a status screen.
- `ctrl+d` removes the highlighted bookmark (the element itself is not deleted).
- `Escape` or `q` returns.

Your bookmarks are kept in Egeria as the members of your private **My Bookmarks** collection (qualified name `Bookmarks::<your user id>`), and only that collection. It is created the first time you bookmark something, anchored to your profile and linked from it with a `ResourceList` relationship whose resource use is "Bookmarks".

### My Network
Your network is the people linked to your profile in Egeria. The screen lists them (qualified name, display name, full name, pronouns, GUID and the description you gave the link). If your profile has not finished loading, the app tells you to wait and does not open the screen.

- **View details:** highlight a person and press `ctrl+o` (or **Person Details**). A panel shows their **contact methods** and the **communities** they belong to. A message tells you if either is empty.
- **Add someone:** type all or part of a name in the search field and press `Enter`. Up to 10 matching people are listed, leaving out you and anyone already in your network. Select a person, optionally enter a **nickname** and a **description** of your relationship, then press **Add to Network**. **Cancel** clears the selection.
- **Remove someone:** highlight a person and press `ctrl+d` (or **Remove from Network**), then confirm with **Remove**. **Cancel** or `Escape` keeps them. Only the link between you is removed; their profile is not changed.
- `Escape` or `q` returns to the main screen.

Each person in your network is linked to your profile with a `Peer` relationship. The nickname and description are stored on that relationship.

### Work with Communities
The screen lists the communities you belong to (name, assignment type, what links you to it, description and GUID), lets you find others to join, and opens a community to show its members, blog, resources and comments. **Find Community** opens the same screen with the cursor in the search field. If your profile has not finished loading, the app tells you to wait and does not open the screen. When you return to the main screen after joining, leaving or creating-and-joining a community, the main screen reloads so User Associations is up to date.

- **Linked Through** is **Your profile** if you joined the community yourself, or **Role: _name_** if you belong through a role you hold. A community you reach both ways is listed once.
- **Open a community:** highlight a community in either list and press `Enter`, `ctrl+o` or **Open Community**. See [A community](#a-community) below.
- **Create a community:** press `ctrl+t` (or **Create Community**). Enter a **Name\*** and **Description\***, and optionally a **Mission**, then choose **Your part in it**: **Leader** (the default, since you created it), **Contributor**, **Observer** or **Don't join**. Press `ctrl+s` (or **Create**); **Cancel** or `Escape` discards it. The lists reload and the new community is highlighted: in your communities if you joined it, otherwise in the found list. If a community with that name already exists, you are told to find it and join it instead. If Egeria can't say either way, nothing is created and you are asked to try again later.
- **Find and join:** type a search term in the search field (`*` for all) and press `Enter`. Communities you already belong to are left out. If Egeria doesn't confirm it sent every match, the heading says "at least" how many (see [Troubleshooting](#troubleshooting)). Choose **Contributor** or **Observer**, highlight a community and press `ctrl+n` (or **Join Community**). Leaders and administrators are assigned by the people who manage the community, not chosen here.
- **Leave:** highlight one of your communities and press `ctrl+d` (or **Leave Community**), then confirm with **Leave**. **Cancel** or `Escape` keeps you in it. Only the link between you and the community is removed. You can't leave a community you belong to through a role; ask whoever manages that role.
- `Escape` or `q` returns to the main screen.

Membership is an `AssignmentScope` relationship from your profile (or a role) to the community, and the assignment type is stored on that relationship.

#### A community
Open a community from either list on the Communities screen, or with `Enter` on a row of the main screen's User Associations table. It shows four lists: its **latest blog posts** (the 20 newest, with title, author and date; the highlighted post's text is shown underneath), its **members**, its **resources** and the **comments** on it, newest first. The screen shows at once; moving dots mark each list until it has been read, and joining is off until the members are in. You don't have to be a member to read or add to them.

The members list shows **people only**, in name order, not roles. It includes everyone linked to the community directly and everyone appointed to a role that is. **Member Through** says how each person belongs: **Direct**, or **Role: _name_** for each role they hold there. A person who belongs in several ways is listed once. Other kinds of member, such as teams, are not shown. If the people in one of the community's roles can't be read, the rest are still listed and a warning says some members may be missing.

The resources list shows the elements the community lists as its resources (**Linked As** is **Resource**, or **Resource: _use_** when the link says what the resource is for) and the elements in its scope (**In scope**), such as the digital products a special interest group looks after. An element linked both ways is listed once.

- **Join:** if you are not a member, the members panel offers **Contributor** or **Observer** and a **Join Community** button (`ctrl+w`). Once you have joined, the members list reloads and the button disappears; back on the Communities screen, the community moves from the found list to yours. If the members can't be read, joining isn't offered.
- **New blog post:** press `ctrl+n` (or **New Blog Post**), enter a title and the text, then press `ctrl+s` (or **Post**). **Cancel** or `Escape` discards it.
- **Add a comment:** select the comments list and press `ctrl+n` (or press **Add Comment**), choose a comment type (Standard Comment, Question, Answer, Suggestion, Usage Experience, Requirement or Other), enter the comment and press `ctrl+s` (or **Add Comment**).
- **Feedback on a post or resource:** press `Enter` on a blog post or resource, or highlight one and press `ctrl+o` (or **Feedback on Post** / **Feedback on Resource**). See below.
- `Escape` returns to the communities list (or the main screen, if you opened the community from there); `q` returns to the main screen.

The community's blog is a note log attached to the community, created when the first post is made (if Egeria can't say whether the blog already exists, nothing is posted and you are asked to try again); each post is a `BlogEntry` in it. Comments are attached to the community itself. Resources are `ResourceList` relationships from the community and `ScopedBy` relationships to it; a `ResourceList` that makes the community someone else's resource is not shown.

#### Feedback on a blog post or resource
The feedback screen shows how many people like the item (and whether you do), its average star rating, its **ratings** (stars, review, who rated it and when) and its **comments**, newest first. When Egeria doesn't confirm it sent all the likes, ratings and comments, the counts read "at least N" and a note says there may be more (see [Troubleshooting](#troubleshooting)).

- **Like / Unlike:** press `ctrl+l` (or the **Like** button, which reads **Unlike** once you like it).
- **Rate:** press `ctrl+r` (or **Rate**), choose from one to five stars or **No recommendation**, optionally write a review, and press `ctrl+s` (or **Rate**). Egeria keeps one rating per person, so rating again (the button then reads **Change Rating**) replaces your earlier one; the form starts from it. **No recommendation** is not counted in the average.
- **Comment:** press `ctrl+n` (or **Add Comment**), as for a comment on the community.
- `Escape` returns to the community; `q` returns to the main screen.

### Find Community
Opens [Work with Communities](#work-with-communities) with the cursor in the search field: type a search term (`*` for all) and press `Enter`, then join or open a community from the found list.

### Work with Projects
The screen lists the projects you belong to (name, assignment type, what links you to it, description and GUID), lets you find others to join, and opens a project to show its members, blog, resources and comments. **Find Project** opens the same screen with the cursor in the search field. If your profile has not finished loading, the app tells you to wait and does not open the screen. When you return to the main screen after joining, leaving or creating-and-joining a project, the main screen reloads so Projects is up to date.

- **Linked Through** is **Your profile** if you joined the project directly, or **Role: _name_** if you belong through a role you hold. A project you reach both ways is listed once.
- **Open a project:** highlight a project in either list and press `Enter`, `ctrl+o` or **Open Project**. See [A project](#a-project) below.
- **Create a project:** press `ctrl+t` (or **Create Project**). Choose a **Project Type** (`Project`, `Campaign`, `Task`, `StudyProject`, `PersonalProject`), enter a **Name\*** and **Description\***, and optionally a **Mission**, then choose **Your part in it**: **Leader** (the default), **Contributor**, **Observer** or **Don't join**. Press `ctrl+s` (or **Create**); **Cancel** or `Escape` discards it. The lists reload and the new project is highlighted: in your projects if you joined it, otherwise in the found list. If a project with that name already exists, you are told to find it and join it instead. If Egeria can't say either way, nothing is created and you are asked to try again later.
- **Find and join:** type a search term in the search field (`*` for all) and press `Enter`. Projects you already belong to are left out. If Egeria doesn't confirm it sent every match, the heading says "at least" how many (see [Troubleshooting](#troubleshooting)). Choose **Leader**, **Contributor** or **Observer**, highlight a project and press `ctrl+n` (or **Join Project**).
- **Leave:** highlight one of your projects and press `ctrl+d` (or **Leave Project**), then confirm with **Leave**. **Cancel** or `Escape` keeps you in it. Only the link between you and the project is removed. You can't leave a project you belong to through a role; ask whoever manages that role.
- `Escape` or `q` returns to the main screen.

Membership is an `AssignmentScope` relationship from your profile (or a role) to the project, and the assignment type is stored on that relationship.

#### A project
Open a project from either list on the Projects screen, or with `Enter` on a row of the main screen's Projects table. At the top, **Details** shows the project's kind, identifier, status, phase, health and priority, its planned and actual start and completion dates, and its description, mission, scope and success criteria. Below that are four lists: its **latest blog posts** (the 20 newest, with title, author and date; the highlighted post's text is shown underneath), its **team members**, its **resources** and the **comments** on it, newest first. The screen shows at once; moving dots mark each list until it has been read, and joining and what only leaders can do are off until the members are in. You don't have to be a member to read or add to them.

The team members list shows **people only**, in name order, not roles. It includes everyone linked to the project directly and everyone appointed to a role that is. **Member Through** says how each person belongs: **Direct**, or **Role: _name_** for each role they hold there. A person who belongs in several ways is listed once. Other kinds of member, such as teams, are not shown. If the people in one of the project's roles can't be read, the rest are still listed and a warning says some members may be missing.

The resources list shows the elements the project lists as its resources (**Linked As** is **Resource**, or **Resource: _use_** when the link says what the resource is for), and elements scoped to it (**In scope**). An element linked both ways is listed once. Other projects aren't listed here: see **Linked projects** below for the projects it is part of, its sub-projects and its dependencies.

- **Join:** if you are not a member, the members panel offers **Leader**, **Contributor** or **Observer** and a **Join Project** button (`ctrl+w`). Once you have joined, the members list reloads and the button disappears; back on the Projects screen, the project moves from the found list to yours. If the members can't be read, joining isn't offered.
- **New blog post:** press `ctrl+n` (or **New Blog Post**), enter a title and the text, then press `ctrl+s` (or **Post**). **Cancel** or `Escape` discards it.
- **Add a comment:** select the comments list and press `ctrl+n` (or press **Add Comment**), choose a comment type (Standard Comment, Question, Answer, Suggestion, Usage Experience, Requirement or Other), enter the comment and press `ctrl+s` (or **Add Comment**).
- **Feedback on a post or resource:** press `Enter` on a blog post or resource, or highlight one and press `ctrl+o` (or **Feedback on Post** / **Feedback on Resource**).
- **Edit the project:** if you lead it (your assignment type is **Leader** or **ProjectManager**, directly or through a role), press `ctrl+t` (or **Edit Project**). The form opens filled in with the current details. **Status**, **Phase** and **Health** offer the values Egeria defines for them; a project whose value isn't one of those keeps it as an option, so opening the form never changes it. Choose **(not set)** to clear one. Dates are `YYYY-MM-DD`, **Priority** is a whole number, and clearing a field removes that detail. Changing **Kind** replaces the project's kind classification. Press `ctrl+s` (or **Save**); **Cancel** or `Escape` discards your changes. Only the fields you changed are sent, and the details reload. Anyone else sees **Edit Project** disabled, with a note saying who can edit. This only guides you: Egeria's own security decides, and shows an error if it refuses.
- **Record progress:** if you lead the project, press `ctrl+e` (or **Record Progress**). Change the **Status**, **Phase** or **Health**, switch on **Started today** or **Completed today** to set the actual start or completion date to today (each is offered only while that date isn't set; once it is, the form shows it), and write a **Progress note**. Press `ctrl+s` (or **Save**); saving with nothing changed and no note is refused. The project is updated and a progress entry is posted to its blog, titled `Progress <date>: <status>, <phase>, <health>`, holding your note and a line for each change (for example `Health: On Track -> At Risk`), so the blog keeps a history every member can read. If the update fails, nothing is posted. A note on its own is posted without changing the project.
- **Manage the team:** if you lead the project, the members panel shows **Add Member**, **Change Type** and **Remove**:
  - **Add a member:** with the members list selected press `ctrl+n` (or **Add Member**). Search for the person (`*` for everyone) and press `Enter`; people who are already members are left out. Highlight them, choose their **Assignment type** (**Leader**, **ProjectManager**, **Contributor**, **Observer** or **ProjectManagement**) and press `ctrl+s` (or **Add Member**).
  - **Change a member's assignment type:** highlight them and press `Enter` (or **Change Type**), choose the new type and press `ctrl+s`. Egeria keeps one link between a person and the project, so the type is replaced, not added to.
  - **Remove a member:** highlight them and press `ctrl+d` (or **Remove**), then confirm with **Remove**; **Cancel** is focused, and `Escape` also cancels. Only their link to the project is removed. Removing yourself is the same as leaving.
  - Only people linked directly can be changed or removed here. Someone who belongs through a role is changed through that role's appointments, in **Project Roles**.
  - A project always keeps a leader: you can't remove its only Leader/ProjectManager or give them another type until someone else leads it.
- **Project roles:** press `ctrl+a` (or **Project Roles**, in the members panel) to see the roles linked to the project and, for the highlighted role, the people who hold it. Anyone can look; only the project's leaders can change anything. Holders of a role are members through it, so they appear in the members list as **Role: _name_** with the role's assignment type.
  - **Managed** is **Here** for the project's own roles, and **Elsewhere** for a role that belongs to other work but is linked to this project. A role managed elsewhere may be shared, so you can only remove its link to this project (**Remove Role**); the role and who holds it are changed wherever it is managed.
  - **Create a role:** with the roles list selected press `ctrl+n` (or **Create Role**). Enter its **name** (it must be unique within the project), what it does, and the assignment type its holders take part as, then press `ctrl+s`. The role belongs to the project, so it is deleted if the project is.
  - **Edit a role:** highlight it and press `ctrl+t` (or **Edit Role**) to change its name, description or assignment type.
  - **Delete a role:** highlight it and press `ctrl+d` (or **Delete Role**), then confirm. Its holders stop being members through it.
  - **Appoint someone:** with the holders list selected press `ctrl+n` (or **Appoint**), search for the person, highlight them and press `ctrl+s` (or `Enter`). People already holding the role are left out.
  - **End an appointment:** with the holders list selected, highlight the person and press `ctrl+d` (or **End Appointment**), then confirm.
  - A project always keeps a leader: a change that would take the lead from everyone (deleting or removing a role whose holders lead, changing it to a non-leading assignment type, or ending the appointment of its only leading holder) is refused until someone else leads.
  - `Escape` returns to the project; `q` returns to the main screen.
- **Delete the project:** if you lead it, press **Delete Project**. There is no key for this, so a stray key press can't delete a project. The confirmation says what goes: the project's blog, blog posts and comments are deleted with it, while its members keep their profiles and its resources and sub-projects stay (only their links to the project are removed). Type the project's name exactly to enable **Delete**, then press it (or `Enter` in the name field). **Cancel** or `Escape` keeps the project. Once it's deleted, the project screen closes and the projects list and main screen reload.
- **Linked projects:** press `ctrl+l` (or **Linked Projects**) to see the projects this one is linked to, as a tree with up to four branches: **⬆ Part of** (the projects it belongs to in the project hierarchy), **⬇ Sub-projects**, **➡ Depends on** and **⬅ Needed by** (the projects that depend on it). Each project shows its kind, status and health; the panel on the right shows the highlighted one's details, including what a dependency is for. The **Hierarchy** and **Dependencies** switches (`ctrl+g` / `ctrl+k`) choose which branches are shown. Press `Space` on a project (or click its ▶) to follow the chain further in the same direction, up or down the hierarchy or along the dependencies, one level at a time; **nothing further** means the chain ends there, and ↻ marks a project already in that chain, which isn't expanded again. Press `Enter` (or **Open Project**, or click the project's name) to make the highlighted project the current one: it opens on top of this one, so `Escape` steps back through the projects you visited. Egeria decides what you may see. It leaves out any project you are not permitted to see, and anything linked beyond it, without saying so; when it refuses to show a project the screen asks for, that project is marked **🔒 Not permitted** and the panel shows Egeria's reason.
- **Change the linked projects:** if you lead the project, the Linked Projects screen also offers **Add Link** (`ctrl+n`) and **Remove Link** (`ctrl+d`). To add one, choose how this project links to the other (**Part of**, **Sub-project**, **Depends on** or **Needed by**; the branch you had highlighted is offered first), find the project (part of its name, or `*`, then `Enter`; the current project isn't listed), optionally give the link a **label** and **description**, and press `ctrl+s` (or **Add Link**). A link that already exists is refused. A project has only one parent, so making this project part of another replaces the parent it had, and adding a sub-project that is part of another project moves it here: in either case you are asked first. To remove a link, highlight one of this project's own links (listed straight under a branch) and press `ctrl+d`, then **Remove Link**; only the link goes, and both projects stay. Links further along a chain belong to other projects: open that project to change them. Anyone else sees the tree without these buttons.
- `Escape` returns to the projects list (or the main screen, if you opened the project from there, or the project you came from, if you opened it from linked projects); `q` returns to the main screen.

The project's blog is a note log attached to the project, created when the first post is made (if Egeria can't say whether the blog already exists, nothing is posted and you are asked to try again); each post is a `BlogEntry` in it. Comments are attached to the project itself. Resources are the project's `ResourceList` and `ScopedBy` relationships. Linked projects are its `ProjectHierarchy` and `ProjectDependency` relationships.

### Find Project
Opens [Work with Projects](#work-with-projects) with the cursor in the search field: type a search term (`*` for all) and press `Enter`. It finds projects with the term anywhere in their name, description or other details. Then join or open a project from the found list.

### Work with Teams
The screen lists the teams you belong to (name, assignment type, the role you belong through, description and GUID), and lets you find others to join.

- **Open a team:** press `Enter` (or `ctrl+o`) on it in either list, to see [its details, members, roles, blog and comments](#a-team).
- **Find teams:** type a search term (`*` for all) and press `Enter`. It finds teams with the term anywhere in their name, description or other details. Teams you already belong to are left out.
- **Join a team:** highlight it in the found list and press `ctrl+n` (or **Join Team**) to join as a member. To join in one of the team's other roles, open the team, choose the role and press `ctrl+w` (or **Join Team**). You can't make yourself a leader.
- **Create a team:** press `ctrl+t` (or **Create Team**). Enter a name and description and, if you like, a team type and identifier, then press `ctrl+s`. You lead the new team unless you choose **Don't join**, in which case it has no leader and nobody can manage it from this app.
- **Leave a team:** highlight it in your list and press `ctrl+d` (or **Leave Team**), then confirm. This ends every role you hold in the team. You can't leave a team if you are its only leader, and a role that is also linked to something else is kept, because ending it would take away more than the team.

- **Edit a team:** if you lead it, open it and press `ctrl+t` (or **Edit Team**) to change its name, description, type or identifier, then press `ctrl+s`.
- **Manage its members:** if you lead a team, open it. The buttons below its members list, and these keys, are for leaders only:
  - `ctrl+n` with the members list selected (**Add Member**): search for the person, highlight them, choose `Contributor` or `Leader`, then press `ctrl+s`.
  - `Enter` (**Change Type**): make the highlighted member a leader, or a leader a contributor.
  - `ctrl+d` (**Remove**): remove the highlighted member, after confirming.

  A team must keep at least one leader, so its only leader can't be removed or made a contributor until someone else leads it too.
- **Use named roles:** a team can have roles of its own, such as "Release Manager". Open the team and press `ctrl+a` (or **Team Roles**). Anyone can look; these are for leaders only:
  - With the roles list selected: `ctrl+n` creates a role, `ctrl+t` edits the highlighted one and `ctrl+d` deletes it. A role's holders take part in the team as `Contributor` or `Leader`, whichever you choose for the role.
  - With the holders list selected: `ctrl+n` appoints someone to the highlighted role, and `ctrl+d` ends the highlighted person's appointment.
  - The team's two shared roles, for its leaders and its members, can be renamed but not deleted.
  - A role whose **Managed** column says **Elsewhere** belongs to other work, so you can only remove it from the team.
- **See where a team sits:** open it and press `ctrl+l` (or **Hierarchy**). The tree runs from the top team down to this one and its sub-teams. `Space` expands a team, and `Enter` opens it; `Escape` then brings you back.
- **Change where a team sits:** if you lead it, these keys work in the Hierarchy screen:
  - `ctrl+t` (**Set Parent**): find the team this one is part of. A team can be part of only one other, so you are asked before it moves.
  - `ctrl+n` (**Add Sub-team**): find a team to be part of this one. You are asked first if that takes it out of another team.
  - `ctrl+d` (**Remove Link**): take out the highlighted sub-team or, with this team or its parent highlighted, take this team out of its parent. Both teams stay.

  A team can't be part of a team that is below it.
- **Delete a team:** if you lead it, open it, press **Delete Team** and type its name to confirm. Its own roles, its blog, blog posts and comments are deleted with it. Its members keep their profiles, and its sub-teams stay. You can't undo this.

### Find Team
Opens [Work with Teams](#work-with-teams) with the cursor in the search field.

### Change User
Log in as a different Egeria user and reload the app for them. See [The Change User screen](#the-change-user-screen).

### Leave Feedback / Feedback Log
See [Leaving Feedback](#leaving-feedback).

## Keyboard Reference

Every screen follows the same rules:

- `Escape` goes back one level, on every screen except the main screen and the connection error screen.
- `q` returns to the main screen, or quits the app when you are on the main screen. Screens that are mostly text fields (Add screens, Add Comment, Create Subscription, Create/Edit Profile, Search for Term, Feedback, New Blog Post, Create Community, Rate, Edit Project, Record Progress, Add Member, Change Assignment, Create/Edit Role, Appoint, Add Link, Template and Process forms) have no `q`, because it would be typed into the field; use `Escape`.
- Every other action is a `ctrl` key. A key keeps the same meaning across similar screens, though some mean different things on different screens (the table says where). While a text field has focus, the field takes `ctrl+a`, `ctrl+d`, `ctrl+e`, `ctrl+k`, `ctrl+u`, `ctrl+w`, `ctrl+x` and `ctrl+v` for editing, so move out of the field (`Tab`) before using one of those as a screen action; other `ctrl` keys, such as `ctrl+s` and `ctrl+f`, work while you type.

| Key | Action | Where |
| :--- | :--- | :--- |
| `Escape` | Back | Every screen except Main and the connection error screen; continue on the splash screen; cancel on confirm dialogs and Change User |
| `r` / `u` / `q` | Retry now / Change User / Quit | Connection error screen |
| `q` | Main menu / quit the app | Every list screen / Main screen |
| `Enter` | Select the highlighted row; continue | Tables and trees; Status and splash screens |
| `Space` | Expand or collapse the highlighted project; continue | Linked Projects; splash screen |
| `ctrl+s` | Save / submit the form | Add screens, Add Comment, Create Subscription, Create/Edit Profile, Feedback, New Blog Post, Create Community, Rate, Create/Edit Project, Record Progress, Add Member, Change Assignment, Create/Edit Role, Appoint, Add Link |
| `ctrl+n` | Add a new item | Edit screens (row), Bookmarks, Comments, Main screen (comment), Communities/Projects/Teams (join), a community/project (blog post or comment; on a project you lead, a member when the members list is selected), a team (blog post or comment, when that list is selected; otherwise, on a team you lead, a member), Project Roles and Team Roles (role, or appointment when the holders list is selected), Linked Projects (link, for a project you lead), Team Hierarchy (sub-team, for a team you lead), feedback on a post or resource (comment) |
| `ctrl+d` | Delete / remove the highlighted item | Edit screens, Bookmarks, My Network, Communities/Projects/Teams (leave), a project or team you lead (remove the highlighted member), Project Roles and Team Roles (delete or remove a role, or end an appointment), Linked Projects (remove the highlighted link, for a project you lead), Team Hierarchy (remove the highlighted link, for a team you lead) |
| `ctrl+o` | Open the highlighted item | Main screen (comments), Comments (responses), My Network (person details), Communities/Projects/Teams (open), a community/project (feedback on the highlighted post or resource), a team (feedback on the highlighted post) |
| `ctrl+w` | Join the community / project / team | A community, project or team you are not a member of |
| `ctrl+t` | Edit the selected table / create a community, project or team / edit the project, team or role | Main screen / Communities / Projects / Teams / a project or team you lead, Project Roles, Team Roles, Team Hierarchy (set the parent) |
| `ctrl+a` | Show the project's or team's roles | A project, a team |
| `ctrl+k` | Bookmark the highlighted row / dependencies on or off | Main screen, Shop for Data / Linked Projects |
| `ctrl+b` | Bookmarks, with the highlighted row's GUID ready to add | Main screen, Shop for Data |
| `ctrl+u` | Subscribe | Shop for Data, Overview, sample-data view |
| `ctrl+l` | Show sample data / like or unlike / linked projects / team hierarchy | Shop for Data / feedback on a post or resource / a project / a team |
| `ctrl+g` | Search glossary terms / hierarchy on or off | Shop for Data / Linked Projects |
| `ctrl+e` | Expand / collapse the whole tree / record progress | Technology Types / a project you lead |
| `ctrl+y` | Copy the GUID shown | Status screen |
| `ctrl+x` | Close, flagging a bad result | Status screen |
| `ctrl+g` / `ctrl+l` / `ctrl+r` / `ctrl+t` | Edit Communities / Identities / Roles / Teams | Edit Profile |
| `ctrl+r` | Refresh all data from Egeria / rate | Main screen / feedback on a post or resource |
| `ctrl+f` | Leave feedback | Any screen |
| `F3` | Show the feedback log | Any screen (feedback owner only) |
| `ctrl+q` | Quit the app (code `200`) | Anywhere |
| `ctrl+c` | Shows how to quit; it doesn't quit the app | Anywhere |

## Exit and Return Codes

When the app exits it returns a code; screens also use codes to talk to the app. The common ones are:

| Code | Meaning |
| :--- | :--- |
| `200` | Success / normal exit |
| `201` | Alternative navigation or no match |
| `210` | Quit back to the main screen |
| `211` | Subscribe request |
| `212` | Sample data request |
| `250` | Show responses to a comment |
| `400` / `401` | Generic failure / profile action failed |
| `402` | Egeria could not be reached (or rejected the credentials) and you chose **Quit** on the connection error screen |
| `403` | Profile creation cancelled or failed |
| `412` / `413` | Error / empty result reloading a newly created profile |
| `416` | Technology types could not be fetched |
| `430` | Incompatible Python or pydantic version |
| `440` | Glossary term lookup error |

The full list is in `RETURN_CODES.md` in the app folder.

## Troubleshooting

**The app exits immediately with code 430.** Your environment has an old pydantic, often because a globally installed `textual` was used. Activate the project's `.venv` and run `my_profile` (or `python -m my_egeria.my_profile`) from there.

**The connection error screen keeps retrying.** The profile could not be retrieved (`402` if you then quit). The red message says why. Check that:
- `EGERIA_PLATFORM_URL` is correct and reachable (VPN and firewall included) – the screen shows the URL being tried;
- the view server named by `EGERIA_VIEW_SERVER` is running;
- `EGERIA_USER` and `EGERIA_USER_PASSWORD` are correct, and the user is allowed to use the view server. If the credentials are the problem, press **Change User** rather than restarting the app.

**Something I added doesn't appear.** Press `ctrl+r` on the main screen. A community added from the User Associations edit screen is not linked to you (see Known Limitations), so it doesn't appear in User Associations until you join it from **Work with Communities**. One made with **Create Community** there, with yourself as a member, appears when you return to the main screen.

**A list says "at least N", or "none found in what Egeria returned".** Egeria sends lists a page at a time, and for most of the lists this app reads it doesn't confirm when it has sent the last page. So when the app can't be sure it has everything, it says so instead of giving a total or saying "none". You will see "(at least 12)" in the heading of a list, a Feedback Log heading of "at least N entries", or, in the feedback on a post, counts like "at least 2 people like this". The rows shown are real. There may just be more. On Egeria 6.3.0 or later, My Network's list can be confirmed complete.

**"Couldn't confirm whether Egeria already holds ... Nothing was created; try again later."** Before creating something that must exist only once (your bookmarks collection, the feedback log, a community, a community's blog) or adding a bookmark or a person to your network, the app asks Egeria whether it already exists. If Egeria's answer is anything other than a clear yes or a clear "not found", the app writes nothing rather than risk a duplicate. Try again; if it keeps happening, check that Egeria is healthy.

**The app quit unexpectedly.** The app only exits by itself in a few cases: a startup problem (codes `403`, `430`; `402` only when you press Quit on the connection error screen), a newly created profile that can't be read back (`412`, or `413` if it comes back empty), a failure fetching technology types or an unexpected result from the Technology Types screen (`415`, `416`), or an error looking up a glossary term (`440`). A failed team lookup is reported as a message instead.

## Known Limitations

As of 2026-11-17, these features are incomplete or don't work as described elsewhere:

- **Communities added from the User Associations edit screen** are not linked to you. The community is created but won't appear in User Associations until you join it from **Work with Communities**. **Create Community** in Work with Communities does link you.
- **Not yet verified against a live Egeria server:** bookmarks, My Collections, subscription links and starting processes. The test server was unavailable when they were added, so they have only been tested against fakes.
- **Work with Communities** has been tried against a live server: listing your communities, finding communities, creating a community (and joining it as part of that), joining and leaving, the members and resources lists, reading and adding blog posts and comments, and liking, rating and commenting on blog posts and resources all work there (as of 2026-11-17). The screens themselves have been rendered against live data, but driven end-to-end only against fakes.
- **Most lists can't be confirmed complete.** Egeria doesn't yet confirm the last page for most of the lists the app reads, so they show "at least" counts and warnings (see [Troubleshooting](#troubleshooting)). This should improve as Egeria's paging fixes reach more of its APIs.
- **A community's members** are the people linked to it or appointed to its roles. A community whose roles have nobody appointed (several of the sample special interest groups) shows no members. If the people in one of its roles can't be read, you may be offered **Join** for a community you already belong to through that role.

## Running the Tests

The test suite is in `tests/micro-tests/my_profile/`. By default it runs against in-memory fakes, and any real network call fails the test:

```bash
pytest tests/micro-tests/my_profile/
```

Set `PYEG_LIVE_EGERIA=1` to run the same tests against a real Egeria server (default `https://localhost:9443`; override with `PYEG_PLATFORM_URL`, `PYEG_SERVER_NAME`, `PYEG_USER_ID`, `PYEG_USER_PWD`). **Live mode writes to the server.** It creates subscriptions and template elements, and may create a profile. See `tests/micro-tests/my_profile/README.md`.

---

## Related Information

- [My Profile Reference Guide](My-Egeria-Doc.md) – architecture, screens and Egeria calls
- [Egeria Project Documentation](https://egeria-project.org)
- [pyegeria Programming Guide](user_programming.md)
- [Dr.Egeria User Manual](dr_egeria_manual.md)

---
License: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/),
Copyright Contributors to the ODPi Egeria project.
