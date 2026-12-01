<!-- SPDX-License-Identifier: CC-BY-4.0 -->
<!-- Copyright Contributors to the ODPi Egeria project. -->

# my_egeria/my_egeria

The My Profile Textual TUI application's package root — see the parent
`my_egeria/README.md` for install/run/configuration instructions.

| Folder/file | Role |
|---|---|
| `my_profile.py` | Production My Profile & Catalog TUI Application (`MyProfileApp` / `MyEgeriaApp`, entry point `uv run my_profile` / `python -m my_egeria.my_profile`). |
| `*Screen.py` / `*Screens.py` | Production Textual screens (Main, Splash, Profile Creation/Edit, Data Shopping, Bookmarks, Network, Teams, Communities, Projects, Feedback, Tech Types, Subscriptions). |
| `*_handler.py` | Domain mixins for bookmarks, communities, projects, CRUD operations, feedback, networks, shopping, team roles, and tech types. |
| `paging_support.py` | Egeria's paging contract for the handlers: paged reads (`read_all`/`PagedRows`), "at least" / "none" wording, and the found / absent / unknown checks made before a write. |
| `my_profile.tcss` | Textual CSS for the app and all its screens. |
| `profile_utils.py` | Profile formatting, Mermaid graph sanitization, data structures, and connection utilities. |
| `serve.py` | Browser-mode serving via `textual-serve` — provides `serve_my_profile`. |
| `RETURN_CODES.md` | Screen callback return code contract reference. |
| `catalog_api_calls.md` | API mapping reference for Egeria catalog calls. |
| `DemoCode/` | Standalone demo scripts and experimental/deprecated code (`Data_Products_Demo`, `Deprecated/`, `Experimental Code/`). |

`DemoCode/` is a scratch/demo area for experimental prototypes — production code lives in `my_egeria/my_egeria/`.
The app's tests are in the repository's `tests/micro-tests/my_profile/`.
