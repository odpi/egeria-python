# Dr.Egeria User and Reference Manual

Dr.Egeria is a Markdown-based processing engine for Egeria. It allows users to intermix narrative text with Egeria commands using standard Markdown notation. This "literate programming" approach makes it easy to document and manage metadata workflows in a human-readable format.

## Table of Contents

1. [Overview](#overview)
2. [Syntax](#syntax)
    - [Document Structure](#document-structure)
    - [Command Blocks](#command-blocks)
    - [Attributes](#attributes)
3. [Core Concepts](#core-concepts)
    - [Directives](#directives)
    - [Planned Elements](#planned-elements)
    - [Reference Resolution](#reference-resolution)
4. [Techniques and Best Practices](#techniques-and-best-practices)
5. [Supported Command Families](#supported-command-families)
6. [CLI Utility: dr_egeria](#cli-utility-dr_egeria)
    - [Running a folder: dr_egeria_folder](#running-a-folder-dr_egeria_folder)
    - [The `_batch.json` manifest](#the-_batchjson-manifest)
    - [Automatic loading in the Egeria Portal](#automatic-loading-in-the-egeria-portal)
7. [Python API](#python-api)
    - [process_md_file (synchronous)](#process_md_file-synchronous)
    - [process_md_file_v2 (async)](#process_md_file_v2-async)
8. [Supporting Utilities](#supporting-utilities)
    - [Template Generation (`gen_md_cmd_templates`)](#template-generation-gen_md_cmd_templates)
    - [Help Documentation (`gen_dr_help`)](#help-documentation-gen_dr_help)
    - [Command Search (`dr_egeria_help`)](#command-search-dr_egeria_help)
    - [Report Specification (`gen_report_specs`)](#report-specification-gen_report_specs)
    - [Spec Validation (`validate_compact_specs`)](#spec-validation-validate_compact_specs)
    - [Migration Tool (`migrate_dr_egeria.py`)](#migration-tool-migrate_dr_egeriapy)
9. [Advanced Configuration](#advanced-configuration)
10. [Jupyter Notebook Support](#jupyter-notebook-support)

---

## Overview

Dr.Egeria (Egeria Markdown) treats Markdown files as executable specifications for metadata operations. It parses command blocks within the file, validates them against Egeria's type system, and can optionally execute those commands to create or update metadata in an Egeria repository.

## Syntax

Dr.Egeria utilizes a specific header hierarchy to distinguish between document content, commands, and attributes.

### Document Structure

- `# Title`: Single-hash headers are reserved for document titles and narrative text. Dr.Egeria ignores these during command processing but preserves them in the output.
- `---` or `___`: Horizontal rules end a command block. Between two commands they are optional, because the next `##` header also starts a new block, but a command followed by prose must end with one: otherwise any `###` heading in the prose is read as an attribute of the command. See [Techniques and Best Practices](#techniques-and-best-practices).
- **Bullet Points**: Dr.Egeria supports both `*` and `-` for list-style attributes on input. For generated output, it defaults to using `-` for better compatibility with various Markdown editors.

### Command Blocks

Commands are initiated with a double-hash header that follows the `## Verb Object` pattern:

```markdown
## Verb Object
```

- **Verb**: The action to perform (e.g., `Create`, `Update`, `Link`, `View`, `Delete`, `Provenance`, `Run`).
- **Object**: The Egeria element type (e.g., `Glossary`, `Term`, `Project`, `Asset`).

**Notes**:
- Headers starting with `##` that do not match a valid `Verb Object` pattern are treated as narrative text and preserved in the output.
- **Fuzzy Preposition Stripping**: Dr.Egeria automatically ignores prepositions like `to`, `from`, `in`, `with`, or `on` in command headers. This allows for more natural language headers such as `## Link Term to Category` which is internally treated as `## Link Term Category`.
- Standard verbs for relationship management include `Link`, `Attach`, `Add` (for creation) and `Detach`, `Unlink`, `Remove` (for removal).
- **Relationship Mapping**: For certain commands, Dr.Egeria automatically maps common aliases to canonical Egeria relationship types. For example, `ISA` or `IS A` maps to `ISARelationship`, and `HASA` or `HAS A` maps to `TermHASARelationship`.

**Examples**:
- `## Create Glossary`
- `## Link Term to Category`
- `## View Project`

### Attributes

Attributes for a command are defined using triple-hash headers followed by the attribute value on the next line(s):

```markdown
### Attribute Name
Attribute Value
```

Attributes can also be defined using lists or tables for better readability:

**List Style**:
```markdown
### Attributes
- **Glossary Name**: My Glossary
- **Description**: A sample glossary
```

**Table Style**:
```markdown
### Configuration
| Key | Value |
| --- | --- |
| Page Size | 10 |
| Start From | 0 |
```

### Dictionary-Style Attributes

Some attributes (`style: Dictionary` in the command spec — e.g. `Analytic
Parameters`, `Report Parameters`, `Additional Properties`) hold arbitrary
name-value pairs rather than a single value. Three equivalent forms are
accepted, parsed the same way as the List/Table styles above:

**Simple block** (one `key: value` per line, no bullets — the most common
form in practice):
```markdown
### Analytic Parameters
window: 90d
points: 12
```

**List style**:
```markdown
### Analytic Parameters
- window: 90d
- points: 12
```

**Table style**:
```markdown
### Analytic Parameters
| Key | Value |
| --- | --- |
| window | 90d |
| points | 12 |
```

See [Create Report's two Dictionary attributes, worked examples](#create-reports-two-dictionary-attributes-worked-examples)
below for two complete worked examples (`Analytic Parameters` and `Report
Parameters`) in context.

---

## Core Concepts

### Directives

When running Dr.Egeria, you specify a **directive** that determines how the file is handled:

- **display**: Parses the file and displays the command analysis without connecting to Egeria.
- **validate**: Parses the file and validates the commands against Egeria (e.g., checks if referenced elements exist) without making any changes.
- **process**: Validates and executes the commands, making permanent changes in Egeria.

### Automatic Command Rewriting (Upsert)

Dr.Egeria implements "Upsert" logic to make metadata scripts more robust and idempotent:
- **Create → Update**: If a `Create` command is issued but the element already exists, Dr.Egeria automatically rewrites the command to `Update`. Existence is checked, in order: (1) an explicit `### GUID` attribute, if supplied — this always wins and is fetched directly, regardless of what Qualified Name/Display Name are also present; (2) Qualified Name (explicit or auto-derived from Display Name).
- **Update → Create**: If an `Update` command is issued but the element does not exist and hasn't been "Planned" by a previous command, it is rewritten to `Create`.

**Renaming an element's Qualified Name.** Because matching is normally by Qualified Name, re-running `Create <X>` with the *same* Display Name but a *new* Qualified Name — the natural way to try to "rename" an element via markdown — does **not** update the original element. Dr.Egeria has never seen that Qualified Name before, so it creates a second, distinct element instead. If it also finds an existing element sharing the same Display Name under a different Qualified Name, it warns you about the ambiguity (visible in both `--validate` and `--process` output) rather than guessing:

```
Found existing element with Display Name 'X' (GUID: <guid>) but under a
different Qualified Name ('<old-qn>' vs. '<new-qn>'). Proceeding as Create
-- if you meant to update/rename that element, re-run with '### GUID
<guid>' to target it directly.
```

To actually rename the Qualified Name of an existing element, supply its `### GUID` on the same `Create` command along with the new `### Qualified Name` — the explicit GUID makes Dr.Egeria fetch and update that specific element in place instead of creating a duplicate.

### Planned Elements and Forward References

Dr.Egeria supports inter-command dependencies within a single file — a command can reference an element that another command in the same file is also creating, in **either order**:

- **Backward reference** (the referenced element is defined by an *earlier* command): resolves immediately via the "Planned" mechanism, as it always has.
- **Forward reference** (the referenced element is defined by a *later* command, e.g. a parent project listing sub-projects that come afterward in the file): Dr.Egeria pre-scans the whole batch before running anything, recognizes the name as a legitimate target, and defers the referencing command until the target actually exists — retrying automatically over one or more passes. You do not need to reorder your file.

```markdown
## Create Project
### Display Name
Sales Forecast Program
### Sub-Projects
Q1 Delivery

___

## Create Project
### Display Name
Q1 Delivery
```

`Q1 Delivery` is only defined *after* `Sales Forecast Program` references it — this now works correctly, creating a real `ProjectHierarchy` relationship once `Q1 Delivery` exists. A reference to a name that isn't defined *anywhere* in the file (a genuine typo or missing block) still fails immediately with a clear `Referenced element(s) [...] not found` error — deferral only applies to names Dr.Egeria recognizes as a real target elsewhere in the same batch.

In `--validate` mode, a command with a still-pending forward reference is reported with a note (`| Note: forward reference(s) not yet creatable in this preview - will resolve during --process`) rather than an unqualified success, since validation never actually creates anything for the reference to resolve against.

### Reference Resolution

Dr.Egeria attempts to resolve element references (like a parent Glossary for a Term) using:
1. **GUID**: A unique identifier.
2. **Reference Name**: A structured name in the format `Type::QualifiedName` (e.g., `Glossary::PDR::SalesGlossary`). This is the preferred way to refer to elements in Link commands.
3. **Qualified Name**: The unique string path for the element.
4. **Display Name**: The human-readable name (ambiguous matches will result in warnings/errors).

### Parent Relationships and Governance Classifications on `Update`

Several "advanced" attributes available on every Create/Update command are baked into `Create` as a shortcut — Egeria's create endpoint bundles "create the element" and "establish this one relationship/classification" into a single call. Whether the same attribute also works on `Update` depends on which one:

- **`Parent ID` + `Parent Relationship Type Name`** (+ `Parent Relationship Attributes`/`Parent at End1`) — works on both `Create` and `Update`. Changing `Parent ID` on an `Update` re-parents the element (removes the old relationship, creates the new one); repeating the same `Update` is a safe no-op.

  ```markdown
  ## Update Project
  ### Display Name
  Q1 Delivery
  ### Qualified Name
  Q1 Delivery::1.0
  ### Parent ID
  Sales Forecast Program
  ### Parent Relationship Type Name
  ProjectHierarchy
  ```

- **`Confidentiality Classification` / `Confidence Classification` / `Criticality Classification` / `Impact Classification`** — work on both `Create` and `Update`; changing the value on an `Update` re-classifies the element.

  ```markdown
  ## Update Project
  ### Display Name
  Sensitive Analysis
  ### Qualified Name
  Sensitive Analysis::1.0
  ### Confidentiality Classification
  RESTRICTED
  ```

  Valid values follow Egeria's `0422 Governed Data Classifications` model, e.g. Confidentiality: `UNCLASSIFIED`, `INTERNAL`, `CONFIDENTIAL`, `SENSITIVE`, `RESTRICTED`, `OTHER`. Use `gen_dr_help`/`dr_egeria_help` to see the valid values for each classification attribute on a specific command.

  **`Retention Classification` does not currently work** on either verb, due to an Egeria server-side issue unrelated to Dr.Egeria — it fails cleanly as a per-item error rather than silently doing nothing.

- **`Anchor ID` / `Anchor Scope ID` / `Anchor Scope Name`** — **Create-time only, by design.** `Anchor Scope Name` names the scope element instead of giving its GUID; from pyegeria 6.3.9 a Create sends it in `anchorScopeGUIDs` with `Anchor Scope ID` (the same scope in both is sent once). Before 6.3.9 it was resolved and then dropped. Anchoring in Egeria is create-time-only plumbing; there is no supported way to change an element's anchor after creation. Setting these on an `Update` command has no effect.

### For Lineage: Promise and Memento elements

Egeria hides two kinds of element from ordinary requests and returns them only when a request sets `forLineage=true`:

- **Promise** (0010): a placeholder for a real-world resource that has not been delivered yet (see `Classify Promise` / `Declassify Promise` in the Curation family).
- **Memento**: an element that has been logically deleted but is kept so lineage stays complete.

Dr.Egeria's defaults (added 2026-10-01):

- **Editing commands** (Create, Update, Link, Classify, ...) send every request with `forLineage=true`, so a promised element can be found, updated and linked without adding `For Lineage` to each command. This covers the existence check, reference lookups, fetches and the write itself.
- **Report commands** (`View`, `List`, `Run`) send `forLineage=false`, so promised and deleted elements stay out of reports.
- An explicit `For Lineage` attribute (Advanced templates) overrides either default. The one exception is `Declassify Promise`, which always uses `forLineage=true`, since its target is otherwise invisible.
- A **Memento** element found by an editing command is treated as not found. A `Create` for a deleted element's name therefore still creates a new element, as it did before, instead of updating the deleted one.

In the SDK, `with pyegeria.lineage_visible():` applies the same `forLineage=true` default to every request a pyegeria client sends inside the block.

---

## Techniques and Best Practices

These rules follow from how the parser (`md_processing/v2/extraction.py`) reads a document. They matter most in long documents that mix commands with prose, such as tutorials, and in documents that are loaded more than once, such as Portal bootstrap batches.

### How a document is read

The document is cut into **blocks**. A new block starts at every line that begins with `# ` or `## `, and at every line that is only `___` or `---`. Code fences are not recognised: a fence line is ordinary text.

A block is a **command** if its first non-blank line matches `Verb Object`, with or without a leading `## `, where Verb is one of: Add, Attach, Cancel, Classify, Clear, Count, Create, Declassify, Delete, Detach, Display, Find, Import, Initiate, Link, Process, Provenance, Publish, Reclassify, Remove, Run, Search, Set, Setup, Unlink, Update, Validate, View (case-insensitive). Every other block is prose and is copied to the output unchanged.

Inside a command block, every `### ` heading is an attribute, up to the end of the block, and the lines below it, up to the next `###`, are its value.

### Rules that follow

- **End every command with `___`.** Prose after a command is part of its block until the next block boundary, so a prose `###` heading becomes an attribute of the command.
- **Don't start a `##` heading, or the first line after a separator or heading, with a verb** unless it is a command. `## Process Parameter Time Series` is read as the command *Process* on *Parameter Time Series*, and logs `No processor registered for 'Process Parameter Time Series'`. Use `#` or `###` for such headings, or reword them.
- **Fenced commands run.** A command inside a ```` ```markdown ```` fence, or any other fence, is executed. End a runnable fenced command with `___` before the closing fence, or the fence line becomes part of the last attribute's value. To show a command that must not run, write it as `## <Verb> <Object>`, or indent it below a line of prose in the same block. An indented command straight after a separator is still a command.
- **Attributes are headings.** A `Key: value` line is not an attribute. Before the first `###` it is ignored, and after one it becomes part of that attribute's value.
- **Validate before processing.** References to elements created earlier in the same document show as not found during `--validate` (see [Planned Elements and Forward References](#planned-elements-and-forward-references)). On `--process` the commands run in order, so they resolve.

### Re-running documents

- `Create` and `Update` commands upsert by qualified name, which is derived from the display name and the command's type unless given. Renaming an element, or changing its type (for example `Create Agreement` to `Create Digital Subscription`), therefore creates a second element on a repository that is already loaded.
- `Link` commands handle an existing relationship in different ways. `Link Report to Dashboard Sheet` replaces an existing placement, and `Link Governance Results` skips a pair that is already linked. Before relying on a re-run, check what the command does; a folder that uses one that adds a relationship on every run should set `"idempotent": false` in its [`_batch.json`](#the-_batchjson-manifest).

### Status filters

`Limit Result by Status` filters on element status, Egeria's `ElementStatus`: `UNKNOWN`, `ACTIVE`, `INVALID`, `DELETED` or `OTHER`. Empty or `ACTIVE` returns elements that aren't deleted, `DELETED` returns soft-deleted elements, and `ACTIVE, DELETED` returns both. It is validated locally, and lifecycle values such as `DRAFT` produce a warning.

Lifecycle states are filtered with `Limit Result by Content Status` (`ContentStatus`), `Limit Result by Deployment Status` (`DeploymentStatus`) and `Limit Result by Activity Status` (`ActivityStatus`). Each reaches Egeria only through a report whose find method has the matching `content_status_list`, `deployment_status_list` or `activity_status_list` parameter. For any other report it is dropped with a warning. See [search-and-get-filters.md](search-and-get-filters.md).

---

## Supported Command Families

Dr.Egeria organizes its commands into "families," each corresponding to a specific area of metadata management. You can discover all available commands for each family using the `gen_md_cmd_templates` and `gen_dr_help` utilities.

### Core Families

- **Glossary**: Manage business terms, categories, and their relationships (e.g., `Create Glossary`, `Create Term`, `Link Term to Category`).
- **Data Designer**: Define data structures, fields, data classes, and value specifications (e.g., `Create Data Structure`, `Create Data Field`), following Egeria's `0580 Data Dictionaries` / `0581 Data Field Implementation` models. Relationship commands cover each model relationship — `Link Data Field to Data Structure` (MemberDataField), `Link Nested Data Field` (NestedDataField), `Link Data Field` (LinkedDataField), `Link Data Value Definition`, `Link Schema Attribute Definition`, `Link Schema Type Definition`, `Link Certification Type to Data Structure` — and each also accepts `Detach`/`Unlink`/`Remove` to remove the relationship. `Classify Data Field as Primary Key` records which fields identify a record. `Create Measurement Specification` (Egeria 6.3) records how a measured value is read — `Units`, `Completeness Declared`, `Confidence Form`, `Uncertainty Form`, `Absence Sentences` — and `Link Basis Data Field` / `Link As Of Data Field` point it at the fields giving its basis and its time of measurement.
- **Data Engineer** (Egeria 6.4, odpi/egeria#9463, model 0208; processors in `md_processing/v2/data_values.py`): data values used or produced by processing.
  - `Create`/`Update Data Value`: a DataValue with Data Format, Length, Data Type, Usage, Fingerprint (+ Algorithm) and Hash (+ Algorithm). A `Literal Value`, `Literal Value List` or `Literal Value Map` makes it a LiteralDataValue that carries the value itself; updating an existing LiteralDataValue keeps its class. Egeria can't change an element's type, so a literal value for an existing plain DataValue is refused in words.
  - `Link`/`Detach Data Value Source` (DataValue → the Asset it is stored in), `Link`/`Detach Processing Variable` (an element such as a process → the DataValue it uses, with `Position`) and `Link`/`Detach Embedded Data Value` (parent DataValue → embedded DataValue, with `Position`). All uni-link. `Position` is a whole number, 0 means unset, and it is sent only when the document gives it.
  - Like the Decision commands, each needs Egeria 6.4 and is refused with "needs Egeria 6.4" on an earlier platform.
- **Actor Manager**: Manage organizational metadata, including people, teams, organizations, and roles (e.g., `Create Person`, `Create Team`, `Create Organization`, `Create Person Role`). Supports linking team structures and role appointments.
- **Project**: Manage projects and their dependencies or hierarchies (e.g., `Create Project`, `Link Project Dependency`).
  - `Link`/`Detach Project Target` (Egeria 6.4, odpi/egeria#9463): the ProjectTarget relationship, a project → any element it works on (`Project`, `Target Element`, with Label and Description). Uni-link. Processor in `md_processing/v2/egeria_6_4_other.py`.
- **Collection Manager**: Manage various collections of elements, including Folders, Products, and Agreements (e.g., `Create Collection Folder`, `Create Digital Product`).
  - **Business Capabilities** (0715 Digital Business, added 2026-10-24): `Create Business Capability` (a Collection subtype with `Business Capability Type` and `Business Implementation Type`), `Link`/`Detach Business Capability Dependency` (Dependent Capability → Supporting Capability) and `Link`/`Detach Digital Support` (a business capability → the element, such as a digital service or product, that supports it). Both relationships are uni-link, so re-running a Link updates rather than duplicates.
- **Solution Architect**: Manage solution blueprints, components, information supply chains, and design patterns (e.g., `Create Design Pattern`, `Link Nested Design Patterns`, `Link Specialized Design Patterns`, `Link Related Design Patterns`).
  - **Concept Models** (0571, added 2026-08-21): `Create Concept Bead`, `Create Concept Bead Attribute`, `Create Concept Bead Relationship`, and 8 relationship commands — `Link Concept Design`, `Link Concept Bead Relationship End`, `Link Typed By Concept Bead`, `Link Is A Concept Bead`, `Link Concept Bead Attribute Link`, `Link Concept Bead Extension`, `Link Solution Component Port`, `Link Solution Port Delegation` (`Detach`/`Unlink`/`Remove` variants auto-derived from each `Link` command). Routed through the existing generic `SolutionArchitectProcessor`/`SolutionLinkProcessor` (new `om_type` branches, no new processor classes needed) — auto-registered via `register_solution_architect_processors()`'s family-driven loop, same as every other Solution Architect command.
  - `Create Concept Model` (added 2026-08-21) creates the `ConceptModel` container `Link Concept Design` attaches elements to. No dedicated `/solution-architect/concept-models` REST endpoint exists yet, so this routes through the generic `Collection Manager` creation path instead — added `"Concept Model"` to `COLLECTION_SUBTYPES` (`md_processing_constants.py`), which per this repo's own convention is the entire wiring step (auto-routes to `CollectionManagerProcessor`'s existing generic-collection-subtype fallback, no bespoke pyegeria method needed). Live-verified end to end against a running 6.2-SNAPSHOT server: `Create Concept Model` → `Create Concept Bead` → `Link Concept Design`, with the `ConceptDesign` relationship confirmed present via direct fetch afterward.
  - `Create Solution Component` carries `Deployment Status` and `User Defined Deployment Status` (0730 `deploymentStatus`/`userDefinedDeploymentStatus`, added 2026-10-01).
  - `Link Implemented By` (0737, added 2026-09-13): attaches a design object (Information Supply Chain, Solution Component, Governance Definition, ...) to its implementation via the `ImplementedBy` relationship — a cross-OMVS call to `governance_officer`'s `linkDesignToImplementation`/`detachDesignFromImplementation` endpoints (`Detach`/`Unlink`/`Remove` variants auto-derived, same mechanism as the Concept Model relationship commands above). Along the way, fixed a real latent bug: `_get_supply_chain_rel_elements()` read a nonexistent `implementedByList` field instead of the real `implementedBy` (confirmed against `AttributedMetadataElement.java` and a live element fetch) — this had silently made the `Implemented By` sync's as-is diff always see zero existing relationships.
  - **Correction, 2026-09-16:** the paragraph above's `Create Information Supply Chain`/`Create Solution Component` sync was itself wrong — `In Information Supply Chain` (on `Create Solution Component`) and `Implemented By` (on `Create Information Supply Chain`) were both syncing via `ImplementedBy` (the mechanism `Link Implemented By` legitimately uses), when `InformationSupplyChain` is a Collection subtype and these two attributes are ordinary collection membership. Reported live: 71 components each carrying `In Information Supply Chain` fanned each chain out to 143 `ImplementedBy` links, alongside the 47 correct `CollectionMembership`s from explicit `Add Member` blocks. Both sync points (`SolutionComponentProcessor._sync_all_rels`'s "Supply Chains" block and `SupplyChainProcessor._sync_rels`'s "Implemented By" block, `solution_architect.py`) now call `_async_add_to_collection`/`_async_remove_from_collection` with `CollectionMembershipProperties`, matching every other ISC membership sync in this file. Pre-existing bad `ImplementedBy` links created before this fix are not auto-cleaned — the as-is fetch now reads `collectionMembers`, not `implementedBy`, so a re-sync no longer sees or touches them; removing them is a separate one-off cleanup against affected servers.
- **Lineage Linker** (added 2026-09-16): Create/update/detach the seven Lineage Linker OMVS relationship types (0750/0755/0770 — DataFlow, ControlFlow, ProcessCall, LineageMapping, DataMapping, UltimateSource, UltimateDestination) between two elements, e.g. `Link Data Flow`, `Update Process Call`, `Link Data Mapping`. One dedicated `Link`/`Update` command pair per type (each with only its own type's attributes — Guard/Mandatory Guard for `Control Flow`; Query/Query ID/Query Type for `Data Mapping`; One Way/Integration Style/Protocol/Frequency/Data Exchanged, reused from Solution Architect's `SolutionLinkingWire` attributes, for the rest), plus one shared `Unlink Lineage Relationship` command since detaching only needs the relationship's own GUID. Split from an earlier single generic command triple that used a `Lineage Relationship Type` selector attribute offering every type's attributes regardless of which type was picked. The split also surfaced and fixed a real gap: the pyegeria SDK's `DataFlowProperties`/`ProcessCallProperties`/`LineageMappingProperties`/`UltimateSourceProperties`/`UltimateDestinationProperties` (`pyegeria/omvs/lineage_linker.py`) were missing `oneWay`/`integrationStyle`/`protocol`/`frequency`/`dataExchanged` (and `ProcessCallProperties` was missing `lineNumber`) entirely — real fields on the Egeria DTOs (`DataLineageRelationshipProperties`/`ProcessCallProperties.java`) that had no home on the pydantic model, so a caller passing them would validate silently and have them dropped before serialization (the `PyegeriaModel` `extra='ignore'` gotcha — see the SDK section below).
- **Schema Maker** (Egeria 6.4 additions): `Link`/`Detach Supported Variable Type`, the SupportedVariableType relationship, an element such as a process → the schema type of a variable it supports, with `Position` (0 means unset), `Min Cardinality` and `Max Cardinality` (whole numbers, sent only when given).
- **Devops Pipeline** (Egeria 6.4, new family): `Set`/`Clear Branch` classify an element (such as a repository's SourceControlLibrary) as holding one branch of a source code repository, with `Display Name` (required), `Scope`, `Purpose` and `URL`. Branch has no label or description.
  - These, and Project Target, need Egeria 6.4 and are refused with "needs Egeria 6.4" on an earlier platform.
- **Location Arena** (pyegeria 6.3.9): locations, how they relate, and what kind of place each is, over the `LocationArena` client. Processors in `md_processing/v2/location_arena.py`.
  - `Create Location` upserts: run it again on an existing location (found by GUID, Qualified Name or name) and it updates the location. `Delete Location` is a soft delete, never cascaded.
  - `Link`/`Detach Nested Location`, `Adjacent Location` (alternate name Peer Location) and `Known Location`, with `Label` and `Description`. An existing link between the same two locations is reused, not duplicated; for Adjacent Location either way round counts. The Location Arena has no relationship update, so a re-run leaves Label and Description as they are.
  - `Classify`/`Declassify Location as Fixed Location` (Coordinates, Map Projection, Postal Address, Location Time Zone), `Cyber Location` (Location Network Address) or `Secure Location` (Description, Security Level).
  - At the Advanced level `Create Location` also sets those classifications itself, through seven attributes in three groups: `Fixed Location Coordinates`, `Fixed Location Map Projection`, `Fixed Location Postal Address`, `Fixed Location Time Zone`; `Cyber Location Network Address`; `Secure Location Description`, `Secure Location Level`. A group with a value sets its classification after the create or update, and again on a re-run; a blank value keeps the classification's current value. A blank group sends nothing and removes nothing: use Declassify to remove a classification.
  - `Location-DrE-Basic` and `Location-DrE-Advanced` search with `LocationArena.find_locations`. The Advanced spec shows the seven classification values and the location's classifications, read from Egeria 6's element header.
- **Governance Officer**: Manage governance definitions, policies, and responsibilities.
  - **Decisions** (Egeria 6.4, odpi/egeria#9463, model 0018; processors in `md_processing/v2/decisions.py`): `Create`/`Update Decision` (an AuthoredReferenceable with Summary, Scope, Usage, Importance, Disposition, Implications, Notes and Start / Last Review / Next Review / Expiry Time); `Link`/`Detach Decision Outcome` (the Outcome relationship, Decision → any element, with Label, Description, Importance, Disposition); `Link`/`Update`/`Detach Assessment` (the Assessment relationship, element → Decision, with Assessor, Assessor Type Name, Assessor Property Name, Assessment Time, Expiry Time, Notes, Additional Properties).
  - Assessment is **multi-link**: the same element can be assessed for a decision many times, so one assessment is identified by its own `Assessment GUID`. `Link Assessment` writes it into the processed document, and running that document again updates the assessment instead of adding another. The GUID must be the document's Decision's assessment of its Element: a copied processed document (the usual way to record a new assessment) still carries the old GUID, so it is refused, with words saying whose assessment it is; remove the `Assessment GUID` section to record a new one. `Update`/`Detach` given both a GUID and an Element/Decision check them the same way. `Update`/`Detach Assessment` take the `Assessment GUID`, or else `Element` + `Decision` + `Label` (+ `Assessment Time` when more than one matches), found in the decision's assessed inputs (`inputsToDecision`). Exactly one match proceeds; none, or several, is refused with the candidates listed (GUID, label, assessmentTime). Times are compared as UTC instants, and an Assessment Time with no zone is refused.
  - On an Egeria before 6.4 every one of these commands is refused with "needs Egeria 6.4" (a WARNING row; nothing is sent). The platform version comes from `/api/about` (`pyegeria/core/egeria_6_4_gate.py`); when it can't be read, a bare HTTP 404 from the request gives the same words.
- **Security Officer** (added 2026-10-26, Egeria 6.3): Statements of applicability — the record of which controls from a standard (such as ISO/IEC 27001 Annex A) apply to the organization, why, and how far each is implemented. Processors in `md_processing/v2/security_officer.py`.
  - `Create`/`Update Statement of Applicability`: an AuthoredReferenceable with `Scope`, `Review Date`, `Authors` and `Content Status` (set APPROVED before an audit). `Certification Standard` links the certification type it is assessed against (GovernedBy); `Scoped By` links the organization, site or system it covers (ScopedBy). Leaving either out leaves its links alone; `Merge Update: false` also removes links the command no longer lists.
  - Security testing results (model 0665): `Create`/`Update Survey Report` catalogues one test run, through Asset Maker. It takes Category (e.g. Penetration Test Results), Purpose, Start Time and Completion Time; `Report Subjects` links the assets the run tested (ReportSubject). `Create`/`Update Security Finding`, `Vulnerability Finding` and `Penetration Test Finding` each create one finding under its `Survey Report` (ReportedAnnotation, required), with Severity (the CVSS ratings None/Low/Medium/High/Critical), CVSS Score and the type's own fields. `Affected Elements` links catalogued elements (AssociatedAnnotation), `Previous Finding` links the same finding in an earlier run (AnnotationExtension), and `Vulnerability Type` links a reference data value (ReferenceValueAssignment). `Create Security Posture Summary` records a run's counts: `Finding Counts By Severity` takes one `severity: count` pair per line. All four take Egeria 6.4's annotation fields at the Advanced level (pyegeria 6.3.9, odpi/egeria #9500): `Annotation Subject` (what within the described element the finding is about), `Measurement Scope`, `Measurement State` and `Measurement Time`. A blank one is not sent, so Egeria's defaults apply (now, and "measured"). Egeria updates an existing annotation of the same type, annotation type and subject rather than creating another. Egeria stores the CVSS score, exploit/patch flags and posture counts as primitives, so a merge update that leaves one out would reset it to 0 / false; these commands copy the current value into the update to prevent that (ISSUE-166). Processors in `md_processing/v2/security_officer.py`.
  - `Link`/`Unlink Control Applicability`: assess a control (any governance definition, typically a GovernanceControl) in a statement — `Is Applicable`, `Justification`, `Inclusion Reasons`, `Implementation Status` (NOT_STARTED, PLANNED, PARTIALLY_IMPLEMENTED, IMPLEMENTED, OTHER), `Implementation Description`, `Review Date`, and `Label` for the control's number in the standard. There is one relationship per control, and re-running Link updates it. Egeria's attach replaces the relationship's properties wholesale, so the command starts from the existing ones: re-linking with just a new status keeps the justification and the rest (`Merge Update: false` replaces them).
  - Reports: `Statement-of-Applicability-Controls` (one row per control — use `LIST` for a markdown table, `DICT` for a spreadsheet) and `Statement-of-Applicability-Implementation-Summary` (applicable controls counted by implementation status; `BAR`/`PIE` for a chart). Both take `soa_guid`, which accepts the statement's GUID or qualified name, e.g. `View Report` with `Report Parameters` `soa_guid: StatementOfApplicability::Coco Pharmaceuticals ISMS`. The summary is analytic-function-backed, which `View Report` cannot run yet; use it through `exec_report_spec` or `SecurityOfficer.get_control_implementation_summary`.
  - Security testing results (Egeria 6.3, model 0665): each test run is a `SurveyReport`, with one `SecurityFindingAnnotation` (or `VulnerabilityAnnotation` / `PenetrationTestFindingAnnotation`) per finding and a `SecurityPostureAnnotation` summarizing the run. The report specs `Security-Findings` (most severe first; params `report_guid` or `element_guid`, each a GUID or qualified name, and optional `min_severity`), `Penetration-Test-Findings` and `Security-Posture` (one row per run, oldest first; optional `report_qualified_name_prefix` to follow one system's series) run through `View Report`. From Egeria 6.3, a `cvssScore`, `exploitAvailable`, `patchAvailable` or posture count that was never set is left out, so it shows blank, and a 0 or false shown is a real answer. Annotations written by earlier servers may still show 0 or false for a value nobody set. The Dr.Egeria commands that create survey reports and findings are described above.
- **Action Author**: Define governance action process flows — reusable single-step action types and multi-step processes — and wire them to the engines and elements that execute them, without writing code (e.g., `Create Governance Action Process`, `Create Governance Action Process Step`, `Link First Process Step`, `Link Next Process Step`, `Link Action to Action Executor`, `Link Action to Target`).
- **Curation**: Apply classifications and relationships to *existing* Referenceable elements after the fact — this family creates no elements of its own, it curates ones created elsewhere. Every command names a `Target Element` (Reference Name) and either a classification level/status or a second element to relate to.
  - **Classifications** (`Classify`/`Reclassify`/`Declassify`, or `Classify`/`Update`/`Declassify` for the three multi-value ones): Impact, Confidence, Confidentiality, Criticality, Retention, Ownership, Digital Resource Origin, Zone Membership, Security Tags, Data Scope, Governance Expectations, Governance Measurements, Known Duplicate, Consolidated Duplicate, and the 0438 naming-standards markers Class Word, Modifier, Prime Word (added 2026-08-09 once Egeria PR #9166 shipped the backing `glossary-manager` endpoints — routed through `GlossaryManager`, not `ClassificationExplorer`, unlike every other classification here). Also, added 2026-08-21 once an `omvs_audit.py` gap-closure pass shipped their backing REST endpoints (all confirmed against a live 6.2-SNAPSHOT server): the 10 governance-point classifications (0435: Control/Verification/Enforcement/Execution Point, Policy Administration/Decision/Enforcement/Information/Management/Retrieval Point — routed through `GovernanceOfficer`), 6 metamodel markers (0463: Incomplete, ObjectIdentifier, ReferenceData, MobileResource, InstanceMetadata, MetamodelInstance — routed through `ClassificationExplorer`), ProjectKind (routed through `ProjectManager`), CollectionKind (routed through `CollectionManager`), and a Data Sharing Agreement retrofit pair for classifying/declassifying an already-existing Agreement (routed through `DigitalBusiness` — `Create Data Sharing Agreement`, Digital Products family, already sets this at creation time via `initialClassifications`). Also Promise (0010, added 2026-09-30 — `Classify`/`Declassify Promise`, routed through `ClassificationExplorer`): marks an element as a placeholder for a real-world resource that has not yet been delivered, with Deployment Status, Start/Due/Last Review/Completion Time and Additional Properties. A promised element is only visible to lineage requests, so `Declassify Promise` looks up its Target Element and sends the clear request with `forLineage=true` automatically.
  - **Relationships** (`Link`/`Unlink`, or `Attach`/`Update`/`Detach` for Search Keyword): Search Keyword, Semantic Assignment, Semantic Definition, Link Element To Scope (`ScopedBy`), Link Resource To Element (`ResourceList`), Link More Information, Peer Duplicate, Consolidated Duplicate Link.
  - Investigation (0130 ProjectKind, routed through `ProjectManager`) and NamingStandardsVocabulary (0438, routed through `GlossaryManager`) — new Data Standards types from Egeria PR #9300, added 2026-09-08. **Not yet verified against a live server**: the type isn't deployed there yet (`validate_compact_specs` fails its OM_TYPE-against-live-server check for both until the server picks up the new archive), and this checkout's `.http` ground truth files haven't been updated for this PR either — re-verify (including `validate_compact_specs`) once both are current.
  - No classification in this family remains genuinely unimplemented as of 2026-08-21 — Policy Management Point (previously blocked on a missing pyegeria SDK method) is now registered along with the 9 sibling governance-point classifications above.
  - `Update Search Keyword`/`Detach Search Keyword` (fixed 2026-08-21) act on the `SearchKeyword` entity's own GUID via a new `Search Keyword GUID` attribute (`_async_update_search_keyword`/`_async_remove_search_keyword_from_element` both take only that GUID, not the `Target Element` the keyword is attached to — the `remove` method deletes the keyword entity itself despite its name). `Attach Search Keyword` (create + attach in one call) keeps its own `Target Element`-based bundle unchanged; `Update`/`Detach` each got their own dedicated bundle rather than sharing `Attach`'s, since `Target Element`/`Keyword` are separately mandatory attributes that don't apply to identifying an existing keyword by GUID. Live-verified end to end against a running 6.2-SNAPSHOT server, including a real bug this caught: `CurationLinkProcessor`/`CurationClassifyProcessor` never overrode `supports_target_element_lookup()`, so the base class's Create↔Update upsert-transition logic silently rewrote every `Update X` command in this family (including the pre-existing `Update Data Scope`/`Update Governance Expectations`/`Update Governance Measurements`) to `Create X` before it reached the processor's own verb-branching logic — for Search Keyword this meant `Update` silently deleted the entity instead of updating it. Both processors now override that method; see the commit fixing it for the full live-verification trail.
  - Two related commands live in *other* families' compact specs (via the shared `Person Action Base` bundle), routed to those families' own processors rather than `CurationClassifyProcessor`/`CurationLinkProcessor`: `Create Meeting` (Project family, via `my_profile.create_meeting`) and `Create ToDo` (Actor Manager family, via `my_profile.create_my_todo`). `Create Review` (Feedback family, via `my_profile.create_review`) and `Create Note` are also `Person Action Base` commands but documented under **Feedback** below, since that's their family.

### Enrichment and Metadata Management

- **Feedback**: Add comments, ratings, and informal tags to any Egeria element (e.g., `Add Comment`, `Attach Tag`). Also includes several `Person Action Base` commands (shared with Curation's `Create Meeting`/`Create ToDo` — see above): `Create Review`, implemented via `my_profile.create_review`; `Create Note`, which attaches an opinion/annotation about *any* target element (`Commented On Element`) via a dedicated `NoteLog`, typed as Egeria's real `Note` entity (a `Notification` subtype, added Egeria PR #9191, confirmed live 2026-08-04); and `Create Journal Entry`/`Create Activity Entry`/`Create Blog Entry`, three sibling commands for the calling user's own activity stream — private (`JournalEntry`), or public (`ActivityEntry`/`BlogEntry`) — implemented via `my_profile.journal_my_activity`/`log_my_activity`/`blog_my_activity` respectively. `Note`/`JournalEntry`/`ActivityEntry`/`BlogEntry` are all `Notification` subtypes attached through the same `NoteLog`/`AttachedNoteLogEntry` mechanism (see [egeria-project.org/concepts/notification](https://egeria-project.org/concepts/notification/)), differing only in target (any element vs. the user's own profile) and visibility.
- **External Reference**: Link Egeria elements to external resources, media, or cited documents (e.g., `Create External Reference`, `Link Media Reference`, `Create External Standard`).
- **Reference Data**: Author business value lists and attach them to elements. `Create Reference Data Set` / `Create Reference Data Value` create `ReferenceDataSet` / `ReferenceDataValue` elements (the shape Egeria's own content uses). A set's members can be linked (`Members`), created inline one per line (`Values`, where commas are part of the value), or created with their own properties from a markdown table (`Value Table`: Value, Display Name, Description, Usage, Data Type, Is Case Sensitive, Default, Ordinal). Inline values are named `<set qualified name>::<value>`, so re-running a document updates them in place; members no longer listed are unlinked, never deleted. Relationships between values: `Link/Detach Valid Value Member`, `Consistent Valid Values`, `Associated Valid Values`, `Mapped Valid Values`, `Valid Value Implementation`. Assigning a set to an element: `Link Element to Valid Values` (with `Strict Requirement`) and `Link Reference Value Assignment`; the contextual variants `Link Question to Valid Values` (Glossary) and `Link Data Field to Valid Values` (Data Designer) share `ReferenceDataLinkProcessor` (`md_processing/v2/reference_data.py`). Note: the Reference Data view's finds default to type `ReferenceDataValue`, so a plain `ValidValueDefinition` is invisible to them unless the type is passed.
- **Valid Metadata**: Manage the allowed values of Egeria's own properties (the type-system-level registry Dr.Egeria itself validates "Valid Value" attributes against) — `Setup`/`Clear Valid Metadata Value`, `Map Name` and `Map Value`, `Set Consistent Metadata Values`, and `Link`/`Detach Specification Property Assignment`. `Setup Valid Metadata Value` accepts a `Metadata Value Table` (Preferred Value, Display Name, Description) to set up several values for one property in one command. Split out of Reference Data on 2026-10-13; command names are unchanged.
- **Views & Reports** (formerly **Report**): Run and author report specs (`FormatSet`s), and compose them — plus real Egeria `Report` assets and literal markdown text — into user-authored Dashboard Sheets:
  - Every generated `<Type>-DrE-Basic`/`-Advanced` report spec has a search action, so `View Report` can run it, except Type Def and Enum Def, which create type definitions rather than elements. From pyegeria 6.3.9 the Feedback, Security Officer, ToDo, Meeting, Instance and Dashboard Sheet specs use the generic type search; Rating and Like have no name, so use `*` to list them.
  - `View Report`: Run a report spec ad hoc, supplying execution parameters (search string, output format, `Report Parameters` for a find-method spec's non-standard parameter, `Analytic Parameters` for an analytic-function spec's parameters, ...) at run time — no persistent element created.
  - `Create Report`: Persist a real Egeria `Report` asset that names a report spec and pins its own default execution parameters (including, for an analytic-function-backed spec, `Analytic Parameters`; or, for a report spec's action needing a parameter outside the standard find/search set — e.g. `collection_guid` for the `Collection Members` report — `Report Parameters` — see [`output-formats-and-report-specs.md`](output-formats-and-report-specs.md) for the find-method vs. analytic-function distinction), so it can be referenced by name and placed on a dashboard.
  - `Create Dashboard Sheet`: Create a named, ordered, nestable Dashboard Sheet — a local pyegeria-managed layout record (not yet an Egeria element; see `pyegeria/view/_output_dashboard_sheet_models.py`).
  - `Link Report to Dashboard Sheet`: Place a `Report` (by name) onto a Dashboard Sheet as an ordered Placement, with layout hints (`Placement Span`/`Placement Emphasis`), optional viewer-role tagging (`Placement Perspectives`), and an optional drill-down target (`Placement Detail Spec`).
  - `Add Text on Dashboard Sheet`: Place literal markdown text (a section header, explanation, or caption) onto a Dashboard Sheet as an ordered Placement, alongside Report placements — no Egeria element involved; also supports `Placement Perspectives` for viewer-role tagging.
  - Egeria 6.3 report-spec and dashboard elements (odpi/egeria#9432), held in Egeria rather than locally:
    - `Create Report Spec`: a `ReportSpec` (a `ReportType` collection) with its `Microflow` (the stage list as JSON), `Target Type Name`, `Aliases`, `Output Types` and `Include Preamble`.
    - `Create Dashboard`: a `Dashboard` asset (a `DataSet`, sibling of `Report`) with `Aliases`, `Refresh Time Interval` (minutes) and `Layout Style`. Its sheets and placements are `Create Display Data Container` / `Create Display Data Field` (Schema Maker). The local `Create Dashboard Sheet` records above are unchanged.
    - `Link Report Type Instance` (ReportType → Report) and `Link Report Run Of` (ResultsSet → Report, with `Result State`, `Result State Reason`, `Result Location`); each also accepts `Detach`/`Unlink`/`Remove`.
    - `Create Report` also writes Egeria's typed `outputFormat` and `reportParameters` (JSON). `Output Format` accepts every format in pyegeria's report-spec registry plus `KPI`, except `DOCUMENT`: a document report runs through `run_report --output-format DOCUMENT` or `exec_report_spec` until the Portal and Egeria Advisor can show one.
- **Asset Maker** (added 2026-09-11): Instantiate Open Metadata catalog templates via `pyegeria/omvs/automated_curation.py`'s create-from-template surface. From pyegeria 6.3.9 every Create here is safe to run again (see the re-run bullet below). The generic, Advanced-only `Create Element` (raw `typeName`/`templateGUID`/`placeholderPropertyValues`) moved to the Automation family on 2026-10-02; twelve Basic-level, type-specific wrappers remain here for the common cases: `Create Secrets Store Element`, `Create Kafka Server Element`, `Create CSV Data File Element`, `Create Postgres Server Element`, `Create Postgres Database Element`, `Create Folder Element`, `Create UC Server Element`, `Create UC Catalog Element`, `Create UC Schema Element`, `Create UC Table Element`, `Create UC Function Element`, `Create UC Volume Element`. Live-verified: `Create Schema Type` (see below) and `Create CSV Data File Element` round-tripped against a running server; `Create Kafka Server Element` currently fails on a server with no "Apache Kafka Server" catalog template registered — a pre-existing gap in that server's template catalog, not a defect in this command.
  - Generic asset templates (added 2026-12-06, **requires Egeria 6.4+**): thirteen Basic-level Create commands, one per Egeria generic template, driven by one table (`GENERIC_TEMPLATES` in `md_processing/v2/asset_maker.py`):
    - `Create Software Server Element`, `Create Software Platform Element`: Server Name (required), Resource Name, Description, Version Identifier, Network Address, Capability Name, Connection User Id, Secrets Store Path Name, Secrets Collection Name.
    - `Create Data Set Element`: Display Name (required), Description, Version Identifier, Formula, Formula Type.
    - `Create Data Store Element`, `Create Relational Database Element`, `Create Data Feed Element`, `Create Software Component Element`, `Create Deployed API Element`, `Create Analytic Model Element`: Display Name (required), Resource Name, Namespace Path, Description, Version Identifier, Network Address, Secrets Store Path Name, Secrets Collection Name.
    - `Create Data Value Element`, `Create Analytic Model Run Element`: Display Name (required), Resource Name, Namespace Path, Description, Version Identifier.
    - `Create Data File Element`, `Create Data Folder Element`: Display Name, Resource Name and Namespace Path (all required; the template builds the qualified name `<technology type>::<namespace path>::<resource name>` from the last two), Description, Version Identifier, and File Path Name or Directory Path Name.
    - Network Address is required by the commands that offer it, unless Deep Copy is False. False makes the element alone, without the endpoint, connection and capability its template has, for a system whose address isn't known; the attributes that only describe those are then reported as not applied. Deep Copy applies to a create, not to running it again. File Path Name and Directory Path Name are required on create (checked by the processor; their definitions are not marked required, so an Update can leave them blank).
    - Every placeholder the template declares is sent; an attribute left blank is sent as null rather than left out (Egeria keeps the literal `~{placeholder}~` text for a placeholder that is not sent). A blank required attribute stops the command before anything is sent.
    - A written Qualified Name is the new element's name; without one, the template makes it (`<technology type>::<name>`, or as above for files and folders). Category, Identifier, URL, Additional Properties, Deployed Implementation Type and Status are sent too, as replacement properties over the template's own. Only written values are sent, never a default. The endpoint, connection and capability made with the element keep names made from Server Name or Display Name, so those of two elements with the same Server Name have the same names; they are separate elements.
    - An update from the template resets Deployed Implementation Type, the status and (for a server) Identifier to the template's own. So an Update, or running a Create again, sends back the values the element has when they are not written; with Merge Update false it does not.
    - Before creating, the command reads the technology type and checks that the template is registered for it. On an Egeria without the template, the command stops with "needs Egeria 6.4+ (generic asset templates)" and creates nothing; it never falls back to another template.
    - Secrets Store Path Name is the user's choice: the path of the secrets store file the connection reads its credentials from (in a quickstart, typically the servers' own store).
    - Each has an Update command (added 2026-12-07, **requires Egeria 6.4+**), `Update Software Server Element` ... `Update Data Folder Element`, which updates an existing element from the same template through Egeria's update-from-template request (odpi/egeria #9498):
      - The element is found by the most exact identifier written, and only by that one: `GUID`, else `Qualified Name`, else the name (Server Name or Display Name). If no element has the GUID or Qualified Name written, the command stops and sends nothing; it does not try the name, which could belong to a different element. Update never creates an element; if none is found, or the one found is not of the template's type (or a subtype), the command fails and sends nothing. The `Update` form of the twelve type-specific commands works the same way, but doesn't look by name: give the GUID or Qualified Name (the file and folder commands also accept the path).
      - Choose a Qualified Name once and don't change it: Egeria keeps an element's qualified name, and these commands use it to find the element. If you change it in a document:
        - An Update without a GUID stops, because no element has the new name.
        - An Update with the GUID updates that element, which keeps its old name, with a warning. If the new name belongs to a different element, the Update stops.
        - Running a generic Create again without a GUID makes a new element, and the old one stays. With the GUID it updates that element, which keeps its old name, with a warning.
      - Only the placeholders given a value are sent. A blank attribute is left out, so the element keeps its current value. `Merge Update` false replaces the element's properties: one whose placeholder is left out is then removed.
      - The element keeps its qualified name (Egeria does not rewrite it on update), so Resource Name and Namespace Path are not required on Update.
      - Network Address, the secrets store attributes, Capability Name and Connection User Id are not offered on Update: they are not update attributes, and Egeria's update changes only the element, not its connection.
      - `Update Data File Element` and `Update Data Folder Element` take File Path Name / Directory Path Name: a value changes the element's `pathName`, a blank keeps it. The qualified name is kept, as on every Update.
      - The same template check as Create runs first ("needs Egeria 6.4+").
      - The processed output of a Create or Update is headed with the Update command (`## Update Software Server Element`, not the Open Metadata type), so it can be edited and run again. Its connection-side attributes (Network Address, ...) are reported as unknown labels on the re-run and ignored.
    - The twelve type-specific Creates also send Category, Identifier, URL, Additional Properties, Status and any other written attribute the element's type has, by the same rules as the generic ones. An attribute the type doesn't have is reported as not applied.
      - `Create Kafka Server Element`, `Create Postgres Server Element` and `Create UC Server Element` take a written Qualified Name, as the generic Creates do.
      - The other nine report a written Qualified Name as not applied. Egeria's cataloguing finds these elements by the standard name their template makes, so another name could lead to a second copy.
      - The Unity Catalog catalog, schema, table, function and volume keep their server's address in Additional Properties (`serverNetworkAddress`). It is kept when you write your own.
      - An Update, or running the Create again, keeps the values the element has when they are not written, where the template would reset them. `Merge Update` false takes the template's values.
    - Running a Create again (pyegeria 6.3.9, **requires Egeria 6.4+** for the update): the thirteen generic-template Creates and the twelve type-specific ones first look for their element, of the command's type. The generic ones and the three servers (Kafka, Postgres and UC Server) look by GUID, then Qualified Name, then name. The other nine type-specific ones look by GUID, then by the standard qualified name their template makes, which holds the path, or the server and database, or the network address, catalog, schema and name. So two folders called `landing` in different places, or two tables with the same name in different schemas, are different elements. If it is there, the command updates it from the same catalog template instead of creating a second one, and says so. A blank value, or a spec default such as Version Identifier "1.0", is left out of the update, so the element keeps its value. If the update fails, for example on an older platform, the command says so and creates nothing; if the lookup can't tell whether the element exists (several matches, or a failed lookup), nothing is created. A GUID naming an element of another type is refused; a name belonging to another type is not this element, so the create goes ahead. For a generic-template or server Create with a Qualified Name written, the lookup is by GUID, that name, and then the name the template would have made, never by display name alone: an element with the template's name is updated and keeps it, with a warning, and one that only shares the display name is left alone. If the written name belongs to an element of another type, nothing is created. The update changes the element itself, not the endpoint or connection its template made with it. Options a template update can't carry (Anchor ID, Effective From, ...) are reported as not applied, by `--validate` as well as `--process`, and the summary's Found column says Yes. The specs are `upsert: true`, so each type-specific command also accepts `Update <Type> Element`, which updates and never creates.
    - The client methods are `AutomatedCuration.update_element_from_template(element_guid, template_guid, placeholder_property_values, merge_update, merge_classifications)` and `update_element_from_generic_template(...)`. They send `placeholderPropertyValues` exactly as given: a placeholder left out keeps the element's value, `None` (JSON null) removes the property, and `""` sets it empty. Both take `properties`, a typed properties dict laid over the template's values, as `create_element_from_generic_template` takes `replacement_properties`.
- **Automation** (added 2026-10-02): Commands that set Egeria's governance engines running, via `pyegeria/omvs/automated_curation.py` (processors in `md_processing/v2/automation.py`).
  - `Initiate Governance Action Process` / `Initiate Governance Action Type`: run a process or a single action type. `Action Targets` takes one `action target name: element` pair per line; `Request Parameters` takes `name: value` pairs.
  - `Initiate Survey`: run a survey (e.g. `PostgreSQLSurvey::survey-postgres-database`) against one resource. The action target name each survey expects (`postgresDatabase`, `fileToSurvey`, ...) is read from the survey type, so it doesn't need to be supplied.
  - `Initiate Subscription`: take out a subscription to a digital product by running its subscription type (`ProvisioningActionProcess::<product>::Create Subscription::<type>`) with a `Subscription Requester` and `Destination Data Set`. This provisions the subscription, unlike `Create Digital Subscription`, which only records the element.
  - `Cancel Subscription`: run the cancel process Egeria attached to the subscription when it was provisioned (found through its resource list).
  - `Create Element`: the generic create-from-template command, moved here from Asset Maker.
- **Digital Products: subscription types and Bitol documents** (added 2026-10-05): Commands in the Digital Product Manager family that wrap `pyegeria/omvs/product_manager.py` (processors in `md_processing/v2/product_manager.py`). None is a create-or-update of a named element, so there is no `Update` form; each is safe to re-run.
  - `Create Subscription Type`: add a way to subscribe to a `Digital Product`: one-time, periodic or ongoing-update. (A subscription type is not an Egeria type, so it has no report spec.) Set `Subscription Kind` to `ONE_TIME`, `PERIODIC` (needs `Minimum Notification Interval`, in **minutes**; the old label `Subscription Notification Interval` is still accepted) or `ONGOING_UPDATE` (also needs `Monitored Resources`, typically the product's asset). Egeria creates the product's notification type and the governance action process that `Initiate Subscription` runs to provision a subscription of this type; re-running does not duplicate an existing type with the same `Identifier`: its interval is updated and missing monitored resources are added, and its name, description and service level stay as they were. `Subscription Manager`, `Subscription License Type` and `Subscription Service Level Objective` default to the Baudot subscription manager and to those the product is governed by.
  - `Import Data Contract` / `Import Data Product`: catalog an Open Data Contract Standard (ODCS) / Open Data Product Standard (ODPS) document as a `DataSharingAgreement` / a `DigitalProduct`. Re-importing the same version updates it; a new version creates new elements; a document with no `id` is skipped (reported as a failure).
  - `Publish Data Contract` / `Publish Data Product`: send such a document to an `Integration Daemon`, which passes it to the connectors that registered a Bitol listener (Advanced).
  - The document is read from the file named in `Document File` (YAML or JSON), resolved relative to the markdown file being processed, rather than written inline: YAML routinely contains `---` and `#` lines, which the extractor treats as horizontal rules and headings.
- **Schema Maker** (added 2026-09-11): The `pyegeria/omvs/schema_maker.py` surface — `Create`/`Update Schema Type` and `Create`/`Update Schema Attribute` (both upsert-capable, live-verified), `Create Schema Type From Template`/`Create Schema Attribute From Template`, 15 `Link`/`Detach` relationship command pairs (Nested Schema Attribute, Attribute for Schema, Foreign Key, External Schema Type, Map From/To Schema Type, Graph Edge, Query Target, Schema, Relational DB Schema, API Operations/Header/Request/Response, Schema Type Option — `Link Nested Schema Attribute` live-verified), and 3 `Add`/`Remove` classification pairs (Primary Key, Type Embedded Attribute, Calculated Value) on a schema attribute/column. Effectivity dates, Anchor ID, and Anchor Scope IDs are Advanced-level; everything else is Basic. `Create Display Data Container` / `Create Display Data Field` (Egeria 6.3) create the schema attributes that hold a report spec's formatters and a dashboard's sheets and placements, with `Placement Kind`, `Span`, `Presentation Style` (alias `Placement Emphasis`) and `Markdown Content`, plus `Renderer` on a container and `Input Field` on a field.

#### `Create Report`'s two Dictionary attributes, worked examples

`Create Report` (and `View Report`, for an ad-hoc run) has two Dictionary-style
attributes for supplying parameters beyond the standard 22 find/search
attributes — which one to use depends on what kind of report spec you're
targeting (see [`output-formats-and-report-specs.md`](output-formats-and-report-specs.md)
for the full find-method vs. analytic-function distinction):

- **`Analytic Parameters`** — for a report spec backed by an **analytic
  function** (a Python routine returning an already-aggregated
  count/breakdown/series, not a live Egeria query). These are **defaults**,
  not fixed pins — a caller, or a later `Update Report`, can still override
  the same keys. Values can be plain strings (`type_name: Project`), but
  also numbers, booleans, or JSON lists/dicts typed literally (`points: 12`,
  `type_map: [["Projects", "Project"], ["Terms", "GlossaryTerm"]]`) — each
  value is decoded back to its real type before the analytic function runs,
  so a list-typed parameter like `type_map` reaches the function as an
  actual list, not a string. (Fixed 2026-08-01 — before this, every value
  was stored as a literal string, so any non-scalar parameter broke the
  analytic function outright; see `PYEGERIA_ISSUES.md` ISSUE-20.)
  The report spec's analytic function itself must be a registered analytic
  function, or live in a module under an allowed prefix (`pyegeria` and
  `trellis_analytics` by default); anything else is refused when the report
  runs. If the function reports that it could not measure, the report shows
  the function's own sentence saying so, rather than an empty result. See
  [Which functions a report spec may name](output-formats-and-report-specs.md#which-functions-a-report-spec-may-name).
- **`Report Parameters`** — for a report spec backed by a **find method**
  (a live Egeria query) whose action needs a parameter that isn't part of
  the standard find/search vocabulary — most commonly a GUID identifying
  which element the report is scoped to. Unlike `Analytic Parameters`,
  keys here must match the target report spec's `required_params`/
  `optional_params` exactly (snake_case) — there's no aliasing.

  > **Implementation note** (only matters if you're debugging a Dashboard
  > Sheet placement, not for authoring): what you type is always plain
  > snake_case, matching `required_params` exactly (e.g. `collection_guid`)
  > — `Create Report` converts keys to camelCase internally when persisting
  > them into the Report's `additionalProperties`, to match the storage
  > convention every other execution parameter already uses there, and
  > converts back before the report actually runs. If a placement ever
  > reports a `Report Parameters` key as unexpectedly "missing" despite it
  > being set, this snake↔camel round trip (`_snake_to_camel()` in
  > `md_processing/v2/report.py`, `camelKey()`/`snakeKey()` in
  > egeria-workspaces-fs's `local-dashboards.html`) is the first place to
  > check.

**Example 1 — `Analytic Parameters`**, against `Analytic Demo - Catalog
Growth Trend` (an analytic-function-backed spec — `Output Format: SERIES`
renders it as a Vega-Lite line chart):

```markdown
## Create Report

### Display Name
Terms Growth (90 Days)

### Report Spec
Analytic Demo - Catalog Growth Trend

### Output Format
SERIES

### Analytic Parameters
window: 90d
points: 12
```

**Example 2 — `Report Parameters`**, against `Collection Members` (a
find-method-backed spec whose action requires `collection_guid` — without
it, the report has no way to know which collection to list members of):

```markdown
## Create Report

### Display Name
Local Dashboards Tasks

### Report Spec
Collection Members

### Output Format
TABLE

### Report Parameters
collection_guid: 0affb580-fa81-4d00-9438-b26faf11845d
```

Both attributes accept any of the three Dictionary forms described in
[Attributes](#attributes) above (simple block, list, or table) — the
`key: value` block shown here is just the most common in practice.

---

## CLI Utility: dr_egeria

The primary interface for processing Markdown files is the `dr_egeria` command.

**Usage**:
```bash
dr_egeria [OPTIONS] [INPUT_FILE]
```

**Key Options**:
- `INPUT_FILE`: The Markdown file to process (defaults to `dr_egeria_intro_part1.md` if omitted).
- `--validate`: Shortcut for `--directive validate`.
- `--process`: Shortcut for `--directive process`.
- `--advanced`: Enables advanced usage level, exposing additional attributes in templates and validation.
- `--summary-only`: Suppresses per-command diagnostic output, showing only the final summary table.
- `--debug`: Prints every Egeria API request URL and body to the console for troubleshooting.
- `--server`, `--url`: Connection details for the Egeria platform.
- `--userid`, `--user_pass`: The Egeria user to run as, and its password. They override `EGERIA_USER` and `EGERIA_USER_PASSWORD`. Elements the file creates are attributed to this user.

### Running a folder: dr_egeria_folder

`dr_egeria_folder` runs every Dr.Egeria file in a folder and its subfolders, in order, and prints a summary table at the end. It keeps going after a failure and exits with status 1 if any file failed.

```bash
dr_egeria_folder "coco-workbooks/0. data-governance-program" --validate   # check only (the default)
dr_egeria_folder "coco-workbooks/0. data-governance-program" --process    # make the changes
```

It takes the same options as `dr_egeria`, plus:

- `--results-file PATH`: also write the per-file report to `PATH`.
- `--no-manifest-userids`: ignore `userid` settings in `_batch.json` and run every file as `--userid`.

Before running, it lists each file with the user it will run as, and prints any ordering warnings (see below). The order and the run-as users come from the folder's `_batch.json` files. The Egeria Portal's automatic loading reads the same files with the same rules, so a folder runs the same way from either.

### The `_batch.json` manifest

An optional `_batch.json` in a folder controls how that folder's files run. Every field is optional.

| Field | Meaning |
| --- | --- |
| `files` | Run order. An entry is a file (`"glossary.md"`), a file in a subfolder (`"sub/x.md"`), or a whole subfolder (`"sub/"`), which runs at that position in its own order. An entry can also be an object, `{"file": "risk-register.md", "userid": "juleskeeper"}`, to set its run-as user. |
| `exclude` | Files or subfolders never to run, such as prose documents beside the command files |
| `userid` | The Egeria user this folder's files run as; subfolders inherit it |
| `displayName`, `description`, `canary`, `defaultEnabled`, `idempotent` | Used only by the Egeria Portal (see below) |

Discovery rules:

- **Unlisted content still runs.** Anything not in `files` runs after the listed items: `.md` files alphabetically, then subfolders alphabetically. Each is reported as a warning, because its position was defaulted rather than chosen. With no `_batch.json`, everything runs in that alphabetical order.
- **Always skipped,** unless named in `files`: `README.md`, and the subfolders `dr-egeria-outbox`, `egeria-outbox`, `logs`, `data`, `templates`, `__pycache__`, `.ipynb_checkpoints` and any folder starting with `.`. The outbox folders hold Dr.Egeria's processed copies of earlier runs; those still contain live commands.
- **Stale entries are skipped.** An entry that no longer exists is skipped with a warning.
- **Each file runs once.** A file reachable twice, for example listed directly and also through its folder, runs once.

**Run-as user.** The nearest declaration wins: the file's own entry, then the `userid` of the `_batch.json` in its folder, then the setting passed down from parent folders. A file with no declared user runs as `--userid`. Passwords never go in `_batch.json`. For a user named in a manifest, the password comes from `EGERIA_BOOTSTRAP_PASSWORD_<USERID>` (userid in upper case, e.g. `EGERIA_BOOTSTRAP_PASSWORD_JULESKEEPER`), else `--user_pass`.

Example, following the step order in a README that mixes files and subfolders:

```json
{
  "userid": "erinoverview",
  "files": [
    "strategic-supply-chain-analysis.md",
    "extending-the-systems-inventory/",
    {"file": "mapping-the-systems/", "userid": "peterprofile"},
    "data-field-naming/",
    "strategic-digital-products/",
    "solution-design.md",
    {"file": "software-development-governance-program.md", "userid": "pollytasker"}
  ],
  "exclude": ["founders-briefing-script.md", "strategic-supply-chain-system-matches.md"]
}
```

If a folder's README describes a load order, put that order in `files`: neither `dr_egeria_folder` nor the Portal reads READMEs.

### Automatic loading in the Egeria Portal

The Egeria Portal in [egeria-workspaces](https://github.com/odpi/egeria-workspaces) loads folders of Dr.Egeria files automatically. Each folder under its `dr-egeria-inbox` is a batch, run with the `_batch.json` rules above. The Portal adds:

- **Auto-heal.** A `canary` names one element the batch creates, e.g. `{"type": "Glossary", "name": "Employee Glossary"}`. If that element goes missing, for example after Egeria is reset, the Portal re-runs the batch.
- **Cross-folder order.** A `_folder_order.json` in `dr-egeria-inbox` lists batch names to run first, in order.
- **Batch ownership.** A subfolder that has its own symlink in `dr-egeria-inbox` runs as its own batch, and its parent skips it.
- **An admin panel** to enable batches, run them on demand, and see each file's run-as user, run status and ordering warnings.

Adding a file to a batch that is already loaded does not run it automatically. Run the batch from the admin panel, or run the folder with `dr_egeria_folder --process`.

The user guide is `DR_EGERIA_AUTO_LOADING_GUIDE.md` at the root of egeria-workspaces.

---

## Python API

In addition to the CLI, Dr.Egeria exposes two Python functions in `md_processing.dr_egeria` that let you drive processing programmatically — useful for scripting, testing, or embedding in a larger workflow or Jupyter Notebook.

### Configuration module

Both functions read connection details and paths from the `pyegeria` configuration system rather than requiring you to hard-code values. Call `load_app_config()` once at startup to load the appropriate `config.json` (or `config_workspaces.json`), then read values from `settings.Environment`.

```python
from pyegeria.core.config import load_app_config, settings, pretty_print_config

load_app_config()                              # reads config.json via env vars / .env
env = settings.Environment

print(env.egeria_view_server)                  # e.g. "qs-view-server"
print(env.egeria_view_server_url)              # e.g. "https://localhost:9443"
```

**Configuration precedence** (last wins):
1. Built-in defaults in Pydantic models
2. `config.json` (or `config_workspaces.json`) located via `PYEGERIA_CONFIG_DIRECTORY` + `PYEGERIA_CONFIG_FILE`
3. Environment variables (including a `.env` file in the working directory)

**Key environment variables for file discovery:**

| Variable                    | Purpose                                       |
|-----------------------------|-----------------------------------------------|
| `PYEGERIA_CONFIG_DIRECTORY` | Directory that contains your JSON config file |
| `PYEGERIA_CONFIG_FILE`      | Filename to load (default `config.json`)      |
| `PYEGERIA_ROOT_PATH`        | Base path for inbox/outbox/mermaid folders    |

**Use case 1 — local development / PyCharm (egeria-python repo)**

Point to `config/config.json` in the repo:

```bash
export PYEGERIA_CONFIG_DIRECTORY="/path/to/egeria-python/config"
export PYEGERIA_CONFIG_FILE="config.json"
export PYEGERIA_ROOT_PATH="/path/to/egeria-python/sample-data"
```

Or put the same lines in a `.env` file at the project root.

**Use case 2 — Egeria Workspaces (JupyterLab container)**

Switch to `config_workspaces.json`, which pre-sets `host.docker.internal` URLs and `/home/jovyan` paths:

```python
import os
os.environ["PYEGERIA_CONFIG_FILE"] = "config_workspaces.json"
# PYEGERIA_CONFIG_DIRECTORY should already point to the config folder in your workspace
```

Or export `PYEGERIA_CONFIG_FILE=config_workspaces.json` in the container's environment.

**Inspecting the effective configuration:**

```python
from pyegeria.core.config import load_app_config, pretty_print_config

load_app_config()
pretty_print_config(safe=True)   # prints a table showing every value and its source
```

---

### process_md_file (synchronous)

```python
from md_processing.dr_egeria import process_md_file

process_md_file(
    input_file,        # path to the .md file (absolute, or relative to EGERIA_INBOX_PATH)
    output_folder,     # subfolder inside EGERIA_OUTBOX_PATH for the receipt file; "" for root
    directive,         # "display" | "validate" | "process"
    server,            # Egeria view-server name
    url,               # Egeria platform URL
    userid,            # Egeria user id
    user_pass,         # Egeria user password
    parse_summary,     # "all" | "errors" | "none"  (default "none")
    attribute_logs,    # "debug" | "info" | "none"  (default "debug")
    usage_level,       # "Basic" | "Advanced"  (default None → "Basic")
    summary_only,      # True → suppress per-command output, show only summary table (default False)
    debug,             # True → log every Egeria API call URL + body (default False)
)
```

This is the simplest entry point. It creates the `EgeriaTech` client internally from the connection parameters you supply, then runs the async v2 engine and waits for it to finish. It works in a script and in a Jupyter cell.

**Example — validate a file (reading connection details from config):**

```python
import os
from pyegeria.core.config import load_app_config, settings
from md_processing.dr_egeria import process_md_file

load_app_config()
env = settings.Environment

process_md_file(
    input_file="my_glossary.md",
    output_folder="",
    directive="validate",
    server=env.egeria_view_server,
    url=env.egeria_view_server_url,
    userid=os.environ.get("EGERIA_USER", "erinoverview"),
    user_pass=os.environ["EGERIA_USER_PASSWORD"],
)
```

**Example — execute commands and write a receipt:**

```python
import os
from pyegeria.core.config import load_app_config, settings
from md_processing.dr_egeria import process_md_file

load_app_config()
env = settings.Environment

process_md_file(
    input_file="my_glossary.md",
    output_folder="receipts",
    directive="process",
    server=env.egeria_view_server,
    url=env.egeria_view_server_url,
    userid=os.environ.get("EGERIA_USER", "erinoverview"),
    user_pass=os.environ["EGERIA_USER_PASSWORD"],
    summary_only=True,
)
```

---

### process_md_file_v2 (async)

```python
import asyncio
from pyegeria import EgeriaTech
from md_processing.dr_egeria import process_md_file_v2

client = EgeriaTech(server, url, user_id=userid)
client.create_egeria_bearer_token(userid, user_pass)

asyncio.run(
    process_md_file_v2(
        input_file,        # path to the .md file
        output_folder,     # output subfolder inside EGERIA_OUTBOX_PATH; "" for root
        directive,         # "display" | "validate" | "process"
        client,            # pre-built EgeriaTech client
        parse_summary,     # "all" | "errors" | "none"  (default "none")
        attribute_logs,    # "debug" | "info" | "none"  (default "info")
        usage_level,       # "Basic" | "Advanced"  (default None → "Basic")
        summary_only,      # True → suppress per-command output (default False)
        debug,             # True → log every Egeria API call URL + body (default False)
    )
)
```

Use this form when you already have an `EgeriaTech` client (e.g., reusing a shared connection across multiple calls) or when you are working inside an existing `async` context such as a Jupyter Notebook cell using `await`.

**Example — reuse a client across multiple files:**

```python
import asyncio, os
from pyegeria import EgeriaTech
from pyegeria.core.config import load_app_config, settings
from md_processing.dr_egeria import process_md_file_v2

load_app_config()
env = settings.Environment

client = EgeriaTech(env.egeria_view_server, env.egeria_view_server_url,
                    user_id=os.environ.get("EGERIA_USER", "erinoverview"))
client.create_egeria_bearer_token(os.environ.get("EGERIA_USER", "erinoverview"),
                                  os.environ["EGERIA_USER_PASSWORD"])

files = ["glossary.md", "projects.md", "data_structures.md"]

for md_file in files:
    asyncio.run(
        process_md_file_v2(
            input_file=md_file,
            output_folder="batch-run",
            directive="process",
            client=client,
        )
    )
```

**Example — inside an async function or Jupyter cell (using `await`):**

```python
import os
from pyegeria import EgeriaTech
from pyegeria.core.config import load_app_config, settings
from md_processing.dr_egeria import process_md_file_v2

load_app_config()
env = settings.Environment

client = EgeriaTech(env.egeria_view_server, env.egeria_view_server_url,
                    user_id=os.environ.get("EGERIA_USER", "erinoverview"))
client.create_egeria_bearer_token(os.environ.get("EGERIA_USER", "erinoverview"),
                                  os.environ["EGERIA_USER_PASSWORD"])

# In a Jupyter cell, the event loop is already running — use await directly
await process_md_file_v2(
    input_file="my_glossary.md",
    output_folder="",
    directive="validate",
    client=client,
    usage_level="Advanced",
)
```

> **Note**: Jupyter kernels run their own event loop, so `asyncio.run()` raises a `RuntimeError` inside a notebook cell. Use `await` directly (as shown above), or call the sync `process_md_file(...)`, which works in a cell. Don't add `nest_asyncio` for this: it breaks asyncio on Python 3.14, and pyegeria no longer needs it. See [Sync and async](user_programming.md#sync-and-async) in the programming guide.

---

## Supporting Utilities

### Template Generation (`gen_md_cmd_templates`)

Generates a library of Markdown templates for all supported Egeria commands.

- **Usage**: `gen_md_cmd_templates [--advanced]`
- **Output**: Templates are saved to `sample-data/templates/` organized by "Family" (e.g., Governance Officer, Data Designer).

### Help Documentation (`gen_dr_help`)

Generates comprehensive Markdown help documentation describing every available command and its attributes.

- **Usage**: `gen_dr_help [--advanced]`
- **Output**: A `dr-egeria-help-<time>.md` file is written to your configured Egeria Inbox path. From pyegeria 6.3.9 the time has no colons (`2026-12-07T201205`), so the name is valid on Windows. The repository's `.gitignore` keeps generated help files under `sample-data/egeria-inbox/` out of git.

### Command Search (`dr_egeria_help`)

A CLI tool to search for Dr.Egeria command terms and their descriptions in the Egeria Glossary.

- **Usage**: `dr_egeria_help [--search <pattern>] [--mode {terminal|md|md-html}]`
- **Output**: Lists matching command terms with their summaries and detailed descriptions.

### Report Specification (`gen_report_specs`)

Converts command definitions into "FormatSets" used by the Egeria reporting engine. This ensures that the output of `View` commands in Dr.Egeria matches the expected schema.

- **Usage**: `gen_report_specs md_processing/data/compact_commands --merge`
- **Details**: 
    - The tool scans the specified directory for compact command JSON files.
    - The `--merge` flag updates the built-in report specs in `pyegeria/view/base_report_formats.py`.
    - Use `--emit code` to generate a standalone Python module.
    - Each Create command produces `<Display-Name>-DrE-Basic` and `-DrE-Advanced` specs, for example `Information-Supply-Chain-DrE-Basic`. Always use the full name with the usage-level suffix; the bare `...-DrE` name doesn't resolve.
    - Columns come from the command's attributes, which are inputs. To show values the server returns but nobody authors, such as mermaid graphs, add them to `GENERATED_EXTRA_COLUMNS` in `commands/tech/gen_report_specs.py`, keyed by command display name. They are appended to the spec's ALL format and offered as a MERMAID format, and `refresh_specs` keeps them. `Information Supply Chain` uses this for the five Egeria 6.3 ISC graphs. Don't add them as compact-spec attributes: that turns them into authorable template fields.

### Spec Validation (`validate_compact_specs`)

Validates the integrity of the compact command JSON files used by Dr.Egeria.

- **Usage**: `validate_compact_specs`
- **Checks**: Verifies that attributes are correctly defined, bundles are resolvable, and required fields are present.

### Migration Tool (`migrate_dr_egeria.py`)

A utility to convert old Dr.Egeria files (using `#` for commands) to the new hierarchy (`##` for commands). The tool is **idempotent** and safe to run multiple times on the same file.

- **Usage**: `python migrate_dr_egeria.py [-r] <path>`
- **Options**: `-r` for recursive processing of directories.

---

## Advanced Configuration

### Configuration precedence

pyegeria resolves settings in the following order — **later sources win**:

1. Built-in Pydantic model defaults
2. JSON config file (`config.json` or `config_workspaces.json`)
3. OS environment variables and `.env` file in the working directory

CLI `--server`/`--url`/`--userid` flags (when using the `dr_egeria` CLI) override the above for that run only.

### Config file selection

The JSON file to load is located using two environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `PYEGERIA_CONFIG_DIRECTORY` | `""` | Directory containing the JSON config files |
| `PYEGERIA_CONFIG_FILE` | `config.json` | Filename to load |
| `PYEGERIA_ROOT_PATH` | `sample-data` (if present) | Base path for inbox/outbox/mermaid folders |

**Local development (PyCharm / egeria-python repo)** — use `config/config.json`:
```bash
export PYEGERIA_CONFIG_DIRECTORY="/path/to/egeria-python/config"
export PYEGERIA_CONFIG_FILE="config.json"
export PYEGERIA_ROOT_PATH="/path/to/egeria-python/sample-data"
```

**Egeria Workspaces (JupyterLab container)** — use `config/config_workspaces.json`:
```bash
export PYEGERIA_CONFIG_FILE="config_workspaces.json"
# PYEGERIA_CONFIG_DIRECTORY should already point to the config folder in your workspace
```

The file `config/env` in the repository is a **reference template** listing every supported environment variable with its default value. It is **not** a `.env` file — copy and rename it to `.env` (or source it in your shell) if you want to use it directly.

### Key environment variables

**Config discovery**

| Variable | Maps to JSON key | Purpose |
|---|---|---|
| `PYEGERIA_CONFIG_DIRECTORY` | `Pyegeria Config Directory` | Directory containing the JSON config file |
| `PYEGERIA_CONFIG_FILE` | `Egeria Config File` | JSON filename to load |
| `PYEGERIA_ROOT_PATH` | `Pyegeria Root` | Base path for inbox/outbox/mermaid folders |

**Egeria endpoints**

| Variable | Maps to JSON key | Purpose |
|---|---|---|
| `EGERIA_PLATFORM_URL` | `Egeria Platform URL` | Platform URL |
| `EGERIA_VIEW_SERVER` | `Egeria View Server` | View-server name |
| `EGERIA_VIEW_SERVER_URL` | `Egeria View Server URL` | View-server URL |
| `EGERIA_INTEGRATION_DAEMON` | `Egeria Integration Daemon` | Integration daemon name |
| `EGERIA_INTEGRATION_DAEMON_URL` | `Egeria Integration Daemon URL` | Integration daemon URL |
| `EGERIA_ENGINE_HOST` | `Egeria Engine Host` | Engine host name |
| `EGERIA_ENGINE_HOST_URL` | `Egeria Engine Host URL` | Engine host URL |
| `EGERIA_METADATA_STORE` | `Egeria Metadata Store` | Metadata store name |
| `EGERIA_KAFKA` | `Egeria Kafka Endpoint` | Kafka broker endpoint |

**Inbox / Outbox paths**

| Variable | Maps to JSON key | Purpose |
|---|---|---|
| `EGERIA_INBOX` | `Egeria Inbox` | General inbox base folder |
| `EGERIA_OUTBOX` | `Egeria Outbox` | General outbox base folder |
| `DR_EGERIA_INBOX_PATH` | `Dr.Egeria Inbox` | Dr.Egeria input folder (primary) |
| `DR_EGERIA_OUTBOX_PATH` | `Dr.Egeria Outbox` | Dr.Egeria output/receipt folder (primary) |
| `EGERIA_GLOSSARY_PATH` | `Egeria Glossary Path` | Glossary folder |
| `EGERIA_MERMAID_FOLDER` | `Egeria Mermaid Folder` | Mermaid graph output folder |

> **Note**: `EGERIA_INBOX_PATH` and `EGERIA_OUTBOX_PATH` are accepted as fallbacks for `DR_EGERIA_INBOX_PATH` / `DR_EGERIA_OUTBOX_PATH` for backward compatibility, but the `DR_EGERIA_*` names are preferred.

**User and display**

| Variable | Maps to JSON key | Purpose |
|---|---|---|
| `EGERIA_USER` | `user_name` (User Profile) | Egeria user id |
| `EGERIA_USER_PASSWORD` | `user_pwd` (User Profile) | Egeria user password |
| `EGERIA_USAGE_LEVEL` | `Egeria Usage Level` | `Basic` or `Advanced` |
| `EGERIA_JUPYTER` | `Egeria Jupyter` | `True` for notebook-friendly Rich output |
| `PYEGERIA_NORMALIZE_MERMAID` | `Egeria Normalize Mermaid` | `False` to preserve native Egeria Mermaid syntax |
| `CONSOLE_WIDTH` | `Console Width` | Console output width (characters) |

**Logging**

| Variable | Maps to JSON key | Purpose |
|---|---|---|
| `PYEGERIA_ENABLE_LOGGING` | `enable_logging` | `True` to enable file logging |
| `PYEGERIA_LOG_DIRECTORY` | `log_directory` | Directory for log files |
| `PYEGERIA_CONSOLE_LOG_LVL` | `console_logging_level` | Console log level (`ERROR`, `WARNING`, etc.) |
| `PYEGERIA_FILE_LOG_LVL` | `file_logging_level` | File log level |
| `PYEGERIA_CONSOLE_FILTER_LEVELS` | `console_filter_levels` | Comma-separated levels to display |

Call `pretty_print_config(safe=True)` from `pyegeria.core.config` to see the effective value and source (`default`, `config`, or `env`) of every setting at runtime.

---

## Jupyter Notebook Support

Dr.Egeria also supports processing commands within Jupyter Notebooks (.ipynb).

**Usage**:
```bash
dr_egeria_jupyter [OPTIONS] [INPUT_FILE]
```

The processor extracts Markdown cells from the notebook, processes them similarly to standard Markdown files, and generates a new notebook containing the results.
