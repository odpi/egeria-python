from md_processing.md_processing_utils.md_processing_constants import load_commands

# Ensure compact command specs are loaded before any v2 processing
load_commands()

# Analytic Function Demo report specs (pyegeria.view.analytic_demo_specs) ship in the
# report-spec seed (builtin tier, RS-EGERIA-TIER stage 2); any other extra report-spec
# source is auto-loaded by get_report_registry() itself (CONFIG tier, through
# `pyegeria.report_specs` entry points, ISSUE-173) the first time anything calls it. No
# explicit registration call needed here.
"""
This is an ongoing experiment in parsing and playing with Dr.Egeria docs
"""
import os
import sys
import uuid
from typing import Type, Callable
import re

from loguru import logger
from rich.console import Console
from rich.table import Table
from rich.box import Box
from rich.markdown import Markdown

import asyncio
from md_processing import (process_provenance_command, get_current_datetime_string)
from md_processing.md_processing_utils.common_md_proc_utils import set_parse_summary_mode, set_usage_level
from md_processing.md_processing_utils.common_md_utils import set_attribute_log_level
from md_processing.md_processing_utils.md_processing_constants import PROJECT_SUBTYPES, COLLECTION_SUBTYPES
from md_processing.v2.not_supported import NOT_SUPPORTED_YET, NotSupportedYetProcessor
from md_processing.v2 import (
    UniversalExtractor, V2Dispatcher, AsyncBaseCommandProcessor,
    TermProcessor, TermRelationshipProcessor, GlossaryClassifyProcessor, QuestionProcessor, TermAsContextProcessor,
    DataCollectionProcessor, DataStructureProcessor, DataFieldProcessor, DataClassProcessor,
    BlueprintProcessor, ComponentProcessor, SupplyChainProcessor, SolutionLinkProcessor,
    SolutionArchitectProcessor,
    ProjectProcessor, ProjectLinkProcessor,
    CollectionManagerProcessor, CSVElementProcessor, CollectionLinkProcessor,
    GovernanceProcessor, GovernanceLinkProcessor, GovernanceContextProcessor,
    FeedbackProcessor, TagProcessor, ExternalReferenceProcessor, FeedbackLinkProcessor,
    ViewProcessor, ActorManagerProcessor, ActorManagerLinkProcessor,
    ActionProcessStepLinkProcessor, ActionExecutorTargetLinkProcessor,
    CreateDashboardSheetProcessor, LinkReportToDashboardSheetProcessor,
    AddTextOnDashboardSheetProcessor, ReportProcessor, DashboardProcessor,
    StatementOfApplicabilityProcessor, ControlApplicabilityLinkProcessor,
    SurveyReportProcessor, SecurityFindingProcessor,
    SavedQueryProcessor, SmartQueryLinkProcessor,
    CurationClassifyProcessor, CurationLinkProcessor, CLASSIFICATION_METHODS,
    ReferenceDataLinkProcessor, ValidMetadataValueProcessor, ReferenceDataElementProcessor, ValidValueLinkProcessor,
    EmbeddedProcessProcessor, InitiateEngineActionProcessor, CancelEngineActionProcessor,
    LineageLinkProcessor, UpdateLineageRelationshipProcessor,
    AssetMakerProcessor,
    InitiateGovernanceActionProcessProcessor, InitiateGovernanceActionTypeProcessor, InitiateSurveyProcessor,
    InitiateSubscriptionProcessor, CancelSubscriptionProcessor,
    SubscriptionTypeProcessor, BitolDocumentProcessor,
    SchemaElementProcessor, SchemaTemplateProcessor, SchemaLinkProcessor, SchemaClassificationProcessor,
)
from md_processing.v2.metadata_expert import (
    TypeDefProcessor, EnumDefProcessor, CountMetadataElementsProcessor, PublishMetadataElementProcessor,
    InstanceProcessor, InstanceRelationshipProcessor, InstanceClassificationProcessor,
)

from pyegeria import settings, EgeriaTech, PyegeriaException, print_basic_exception, print_validation_error
from pyegeria.core.config import settings, resolve_egeria_credentials
from pyegeria.core.async_runner import run_sync

# Configure logging - module level default
log_format = "{time} | {level} | {function} | {line} | {message} | {extra}"

# Only configure logging if we are running as main
if __name__ == "__main__":
    logger.remove()
    logger.add(sys.stderr, level="WARNING", format=log_format, colorize=True)
    logger.add("debug_log.log", rotation="1 day", retention="1 week", compression="zip", level="WARNING", format=log_format,
               colorize=True)

# Load configuration from config/config.json with environment variable overrides
app_config = settings.Environment

# Get configuration values with environment variable fallbacks
EGERIA_METADATA_STORE = app_config.egeria_metadata_store
EGERIA_KAFKA_ENDPOINT = app_config.egeria_kafka_endpoint
EGERIA_PLATFORM_URL = app_config.egeria_platform_url
EGERIA_VIEW_SERVER = app_config.egeria_view_server
EGERIA_VIEW_SERVER_URL = app_config.egeria_view_server_url
EGERIA_INTEGRATION_DAEMON = app_config.egeria_integration_daemon
EGERIA_INTEGRATION_DAEMON_URL = app_config.egeria_integration_daemon_url
EGERIA_WIDTH = int(settings.Environment.egeria_width or 220)
console = Console(width=EGERIA_WIDTH)
EGERIA_JUPYTER = bool(settings.Environment.egeria_jupyter)
EGERIA_GLOSSARY_PATH = app_config.egeria_glossary_path
EGERIA_ROOT_PATH = app_config.pyegeria_root
EGERIA_INBOX_PATH = app_config.dr_egeria_inbox
EGERIA_OUTBOX_PATH = app_config.dr_egeria_outbox

# User credentials and admin credentials are only from environment variables (not stored in config for security)
EGERIA_ADMIN_USER = os.environ.get("ADMIN_USER")  # PY-35: no built-in admin user
EGERIA_ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")  # PY-35: no built-in admin password
# Same precedence as the dr_egeria CLI: env, then config.json / .env, then defaults (ISSUE-161).
EGERIA_USER, EGERIA_USER_PASSWORD = resolve_egeria_credentials()

# Legacy environment variables (deprecated, kept for backward compatibility)
EGERIA_HOME_GLOSSARY_GUID = os.environ.get("EGERIA_HOME_GLOSSARY_GUID", None)

# dr_egeria's exit status (also process_md_file_v2's return value). Before 2026-12-10 it always exited 0,
# so a caller recording "ok" learnt only that the process ended.
EXIT_OK = 0                # every command succeeded (an unchanged element is a success)
EXIT_COMMANDS_FAILED = 1   # the file ran, and one or more commands failed or never ran (still deferred)
EXIT_INPUT_ERROR = 2       # the input file or folder wasn't found or couldn't be read (Click's usage errors are 2 too)
EXIT_NO_COMMANDS = 3       # the file holds no Dr.Egeria command that could be parsed
EXIT_RUN_FAILED = 4        # the run couldn't complete: sign-in or connection failure, or the batch itself failed


def register_actor_manager_processors(register_processor: Callable[[str, Type[AsyncBaseCommandProcessor]], None]) -> None:
    """Register actor manager processors from compact command specs."""
    from md_processing.md_processing_utils.md_processing_constants import (
        COMMAND_DEFINITIONS,
        load_commands,
    )

    load_commands()
    specs = COMMAND_DEFINITIONS.get("Command Specifications", {})
    link_verbs = {"Link", "Attach", "Add", "Detach", "Unlink", "Remove"}

    for base_name, spec in specs.items():
        if not isinstance(spec, dict):
            continue
        if spec.get("family") != "Actor Manager":
            continue
        
        # Determine processor class
        verb = base_name.split(" ", 1)[0]
        if verb in link_verbs:
            processor_cls = ActorManagerLinkProcessor
        else:
            processor_cls = ActorManagerProcessor
            
        register_processor(base_name, processor_cls)


def register_solution_architect_processors(register_processor: Callable[[str, Type[AsyncBaseCommandProcessor]], None]) -> None:
    """Register solution architect processors from compact command specs."""
    from md_processing.md_processing_utils.md_processing_constants import (
        COMMAND_DEFINITIONS,
        build_command_variants,
        load_commands,
    )

    load_commands()
    specs = COMMAND_DEFINITIONS.get("Command Specifications", {})
    link_verbs = {"Link", "Attach", "Add", "Detach", "Unlink", "Remove"}

    for base_name, spec in specs.items():
        if not isinstance(spec, dict):
            continue
        if spec.get("family") != "Solution Architect":
            continue
        
        variants = build_command_variants(base_name, spec)
        
        # Determine processor class
        if base_name.split(" ", 1)[0] in link_verbs:
            processor_cls = SolutionLinkProcessor
        elif "Boundary" in base_name:
            # Create Solution Boundary / Create Design Model Boundary (odpi/egeria#9465). Members are added with the
            # existing Collection Membership command, so the boundary needs no member sync of its own.
            processor_cls = SolutionArchitectProcessor
        elif "Blueprint" in base_name:
            processor_cls = BlueprintProcessor
        elif "Component" in base_name and "Link" not in base_name:
            processor_cls = ComponentProcessor
        elif "Information Supply Chain" in base_name and "Link" not in base_name:
            processor_cls = SupplyChainProcessor
        else:
            processor_cls = SolutionArchitectProcessor
            
        register_processor(base_name, processor_cls)

def register_governance_processors(register_processor: Callable[[str, Type[AsyncBaseCommandProcessor]], None]) -> None:
    """Register governance processors from compact command specs to avoid hard-coded drift."""
    from md_processing.md_processing_utils.md_processing_constants import (
        COMMAND_DEFINITIONS,
        build_command_variants,
        load_commands,
    )

    load_commands()
    specs = COMMAND_DEFINITIONS.get("Command Specifications", {})
    link_verbs = {"Link", "Attach", "Add", "Detach", "Unlink", "Remove"}

    for base_name, spec in specs.items():
        if not isinstance(spec, dict):
            continue
        family = spec.get("family")
        if family not in ("Governance Officer", "Action Author"):
            continue

        verb = base_name.split(" ", 1)[0]
        om_type = spec.get("OM_TYPE")
        if family == "Action Author" and om_type in ("GovernanceActionProcessFlow", "NextGovernanceActionProcessStep"):
            # Link/Unlink First/Next Process Step call a different OMVS
            # client (action_author.setup_first/next_action_process_step,
            # remove_first/next_action_process_step) with distinct
            # relationship properties (guard/requestParameters/
            # mandatoryGuard) than the generic peer-link mechanism
            # GovernanceLinkProcessor implements.
            processor_cls = ActionProcessStepLinkProcessor
        elif family == "Action Author" and om_type in ("GovernanceActionExecutor", "TargetForGovernanceAction"):
            # Link Action to Action Executor / Link Action to Target call
            # action_author.link_governance_action_executor /
            # link_target_for_governance_action directly, with their own
            # dedicated relationship properties (requestType/filters/maps,
            # actionTargetName) that PeerDefinitionProperties has no room for.
            processor_cls = ActionExecutorTargetLinkProcessor
        elif verb in link_verbs:
            processor_cls = GovernanceLinkProcessor
        else:
            processor_cls = GovernanceProcessor

        variants = build_command_variants(base_name, spec)
        for variant in variants:
            register_processor(variant, processor_cls)

    # Context retrieval is not in compact command specs; keep explicit registration.
    register_processor("View Governance Definition Context", GovernanceContextProcessor)

    # Embedded Process / Engine Action (Action Author family) -- these three
    # commands need bespoke processors (AssetMaker generic-asset create for
    # EmbeddedProcess; AutomatedCuration.initiate_engine_action/
    # cancel_engine_action for the other two), not the family's default
    # GovernanceProcessor/GovernanceLinkProcessor path above, so re-register
    # them explicitly here -- same pattern as "Create Report"/"Update Report"
    # overriding their own family's generic walker further down.
    register_processor("Create Embedded Process", EmbeddedProcessProcessor)
    register_processor("Initiate Engine Action", InitiateEngineActionProcessor)
    register_processor("Cancel Engine Action", CancelEngineActionProcessor)


# OM_TYPEs handled by CurationLinkProcessor.apply_changes(); anything in the
# Curation family whose OM_TYPE is in neither this set nor CLASSIFICATION_METHODS
# (Class Word / Modifier / Policy Management Point) is left unregistered on
# purpose -- no backing pyegeria method exists, so it stays parse-only.
CURATION_LINK_OM_TYPES = {
    "ScopedBy", "SemanticAssignment", "SemanticDefinition", "PeerDuplicateLink",
    "ConsolidatedDuplicateLink", "ResourceList", "MoreInformation", "SearchKeywordLink",
}


def register_curation_processors(register_processor: Callable[[str, Type[AsyncBaseCommandProcessor]], None]) -> None:
    """Register Curation family processors from compact command specs."""
    from md_processing.md_processing_utils.md_processing_constants import (
        COMMAND_DEFINITIONS,
        build_command_variants,
        load_commands,
    )

    load_commands()
    specs = COMMAND_DEFINITIONS.get("Command Specifications", {})

    for base_name, spec in specs.items():
        if not isinstance(spec, dict):
            continue
        if spec.get("family") != "Curation":
            continue

        om_type = spec.get("OM_TYPE")
        if om_type in CLASSIFICATION_METHODS:
            processor_cls = CurationClassifyProcessor
        elif om_type in CURATION_LINK_OM_TYPES:
            processor_cls = CurationLinkProcessor
        else:
            # Tier 3 -- no backing pyegeria method (Class Word/Modifier/Policy
            # Management Point) or unrecognized OM_TYPE. Leave parse-only.
            continue

        variants = build_command_variants(base_name, spec)
        for variant in variants:
            register_processor(variant, processor_cls)


def normalize_command_key(key: str) -> str:
    """Collapse whitespace and strip for consistent command matching."""
    import re
    return re.sub(r'\s+', ' ', key).strip() if key else key

def register_processor(dispatcher: V2Dispatcher, base_command: str, processor_cls: Type[AsyncBaseCommandProcessor]):
    """Register a processor for a command and its variants/aliases."""
    from md_processing.md_processing_utils.md_processing_constants import (build_command_variants, get_command_spec,
                                                                           listed_name_owner, resolve_command_spec)

    canonical_name, _ = resolve_command_spec(base_command)
    spec = get_command_spec(base_command)
    registered = set()
    
    names_to_register = [base_command]
    if spec:
        names_to_register.append(spec.get('display_name', ''))
        alt_names = spec.get('alternate_names', [])
        if isinstance(alt_names, str):
            alt_names = [item.strip() for item in alt_names.split(";") if item.strip()]
        names_to_register.extend(alt_names)

    for name in names_to_register:
        key = normalize_command_key(name)
        if key and key not in registered:
            dispatcher.register(key, processor_cls)
            registered.add(key)
            
    if spec:
        for variant in build_command_variants(base_command, spec):
            vkey = normalize_command_key(variant)
            if (dispatcher.processors.get(vkey, processor_cls) is not processor_cls
                    and listed_name_owner(vkey) not in (None, canonical_name)):
                continue    # another command lists this name as its own: Add Comment is Create Comment, not Attach
            if vkey and vkey not in registered:
                dispatcher.register(vkey, processor_cls)
                registered.add(vkey)
    if not spec:
        key = normalize_command_key(base_command)
        if key:
            dispatcher.register(key, processor_cls)

def setup_dispatcher(client: EgeriaTech) -> V2Dispatcher:
    """Create and configure a V2Dispatcher with all registered processors."""
    dispatcher = V2Dispatcher(client)
    
    def reg(base, cls):
        register_processor(dispatcher, base, cls)

    # Glossary
    reg("Create Glossary Term", TermProcessor)
    reg("Link Term-Term Relationship", TermRelationshipProcessor)
    reg("Unlink Term-Term Relationship", TermRelationshipProcessor)
    reg("Remove Term-Term Relationship", TermRelationshipProcessor)
    reg("Detach Term-Term Relationship", TermRelationshipProcessor)
    reg("Link Term as Context", TermAsContextProcessor)
    reg("Detach Term as Context", TermAsContextProcessor)
    reg("Classify Term as Question", GlossaryClassifyProcessor)
    reg("Declassify Term as Question", GlossaryClassifyProcessor)
    reg("Classify Term as Element Supplement", GlossaryClassifyProcessor)
    reg("Declassify Term as Element Supplement", GlossaryClassifyProcessor)
    reg("Create Question", QuestionProcessor)
    reg("Link Perspective to Question", ActorManagerLinkProcessor)

    # Data Designer
    from md_processing.v2.data_designer import (
        DataValueSpecificationProcessor, DataClassProcessor, DataStructureProcessor, DataFieldProcessor, DataGrainProcessor,
        DataDesignerLinkProcessor, DataFieldPrimaryKeyProcessor,
        AssignDataValueSpecificationProcessor
    )

    reg("Create Data Specification", DataCollectionProcessor)
    reg("Create Data Dictionary", DataCollectionProcessor)
    reg("Create Data Structure", DataStructureProcessor)
    reg("Create Data Field", DataFieldProcessor)
    reg("Create Data Class", DataClassProcessor)
    reg("Create Data Value Specification", DataValueSpecificationProcessor)
    reg("Update Data Value Specification", DataValueSpecificationProcessor)
    reg("Create Data Grain", DataGrainProcessor)
    reg("Create Measurement Specification", DataValueSpecificationProcessor)
    reg("Update Measurement Specification", DataValueSpecificationProcessor)
    # Relationship commands: one table-driven processor keyed by OM_TYPE
    # (DATA_DESIGNER_LINKS). Each reg() also routes the Detach/Unlink/Remove
    # phrasings, which the processor branches on.
    for link_command in ("Link Data Field", "Link Data Field to Data Structure", "Link Nested Data Field",
                         "Link Schema Attribute Definition", "Link Schema Type Definition",
                         "Link Data Value Definition", "Link Data Value Composition",
                         "Link Data Class Composition", "Link Certification Type to Data Structure",
                         "Link Basis Data Field", "Link As Of Data Field",
                         "Link Report Type Instance", "Link Report Run Of"):
        reg(link_command, DataDesignerLinkProcessor)
    reg("Classify Data Field as Primary Key", DataFieldPrimaryKeyProcessor)
    reg("Declassify Data Field as Primary Key", DataFieldPrimaryKeyProcessor)
    # "Assign Data Value Specification" (verb Attach/Link/Add) and "Detach
    # Data Value Specification from Element" (verb Detach/Unlink/Remove) both
    # route to the same AssignDataValueSpecificationProcessor, which branches
    # on self.command.verb -- see its docstring. They can't be separate
    # processor classes: the "to Element"/"from Element" noun pair both
    # expand, via LINK_VERBS, to the identical set of six verb phrasings
    # (register_processor -> build_command_variants), so whichever reg() call
    # ran last would silently claim both keys regardless of which processor
    # class was intended for which verb.
    reg("Detach Data Value Specification from Element", AssignDataValueSpecificationProcessor)
    reg("Assign Data Value Specification", AssignDataValueSpecificationProcessor)

    # Solution Architect (spec-driven to keep coverage aligned with compact commands)
    register_solution_architect_processors(reg)

    # Project
    reg("Create Project", ProjectProcessor)
    reg("Link Project Dependency", ProjectLinkProcessor)
    reg("Link Project Hierarchy", ProjectLinkProcessor)

    for proj_type in PROJECT_SUBTYPES:
        reg(f"Create {proj_type}", ProjectProcessor)
        reg(f"Update {proj_type}", ProjectProcessor)

    # Collection Manager
    for coll_type in COLLECTION_SUBTYPES:
        reg(f"Create {coll_type}", CollectionManagerProcessor)
        reg(f"Update {coll_type}", CollectionManagerProcessor)

    reg("Create CSV Element", CSVElementProcessor)
    # The Digital Product Manager spec names it "Create CSV File"; nothing was registered for that name.
    reg("Create CSV File", CSVElementProcessor)
    # Specs Dr.Egeria offers but can't create as written: say why instead of "No processor registered".
    for command in NOT_SUPPORTED_YET:
        reg(command, NotSupportedYetProcessor)
    reg("Add Member to Collection", CollectionLinkProcessor)
    reg("Link Agreement Item", CollectionLinkProcessor)
    reg("Link Agreement Actor", CollectionLinkProcessor)
    reg("Link Product Dependency", CollectionLinkProcessor)
    reg("Link Product-Product", CollectionLinkProcessor)
    reg("Attach Collection to Resource", CollectionLinkProcessor)
    reg("Link Digital Subscriber", CollectionLinkProcessor)
    reg("Link Data Description", CollectionLinkProcessor)
    reg("Link Business Capability Dependency", CollectionLinkProcessor)
    reg("Detach Business Capability Dependency", CollectionLinkProcessor)
    reg("Link Digital Support", CollectionLinkProcessor)
    reg("Detach Digital Support", CollectionLinkProcessor)

    # Governance (spec-driven to keep coverage aligned with compact commands)
    register_governance_processors(reg)

    # "Update Certification"/"Update License" -- register_governance_processors()'s
    # family loop routes by the base command's own verb (Link/Attach/Add ->
    # GovernanceLinkProcessor, everything else -> GovernanceProcessor, the
    # governance-*definition*-element processor), so these two Update-a-
    # relationship commands would otherwise be silently misrouted there.
    # Override explicitly, same pattern as "Create Embedded Process"/
    # "Initiate Engine Action" above overriding their own family's generic
    # walker (ISSUE-68: Certification/License are MULTI_LINK, need their own
    # relationship GUID to target one instance for update).
    reg("Update Certification", GovernanceLinkProcessor)
    reg("Update License", GovernanceLinkProcessor)

    # Egeria 6.4 Decisions (odpi/egeria#9463): Decision, Outcome and Assessment have their own
    # GovernanceOfficer requests, so override the family walker's GovernanceProcessor/
    # GovernanceLinkProcessor routing above. Each command is gated on Egeria 6.4 (md_processing/v2/egeria_6_4.py).
    from md_processing.v2.decisions import register_decision_processors
    register_decision_processors(reg)

    # Egeria 6.4 Data Values (odpi/egeria#9463, 0208): the Data Engineer family.
    from md_processing.v2.data_values import register_data_value_processors
    register_data_value_processors(reg)

    # Egeria 6.4: Project Target (Projects), Supported Variable Type (Schema Maker), Branch (Devops Pipeline).
    from md_processing.v2.egeria_6_4_other import register_other_6_4_processors
    register_other_6_4_processors(reg)

    # Directory layouts: Layout Standard Rule (Governance Officer; overrides the family walker above),
    # Directory Schema Type, Path Segment and the three layout views (Schema Maker).
    from md_processing.v2.directory_layouts import register_directory_layout_processors
    register_directory_layout_processors(reg)

    # Lineage Linker -- a dedicated Link/Update command pair per relationship
    # type (2026-09-16 split from one generic selector-attribute command triple
    # -- see lineage_linker.py's module docstring for why), plus one shared
    # Unlink command since detach only needs the relationship GUID.
    for _lineage_type in ("Data Flow", "Control Flow", "Process Call", "Lineage Mapping",
                          "Data Mapping", "Ultimate Source", "Ultimate Destination"):
        reg(f"Link {_lineage_type}", LineageLinkProcessor)
        reg(f"Update {_lineage_type}", UpdateLineageRelationshipProcessor)
    reg("Unlink Lineage Relationship", LineageLinkProcessor)

    # Automation (running governance engines; Create Element moved here from
    # Asset Maker 2026-10-02 but still uses the generic create-from-template path)
    reg("Initiate Governance Action Process", InitiateGovernanceActionProcessProcessor)
    reg("Initiate Governance Action Type", InitiateGovernanceActionTypeProcessor)
    reg("Initiate Survey", InitiateSurveyProcessor)
    reg("Initiate Subscription", InitiateSubscriptionProcessor)
    reg("Cancel Subscription", CancelSubscriptionProcessor)

    # MetadataExpert (Advanced): type system maintenance + raw element count/publish (metadata_expert.py)
    for _verb in ("Create", "Update", "Delete"):
        reg(f"{_verb} Type Def", TypeDefProcessor)
    for _verb in ("Create", "Delete"):
        reg(f"{_verb} Enum Def", EnumDefProcessor)
    reg("Count Metadata Elements", CountMetadataElementsProcessor)
    reg("Publish Metadata Element", PublishMetadataElementProcessor)
    for _verb in ("Create", "Update", "Delete"):
        reg(f"{_verb} Instance", InstanceProcessor)
    reg("Link Instances", InstanceRelationshipProcessor)
    reg("Unlink Instances", InstanceRelationshipProcessor)
    reg("Update Relationship", InstanceRelationshipProcessor)
    for _verb in ("Classify", "Reclassify", "Declassify"):
        reg(f"{_verb} Instance", InstanceClassificationProcessor)

    # Digital Products: subscription types and ODCS/ODPS Bitol documents (product_manager.py)
    reg("Create Subscription Type", SubscriptionTypeProcessor)
    for _bitol_verb in ("Import", "Publish"):
        for _bitol_doc in ("Data Contract", "Data Product"):
            reg(f"{_bitol_verb} {_bitol_doc}", BitolDocumentProcessor)
    reg("Create Element", AssetMakerProcessor)

    # Asset Maker (Automated Curation's create-from-template surface)
    reg("Create Secrets Store Element", AssetMakerProcessor)
    reg("Create Kafka Server Element", AssetMakerProcessor)
    reg("Create CSV Data File Element", AssetMakerProcessor)
    reg("Create Postgres Server Element", AssetMakerProcessor)
    reg("Create Postgres Database Element", AssetMakerProcessor)
    reg("Create Folder Element", AssetMakerProcessor)
    reg("Create UC Server Element", AssetMakerProcessor)
    reg("Create UC Catalog Element", AssetMakerProcessor)
    reg("Create UC Schema Element", AssetMakerProcessor)
    reg("Create UC Table Element", AssetMakerProcessor)
    reg("Create UC Function Element", AssetMakerProcessor)
    reg("Create UC Volume Element", AssetMakerProcessor)
    # Asset Maker: Egeria's generic asset templates, one row each in asset_maker.GENERIC_TEMPLATES (needs 6.4+).
    from md_processing.v2.asset_maker import GENERIC_TEMPLATES
    for _template in GENERIC_TEMPLATES:
        reg(_template.command, AssetMakerProcessor)
        reg(_template.update_command, AssetMakerProcessor)

    # Schema Maker
    reg("Create Schema Type", SchemaElementProcessor)
    reg("Update Schema Type", SchemaElementProcessor)
    reg("Create Schema Type From Template", SchemaTemplateProcessor)
    reg("Create Schema Attribute", SchemaElementProcessor)
    reg("Update Schema Attribute", SchemaElementProcessor)
    for _noun in ("Display Data Container", "Display Data Field"):
        reg(f"Create {_noun}", SchemaElementProcessor)
        reg(f"Update {_noun}", SchemaElementProcessor)
    reg("Create Schema Attribute From Template", SchemaTemplateProcessor)
    for _noun in ("Nested Schema Attribute", "Attribute for Schema", "Foreign Key",
                  "External Schema Type", "Map From Schema Type", "Map To Schema Type",
                  "Graph Edge", "Query Target", "Schema", "Relational DB Schema",
                  "API Operations", "API Header", "API Request", "API Response",
                  "Schema Type Option"):
        reg(f"Link {_noun}", SchemaLinkProcessor)
        reg(f"Detach {_noun}", SchemaLinkProcessor)
    for _noun in ("Primary Key Classification", "Type Embedded Attribute", "Calculated Value"):
        reg(f"Add {_noun}", SchemaClassificationProcessor)
        reg(f"Remove {_noun}", SchemaClassificationProcessor)

    # Actor Manager (spec-driven to keep coverage aligned with compact commands)
    # NOTE: "Create ToDo" is family "Actor Manager" in its compact spec, so it's
    # already auto-registered here (verb "Create" -> ActorManagerProcessor) --
    # no explicit reg() call needed.
    register_actor_manager_processors(reg)

    # Curation (classifications + relationships on existing Referenceable elements)
    register_curation_processors(reg)

    # Person actions living in other families (Person Action Base bundle)
    reg("Create Meeting", ProjectProcessor)
    reg("Create Review", FeedbackProcessor)

    # Reporting / View
    reg("View Report", ViewProcessor)
    reg("Create Report", ReportProcessor)
    reg("Update Report", ReportProcessor)
    reg("Create Dashboard", DashboardProcessor)
    reg("Update Dashboard", DashboardProcessor)

    # Security Officer -- statements of applicability (Egeria 6.3)
    reg("Create Statement of Applicability", StatementOfApplicabilityProcessor)
    reg("Update Statement of Applicability", StatementOfApplicabilityProcessor)
    for verb in ("Link", "Attach", "Add", "Unlink", "Detach", "Remove"):
        reg(f"{verb} Control Applicability", ControlApplicabilityLinkProcessor)

    # Security Officer -- security testing results (Egeria 6.3, model 0665)
    for verb in ("Create", "Update"):
        reg(f"{verb} Survey Report", SurveyReportProcessor)
        for finding in ("Security Finding", "Vulnerability Finding", "Penetration Test Finding",
                        "Security Posture Summary"):
            reg(f"{verb} {finding}", SecurityFindingProcessor)
    # Location Arena: locations, their nesting, adjacency and known locations, and the Fixed / Cyber / Secure
    # Location classifications (location_arena.py)
    from md_processing.v2.location_arena import LOCATION_ARENA_PROCESSORS
    for command_name, processor_cls in LOCATION_ARENA_PROCESSORS.items():
        reg(command_name, processor_cls)
    reg("Create Saved Query", SavedQueryProcessor)
    reg("Update Saved Query", SavedQueryProcessor)
    reg("Link Saved Query to Results Set", SmartQueryLinkProcessor)

    # Dashboard Sheets: written to Egeria 6.3 as Dashboard -> DisplayDataSchemaType -> DisplayDataContainer
    # -> DisplayDataField placements, and to the local JSON store during the transition (dashboard_sheet.py)
    reg("Create Dashboard Sheet", CreateDashboardSheetProcessor)
    reg("Link Report to Dashboard Sheet", LinkReportToDashboardSheetProcessor)
    reg("Add Text on Dashboard Sheet", AddTextOnDashboardSheetProcessor)

    # Feedback / Tags / External References
    reg("Add Comment", FeedbackProcessor)
    reg("Update Comment", FeedbackProcessor)
    reg("Create Note", FeedbackProcessor)
    # Person's own activity stream (My Journal Base bundle) - JournalEntry/
    # ActivityEntry/BlogEntry are all Notification subtypes, same NoteLog
    # mechanism as Note, distinguished by visibility (see egeria-project.org/
    # concepts/notification/: journal=private, blog/activity=public).
    reg("Create Journal Entry", FeedbackProcessor)
    reg("Create Activity Entry", FeedbackProcessor)
    reg("Create Blog Entry", FeedbackProcessor)
    reg("Create Informal Tag", TagProcessor)
    reg("Update Informal Tag", TagProcessor)
    reg("Add Informal Tag", FeedbackLinkProcessor)
    reg("Detach Informal Tag", FeedbackLinkProcessor)
    reg("Link Tag->Element", FeedbackLinkProcessor)
    reg("Link Tag", FeedbackLinkProcessor)
    reg("Detach Tag", FeedbackLinkProcessor)
    reg("Create External Reference", ExternalReferenceProcessor)
    reg("Update External Reference", ExternalReferenceProcessor)
    reg("Link External Reference", FeedbackLinkProcessor)
    reg("Detach External Reference", FeedbackLinkProcessor)
    reg("Create Related Media", ExternalReferenceProcessor)
    reg("Update Related Media", ExternalReferenceProcessor)
    reg("Link Media Reference", FeedbackLinkProcessor)
    reg("Detach Media Reference", FeedbackLinkProcessor)
    reg("Create Cited Document", ExternalReferenceProcessor)
    reg("Update Cited Document", ExternalReferenceProcessor)
    reg("Link Cited Document", FeedbackLinkProcessor)
    reg("Detach Cited Document", FeedbackLinkProcessor)
    reg("Create External Data Source", ExternalReferenceProcessor)
    reg("Update External Data Source", ExternalReferenceProcessor)
    reg("Create External Model Source", ExternalReferenceProcessor)
    reg("Update External Model Source", ExternalReferenceProcessor)
    reg("Create External Source Code", ExternalReferenceProcessor)
    reg("Update External Source Code", ExternalReferenceProcessor)
    reg("Create External Standard", ExternalReferenceProcessor)
    reg("Update External Standard", ExternalReferenceProcessor)

    # Valid Values / Reference Data relationships (ValidValuesAssignment,
    # ReferenceValueAssignment, SpecificationPropertyAssignment) -- one
    # OM_TYPE-dispatched processor shared across the families that expose a
    # Link/Detach command for them.
    reg("Link Question to Valid Values", ReferenceDataLinkProcessor)
    reg("Detach Question from Valid Values", ReferenceDataLinkProcessor)
    reg("Link Data Field to Valid Values", ReferenceDataLinkProcessor)
    reg("Detach Data Field from Valid Values", ReferenceDataLinkProcessor)
    reg("Link Element to Valid Values", ReferenceDataLinkProcessor)
    reg("Detach Element from Valid Values", ReferenceDataLinkProcessor)
    reg("Link Reference Value Assignment", ReferenceDataLinkProcessor)
    reg("Detach Reference Value Assignment", ReferenceDataLinkProcessor)
    reg("Link Specification Property Assignment", ReferenceDataLinkProcessor)
    reg("Detach Specification Property Assignment", ReferenceDataLinkProcessor)

    # Reference Data authoring: sets and values, and the relationships between
    # valid values (member, consistent, associated, mapped, implementation).
    reg("Create Reference Data Set", ReferenceDataElementProcessor)
    reg("Update Reference Data Set", ReferenceDataElementProcessor)
    reg("Create Reference Data Value", ReferenceDataElementProcessor)
    reg("Update Reference Data Value", ReferenceDataElementProcessor)
    for noun in ("Valid Value Member", "Consistent Valid Values", "Associated Valid Values",
                 "Mapped Valid Values", "Valid Value Implementation"):
        reg(f"Link {noun}", ValidValueLinkProcessor)
        reg(f"Detach {noun}", ValidValueLinkProcessor)

    # Valid Metadata family (the allowed values of Egeria's own properties).
    reg("Setup Valid Metadata Value", ValidMetadataValueProcessor)
    reg("Clear Valid Metadata Value", ValidMetadataValueProcessor)
    reg("Setup Valid Metadata Map Name", ValidMetadataValueProcessor)
    reg("Clear Valid Metadata Map Name", ValidMetadataValueProcessor)
    reg("Setup Valid Metadata Map Value", ValidMetadataValueProcessor)
    reg("Clear Valid Metadata Map Value", ValidMetadataValueProcessor)
    reg("Set Consistent Metadata Values", ValidMetadataValueProcessor)
    reg("Attach Comment", FeedbackLinkProcessor)
    reg("Detach Comment", FeedbackLinkProcessor)
    reg("Attach Rating", FeedbackLinkProcessor)
    reg("Detach Rating", FeedbackLinkProcessor)
    reg("Attach Like", FeedbackLinkProcessor)
    reg("Detach Like", FeedbackLinkProcessor)
    reg("Link Accept Answer", FeedbackLinkProcessor)
    reg("Unlink Accept Answer", FeedbackLinkProcessor)
    
    return dispatcher

async def process_md_file_v2(input_file: str, output_folder: str, directive: str, client: EgeriaTech,

                            parse_summary: str = "none", attribute_logs: str = "info",
                            usage_level: str = None, summary_only: bool = False,
                            debug: bool = False) -> int:
    """
    Async processing path for Dr.Egeria v2.

    Returns an exit status (EXIT_OK, EXIT_COMMANDS_FAILED, EXIT_INPUT_ERROR, EXIT_NO_COMMANDS or EXIT_RUN_FAILED).
    For a folder, the highest status of its files.
    """
    if usage_level:
        set_usage_level(usage_level)
    set_parse_summary_mode(parse_summary)
    set_attribute_log_level(attribute_logs)

    # Debug mode: intercept all HTTP requests to log URL and body to the console
    _orig_make_request = None
    if debug:
        import json as _json_debug
        from pyegeria.core._base_server_client import BaseServerClient
        _orig_make_request = BaseServerClient._async_make_request

        async def _debug_make_request(self_inner, request_type, endpoint,
                                      payload=None, is_json=True, params=None, *, timeout=30):
            import inspect as _inspect

            _url_str = endpoint
            if params:
                _url_str += f"  (params: {params})"

            # Walk up the call stack and collect up to 3 relevant frames,
            # skipping asyncio/stdlib internals and this closure itself.
            _skip_path_parts = {'asyncio', 'concurrent', 'importlib', 'contextlib'}
            _skip_file_prefixes = ('<frozen', '<string', '<stdin')
            _frames = []
            for _fi in _inspect.stack()[1:15]:
                _fname = _fi.filename
                if any(_fname.startswith(p) for p in _skip_file_prefixes):
                    continue
                _norm = _fname.replace('\\', '/')
                if any(part in _norm for part in _skip_path_parts):
                    continue
                # Show last 3 path components for readability
                _short = '/'.join(_norm.split('/')[-3:])
                _frames.append(f"{_short}:{_fi.lineno} in {_fi.function}()")
                if len(_frames) >= 3:
                    break
            _caller_str = "\n             ← ".join(_frames) if _frames else "unknown"

            console.print(f"\n[bold dark_orange][DEBUG] {request_type} → {_url_str}[/bold dark_orange]")
            console.print(f"[dark_orange][DEBUG] Called from: {_caller_str}[/dark_orange]")
            if payload is not None:
                if isinstance(payload, dict):
                    console.print(
                        f"[dark_orange][DEBUG] Body:\n{_json_debug.dumps(payload, indent=2)}[/dark_orange]"
                    )
                elif isinstance(payload, str):
                    try:
                        _parsed = _json_debug.loads(payload)
                        console.print(
                            f"[dark_orange][DEBUG] Body:\n{_json_debug.dumps(_parsed, indent=2)}[/dark_orange]"
                        )
                    except Exception:
                        console.print(f"[dark_orange][DEBUG] Body: {payload}[/dark_orange]")
            return await _orig_make_request(self_inner, request_type, endpoint,
                                            payload, is_json, params, timeout=timeout)

        BaseServerClient._async_make_request = _debug_make_request
        console.print(
            "[bold yellow][DEBUG] Request debug mode ENABLED — all Egeria API requests will be logged.[/bold yellow]\n"
        )

    expanded_input = os.path.abspath(os.path.expanduser(input_file))
    if os.path.exists(expanded_input):
        full_file_path = expanded_input
    elif EGERIA_INBOX_PATH in input_file:
        full_file_path = os.path.abspath(os.path.expanduser(os.path.join(EGERIA_ROOT_PATH, input_file)))
    else:
        full_file_path = os.path.abspath(os.path.expanduser(os.path.join(EGERIA_ROOT_PATH, EGERIA_INBOX_PATH, input_file)))

    logger.info(f"v2: Processing Markdown path: {full_file_path}")

    if os.path.isdir(full_file_path):
        console.print(f"[cyan]v2: Processing Markdown Directory: {full_file_path}[/cyan]")
        md_files = [f for f in os.listdir(full_file_path) if f.endswith('.md') and f.lower() != 'readme.md']
        md_files.sort()
        if not md_files:
            console.print(f"[yellow]No .md files found in directory: {full_file_path}[/yellow]")
            return EXIT_NO_COMMANDS

        folder_status = EXIT_OK
        for md_file in md_files:
            file_status = await process_md_file_v2(
                input_file=os.path.join(full_file_path, md_file),
                output_folder=output_folder,
                directive=directive,
                client=client,
                parse_summary=parse_summary,
                attribute_logs=attribute_logs,
                usage_level=usage_level,
                summary_only=summary_only,
                debug=debug
            )
            folder_status = max(folder_status, file_status or EXIT_OK)
        console.print(f"\n[bold green]v2: Processing complete for directory '{input_file}'[/bold green]")
        return folder_status

    console.print(f"[cyan]v2: Processing Markdown File: {full_file_path}[/cyan]")

    if directive == "process":
        console.print("\n[bold cyan]*** INFO: PROCESS MODE ***[/bold cyan]")
        console.print("[cyan]Dr. Egeria will EXECUTE these commands and make PERMANENT CHANGES to Egeria.[/cyan]\n")
    
    try:
        with open(full_file_path, 'r') as f:
            content = f.read()
    except (FileNotFoundError, IsADirectoryError, PermissionError, UnicodeDecodeError) as e:
        console.print(f"[red]Error: couldn't read {full_file_path}: {type(e).__name__}[/red]")
        return EXIT_INPUT_ERROR

    # 1. Extract commands using UniversalExtractor
    extractor = UniversalExtractor(content)
    commands = extractor.extract_commands()
    
    if not commands:
        logger.warning(f"No valid Egeria Markdown commands found in {full_file_path}")
        console.print(f"[bold yellow]Warning:[/bold yellow] No valid Egeria commands could be parsed from [cyan]'{input_file}'[/cyan].")
        console.print("Ensure your markdown file uses correctly formatted headers (e.g. `## Create Glossary`) that match known commands.")
        return EXIT_NO_COMMANDS
        
    # 2. Setup v2 Dispatcher
    dispatcher = setup_dispatcher(client)

    context = {
        "directive": directive,
        "input_file": input_file,
        "input_path": full_file_path,  # resolved path, for commands that read files relative to the document
        "request_id": str(uuid.uuid4()),
        "debug": debug,
    }
    
    # 3. Execution (Parallel)
    # We dispatch all commands in the document concurrently.
    # Note: Complex documents with inter-command dependencies may require a more 
    # sophisticated strategy in the future.
    try:
        results = await dispatcher.dispatch_batch(commands, context)
    except Exception as e:
        from pyegeria.core._exceptions import print_basic_exception, print_validation_error
        import traceback
        from pydantic import ValidationError
        console.print("[bold red]Exception occurred during batch processing:[/bold red]")
        traceback.print_exc()
        if hasattr(e, 'response'):
            console.print(f"[red]Response: {getattr(e, 'response', None)}[/red]")
        if hasattr(e, 'status_code'):
            console.print(f"[red]Status code: {getattr(e, 'status_code', None)}[/red]")
        if hasattr(e, 'request'):
            console.print(f"[red]Request: {getattr(e, 'request', None)}[/red]")
        if isinstance(e, ValidationError):
            print_validation_error(e)
        elif 'Pyegeria' in type(e).__name__:
            print_basic_exception(e)
        else:
            console.print(f"[red]{repr(e)}[/red]")
        return EXIT_RUN_FAILED

    # 4. Handle results
    final_output = []

    # 4a. Print analysis to console (for both validate and process) if not summary_only
    # (Removed redundant loop, consolidation in progress)
    
    # Custom box style for dotted line row separators
    DOTTED = Box(
        "┏━┳┓\n"
        "┃ ┃┃\n"
        "┡━╇┩\n"
        "│ ││\n"
        "├·┼┤\n"
        "├─┼┤\n"
        "│ ││\n"
        "└─┴┘\n"
    )

    summary_table = Table(title="Dr. Egeria v2 Processing Summary", show_header=True, header_style="bold magenta", 
                          show_lines=True, box=DOTTED)
    summary_table.add_column("Markdown Command", style="cyan", overflow="fold")
    summary_table.add_column("Canonical Command", style="bright_cyan", overflow="fold")
    summary_table.add_column("Status", style="bold", overflow="fold")
    summary_table.add_column("Found", style="green", overflow="fold")
    summary_table.add_column("Display Name / End 1", style="blue", overflow="fold")
    summary_table.add_column("Qualified Name / End2", style="magenta", overflow="fold")
    summary_table.add_column("Message", min_width=36, overflow="fold")

    updated = False
    prov_found = False
    
    # Process results for summary, file assembly, and display
    for res in results:
        # 4a. Display command analysis or block content (if not summary_only)
        if not summary_only:
            is_cmd = res.get("is_command", True)
            if is_cmd:
                if res.get("analysis"):
                    console.print(f"\n[bold blue]=== Command Analysis: {res.get('verb')} {res.get('object_type')} ===[/bold blue]")
                    console.print(Markdown(res["analysis"]))
                    console.print("\n")
                elif directive in ("validate", "display") and res.get("output"):
                    from md_processing.md_processing_utils.common_md_utils import render_markdown
                    render_markdown(res["output"])
            else:
                if directive in ("validate", "display") and res.get("output"):
                    from md_processing.md_processing_utils.common_md_utils import render_markdown
                    render_markdown(res["output"])

        # 4b. Handle provenance section if encountered
        if res.get("verb") == "Provenance":
            prov_found = True
            final_output.append(process_provenance_command(input_file, ""))
        else:
            final_output.append(res["output"])

        # 4c. Only add actual commands to the summary table
        if not res.get("is_command", True):
            continue

        # Skip Provenance from summary table as it's a meta-command
        if res.get("verb") == "Provenance":
            continue

        status_color = "green" if res["status"] == "success" else "red" if res["status"] == "failure" else "yellow"
        found_str = "Yes" if res.get("found") else "No"
        summary_table.add_row(
            f"{res.get('verb', '')} {res.get('markdown_object_type', res.get('object_type', ''))}".strip(),
            f"{res.get('verb', '')} {res.get('object_type', '')}".strip(),
            f"[{status_color}]{res['status'].upper()}[/{status_color}]",
            found_str,
            res.get("display_name", ""),
            res.get("qualified_name", ""),
            res["message"]
        )
        if res["status"] == "success" and directive == "process":
            updated = True

    # Add Provenance if not already present
    if not prov_found:
        final_output.append(process_provenance_command(input_file, ""))

    # (Consolidated loops, no separate output print here)

    # Display warnings and errors (always, even in summary_only)
    has_warnings = any(res.get("warnings") for res in results)
    has_errors = any(res.get("errors") for res in results if res.get("is_command", True))

    if has_errors:
        console.print("[bold red]Processing Errors:[/bold red]\n")
        for res in results:
            errors = res.get("errors", [])
            if errors:
                console.print(f"[red]-- {res['verb']} {res['object_type']} ({res.get('qualified_name', 'Unknown')}) --[/red]")
                for e in errors:
                    console.print(f"   [red]- {e}[/red]")
        console.print("\n")

    if has_warnings:
        console.print("[bold yellow]Processing Warnings:[/bold yellow]\n")
        for res in results:
            warnings = res.get("warnings", [])
            if warnings:
                console.print(f"[yellow]-- {res['verb']} {res['object_type']} ({res.get('qualified_name', 'Unknown')}) --[/yellow]")
                for w in warnings:
                    console.print(f"   [yellow]- {w}[/yellow]")
        console.print("\n")

    # Finally, print the summary table last
    console.print("\n")
    console.print(summary_table)
    console.print("\n")
    # Every command's status, so a caller can tell "all succeeded" from "some failed" (and the exit status says it).
    counted = [r for r in results if r.get("is_command", True) and r.get("verb") != "Provenance"]
    n_ok = sum(1 for r in counted if r.get("status") == "success")
    n_failed = sum(1 for r in counted if r.get("status") == "failure")
    n_pending = len(counted) - n_ok - n_failed      # still deferred when the rounds ran out: never ran
    result_line = f"Result: {n_ok} succeeded, {n_failed} failed"
    if n_pending:
        result_line += f", {n_pending} never ran (still waiting on a reference)"
    console.print(("[bold red]" if (n_failed or n_pending) else "[bold green]") + result_line + "[/]\n")
    run_status = EXIT_COMMANDS_FAILED if (n_failed or n_pending) else EXIT_OK
    if not counted:
        console.print("[bold yellow]No Dr.Egeria command ran: the file holds only text.[/bold yellow]\n")
        run_status = EXIT_NO_COMMANDS
    if directive == "process":
        # Per-command outcome, so a re-run reads as "unchanged" rather than as silence. Commands whose
        # processor doesn't tell created/updated/unchanged apart are counted as such, never as unchanged.
        succeeded = [r for r in results if r.get("is_command", True) and r.get("verb") != "Provenance"
                     and r.get("status") == "success"]
        if succeeded:
            counts = {k: sum(1 for r in succeeded if r.get("outcome") == k) for k in ("created", "updated", "unchanged")}
            unsaid = len(succeeded) - sum(counts.values())
            line = f"Outcome: {counts['created']} created, {counts['updated']} updated, {counts['unchanged']} unchanged"
            if unsaid:
                line += f"; {unsaid} succeeded without saying which"
            console.print(line + "\n")
    if directive == "process" and updated:
        # Re-assemble the file (using joined outputs)
        content_to_write = "\n".join(final_output)
        
        _, filename = os.path.split(full_file_path)
        new_filename = f"processed-{get_current_datetime_string()}-{filename}"

        new_file_path = os.path.abspath(os.path.expanduser(os.path.join(EGERIA_ROOT_PATH, EGERIA_OUTBOX_PATH, output_folder or "", new_filename)))
            
        os.makedirs(os.path.dirname(new_file_path), exist_ok=True)

        with open(new_file_path, 'w') as f2:
            f2.write(content_to_write)
            
        has_failures = any(res.get("status") == "failure" for res in results if res.get("is_command", True) and res.get("verb") != "Provenance")
        if has_failures:
            console.print(f"==> [bold yellow]COMPLETED WITH ERRORS[/bold yellow]: Output written to [blue]{new_file_path}[/blue]")
        else:
            console.print(f"==> [bold green]SUCCESS[/bold green]: Output written to [blue]{new_file_path}[/blue]")
    elif directive == "process":
        console.print("[yellow]No updates detected. New File not created.[/yellow]")

    # Restore the original _async_make_request if we monkey-patched it
    if _orig_make_request is not None:
        from pyegeria.core._base_server_client import BaseServerClient
        BaseServerClient._async_make_request = _orig_make_request
        console.print(
            "\n[bold yellow][DEBUG] Request debug mode DISABLED — Egeria API request logging stopped.[/bold yellow]"
        )

    console.print(f"\n[bold green]v2: Processing complete for '{input_file}'[/bold green]")
    logger.info("v2: Processing complete")
    return run_status


@logger.catch
def process_md_file(input_file: str, output_folder: str, directive: str, server: str, url: str, userid: str,
                          user_pass: str, parse_summary: str = "none",
                          attribute_logs: str = "debug", usage_level: str = None,
                          summary_only: bool = False, debug: bool = False) -> int:
    """
    Process a markdown file by parsing and executing Dr. Egeria md_commands. Write output to a new file.

    This always uses the v2 async engine. The legacy v1 engine has been removed.
    """
    if usage_level:
        set_usage_level(usage_level)
    client = EgeriaTech(server, url, user_id=userid)
    client.create_egeria_bearer_token(userid, user_pass)
    return run_sync(process_md_file_v2(input_file, output_folder, directive, client, parse_summary, attribute_logs,
                                usage_level, summary_only, debug=debug))

if __name__ == "__main__":
    import argparse
    import asyncio
    parser = argparse.ArgumentParser(description="Process Dr. Egeria Markdown files using v2.")
    parser.add_argument("input_file", nargs='?', default="dr_egeria_intro_part1.md",
                        help="Input markdown file name (in Inbox)")
    parser.add_argument("--output-folder", default="", help="Optional output subfolder (in Outbox)")
    parser.add_argument("--directive", default="validate",
                        choices=["display", "validate", "process"],
                        help="Action to perform (default: validate). Overridden by --validate or --process.")
    parser.add_argument("--validate", dest="do_validate", action="store_true",
                        help="Shortcut: validate without making changes (overrides --directive)")
    parser.add_argument("--process", dest="do_process", action="store_true",
                        help="Shortcut: execute all commands and write to Egeria (overrides --directive)")
    parser.add_argument("--advanced", action="store_true", help="Use Advanced usage level (default: Basic)")
    parser.add_argument("--summary-only", action="store_true", help="Only display the summary table and errors/warnings")
    parser.add_argument("--debug", action="store_true", help="Print each Egeria API request URL and body to the console")

    args = parser.parse_args()

    # Resolve directive: explicit shortcut flags take priority
    directive = args.directive
    if args.do_process:
        directive = "process"
    elif args.do_validate:
        directive = "validate"

    # Run the async v2 processor
    user, password = resolve_egeria_credentials()
    client = EgeriaTech(settings.Environment.egeria_view_server, settings.Environment.egeria_view_server_url, user_id=user)
    client.create_egeria_bearer_token(user, password)

    asyncio.run(
        process_md_file_v2(
            args.input_file,
            args.output_folder,
            directive,
            client,
            usage_level="Advanced" if args.advanced else "Basic",
            summary_only=args.summary_only,
            debug=args.debug,
        )
    )
