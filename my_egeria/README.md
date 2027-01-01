# my_egeria

My Profile, a Textual-based TUI application for Egeria, integrated into the `egeria-python` repository as a `uv` workspace member.

## Features
- Your profile, roles, teams and user identities
- Shop for Data, bookmarks, subscriptions and feedback (comments, ratings)
- Communities, projects and My Network
- Technology types

## Installation
If you have `uv` installed, you can sync the workspace from the root:
```bash
uv sync
```

## Running the app
**My Profile** (`my_egeria/my_profile.py`) is the user profile and catalog TUI app, and the one the Egeria-Workspaces portal serves:
```bash
uv run my_profile            # or: python -m my_egeria.my_profile
```

It runs in a terminal with the defaults below; set `EGERIA_USER` /
`EGERIA_USER_PASSWORD` to sign in as someone else (e.g. `peterprofile`, who has a
populated profile on the quickstart). For browser mode, run
`serve_my_profile` and open `http://localhost:8020` (settings below). In Egeria Workspaces' Quickstart it is already
running, at `https://localhost:8843/my-egeria/`.
Use Python 3.13 — Textual fails on Python 3.14.

## Configuration
The app uses the following environment variables (with defaults):
- `EGERIA_PLATFORM_URL`: URL of the Egeria platform (default: `https://localhost:9443`)
- `EGERIA_VIEW_SERVER`: Name of the view server (default: `qs-view-server`)
- `EGERIA_USER`: Egeria user (default: `garygeeke`)
- `EGERIA_USER_PASSWORD`: Egeria password (default: `secret`)

In browser mode (`serve_my_profile`) these are also read:
- `MY_EGERIA_HOST`: host to listen on (default: `0.0.0.0`)
- `MY_PROFILE_PORT`: port to listen on (default: `8020`)
- `MY_PROFILE_PUBLIC_URL` or `MY_EGERIA_PUBLIC_URL` (optional): the public URL when the app is published behind a reverse proxy
- `MY_EGERIA_HANDOVER_URL` (optional): where a portal redeems the one-time ticket in `?handover=<ticket>`, so that the app opens as the person picked there. Without it, every visitor starts as `EGERIA_USER`
- `MY_EGERIA_SIGN_IN_URL` (optional): the portal's sign-in page, for example `/login`. With it, the app opens only through a handover; anyone else is sent to this page
