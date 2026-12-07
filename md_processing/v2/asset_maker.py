"""
Asset Maker Processor for Dr.Egeria v2.

Wraps `pyegeria/omvs/automated_curation.py`'s catalog-template-based element
creation surface: the generic `_async_create_elem_from_template` (the
`Create Element` command -- Advanced-only, low-level) plus its twelve
type-specific convenience wrappers (`Create Secrets Store Element`,
`Create Kafka Server Element`, ... -- Basic). Every one of these instantiates
an Open Metadata catalog template rather than posting a Referenceable
properties body, so there's no update counterpart to the type-specific ones
(matching the underlying OMVS surface: create-from-template only) and no
`fetch_as_is`/upsert transition applies -- each command is a pure Create.

The thirteen generic template commands (`Create Data Store Element`, `Create Data File Element`, ...) are driven
by one table, GENERIC_TEMPLATES. Each sends every placeholder its template declares, with null for a blank one,
after checking that the template is registered for its technology type on the server (needs Egeria 6.4+).

Each of them has an Update command (`Update Data Store Element`, ...) that updates an existing element from the
same template (odpi/egeria #9498, Egeria 6.4+). It finds the element by GUID, then Qualified Name, then name, and
never creates one. It sends only the placeholders given a value: a placeholder left out leaves its property as it
is (null would remove the property), and the element keeps its qualified name.

A generic Create can be run again: it first looks for the element the same way (GUID, Qualified Name, name, of the
template's type). If it finds one, it updates it from the template, as Update does, instead of creating a second
element: a blank placeholder keeps the element's value (it is not sent as null). Other families upsert the same way.
The twelve type-specific creates still create every time.

A generic Create also sends the advanced options its template offers: Parent ID, Parent Relationship Type Name,
Parent Relationship Properties and Parent at End1; Anchor ID, Is Own Anchor and Anchor Scope; Effective From and To;
External Source GUID and Name. Any other attribute given a value that the request cannot carry is reported as not
applied, never dropped without a word. An update from a template cannot change the anchor or effectivity, so those
are reported on an Update or a re-run; the parent relationship is added after an Update by the shared parent sync.
"""
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from loguru import logger

from md_processing.md_processing_utils.common_md_utils import report_unsent_bundle
from md_processing.md_processing_utils.typed_properties import record_not_applied
from md_processing.v2.processors import AsyncBaseCommandProcessor
from md_processing.md_processing_utils.common_md_utils import update_element_dictionary
from md_processing.md_processing_utils.typed_properties import (classification_map, entity_properties,
                                                                  parent_relationship_properties)


@dataclass(frozen=True)
class GenericTemplate:
    """One row of the generic asset template table: a technology type, its catalog template and the group whose
    placeholders the template declares."""
    technology_type: str
    template_guid: str
    om_type: str
    group: str
    extra_placeholders: Tuple[Tuple[str, str], ...] = ()

    @property
    def command(self) -> str:
        return f"Create {self.technology_type} Element"

    @property
    def update_command(self) -> str:
        return f"Update {self.technology_type} Element"

    @property
    def name_attribute(self) -> str:
        """The Dr.Egeria attribute that names the element: Server Name or Display Name."""
        return "Server Name" if self.group == "server" else "Display Name"

    @property
    def placeholders(self) -> Tuple[Tuple[str, str], ...]:
        """(placeholder name, Dr.Egeria attribute) pairs, in Egeria's declared order."""
        return GROUP_PLACEHOLDERS[self.group] + self.extra_placeholders

    @property
    def required(self) -> Tuple[str, ...]:
        """Placeholders that must not be blank: a blank one is an error before any request."""
        return GROUP_REQUIRED[self.group] + tuple(p for p, _ in self.extra_placeholders)


# Placeholder lists, by the names Egeria declares (Egeria c079d9f8):
#   server:    GenericAssetTemplateType.getServerPlaceholderPropertyTypes (GenericAssetTemplateType.java:166-181)
#   data set:  PlaceholderProperty.getDataSetPlaceholderPropertyTypes (PlaceholderProperty.java:569-580)
#   basic:     GenericAssetTemplateType.getAssetPlaceholderPropertyTypes (GenericAssetTemplateType.java:189-200)
#   connected: getAssetPlaceholderPropertyTypes plus three (GenericAssetTemplateType.java:210-219)
#   resource:  PlaceholderProperty.getResourcePlaceholderPropertyTypes (PlaceholderProperty.java:590-601), plus
#              filePathName or directoryPathName per row (:609-616, :624-631)
GROUP_PLACEHOLDERS: Dict[str, Tuple[Tuple[str, str], ...]] = {
    "server": (("serverName", "Server Name"), ("resourceName", "Resource Name"), ("description", "Description"),
               ("versionIdentifier", "Version Identifier"), ("networkAddress", "Network Address"),
               ("capabilityName", "Capability Name"), ("connectionUserId", "Connection User Id"),
               ("secretsStorePathName", "Secrets Store Path Name"),
               ("secretsCollectionName", "Secrets Collection Name")),
    "data set": (("displayName", "Display Name"), ("description", "Description"),
                 ("versionIdentifier", "Version Identifier"), ("formula", "Formula"), ("formulaType", "Formula Type")),
    "basic": (("displayName", "Display Name"), ("resourceName", "Resource Name"), ("namespacePath", "Namespace Path"),
              ("description", "Description"), ("versionIdentifier", "Version Identifier")),
    "connected": (("displayName", "Display Name"), ("resourceName", "Resource Name"),
                  ("namespacePath", "Namespace Path"), ("description", "Description"),
                  ("versionIdentifier", "Version Identifier"), ("networkAddress", "Network Address"),
                  ("secretsStorePathName", "Secrets Store Path Name"),
                  ("secretsCollectionName", "Secrets Collection Name")),
    "resource": (("displayName", "Display Name"), ("description", "Description"),
                 ("versionIdentifier", "Version Identifier"), ("resourceName", "Resource Name"),
                 ("namespacePath", "Namespace Path")),
}

# The name placeholder must have a value. The resource templates also embed namespacePath and resourceName in the
# qualified name ("<technology type>::~{namespacePath}~::~{resourceName}~"), so a blank one never reaches it.
# networkAddress reuses a shared attribute definition that is input_required, so it is required here too;
# filePathName and directoryPathName are required on create, though their definitions are not (an Update may leave
# them blank).
GROUP_REQUIRED: Dict[str, Tuple[str, ...]] = {
    "server": ("serverName", "networkAddress"),
    "data set": ("displayName",),
    "basic": ("displayName",),
    "connected": ("displayName", "networkAddress"),
    "resource": ("displayName", "resourceName", "namespacePath"),
}

# The template GUIDs are Egeria's fixed ones: GenericAssetTemplateType.java:30-113 (Egeria c079d9f8) for the first
# eleven, FileStoreTemplateType.java:172-191 for Data File and Data Folder.
GENERIC_TEMPLATES: Tuple[GenericTemplate, ...] = (
    GenericTemplate("Software Server", "98425c04-6a62-4c3f-b961-d112764cd601", "SoftwareServer", "server"),
    GenericTemplate("Software Platform", "3c41b2d8-4058-4b14-9946-4202aa86f2b8", "SoftwareServerPlatform", "server"),
    GenericTemplate("Data Set", "2a109383-5af5-4be7-934b-cacaad03b3fb", "DataSet", "data set"),
    GenericTemplate("Data Store", "485b0be5-60f6-4a2e-9eca-5c5f4bbc152d", "DataStore", "connected"),
    GenericTemplate("Relational Database", "9718b033-ffb8-4f66-b026-bfbaae07f502", "RelationalDatabase",
                    "connected"),
    GenericTemplate("Data Feed", "1cfbef30-2b1d-4529-af92-583f7e2ccec6", "DataFeed", "connected"),
    GenericTemplate("Data Value", "eabea9a0-d4e8-4864-bac8-21e765592c49", "DataValue", "basic"),
    GenericTemplate("Software Component", "4a18f6b5-7d74-44de-be88-a464e0fb28d5", "DeployedSoftwareComponent",
                    "connected"),
    GenericTemplate("Deployed API", "5f525028-85ab-4393-ab02-bcfd65c90756", "DeployedAPI", "connected"),
    GenericTemplate("Analytic Model", "004875c3-71e3-4d13-a2c0-735c9baa7bff", "DeployedAnalyticsModel", "connected"),
    GenericTemplate("Analytic Model Run", "fda6083f-2ff3-48cb-b726-65d34d83bb0b", "AnalyticsModelRun", "basic"),
    GenericTemplate("Data File", "ff2a4de1-d8e0-40ab-a5e2-212f06c6a6dd", "DataFile", "resource",
                    (("filePathName", "File Path Name"),)),
    GenericTemplate("Data Folder", "589934b4-3902-4ed0-9ae1-f40880eb0096", "DataFolder", "resource",
                    (("directoryPathName", "Directory Path Name"),)),
)

# Keyed by the command's object type as the dispatcher passes it ("Data Store Element").
GENERIC_TEMPLATES_BY_OBJECT_TYPE: Dict[str, GenericTemplate] = {
    f"{t.technology_type} Element": t for t in GENERIC_TEMPLATES}


# The non-generic creates whose path is required. Their shared attribute definitions are not input_required, so that
# Update Data File / Data Folder Element can leave the path blank (keep it); the generic Data File and Data Folder
# creates require theirs through GROUP_REQUIRED and their extra placeholders.
CREATE_REQUIRED_PATHS: Dict[str, Tuple[str, ...]] = {
    "CSV Data File Element": ("File Path Name",),
    "Secrets Store Element": ("File Path Name",),
    "Folder Element": ("Directory Path Name",),
}


def _blank(value) -> bool:
    return value is None or (isinstance(value, (str, list)) and not (value.strip() if isinstance(value, str)
                                                                    else value))


def blank_required_attributes(template: GenericTemplate, attributes: dict) -> List[str]:
    """The Dr.Egeria attributes the template requires that are missing or blank, in placeholder order."""
    return [attribute for placeholder, attribute in template.placeholders
            if placeholder in template.required and _blank(attributes.get(attribute, {}).get("value"))]


def update_placeholder_values(template: GenericTemplate, attributes: dict) -> Dict[str, Any]:
    """The placeholders an Update sends: only those whose attribute was written with a value. A blank one is left
    out, not sent as null: Egeria then leaves the property it fills as it is, where null would remove it. A spec
    default (the upsert attributes give Version Identifier "1.0") counts as blank, so a re-run never overwrites."""
    values: Dict[str, Any] = {}
    for placeholder, attribute in template.placeholders:
        if _given(attributes, attribute):
            values[placeholder] = attributes[attribute]["value"]
    return values


def rerunnable_update_markdown(template: GenericTemplate, markdown: str) -> str:
    """Make a generic template command's result block re-runnable as its Update command.

    The result is rendered by the command's report spec, whose target type is the Open Metadata type, so the block
    is headed "## Update SoftwareServer" and starts with a "### SoftwareServer Name" line, neither of which
    dispatches. This heads it "## Update Software Server Element", drops that line, and, for a server, fills the
    blank Server Name from it (the element's display name: the template stores serverName there). Markdown that is
    not a rendered block (a failed read-back returns the command as written) is returned unchanged.
    """
    heading = re.compile(r"^## Update .*$", re.M)
    if not heading.search(markdown):
        return markdown
    markdown = heading.sub(f"## {template.update_command}", markdown, count=1)
    name_line = re.compile(rf"^### {re.escape(template.om_type)} Name[ \t]*\n\s*\n(?P<name>[^\n]*)\n\n?", re.M)
    found = name_line.search(markdown)
    name = found.group("name").strip() if found else ""
    if found:
        markdown = markdown[:found.start()] + markdown[found.end():]
    if template.name_attribute == "Server Name" and name:
        markdown = re.sub(r"^### Server Name[ \t]*\n(?:[ \t]*\n)+(?=###|\Z)", f"### Server Name\n{name}\n\n",
                          markdown, count=1, flags=re.M)
    return markdown


def _v(attributes: dict, name: str, default=None):
    return attributes.get(name, {}).get("value", default)


def _guid(attributes: dict, name: str):
    return attributes.get(name, {}).get("guid")


def _given(attributes: dict, name: str) -> bool:
    """The attribute was written with a value, not filled in from its spec default."""
    entry = attributes.get(name) or {}
    return not _blank(entry.get("value")) and not entry.get("is_default")


def _bool_or_none(attributes: dict, name: str) -> Optional[bool]:
    """A written Boolean attribute as a bool; None when it was not written (Egeria's default applies)."""
    if not _given(attributes, name):
        return None
    value = _v(attributes, name)
    if isinstance(value, str):
        return value.strip().lower() not in ("false", "no", "0")
    return bool(value)


def anchor_scope_guids(attributes: dict) -> Optional[List[str]]:
    """The anchor scope GUIDs written on a command: Anchor Scope Name (the templates' attribute), Anchor Scope ID or
    Anchor Scope IDs. None when none is given."""
    guids = [g for g in (_guid(attributes, "Anchor Scope Name"), _guid(attributes, "Anchor Scope ID")) if g]
    guids += list((attributes.get("Anchor Scope IDs") or {}).get("guid_list") or [])
    return guids or None


# Written on a generic template Create, these go in the TemplateRequestBody; an update from a template has no field
# for the ones in ANCHOR_AND_EFFECTIVITY.
TEMPLATE_OPTION_ATTRIBUTES = ("Parent ID", "Parent Relationship Type Name", "Parent Relationship Properties",
                              "Parent at End1", "Anchor ID", "Is Own Anchor", "Anchor Scope Name", "Anchor Scope ID",
                              "Anchor Scope IDs", "Effective From", "Effective To", "External Source GUID",
                              "External Source Name")
ANCHOR_AND_EFFECTIVITY = ("Anchor ID", "Is Own Anchor", "Anchor Scope Name", "Anchor Scope ID", "Anchor Scope IDs",
                          "Effective From", "Effective To", "External Source GUID", "External Source Name")


class AssetMakerProcessor(AsyncBaseCommandProcessor):
    """Processor for every 'Create <Type> Element' / 'Create Element' command
    in the Asset Maker family. Dispatches on OM_TYPE (specific commands) or
    the bare command key (the generic 'Create Element') to the matching
    automated_curation.py method."""

    def supports_target_element_lookup(self) -> bool:
        # Pure create-from-template, no update path -- see module docstring.
        return False

    async def fetch_as_is(self) -> Optional[Dict[str, Any]]:
        return None

    async def validate_only(self) -> str:
        """A generic Create that would update an element it finds says so before --process."""
        template = GENERIC_TEMPLATES_BY_OBJECT_TYPE.get(self.command.object_type)
        if template is not None and self.command.verb != "Update":
            attributes = self.parsed_output.get("attributes", {})
            try:
                guid = await self._existing_generic_element(template, attributes)
            except ValueError as err:
                self._add_warning(str(err))
            else:
                if guid:
                    self._add_warning(self._rerun_words(template, guid))
        return await super().validate_only()

    @staticmethod
    def _rerun_words(template: "GenericTemplate", guid: str) -> str:
        return (f"{template.command}: a {template.om_type} element is already in Egeria (GUID {guid}); it is updated "
                f"from its template, not created again. A blank placeholder keeps the element's value.")

    async def render_result_markdown(self, guid: str) -> str:
        """For a generic template command, a result block that re-runs as its Update command."""
        markdown = await super().render_result_markdown(guid)
        template = GENERIC_TEMPLATES_BY_OBJECT_TYPE.get(self.command.object_type)
        if template is None or not isinstance(markdown, str):
            return markdown
        return rerunnable_update_markdown(template, markdown)

    def check_parsed_attributes(self, attributes: Dict[str, Any]) -> List[str]:
        """A create fails validation, before any request, when a required attribute is blank."""
        if self.command.verb != "Update" and self.command.object_type in CREATE_REQUIRED_PATHS:
            # File Path Name and Directory Path Name are updatable, so their shared definitions no longer mark
            # them required; a create still needs them.
            return [f"Create {self.command.object_type}: '{attribute}' must not be blank."
                    for attribute in CREATE_REQUIRED_PATHS[self.command.object_type]
                    if _blank(attributes.get(attribute, {}).get("value"))]
        template = GENERIC_TEMPLATES_BY_OBJECT_TYPE.get(self.command.object_type)
        if template is None or self.command.verb == "Update":
            # An Update sends only the placeholders given a value, so none is required beyond the attributes the
            # spec marks required; the element is found by GUID, Qualified Name or name.
            return []
        return [f"{template.command}: '{attribute}' must not be blank."
                for attribute in blank_required_attributes(template, attributes)]

    async def apply_changes(self) -> str:
        attributes = self.parsed_output.get("attributes", {})
        client = self.client.automated_curation
        om_type = self.get_command_spec().get("OM_TYPE")
        command_key = self.command.object_type

        generic = GENERIC_TEMPLATES_BY_OBJECT_TYPE.get(command_key)
        if generic is not None and self.command.verb == "Update":
            return await self._update_from_generic_template(generic, attributes)
        if generic is not None:
            # Matched by command name before the OM_TYPE branches below: "Deployed API Element" shares
            # OM_TYPE DeployedAPI with "Create UC Function Element", whose branch matches on it.
            existing = await self._existing_generic_element(generic, attributes)
            if existing:
                # A re-run of the same Create: update the element it made, as other families do.
                self._add_warning(self._rerun_words(generic, existing))
                return await self._update_from_generic_template(generic, attributes, guid=existing)
            return await self._create_from_generic_template(generic, attributes)

        if not (command_key == "Element" and not om_type):
            # A technology-type create fills its template's placeholders only (name, host, description,
            # version, ...): the bundle attributes the command also offers can't be sent (F-B group 5).
            report_unsent_bundle(attributes, {"Description", "Version Identifier"},
                                 f"Create {command_key} is made from its technology type's template, which "
                                 "takes only the template's placeholder values")

        if command_key == "Element" and not om_type:
            # Generic 'Create Element' -- the raw TemplateRequestBody surface.
            # Egeria dropped initialStatus (ISSUE-113); the copy keeps the template's
            # own status, which Template Properties can override.
            status = attributes.get("Initial Status") or {}
            if status.get("value") and not status.get("is_default"):
                logger.warning("'Initial Status' ignored: Egeria no longer accepts it. Set contentStatus "
                               "(or the type's own status) in Template Properties instead.")
            parent_props, notes = parent_relationship_properties(attributes)
            # EntityProperties / ClassificationProperties are polymorphic too (TemplateRequestBody.java:30-31)
            replacement, more = entity_properties(_v(attributes, "Element Type Name"),
                                                  _v(attributes, "Template Properties"), "Template Properties")
            classifications, most = classification_map(_v(attributes, "Generic Initial Classifications"),
                                                       "Generic Initial Classifications")
            for note in notes + more + most:
                self._add_warning(note)
            body = {
                "class": "TemplateRequestBody",
                # TemplateOptions binds metadataElementSubtypeName; typeName was dropped.
                "metadataElementSubtypeName": _v(attributes, "Element Type Name"),
                "templateGUID": _v(attributes, "Template GUID"),
                "placeholderPropertyValues": _v(attributes, "Placeholder Property Values") or {},
                "replacementProperties": replacement,
                "replacementClassifications": classifications,
                "anchorGUID": _guid(attributes, "Anchor ID"),
                "isOwnAnchor": _v(attributes, "Is Own Anchor", True),
                "anchorScopeGUIDs": _v(attributes, "Anchor Scope IDs"),
                "effectiveFrom": _v(attributes, "Effective From"),
                "effectiveTo": _v(attributes, "Effective To"),
                "parentGUID": _guid(attributes, "Parent ID"),
                "parentRelationshipTypeName": _v(attributes, "Parent Relationship Type Name"),
                "parentRelationshipProperties": parent_props,
                "parentAtEnd1": _v(attributes, "Parent at End1", True),
                "deepCopy": _v(attributes, "Deep Copy"),
            }
            guid = await client._async_create_elem_from_template(body)
            display_name = f"{_v(attributes, 'Element Type Name')} element"

        elif om_type == "SecretsCollection":
            guid = await client._async_create_secrets_store_element_from_template(
                file_path_name=_v(attributes, "File Path Name"),
                file_name=_v(attributes, "File Name"),
                description=_v(attributes, "Description"),
                version_identifier=_v(attributes, "Version Identifier"),
                file_system_name=_v(attributes, "File System Name", ""),
                file_type=_v(attributes, "File Type", "Open Metadata Secrets Store File"),
                file_extension=_v(attributes, "File Extension", "omsecrets"),
                file_encoding=_v(attributes, "File Encoding", "YAML"),
            )
            display_name = _v(attributes, "File Name")

        elif command_key == "Kafka Server Element":
            guid = await client._async_create_kafka_server_element_from_template(
                kafka_server=_v(attributes, "Kafka Server Name"),
                host_name=_v(attributes, "Host Name"),
                port=_v(attributes, "Port"),
                description=_v(attributes, "Description"),
            )
            display_name = _v(attributes, "Kafka Server Name")

        elif om_type == "CSVFile":
            guid = await client._async_create_csv_data_file_element_from_template(
                file_name=_v(attributes, "File Name"),
                file_type=_v(attributes, "File Type", "CSV Data File"),
                file_path_name=_v(attributes, "File Path Name"),
                version_identifier=_v(attributes, "Version Identifier"),
                file_encoding=_v(attributes, "File Encoding", "UTF-8"),
                file_extension=_v(attributes, "File Extension", "csv"),
                file_system_name=_v(attributes, "File System Name"),
                description=_v(attributes, "Description"),
            )
            display_name = _v(attributes, "File Name")

        elif command_key == "Postgres Server Element":
            guid = await client._async_create_postgres_server_element_from_template(
                postgres_server=_v(attributes, "Postgres Server Name"),
                host_name=_v(attributes, "Host Name"),
                port=_v(attributes, "Port"),
                description=_v(attributes, "Description"),
                secrets_store_path_name=_v(attributes, "Secrets Store Path Name"),
                secrets_collection_name=_v(attributes, "Secrets Collection Name"),
                version=_v(attributes, "Version Identifier"),
                resource_name=_v(attributes, "Resource Name"),
            )
            display_name = _v(attributes, "Postgres Server Name")

        elif command_key == "Postgres Database Element":
            guid = await client._async_create_postgres_database_element_from_template(
                postgres_database=_v(attributes, "Postgres Database Name"),
                server_name=_v(attributes, "Postgres Server Name"),
                host_identifier=_v(attributes, "Host Name"),
                port=_v(attributes, "Port"),
                description=_v(attributes, "Description"),
                secrets_store_path_name=_v(attributes, "Secrets Store Path Name"),
                secrets_collection_name=_v(attributes, "Secrets Collection Name"),
                version=_v(attributes, "Version Identifier"),
            )
            display_name = _v(attributes, "Postgres Database Name")

        elif om_type == "DataFolder" and command_key == "Folder Element":
            guid = await client._async_create_folder_element_from_template(
                path_name=_v(attributes, "Directory Path Name"),
                folder_name=_v(attributes, "Folder Name"),
                file_system=_v(attributes, "File System Name"),
                description=_v(attributes, "Description"),
                version=_v(attributes, "Version Identifier"),
            )
            display_name = _v(attributes, "Folder Name")

        elif command_key in ("UC Server Element", "Unity Catalog Server Element"):  # the spec key is "UC ..."
            guid = await client._async_create_uc_server_element_from_template(
                server_name=_v(attributes, "UC Server Name"),
                host_url=_v(attributes, "Host URL"),
                port=_v(attributes, "Port"),
                description=_v(attributes, "Description"),
                version=_v(attributes, "Version Identifier"),
            )
            display_name = _v(attributes, "UC Server Name")

        elif om_type == "SoftwareCapability":
            guid = await client._async_create_uc_catalog_element_from_template(
                uc_catalog=_v(attributes, "UC Catalog Name"),
                network_address=_v(attributes, "Network Address"),
                description=_v(attributes, "Description"),
                version=_v(attributes, "Version Identifier"),
            )
            display_name = _v(attributes, "UC Catalog Name")

        elif command_key in ("UC Schema Element", "Unity Catalog Schema Element"):  # the spec key is "UC ..."
            guid = await client._async_create_uc_schema_element_from_template(
                uc_catalog=_v(attributes, "UC Catalog Name"),
                uc_schema=_v(attributes, "UC Schema Name"),
                network_address=_v(attributes, "Network Address"),
                description=_v(attributes, "Description"),
                version=_v(attributes, "Version Identifier"),
            )
            display_name = _v(attributes, "UC Schema Name")

        elif command_key in ("UC Table Element", "Unity Catalog Table Element"):  # the spec key is "UC ..."
            guid = await client._async_create_uc_table_element_from_template(
                uc_catalog=_v(attributes, "UC Catalog Name"),
                uc_schema=_v(attributes, "UC Schema Name"),
                uc_table=_v(attributes, "UC Table Name"),
                uc_table_type=_v(attributes, "UC Table Type", "Managed"),
                uc_storage_loc=_v(attributes, "UC Storage Location"),
                uc_data_source_format=_v(attributes, "UC Data Source Format", "DELTA"),
                network_address=_v(attributes, "Network Address"),
                description=_v(attributes, "Description"),
                version=_v(attributes, "Version Identifier"),
            )
            display_name = _v(attributes, "UC Table Name")

        elif om_type == "DeployedAPI":
            guid = await client._async_create_uc_function_element_from_template(
                uc_catalog=_v(attributes, "UC Catalog Name"),
                uc_schema=_v(attributes, "UC Schema Name"),
                uc_function=_v(attributes, "UC Function Name"),
                network_address=_v(attributes, "Network Address"),
                description=_v(attributes, "Description"),
                version=_v(attributes, "Version Identifier"),
            )
            display_name = _v(attributes, "UC Function Name")

        elif om_type == "StorageVolume":
            guid = await client._async_create_uc_volume_element_from_template(
                uc_catalog=_v(attributes, "UC Catalog Name"),
                uc_schema=_v(attributes, "UC Schema Name"),
                uc_volume=_v(attributes, "UC Volume Name"),
                uc_vol_type=_v(attributes, "UC Volume Type", "Managed"),
                uc_storage_loc=_v(attributes, "UC Storage Location"),
                network_address=_v(attributes, "Network Address"),
                description=_v(attributes, "Description"),
                version=_v(attributes, "Version Identifier"),
            )
            display_name = _v(attributes, "UC Volume Name")

        else:
            raise ValueError(f"Create {command_key} is not supported yet by Dr.Egeria's Asset Maker "
                             f"(OM_TYPE {om_type!r} has no create-from-template mapping)")

        guid = self.extract_guid_or_raise(guid, f"Create {command_key}")
        self.parsed_output["guid"] = guid
        if display_name:
            update_element_dictionary(display_name, {"guid": guid, "display_name": display_name})

        logger.success(f"Created {command_key} '{display_name}' with GUID {guid}")
        return await self.render_result_markdown(guid)

    async def _create_from_generic_template(self, template: GenericTemplate, attributes: dict) -> str:
        """Create from a generic asset template: send every placeholder the template declares, with null for a
        blank one, after checking that the required ones are not blank. No request is sent if one is."""
        missing = blank_required_attributes(template, attributes)
        # check_parsed_attributes already fails validation for this (processors.py:841-842, then :899-921); kept
        # so that no other route into apply_changes can send a blank required placeholder.
        if missing:
            raise ValueError(f"{template.command}: {', '.join(missing)} must not be blank. Nothing was sent "
                             f"to Egeria.")
        values: Dict[str, Any] = {}
        for placeholder, attribute in template.placeholders:
            # A spec default is not a written value: the template's own value applies (null), as for a blank.
            values[placeholder] = _v(attributes, attribute) if _given(attributes, attribute) else None

        options = self._template_options(template, attributes)
        guid = await self.client.automated_curation._async_create_element_from_generic_template(
            template.technology_type, template.template_guid, values, **options)
        guid = self.extract_guid_or_raise(guid, template.command)
        self.parsed_output["guid"] = guid
        name_placeholder = "serverName" if template.group == "server" else "displayName"
        display_name = values[name_placeholder]
        update_element_dictionary(display_name, {"guid": guid, "display_name": display_name})
        logger.success(f"Created {template.technology_type} Element '{display_name}' with GUID {guid}")
        return await self.render_result_markdown(guid)

    def _template_options(self, template: GenericTemplate, attributes: dict) -> Dict[str, Any]:
        """The TemplateRequestBody options a generic Create sends: parent, anchor, effectivity and external source,
        each only when written. Everything else written that the request cannot carry is reported not applied."""
        options: Dict[str, Any] = {}
        parent = _guid(attributes, "Parent ID")
        relationship = _v(attributes, "Parent Relationship Type Name")
        if parent and not str(parent).startswith("(Planned:"):
            if _blank(relationship):
                record_not_applied(attributes, "Parent ID", [
                    ("not applied: Parent ID: give Parent Relationship Type Name too; Egeria needs the relationship "
                     "type to link the parent")])
            else:
                options["parent_guid"] = parent
                options["parent_relationship_type_name"] = str(relationship).strip()
                properties, notes = parent_relationship_properties(attributes)
                for note in notes:
                    self._add_warning(note)
                if properties:
                    options["parent_relationship_properties"] = properties
                options["parent_at_end1"] = _bool_or_none(attributes, "Parent at End1")
        anchor = _guid(attributes, "Anchor ID")
        if anchor and not str(anchor).startswith("(Planned:"):
            options["anchor_guid"] = anchor
        options["is_own_anchor"] = _bool_or_none(attributes, "Is Own Anchor")
        options["anchor_scope_guids"] = anchor_scope_guids(attributes)
        for attribute, key in (("Effective From", "effective_from"), ("Effective To", "effective_to"),
                               ("External Source GUID", "external_source_guid"),
                               ("External Source Name", "external_source_name")):
            if _given(attributes, attribute):
                options[key] = _v(attributes, attribute)
        sent = {attribute for _, attribute in template.placeholders} | {"Effective From", "Effective To"}
        report_unsent_bundle(attributes, sent, f"{template.command} is made from its template, which takes only "
                                               f"the template's placeholders and the parent, anchor and "
                                               f"effectivity options")
        return {k: v for k, v in options.items() if v is not None}

    def _report_unsent_on_update(self, template: GenericTemplate, attributes: dict) -> None:
        """An update from a template sends only placeholders (the parent is added afterwards by the shared parent
        sync): report every other written attribute that it cannot carry."""
        reason = (f"an update from the {template.technology_type} template changes only the template's "
                  f"placeholders")
        for attribute in ANCHOR_AND_EFFECTIVITY:
            if attribute in ("Effective From", "Effective To"):
                continue  # reported with the bundle attributes below
            if _given(attributes, attribute):
                record_not_applied(attributes, attribute, [f"not applied: {attribute}: {reason}"])
        report_unsent_bundle(attributes, {attribute for _, attribute in template.placeholders}, reason)

    async def _existing_generic_element(self, template: GenericTemplate, attributes: dict) -> Optional[str]:
        """For a generic Create: the GUID of the element it would make, if it is already in Egeria (by GUID, then
        Qualified Name, then name, of the template's type); None if not. A GUID that names an element of another
        type raises ValueError; a name or qualified name that does is not this element, so the Create goes ahead."""
        guid, _tried = await self._lookup_generic_element(template, attributes, strict_guid_only=True)
        return guid

    async def _lookup_generic_element(self, template: GenericTemplate, attributes: dict,
                                      strict_guid_only: bool = False) -> Tuple[Optional[str], List[str]]:
        """Look the element up by GUID, then Qualified Name, then the name attribute: (GUID or None, what was
        tried). An element of another type raises ValueError, or, with strict_guid_only, only when found by GUID."""
        tried = []
        for attribute in ("GUID", "Qualified Name", template.name_attribute):
            value = _v(attributes, attribute)
            if _blank(value):
                continue
            guid = _guid(attributes, attribute) if attribute == "GUID" else None
            guid = guid or await self.resolve_element_guid(str(value).strip(), tech_type=template.om_type)
            if guid and not str(guid).startswith("(Planned:"):
                element = await self.fetch_element(guid)
                if isinstance(element, dict) and element:
                    type_info = (element.get("elementHeader") or {}).get("type") or {}
                    type_names = [type_info.get("typeName")] + list(type_info.get("superTypeNames") or [])
                    if type_info.get("typeName") and template.om_type not in type_names:
                        if strict_guid_only and attribute != "GUID":
                            tried.append(f"{attribute} '{value}'")
                            continue
                        command = template.command if strict_guid_only else template.update_command
                        raise ValueError(f"{command}: the element found by {attribute} '{value}' "
                                         f"is a {type_info.get('typeName')}, not a {template.om_type}. Nothing "
                                         f"was sent to Egeria.")
                    return guid, tried
            tried.append(f"{attribute} '{value}'")
        return None, tried

    async def _find_generic_element(self, template: GenericTemplate, attributes: dict) -> str:
        """The GUID of the element an Update targets: from GUID, else Qualified Name, else the name attribute.
        Raises ValueError, naming what was tried, when none finds an element of the template's type."""
        guid, tried = await self._lookup_generic_element(template, attributes)
        if guid:
            return guid
        raise ValueError(f"{template.update_command}: no {template.om_type} element was found by "
                         f"{' or '.join(tried) or 'GUID, Qualified Name or ' + template.name_attribute}. "
                         f"Update never creates an element; use {template.command}. Nothing was sent to Egeria.")

    async def _update_from_generic_template(self, template: GenericTemplate, attributes: dict,
                                            guid: Optional[str] = None) -> str:
        """Update an element from its generic asset template: send only the placeholders given a value, after
        checking that the template is registered for its technology type (needs Egeria 6.4+). guid is the element
        when a Create re-run already found it; otherwise it is found as Update finds it."""
        guid = guid or await self._find_generic_element(template, attributes)
        self._report_unsent_on_update(template, attributes)
        values = update_placeholder_values(template, attributes)
        merge_update = _v(attributes, "Merge Update", True)
        if isinstance(merge_update, str):
            merge_update = merge_update.strip().lower() not in ("false", "no", "0")
        await self.client.automated_curation._async_update_element_from_generic_template(
            template.technology_type, template.template_guid, guid, values, merge_update=bool(merge_update))
        self.parsed_output["guid"] = guid
        name = values.get("serverName" if template.group == "server" else "displayName")
        if name:
            update_element_dictionary(name, {"guid": guid, "display_name": name})
        logger.success(f"Updated {template.technology_type} Element {guid} from template {template.template_guid} "
                       f"({', '.join(values) or 'no placeholders'})")
        return await self.render_result_markdown(guid)
