# pyegeria (next release, unreleased)

Notes collected on `release/next` for the next release. The version number is set when it's cut. Items that shipped
in 6.2.42 (`NO_PASSWORD`, `AuthoringRefused.answer`, `can_edit`, `used_by`, the per-identity spec cache, the
unique-name read fix, `get_elements` paging, and the `load_egeria_report_specs` deprecation) are in the 6.2.42
notes and are not repeated here. Items that shipped in 6.3.4 (solution boundaries in pyegeria and Dr.Egeria, the
boundary Update fix, the Content Status pointer and the Solution Role template fix) are in the 6.3.4 notes. The
Data File/Folder path Update and the layout survey header (#650) are in the 6.3.9 notes. The layout check, the layout name pattern refusal and the Dr.Egeria
Link properties filter are in the 6.3.10 notes. Layout recognition and the layout numeric-escape refusal are in the 6.3.11
notes. The Lakehouse and BIDS layout corrections, the refusal of a name that two layouts place in one folder, faster layout
reads and My Egeria's linked projects are in the 6.3.17 notes. The list of rules a layout check can't check, and the failed
sign-in fixes, are in the 6.3.18 notes. The eCTD layout, the definition of the layout format, the list of layouts, the layout
publishing fixes and `Only Add Missing` are in the 6.3.19 notes. My Egeria's teams, and the Dr.Egeria command fixes for
Egeria 6.4, are in the 6.3.20 notes. Everything in this file ships in 6.4.0.

## New

- **Folder layouts as Egeria folder layout specifications (model 0583)** (`pyegeria.layout.specification`,
  `pyegeria.layout.publish`, `pyegeria.layout.survey_results`). Egeria's model 0583 moves a layout's rules from a
  `DirectorySchemaType` template to a `DataFolderLayoutSpecification` with `PathSegmentSpecification`s, and its folder
  survey no longer checks a template. The model is merged in Egeria (odpi/egeria #9518, main 38ffceef), so this needs an
  Egeria built from that commit or later; on an older one these functions refuse with words and send nothing. All the
  names are in `pyegeria.core.egeria_layout_names`.
  - `profile_to_specification(profile, extended)` translates a layout profile into the specification graph:
    segments, allowed, required and unchecked folder rules, tokens, data fields and classes, content structures and
    the bases it extends. It carries what the template could not: conditional requirements (`whenAbsent`,
    `whenPresent`), `for_each` (where Egeria judges it as the profile does), name grammars, JSON content checks, open folders and tokens shared across levels.
    What is still not carried is listed by gap number (5, 9, 10 and 11), never guessed.
  - `publish_specification(client, translation, rule_guid=..., bases=...)` writes it through the Data Designer view
    service. A run finds each element by qualified name and updates it, so running it again changes nothing and
    never makes a second copy. Links of the specification's own kinds that the translation no longer has are
    detached. Path segments it no longer has are listed, not deleted.
  - `publish_specification(..., zones=[...])` puts every element the run creates (the specification, segments, data
    fields, data classes and data structures) in those governance zones, through a ZoneMembership classification.
    An empty list is sent as "no zones". Leaving `zones` out (the default) sends no ZoneMembership, as before.
    Elements that are already there are not re-zoned on a re-run; `PublishResult.not_rezoned` counts them.
  - `pyegeria.core.directory_layout.async_read_specification` reads a published specification back in the same
    shape. The template readers stay, for an Egeria without 0583 and for the path names a survey found.
  - `survey_results` reads a folder survey's results: the governing layout (`layoutSpecification`, or
    `layoutStandard` from an older survey), the eight violation types and the broken rule's label, wherever the
    survey put them (a violation's `actionProperties`, a conformance result's `jsonProperties`).
  - A lookup that finds several elements with the same qualified name (Egeria does not keep them unique) stops the
    publish instead of creating one more.
  - **On an Egeria with 0583, the Schema Maker template writes are refused locally** (create and update of a
    directory schema type or path segment, setting a position, linking a segment), with words that point at the
    publisher, because its survey would ignore the template. Reads are unchanged. `profile_to_template` and
    `check_layout` still follow the template model.
  - **Dr.Egeria: Publish Layout Specification and View Layout Specification** (Schema Maker,
    `md_processing/v2/layout_specifications.py`). Publish takes a Layout Profile (a shipped profile id or a profile
    file) and an optional Layout Standard Rule to bind the specification to. It reports the specification's name and
    version, what was created, updated and left unchanged, the path segments the profile no longer has (listed, not
    deleted), and what Egeria does not check for the profile. Running it again writes nothing and says so. View
    reads a published specification by its qualified name, or by Layout Profile and Profile Version. On an Egeria
    with 0583, the refusal of the template commands (Create/Update Directory Schema Type, Create/Update Path
    Segment) now names Publish Layout Specification. Without 0583 they work as before.

- **Dr.Egeria documents can be run at the same time** (#734).

- **Each Dr.Egeria document looks up the items it names for itself.**

- **A blank classification heading leaves the existing value unchanged.**

- **Line and area charts keep the order of the data** (`generate_vega_line_chart`, `generate_vega_area_chart`). Labels
  such as month names were sorted by letter, and the line joined the points in that order.

- **One list of layouts** (`pyegeria.layout.listing.list_layouts`). It joins the layouts in files, shipped or your own,
  with the ones published in Egeria that you pass in. Each entry says what the layout is for, where it comes from,
  whether it checks folders or only recognises them, and which versions are published.

- **Paging: one version gate per upstream fix, with odpi/egeria #9454 added** (`pyegeria.core.paging`). The gate
  used to know one fix (#9453, the find paths). It now holds a table, `FIXES`, with each fix's SNAPSHOT build
  cutoff, the first release carrying it, and whether later lines' SNAPSHOTs carry it. `METHOD_NEEDS` says which
  fixes each read needs, and a read is trusted only on a platform carrying all of them. `platform_fixes(client)`
  / `async_platform_fixes` return the set of fixes a platform carries, from one `/api/about` read per platform,
  cached as before. `platform_promoted` and `gate_from_about` keep working as before, meaning "carries #9453".
  `PYEGERIA_TRUSTED_END=off` still turns every fix off, and there is still no "force on".
  - **#9454** (970092b9) makes `get_relationships` and `get_related_elements` send `[]` for a filtered page and
    null only at the end. On a platform carrying it (a 6.3-SNAPSHOT built at or after 2026-11-15T07:26Z, or any
    later line's SNAPSHOT), both reads are now trusted, so their results can be confirmed complete. Releases from
    6.3.0 on are trusted too: the Egeria V6.3 tag (a81af02c) carries 970092b9, and #9453 (2a27dad5) as well.
  - **Without #9454**, `get_relationships` stays NULL_NOT_END: "at least N", never a total. Its async name,
    `_async_get_relationships` (what report specs page under), is now NULL_NOT_END too. It wasn't before, but it
    is the same server call. `get_related_elements` keeps today's paging there.
  - The saved-query delete and the dashboard-sheet link reads now pass their client, so they can be confirmed
    complete on a #9454 platform. With no change to them, `used_by` and My Egeria's network list can too.
  - **On Egeria 6.3, counts from type-specific searches (for example `find_data_assets`) can be incomplete and are
    reported as "at least N".** `get_relationships`, `get_related_elements` and the `find_metadata_elements` family
    (by type, by name, by property value) report their end. Their totals count only what Egeria lets the caller see:
    elements in zones the caller can't read are left out on every path; elements anchored to a Promise are left out
    unless the request asks for lineage (`pyegeria.lineage_visible()`).

- **Limit Result by Status is a list of element statuses, with three lifecycle filters beside it** (Dr.Egeria Create
  Report / View Report, the report-spec executor).
  - Limit Result by Status is a Simple List of Egeria's element statuses (UNKNOWN, ACTIVE, INVALID, DELETED, OTHER),
    default ACTIVE, checked before sending. A lifecycle value such as DRAFT is dropped with a warning that points at
    the new filters, instead of reaching Egeria as a 400. Older forms (`['ACTIVE']`, JSON lists) still parse.
  - New attributes Limit Result by Content Status, Limit Result by Deployment Status and Limit Result by Activity
    Status, valued from Egeria's ContentStatus, DeploymentStatus and ActivityStatus. They are sent only by find
    methods that take `content_status_list` / `deployment_status_list` / `activity_status_list`
    (`format_set_executor.LIFECYCLE_FILTERS`); elsewhere they are dropped with an `UnknownFilterWarning`.
  - The attribute table marks a dropped value with "⚠️ Warning".
- **`defaultValueOverride` is sent when the target type declares it** (PY-4). Before, pyegeria withheld it and
  reported "not applied".
- **Dr.Egeria Project Scope maps to `ProjectProperties.scope`** (PY-5 / EG-14).

- **A layout for drug submissions (eCTD)**, `ectd-submission`: the top-level folders and files of eCTD 3.2.2 submissions.
  Checks names only. It does not open files, compare checksums or validate a submission. Names inside the modules aren't
  checked either. Published to a test Egeria, its folder check gave the same findings as pyegeria on two small made-up
  applications. Based on the ICH eCTD Specification, copyright ICH; ICH doesn't endorse it.

- **A published layout now says what it is.** The description Egeria shows starts with the layout's own description, then
  what it was translated from. Publishing a layout again rewrites its text in Egeria, also for a layout it extends that is
  published with it. If you may not change that one, publishing stops.
- **A required folder is published as a folder** when the layout has a `path_grammar` item for it, also when no
  `allowed_only` item lists it. Before, it was published as a file, and Egeria reported the folder as missing. Any other
  required name that isn't listed is still checked as a file, and the description now names it ("Checked as files").

- **My Egeria: project leaders can run their projects (#689, Peter Coldicott).** A project's leaders (members whose
  assignment is Leader or ProjectManager, directly or through a role) can now, from the project screen: see its full
  details; edit it; record progress, which also posts a note to the project's blog; add, change and remove members
  (a project always keeps a leader); create and manage the project's own roles; and delete the project, after typing
  its name. Deleting a project also deletes what is anchored to it (its blog, comments and roles). Other members see
  the project as before. `docs/my_egeria_manual.md` has the keys.

- **My Egeria: a blog and comments on teams (#724, Peter Coldicott).** The Team screen shows the team's 20 newest blog
  posts and the comments on the team, as projects already do. Anyone can read, post, comment and give feedback on a
  post; `ctrl+n` adds a post or a comment when that list is selected. Deleting a team says how many posts go with it.
- **My Profile: work with communities directly (#601, Peter Coldicott).**
  - Press `Enter` on a community in the main screen's User Associations to open it.
  - **Find Community** on the Other Functions menu opens the Communities screen ready to search.
  - A community now shows its **resources**: what it lists with `ResourceList`, and what is `ScopedBy` it.
  - If you aren't a member, the community screen offers **Join Community** (Contributor or Observer).
  - Blog posts and resources have a **feedback** screen: like/unlike, a 1–5 star rating with an optional review
    (one per person; rating again replaces it), and comments.
  - The main screen reloads after you join, leave or create-and-join a community.
  - Feedback reads use the same paging rules as the rest of My Profile: counts say "at least N" unless Egeria
    confirms the end.
  - See `docs/my_egeria_manual.md` and `docs/My-Egeria-Doc.md`.

- **A report column can show related information** (PY-53, `Column.source`). `class:<Classification>[.<property>]`
  shows a classification property (`class:Branch.scope`; `class:Campaign,Task` lists every one present),
  `rel:<end>.<property>` a property of the relationship (`rel:projectTargets.label`), and `of:<end>.<attribute>` an
  attribute of the related element. A relationship column and an element column of one end line up by position, a
  related element without the value shows "—" in its place; when none has it, the cell is blank (never "None"). The validator refuses an unknown classification,
  end or property. New in Projects (Project Kind, covering all six project-kind classifications; Target Labels) and the new File-Folders spec (Branch).
- **A report spec can say it needs Egeria 6.4** (PY-49, annotation `min_egeria_version`). Run against an older
  platform, it stops before sending anything, with "needs Egeria 6.4". Decisions and Data Values use it.
- **New Platform-Report spec** (PY-49). `get_platform_report(..., output_format="DICT")` now shows the platform's URL,
  origin, start time, build and public properties and the servers it hosts, each as "name (STATUS)". The Platforms
  spec keeps only what the platform element carries.
- **Catalog-Target shows the CatalogTarget relationship** (PY-53). Its columns come from the relationship of the
  connector you asked about (catalog target name, metadata collection and source, connection name, permitted
  synchronization, delete method, templates, configuration properties), and the target's own name and type come
  from the target. The spec runs `get_catalog_targets`, which needs the integration connector's GUID and is now on
  the report-spec allowlist.

- **Two new links between glossary terms: `MoreDetail` and `FollowOn`** (Dr.Egeria `Link Term-Term Relationship`).
  The order of the terms matters. `MoreDetail`: Term 1 is the summary term and Term 2 goes deeper. `FollowOn`: Term 1
  introduces the subject and Term 2 is where to learn more. They need Egeria 6.4 with odpi/egeria #9515; an earlier
  version refuses them, and the command is reported as failed.
- **Add or remove one user in one security list** (`SecurityOfficer.add_user_to_security_list` and
  `remove_user_from_security_list`, with async versions). They change one security role or group and leave the rest of
  the account alone, the password included. They need Egeria 6.4 with odpi/egeria #9513; an earlier version refuses
  them.
- **`set_user_account` behaves differently on Egeria 6.4 with odpi/egeria #9513**, and its help now says how. The
  `securityRoles` or `securityGroups` you send is now the complete list the user should have: any direct membership
  missing from it is removed. Earlier versions only add. To add one group, use `add_user_to_security_list`. A password,
  role list or group list left out of the request is now kept.
- **The thirteen generic creates send the Qualified Name and other details you write** (Dr.Egeria `Create Software
  Server Element`, `Create Data Store Element` and so on). A written Qualified Name used to be dropped, so the new
  element had the name its template makes and later commands couldn't find it. Category, Identifier, URL, Additional
  Properties, Status and the new Deployed Implementation Type attribute are sent too. A document that writes none of
  these sends what it did before.
  - **Running a document again:** an element made by an earlier version has its template's name. It is updated and
    keeps that name, with a warning that shows both. With a Qualified Name written, an element that only has the same
    display name is no longer updated; a new one is created.
  - Updating one of these elements, or running its Create again, no longer resets its Deployed Implementation Type, status
    or (for a server) Identifier to the template's own values. Merge Update False still does.
  - If the element is found but can't be read, the command stops instead of creating another.
    An element that was deleted is created again, also in a program that has been running since before that.
    A Create whose lookup fails now stops too.
  - The endpoint, connection and capability made with the element keep names made from its Server Name or Display Name.
  - **Deep Copy** is new on the eight of these commands that have a Network Address. False makes the element alone,
    without an endpoint, connection or capability, and Network Address is then not required.
  - The generated reports for these elements have a Deployed Implementation Type column. The same column for Embedded
    Process, Report, Dashboard and Saved Query was always blank and now shows its value.
  - In pyegeria, `create_element_from_generic_template` takes `replacement_properties` and `deep_copy`, and
    `update_element_from_template` and `update_element_from_generic_template` take `properties`.
- **Dictionary names are shown as they are stored** in the documents Dr.Egeria writes back (output formats MD and FORM).
  A name in Additional Properties such as `checkRound` was shown as `Check Round`, so using that table in a command
  added a second name beside the first. Reports still show titles.
- **Five type-specific commands now recognise their own elements**: Secrets Store, Folder, UC Catalog, UC Table and UC
  Volume. They expected an element type that Egeria's templates don't make, so an Update was refused and running the
  Create again didn't update the element.
- **The twelve type-specific creates send the details you write** (Dr.Egeria `Create Kafka Server Element`, `Create Folder
  Element`, `Create UC Table Element` and so on): Category, Identifier, URL, Additional Properties, Status and any other
  attribute the element's type has. They used to be reported as not applied. A document that writes none of these sends
  the same create request as before.
  - The three servers (Kafka, Postgres and UC Server) take a written Qualified Name, by the same rules as the generic
    creates. The other nine report it as not applied: Egeria's cataloguing finds these elements by the standard name
    their template makes, so another name could lead to a second copy.
  - **Running a document again:** those nine are found by GUID or by that standard name, which holds the path, or the
    server, catalog and schema. An element that only has the same short name is left alone, and a new one is created. An
    element whose standard name an earlier Egeria made differently is not found that way: give its GUID or its
    Qualified Name.
  - An Update, or running a Create again, keeps the element's own Additional Properties, Deployed Implementation Type,
    status, Identifier, Resource Name and Namespace Path when they aren't written. Merge Update False, which these
    commands now follow, takes the template's values.
  - In pyegeria, each `create_..._element_from_template` method for these takes `replacement_properties`.
- **An Update uses only the most exact identifier you write** (the thirteen generic-template Updates, such as Dr.Egeria
  `Update Software Server Element`, and the Update form of the twelve type-specific commands).
  - The order is GUID, else Qualified Name, else the name (the type-specific ones use the path, for files and folders,
    and never the name). Before, a Qualified Name or GUID that wasn't found fell back to the name, so a typing mistake
    could update a different element.
  - **A document that used to work can now stop with an error.** If no element has the GUID or Qualified Name written,
    the command says what it looked for and sends nothing. Correct the value, or remove it to find the element by name.
  - If a GUID and a Qualified Name are both written and belong to different elements, the command stops. If no element
    has the name, the GUID's element is updated and keeps its own name, with a warning.
- **`Setup Valid Metadata Value` can add only what is missing** (Dr.Egeria). With `Only Add Missing` set to `true`, a value that is
  already set up is left exactly as it is, a deprecated one included, and reported as "Already there, left as it is".
  Without it the command replaces the value, as before. Use it in documents that are loaded again and again. If Egeria
  can't say whether a value is there, nothing is written for it. A document that relies on this option needs this release:
  an older one may ignore it and replace the values.

- **The layout format has a definition** (`pyegeria/layout/layout-profile-1.json`, a JSON Schema) and a reference page made
  from it, [The layout format](../layout-format.md). It covers the parts you write to check a folder tree: the header,
  `path_grammar`, `required` and `allowed_only`. An editor that supports YAML schemas can use it to mark mistakes as you
  type. How layouts load hasn't changed, and pyegeria still finds mistakes that the definition can't.

## Planned for a release after 6.4

- **No default password, and no built-in identity outside a named demo profile.** A release after 6.4 drops the quickstart
  defaults (`erinoverview` / `secret`): a client gets credentials only from its arguments, the environment,
  config.json, or a demo profile named explicitly.
  - **The command-line tools lose their demo-password fallback.** Until then, `hey_egeria` and the other CLIs read the
    password only from `--password` / `--user_pass` and the `EGERIA_USER_PASSWORD` environment variable, and fall back
    to the QuickStart demo password otherwise. They don't read `config.json` or `.env` for it, so a password set only
    there isn't used. After that they read it the same way as the library, and a command with no password set fails with
    "No password to sign in to Egeria…". **Set the `EGERIA_USER_PASSWORD` environment variable now**: see
    [Setting your Egeria password](../setting-your-egeria-password.md).


## Changed

- **No built-in password or admin credential in the library, from this release** (PY-33, PY-35; 6.3.0 still had the
  demo-password fallback). `resolve_egeria_credentials` no longer
  falls back to a built-in password, and the library's `ADMIN_USER` / `ADMIN_PASSWORD` reads and its settings model
  have no literal defaults either. With no password set, `create_egeria_bearer_token` raises
  `PyegeriaInvalidParameterException` ("No password to sign in to Egeria as '<user>' …") before any request is sent.
  **A behaviour change:** before, the request went to Egeria and came back as a 401, so code that catches that 401 for
  a missing password should catch the new exception. The CLIs keep their demo-password fallback in 6.4 (above).
  See [Setting your Egeria password](../setting-your-egeria-password.md).
- `md_processing/md_processing_utils/properties_class_fields.py` is now regenerated from Egeria c61bad65.
- `ProjectProperties` gains `scope`; 25 SchemaType-family classes drop `queries`, matching #9448's `SchemaTypeProperties`
  change.
- Dr.Egeria and authoring validation now follow Egeria 6.3's type system, so a `queries` attribute or column is no
  longer sent or accepted.
- **MCP report runs page to their max rows and say their count** (PY-17; the MCP part of PY-16). Today these are
  the `run_report` tool, `mcp_adapter.run_report` and `_execute_egeria_call_blocking`. A list format is paged up to
  the caller's `page_size`, else `MCP_MAX_ROWS` (100), as `preview` is, so a filtered first page doesn't read as
  "nothing". The result is otherwise unchanged and gains `count`.
- **`result_count(result)`** (`pyegeria.view.format_set_executor`) gives `{"count", "count_text", "complete",
  "end", "reason"}` for a find run's result. `count_text` is "N" only when the end is confirmed; otherwise it is
  "at least N", and `reason` says why. For a result that isn't a counted find (an analytic, a chart, text) it gives
  None. Use it to show a count, rather than reading `end` yourself.


- **Content status: four finds now return every status by default** (PY-27). `find_data_assets`,
  `get_data_assets_by_category`, `find_authored_elements` and `find_authored_elements_by_category` used to limit
  results to content status ACTIVE, which hid every element created without a content status (Egeria stores none
  for those; on a demo server, 2026-11-17, 1,246 of 3,937 data assets). They now send no content-status filter, so Egeria
  returns elements of any status, including those with none and DRAFT, DEPRECATED and REJECTED ones. **To get the
  previous result, pass `content_status_list=["ACTIVE"]`.** A list you pass is sent unchanged.
- **A by-name or by-type lookup refuses a missing name** (PY-63). A `None`, `""` or `"*"` name or key is refused
  before anything is sent, with "<call> needs a name; use <find> to list all", because the Egeria 6.4 by-name and by-type
  endpoints refuse it (each one checked answered HTTP 400; "*" there is an exact match). `hey_egeria ... deployed-servers` now
  defaults to `View Server` instead of `*`.
- **An `of:` report column is checked against the entity type at its relationship end** (PY-61). The validator used to
  accept `of:<list>.<attribute>` if any entity type had the attribute; it now checks the entity type(s) at that end of the
  relationship and their supertypes, both from the 6.4 typedefs, and refuses a wrong-end attribute naming the relationship,
  the end, its type and the attribute. A list whose end type is not in the tables is checked loosely and gets a warning.
- **A preview asks Egeria only for the rows it shows** (PY-19). A report run with `page_to=N` made its requests
  for `min(N, 100)` rows, not always 100, so it reads at most one page past `N`. Paging is
  unchanged otherwise: a short or empty page does not end the read, only Egeria's null does, and a run that stopped at
  `N` still says so ("stopped at the N rows asked for; there may be more"). Full reads are untouched.
- **`find_digital_product_catalogs` lists catalogs** (PY-71). It sent no type filter and so listed every Collection
  (a live `find("*")` returned Agreements). It now asks for `DigitalProductCatalog` unless you pass
  `metadata_element_subtypes`, and it and `get_digital_product_catalogs_by_name` format `output_format="DICT"`, `"MD"` and
  the others (they had no output generator and raised `TypeError`).
- **Unity Catalog report specs take the caller's search and show real columns** (PY-56). The UC-Catalog-Element specs
  no longer pin the search to "Unity Catalog Catalog::": the prefix is a `qualified_name_prefix` constraint
  (`find_elements_by_property_value(..., qualified_name_prefix=...)`) ANDed with the search string you pass. The six
  UC-*-Element specs no longer list the create-from-template inputs (`uc_catalog`, `uc_schema`, `uc_table`, `host_url`,
  `port`, `network_address` ...), which are not properties of the element found and were always blank.
- **29 by-name helpers answer "everything" with their find** (PY-64). `get_<x>_by_name("*")` (or no name) runs
  `find_<x>("*")` where a live check on Egeria 6.4 showed both return the same element type and shape and have the
  same `output_format` and `report_spec` defaults: note logs, search keywords, actor profiles, roles, user identities,
  contribution records, perspectives, contact details, assets, software capabilities, collections, glossaries,
  communities, locations, subject areas, business capabilities, valid value definitions, statements of applicability,
  connections, connector types, endpoints, data structures, data fields, data value specifications, external
  references, external identifiers, governance definitions, schema attributes and design patterns. The rest keep the
  PY-63 refusal (their find returned nothing, timed out, differs in defaults, or was not proven).
  When `*` is routed to a find, the find's `page_size` (100) applies unless you pass one; the helpers' own default
  is 0 (or 500 for design patterns). A real name given as `filter_string=` or another name keyword is never routed.
- **Egeria 400 errors are not labelled server errors** (PY-58). A request Egeria refuses (HTTP 400) raises
  `PyegeriaBadRequestException`, a `PyegeriaInvalidParameterException` (and still a `PyegeriaAPIException`), with
  Egeria's own message and message id, instead of "SERVER_ERROR_500". `get_platforms_by_name("*")` returns the
  platforms of the default type ("OMAG Server Platform").
- **Generated report specs show only columns a find can fill, and lead with name, qualified name and guid**
  (PY-49, PY-62). Columns that no find ever filled are gone (about 1,500 of 8,600), the file inputs of the Secrets
  Store Element spec among them (PY-57); every generated spec shows display name, qualified name and guid where its
  type has them (34 specs gained columns). The Unity Catalog specs now target real types (Namespace, SoftwareServer,
  DeployedDatabaseSchema, ...).
- **The Subscription Type spec is removed** (PY-49): Egeria has no such type. The hand-written
  specs were checked against the 6.4 type tables. The 30 columns that no type defines (values that come straight from a
  runtime, registry or type-definition response, such as registered-service and severity-definition fields) could not be
  checked that way, and were left as written.
- **The registered-service "URL Marker" column fills** (PY-49): it read the wrong key and was always empty.


- **Data Scope carries every field Egeria 6.4 defines, and Description is removed from it** (PY-25).
  **Behaviour change:** `Classify Data Scope` and `Update Data Scope` no longer have a **Description** attribute.
  It was sent as `additionalProperties` (a text into a map) and Data Scope has no description, so it never worked;
  use **Additional Properties** for key/value pairs. The commands now take the collection, validity and coverage start
  and end times, **Min/Max Longitude, Latitude and Height**, **Scope Elements**, Effective From and To, and Extended
  Properties, and send each under its Egeria name. **The six bounds must be numbers** (`-10.5`, `35`): text that isn't
  a number is refused before anything is sent, and they go to Egeria as numbers. `Create Data Lens` gains the same
  validity and coverage periods and sends its bounds as numbers too.
- **A failed read is not "none"** (PY-22). **Behaviour changes:** initiating a survey, with no action target name
  given, now stops with "the action targets of survey X could not be read ... pass action_target_name" when it cannot
  read them from the survey type (it used to guess `serverToSurvey`); and `karma_leaderboard` returns `None`
  (unknown), not `[]`, when it could not read every contribution record, so a caller shows "couldn't be read" rather
  than "no contributors". `[]` now means the records were read in full and nobody qualifies.
- **Exceptions say when Egeria hid the element** (PY-24). `PyegeriaException.not_visible` is True when Egeria refused
  a read because the element is hidden from the caller (`OMAG-REPOSITORY-HANDLER-400-010`,
  `OPEN-METADATA-SECURITY-403-007`, `OPEN-METADATA-SECURITY-403-020`), and the API, bad-request and not-found
  exceptions carry `egeria_message_id`, as the unauthorized one already did.
- **Reading a search keyword by GUID works** (PY-28). `get_search_keyword_by_guid` posts to
  `.../search-keywords/{guid}/retrieve`; the old path answered 404.
- **`class:` report columns match a classification's subtypes** (PY-59). `class:PolicyManagementPoint` also fills from a
  PolicyEnforcementPoint, `class:ProjectKind` from a Campaign, Task, Experiment, GlossaryProject or GovernanceProject,
  and so on (23 classifications have supertypes). The supertypes come from the 6.4 typedefs
  (`CLASSIFICATION_SUPERTYPES`); a supertype does not fill a subtype column.
- **Governance-level columns show the level name** (PY-60). Confidentiality, Confidence, Criticality, Impact and
  Retention classification columns read e.g. "Confidential", "Authoritative", "High", "Regulated Lifetime" instead of 2, 3, 3, 5.
  DICT and JSON keep the integer; a number outside the enum shows as "7 (unknown level)", and a missing property stays
  blank.
- **Status attributes offer all five element statuses** (PY-68). The Dr.Egeria `Status` attribute looked up the valid
  metadata property `Status`, whose valid-value set in Egeria holds no values, so the templates listed none. It now looks up `status`
  and the templates offer ACTIVE, DELETED, INVALID, OTHER and UNKNOWN.
- **The spec-cache says "not effective for this read"** (PY-70). When Egeria answers OMAG-REPOSITORY-HANDLER-400-010 for a
  pinned spec, the entry is still dropped from the cache, but its reason no longer says the element is gone or "no longer visible". `karma_leaderboard` is declared to
  return `list[dict] | None` (None when its find failed).
- **`hey_egeria ... deployed-servers` is one command** (PY-66). It was registered twice and the second silently replaced
  the first.

## Fixes

- **Publishing a layout refuses a rule that Egeria would never have checked.** A layout profile can extend another and add an
  `allowed_only` rule inside a folder that the other one describes. Egeria can't check such a rule, and
  `profile_to_specification` left it out with nothing said, so Egeria reported files that the rule allows. It is now refused,
  as a `required` rule there already was. The message names both profiles, the rule and the folder pattern, and says what to
  do: write one layout. pyegeria and Resource Explorer still check the rule. A rule about a copy of the other profile's folder
  pattern, which no check can use, is refused too. No shipped profile is affected.

- **A layout's `match_of` is listed as not carried.** Egeria can't check that each folder of one pattern has a partner of
  another, and `profile_to_specification` left the rule out with nothing said. The preview and the published description now
  say it. Of the shipped layouts only `fea-sweep` uses it, so its list has one more entry. What Egeria checks is the same.
  Publishing `fea-sweep` again updates the description of a copy that is already published.

- **A layout with the short form of `extensions` can be published.** `extensions: [".csv"]` in a file name pattern passed the
  check, but publishing it failed with `'list' object has no attribute 'get'`. It now gives the same specification as
  `extensions: {default: [".csv"], by_suffix: {}}`.

- **Folder layout specifications number positions from 1.** Egeria reads a position of 0 as "no position set", and
  its folder survey sorts those last. `profile_to_specification` started a name's token positions at 0, and
  `publish_specification` started a content structure's field positions at 0. Both now start at 1
  (`pyegeria.layout.specification.FIRST_POSITION`), as Dr.Egeria's Create Path Segment already required.

- **The Dr.Egeria command `Create Subscription Type` is back.** 6.3.3 removed it together with its report spec, because
  Egeria has no type of that name. The command never made an element of that type: it adds a one-time, periodic or
  ongoing-update way to subscribe to a digital product. Without it, documents that use it failed with "No processor
  registered for 'Create Subscription Type'". It works as it did in 6.3.2, the interval's old label `Subscription
  Notification Interval` included. The report spec stays removed. If a digital product or a monitored resource isn't
  found, the result names it and nothing is sent.

- **Authoring validation is strict** (PY-15). A spec's find method must return its target type (or a super type),
  and every column key must be an attribute of the target type, a key the output formatter derives, a documented
  related-element or annotation field, or (for a generated -DrE- spec) a Dr.Egeria command attribute. An unknown
  key is refused by name. The old loose check remains only as `validate(..., legacy=True)`, with a warning per key.
- **Activity Status offers FOR_INFO** (PY-21). The generated Dr.Egeria `activity_status` columns (Meeting, Note, Review,
  ToDo ...) listed 13 of Egeria's 14 ActivityStatus values; FOR_INFO is now offered after PAUSED.
- **`start_at_end` reaches Egeria** (PY-23). pyegeria sent `startAtEnd`; the query parameter is `startingAtEnd`, so Egeria
  ignored it. The related-element finds now send `startingAtEnd`.
- **A failed valid-values lookup is not "no valid values"** (PY-67). `get_valid_metadata_values` raises when Egeria
  cannot be asked, and is never cached as empty; `[]` means Egeria answered with none. Offline `generate_dr_help` and
  template output says "valid values not read (no Egeria connection)" or "(Egeria lookup failed: <Type>)" instead of
  dropping the line, and a failed sign-in counts as no connection.
- **Classification commands send Effective From, Effective To and Extended Properties** (PY-69). Every Dr.Egeria
  classification command except Classify and Update Data Scope (already fixed by PY-25) sent only its own fields and dropped these three.
- **Generated report specs carry fresh data** (PY-54). `md_processing/data/generated_format_sets.json` was regenerated
  by `refresh_specs --merge-reports` (it had stale target types and `glossary_term` keys); nothing reads it at runtime.
- **Related-information report columns are settled** (PY-55). The actor list (Contacts) and note log name columns
  (Journal Entry) are `of:` source columns filled from the real relationship lists, and the folder names column on
  `find_glossaries` is client-derived; the old helpers that ran actor names together and cut the last two characters of
  note log names are no longer needed.
- **The deployment-status fallback matches Egeria** (PY-21). It offered `REJECTED_FOR_DEPLOYMENT`; Egeria's value is
  `REJECTED`.
- **Dr.Egeria Certification and License send the right fields** (PY-43, PY-50). Link and Update send `coverageStart` /
  `coverageEnd` (they sent `startDate` / `endDate`, which Egeria dropped). Link and Update Certification refuse
  Entitlements, Obligations and Restrictions with words naming the Certification Type, where they belong, instead of
  dropping them silently, and the command templates no longer offer them.
- **A Dr.Egeria command that needs Egeria 6.4 fails on an older platform** (PY-48). It was reported as a pass with
  nothing written. The runner now counts only `success`, `deferred` and `read` as succeeded; any other status, or none,
  is a failure with the status in the words.
- **`add_search_keyword_to_element` creates a keyword with its text** (PY-41). It sent `keyword`, which Egeria ignores;
  it now sends `displayName` (and the description, if given). `FindPropertyNames` sends `metadataElementTypeName`
  (PY-44), so the relationship type is applied.
- **Markdown output no longer prints "None" for an unset property** (PY-39). In FORM and MD the heading stays and the
  body is blank; in REPORT and MERMAID the property is left out.
- **The `start_date` / `planned_end_date` rename warning is shown** (PY-42): it is a `FutureWarning`, not a
  `DeprecationWarning` that Python hides outside `__main__`.
- **Dr.Egeria accepts every key a Properties class reads** (PY-45, PY-46). The properties table follows public
  setters through the whole superclass chain (for example `ResourceList`'s `resourceUse` and `label`, and the query
  options of `FindPropertyNames`), and strict validation checks a spec's columns against the Egeria type name
  (`License Type` is `LicenseType`).
- **`validate_compact_specs` reports 0 errors, and a regeneration is stable** (PY-51, PY-52). It accepts the Egeria 6.4
  type names, `generated_format_sets.json` leaves out empty optional fields and is current, and a template generated
  with no Egeria connection says "valid values not read" instead of dropping the line.
- **Two unparsable deprecated scripts are removed** (PY-36); a test parses every file under `commands/`.
- **My Egeria: text in square brackets is shown as typed**, in names, posts, comments and messages on every screen.
- **My Egeria: fewer "at least" pop-ups (#724, Peter Coldicott).** When Egeria doesn't confirm the end of a blog or a
  comments list, the list's heading says so. The pop-up stays when the read stopped early, so some may be missing.
- **My Egeria: the same for every other list (Peter Coldicott).** Searches, My Network, bookmarks, subscriptions, My
  Collections and the feedback log now show "at least" in the heading too, with a pop-up only if the read stopped early.
- **My Egeria: Shop for Data shows what is inside each item (Peter Coldicott).** Opening a catalog, glossary, dictionary,
  business domain or root collection now shows its folders, products and terms, which could not be reached before. The
  highlighted item's details are shown beside the tree, with the first rows of a digital product's data. An open
  folder shows "at least" when Egeria hasn't confirmed there are no more items. Going back returns to Shop for Data.
- **My Egeria: no gap on the Team screen for people who don't lead the team (Peter Coldicott).** At common window sizes
  the gap could push the members, roles, blog and comments off the screen.
- **My Egeria opens as the person picked in a portal.** With `MY_EGERIA_HANDOVER_URL` set, a portal can open it with a
  one-time ticket, and it runs as the person that visitor picked. With `MY_EGERIA_SIGN_IN_URL` set too, it opens only
  that way. It closes when the person signs out of the portal. Without these settings nothing changes.
- **A server command says when it can't find the server by name.** `add_archive_file`, and the other commands in the
  Runtime Manager that take a server's name, sent "No elements found" to Egeria as the server's id. They now raise
  `PyegeriaInvalidParameterException` with the name they looked for. The platform report does the same.
- **My Egeria: teams, projects and communities open at once (#730, #731, Peter Coldicott).** The screen shows straight away and
  its lists are read in the background, with moving dots until each is in. What only leaders can do, and joining, are off
  until the members are read. If a list couldn't be read, giving feedback from it says so, and the delete prompt says the
  posts aren't counted.
- **My Egeria: quitting doesn't wait for a slow read** of a team, project, community or Shop for Data's catalogs (#731,
  Peter Coldicott). It still waits for a change that is being saved.
- **`publish_open_lineage_event_string` sends the event as you give it.** It used to put the string inside another object,
  so Egeria's lineage connectors received something that wasn't an Open Lineage event. If you pass `body`, it is now the
  event itself, as a dict.

## Fixes (drafts)

- **`EgeriaDraftStore.list` and `prune_drafts` find the author's drafts on a live Egeria** (PY-18). The list used
  to search property values for `".*"`, which Egeria matches as literal text, not as a pattern, so on a real server
  it listed no drafts and prune removed none. It now reads each kind by type (ReportSpec, Report, Dashboard), with
  the author's zone as the filter, paged like the other by-type reads: complete on a platform with the #9453 fix,
  "at least N" before it. The exact-zone rule and the "at least" notes are unchanged. Found by the D16 privacy run
  on laz (2026-11-15).
- **Private drafts are zoned exactly to their author** (`EgeriaDraftStore`, D16). An element whose zones include
  the author's own zone and others is shared, never a private draft:
  - save, load and delete refuse it with "a private draft is zoned only to you; publish it to share it";
  - `list` leaves it out and says so in `notes`;
  - prune reports it under `not_private`.

## Dr.Egeria command fixes for Egeria 6.4

Each was checked against Egeria 6d86090ac4.

- **Create Solution Role** no longer offers Authors, Content Status and User Defined Content Status. Egeria's solution
  role has none of them, and Dr.Egeria never stored them. A document that still has them creates the role as before,
  with a warning for each.
- **Link Nested Design Patterns** links the parent as the parent. The two ends were swapped, on Detach too. Links made
  before this fix are the wrong way round in Egeria: detach them with the names swapped, then run the document again.
- **Classify and Update Governance Measurements** work again. They sent `measurements`, which Egeria doesn't have, so
  Egeria refused them. They now have Data Collection Start Time, Data Collection End Time and Governance Measurements
  Counts (whole numbers), Values (text), Flags (true or false) and Dates. A document with the old Governance
  Measurements attribute still works: its entries are stored as Values.
- **Classify and Reclassify Digital Resource Origin** send `organization` and `businessCapability`. They sent `owner` and
  `ownerTypeName`, which Egeria doesn't have here, so Egeria refused them.
- **Link Associated Skill Set** looks up its Actor Name again; the link was sent without an actor. The attribute of the
  same name on Link Agreement Actor, which is plain text, is now Agreement Party Name. Actor Name still works there.
- **Sixteen link commands name a missing end instead of sending a link to "None"**, in validate and in process: Add
  Member to Collection, Link Data Description, Attach Like, Attach Rating, Attach Tag, Link Assignment Scope, Link
  Associated Skill Set, Link IT Profile, Person and Team Role Appointment, Link Team Leader, Link Team Membership, Link
  Team Structure, Link Digital Subscriber, and Link and Unlink Semantic Assignment. An end left blank counts as missing.
  In a compact spec, a command can now list `required_attributes`: attributes this command needs, though their shared
  definition is optional.
- **Link and Unlink Accept Answer** work. They reported success and sent nothing to Egeria, so no answer was ever accepted
  this way: run the document again. Both comments are now required, and a missing one is named.
- **Attach Comment** works. It reported success and attached nothing. It adds a new comment with the text and type of the
  comment you name, because Egeria can't attach an existing one a second time. Comment is now required.
- **Assign Data Value Specification** is recognised. A document that used this heading, as our template does, skipped the
  command. It also reports a failure when Egeria refuses the assignment, or its removal; it used to report success.
- **Link and Attach Calculated Value, Primary Key Classification and Type Embedded Attribute** add the classification, as
  Add does. They removed it instead. If you ran one of these, check the column or attribute, and run the document again.
- **Declassify Ownership** works. pyegeria refused its request every time, so the owner stayed.
  `clear_ownership_from_element` now also accepts a request `body`, as the other clear methods do.
- **Classify Ownership** stores the owner you asked for. It always stored the owner's GUID. Now it stores the value of the
  property that Owner Property Name names, such as `qualifiedName`, or Owner as you wrote it if you don't name one. If the
  owner doesn't have that property, the command fails and changes nothing. Ownership set earlier may hold a GUID beside
  another property name; run Classify Ownership again to correct it.
- **Classify Digital Resource Origin** stores the qualified names of the organization and the business capability, as its
  help says. It stored the capability's GUID, and the organization as you wrote it. An organization Egeria doesn't know is
  still stored as you wrote it. Run the command again to correct an origin set earlier.
- **Clear Valid Metadata Value, Map Name and Map Value** without a Preferred Value asked Egeria to clear a value called
  "None". Preferred Value is now required, and pyegeria's three `clear_valid_metadata_...` methods refuse a missing value.
- **Add Comment** is another name of Create Comment, as its description says. It ran Attach Comment instead.
- **Detach First Process Step** works. It always failed with a Python error.
- **Link Agreement Actor** without Actors reported success and sent nothing. Agreement Name and Actors are now required.
- **A name left blank is refused, and the message says which one.** This covers every command with a required attribute that
  names an element. Before, about 60 of them went on without it. A Link was refused by Egeria with a message about "guid
  None". A Detach reported success and removed nothing, and so did both for projects, term relationships and data value
  specifications, and for classifying a term as a question or an element supplement.
- **Detach needs only the relationship's GUID**, if you give it, for agreement actors, agreement items, product dependencies,
  external references, media references and cited documents. The names can be blank or left out.
- **Update Comment** for a comment that isn't in Egeria says so. It tried to create one attached to nothing.
- **Templates:** the link commands that need both ends say so. The basic templates of Link and Unlink Semantic Assignment and
  of Link Associated Skill Set had no heading for one of them.
- **The lowest star rating is `NOT_RECOMMENDED`**, Egeria's name for it, in Dr.Egeria's Stars and in My Egeria. We said
  `NO_RECOMMENDATION`, which Egeria refuses. The report sort order `CREATION_DATE_OLDEST` was misspelt too. A document
  with either old word gets the right one.
- **Attach Tag** still accepts the older labels Tag ID, Element Name and Element Id for its two ends.
