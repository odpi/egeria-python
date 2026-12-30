# AGENTS.md

Machine-specific notes, if present: @~/.claude/egeria-machines.md

## Contributor scope
- This file is for code contributors to `pyegeria` (SDK + CLI), not end users.
- Start with `CONTRIBUTING.md`, then use this as a repo-specific implementation map.
- Always use signed commits.
- 
## Sub-project map (dependency order)
- `pyegeria/`: foundational Python SDK for Egeria; includes transport/auth/config, OMVS clients, and report generation/spec registry.
- `commands/` (`hey_egeria`): CLI + simple textual UI layer that invokes `pyegeria` clients and reporting utilities.
- `md_processing/` + `commands/cat/dr_egeria.py` (Dr.Egeria): markdown language/parser/dispatcher/processors that execute `pyegeria` operations and produce reports.
  - v2 engine (the only engine): `md_processing/v2/` — async-first, spec-driven.
- Explicit dependency flow:
  - `pyegeria` -> `commands/` (`hey_egeria`)
  - `pyegeria` -> `md_processing/` + `commands/cat/dr_egeria.py` (Dr.Egeria)
  - `pyegeria` -> `my_egeria/` (My Profile TUI)
- Change impact (`pyegeria/`): SDK API, config, report formatting/spec changes can break both `hey_egeria` and Dr.Egeria flows.
- Change impact (`commands/`): CLI/TUI argument and output behavior changes must remain compatible with existing command names and snake_case params.
- Change impact (`md_processing/`): markdown attribute/routing changes must stay aligned with `md_processing/data/compact_commands` and generated report specs.

## Architecture map (read before edits)
- `pyegeria/core/_base_platform_client.py` → `_base_server_client.py` → `_server_client.py`: layered transport/auth/GUID-resolution stack used by all OMVS clients.
  - **httpx session** (`_base_platform_client.py`): `AsyncClient` is created with `keepalive_expiry=20 s`, `connect` timeout 10 s, and pool limits (`max_connections=10`, `max_keepalive_connections=5`). These settings are load-bearing for long-running sessions behind reverse proxies — do not remove them.
  - **401 auto-refresh**: `_async_make_request` checks for a 401/403 before calling `raise_for_status()` and, if `token_src == "Egeria"`, calls `_async_refresh_egeria_bearer_token()` and retries once (`_retrying=True` guards against loops). Externally-supplied tokens (via `set_bearer_token`) are not auto-refreshed.
  - **Sync wrappers use `run_sync`** (`pyegeria/core/async_runner.py`, ISSUE-168): with no loop running it uses a per-thread persistent loop; inside a running loop it runs the coroutine on the `pyegeria-sync-runner` background thread and blocks. So sync methods work in Jupyter and async apps without `nest_asyncio` (which pyegeria no longer applies; it breaks asyncio on Python 3.14). Never use `asyncio.run` or `get_event_loop().run_until_complete` in library code; `tests/micro-tests/test_async_runner.py` enforces this.
  - **The httpx session is per thread and per loop**: the `session` property opens a new `AsyncClient` when the calling thread's running loop changes, unless a session was set explicitly (pinned).
  - **`__exit__` is async-aware**: uses `run_sync(self.session.aclose())` — `aclose()` is a coroutine and must be awaited. Never revert to a bare `self.session.aclose()` call.
  - **Async context rule**: inside coroutines and async routes, `await client._async_*` (including `_async_create_egeria_bearer_token()` and `_async_close_session()`). The sync forms work there but block the event loop until Egeria answers.
- `pyegeria/core/config.py`: Pydantic-settings–based config; precedence = explicit args > OS env > `.env` > `config.json` > defaults.
- `pyegeria/egeria_tech_client.py`: lazy facade (`__getattr__`) across OMVS subclients; token propagation happens via `set_bearer_token()`.
- `pyegeria/egeria_client.py` (`Egeria`) / `pyegeria/egeria_cat_client.py` (`EgeriaCat`): additional role-based facades; `EgeriaCat` uses MI over `ProjectManager`, `GlossaryManager`, `AssetCatalog`, `MyProfile`.
- `pyegeria/omvs/*`: service implementations (40+ modules); new API behavior should usually be added here first.
- `pyegeria/models/`: Pydantic models for Egeria API request/response bodies (`models.py`, `collection_models.py`).
- `pyegeria/view/_output_format_models.py`: Pydantic models (`Column`/`Format`/`FormatSet`/`ActionParameter`) backing the report spec registry.
- `pyegeria/view/output_formatter.py` + `pyegeria/view/base_report_formats.py`: materialization/rendering and report spec registry; generated specs live in `base_report_formats.py` under `generated_format_sets` (do not hand-edit), hand-maintained ones under `base_report_specs` (safe to edit). `get_report_registry()` auto-loads an additional CONFIG tier on first call: `pyegeria.report_specs` entry points (pyegeria's own analytic demos load this way) and the user report specs directory; other code registers specs with `register_report_specs()`. `PYEGERIA_REPORT_SPEC_MODULES`, `PYEGERIA_REPORT_FORMATS_*`, config.json's list and the `trellis.*` alias groups were removed in 6.2.19 (ISSUE-173). Report specs name analytic functions by registered name; a dotted path raises `AnalyticFunctionRefused`.
- `pyegeria/view/format_set_executor.py`: side-effect-free FormatSet runner used by the MCP adapter and the `ViewProcessor` in Dr.Egeria; also runs `ActionParameter.analytic_function` (the `extra_find` path) and wraps its result as a `SERIES`/`BAR`/`PIE` Vega-Lite chart when requested.
- `pyegeria/view/analytic_registry.py` + `pyegeria/view/analytic_demo_specs.py`: catalog of analytic functions (`extra_find` targets) and one real demo `FormatSet` per function. A report spec may only name a registered function or a module under `PYEGERIA_ANALYTIC_MODULE_PREFIXES` (ISSUE-169); packages register through the `pyegeria.analytics` entry-point group (ISSUE-172).
- `pyegeria/view/_output_dashboard_sheet_models.py`: `DashboardSheet`/`Placement` — local (pre-Egeria-native) model for user-authored dashboards; built via `md_processing/v2/dashboard_sheet.py`'s processors (`Create Dashboard Sheet`, `Link Report to Dashboard Sheet`, `Add Text on Dashboard Sheet`).
- `pyegeria/core/mcp_server.py` + `pyegeria/core/mcp_adapter.py`: MCP server entry point and its thin adapter helpers (`list_reports`, `describe_report`, `run_report`, `run_find_report_specs`); keep adapter logic in `mcp_adapter.py`, server wiring in `mcp_server.py`.
- `commands/cli/*`: `hey_egeria` command groups and TUI entrypoints over SDK operations.
- `md_processing/` + `commands/cat/dr_egeria.py`: Dr.Egeria v2 parser/dispatcher/processor pipeline over SDK operations; `commands/cat/dr_egeria.py` is the CLI wrapper only.
- `md_processing/v2/extraction.py` (`UniversalExtractor`): identifies DrE command blocks (`## Verb Object`) and their `### Label` attributes; handles horizontal-rule delimiters (`---`, `___`).
- `md_processing/v2/parsing.py`: `AttributeFirstParser.parse()` is asynchronous and utilizes a class-level cache (`_valid_values_cache`) for metadata validation results from Egeria.
- `md_processing/v2/dispatcher.py` (`V2Dispatcher`): routes `DrECommand` objects to `AsyncBaseCommandProcessor` subclasses; uses fuzzy preposition-stripping and dynamic fallback to `CollectionManagerProcessor`/`ProjectProcessor` for registered subtypes.
- `md_processing/v2/processors.py` (`AsyncBaseCommandProcessor`): base class for all v2 processors; standard flow is Parse → Validate → Fetch-As-Is → Action Dispatch.
- `md_processing/v2/rewriters.py` (`CommandRewriter`): invoked by `V2Dispatcher` before the processor fires; rewrites `Create→Update` when the element already exists and `Update→Create` when it is absent.
- `md_processing/md_processing_utils/md_processing_constants.py`: `COLLECTION_SUBTYPES` and `PROJECT_SUBTYPES` lists drive dynamic dispatcher fallback; adding a subtype here enables it automatically. Also defines standardized verb groups: `LINK_VERBS = ("Link", "Attach", "Add", "Detach", "Unlink", "Remove")`, `CREATION_LINK_VERBS`, and `REMOVAL_LINK_VERBS`.

## Contributor workflows
- Dev setup: `uv sync`, activate `.venv`, run tests from repo root.
- Tests are split into three sub-folders: `tests/functional-tests/` (per-OMVS live tests), `tests/scenario-tests/` (lifecycle scenario tests), `tests/micro-tests/` (unit/formatter/MCP tests).
- Default tests are unit/fake; live mode is opt-in via `PYEG_LIVE_EGERIA=1` (the `--live-egeria` CLI flag documented in `tests/micro-tests/conftest_full.py`'s skip messages isn't wired up in the active `conftest.py` and doesn't currently work).
- Pytest markers in `tests/pytest.ini`: `unit`, `integration`, `slow`, `auth`, `format_sets`, `mcp`.
- For command/report schema changes, regenerate and merge specs with `hey_egeria tech gen-report-specs md_processing/data/compact_commands --merge`.
- Validate compatibility by exercising at least one report in `DICT`, `LIST`, and `REPORT` output modes after formatter/spec edits.
- Generate Markdown command templates: `gen_md_cmd_templates` (basic) or `gen_md_cmd_templates --advanced` → outputs to `sample-data/templates/`.
- Generate Dr.Egeria help docs: `gen_dr_help` → writes to configured Egeria Inbox path.
- Validate compact command JSON specs: `validate_compact_specs`.
- Edit compact command JSON (attributes/bundles/commands): `dr_egeria_spec_editor` (one-time `uv sync --extra spec-editor`) — local FastAPI+JS editor at `http://localhost:8420`, writes directly to `md_processing/data/compact_commands/*.json`, review via `git diff`. See `md_processing/data/compact_commands/README.md`. **This is Claude's edit path too, not just a human UI** (confirmed 2026-08-05): make compact-spec changes through this app's REST API (`GET/POST/PUT/DELETE /api/families/{family}/attributes|bundles|commands/{name}`, `POST /api/validate/{family}`) rather than hand-editing the JSON directly. **Tinderbox is retired** (confirmed by the user 2026-08-05, same day) — this repo's compact JSON is the sole system of record now, no mirroring/re-export step needed after an edit.
- Debug Dr.Egeria API calls: `dr_egeria <file> --process --debug` (monkey-patches `_async_make_request` for the duration of the call; auto-restored on exit).
- Dr.Egeria directive shortcuts: `--validate` and `--process` are shorthand for `--directive validate/process`; `--summary-only` suppresses per-command diagnostic output; `--advanced` shows non-Basic attributes. Resolution order: `--process` > `--validate` > `--directive` > default (`"validate"`).
- Async tests: `asyncio_mode = auto` in `tests/pytest.ini` — write `async def test_*` functions without explicit event-loop boilerplate.
- Docstrings: use NumPy/SciPy format; every public OMVS method must have a `Notes` section with a sample JSON body where the wire format is non-obvious.

## Repo conventions that matter in reviews
- Prefer snake_case for new report `Column.key` values even though camelCase is supported.
- For nested Egeria responses with repeated names, use namespaced extractor keys (for example `template_display_name`, `target_display_name`).
- Report specs (FormatSets) are now Pydantic models (`FormatSet`/`Format`/`Column` from `pyegeria/view/_output_format_models.py`); define new specs using these models, not raw dicts.
- Generated report specs follow the `{Type}-DrE-{Basic|Advanced}` naming pattern and carry an optional `family` string (e.g., `"Data Designer"`, `"Governance Officer"`) used for discovery via `report_spec_list(show_family=True)` and `report_specs.filter_by_family(...)`. Display-only server-returned columns (e.g. the ISC mermaid graphs) come from `GENERATED_EXTRA_COLUMNS` in `commands/tech/gen_report_specs.py`, not from the compact spec.
- Mermaid output is normalized by default (`PYEGERIA_NORMALIZE_MERMAID=true`); set to `false` to preserve native Egeria graph syntax for modern renderers.
- Compact command specs in `md_processing/data/compact_commands/` use `attribute_definitions` + `bundles` (single-inheritance via `"inherits"`) + `commands`; drop a new `*.json` file there to add a family — picked up automatically at startup without code changes (see `compact_loader.py` + `parse_compact_export.py`). Control loading via `USE_COMPACT_RESOURCES`/`COMPACT_FAMILIES` in `md_processing_constants.py`.
- After changing a compact spec or a processor, run `python scripts/gen_attributes_not_applied.py` and review the diff of `md_processing/data/attributes_not_applied.json`. It lists the attributes each command offers but doesn't use, so validate and process can warn; `test_attributes_not_applied.py` fails when it is out of date.
- Use `attr_labels` in compact spec attribute definitions to declare user-facing label synonyms that map to the canonical attribute name.
- Link-verb commands use standardized groups from `md_processing_constants.py`; do not hardcode raw verb strings in processors — compare against `LINK_VERBS`, `CREATION_LINK_VERBS`, or `REMOVAL_LINK_VERBS` instead.
- See `High-signal rules` for async-wrapper, snake_case param, and lazy-loading requirements.

## High-signal rules (verbatim)
- [HIGH SIGNAL] New OMVS operations should follow async-core + sync-wrapper pattern (`_async_*` + public sync method); the wrapper calls `run_sync(self._async_*(...))`.
- [HIGH SIGNAL] Keep CLI/report params in snake_case (`page_size`, `start_from`); adapters handle wire camelCase.
- [HIGH SIGNAL] Preserve lazy-loading behavior in facade clients; do not eagerly instantiate all subclients unless clearly justified.
- [HIGH SIGNAL] For config-sensitive changes, respect precedence: explicit args > env vars > `.env` > JSON config > defaults.
- [HIGH SIGNAL] Use the hyphen (`-`) as the default Markdown bullet character for all generated output and documentation to ensure compatibility across editors.
- [HIGH SIGNAL] When changing command attributes, verify both markdown processing (`dr_egeria`) and generated report specs still agree on keys/labels.
- [HIGH SIGNAL] Use the fuzzy-matching preposition stripping rule in `v2/dispatcher.py` to allow natural Markdown headers without adding redundant `alternate_names` to the JSON spec.
- [HIGH SIGNAL] To prevent command mis-mapping, always check that the header verb matches its intended verb group (CREATE, LINK, VIEW) in `find_alternate_names`.
- [HIGH SIGNAL] A new Dr.Egeria command's verb **must** be in `STANDARD_VERBS` (`md_processing/v2/extraction.py`) or it silently fails to parse as a command at all — the block is preserved as raw, untouched text, with no warning and no row in the processing summary, even though `--validate` mode can still render its parsed attributes (a different, non-dispatch code path) and mask the problem. `STANDARD_VERBS` is `{Create, Update, Delete, Link, Attach, Add, Unlink, Detach, Remove, Display, Run, View, Search, Find, Provenance, Validate, Process}` — prefer one of these over inventing a new verb (e.g. use `Add` instead of `Place`); confirmed live 2026-07-30 (`Place Text on Dashboard Sheet` silently no-opped end-to-end, renamed to `Add Text on Dashboard Sheet` to fix). Always run a real `dr_egeria --process` (not just `--validate`) against a new command before declaring it done — see Step 3 of the `dr-egeria-command-sync` skill.
- [HIGH SIGNAL] To add a new collection or project subtype, add it to `COLLECTION_SUBTYPES` or `PROJECT_SUBTYPES` in `md_processing/md_processing_utils/md_processing_constants.py`; the dispatcher will automatically route it to `CollectionManagerProcessor` or `ProjectProcessor` without a new registration.
- [HIGH SIGNAL] New "View" commands need only a report spec (FormatSet) — the `ViewProcessor` auto-routes any `View` verb to the report engine; no custom processor required.
- [HIGH SIGNAL] `Create→Update`/`Update→Create` upsert rewriting happens inline in `AsyncBaseCommandProcessor.execute()` (step 5, `processors.py`), not via the `CommandRewriter` class in `rewriters.py` — that class is instantiated by the dispatcher but its `.rewrite()` method is never called anywhere; it's dead code. Do not re-implement upsert logic inside individual processors, and don't assume `CommandRewriter` is the live path if you go looking for it.
- [HIGH SIGNAL] `dispatch_batch()` runs in **rounds**, not a single pass (added 2026-08-02 to support forward references — a command referencing an element defined *later* in the same file). `V2Dispatcher.prescan_batch_target_qns()` walks the full batch once before execution and records every command's own target name into `context["batch_target_qns"]`; a command whose reference resolves to a name in that set but isn't creatable yet is deferred and retried on the next round rather than failing immediately. `context["planned_elements"]` still exists and is still populated incrementally during execution (unchanged, used for a command's own create-vs-update transition) — `batch_target_qns` is a separate, pre-populated set used only to recognize forward references. See `docs/design/dr_egeria_design_v2.md`'s "Robust Inter-Command Architecture" section for the full mechanism.
- [HIGH SIGNAL] Use the relationship mapping layer in `md_processing/v2/glossary.py` (and similar processors) to bridge user-friendly Markdown aliases (like `ISA`, `HASA`) to canonical Egeria relationship names.
- [HIGH SIGNAL] Three generic sync methods run automatically after every successful Create/Update in `AsyncBaseCommandProcessor.execute()` (`processors.py`, right after `apply_changes()` succeeds) — a new processor gets these for free and should **not** duplicate them: `_sync_zone_membership()` (Zone Membership classification), `_sync_parent_relationship()` (`Parent ID`/`Parent Relationship Type Name` — any Egeria relationship type, via `MetadataExpert`'s generic calls), `_sync_governance_classifications()` (Confidentiality/Confidence/Criticality/Impact — Retention is wired in too but currently fails server-side). All three no-op cleanly when their attribute isn't present on the command.

## Integration constraints before refactors
- Many flows assume a live HTTPS Egeria view server; self-signed localhost behavior is common in this repo.
- Dr. Egeria v2 depends on compact command JSON in `md_processing/data/compact_commands`; routing is data-driven through dispatcher logic.
- Reporting and Dr. Egeria are coupled by design: generated report specs should stay aligned with compact command labels/attributes.
- `pyegeria/core/mcp_server.py` exposes report discovery/run interfaces (`pyegeria-mcp`), so report contract changes affect MCP clients.
- `pyegeria/core/mcp_adapter.py` is the programmatic API layer between `mcp_server.py` and pyegeria internals; keep adapter logic in `mcp_adapter.py` and server wiring in `mcp_server.py` — do not intermingle them.

## Contributor editing guardrails
- Prefer extending existing specs/processors over introducing parallel abstractions.
- Keep CLI compatibility in `commands/` unless migration is explicit and documented.
- Apply the config-precedence and command-attribute alignment requirements from `High-signal rules`.



