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

## Right-Hand Pane — Detail View (`SelectionOverviewScreen`)

Populated via the `shop_for_data_callback()` after the user selects a row in the left nav.
The `selection_type` string returned by `ShopForDataScreen` determines which builder runs.

### Glossary selected → `build_glossary_details()`

| Action | pyegeria Call | Notes | Suggested Call | Comments |
|---|---|---|---|---|
| Build folder/term tree | _(none — reuses pre-fetched data)_ | Parses `self.glossary_data_extract` loaded during left-nav population; no additional API call | | |

### Digital Product Catalog selected → `build_catalog_details()`

| Action | pyegeria Call | Report Spec / Method | Key Parameters | Suggested Call | Comments |
|---|---|---|---|---|---|
| Load catalog items | `exec_report_spec()` | `format_set_name="Digital-Product-Catalog"` | `search_string=<qname>`, `filter_string=<qname>` | | |
| Find the data set for a DigitalProduct member | `Egeria.find_tabular_data_sets()` | _(direct method, paged through `paging_support.lookup`)_ | `search_string=<membership_qname>`, `page_size=25`, `graph_query_depth=0`, `output_format="DICT"`; the first row's GUID is used | | |
| Retrieve its sample data | `Egeria.get_tabular_data_set()` | _(direct method)_ | `tabular_data_set_guid=<guid>`, `start_from_row=0`, `max_row_count=10`, `output_format="MD"` | | |

### Data Dictionary selected → `build_dictionary_details()`

| Action | pyegeria Call | Report Spec / Method | Key Parameters | Suggested Call | Comments |
|---|---|---|---|---|---|
| Load dictionary terms | `exec_report_spec()` | `format_set_name="Data-Dictionaries"` | `search_string=<qname>`, `filter_string=<qname>` | | |

### Business Domain selected → `build_domain_details()`

| Action | pyegeria Call | Report Spec / Method | Key Parameters | Suggested Call | Comments |
|---|---|---|---|---|---|
| Load domain structure | `exec_report_spec()` | `format_set_name="BusinessCapabilities"` | `search_string=<qname>`, `filter_string=<qname>` | | |

### Root Collection selected → `build_root_collection_details()`

| Action | pyegeria Call | Notes | Suggested Call | Comments |
|---|---|---|---|---|
| Build member tree | _(none — reuses pre-fetched data)_ | Parses `self.collections` loaded during left-nav population; no additional API call | | |

---

## Overview Screens (`SelectionOverviewScreen`, `SearchForTermScreen`)

| Action | pyegeria Call | Report Spec | Comments |
|---|---|---|---|
| Glossary term details | `exec_report_spec()` | `Glossary-Terms` | Also used by the term search (`ctrl+g`, `SearchForTermScreen`) |
| Digital product details | `exec_report_spec()` | `Digital-Products-MyE` | |
| Data dictionary details | `exec_report_spec()` | `Data-Dictionaries` | |
| Business domain details | `exec_report_spec()` | `BusinessCapabilities` | |
| Data specification details | `exec_report_spec()` | `Data-Specification` | |
| Root collection details | `exec_report_spec()` | `Collections` | |

---

## Subscribe Action (`overview_callback` → r_code 211)

Triggered when the user asks to subscribe (`ctrl+u`) on the Shop for Data, overview or data view screens. The user
fills in `CreateSubscriptionRequestScreen`, then:

| Action | pyegeria Call | Key Parameters | Suggested Call | Comments |
|---|---|---|---|---|
| Create digital subscription | `ProductManager.create_digital_subscription()` | `body` (`NewElementRequestBody` with `DigitalSubscriptionProperties`) | | |
| Link the subscription to the item | `ProductManager.link_agreement_item()` | `agreement_guid=<subscription>`, `agreement_item_guid=<item>` | | |
| Link the user as subscriber | `ProductManager.link_subscriber()` | `subscriber_guid=<user profile>`, `subscription_guid=<subscription>` | | |

---

## Sample Data Action (`overview_callback` → r_code 212)

Triggered by **Sample Data** (`ctrl+l`) on the Shop for Data screen with a digital product highlighted: the data
set is found with `Egeria.find_tabular_data_sets()` (by qualified name, then by display name if none matches) and
its first 10 rows read with `Egeria.get_tabular_data_set()`, as for the catalog detail view above.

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
