# Catalog (Shop for Data) — pyegeria API Call Reference

This document maps each UI function in the **Catalogs / Shop for Data** flow of `my_profile.py`
to the underlying pyegeria API calls it makes.

---

## Left Navigation Pane — Catalog Chooser (`ShopForDataScreen`)

Populated when the user selects **"Catalogs/Shop for Data"** from the main menu option list.
The screen is pushed straight away; each of the five tables is filled by its own background thread worker
(`@work(thread=True)`, one worker group per table) and shows a loading indicator until its data arrives.

| Table | pyegeria Call | Report Spec / Method | Key Parameters | Suggested Call | Comments |
|---|---|---|---|---|---|
| Glossaries | `exec_report_spec()` | `format_set_name="Glossaries"` | `search_string="*"` | | |
| Digital Product Catalog | `exec_report_spec()` | `format_set_name="Digital-Product-Catalog-MyE"` | `search_string="*"`, `metadata_element_type="DigitalProductCatalog"` | | |
| Data Dictionaries | `exec_report_spec()` | `format_set_name="Data-Dictionaries"` | `search_string="*"` | | |
| Business Domains | `exec_report_spec()` | `format_set_name="BusinessCapabilities"` | `search_string="*"` | | |
| Root Collections | `exec_report_spec()` | `format_set_name="BasicCollections"` | `search_string="RootCollection"` | | |

All five calls use `output_format="DICT"` and `graph_query_depth=0`, and share the same `view_server`, `view_url`, `user`, and `user_pass` from app config.

---

## Overview (`SelectionOverviewScreen`, `CatalogMixin` in `catalog_handler.py`)

Opened on top of Shop for Data when the user selects a row. The same calls serve all five kinds.

| Action | pyegeria Call | Key Parameters | Comments |
|---|---|---|---|
| Read the selected item | `Egeria.get_element_by_guid()` | `graph_query_depth=0` | A glossary's table lists no GUID, so it uses `get_element_by_unique_name()` |
| Read what is inside an item | `Egeria.get_collection_members()` | `graph_query_depth=0`, paged with `read_all` | Once for each folder, when it is first opened |
| Find a product's data set | `Egeria.get_collection_members()` | `graph_query_depth=0`, paged with `lookup` | Stops at the first `TabularDataSet` or `TabularDataSetCollection` member; "doesn't publish sample data" only at a confirmed end |
| Read its first rows | `Egeria.get_tabular_data_set()` | `start_from_row=0`, `max_row_count=10` | |

The term search (`ctrl+g`, `SearchForTermScreen`) uses `exec_report_spec()` with `Glossary-Terms`.

---

## Subscribe Action (r_code 211)

Triggered when the user asks to subscribe (`ctrl+u`) on the Shop for Data, overview or data view screens. The user
fills in `CreateSubscriptionRequestScreen`, then:

| Action | pyegeria Call | Key Parameters | Suggested Call | Comments |
|---|---|---|---|---|
| Create digital subscription | `ProductManager.create_digital_subscription()` | `body` (`NewElementRequestBody` with `DigitalSubscriptionProperties`) | | |
| Link the subscription to the item | `ProductManager.link_agreement_item()` | `agreement_guid=<subscription>`, `agreement_item_guid=<item>` | | |
| Link the user as subscriber | `ProductManager.link_subscriber()` | `subscriber_guid=<user profile>`, `subscription_guid=<subscription>` | | |

---

## Sample Data Action (r_code 212)

Triggered by **Sample Data** (`ctrl+l`) on the Shop for Data screen with a digital product highlighted: the data
set is found with `Egeria.find_tabular_data_sets()` (by qualified name, then by display name if none matches) and
its first 10 rows read with `Egeria.get_tabular_data_set()`.

---

## Supporting Flows (Main Screen / App Startup)

These run on app mount, before the catalog screen is reached.

| Function | pyegeria Call | Report Spec / Method | Key Parameters | Suggested Call | Comments |
|---|---|---|---|---|---|
| Load user profile | `MyProfile._async_get_my_profile()` | _(read once as JSON)_ | `output_format="JSON"` | | Formatted locally with `_generate_my_profile_output(..., "DICT", "My-User-MD")` |
| Load user identities | _(no extra call)_ | `report_spec="User-Identities"` | | | Formatted locally from the same JSON profile with `_generate_my_profile_output` |
| Open a role's team (on role row select) | `get_actor_role_by_guid()` | `output_format="JSON"` | `guid=<role GUID>` | `graph_query_depth=1` | |
| Open a team (details, members and roles) | `get_actor_profile_by_guid()`, then `get_actor_role_by_guid()` per role | `output_format="JSON"` | `guid=<team GUID>` | `graph_query_depth=1` | |

---

## Technology Types Flow (separate from catalog)

| Function | pyegeria Call | Key Parameters | Suggested Call | Comments |
|---|---|---|---|---|
| Populate tech-type tree (left nav) | `AutomatedCuration._async_get_tech_type_hierarchy()` | `filter_string="*"` | | |
| Load tech-type detail (right pane) | `AutomatedCuration.get_tech_type_detail()` | `filter_string=<selected_t_node>`, `output_format="JSON"` | | |
| Create element from template | `AutomatedCuration.create_elem_from_template()` | `body=<request_body>` (includes `templateGUID`, `placeholderPropertyValues`) | | |
| Start a governance action process | `AutomatedCuration.initiate_gov_action_process()` | the process's qualified name and request parameters | | |

---

## Client Classes Used

| Client Class | Used For |
|---|---|
| `MyProfile` | User profile and identity retrieval |
| `AutomatedCuration` | Technology type hierarchy, template instantiation and starting governance action processes |
| `Egeria` | Tabular data set lookup and sample data rows; technology type detail |
| `ProductManager` | Creating digital subscriptions and linking them to the item and the subscriber |
| `exec_report_spec()` | All report-spec-driven lookups (glossaries, catalogs, dictionaries, domains, data specifications, collections, glossary terms, team members) |
