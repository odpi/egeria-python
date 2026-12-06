"""
Asset Maker Processor for Dr.Egeria v2.

Wraps `pyegeria/omvs/automated_curation.py`'s catalog-template-based element
creation surface: the generic `_async_create_elem_from_template` (the
`Create Element` command -- Advanced-only, low-level) plus its twelve
type-specific convenience wrappers (`Create Secrets Store Element`,
`Create Kafka Server Element`, ... -- Basic). Every one of these instantiates
an Open Metadata catalog template rather than posting a Referenceable
properties body, so there's no update counterpart to any of them (matching
the underlying OMVS surface: create-from-template only) and no
`fetch_as_is`/upsert transition applies -- each command is a pure Create.

The thirteen generic template commands (`Create Data Store Element`, `Create Data File Element`, ...) are driven
by one table, GENERIC_TEMPLATES. Each sends every placeholder its template declares, with null for a blank one,
after checking that the template is registered for its technology type on the server (needs Egeria 6.4+).
"""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from loguru import logger

from md_processing.md_processing_utils.common_md_utils import report_unsent_bundle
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
# networkAddress, filePathName and directoryPathName reuse shared attribute definitions that are input_required, so
# they are required here too.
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


def _blank(value) -> bool:
    return value is None or (isinstance(value, (str, list)) and not (value.strip() if isinstance(value, str)
                                                                    else value))


def blank_required_attributes(template: GenericTemplate, attributes: dict) -> List[str]:
    """The Dr.Egeria attributes the template requires that are missing or blank, in placeholder order."""
    return [attribute for placeholder, attribute in template.placeholders
            if placeholder in template.required and _blank(attributes.get(attribute, {}).get("value"))]


def _v(attributes: dict, name: str, default=None):
    return attributes.get(name, {}).get("value", default)


def _guid(attributes: dict, name: str):
    return attributes.get(name, {}).get("guid")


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

    def check_parsed_attributes(self, attributes: Dict[str, Any]) -> List[str]:
        """A generic template command fails validation, before any request, when a required attribute is blank."""
        template = GENERIC_TEMPLATES_BY_OBJECT_TYPE.get(self.command.object_type)
        if template is None:
            return []
        return [f"{template.command}: '{attribute}' must not be blank."
                for attribute in blank_required_attributes(template, attributes)]

    async def apply_changes(self) -> str:
        attributes = self.parsed_output.get("attributes", {})
        client = self.client.automated_curation
        om_type = self.get_command_spec().get("OM_TYPE")
        command_key = self.command.object_type

        generic = GENERIC_TEMPLATES_BY_OBJECT_TYPE.get(command_key)
        if generic is not None:
            # Matched by command name before the OM_TYPE branches below: "Deployed API Element" shares
            # OM_TYPE DeployedAPI with "Create UC Function Element", whose branch matches on it
            # (asset_maker.py:332).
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
            value = _v(attributes, attribute)
            values[placeholder] = None if _blank(value) else value

        guid = await self.client.automated_curation._async_create_element_from_generic_template(
            template.technology_type, template.template_guid, values)
        guid = self.extract_guid_or_raise(guid, template.command)
        self.parsed_output["guid"] = guid
        name_placeholder = "serverName" if template.group == "server" else "displayName"
        display_name = values[name_placeholder]
        update_element_dictionary(display_name, {"guid": guid, "display_name": display_name})
        logger.success(f"Created {template.technology_type} Element '{display_name}' with GUID {guid}")
        return await self.render_result_markdown(guid)
