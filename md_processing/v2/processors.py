"""
Async-First Command Processors for Dr.Egeria v2.
"""
import uuid
import asyncio
import json
import re
from abc import ABC, abstractmethod
from typing import Any, Awaitable, Callable, Dict, List, Optional, Union
from loguru import logger

from pyegeria.core.utils import is_guid, is_guid_reference
from pyegeria import EgeriaTech, PyegeriaException, PyegeriaTimeoutException, NO_ELEMENTS_FOUND, print_basic_exception, lineage_visible
from pyegeria.core.utils import make_format_set_name_from_type
from pyegeria.view.base_report_formats import select_report_spec
from pyegeria.view.output_formatter import generate_output, format_for_markdown_table, populate_columns_from_properties

from md_processing.v2.extraction import DrECommand
from md_processing.v2.parsing import AttributeFirstParser
from md_processing.v2.additional_properties import (
    AdditionalPropertiesUnreadable, merge_additional_properties, replace_note, stored_additional_properties,
    unreadable_message,
)
from md_processing.md_processing_utils.typed_properties import (_as_dict, classification_map,
                                                                  new_element_properties, not_applied_notes,
                                                                  parent_relationship_properties,
                                                                  record_not_applied, typed_properties)
from md_processing.md_processing_utils.attributes_not_applied import note_attributes_not_applied, removes
from md_processing.md_processing_utils.md_processing_constants import get_command_spec, resolve_command_spec, VIEW_VERBS
from md_processing.md_processing_utils.common_md_utils import (
    update_element_dictionary, get_element_dictionary, is_present, find_key_with_value
)

# ISSUE-107: sentinels for resolve_element_guid()'s per-batch query cache.
# Distinct from None/a real result string so "not yet looked up" (_NOT_CACHED),
# "looked up, found nothing" (a NO_ELEMENTS_FOUND-style string), and "looked
# up, ambiguous" (_AMBIGUOUS) are never confused with each other.
_NOT_CACHED = object()
_AMBIGUOUS = object()
# Egeria's own OMAG-GENERIC-HANDLERS-404-002 "Multiple <Type> entities where
# found" answer: ambiguous, cached once per batch like _AMBIGUOUS, but replayed
# silently (no error on the command) -- it has always been non-fatal, and a
# display name shared by many elements is legitimate for most Creates.
_AMBIGUOUS_SILENT = object()


def _is_not_found_error(exc: BaseException) -> bool:
    """Egeria's specific not-found (pager step 5): an answer ("absent"), unlike any other lookup error."""
    from pyegeria.core._exceptions import PyegeriaNotFoundException
    return isinstance(exc, PyegeriaNotFoundException)


def _is_egeria_multiple_entities_error(exc: BaseException) -> bool:
    text = str(exc)
    return "404-002" in text or "entities where found" in text


def describe_exception(e: BaseException) -> str:
    """One line for a failed command: the exception type and its message, plus Egeria's message id when
    there is one.

    `str(PyegeriaException)` is a multi-line report that starts with a newline, so a summary row built
    from it read just "Execution failed:" (round-trip probe 2026-11-12: Schema Maker, Blog/Journal/
    Activity Entry and the Asset Maker technology-type creates). Egeria's own message, when the response
    carries one, is preferred over pyegeria's generic text.
    """
    kind = type(e).__name__
    text, msg_id = "", ""
    if isinstance(e, PyegeriaException):
        body = {}
        response = getattr(e, "response", None)
        if response is not None:
            try:
                body = response.json() or {}
            except Exception:  # noqa: BLE001 - not JSON
                body = {}
        if not isinstance(body, dict):
            body = {}
        info = getattr(e, "additional_info", None) or {}
        text = (body.get("exceptionErrorMessage") or info.get("exceptionErrorMessage")
                or getattr(e, "response_egeria_msg", "") or getattr(e, "message", ""))
        msg_id = (body.get("exceptionErrorMessageId") or info.get("exceptionErrorMessageId")
                  or getattr(e, "egeria_message_id", "") or getattr(e, "response_egeria_msg_id", ""))
    if not text:
        text = str(e).strip() or repr(e)
    text = " ".join(str(text).split())
    out = f"{kind}: {text}"
    if msg_id and msg_id not in text:
        out += f" [{msg_id}]"
    return out


class _ParentLinksIncomplete(Exception):
    """The parent-end links could not all be read within the page bound (ISSUE-181)."""


def _read_words(read: Optional[dict]) -> str:
    """A paged read's trace in the run result (pager step 4): positions read, end and why."""
    if not read:
        return "not read"
    return (f"{read.get('positions_read')} positions, end {read.get('end')} "
            f"({read.get('end_reason')}); Egeria didn't confirm there were no more"
            if read.get("end") != "confirmed" else f"{read.get('positions_read')} positions, end confirmed")


class AsyncBaseCommandProcessor(ABC):
    """
    Base class for all v2 Dr.Egeria command processors.
    Handles the standard flow: Parse -> Validate -> Execute/Validate (Dry Run).
    """

    def __init__(self, client: EgeriaTech, command: DrECommand, context: Optional[Dict[str, Any]] = None):
        self.client = client
        self.command = command
        self.context = context or {}
        
        # Ensure a request_id exists
        if "request_id" not in self.context:
            self.context["request_id"] = str(uuid.uuid4())
            
        directive = self.context.get("directive", "process")
        self.parser = AttributeFirstParser(self.command, client=self.client, directive=directive)
        self.parsed_output = None
        self.as_is_element = None
        self.related_results = []
        self.last_body = None
        self.markdown_verb = self.command.source_verb or self.command.verb
        self.markdown_object_type = self.command.source_object_type or self.command.object_type
        
        command_name = f"{self.command.verb} {self.command.object_type}"
        self.canonical_command_name, self.command_spec = resolve_command_spec(command_name)
        self.canonical_object_type = self._derive_canonical_object_type()
        self.egeria_type_name = self._derive_egeria_type_name()

    @staticmethod
    def _is_unsupported_type_lookup_error(exc: Exception) -> bool:
        """Detect server responses that indicate an unknown metadata type constraint."""
        msg = str(exc)
        return (
            "OMAG-COMMON-400-018" in msg
            or ("type name" in msg.lower() and "not recognized" in msg.lower())
        )

    @staticmethod
    def _extract_egeria_error_id(exc: Exception) -> Optional[str]:
        msg = str(exc)
        match = re.search(r"(OMAG-[A-Z-]+-\d{3}-\d{3})", msg)
        return match.group(1) if match else None

    def _add_warning(self, warning: str) -> None:
        """Record warning once so validate output can surface it without duplicates."""
        if not self.parsed_output:
            return
        warnings = self.parsed_output.setdefault("warnings", [])
        if warning not in warnings:
            warnings.append(warning)

    def extract_guid_or_raise(self, raw_guid: Any, operation: str) -> str:
        """Normalize GUID-like SDK responses and fail fast on invalid create/update identifiers."""
        def _find_guid(payload: Any) -> Optional[str]:
            if isinstance(payload, str):
                candidate = payload.strip()
                # Egeria GUIDs are opaque (is_guid): not "GUIDResponse" or other descriptive strings.
                if is_guid(candidate):
                    return candidate
                return None

            if isinstance(payload, dict):
                for key in ("guid", "elementGUID", "elementGuid"):
                    found = _find_guid(payload.get(key))
                    if found:
                        return found

                header = payload.get("elementHeader")
                if isinstance(header, dict):
                    found = _find_guid(header.get("guid"))
                    if found:
                        return found

                for value in payload.values():
                    found = _find_guid(value)
                    if found:
                        return found
                return None

            if isinstance(payload, list):
                for item in payload:
                    found = _find_guid(item)
                    if found:
                        return found
                return None

            return None

        guid = _find_guid(raw_guid)

        if not isinstance(guid, str) or not guid.strip():
            raise ValueError(f"{operation} did not return a GUID string. Raw response type: {type(raw_guid).__name__}")

        return guid.strip()
    
    def get_command_spec(self) -> Dict[str, Any]:
        """Return the JSON specification for this command family."""
        if self.command_spec:
            return self.command_spec
        spec = get_command_spec(f"{self.command.verb} {self.command.object_type}")
        self.command_spec = spec or {}
        return self.command_spec

    def _derive_canonical_object_type(self) -> str:
        if self.canonical_command_name and " " in self.canonical_command_name:
            return self.canonical_command_name.split(" ", 1)[1]
        return self.command.object_type

    def _derive_egeria_type_name(self) -> str:
        spec = self.get_command_spec() or {}
        om_type = spec.get("OM_TYPE")
        if om_type:
            return om_type

        find_constraints = spec.get("find_constraints") if spec else None
        if find_constraints:
            parsed_constraints = None
            if isinstance(find_constraints, dict):
                parsed_constraints = find_constraints
            elif isinstance(find_constraints, str):
                try:
                    parsed_constraints = json.loads(find_constraints)
                except json.JSONDecodeError:
                    parsed_constraints = None

            if isinstance(parsed_constraints, dict):
                metadata_element_type = parsed_constraints.get("metadata_element_type")
                if isinstance(metadata_element_type, str) and metadata_element_type.strip():
                    return metadata_element_type.strip()

                metadata_types = parsed_constraints.get("metadata_element_types", [])
                if isinstance(metadata_types, list):
                    for type_name in metadata_types:
                        if isinstance(type_name, str) and type_name.strip():
                            return type_name.strip()

        # Fallback for specs without explicit metadata type constraints.
        if not self.canonical_object_type:
            return None
        words = [w for w in re.split(r"[^A-Za-z0-9]+", self.canonical_object_type) if w]
        if words:
            return "".join(w[0].upper() + w[1:] for w in words)
        return self.canonical_object_type or None

    def check_parsed_attributes(self, attributes: Dict[str, Any]) -> List[str]:
        """Command-specific value checks run right after parsing; returns error sentences. None by
        default; a processor overrides it for attributes whose value has its own syntax."""
        return []

    def is_report_view_command(self) -> bool:
        """True when this command is a report runner, not an element-targeting command."""
        return self.command.verb.lower() == "view" and self.command.object_type.strip().lower() == "report"

    def supports_target_element_lookup(self) -> bool:
        """Whether this command should resolve/track a target element by qualified name."""
        return not self.is_report_view_command()

    def add_related_result(self, label: str, guid: Optional[str] = None, status: str = "success", message: Optional[str] = None):
        """Record the outcome of a secondary operation."""
        self.related_results.append({
            "label": label, "guid": guid, "status": status, "message": message
        })

    # Egeria's "0422 Governed Data Classifications" - Confidentiality/Confidence/
    # Criticality/Retention/Impact. Maps Dr.Egeria attribute name -> (classification
    # short name used in classification_manager's _async_set_X_classification/
    # _async_clear_X_classification method names, the Properties "class" value, the
    # real Java property field for the enum level, and the enum-string -> int map).
    #
    # The "real Java property field" column matters: both pyegeria's own docstrings
    # and the compact spec's attribute descriptions document this uniformly (and
    # wrongly) as "levelIdentifier" (Retention: "basisIdentifier", Impact:
    # "severityIdentifier") - confirmed live against qs-view-server that calling
    # set_X_classification with that documented name returns no error but silently
    # fails to attach the classification at all. The field names below are the real
    # ones (cross-checked against each XProperties.java class in egeria core and
    # confirmed live via a direct classify + fetch round-trip).
    _GOVERNANCE_CLASSIFICATION_MAP = {
        "Confidentiality Classification": (
            "confidentiality", "ConfidentialityProperties", "confidentialityLevel",
            {"UNCLASSIFIED": 0, "INTERNAL": 1, "CONFIDENTIAL": 2, "SENSITIVE": 3, "RESTRICTED": 4, "OTHER": 99},
        ),
        "Confidence Classification": (
            "confidence", "ConfidenceProperties", "confidenceLevel",
            {"UNCLASSIFIED": 0, "AD_HOC": 1, "TRANSACTIONAL": 2, "AUTHORITATIVE": 3, "DERIVED": 4, "OBSOLETE": 5, "OTHER": 99},
        ),
        "Criticality Classification": (
            "criticality", "CriticalityProperties", "criticalityLevel",
            {"UNCLASSIFIED": 0, "MARGINAL": 1, "IMPORTANT": 2, "CRITICAL": 3, "CATASTROPHIC": 4, "OTHER": 99},
        ),
        "Retention Classification": (
            # Send "RetentionClassificationProperties". Servers before 2026-10 know
            # only that subtype id (sending "RetentionProperties" was rejected live
            # on 2026-08-03). Egeria main renamed it "RetentionProperties" and keeps
            # the old name as an alias, so the old name works on both (ISSUE-154).
            #
            # Previously blocked server-side (see BACKLOG.md history) by
            # OMRS-REPOSITORY-400-028 ("a property called statusIdentifier ...
            # is not supported for this type") even though this code never sent
            # that field - an Egeria server-side ClassificationDef registration
            # gap, not a pyegeria issue. Confirmed fixed server-side 2026-08-03:
            # live round-trip (Create Project with Retention Classification:
            # PROJECT_LIFETIME through the real Dr.Egeria pipeline) now persists
            # correctly, server-populated statusIdentifier default included.
            "retention", "RetentionClassificationProperties", "retentionBasis",
            {"UNCLASSIFIED": 0, "TEMPORARY": 1, "PROJECT_LIFETIME": 2, "TEAM_LIFETIME": 3, "CONTRACT_LIFETIME": 4, "REGULATED_LIFETIME": 5, "TIMEBOXED_LIFETIME": 6, "OTHER": 99},
        ),
        "Impact Classification": (
            "impact", "ImpactProperties", "severityLevel",
            {"UNCLASSIFIED": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "OTHER": 99},
        ),
    }

    _GOVERNANCE_STATUS_MAP = {
        "PROPOSED": 0,
        "VALIDATED": 1,
        "DEPRECATED": 2,
        "OBSOLETE": 3,
        "OTHER": 99
    }

    async def _sync_governance_classifications(self, guid: str, attributes: Dict[str, Any]) -> None:
        """
        Apply Confidentiality/Confidence/Criticality/Retention/Impact classifications
        when the corresponding Dr.Egeria attribute is present. These can legitimately
        change over an element's lifetime (unlike Anchors), so this runs for both
        Create and Update, the same as _sync_zone_membership - and like zone
        membership, Egeria's classification handler reclassifies in place, so
        calling set_X_classification again with a new value is a safe update, not a
        duplicate-classification error (confirmed live).
        """
        status_attr = attributes.get("Status", {})
        status_value = status_attr.get("value")
        status_ordinal = None
        if status_value:
            status_ordinal = self._GOVERNANCE_STATUS_MAP.get(str(status_value).strip().upper())

        for attr_name, (short_name, prop_class, field_name, enum_map) in self._GOVERNANCE_CLASSIFICATION_MAP.items():
            attr_data = attributes.get(attr_name, {})
            if "value" not in attr_data:
                continue
            value = attr_data.get("value")
            set_method = getattr(self.client.classification_manager, f"_async_set_{short_name}_classification")
            clear_method = getattr(self.client.classification_manager, f"_async_clear_{short_name}_classification")
            try:
                if not value:
                    await clear_method(guid)
                    self.add_related_result(attr_name, guid=guid, message="Cleared")
                    continue
                level = enum_map.get(str(value).strip().upper())
                if level is None:
                    logger.warning(f"Unrecognized value '{value}' for '{attr_name}'; skipping classification sync.")
                    continue

                properties = {"class": prop_class, field_name: level}
                if status_ordinal is not None:
                    properties["statusIdentifier"] = status_ordinal

                body = {"class": "NewClassificationRequestBody", "properties": properties}
                await set_method(guid, body)
                self.add_related_result(attr_name, guid=guid, message=f"Set to {value}")
            except PyegeriaException as e:
                logger.error(f"Error syncing {attr_name} for {guid}: {e}")
                self.add_related_result(attr_name, guid=guid, status="failure", message=str(e))

    # Dr.Egeria attribute name -> CLASSIFICATION_METHODS key (md_processing.v2.curation).
    # Both of these live on the shared "Referenceable" bundle inherited by nearly
    # every Create command, alongside the 5 handled by _sync_governance_classifications
    # above -- but were never wired to anything (confirmed dead by
    # scripts/dr_egeria_audit.py's DEAD_ATTRIBUTE check, PYEGERIA_ISSUES.md ISSUE-77).
    # Both already have a fully-working standalone "Classify X as ..." command
    # (CurationClassifyProcessor) using the same CLASSIFICATION_METHODS spec reused
    # here, and -- unlike ClassWord/Modifier/PrimeWord (see
    # _sync_term_naming_classifications below) -- both real Egeria endpoints are
    # genuinely generic (`elements/{guid}/...`), so it's correct to apply them for
    # any Referenceable, not just a specific element type.
    _REFERENCEABLE_CLASSIFICATION_MAP = {
        "Security Tags": "SecurityTags",
        "Policy Management Point": "PolicyManagementPoint",
    }

    def _note_not_applied(self) -> None:
        """Warn, in validate and process alike, about each attribute given that this command won't use."""
        attributes = self.parsed_output.get("attributes", {})
        name, spec = resolve_command_spec(f"{self.command.verb} {self.command.object_type}")
        if name and self.command.verb == "Update" and name.startswith("Create "):
            name = "Update " + name.split(" ", 1)[1]     # listed apart: it can use other attributes
        if not removes(self.command.verb):
            note_attributes_not_applied(name, spec, attributes, self.context.get("directive") == "validate",
                                        rerun=getattr(self, "_create_run_again", False))
        for note in not_applied_notes(attributes):
            self._add_warning(note)

    def _report_unapplied(self) -> None:
        """Every attribute a body builder couldn't send says so, success or not (F-A 1, F-B).

        Parent Relationship Attributes only mean something with a Parent ID: when there is none and no builder
        said anything, say why they weren't sent (F-B group 8)."""
        attrs = self.parsed_output.get("attributes", {})
        for name in ("Parent Relationship Attributes", "Parent Relationship Properties"):
            entry = attrs.get(name) or {}
            if entry.get("value") not in (None, "", {}) and not entry.get("not_applied") \
                    and not (attrs.get("Parent ID") or {}).get("guid"):
                record_not_applied(attrs, name, [f"not applied: {name}: there is no Parent ID to attach them to"])
        for note in not_applied_notes(attrs):
            self._add_warning(note)

    async def _sync_search_keywords(self, guid: str, attributes: Dict[str, Any]) -> None:
        """Attach a SearchKeyword per `Search Keywords` entry (the Referenceable bundle carries it on nearly
        every command; no processor applied it, round-trip probe 2026-11-12). Idempotent: a keyword the element
        already has (from the as-is element, on an update) isn't added again. Additive: keywords not listed
        are left in place.

        The keyword text is SearchKeywordProperties.displayName (the Java bean has no `keyword` field); it is
        attached with ClassificationExplorer._async_add_search_keyword_to_element
        (`elements/{guid}/search-keywords`).
        """
        raw = (attributes.get("Search Keywords") or {}).get("value")
        if not raw:
            return
        items = raw if isinstance(raw, list) else str(raw).split(",")
        wanted = list(dict.fromkeys(str(k).strip() for k in items if str(k).strip()))
        existing = set()
        as_is = getattr(self, "as_is_element", None)
        if isinstance(as_is, dict):
            for item in as_is.get("searchKeywords") or []:
                props = ((item or {}).get("relatedElement") or {}).get("properties") or {}
                if props.get("displayName"):
                    existing.add(props["displayName"])
        for keyword in wanted:
            if keyword in existing:
                continue
            body = {"class": "NewAttachmentRequestBody",
                    "properties": {"class": "SearchKeywordProperties", "displayName": keyword}}
            try:
                await self.client.classification_manager._async_add_search_keyword_to_element(guid, body)
                self.add_related_result("Search Keyword", message=f"Added {keyword!r}")
            except PyegeriaException as e:
                self.add_related_result("Search Keyword", status="failure",
                                        message=f"{keyword!r}: {describe_exception(e)}")

    async def _sync_referenceable_extras(self, guid: str, attributes: Dict[str, Any]) -> None:
        """The other Referenceable-bundle attributes no processor applied (88 rows each on the round-trip
        probe's PostgreSQL baseline). Each is applied where Egeria has a home, or reported not applied:

        - Classifications (Named DICT: classification name -> its properties): each typed
          "<Name>Properties" (typed_properties.classification_map) and attached with the generic
          metadata-expert classify call; names Egeria doesn't know, or keys a classification doesn't read,
          are reported.
        - Translation Details (Named DICT: TranslationDetailProperties fields -- language, languageCode,
          locale, displayName, description, additionalTranslations): set with the multi-language service
          (ClassificationExplorer._async_set_translation).
        - User Defined Status: no Egeria property on an element (only the CollectionMembership relationship
          has userDefinedStatus; an authored element's equivalent is User Defined Content Status): reported.
        - Supplementary Properties: Egeria keeps them on a separate glossary term linked by the
          SupplementaryProperties relationship (ClassificationExplorer._async_add_supplementary_properties_to_element);
          Dr.Egeria doesn't create that term yet: reported.
        Processors that apply one of these themselves record its name in parsed_output["applied_attributes"].
        """
        applied = set(self.parsed_output.get("applied_attributes") or ())

        def given(name):
            value = (attributes.get(name) or {}).get("value")
            return value if name not in applied and value not in (None, "", {}, []) else None

        raw = given("Classifications")
        if raw is not None:
            typed, notes = classification_map(raw, "Classifications")
            record_not_applied(attributes, "Classifications", notes)
            for name, props in (typed or {}).items():
                try:
                    await self.client.metadata_expert._async_classify_metadata_element(
                        guid, name, {"class": "NewClassificationRequestBody", "properties": props})
                    self.add_related_result(f"Classification {name}", guid=guid, message="Classified")
                except PyegeriaException as e:
                    self.add_related_result(f"Classification {name}", guid=guid, status="failure",
                                            message=describe_exception(e))

        raw = given("Translation Details")
        if raw is not None:
            typed, notes = typed_properties("entity", "TranslationDetail", _as_dict(raw) or {}, "Translation Details") \
                if _as_dict(raw) is not None else (None, [f"not applied: Translation Details: expected a "
                                                           f"dictionary of translation properties, got {raw!r}"])
            record_not_applied(attributes, "Translation Details", notes)
            if typed and len(typed) > 1:
                try:
                    await self.client.classification_manager._async_set_translation(
                        guid, {"class": "NewElementRequestBody", "properties": typed})
                    self.add_related_result("Translation", guid=guid, message="Set")
                except PyegeriaException as e:
                    self.add_related_result("Translation", guid=guid, status="failure", message=describe_exception(e))

        if given("User Defined Status") is not None:
            record_not_applied(attributes, "User Defined Status", [
                "not applied: User Defined Status: no Egeria property on this element (only CollectionMembership "
                "links have one); for authored elements use User Defined Content Status with Content Status OTHER"])
        if given("Supplementary Properties") is not None:
            record_not_applied(attributes, "Supplementary Properties", [
                "not applied: Supplementary Properties: Egeria keeps them on a separate glossary term linked by "
                "SupplementaryProperties, which Dr.Egeria doesn't create yet"])
        for note in not_applied_notes(attributes):
            self._add_warning(note)

    async def _sync_referenceable_classifications(self, guid: str, attributes: Dict[str, Any]) -> None:
        """
        Apply the Security Tags / Policy Management Point classifications when
        the corresponding embedded Dr.Egeria attribute is present. See the
        docstring on _REFERENCEABLE_CLASSIFICATION_MAP above for why these two
        (and not the other 3 dead classification attributes on the same
        bundle) are handled generically here.
        """
        # Deferred import: curation.py imports AsyncBaseCommandProcessor from
        # this module, so importing curation.py's symbols at module load time
        # here would be circular. Safe as a call-time import -- both modules
        # are fully loaded by the time any command actually executes.
        from md_processing.v2.curation import CLASSIFICATION_METHODS, CURATION_CLASSIFICATION_CLIENTS

        for attr_name, om_type in self._REFERENCEABLE_CLASSIFICATION_MAP.items():
            attr_data = attributes.get(attr_name, {})
            if "value" not in attr_data:
                continue
            value = attr_data.get("value")

            spec = CLASSIFICATION_METHODS[om_type]
            client_attr = CURATION_CLASSIFICATION_CLIENTS.get(om_type)
            client = getattr(self.client, client_attr) if client_attr else self.client.classification_manager
            set_method = getattr(client, spec.set_method)
            clear_method = getattr(client, spec.clear_method)

            try:
                if not value:
                    await clear_method(guid)
                    self.add_related_result(attr_name, guid=guid, message="Cleared")
                    continue

                if om_type == "PolicyManagementPoint":
                    # Dictionary-style attribute {point_type, name, description} ->
                    # PolicyManagementPointProperties {pointType, label, description}
                    # (confirmed against Egeria-api-governance-officer.http).
                    if not isinstance(value, dict):
                        logger.warning(f"'{attr_name}' expects a dictionary value; skipping classification sync.")
                        continue
                    properties = {"class": spec.props_class}
                    if value.get("point_type"):
                        properties["pointType"] = value["point_type"]
                    if value.get("name"):
                        properties["label"] = value["name"]
                    if value.get("description"):
                        properties["description"] = value["description"]
                else:
                    # Security Tags: Simple-List-style attribute -> SecurityTagsProperties.securityLabels
                    # (confirmed against Egeria-api-classification-explorer.http).
                    labels = value if isinstance(value, list) else [value]
                    properties = {"class": spec.props_class, "securityLabels": labels}

                body = {"class": "NewClassificationRequestBody", "properties": properties}
                await set_method(guid, body)
                self.add_related_result(attr_name, guid=guid, message="Set")
            except PyegeriaException as e:
                logger.error(f"Error syncing {attr_name} for {guid}: {e}")
                self.add_related_result(attr_name, guid=guid, status="failure", message=str(e))

    # Dr.Egeria attribute name -> CLASSIFICATION_METHODS key. ClassWord/Modifier/
    # PrimeWord's real Egeria endpoints (glossary-manager's is-class-word/
    # is-modifier/is-prime-word) are GlossaryTerm-only
    # (`/glossaries/terms/{term_guid}/is-class-word`, confirmed against
    # pyegeria/omvs/glossary_manager.py) -- unlike Security Tags/Policy
    # Management Point above, these must NOT be synced generically for every
    # Create command's guid, or a non-term element's guid would 400 against a
    # term-only URL. Per dwolfson's direction (PYEGERIA_ISSUES.md ISSUE-77):
    # removed from the shared "Referenceable" bundle everywhere except the
    # term-specific "Glossary Term Base" bundle, and only ever called from
    # TermProcessor/QuestionProcessor (md_processing.v2.glossary) where the
    # guid is known to be a real GlossaryTerm.
    _TERM_NAMING_CLASSIFICATION_MAP = {
        "Class Word Classification": "ClassWord",
        "Modifier Classification": "Modifier",
        "Prime Word Classification": "PrimeWord",
    }

    async def _sync_term_naming_classifications(self, term_guid: str, attributes: Dict[str, Any]) -> None:
        """Apply the Class Word / Modifier / Prime Word naming-standard marker
        classifications when the corresponding embedded Dr.Egeria attribute is
        present. Only call this with a GUID known to be a GlossaryTerm -- see
        the docstring on _TERM_NAMING_CLASSIFICATION_MAP above."""
        from md_processing.v2.curation import CLASSIFICATION_METHODS, CURATION_CLASSIFICATION_CLIENTS

        for attr_name, om_type in self._TERM_NAMING_CLASSIFICATION_MAP.items():
            attr_data = attributes.get(attr_name, {})
            if "value" not in attr_data:
                continue
            value = attr_data.get("value")

            spec = CLASSIFICATION_METHODS[om_type]
            client_attr = CURATION_CLASSIFICATION_CLIENTS.get(om_type)
            client = getattr(self.client, client_attr) if client_attr else self.client.classification_manager
            set_method = getattr(client, spec.set_method)
            clear_method = getattr(client, spec.clear_method)

            try:
                if not value:
                    await clear_method(term_guid)
                    self.add_related_result(attr_name, guid=term_guid, message="Cleared")
                    continue
                body = {"class": "NewClassificationRequestBody", "properties": {"class": spec.props_class}}
                await set_method(term_guid, body)
                self.add_related_result(attr_name, guid=term_guid, message="Set")
            except PyegeriaException as e:
                logger.error(f"Error syncing {attr_name} for {term_guid}: {e}")
                self.add_related_result(attr_name, guid=term_guid, status="failure", message=str(e))

    async def _sync_zone_membership(self, guid: str, attributes: Dict[str, Any]) -> None:
        """
        Apply the "Zone Membership" attribute (a ZoneMembershipProperties classification,
        not a plain Referenceable property) to the element just created/updated.

        Egeria's classification handler reclassifies in place, so a single
        add_zone_membership call is safe for both create and update.

        An empty or absent Zone Membership sets no zones and leaves any existing
        zones as they are, on Create and on Update. The Basic templates show the
        attribute with no value, so a blank heading must not clear an element's
        zones. To remove zones, use "Declassify Zone Membership".
        """
        zones = attributes.get("Zone Membership", {}).get("value")
        if not zones:
            return
        try:
            body = {
                "class": "NewClassificationRequestBody",
                "properties": {"class": "ZoneMembershipProperties", "zoneMembership": zones},
            }
            await self.client._async_add_zone_membership(guid, body)
            self.add_related_result("Zone Membership", guid=guid, message=f"Set to {zones}")
        except PyegeriaException as e:
            logger.error(f"Error syncing Zone Membership for {guid}: {e}")
            self.add_related_result("Zone Membership", guid=guid, status="failure", message=str(e))

    def _note_local_only_syncs(self, attributes: Dict[str, Any]) -> None:
        """Record that a Zone Membership given on a local-only write was not written to Egeria."""
        if attributes.get("Zone Membership", {}).get("value"):
            self.add_related_result("Zone Membership", status="skipped", message="not written (local only)")

    async def _sync_parent_relationship(self, guid: str, attributes: Dict[str, Any]) -> None:
        """
        Establish the relationship declared by 'Parent ID' + 'Parent Relationship
        Type Name' (+ optional 'Parent Relationship Attributes'/'Parent at End1')
        on the element just created/updated.

        Egeria's create-time NewElementRequestBody bundles "create the element"
        and "link it to this one named parent relationship" into a single call -
        there is no Update-time equivalent of that shortcut (UpdateElementRequestBody
        has no anchor/parent fields at all), so on Update this relationship was
        previously silently dropped. This applies the same effect explicitly via
        the generic MetadataExpert relationship calls (any Egeria relationship
        type, not just ones with a dedicated OMVS wrapper), for both Create and
        Update - idempotent, so calling it after a Create (where the shortcut
        already established it) is a safe no-op.

        Anchor ID / Anchor Scope ID are NOT handled here - Egeria implements
        anchoring as a classification, not a relationship, so this mechanism
        doesn't apply to them.

        Add only, never delete (ISSUE-181). Only relationships with this element
        at the child end (the end opposite the parent) are compared, and an
        existing link to a different parent is left in place and reported. It
        used to look at both ends and delete the last link of the type that was
        not the named parent: on a folder, that was one of its own members'
        CollectionMembership links. To move an element, remove the old link
        explicitly (e.g. Remove Member from Collection).
        """
        parent_guid = attributes.get("Parent ID", {}).get("guid")
        if not parent_guid or str(parent_guid).startswith("(Planned:"):
            return

        rel_type = (
            attributes.get("Parent Relationship Type Name", {}).get("value")
            or attributes.get("Parent Relationship Type", {}).get("value")
        )
        if not rel_type:
            return

        # Typed (RelationshipProperties is polymorphic: a raw dict is a 400); keys the relationship
        # doesn't read are reported, not sent.
        rel_props, notes = parent_relationship_properties(attributes)
        for note in notes:
            self._add_warning(note)
        parent_at_end1 = attributes.get("Parent at End1", {}).get("value", True)
        end_1_guid, end_2_guid = (parent_guid, guid) if parent_at_end1 else (guid, parent_guid)

        try:
            other_parents = []
            try:
                async for related_guid in self._parent_links_of_type(guid, rel_type, parent_at_end1):
                    if related_guid == parent_guid:
                        return  # Already linked - idempotent no-op.
                    other_parents.append(related_guid)
            except _ParentLinksIncomplete:
                # Adding without seeing every link could duplicate the parent link.
                self.add_related_result("Parent Relationship", guid=parent_guid, status="failure",
                                        message=f"could not read every {rel_type} link; not added "
                                                f"(read: {_read_words(self._parent_link_read)})")
                return

            body = {
                "class": "NewRelatedElementsRequestBody",
                "type_name": rel_type,
                "metadata_element_1_guid": end_1_guid,
                "metadata_element_2_guid": end_2_guid,
            }
            if rel_props:
                # this endpoint reads a NewElementProperties property-value map
                body["properties"] = new_element_properties(rel_props)
            await self.client.metadata_expert._async_create_related_elements(body)
            message = f"Linked via {rel_type}"
            if (read := getattr(self, "_parent_link_read", None)) and read.get("end") != "confirmed":
                message += f" (the existing links were read: {_read_words(read)})"
            if other_parents:
                message += (f"; existing {rel_type} link(s) to {', '.join(other_parents)} left in place"
                            " (remove them explicitly to move the element)")
            self.add_related_result("Parent Relationship", guid=parent_guid, message=message)
        except PyegeriaException as e:
            logger.error(f"Error syncing parent relationship for {guid}: {e}")
            self.add_related_result("Parent Relationship", guid=guid, status="failure", message=str(e))

    _PARENT_LINK_PAGE_SIZE = 100
    _PARENT_LINK_MAX_PAGES = 100  # a bound, in case a server ignores startFrom

    async def _parent_links_of_type(self, guid: str, rel_type: str, parent_at_end1: bool):
        """Yield the GUIDs at the parent end of `guid`'s `rel_type` relationships.

        Only relationships with `guid` at the child end count: end 2 when the
        parent is at end 1, and the other way round. Egeria filters by
        `startingAtEnd`, and each entry's `elementAtEnd1`, when present, is
        checked as well. Read through the pager (pager step 4; a suspect path): acted on when the read
        reached the end; a limit (capped, stalled, the empty-run cap) raises _ParentLinksIncomplete.

        `_async_get_all_related_elements` returns a dict - {"startingElement",
        "elementList", "mermaidGraph"} - whose entries are the low-level
        MetadataExpert shape (type.typeName / relationshipGUID /
        element.elementGUID), not the relationshipHeader/relatedElement shape of
        the domain get-by-guid calls.
        """
        from pyegeria.core.paging import async_page_all, log_end, paging_for
        child_end = 2 if parent_at_end1 else 1

        async def fetch(start, size):
            page = await self.client.metadata_expert._async_get_all_related_elements(
                guid, starting_at_end=child_end, start_from=start, page_size=size)
            element_list = page.get("elementList") if isinstance(page, dict) else None
            return element_list if isinstance(element_list, list) else None   # absent: null

        # Pager step 4, ruling (A) 3: a write path acts on a null-then-empty-probes end, logs and keeps the
        # read's trace (method, positions_read, end, end_reason), and stops only on a limit.
        paged = await async_page_all(fetch, fetch_page_size=self._PARENT_LINK_PAGE_SIZE,
                                     max_pages=self._PARENT_LINK_MAX_PAGES,
                                     **paging_for("get_all_related_elements"))
        self._parent_link_read = log_end("processors._parent_links_of_type", paged)
        if not paged.reached_end:
            raise _ParentLinksIncomplete(rel_type)
        for rel in paged.items:
            try:
                if rel["type"]["typeName"] != rel_type:
                    continue
                related_guid = rel["element"]["elementGUID"]
            except (KeyError, TypeError):
                continue
            at_end1 = rel.get("elementAtEnd1")
            if at_end1 is not None and bool(at_end1) != bool(parent_at_end1):
                continue  # the related element is at the child end: not a parent link
            yield related_guid

    def effective_for_lineage(self) -> bool:
        """Whether this command's requests are sent with forLineage=true.

        An explicit "For Lineage" value in the command wins. Otherwise editing
        commands default to True, so elements classified as Promise (visible
        only to lineage requests) can still be found and changed without the
        author adding For Lineage to every command; report commands (View/
        List/Run) default to False. Read from the raw command text, not the
        parsed attributes, because parsing itself already issues lookups.
        """
        raw = self.command.attributes.get("For Lineage") if isinstance(self.command.attributes, dict) else None
        if raw is not None and str(raw).strip():
            return str(raw).strip().lower() in {"true", "yes", "1", "on"}
        return self.command.verb not in VIEW_VERBS

    @staticmethod
    def _ignore_memento(element: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Treat a logically deleted (Memento-classified) element as not found.

        Editing commands run with forLineage=true so Promise-classified elements
        are visible, but that also exposes Memento elements, which must not be
        updated or turn a Create into an Update.
        """
        if isinstance(element, dict) and (element.get("elementHeader") or {}).get("memento"):
            logger.info(f"Ignoring logically deleted (Memento) element "
                        f"{element['elementHeader'].get('guid')} -- treating it as not found")
            return None
        return element

    async def execute(self) -> Dict[str, Any]:
        """
        Orchestrate the command execution flow.
        Returns a dictionary containing the output markdown and execution metadata.
        """
        with lineage_visible(self.effective_for_lineage()):
            return await self._execute()

    async def _execute(self) -> Dict[str, Any]:
        directive = self.context.get("directive", "process")
        
        # 1. Parse attributes using the spec-agnostic parser
        spec = self.get_command_spec()
        self.parsed_output = await self.parser.parse()
        attributes = self.parsed_output.get("attributes", {})

        # ISSUE-107: capture whether 'Qualified Name' was explicitly authored
        # in the markdown, before step 1a below can inject a *derived* one
        # under the same key (which would make the two indistinguishable by
        # the time step 4a runs). An explicit, user-supplied qualified name
        # already unambiguously identifies the target -- step 4a's
        # duplicate-Display-Name safety net exists to catch an *auto-derived*
        # qualified name silently colliding with an existing element under a
        # different one (ISSUE-59), which cannot happen when the user typed
        # the qualified name themselves and fetch_as_is() already looked it
        # up directly.
        explicit_qn_attr = attributes.get("Qualified Name", {}).get("value")
        self._user_supplied_qualified_name = bool(
            explicit_qn_attr and str(explicit_qn_attr).strip()
        )

        # ISSUE-77: the "Request ID" attribute (present on nearly every command
        # via the shared "Request Base" bundle) was parsed and validated but
        # never actually used anywhere -- self.context["request_id"] is always
        # the __init__-time auto-generated uuid4(), regardless of what a user
        # typed here. A rare/Advanced-level corner case (per dwolfson), so this
        # is deliberately minimal: an explicit value overrides the
        # auto-generated one for this command's own execution, rather than
        # building out a full user-facing request-id feature nothing consumes
        # yet.
        explicit_request_id = attributes.get("Request ID", {}).get("value")
        if explicit_request_id:
            self.context["request_id"] = explicit_request_id

        # Command-specific checks of attribute values (e.g. a Report Spec's Microflow JSON); an
        # error here fails pre-flight validation (step 2) with its words.
        for msg in self.check_parsed_attributes(attributes) or []:
            self.parsed_output["valid"] = False
            self.parsed_output.setdefault("errors", []).append(msg)

        # Extract Display Name if present
        if self.is_report_view_command():
            display_name = attributes.get("Report Spec", {}).get("value")
        else:
            display_name = attributes.get("Display Name", {}).get("value")
            if not display_name:
                # Fallback to other name-like attributes if possible
                for k, v in attributes.items():
                    if any(k.endswith(s) for s in [" Name", " ID", " Id"]) and k != "Qualified Name":
                        display_name = v.get("value")
                        if display_name:
                            break
            if not display_name:
                display_name = attributes.get("Name", {}).get("value")

        if display_name:
            self.parsed_output["display_name"] = display_name

        # 1a. Ensure qualified_name is derived early if possible
        self._qualified_name_was_derived = False
        if self.supports_target_element_lookup() and not self.parsed_output.get("qualified_name"):
            qn = self.derive_qualified_name(attributes)
            if qn:
                self._qualified_name_was_derived = True
                self.parsed_output["qualified_name"] = qn
                # Inject into attributes for consistency with legacy prop body helpers
                if "Qualified Name" not in attributes:
                    attributes["Qualified Name"] = {
                        "value": qn,
                        "valid": True,
                        "exists": True,
                        "status": "INFO"
                    }

        # 1b. Handle 'display' directive
        if directive == "display":
            self.as_is_element = self._ignore_memento(await self.fetch_as_is())
            if self.as_is_element:
                output = await self.render_result_markdown(self.as_is_element.get('elementHeader', {}).get('guid'))
            else:
                output = await self.display_only()
            
            return {
                "output": output,
                "status": "success",
                "message": f"Displayed {self.command.verb} {self.command.object_type}",
                "verb": self.command.verb,
                "object_type": self.canonical_object_type,
                "markdown_object_type": self.markdown_object_type,
                "display_name": self.parsed_output.get("display_name"),
                "qualified_name": self.parsed_output.get("qualified_name"),
                "warnings": self.parsed_output.get("warnings", [])
            }

        # 2. Pre-flight Validation (check required fields, etc.)
        if not self.parsed_output.get("valid", True):
            errors = self.parsed_output.get("errors", [])
            err_msg = "; ".join(errors) if errors else "General validation failure"
            full_message = f"Validation failed: {err_msg}"
            logger.error(f"{full_message} for {self.command.verb} {self.command.object_type}")
            logger.debug(f"Parsed Output: {self.parsed_output}")
            
            # Even if invalid, we want to show the diagnosis table if possible
            analysis = await self.validate_only()
            return {
                "output": analysis if directive == "validate" else self.command.raw_block,
                "analysis": analysis,
                "status": "failure",
                "message": full_message,
                "verb": self.command.verb,
                "object_type": self.canonical_object_type,
                "markdown_object_type": self.markdown_object_type,
                "display_name": self.parsed_output.get("display_name"),
                "qualified_name": self.parsed_output.get("qualified_name"),
                "found": self.parsed_output.get("exists", False),
                "errors": errors
            }

        # 3. Handle As-Is state and other pre-execution steps
        # Fetch As-Is state (Lookup by GUID or QN)
        # We do this BEFORE recording in planned_elements to avoid self-shadowing 
        # (where an element sees itself in 'planned' and skips the Egeria lookup)
        if self.supports_target_element_lookup():
            self.as_is_element = self._ignore_memento(await self.fetch_as_is())
            if self.as_is_element is None:
                self.as_is_element = await self._fetch_as_is_with_default_version(attributes)
        else:
            self.as_is_element = None

        # 4a. Check for duplicate display_name if we are creating a new element
        # ISSUE-107: skip this when the user explicitly supplied a Qualified
        # Name -- fetch_as_is() already looked that exact name up above and
        # found nothing, which is authoritative (no auto-derivation involved,
        # so there's nothing for this ambiguity check to catch). Skipping it
        # avoids a redundant, expensive ambiguous-Display-Name lookup on
        # every Create that already fully disambiguates its target.
        # Action-style commands (supports_target_element_lookup() False, e.g.
        # Create Subscription Type) never upsert by Display Name, so the
        # check is pointless for them -- and costs ~1s per candidate when the
        # name is shared.
        if (
            self.supports_target_element_lookup()
            and not self.as_is_element
            and not self._user_supplied_qualified_name
            and self.command.verb in ["Create", "Define", "Register", "Add", "Upsert"]
        ):
            display_name = attributes.get("Display Name", {}).get("value")
            if display_name:
                existing_guid = await self.resolve_element_guid(display_name, tech_type=self.egeria_type_name)
                if existing_guid and not existing_guid.startswith("(Planned:"):
                    # Try to fetch the full element and transition to Update to avoid 409 conflicts
                    try:
                        element = await self.fetch_element(existing_guid)
                        if element:
                            ele_props = element.get("properties", {}) if "properties" in element else element.get("elementProperties", {})
                            ele_qn = ele_props.get("qualifiedName")
                            my_qn = self.parsed_output.get("qualified_name")
                            if ele_qn and my_qn and ele_qn != my_qn:
                                # ISSUE-59: this is a real, silent-duplication risk, not just an
                                # informational log line -- proceeding as Create here will mint a
                                # second element sharing this Display Name. Surface it to the
                                # caller so it's visible in the rendered --process/--validate
                                # output, not only in the debug log.
                                msg = (
                                    f"Found existing element with Display Name '{display_name}' (GUID: "
                                    f"{existing_guid}) but under a different Qualified Name ('{ele_qn}' vs. "
                                    f"'{my_qn}'). Proceeding as Create -- if you meant to update/rename that "
                                    f"element, re-run with '### GUID {existing_guid}' to target it directly."
                                )
                                logger.info(msg)
                                self._add_warning(msg)
                            else:
                                self.as_is_element = element
                                logger.info(f"Element with Display Name '{display_name}' found in Egeria (GUID: {existing_guid}). Transitioning to Update.")
                        else:
                            msg = f"Warning: An element with Display Name '{display_name}' already exists in Egeria (QN or Display Name match) but could not be fetched."
                            logger.warning(msg)
                            self._add_warning(msg)
                    except Exception as fetch_err:
                        msg = f"Warning: An element with Display Name '{display_name}' already exists in Egeria (QN or Display Name match)."
                        logger.warning(f"{msg} Fetch error: {fetch_err}")
                        self._add_warning(msg)

        # 5. Determine element existence and handle Upsert (Create <-> Update) transitions
        #
        # Gated on supports_target_element_lookup(): a relationship-only
        # processor (GovernanceLinkProcessor, ActionProcessStepLinkProcessor,
        # LineageLinkProcessor/UpdateLineageRelationshipProcessor, ...) has no
        # target Referenceable element to track existence/qualified-name for,
        # so as_is_element is always None and current_qn is always empty --
        # which, left ungated, made every branch below fall into "doesn't
        # exist anywhere" and silently rewrite verb="Update" to verb="Create"
        # for ANY relationship processor with an Update command (confirmed
        # live, ISSUE-68 follow-up: broke the new "Update Certification"/
        # "Update License"/"Update Next Process Step" commands as well as the
        # pre-existing "Update Lineage Relationship", which had apparently
        # never been exercised through --validate/--process with a full
        # valid attribute set before).
        # current_qn is read unconditionally (referenced further down in this
        # method regardless of supports_target_element_lookup()); only the
        # existence/rewrite side effects below are gated.
        current_qn = self.parsed_output.get("qualified_name")
        if self.supports_target_element_lookup():
            planned = self.context.get("planned_elements")

            # Check if it was already planned by a previous command in the same file
            is_already_planned = False
            if isinstance(planned, set) and current_qn:
                is_already_planned = current_qn in planned

            if self.as_is_element:
                # Transition Create -> Update if it already exists in Egeria
                if self.command.verb in ["Create", "Define", "Register", "Add", "Upsert"]:
                    logger.info(f"Rewriting '{self.command.verb} {self.command.object_type}' to 'Update' as it already exists.")
                    self._create_run_again = True
                    self.command.verb = "Update"
                    self._drop_create_defaults()

                self.parsed_output["exists"] = True
                header = self.as_is_element.get('elementHeader', {})
                self.parsed_output["guid"] = header.get('guid')
            elif not is_already_planned:
                # Transition Update -> Create if it doesn't exist anywhere
                if self.command.verb in ["Update", "Modify", "Upsert"]:
                    logger.info(f"Rewriting '{self.command.verb} {self.command.object_type}' to 'Create' as it does not exist.")
                    self.command.verb = "Create"
                self.parsed_output["exists"] = False
            else:
                # Found in planned_elements (planned by previous command)
                self.parsed_output["exists"] = True
                self.parsed_output["is_planned"] = True
                # Note: Step 7 will resolve the (Planned: ...) GUID

            # Record this element in the shared 'planned_elements' set for subsequent commands
            if isinstance(planned, set) and current_qn and self.command.verb in ["Create", "Define", "Register", "Add", "Update", "Modify", "Upsert"]:
                planned.add(current_qn)

        # 6. Dry-run validation (optional/future)

        # 7. Global Lookups and Existential Checks for References
        # For report commands, only explicit reference-style attributes are resolved.
        # For non-report commands, retain broader heuristics.
        for attr_name, attr_data in attributes.items():
                # Get the style from the attribute data (provided by AttributeFirstParser) or fallback to spec
                spec_style = attr_data.get("style", "Simple")
                spec_existing = attr_data.get("existing_element", "")

                # --- PATCH: Only use valid element types for endpoint GUID resolution ---
                # If spec_existing looks like a relationship type, skip it as a type constraint.
                # Relationship types in Egeria are usually CamelCase with no 'Element' suffix and not OpenMetadataRoot.
                # We'll use a simple heuristic: if it ends with 'Description', 'Assignment', 'Relationship', or is in a known set, skip it.
                RELATIONSHIP_TYPE_SUFFIXES = ("Description", "Assignment", "Relationship", "Link", "Reference", "Membership", "Dependency", "Composition")
                KNOWN_RELATIONSHIP_TYPES = {"DataDescription", "DataValueAssignment", "DataValueComposition", "DataValueDefinition", "DataClassComposition", "CertificationTypeAssignment", "CollectionMembership", "ProductDependency"}
                sanitized_spec_existing = spec_existing
                if spec_existing and (spec_existing.endswith(RELATIONSHIP_TYPE_SUFFIXES) or spec_existing in KNOWN_RELATIONSHIP_TYPES):
                    sanitized_spec_existing = None

                # Heuristics for identifying what attributes represent references to other elements
                # We exclude common string attributes that might contain keywords like "Reference" or "Name"
                non_ref_names = [
                    "Display Name", "Qualified Name", "Description", "Label",
                    "Reference Abstract", "Reference Title", "Reference Description",
                    "Abstract", "Title", "Category", "Organization", "URL", "License", "Copyright",
                    "Identifier", "Domain", "Summary"
                ]

                explicit_ref_styles = {"Reference Name", "Reference Name List", "Reference", "ID", "GUID"}

                if self.is_report_view_command():
                    is_ref_candidate = spec_style in explicit_ref_styles
                else:
                    is_ref_candidate = (
                        spec_style in explicit_ref_styles
                    ) or (
                        spec_existing != "" and spec_style in ["Simple", "Simple List", "List", "NameList"]
                    ) or (
                        any(k in attr_name for k in ["Id", "GUID", "Name", "Reference"])
                        and attr_name not in non_ref_names
                        # "Simple"/"Simple List"/"List"/"NameList" without an explicit
                        # `existing_element` type (already handled above) are plain data,
                        # not element references, regardless of what the attribute name
                        # contains - e.g. "Match Property Names" (Simple List) is a list
                        # of arbitrary property-name strings, not a list of Egeria
                        # elements to resolve. Without this exclusion, the substring
                        # heuristic on "Name" wrongly flagged it as a reference
                        # candidate, and every one of its plain string values then
                        # failed resolution.
                        and spec_style not in ["Simple", "Simple List", "List", "NameList", "Enum", "Valid Value", "ValidValue", "Dictionary", "KeyValue", "Enumeration", "Integer", "Boolean", "Simple Int", "Simple Float", "Bool", "Table", "Line List"]
                    )

                # More precise check: if it's already got a GUID or guid_list, don't re-resolve.
                # If it's a value but no GUID/guid_list, and it's a candidate, try to resolve.
                val = attr_data.get("value")
                batch_targets = self.context.get("batch_target_qns", set())
                if val and not attr_data.get("guid") and not attr_data.get("guid_list") and is_ref_candidate:
                    if isinstance(val, list):
                        guid_list = []
                        failed_items = []
                        for item in val:
                            guid = await self.resolve_element_guid(item, tech_type=sanitized_spec_existing)
                            if guid:
                                guid_list.append(guid)
                            else:
                                failed_items.append(item)
                        if guid_list:
                            attr_data["guid_list"] = guid_list
                            attr_data["exists"] = len(guid_list) == len(val)
                            if any(g.startswith("(Planned:") for g in guid_list):
                                attr_data["is_planned"] = True
                        if failed_items:
                            # A failed item may just be a forward reference - a name that
                            # belongs to a command elsewhere in this batch that simply
                            # hasn't run yet. Only hard-fail on names that aren't
                            # recognized as a legitimate batch target at all; defer the
                            # command (retried in a later dispatch_batch round) for the rest.
                            genuinely_failed = [item for item in failed_items if item not in batch_targets]
                            if genuinely_failed:
                                # Mirror the single-value branch below: an unresolvable list item must
                                # not be silently dropped - previously, a wholly- or partially-unresolvable
                                # list (e.g. a "Reference Name List" attribute like Sub-Projects referencing
                                # an element listed later in the same file) produced no error at all, so
                                # the attribute appeared to succeed while quietly doing nothing.
                                attr_data["exists"] = False
                                attr_data["valid"] = False  # Treat as invalid to block execution
                                unknown_items = [i for i in genuinely_failed if self._lookup_was_unknown(i)]
                                if unknown_items:   # pager step 6: unknown is never "not found"
                                    msg = (f"Couldn't tell whether referenced element(s) {unknown_items} for attribute "
                                           f"'{attr_name}' exist in Egeria (the lookup failed); nothing was written.")
                                    others = [i for i in genuinely_failed if i not in unknown_items]
                                    if others:
                                        msg += f" Referenced element(s) {others} not found."
                                else:
                                    msg = f"Referenced element(s) {genuinely_failed} for attribute '{attr_name}' not found."
                                if attr_data.get("errors") is None: attr_data["errors"] = []
                                attr_data["errors"].append(msg)
                                logger.error(msg)
                                if "errors" not in self.parsed_output:
                                    self.parsed_output["errors"] = []
                                self.parsed_output["errors"].append(msg)
                            else:
                                attr_data["exists"] = False
                                attr_data["batch_deferred"] = True
                                self.parsed_output["deferred"] = True
                    else:
                        # Try to resolve GUID from cache or Egeria
                        guid = await self.resolve_element_guid(val, tech_type=sanitized_spec_existing)
                        if guid:
                            attr_data["guid"] = guid
                            # If it's a 'Planned' element, it counts as exists for validation
                            attr_data["exists"] = True
                            if guid.startswith("(Planned:"):
                                attr_data["is_planned"] = True
                        elif val in batch_targets:
                            # Forward reference: this name belongs to a command later in
                            # the same batch that hasn't run yet. Defer instead of failing.
                            attr_data["exists"] = False
                            attr_data["batch_deferred"] = True
                            self.parsed_output["deferred"] = True
                        else:
                            # If it's a candidate ref and we couldn't resolve it, mark as not found
                            attr_data["exists"] = False
                            attr_data["valid"] = False # Treat as invalid to block execution
                            if self._lookup_was_unknown(val):   # pager step 6: unknown is never "not found"
                                msg = (f"Couldn't tell whether referenced element '{val}' for attribute '{attr_name}' "
                                       f"exists in Egeria (the lookup failed); nothing was written.")
                            else:
                                msg = f"Referenced element '{val}' for attribute '{attr_name}' not found."
                            if attr_data.get("errors") is None: attr_data["errors"] = []
                            attr_data["errors"].append(msg)
                            logger.error(msg)
                            if "errors" not in self.parsed_output:
                                self.parsed_output["errors"] = []
                            self.parsed_output["errors"].append(msg)


        # 7. Check for existence of the target element (As-Is state)
        if self.supports_target_element_lookup():
            if self.as_is_element:
                logger.debug(f"Element found! GUID: {self.parsed_output.get('guid')}")
            else:
                # Check if it's planned (defined earlier in the document)
                # We only allow resolution to (Planned: ...) if it was already planned 
                # BEFORE this command added itself to planned_elements.
                if is_already_planned:
                    guid = await self.resolve_element_guid(current_qn)
                    if guid and guid.startswith("(Planned:"):
                        logger.debug(f"Element is Planned! GUID: {guid}")
                        self.parsed_output["exists"] = True
                        self.parsed_output["guid"] = guid
                        self.parsed_output["is_planned"] = True
                else:
                    logger.debug(f"Element NOT found for QN: '{current_qn}'")
                    self.parsed_output["exists"] = False
                    if self.command.verb == "Update":
                        logger.debug(f"Target element for 'Update' not found: {self.parsed_output.get('qualified_name') or self.command.object_type}")
                        if "errors" not in self.parsed_output:
                            self.parsed_output["errors"] = []
                        self.parsed_output["errors"].append(f"Target element for 'Update' not found.")

                        analysis = await self.validate_only()
                        return {
                            "output": analysis if directive == "validate" else self.command.raw_block,
                            "analysis": analysis,
                            "status": "failure",
                            "message": f"Target element for Update not found.",
                            "verb": self.command.verb,
                            "object_type": self.canonical_object_type,
                            "markdown_object_type": self.markdown_object_type,
                            "display_name": self.parsed_output.get("display_name"),
                            "qualified_name": self.parsed_output.get("qualified_name"),
                            "found": False,
                            "errors": self.parsed_output["errors"]
                        }

        # 8. Decouple Analysis from Output
        self._note_not_applied()
        analysis = await self.validate_only()

        # 9. Action Dispatch
        if directive == "validate":
            errors = self.parsed_output.get("errors") or []
            status = "success" if not errors else "failure"
            guid = self.parsed_output.get("guid")
            # On failure, surface the actual validation error(s) (e.g. "Referenced
            # element 'X' for attribute 'Y' not found.") rather than the generic
            # "Validated ..." success-shaped message — and include "errors" in the
            # result so callers building a structured response (e.g. the MCP
            # server's _build_structured_response) can route this into
            # validation_errors with the real text instead of falling through to
            # a generic execution_errors entry with no useful detail.
            message = (
                f"Validated {self.command.verb} {self.command.object_type}"
                + (f" (GUID: {guid})" if guid else "")
                if status == "success"
                else "; ".join(errors)
            )
            deferred = bool(self.parsed_output.get("deferred"))
            if status == "success" and deferred:
                # A forward reference (names an element defined later in this
                # same batch) can't be confirmed during a single static preview
                # pass - validate mode never actually creates anything, so
                # there's nothing for it to resolve against yet. Not a real
                # problem (that's why status stays "success"), but say so
                # plainly rather than letting this look identical to a fully
                # resolved reference.
                message += " | Note: forward reference(s) not yet creatable in this preview - will resolve during --process"
            return {
                "output": analysis,
                "analysis": analysis,
                "status": status,
                "deferred": deferred,
                "message": message,
                "verb": self.command.verb,
                "object_type": self.canonical_object_type,
                "markdown_object_type": self.markdown_object_type,
                "display_name": self.parsed_output.get("display_name"),
                "qualified_name": self.parsed_output.get("qualified_name"),
                "guid": self.parsed_output.get("guid"),
                "found": self.parsed_output.get("exists", False),
                "warnings": self.parsed_output.get("warnings", []),
                "errors": errors,
            }
        
        # Check for blockers before applying changes
        if self.parsed_output.get("errors"):
            guid = self.parsed_output.get("guid")
            error_list = self.parsed_output['errors']
            error_msg = "; ".join(error_list)
            
            # Incorporate errors into the output markdown for better user feedback
            output = self.command.raw_block
            if error_list:
                output += "\n\n> ❌ **Execution Blocked**\n"
                for err in error_list:
                    output += f"> - {err}\n"
            
            return {
                "output": output,
                "analysis": analysis,
                "status": "failure",
                "message": f"Execution blocked: {error_msg}" + (f" (GUID: {guid})" if guid else ""),
                "verb": self.command.verb,
                "object_type": self.canonical_object_type,
                "markdown_object_type": self.markdown_object_type,
                "display_name": self.parsed_output.get("display_name"),
                "qualified_name": self.parsed_output.get("qualified_name"),
                "guid": self.parsed_output.get("guid"),
                "found": self.parsed_output.get("exists", False)
            }

        # Resolve any Planned GUIDs before applying changes
        attributes = self.parsed_output.get("attributes", {})
        for attr_name, attr_data in attributes.items():
            if attr_data.get("is_planned"):
                val = attr_data.get("value")
                if attr_data.get("guid") and str(attr_data["guid"]).startswith("(Planned:"):
                    real_guid = await self.resolve_element_guid(val)
                    if real_guid and not str(real_guid).startswith("(Planned:"):
                        attr_data["guid"] = real_guid
                        attr_data["is_planned"] = False
                    else:
                        if not self.context.get("final_round"):
                            # Still might resolve in a later dispatch_batch round -
                            # defer rather than declaring permanent failure.
                            self.parsed_output["deferred"] = True
                            return {
                                "output": self.command.raw_block,
                                "analysis": analysis,
                                "status": "deferred",
                                "deferred": True,
                                "message": f"Deferred: waiting on prerequisite element '{val}'",
                                "verb": self.command.verb,
                                "object_type": self.canonical_object_type,
                                "markdown_object_type": self.markdown_object_type
                            }
                        msg = f"Prerequisite element '{val}' was not successfully created or found."
                        logger.error(msg)
                        return {
                            "output": f"{self.command.raw_block}\n\n> ❌ **Execution Blocked**\n> - {msg}",
                            "analysis": analysis,
                            "status": "failure",
                            "message": f"Execution blocked: {msg}",
                            "verb": self.command.verb,
                            "object_type": self.canonical_object_type,
                            "markdown_object_type": self.markdown_object_type
                        }
                
                list_val = attr_data.get("guid_list")
                if list_val and any(str(g).startswith("(Planned:") for g in list_val):
                    new_list = []
                    names = attr_data.get("value", [])
                    if isinstance(names, list) and len(names) == len(list_val):
                        failed_names = []
                        for idx, g in enumerate(list_val):
                            if str(g).startswith("(Planned:"):
                                real_g = await self.resolve_element_guid(names[idx])
                                if real_g and not str(real_g).startswith("(Planned:"):
                                    new_list.append(real_g)
                                else:
                                    failed_names.append(names[idx])
                            else:
                                new_list.append(g)
                        
                        if failed_names:
                            if not self.context.get("final_round"):
                                self.parsed_output["deferred"] = True
                                return {
                                    "output": self.command.raw_block,
                                    "analysis": analysis,
                                    "status": "deferred",
                                    "deferred": True,
                                    "message": f"Deferred: waiting on prerequisite element(s) {failed_names}",
                                    "verb": self.command.verb,
                                    "object_type": self.canonical_object_type,
                                    "markdown_object_type": self.markdown_object_type
                                }
                            msg = f"Prerequisite elements {failed_names} were not successfully created or found."
                            logger.error(msg)
                            return {
                                "output": f"{self.command.raw_block}\n\n> ❌ **Execution Blocked**\n> - {msg}",
                                "analysis": analysis,
                                "status": "failure",
                                "message": f"Execution blocked: {msg}",
                                "verb": self.command.verb,
                                "object_type": self.canonical_object_type,
                                "markdown_object_type": self.markdown_object_type
                            }
                        else:
                            attr_data["guid_list"] = new_list
                            attr_data["is_planned"] = False

        # A "standalone" command (its entire purpose IS a relationship - e.g.
        # Link Project Hierarchy, Link Term-Term Relationship - discriminated by
        # having no qualified_name of its own, since derive_qualified_name()
        # returns "" for attach-only commands) has nothing to create on its own.
        # If one of its references is still only a forward-reference-in-waiting,
        # skip apply_changes() entirely and retry the whole command next round,
        # rather than running it now with a still-unresolved reference.
        if self.parsed_output.get("deferred") and not current_qn and not self.context.get("final_round"):
            return {
                "output": self.command.raw_block,
                "analysis": analysis,
                "status": "deferred",
                "deferred": True,
                "message": "Deferred: waiting on forward reference(s) to resolve",
                "verb": self.command.verb,
                "object_type": self.canonical_object_type,
                "markdown_object_type": self.markdown_object_type,
                "display_name": self.parsed_output.get("display_name"),
                "qualified_name": self.parsed_output.get("qualified_name"),
                "found": self.parsed_output.get("exists", False)
            }

        # Pager step 5 (the exists-lookups ruling, 6): a lookup that failed with an error other than Egeria's
        # not-found can't say the target is absent, so a command whose target wasn't found doesn't write: a
        # transport, auth or timeout error must never make Create-or-Update create a duplicate.
        unknown = self.__dict__.get("_lookups_unknown") or []
        if unknown and self.supports_target_element_lookup() and not self.as_is_element:
            msg = f"{'; '.join(unknown)}, so nothing was created or changed. Try again."
            logger.error(f"Execution blocked for {self.command.verb} {self.command.object_type}: {msg}")
            return {
                "output": f"{self.command.raw_block}\n\n> ❌ **Execution Blocked**\n> - {msg}",
                "analysis": analysis,
                "status": "failure",
                "message": f"Execution blocked: {msg}",
                "verb": self.command.verb,
                "object_type": self.canonical_object_type,
                "markdown_object_type": self.markdown_object_type,
                "display_name": self.parsed_output.get("display_name"),
                "qualified_name": self.parsed_output.get("qualified_name"),
                "found": False,
                "errors": unknown,
            }

        try:
            if self.context.get("debug"):
                print(
                    f"\n\033[1;36m══ DEBUG CMD: {self.command.verb} {self.command.object_type}"
                    f" | display_name={self.parsed_output.get('display_name', '')!r}"
                    f" | GUID={self.parsed_output.get('guid', 'new')} ══\033[0m"
                )
            try:
                await self._prepare_additional_properties()
                output = await self.apply_changes()
            finally:
                self._report_unapplied()
        except PyegeriaException as e:
            logger.error(f"Command String: {self.command.raw_block}")
            if self.last_body:
                logger.error(f"Request Body: {json.dumps(self.last_body, indent=2, default=str)}")
            logger.exception(f"Error applying changes for {self.command.verb} {self.command.object_type}")
            print_basic_exception(e)
            return {
                "output": self.command.raw_block,
                "analysis": analysis,
                "status": "failure",
                "message": f"Execution failed: {describe_exception(e)}",
                "verb": self.command.verb,
                "object_type": self.canonical_object_type,
                "markdown_object_type": self.markdown_object_type,
                "display_name": self.parsed_output.get("display_name"),
                "qualified_name": self.parsed_output.get("qualified_name"),
                "found": self.parsed_output.get("exists", False),
                "warnings": self.parsed_output.get("warnings", []),
                "errors": [describe_exception(e)]
            }
        except Exception as e:
            logger.error(f"Command String: {self.command.raw_block}")
            if self.last_body:
                logger.error(f"Request Body: {json.dumps(self.last_body, indent=2, default=str)}")
            logger.exception(f"Error applying changes for {self.command.verb} {self.command.object_type}")
            return {
                "output": self.command.raw_block,
                "analysis": analysis,
                "status": "failure",
                "message": f"Execution failed: {describe_exception(e)}",
                "verb": self.command.verb,
                "object_type": self.canonical_object_type,
                "markdown_object_type": self.markdown_object_type,
                "display_name": self.parsed_output.get("display_name"),
                "qualified_name": self.parsed_output.get("qualified_name"),
                "found": self.parsed_output.get("exists", False),
                "warnings": self.parsed_output.get("warnings", []),
                "errors": [describe_exception(e)]
            }
        
        # 10. Post-execution: Update the cache on success
        guid = self.parsed_output.get("guid") or attributes.get("guid")
        if isinstance(output, str) and output and not output.startswith(self.command.raw_block): # Basic success check
            qn = self.parsed_output.get("qualified_name")
            if qn and guid:
                d_name = self.parsed_output.get("display_name") or qn
                update_element_dictionary(qn, {"guid": guid, "display_name": d_name})

            if guid and self.command.verb in ["Create", "Define", "Register", "Add", "Update", "Modify", "Upsert"]:
                related_before = len(self.related_results)
                if self.parsed_output.get("local_only"):
                    # Written to a local store only (e.g. a Dashboard Sheet with no Egeria connection):
                    # `guid` is not an Egeria GUID, so nothing is synced to Egeria.
                    self._note_local_only_syncs(attributes)
                else:
                    await self._sync_zone_membership(guid, attributes)
                    await self._sync_parent_relationship(guid, attributes)
                    await self._sync_governance_classifications(guid, attributes)
                    await self._sync_referenceable_classifications(guid, attributes)
                    await self._sync_search_keywords(guid, attributes)
                    await self._sync_referenceable_extras(guid, attributes)
                # A processor that found nothing to change can't speak for these syncs: each says what it did.
                if self.parsed_output.get("outcome") == "unchanged" and len(self.related_results) > related_before:
                    self.parsed_output["outcome"] = "updated"

        deferred = bool(self.parsed_output.get("deferred")) and not self.context.get("final_round")

        # PY-48: a Create/Update that wrote nothing, or whose element cannot be named, is not a success.
        unconfirmed = self._unconfirmed_write(output, guid, deferred)
        if unconfirmed:
            logger.error(f"{self.command.verb} {self.command.object_type}: {unconfirmed}")
            return {
                "output": self.command.raw_block,
                "analysis": analysis,
                "status": "failure",
                "message": f"Execution failed: {unconfirmed}",
                "verb": self.command.verb,
                "object_type": self.canonical_object_type,
                "markdown_object_type": self.markdown_object_type,
                "display_name": self.parsed_output.get("display_name"),
                "qualified_name": self.parsed_output.get("qualified_name"),
                "found": self.parsed_output.get("exists", False),
                "warnings": self.parsed_output.get("warnings", []),
                "errors": [unconfirmed],
            }

        if deferred and output == self.command.raw_block:
            # Nothing was actually applied yet (a standalone-flavor command's own
            # duplicate resolution deferred without going through apply_changes()'s
            # normal output) - say so plainly rather than claiming "Executed".
            message = f"Deferred {self.command.verb} {self.command.object_type}: waiting on forward reference(s) to resolve"
        else:
            message = f"Executed {self.command.verb} {self.command.object_type}" + (f" (GUID: {guid})" if guid else "")
            if self.parsed_output.get("outcome") == "unchanged":
                message += " | unchanged: Egeria already held these values, so nothing was written"
            if not guid and self.command.verb == "Create" and not self.parsed_output.get("local_only"):
                # A summary row must never claim a create it can't name (F-A 7).
                message += " | no element GUID was returned, so the created element can't be named"
            if deferred:
                message += " | Pending: reference(s) still awaiting later resolution"

        if self.related_results:
            rel_parts = [
                f"{r['label']}" + (f" (GUID: {r['guid']})" if r.get('guid') else "") +
                (f" - {r['status'].upper()}" if r.get('status') != "success" else "")
                for r in self.related_results
            ]
            message += " | Related: " + "; ".join(rel_parts)

        return {
            "output": output,
            "analysis": analysis,
            "status": "success",
            "deferred": deferred,
            "message": message,
            "verb": self.command.verb,
            "object_type": self.canonical_object_type,
            "markdown_object_type": self.markdown_object_type,
            "display_name": self.parsed_output.get("display_name"),
            "guid": guid,
            "qualified_name": self.parsed_output.get("qualified_name"),
            "found": self.parsed_output.get("exists", False),
            # created / updated / unchanged, from processors that tell them apart (Glossary Term so far);
            # None means the processor didn't say, never "unchanged".
            "outcome": self.parsed_output.get("outcome"),
            "warnings": self.parsed_output.get("warnings", [])
        }

    #: verbs whose command writes an element and so must be able to name it afterwards
    WRITE_VERBS = ("Create", "Define", "Register", "Update", "Modify", "Upsert")

    def _unconfirmed_write(self, output: Any, guid: Optional[str], deferred: bool) -> str:
        """Words saying why a Create/Update-type command that ran is not confirmed as written, or "" (PY-48).

        Two cases: the processor handed back the block it was given (or nothing), so it applied nothing; or it came
        back with no element GUID (None or empty), so nothing it did can be named or read back. A deferred command
        has not run yet and a local-only one (a Dashboard Sheet with no Egeria connection) has no Egeria element.
        """
        if self.command.verb not in self.WRITE_VERBS or deferred or self.parsed_output.get("local_only"):
            return ""
        what = f"{self.command.verb} {self.command.object_type}"
        handed_back_the_block = output == self.command.raw_block and not self.parsed_output.get("render_failed")
        if not output or handed_back_the_block:
            return f"{what} applied nothing: no change was made to Egeria, so it is not reported as done."
        if not guid:
            return (f"{what} returned no GUID, so Egeria's element cannot be named or read back and the write is "
                    f"not confirmed.")
        return ""

    def _spec_attribute_default(self, name: str) -> Optional[str]:
        """The command spec's non-empty default_value for attribute `name`, or None."""
        spec = self.get_command_spec() or {}
        attrs = spec.get("Attributes", spec.get("attributes", [])) or []
        items = attrs.items() if isinstance(attrs, dict) else []
        if isinstance(attrs, list):
            for attr_obj in attrs:
                if not isinstance(attr_obj, dict) or not attr_obj:
                    continue
                if "name" in attr_obj and "variable_name" in attr_obj:
                    items = [*items, (attr_obj["name"], attr_obj)]
                else:
                    items = [*items, next(iter(attr_obj.items()))]
        for canonical_name, details in items:
            if canonical_name == name and isinstance(details, dict):
                value = details.get("default_value")
                if value is not None and str(value).strip():
                    return str(value).strip()
        return None

    async def _fetch_as_is_with_default_version(self, attributes: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Issue #613: an Update that names its element by Display Name only finds nothing when Create added the
        default Version Identifier to the qualified name (defaults aren't applied to updates), and the Update was then
        rewritten to a Create, making a duplicate.

        When the lookup found nothing, the verb is Update/Modify/Upsert, the user gave no GUID, Qualified Name or
        Version Identifier, and the command has a default Version Identifier, look up once more with that default.
        The default is used for the lookup only: it is removed again, so the update stays sparse. This goes through the
        command's own fetch_as_is, so it never matches another type. Returns the element, or None with every change
        undone (and the usual Update -> Create rewrite then applies)."""
        if self.command.verb not in ("Update", "Modify", "Upsert") or not getattr(self, "_qualified_name_was_derived", False):
            return None
        if any((attributes.get(a) or {}).get("value") for a in ("GUID", "Version Identifier")):
            return None
        default_vi = self._spec_attribute_default("Version Identifier")
        if not default_vi:
            return None
        first_qn = self.parsed_output.get("qualified_name")
        qn_attr = attributes.get("Qualified Name")
        attributes["Version Identifier"] = {"value": default_vi, "valid": True, "exists": True, "status": "INFO"}
        try:
            qn = self.derive_qualified_name(attributes)
        finally:
            del attributes["Version Identifier"]
        if not qn or qn == first_qn:
            return None
        self.parsed_output["qualified_name"] = qn
        if isinstance(qn_attr, dict):
            qn_attr["value"] = qn
        element = self._ignore_memento(await self.fetch_as_is())
        if isinstance(element, dict) and element:
            note = (f"{self.command.verb} {self.command.object_type}: matched '{qn}' by the default Version Identifier "
                    f"{default_vi} (no Version Identifier, Qualified Name or GUID was given)")
            logger.info(note)
            self._add_warning(note)
            return element
        self.parsed_output["qualified_name"] = first_qn
        if isinstance(qn_attr, dict):
            qn_attr["value"] = first_qn
        return None

    def derive_qualified_name(self, attributes: Optional[Dict[str, Any]] = None) -> str:
        """
        Derive a qualified_name from 'Display Name' (or other basis) and the command spec.
        """
        if not self.supports_target_element_lookup():
            return ""

        if attributes is None:
            attributes = self.parsed_output.get("attributes", {})
            
        # 1. Find the best attribute to use as a name basis
        display_name = attributes.get("Display Name", {}).get("value")
        if not display_name:
            # Look for attributes marked as 'is_qualified_name_basis' in the spec
            spec = self.get_command_spec()
            basis_attr = None
            if spec and "attributes" in spec:
                for attr_name, attr_spec in spec["attributes"].items():
                    if attr_spec.get("is_qualified_name_basis"):
                        basis_attr = attr_name
                        break
            
            if basis_attr:
                display_name = attributes.get(basis_attr, {}).get("value")

        spec = self.get_command_spec()
        is_attach = spec.get("attach", False) if spec else False
        
        if not display_name:
            if is_attach:
                # For link commands, don't guess the QN from other elements' IDs/Names
                return ""
                
            # Look for ANY attribute ending in ' Name', ' ID', or ' Id' (e.g., 'Glossary Name', 'Term ID')
            for k, v in attributes.items():
                if any(k.endswith(s) for s in [" Name", " ID", " Id"]) and k != "Qualified Name":
                    display_name = v.get("value")
                    if display_name:
                        break
        
        if not display_name:
            # Try 'Name' strictly if present
            display_name = attributes.get("Name", {}).get("value")

        if not display_name:
            # Return empty if no basis found - will fail validation if required
            return ""

        if spec and "qn_prefix" in spec:
            qn_prefix = spec.get("qn_prefix")
        else:
            qn_prefix = self.command.object_type
        
        # Strip trailing colon and sanitize spaces if present (Egeria types cannot have spaces)
        if qn_prefix:
            qn_prefix = str(qn_prefix).replace(" ", "")
            if qn_prefix.endswith(':'):
                qn_prefix = qn_prefix[:-1]
        
        # Extract local qualifier (Namespace Path) and Version Identifier if present 
        local_qualifier = attributes.get("Namespace Path", {}).get("value")
        version_identifier = attributes.get("Version Identifier", {}).get("value")

        # Reach into 'collections' subclient which is guaranteed to have the helper
        helper = getattr(self.client, 'collections', self.client)
        if hasattr(helper, "__create_qualified_name__") and qn_prefix:
            return helper.__create_qualified_name__(
                type_name=qn_prefix,
                display_name=display_name,
                local_qualifier=local_qualifier,
                version_identifier=version_identifier or ""
            )
        else:
            # Basic fallback if SDK helper unavailable or if prefix is empty
            if qn_prefix:
                q_name = f"{qn_prefix}::{display_name}"
            else:
                q_name = display_name
                
            if local_qualifier:
                q_name = f"{local_qualifier}::{q_name}"
            if version_identifier:
                q_name = f"{q_name}::{version_identifier}"
            return q_name

    async def render_result_markdown(self, guid: str, element: Optional[Dict[str, Any]] = None) -> str:
        """
        Fetch the element by GUID and render it into markdown using the appropriate report_spec.
        `element`, when given, is rendered instead of fetching: for a command that wrote nothing, its
        as-is fetch is still current.
        """
        if not guid:
            return self.command.raw_block
            
        # 1. Determine the report spec name
        # Convention: <Type>-DrE (spaces replaced with dashes)
        # Use canonical_object_type to ensure we get 'Glossary-Term-DrE' instead of 'Term-DrE'
        base_report_spec_name = make_format_set_name_from_type(self.canonical_object_type)
        
        from md_processing.md_processing_utils.common_md_proc_utils import EGERIA_USAGE_LEVEL
        level_suffix = f"-{EGERIA_USAGE_LEVEL.capitalize()}" if getattr(EGERIA_USAGE_LEVEL, 'capitalize', None) else "-Basic"
        report_spec_name = f"{base_report_spec_name}{level_suffix}"
        
        # 2. Fetch the element dictionary
        try:
            if not isinstance(element, dict):
                element = await self.fetch_element(guid)
            if not element or isinstance(element, str):
                logger.warning(f"Could not fetch element {guid} for rendering.")
                self.parsed_output["render_failed"] = True  # the write happened; only the read-back did not
                return self.command.raw_block
        except Exception as e:
            logger.error(f"Error fetching element for rendering: {e}")
            self.parsed_output["render_failed"] = True
            return self.command.raw_block

        # 3. Select the report spec
        columns_struct = select_report_spec(report_spec_name, "MD")
        if not columns_struct:
            columns_struct = select_report_spec(base_report_spec_name, "MD")
            
        if not columns_struct:
            msg = f"Report spec '{report_spec_name}' not found. Falling back to default."
            logger.warning(msg)
            if "warnings" not in self.parsed_output:
                self.parsed_output["warnings"] = []
            if msg not in self.parsed_output["warnings"]:
                self.parsed_output["warnings"].append(msg)
            columns_struct = select_report_spec("Referenceable", "MD")

        # 4. Generate the output
        try:
            markdown = generate_output(
                elements=[element],
                search_string=self.parsed_output.get("qualified_name", "Created/Updated Element"),
                entity_type=self.command.object_type,
                output_format="MD",
                columns_struct=columns_struct,
                extract_properties_func=populate_columns_from_properties
            )
            return markdown
        except Exception as e:
            logger.error(f"Error generating markdown: {e}")
            self.parsed_output["render_failed"] = True
            return self.command.raw_block

    async def fetch_element(self, guid: str, _max_timeout_retries: int = 2) -> Optional[Dict[str, Any]]:
        """
        Fetch the details of an element by GUID.
        Subclasses should override if MetadataExpert/Explorer is unavailable or if a specific OMAS method is needed.

        On a timeout, retries the *same* ClassificationExplorer call rather than falling
        through to the MetadataExpert fallback (ISSUE-51/52): a timeout means either the
        request was transient (a retry of the same call is exactly as likely to succeed as
        any other call would be) or the server is under sustained load (in which case a
        different endpoint is no more likely to succeed, and MetadataExpert's raw response
        isn't guaranteed to have the same shape as ClassificationExplorer's -- switching
        endpoints on a timeout traded a clean failure for a downstream KeyError crash).
        MetadataExpert stays the fallback for everything that *isn't* a timeout (not found,
        unsupported type, etc.), where switching endpoints is actually likely to help.
        """
        for attempt in range(_max_timeout_retries):
            try:
                # First try ClassificationExplorer (most standard and lightweight)
                logger.debug(f"fetch_element('{guid}') using client {self.client} (attempt {attempt + 1})")
                res = await getattr(self.client, "_async_get_element_by_guid_")(guid)
                logger.debug(f"fetch_element returned {res is not None}")
                if res and isinstance(res, dict):
                    # The structure from classification-explorer comes under "element" usually
                    if "element" in res:
                        return res["element"]
                    return res
                return res
            except PyegeriaTimeoutException as e:
                logger.debug(f"ClassificationExplorer fetch timed out (attempt {attempt + 1}/{_max_timeout_retries}): {e}")
                continue
            except Exception as e:
                logger.debug(f"ClassificationExplorer fetch failed: {e}")
                break

        try:
            # Fallback to MetadataExpert (more detailed properties) -- only reached for a
            # non-timeout failure, or after exhausting timeout retries above.
            # Reordered subclients in EgeriaTech ensure this hits metadata-expert first
            res = await self.client._async_get_metadata_element_by_guid(guid)
            if res and isinstance(res, dict):
                # metadata-expert answers in the raw OpenMetadataElement shape (elementGUID,
                # elementProperties.propertyValueMap); every caller reads the view-bean shape
                # (elementHeader, properties), so convert it, or the guid, qualifiedName and
                # Memento check silently read as absent.
                from pyegeria.core.element_shape import as_view_element
                return as_view_element(res)
        except Exception as e:
            logger.debug(f"MetadataExpert/Explorer fetch failed: {e}")

        return None

    def lookup_for_lineage(self) -> bool:
        """Whether this command's reference lookups include elements only visible to lineage
        requests. Same as effective_for_lineage(); used to keep lineage and non-lineage
        lookups in separate cache entries, since they can return different results."""
        return self.effective_for_lineage()

    async def resolve_element_guid(self, name_or_guid: str, tech_type: Optional[str] = None) -> Optional[str]:
        """
        Resolves a name or GUID to a GUID using various strategies.
        Returns None if not found, or f"(Planned: {name})" if it's a forward reference.
        """
        if not name_or_guid or not str(name_or_guid).strip():
            return None
        
        name_or_guid = str(name_or_guid).strip()
        
        # Extract GUID from (guid:...) if present
        guid_match = re.search(r'\(guid:([^)]+)\)', name_or_guid)
        if guid_match:
            return guid_match.group(1).strip()
        
        # Ensure Egeria Type definitions contain no spaces, and remap
        # pseudo-types (classifications disguised as types in commands) to
        # their actual Egeria base entity types for API lookups.
        if tech_type:
            tech_type = tech_type.replace(" ", "")
            remap = {
                "DataSharingAgreement": "Agreement"
            }
            if tech_type in remap:
                logger.debug(f"resolve_element_guid: Remapping pseudo-type '{tech_type}' to '{remap[tech_type]}'")
                tech_type = remap[tech_type]
            
        # 1. Is it a GUID? Only a UUID-shaped value counts here: GUIDs are opaque, and a qualified
        # name with no spaces would look like one, so anything else goes through name resolution.
        if is_guid_reference(name_or_guid):
            return name_or_guid
            
        # 2. Check local cache (real elements first!)
        key = find_key_with_value(name_or_guid)
        if key:
            cache_info = get_element_dictionary().get(key)
            if cache_info and "guid" in cache_info:
                return cache_info["guid"]

        # 3. Check current batch (planned_elements)
        planned = self.context.get("planned_elements", set())
        if name_or_guid in planned:
            return f"(Planned: {name_or_guid})"
        
        # 4. Check Egeria (Existence Check)
        #
        # ISSUE-107: each of the two passes below (WITH type constraint / WITHOUT)
        # is a genuinely different server query, keyed here by (name_or_guid,
        # effective_type). Both are cached in this batch's shared context so
        # that repeated commands naming the same (possibly ambiguous) name --
        # e.g. 25 Creates all sharing a Display Name -- pay the server-side
        # lookup cost (dramatically higher when ambiguous: ~1s/candidate) once
        # per distinct (name, type) pair for the whole batch, not once each.
        # An ambiguous result is cached and replayed too (as an error on
        # *this* instance's own parsed_output, since that side effect is
        # per-command even when the underlying answer is shared).
        try:
            query_cache = self.context.setdefault("_resolve_guid_query_cache", {})

            def _report_ambiguous(pass_label: str) -> None:
                msg = f"Multiple elements found for name '{name_or_guid}' ({pass_label}). Please use a unique Qualified Name."
                logger.error(msg)
                if "errors" not in self.parsed_output:
                    self.parsed_output["errors"] = []
                self.parsed_output["errors"].append(msg)

            def _is_not_found_result(value: Any) -> bool:
                return not value or (isinstance(value, str) and (value.startswith("No ") or " found" in value))

            def _cache_if_not_found(key: tuple, value: Any) -> None:
                # Only "not found" is cached, never a genuine single match: a
                # real found guid could go stale within this batch if a later
                # sibling command creates an element sharing this exact name
                # (step 4a searches by raw Display Name, which the QN-keyed
                # element dictionary in step 2 above can't already cover).
                # "Not found" and "ambiguous" are also the two expensive cases
                # this cache exists to avoid re-paying -- a single match is
                # already the cheap path server-side.
                if _is_not_found_result(value):
                    query_cache[key] = value

            # Use SDK's strict name-to-GUID resolution
            # This checks QN, Display Name, Resource Name, and Identifier via repository-services.
            res = None
            unsupported_type_warnings = self.context.setdefault("_unsupported_lookup_types_warned", set())

            # Pass 1: Try WITH type constraint (fastest, avoids ambiguity)
            for_lineage = self.lookup_for_lineage()
            # Lineage lookups see a different element set, so they get their own cache keys.
            # (The forLineage flag itself is applied to the lookup's request body by
            # lineage_visible(), set around execute().)
            lineage_key = ("forLineage",) if for_lineage else ()
            pass1_key = (name_or_guid, tech_type or None, *lineage_key)
            cached1 = query_cache.get(pass1_key, _NOT_CACHED)
            if cached1 is _AMBIGUOUS:
                logger.debug(f"resolve_element_guid: cache hit (ambiguous, Pass 1) for {pass1_key!r}")
                _report_ambiguous("Pass 1, cached")
                return None
            elif cached1 is _AMBIGUOUS_SILENT:
                logger.debug(f"resolve_element_guid: cache hit (ambiguous 404-002, Pass 1) for {pass1_key!r}")
                self.__dict__.setdefault("_lookups_ambiguous", set()).add(name_or_guid)
                return None
            elif cached1 is not _NOT_CACHED:
                logger.debug(f"resolve_element_guid: cache hit for {pass1_key!r} -> {cached1!r}")
                res = cached1
            else:
                try:
                    res = await self.client.__async_get_guid__(qualified_name=name_or_guid, display_name=name_or_guid, property_name="displayName", tech_type=tech_type or None, strict_errors=True)
                    _cache_if_not_found(pass1_key, res)
                except PyegeriaException as e:
                    if _is_not_found_error(e):
                        res = None   # Egeria's not-found: absent
                    # Catch multiple matches error
                    elif "Multiple elements found" in str(e):
                        query_cache[pass1_key] = _AMBIGUOUS
                        _report_ambiguous("Pass 1")
                        return None
                    if _is_egeria_multiple_entities_error(e):
                        query_cache[pass1_key] = _AMBIGUOUS_SILENT
                        logger.debug(f"resolve_element_guid: '{name_or_guid}' is ambiguous (Pass 1): {e}")
                        self.__dict__.setdefault("_lookups_ambiguous", set()).add(name_or_guid)
                        return None
                    if tech_type and self._is_unsupported_type_lookup_error(e):
                        error_id = self._extract_egeria_error_id(e) or "unknown-error-id"
                        if tech_type not in unsupported_type_warnings:
                            unsupported_type_warnings.add(tech_type)
                            self._add_warning(
                                f"Type constraint '{tech_type}' from command find_constraints is not recognized by this Egeria server ({error_id}); retrying lookup without type filter."
                            )
                        logger.warning(
                            f"Unsupported metadata type constraint '{tech_type}' while resolving '{name_or_guid}' ({error_id}). Falling back to untyped lookup."
                        )
                        # Not cached -- a server-capability failure, not a real answer.
                    else:
                        logger.debug(f"SDK strict lookup (Pass 1) failed for '{name_or_guid}': {e}")
                        if self.context.get("directive") == "validate":
                            print_basic_exception(e)
                        # Not cached -- unexpected error, not a real answer. Pager step 5: nor "absent" --
                        # recorded as unknown, so a Create-or-Update never creates on it.
                        self._note_lookup_unknown(name_or_guid, e)

            # Pass 2: If no result (or if type was invalid), try WITHOUT type constraint
            is_not_found = not res or (isinstance(res, str) and (res.startswith("No ") or " found" in res))
            if is_not_found and tech_type:
                pass2_key = (name_or_guid, None, *lineage_key)
                cached2 = query_cache.get(pass2_key, _NOT_CACHED)
                if cached2 is _AMBIGUOUS:
                    logger.debug(f"resolve_element_guid: cache hit (ambiguous, Pass 2) for {pass2_key!r}")
                    _report_ambiguous("Pass 2, cached")
                    return None
                elif cached2 is _AMBIGUOUS_SILENT:
                    logger.debug(f"resolve_element_guid: cache hit (ambiguous 404-002, Pass 2) for {pass2_key!r}")
                    self.__dict__.setdefault("_lookups_ambiguous", set()).add(name_or_guid)
                    return None
                elif cached2 is not _NOT_CACHED:
                    logger.debug(f"resolve_element_guid: cache hit for {pass2_key!r} -> {cached2!r}")
                    res = cached2
                else:
                    try:
                        res = await self.client.__async_get_guid__(qualified_name=name_or_guid, display_name=name_or_guid, property_name="displayName", strict_errors=True)
                        _cache_if_not_found(pass2_key, res)
                    except PyegeriaException as e:
                        if _is_not_found_error(e):
                            res = None   # Egeria's not-found: absent
                        elif "Multiple elements found" in str(e):
                            query_cache[pass2_key] = _AMBIGUOUS
                            _report_ambiguous("Pass 2")
                            return None
                        if _is_egeria_multiple_entities_error(e):
                            query_cache[pass2_key] = _AMBIGUOUS_SILENT
                            logger.debug(f"resolve_element_guid: '{name_or_guid}' is ambiguous (Pass 2): {e}")
                            self.__dict__.setdefault("_lookups_ambiguous", set()).add(name_or_guid)
                            return None
                        else:
                            logger.debug(f"SDK strict lookup (Pass 2) failed for '{name_or_guid}': {e}")
                            if self.context.get("directive") == "validate":
                                print_basic_exception(e)
                            self._note_lookup_unknown(name_or_guid, e)   # pager step 5: unknown, never absent

            # Ensure it's not a "not found" indicator string
            if res and isinstance(res, str) and not res.startswith("No ") and " found" not in res and not res.startswith("(Planned:"):
                logger.debug(f"resolve_element_guid: SDK strict lookup for '{name_or_guid}' returned: {res}")
                return res

        except Exception as e:
            logger.debug(f"resolve_element_guid: Unexpected error resolving '{name_or_guid}': {e}")
            self._note_lookup_unknown(name_or_guid, e)   # pager step 5: unknown, never absent

        return None

    def _lookup_was_unknown(self, name: str) -> bool:
        """Whether a lookup of `name` failed with an error other than Egeria's not-found (pager step 6: then a
        reference is "couldn't tell", never "not found")."""
        prefix = f"couldn't tell whether '{name}' exists"
        return any(w.startswith(prefix) for w in self.__dict__.get("_lookups_unknown") or [])

    def _lookup_was_ambiguous(self, name: str) -> bool:
        """Whether Egeria answered that `name` matches several entities (OMAG-REPOSITORY-HANDLER-404-002), which
        resolve_element_guid reports only as None."""
        return name in self.__dict__.get("_lookups_ambiguous", ())

    def _note_lookup_unknown(self, name: str, exc: BaseException) -> None:
        """Pager step 5 (the exists-lookups ruling, 6): a lookup that failed with an error that isn't Egeria's
        not-found can't tell whether `name` exists. It's recorded, and execute() blocks a write whose target
        wasn't found while any lookup is unknown, so a transport, auth or timeout error never becomes a create."""
        if _is_not_found_error(exc):
            return   # Egeria's not-found is an answer: absent
        if getattr(self, "client", None) is None:
            return   # no Egeria connection (a local-only store): there is no Egeria lookup to be unknown
        words = f"couldn't tell whether '{name}' exists in Egeria ({type(exc).__name__})"
        unknown = self.__dict__.setdefault("_lookups_unknown", [])
        if words not in unknown:
            unknown.append(words)
            logger.warning(f"resolve_element_guid: {words}")

    async def _extract_memberships_async(self, async_get_fn, guid: str) -> dict:
        """
        Async helper that fetches an element by GUID and extracts its
        collection memberships (DictList / SpecList).

        Works by awaiting the provided async getter function, then extracting
        the 'memberOfCollections' list from the response and classifying each
        entry by collectionType.

        Parameters
        ----------
        async_get_fn : coroutine function
            An async callable that accepts (guid, output_format="JSON") and
            returns the element dict.
        guid : str
            The GUID of the element to fetch.

        Returns
        -------
        dict  {"DictList": [...], "SpecList": [...], "CollectionDetails": [...]}
        """
        result = {"DictList": [], "SpecList": [], "CollectionDetails": []}
        try:
            info = await async_get_fn(guid, output_format="JSON")
            if not info or not isinstance(info, dict):
                return result
            for member_rel in info.get("memberOfCollections", []):
                related = member_rel.get("relatedElement", {})
                props = related.get("properties", {})
                coll_guid = related.get("elementHeader", {}).get("guid")
                collection_type = props.get("collectionType")
                if coll_guid:
                    if collection_type == "Data Dictionary":
                        result["DictList"].append(coll_guid)
                    elif collection_type == "Data Specification":
                        result["SpecList"].append(coll_guid)
                    result["CollectionDetails"].append({
                        "guid": coll_guid,
                        "description": props.get("description"),
                        "collectionType": collection_type,
                        "qualifiedName": props.get("qualifiedName"),
                    })
        except Exception as e:
            logger.warning(f"_extract_memberships_async: failed to get memberships for {guid}: {e}")
        return result

    async def fetch_as_is(self) -> Optional[Dict[str, Any]]:
        """
        Standardized lookup for the target element.
        Checks the cache first.
        """
        if not self.supports_target_element_lookup():
            return None

        # ISSUE-59: an explicit '### GUID' attribute on the command should target
        # that specific element directly, regardless of what qualified_name/display
        # name happen to resolve to -- this is the whole point of supplying one (e.g.
        # "rename" a qualified name via Create <X>, which otherwise has no other way
        # to say "this is the same element, just update it"). Try it first, before
        # any name/QN-based lookup, so it isn't silently ignored.
        explicit_guid = self.parsed_output.get("attributes", {}).get("GUID", {}).get("value")
        if explicit_guid and isinstance(explicit_guid, str) and explicit_guid.strip():
            try:
                element = await self.fetch_element(explicit_guid.strip())
                if element:
                    logger.debug(f"fetch_as_is: Element found via explicit GUID '{explicit_guid}'")
                    return element
                else:
                    msg = f"Warning: explicit GUID '{explicit_guid}' was supplied but no element was found for it."
                    logger.warning(msg)
                    self._add_warning(msg)
            except Exception as e:
                msg = f"Warning: explicit GUID '{explicit_guid}' was supplied but could not be fetched: {e}"
                logger.warning(msg)
                self._add_warning(msg)

        qn = self.parsed_output.get("qualified_name")

        # If QN is missing but Display Name is present, try deriving it
        if not qn:
            qn = self.derive_qualified_name()
            if qn:
                logger.debug(f"fetch_as_is: Derived QN '{qn}' for identification")
                self.parsed_output["qualified_name"] = qn

        if qn:
            # 1. Check Cache
            cache_info = get_element_dictionary().get(qn)
            if cache_info and "guid" in cache_info:
                try:
                    element = await self.fetch_element(cache_info["guid"])
                    if element:
                        return element
                except Exception:
                    pass
            
            guid = await self.resolve_element_guid(qn, tech_type=self.egeria_type_name)
            logger.debug(f"fetch_as_is: resolve_element_guid returned: {guid}")
            if guid and isinstance(guid, str) and not guid.startswith("(Planned:") and not guid.startswith("No "):
                try:
                    element = await self.fetch_element(guid)
                    if element:
                        logger.debug(f"fetch_as_is: Element found in Egeria for GUID '{guid}'")
                        # Update cache since we found it
                        attributes = self.parsed_output.get("attributes", {})
                        display_name = attributes.get('Display Name', {}).get('value', qn)
                        update_element_dictionary(qn, {"guid": guid, "display_name": display_name})
                        return element
                    else:
                        logger.debug(f"fetch_as_is: fetch_element returned None for GUID '{guid}'")
                except Exception as e:
                    logger.debug(f"fetch_as_is: fetch_element failed for GUID '{guid}': {e}")
        return None

    @abstractmethod
    async def apply_changes(self) -> str:
        """Apply side-effects to Egeria. Returns the updated markdown."""
        pass

    async def analyze_relationships(self) -> List[Dict[str, Any]]:
        """
        Analyze what relationships would be created/deleted.
        Subclasses should override this to return a list of dictionaries with info.
        E.g. [{'type': 'Collection Membership', 'added': [...], 'removed': [...]}]
        """
        return []

    async def display_only(self) -> str:
        """
        Display-only logic. Skips validation and Egeria lookups.
        Generates a clean markdown summary of the parsed attributes.
        """
        logger.info(f"DISPLAY ONLY: {self.command.verb} {self.command.object_type}")
        if not self.parsed_output:
            logger.error("display_only: self.parsed_output is None!")
            return "### Error: No parsed data available for display."
        
        attributes = self.parsed_output.get("attributes", {})
        report = [f"### Command: {self.command.verb} {self.command.object_type}"]
        if self.is_report_view_command():
            report_spec = attributes.get("Report Spec", {}).get("value", "")
            output_format = attributes.get("Output Format", {}).get("value", "JSON")
            report.extend([
                f"**Report Spec**: `{report_spec}`",
                f"**Output Format**: `{output_format}`",
                ""
            ])
        else:
            qualified_name = self.parsed_output.get("qualified_name")
            report.extend([f"**Qualified Name**: `{qualified_name}`", ""])

        report.extend([
            "#### Parsed Attributes",
            "| Attribute | Value |",
            "| :--- | :--- |"
        ])

        for name, details in attributes.items():
            raw = details.get("raw_value", details.get("value", ""))
            val = format_for_markdown_table(raw)
            
            report.append(f"| {name} | {val} |")
            
        expanded = []
        for name, details in attributes.items():
            raw = details.get("value", "")
            display_raw = details.get("raw_value", raw)
            if isinstance(display_raw, str) and ("\n" in display_raw or any(display_raw.strip().startswith(p) for p in ("- ", "* ", "1.", "#", ">", "```"))):
                expanded.append(f"##### {name}\n\n{display_raw}\n")
            elif isinstance(raw, dict) and details.get("style") in ("Dictionary", "KeyValue"):
                table_lines = [
                    f"##### {name}\n",
                    "| Parameter Name | Parameter Value |",
                    "| :--- | :--- |"
                ]
                for k, v in raw.items():
                    table_lines.append(f"| {k} | {v} |")
                expanded.append("\n".join(table_lines) + "\n")

        if expanded:
            report.append("\n#### Rendered Attribute Details\n")
            report.extend(expanded)

        report.append("\n---")
        return "\n".join(report)

    async def validate_only(self) -> str:
        """
        Standardized 'dry-run' logic. 
        Generates a rich markdown diagnostic summary of what *would* happen.
        """
        logger.info(f"DRY RUN: Validating {self.command.verb} {self.command.object_type}")
        if not self.parsed_output:
            logger.error("validate_only: self.parsed_output is None!")
            return "### Error: No parsed data available for validation."
        
        attributes = self.parsed_output.get("attributes", {})
        exists = self.parsed_output.get("exists", False)
        errors = self.parsed_output.get("errors", [])
        warnings = self.parsed_output.get("warnings", [])
        
        target_verb = self.command.verb
        guid_info = ""
        if exists:
            guid = ""
            if self.as_is_element:
                guid = self.as_is_element.get('elementHeader', {}).get('guid')
            if not guid:
                guid = self.parsed_output.get("guid") or ""
            guid_info = f" (GUID: {guid})" if guid else ""
        
        report = [
            f"### Command Analysis: {self.command.verb} {self.command.object_type}",
            f"**Action**: {target_verb}{guid_info}"
        ]
        if self.is_report_view_command():
            report_spec = attributes.get("Report Spec", {}).get("value", "")
            output_format = attributes.get("Output Format", {}).get("value", "JSON")
            report.extend([
                f"**Report Spec**: `{report_spec}`",
                f"**Output Format**: `{output_format}`",
                ""
            ])
        else:
            qualified_name = self.parsed_output.get("qualified_name")
            report.extend([f"**Qualified Name**: `{qualified_name}`", ""])

        report.extend([
            "#### Parsed Attributes",
            "| Attribute | Value | Status |",
            "| :--- | :--- | :--- |"
        ])

        for name, details in attributes.items():
            raw = details.get("raw_value", details.get("value", ""))
            val = format_for_markdown_table(raw)
            
            # Visual feedback for validation
            if details.get("is_default"):
                status = "ℹ️ Default"
            elif details.get("exists") is False:
                status = "❌ Not Found"
            elif details.get("is_planned"):
                status = "🕒 Planned"
            elif details.get("not_applied"):
                status = "⚠️ Not applied"
            elif details.get("valid") and details.get("status") == "WARNING":
                # Parsed, but with a warning -- e.g. a value outside valid_values that was
                # dropped. "✅ Valid" next to "was ignored" in Warnings read as a contradiction.
                status = "⚠️ Warning"
            else:
                status = "✅ Valid" if details.get("valid") else "❌ Invalid"
                
            report.append(f"| {name} | {val} | {status} |")
            
        expanded = []
        for name, details in attributes.items():
            raw = details.get("value", "")
            display_raw = details.get("raw_value", raw)
            if isinstance(display_raw, str) and ("\n" in display_raw or any(display_raw.strip().startswith(p) for p in ("- ", "* ", "1.", "#", ">", "```"))):
                expanded.append(f"##### {name}\n\n{display_raw}\n")
            elif isinstance(raw, dict) and details.get("style") in ("Dictionary", "KeyValue"):
                table_lines = [
                    f"##### {name}\n",
                    "| Parameter Name | Parameter Value |",
                    "| :--- | :--- |"
                ]
                for k, v in raw.items():
                    table_lines.append(f"| {k} | {v} |")
                expanded.append("\n".join(table_lines) + "\n")

        if expanded:
            report.append("\n#### Rendered Attribute Details\n")
            report.extend(expanded)
            
        # Add Relationship Analysis
        rel_analysis = await self.analyze_relationships()
        if rel_analysis:
            report.append("\n#### 🔗 Relationship Changes")
            for rel in rel_analysis:
                rel_type = rel.get('type', 'Relationship')
                added = rel.get('added', [])
                removed = rel.get('removed', [])
                unchanged = rel.get('unchanged', [])
                
                if not added and not removed:
                    report.append(f"- **{rel_type}**: No changes.")
                else:
                    report.append(f"- **{rel_type}**:")
                    if added:
                        report.append(f"  - 🟢 **Adding**: {', '.join(added)}")
                    if removed:
                        report.append(f"  - 🔴 **Removing**: {', '.join(removed)}")
                    if unchanged:
                        report.append(f"  - ⚪ **Unchanged**: {', '.join(unchanged)}")

            
        if errors:
            report.append("\n#### ❌ Errors")
            for err in errors:
                report.append(f"- {err}")
                
        if warnings:
            report.append("\n#### ⚠️ Warnings")
            for warn in warnings:
                report.append(f"- {warn}")
                
        report.append("\n---")
        return "\n".join(report)

    async def sync_members(self,
                           as_is_guids: Union[set, Callable[[], Awaitable[set]]],
                           to_be_guids: set,
                           add_coro,
                           remove_coro,
                           replace_all: bool = True) -> Dict[str, List[str]]:
        """
        Generic async relationship synchronization logic.
        Handles set comparison (As-Is vs To-Be) and executes provided coroutines.

        If replace_all is False, it only performs additions.

        `as_is_guids` may be a plain set (already fetched -- unchanged
        behavior) or a zero-arg async callable that fetches it lazily. The
        lazy form lets a caller skip an expensive "what does this element
        currently have" relationship query entirely in the one case where
        its result can never change the outcome: replace_all=False
        (add-only) with an empty to_be_guids -- there is nothing to add
        regardless of current state, so the fetch is skipped below before
        the callable is ever invoked. Separately, a caller whose element is
        known to be brand new (verb == "Create") should pass an empty set
        directly rather than a fetcher at all -- a just-created element
        cannot have any existing relationships, so there's nothing to fetch.
        """
        if not replace_all and not to_be_guids:
            return {"added": [], "removed": [], "errors": []}

        if callable(as_is_guids):
            as_is_guids = await as_is_guids()

        to_add = to_be_guids - as_is_guids
        to_remove = (as_is_guids - to_be_guids) if replace_all else set()
        
        results = {"added": [], "removed": [], "errors": []}
        
        if to_add:
            logger.debug(f"Sync: Adding {len(to_add)} members")
            for guid in to_add:
                try:
                    await add_coro(guid)
                    results["added"].append(guid)
                except Exception as e:
                    logger.error(f"Sync: Failed to add member {guid}: {e}")
                    results["errors"].append(f"Add {guid}: {e}")
                
        if to_remove:
            logger.debug(f"Sync: Removing {len(to_remove)} members")
            for guid in to_remove:
                try:
                    await remove_coro(guid)
                    results["removed"].append(guid)
                except Exception as e:
                    logger.error(f"Sync: Failed to remove member {guid}: {e}")
                    results["errors"].append(f"Remove {guid}: {e}")
                
        return results

    # Control flags rather than element properties: keep their defaults on an update.
    _KEEP_DEFAULTS_ON_UPDATE = {"Merge Update"}

    #: True for a processor that writes additionalProperties keys of its own beside the document's
    #: "Additional Properties" (ReportProcessor's report parameters), so an update always sends the map.
    WRITES_ADDITIONAL_PROPERTIES = False

    def _is_merge_update(self) -> bool:
        value = ((self.parsed_output.get("attributes") or {}).get("Merge Update") or {}).get("value", True)
        return not (value is False or (isinstance(value, str) and value.strip().lower() == "false"))

    async def _prepare_additional_properties(self) -> None:
        """Keep the stored additionalProperties keys the document doesn't write (md_processing/v2/additional_properties.py).

        Runs once, just before apply_changes(), for an update of an existing element (a Create that found
        its element, or an Update). When the update sends additionalProperties -- the document gives
        "Additional Properties", or the processor writes keys of its own -- the element's stored map is
        read and the document's keys are laid over it, and the merged map becomes the "Additional
        Properties" value every body builder reads. A replace update (Merge Update false) replaces, and
        a warning names the stored keys it removes. A merge update whose stored map can't be read is
        refused (AdditionalPropertiesUnreadable), never sent as a replacement.
        """
        if not self.supports_target_element_lookup():
            return
        is_update = bool(self.as_is_element) or (
            self.command.verb in ("Update", "Modify", "Upsert")
            and bool(self.parsed_output.get("exists") or self.parsed_output.get("guid")))
        if not is_update:
            return
        attributes = self.parsed_output.get("attributes")
        if attributes is None:
            return
        entry = attributes.get("Additional Properties")
        document = entry.get("value") if isinstance(entry, dict) else None
        if document in (None, "", {}):
            document = None
        elif not isinstance(document, dict):
            return  # not a parsed Dictionary: leave it to the processor
        if document is None and not self.WRITES_ADDITIONAL_PROPERTIES:
            return  # nothing sent: Egeria keeps the stored map

        stored = stored_additional_properties(self.as_is_element)
        if stored is None and self.as_is_element:
            guid = (self.as_is_element.get("elementHeader") or {}).get("guid")
            if guid:
                try:
                    stored = stored_additional_properties(await self.fetch_element(guid))
                except Exception as e:  # reported below as unreadable
                    logger.debug(f"_prepare_additional_properties: re-read of {guid} failed: {e}")

        if not self._is_merge_update():
            note = replace_note(stored, (document or {}).keys())
            if note:
                self._add_warning(note)
            return
        if stored is None:
            what = self.parsed_output.get("qualified_name") or self.parsed_output.get("guid") or "this element"
            raise AdditionalPropertiesUnreadable(unreadable_message(f"'{what}'"))

        merged = merge_additional_properties(stored, document)
        kept = sorted(set(stored) - set(document or {}))
        if isinstance(entry, dict):
            entry["document_value"] = document
            entry["value"] = merged
        else:
            attributes["Additional Properties"] = {"value": merged, "style": "Dictionary",
                                                   "document_value": None, "kept_from_element": True}
        if kept:
            logger.info(f"Merge update keeps stored additionalProperties keys: {', '.join(kept)}")

    def _drop_create_defaults(self) -> None:
        """Remove spec defaults the parser filled in for a Create that has become an Update.

        The parser applies defaults only for create-like verbs, so a Create rewritten to Update
        still carries them, and a merge update would send them over the stored values (e.g.
        isNullable: true over a stored false). Egeria 6.3 keeps an omitted number or flag
        (odpi/egeria#9389), so leaving them out is what preserves the current value.
        """
        attributes = self.parsed_output.get("attributes") or {}
        for name in [n for n, d in attributes.items()
                     if isinstance(d, dict) and d.get("is_default") and n not in self._KEEP_DEFAULTS_ON_UPDATE]:
            del attributes[name]

    def filter_update_properties(self, properties: Dict[str, Any], merge_update: bool) -> Dict[str, Any]:
        """
        Filters properties for an update operation.
        If merge_update is True, it removes all None values to avoid overwriting 
        existing properties with nulls in Egeria.
        """
        if not merge_update:
            return properties
            
        # If merge_update is True, we only keep non-None values.
        # We MUST preserve core identification fields like 'class' and 'typeName'
        # which are used by the SDK to identify the property structure.
        identification_keys = {"class", "typeName"}
        return {k: v for k, v in properties.items() if v is not None or k in identification_keys}
