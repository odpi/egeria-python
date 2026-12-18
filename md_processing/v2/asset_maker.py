"""
Asset Maker Processor for Dr.Egeria v2.

Wraps `pyegeria/omvs/automated_curation.py`'s catalog-template-based element
creation surface: the generic `_async_create_elem_from_template` (the
`Create Element` command -- Advanced-only, low-level) plus its twelve
type-specific convenience wrappers (`Create Secrets Store Element`,
`Create Kafka Server Element`, ... -- Basic). Every one of these instantiates
an Open Metadata catalog template rather than posting a Referenceable
properties body, so the base class's `fetch_as_is`/upsert transition does not
apply: each command finds its own element (below).

The twelve type-specific creates are driven by one table, TYPE_SPECIFIC_TEMPLATES. Run again, a type-specific
Create first looks for its element, of the command's type, by GUID, then by the qualified name written, then by the one
its template makes, which holds the path, or the server address, catalog and schema: a short name such as a folder's or
a table's is not unique, so it never decides. (A server without a written Qualified Name is found by its name, as the
generic creates are.) If it finds one, it updates it from the same catalog template (the template GUID
of its technology type, through the update-element route, Egeria 6.4+) instead of creating a second element. The
update sends only the placeholders written with a value: a blank one, or a spec default such as Version Identifier
"1.0", is left out and the element keeps its value. The update changes that element only, not other elements the
template made with it.
A type-specific create, and its update, also send what was written that the element type has and no placeholder carries,
by the same rules as the generic creates (below). Only the three servers (Kafka, Postgres and UC Server) take a written
Qualified Name. Egeria's cataloguing finds the other nine by the name their template makes, so one made with another
name could be catalogued again as a second element: for those it is reported as not applied.
An Update written for one of these commands (the upsert spec accepts it) updates the same way and never creates. If the lookup cannot tell whether the element exists (a failed lookup),
nothing is created. Parent ID with Parent Relationship Type Name is linked after the create or update by the
shared parent sync; the anchor options (Anchor ID, Is Own Anchor, Anchor Scope) are not taken by these calls and
are reported as not applied (Create Folder Element takes Is Own Anchor on create).

The thirteen generic template commands (`Create Data Store Element`, `Create Data File Element`, ...) are driven
by one table, GENERIC_TEMPLATES. Each sends every placeholder its template declares, with null for a blank one,
after checking that the template is registered for its technology type on the server (needs Egeria 6.4+).

Each of them has an Update command (`Update Data Store Element`, ...) that updates an existing element from the
same template (odpi/egeria #9498, Egeria 6.4+). It finds the element by the most exact identifier written, GUID, else
Qualified Name, else name, and only by that one: a GUID or Qualified Name that no element has stops the command. It
never creates an element. It sends only the placeholders given a value: a placeholder left out leaves its property as it
is (null would remove the property), and the element keeps its qualified name.

A generic Create can be run again: it first looks for the element the same way (GUID, Qualified Name, name, of the
template's type). If it finds one, it updates it from the template, as Update does, instead of creating a second
element: a blank placeholder keeps the element's value (it is not sent as null). Other families upsert the same way,
and so do the twelve type-specific creates (above).

A generic Create sends the written Qualified Name, and any other written attribute the element type has that is not a
placeholder (Category, Identifier, URL, Additional Properties, Deployed Implementation Type, a status), as replacement
properties laid over the template's own. A spec default is never sent, and without a written Qualified Name the
element gets the name the template makes. The endpoint, connection and capability made with it keep names made from
the placeholders. With a written Qualified Name, a re-run looks for that name, then for the name the template would
have made (an element from before the name was sent, which keeps its name, with a warning), and never by display
name: an element that only shares it is a different one. A re-run sends the same properties except the name.
An update, or a re-run, also sends back the element's own Deployed Implementation Type, status and (for a server)
Identifier when they are not written, because the template would reset them; Merge Update false lets it.

Deep Copy false makes the element alone, without its endpoint, connection and capability; Network Address is then
not required, and the attributes that only describe those are reported not applied.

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

from md_processing.md_processing_utils.common_md_utils import BUNDLE_PROPERTIES, report_unsent_bundle
from md_processing.md_processing_utils.element_status import EXPLICIT_STATUS_ATTRIBUTES, element_status_properties
from md_processing.md_processing_utils.properties_class_fields import PROPERTIES_CLASS_FIELDS
from md_processing.md_processing_utils.typed_properties import not_applied_notes, record_not_applied
from md_processing.v2.additional_properties import (AdditionalPropertiesUnreadable, merge_additional_properties,
                                                    replace_note, stored_additional_properties, unreadable_message)
from md_processing.v2.processors import AsyncBaseCommandProcessor, is_guid_reference
from md_processing.md_processing_utils.common_md_utils import (find_key_with_value, forget_element,
                                                               update_element_dictionary)
from md_processing.md_processing_utils.typed_properties import (classification_map, entity_properties,
                                                                  parent_relationship_properties)
from pyegeria.core._exceptions import PyegeriaException
from pyegeria.omvs.automated_curation import ELEMENT_TEMPLATE_TECHNOLOGY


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
    def lookup_attributes(self) -> Tuple[str, ...]:
        """The attributes, after GUID and Qualified Name, that find the element."""
        return (self.name_attribute,)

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
# networkAddress is the address of the connection the template makes, so it is required unless Deep Copy is false;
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


@dataclass(frozen=True)
class TypeSpecificTemplate:
    """One of the twelve type-specific creates: the technology type whose catalog template it instantiates, the
    element type that template makes (the technology's associated type in Egeria's DeployedImplementationType,
    PostgresDeployedImplementationType, KafkaDeployedImplementationType and UnityCatalogDeployedImplementationType at
    4cdda168; the command spec's OM_TYPE is only a best guess), and the (placeholder, attribute) pairs a re-run sends as an update, mirroring what the
    create method in automated_curation.py fills. A placeholder may repeat an attribute (fileAddress is the file
    path, as on create)."""
    object_type: str
    technology_type: str
    om_type: str
    name_attribute: str
    placeholders: Tuple[Tuple[str, str], ...]
    extra_lookup: Tuple[str, ...] = ()
    takes_qualified_name: bool = False
    made_name: str = ""     # the qualified name the template makes, from the attributes; a server's is its name

    @property
    def command(self) -> str:
        return f"Create {self.object_type}"

    @property
    def update_command(self) -> str:
        return f"Update {self.object_type}"

    @property
    def lookup_attributes(self) -> Tuple[str, ...]:
        return (self.name_attribute,) + self.extra_lookup

    @property
    def keeps_server_address(self) -> bool:
        """The five Unity Catalog templates below a server keep its address in additionalProperties
        (UnityCatalogPackArchiveWriter.java:339-708), so a map sent instead of theirs must hold it too."""
        return _NETWORK[0] in self.placeholders


_DESC_VERSION = (("description", "Description"), ("versionIdentifier", "Version Identifier"))
_UC_PATH = (("ucCatalogName", "UC Catalog Name"), ("ucSchemaName", "UC Schema Name"))
_NETWORK = (("serverNetworkAddress", "Network Address"),)
_UC_ADDRESS = "::{Network Address}::{UC Catalog Name}"

# Placeholder names as automated_curation.py's create_<type>_element_from_template methods send them.
# Constant placeholders (deployedImplementationType) are not re-sent; placeholders Dr.Egeria never fills on create
# (rootSchemaTypeQualifiedName, ucServerQualifiedName, localStorageLocation) are not sent either.
TYPE_SPECIFIC_TEMPLATES: Tuple[TypeSpecificTemplate, ...] = (
    TypeSpecificTemplate("Secrets Store Element", "YAML File Secrets Collection", "KeyStoreFile", "File Name",
                         (("fileName", "File Name"), ("filePathName", "File Path Name"),
                          ("fileAddress", "File Path Name"), ("fileSystemName", "File System Name"),
                          ("fileType", "File Type"), ("fileExtension", "File Extension"),
                          ("fileEncoding", "File Encoding")) + _DESC_VERSION, ("File Path Name",),
                         made_name="KeyStoreFile::{File System Name}:{File Path Name}"),
    TypeSpecificTemplate("Kafka Server Element", ELEMENT_TEMPLATE_TECHNOLOGY["kafka_server"], "SoftwareServer",
                         "Kafka Server Name",
                         (("serverName", "Kafka Server Name"), ("resourceName", "Kafka Server Name"),
                          ("hostIdentifier", "Host Name"), ("portNumber", "Port")) + _DESC_VERSION,
                         takes_qualified_name=True),
    TypeSpecificTemplate("CSV Data File Element", "CSV Data File", "CSVFile", "File Name",
                         (("fileName", "File Name"), ("filePathName", "File Path Name"),
                          ("fileAddress", "File Path Name"), ("fileSystemName", "File System Name"),
                          ("fileType", "File Type"), ("fileExtension", "File Extension"),
                          ("fileEncoding", "File Encoding")) + _DESC_VERSION, ("File Path Name",),
                         made_name="CSVFile::{File System Name}:{File Path Name}"),
    TypeSpecificTemplate("Postgres Server Element", ELEMENT_TEMPLATE_TECHNOLOGY["postgres_server"], "SoftwareServer",
                         "Postgres Server Name",
                         (("serverName", "Postgres Server Name"), ("resourceName", "Resource Name"),
                          ("hostIdentifier", "Host Name"), ("portNumber", "Port"),
                          ("secretsStorePathName", "Secrets Store Path Name"),
                          ("secretsCollectionName", "Secrets Collection Name")) + _DESC_VERSION,
                         takes_qualified_name=True),
    TypeSpecificTemplate("Postgres Database Element", ELEMENT_TEMPLATE_TECHNOLOGY["postgres_database"],
                         "RelationalDatabase", "Postgres Database Name",
                         (("databaseName", "Postgres Database Name"), ("serverName", "Postgres Server Name"),
                          ("hostIdentifier", "Host Name"), ("portNumber", "Port"),
                          ("secretsStorePathName", "Secrets Store Path Name"),
                          ("secretsCollectionName", "Secrets Collection Name"),
                          ("databaseDescription", "Description")) + _DESC_VERSION,
                         made_name="PostgreSQL Relational Database::{Postgres Server Name}::{Postgres Database Name}"),
    TypeSpecificTemplate("Folder Element", "File System Directory", "FileFolder", "Folder Name",
                         (("directoryName", "Folder Name"), ("directoryPathName", "Directory Path Name"),
                          ("directoryAddress", "Directory Path Name"), ("fileSystemName", "File System Name"))
                         + _DESC_VERSION, ("Directory Path Name",),
                         made_name="FileFolder::{File System Name}:{Directory Path Name}"),
    TypeSpecificTemplate("UC Server Element", ELEMENT_TEMPLATE_TECHNOLOGY["uc_server"], "SoftwareServer",
                         "UC Server Name",
                         (("serverName", "UC Server Name"), ("resourceName", "UC Server Name"),
                          ("hostURL", "Host URL"), ("portNumber", "Port")) + _DESC_VERSION,
                         takes_qualified_name=True),
    TypeSpecificTemplate("UC Catalog Element", ELEMENT_TEMPLATE_TECHNOLOGY["uc_catalog"], "Namespace",
                         "UC Catalog Name", (("ucCatalogName", "UC Catalog Name"),) + _NETWORK + _DESC_VERSION,
                         made_name="Unity Catalog Catalog" + _UC_ADDRESS),
    TypeSpecificTemplate("UC Schema Element", ELEMENT_TEMPLATE_TECHNOLOGY["uc_schema"], "DeployedDatabaseSchema",
                         "UC Schema Name", _UC_PATH + _NETWORK + _DESC_VERSION,
                         made_name="Unity Catalog Schema" + _UC_ADDRESS + ".{UC Schema Name}"),
    TypeSpecificTemplate("UC Table Element", ELEMENT_TEMPLATE_TECHNOLOGY["uc_table"], "VirtualRelationalTable",
                         "UC Table Name",
                         _UC_PATH + (("ucTableName", "UC Table Name"), ("ucTableType", "UC Table Type"),
                                     ("ucStorageLocation", "UC Storage Location"),
                                     ("ucDataSourceFormat", "UC Data Source Format")) + _NETWORK + _DESC_VERSION,
                         made_name="Unity Catalog Table" + _UC_ADDRESS + ".{UC Schema Name}.{UC Table Name}"),
    TypeSpecificTemplate("UC Function Element", ELEMENT_TEMPLATE_TECHNOLOGY["uc_function"], "DeployedAPI",
                         "UC Function Name",
                         _UC_PATH + (("ucFunctionName", "UC Function Name"),) + _NETWORK + _DESC_VERSION,
                         made_name="Unity Catalog Function" + _UC_ADDRESS + ".{UC Schema Name}.{UC Function Name}"),
    TypeSpecificTemplate("UC Volume Element", ELEMENT_TEMPLATE_TECHNOLOGY["uc_volume"], "DataFolder",
                         "UC Volume Name",
                         _UC_PATH + (("ucVolumeName", "UC Volume Name"), ("ucVolumeType", "UC Volume Type"),
                                     ("ucStorageLocation", "UC Storage Location")) + _NETWORK + _DESC_VERSION,
                         made_name="Unity Catalog Volume" + _UC_ADDRESS + ".{UC Schema Name}.{UC Volume Name}"),
)

# Keyed by the command's object type; the UC commands are also written "Unity Catalog ... Element".
TYPE_SPECIFIC_BY_OBJECT_TYPE: Dict[str, TypeSpecificTemplate] = {t.object_type: t for t in TYPE_SPECIFIC_TEMPLATES}
TYPE_SPECIFIC_BY_OBJECT_TYPE.update({t.object_type.replace("UC ", "Unity Catalog ", 1): t
                                     for t in TYPE_SPECIFIC_TEMPLATES if t.object_type.startswith("UC ")})

# Anchor options none of the twelve type-specific create calls take (Create Folder Element takes Is Own Anchor).
TYPE_SPECIFIC_UNSENT_OPTIONS = ("Anchor ID", "Is Own Anchor", "Anchor Scope Name", "Anchor Scope ID",
                                "Anchor Scope IDs", "External Source GUID", "External Source Name")


# The non-generic creates whose path is required. Their shared attribute definitions are not input_required, so that
# Update Data File / Data Folder Element can leave the path blank (keep it); the generic Data File and Data Folder
# creates require theirs through GROUP_REQUIRED and their extra placeholders.
CREATE_REQUIRED_PATHS: Dict[str, Tuple[str, ...]] = {
    "CSV Data File Element": ("File Path Name",),
    "Secrets Store Element": ("File Path Name",),
    "Folder Element": ("Directory Path Name",),
}


# The attributes that only fill the endpoint, connection and capability a template makes with its element.
CONNECTION_ATTRIBUTES = ("Network Address", "Capability Name", "Connection User Id", "Secrets Store Path Name",
                         "Secrets Collection Name")


def _blank(value) -> bool:
    return value is None or (isinstance(value, (str, list)) and not (value.strip() if isinstance(value, str)
                                                                    else value))


def blank_required_attributes(template: GenericTemplate, attributes: dict) -> List[str]:
    """The Dr.Egeria attributes the template requires that are missing or blank, in placeholder order. With Deep Copy
    false there is no connection to give an address to."""
    alone = _bool_or_none(attributes, "Deep Copy") is False
    return [attribute for placeholder, attribute in template.placeholders
            if placeholder in template.required and _blank(attributes.get(attribute, {}).get("value"))
            and not (alone and attribute in CONNECTION_ATTRIBUTES)]


def update_placeholder_values(template, attributes: dict) -> Dict[str, Any]:
    """The placeholders an Update sends: only those whose attribute was written with a value. A blank one is left
    out, not sent as null: Egeria then leaves the property it fills as it is, where null would remove it. A spec
    default (the upsert attributes give Version Identifier "1.0") counts as blank, so a re-run never overwrites."""
    values: Dict[str, Any] = {}
    for placeholder, attribute in template.placeholders:
        if _given(attributes, attribute):
            values[placeholder] = attributes[attribute]["value"]
    return values


def template_qualified_name(template, attributes: dict) -> Optional[str]:
    """The qualified name the template makes from the written placeholders, or None when one of them is blank:
    "<technology type>::<name>", or "<technology type>::<namespace path>::<resource name>" for the resource group
    (Egeria 4cdda168: SoftwareServerTemplateDefinition.java:358, DataAssetTemplateDefinition.java,
    DataSetTemplateDefinition.java:32, ContentPackBaseArchiveWriter.java:437)."""
    if isinstance(template, TypeSpecificTemplate) and template.made_name:
        # DataAssetTemplateDefinition.java:62, :292 and :350; UnityCatalogPackArchiveWriter.java:346, :395, :450, :557
        # and :662. A file system left blank is sent as "", so the name has nothing in its place.
        parts = re.findall(r"{(.+?)}", template.made_name)
        if not all(_given(attributes, part) for part in parts if part != "File System Name"):
            return None
        return template.made_name.format_map(
            {part: str(_v(attributes, part)).strip() if _given(attributes, part) else "" for part in parts})
    resource = isinstance(template, GenericTemplate) and template.group == "resource"
    names = ("Namespace Path", "Resource Name") if resource else (template.name_attribute,)
    if not all(_given(attributes, name) for name in names):
        return None
    return "::".join([template.technology_type] + [str(_v(attributes, name)).strip() for name in names])


def written_properties(template, attributes: dict) -> Tuple[Dict[str, Any], set]:
    """(properties, the attributes they came from): what was written that the element type has and no placeholder
    carries. Qualified Name is left to the caller, since only a create may send it."""
    properties_class = f"{template.om_type}Properties"
    fields = PROPERTIES_CLASS_FIELDS[properties_class][1]
    placeholders = {attribute for _, attribute in template.placeholders}
    values: Dict[str, Any] = {}
    sent = set()
    for attribute, key in BUNDLE_PROPERTIES.items():
        if attribute in placeholders or attribute in ("Effective From", "Effective To"):
            continue  # effectivity is an option of the request
        if key in fields and _given(attributes, attribute):
            values[key] = _v(attributes, attribute)
            sent.add(attribute)
    for attribute in ("Status", *EXPLICIT_STATUS_ATTRIBUTES):
        if _given(attributes, attribute):
            status = element_status_properties(properties_class, {attribute: attributes[attribute]})
            if status:
                values.update(status)
                sent.add(attribute)
    return values, sent


def values_the_type_template_would_reset(template: TypeSpecificTemplate, stored: dict, sent: dict,
                                         values: dict) -> Dict[str, Any]:
    """The same for a type-specific template, which also fills some values from its placeholders: a server's
    identifier (SoftwareServerTemplateDefinition), a file's or folder's resource name and the namespace "file"
    (DataAssetTemplateDefinition.java:1066-1098), and a Unity Catalog element's resource name and namespace, from its
    catalog, schema and own name. A stored value that is only the one the template made is left out, so that it
    follows a new placeholder."""
    fixed = {"deployedImplementationType": template.technology_type, "contentStatus": "ACTIVE",
             "deploymentStatus": "ACTIVE", "activityStatus": "APPROVED"}
    name, namespace = stored.get("displayName"), stored.get("namespacePath")
    full_name = str(stored.get("qualifiedName") or "").rpartition("::")[2]
    made = {key: (value,) for key, value in fixed.items()}
    made["resourceName"] = (name, stored.get("pathName"), full_name, f"{namespace}.{name}")
    if template.takes_qualified_name:
        made["identifier"] = (name, values.get("serverName"))
    if template.extra_lookup:       # the files and folders
        made["namespacePath"] = ("file",)
    elif template.keeps_server_address:
        made["namespacePath"] = (full_name.rpartition(".")[0],)
    if ("resourceName", "Resource Name") in template.placeholders:
        del made["resourceName"]    # a placeholder of its own, so it changes only when written
    return {key: stored[key] for key, values_made in made.items()
            if key not in sent and stored.get(key) not in (None, "", *values_made)}


def values_the_template_would_reset(template: GenericTemplate, stored: dict, sent: dict,
                                    values: dict) -> Dict[str, Any]:
    """The element's own values that an update from the template would overwrite with the template's fixed ones, so
    that a merge update can send them back. An update lays the template over the element first (Egeria 4cdda168,
    OpenMetadataHandlerBase.updateElementFromTemplate), and ContentPackBaseArchiveWriter gives the generic templates a
    fixed deployed implementation type, an ACTIVE status and, for a server, the server name as identifier. A value
    being sent, or the same as the template's, is left out. So is an identifier that is only the server's name, which
    follows a new Server Name."""
    fixed = {"deployedImplementationType": template.technology_type, "contentStatus": "ACTIVE",
             "deploymentStatus": "ACTIVE"}
    kept = {key: stored[key] for key, value in fixed.items()
            if key not in sent and stored.get(key) not in (None, "", value)}
    if (template.group == "server" and "identifier" not in sent
            and stored.get("identifier") not in (None, "", stored.get("displayName"), values.get("serverName"))):
        kept["identifier"] = stored["identifier"]
    return kept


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
        """A generic or type-specific Create that would update an element it finds says so before --process."""
        template = GENERIC_TEMPLATES_BY_OBJECT_TYPE.get(self.command.object_type)
        specific = TYPE_SPECIFIC_BY_OBJECT_TYPE.get(self.command.object_type)
        attributes = self.parsed_output.get("attributes", {})
        if template is not None and self.command.verb != "Update":
            try:
                guid = await self._existing_generic_element(template, attributes)
            except ValueError as err:
                self._add_warning(str(err))
            else:
                if guid:
                    self._mark_found(guid)
                    self._add_warning(self._rerun_words(template, guid))
                    self._warn_kept_name(template, attributes)
                    # what --process will report as not applied on the update, said before it runs
                    self._report_unsent_on_update(template, attributes)
        elif template is not None:
            try:  # an explicit Update never creates: say whether it finds its element
                guid = await self._find_generic_element(template, attributes)
            except ValueError as err:
                self._add_warning(str(err))
            else:
                self._mark_found(guid)
                self._report_unsent_on_update(template, attributes)
        elif specific is not None:
            self._report_type_specific_options(specific, attributes)
            try:
                if self.command.verb == "Update":
                    guid = await self._find_generic_element(specific, attributes)
                else:
                    guid = await self._existing_generic_element(specific, attributes)
            except ValueError as err:
                self._add_warning(str(err))
            else:
                self._report_unused_qualified_name(specific, attributes)
                if guid:
                    self._mark_found(guid)
                    self._add_warning(self._type_specific_rerun_words(specific, guid))
                    self._report_unsent_on_type_specific_update(specific, attributes)
                    if self.command.verb != "Update" and specific.takes_qualified_name:
                        self._warn_kept_name(specific, attributes)
        for note in not_applied_notes(attributes):
            self._add_warning(note)
        return await super().validate_only()

    def _mark_found(self, guid: str) -> None:
        """The element is already in Egeria: the summary table's Found column says so."""
        self.parsed_output["exists"] = True
        if not self.parsed_output.get("guid"):
            self.parsed_output["guid"] = guid

    @staticmethod
    def _rerun_words(template: "GenericTemplate", guid: str) -> str:
        return (f"{template.command}: a {template.om_type} element is already in Egeria (GUID {guid}); it is updated "
                f"from its template, not created again. A blank placeholder keeps the element's value.")

    @staticmethod
    def _type_specific_rerun_words(template: "TypeSpecificTemplate", guid: str) -> str:
        return (f"{template.command}: a {template.om_type} element is already in Egeria (GUID {guid}); it is updated "
                f"from its {template.technology_type} template, not created again. A blank value keeps the "
                f"element's value. The update changes this element only, not other elements its template made.")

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
        specific = TYPE_SPECIFIC_BY_OBJECT_TYPE.get(self.command.object_type)
        if (specific is not None and self.command.verb != "Update" and "Network Address" not in attributes
                and any(attribute == "Network Address" for _, attribute in specific.placeholders)):
            # Its shared definition isn't marked required, for the generic creates with Deep Copy false.
            return ["Missing required attribute: 'Network Address'"]
        template = GENERIC_TEMPLATES_BY_OBJECT_TYPE.get(self.command.object_type)
        if template is None or self.command.verb == "Update":
            # An Update sends only the placeholders given a value, so none is required beyond the attributes the
            # spec marks required; _find_generic_element finds the element.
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
                self._mark_found(existing)
                self._add_warning(self._rerun_words(generic, existing))
                self._warn_kept_name(generic, attributes)
                return await self._update_from_generic_template(generic, attributes, guid=existing)
            return await self._create_from_generic_template(generic, attributes)

        specific = TYPE_SPECIFIC_BY_OBJECT_TYPE.get(command_key)
        if specific is not None:
            self._report_type_specific_options(specific, attributes)
            if self.command.verb == "Update":
                # The upsert spec accepts "Update <Type> Element"; it never creates.
                return await self._update_from_type_specific_template(specific, attributes)
            existing = await self._existing_generic_element(specific, attributes)
            self._report_unused_qualified_name(specific, attributes)
            if existing:
                # A re-run of the same Create: update the element it made instead of creating a second one.
                self._mark_found(existing)
                self._add_warning(self._type_specific_rerun_words(specific, existing))
                if specific.takes_qualified_name:
                    self._warn_kept_name(specific, attributes)
                return await self._update_from_type_specific_template(specific, attributes, guid=existing)

        # What was written that no placeholder carries; nothing at all when there is none.
        extra = self._type_specific_replacement(specific, attributes) if specific is not None else {}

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
                **extra,
            )
            display_name = _v(attributes, "File Name")

        elif command_key == "Kafka Server Element":
            guid = await client._async_create_kafka_server_element_from_template(
                kafka_server=_v(attributes, "Kafka Server Name"),
                host_name=_v(attributes, "Host Name"),
                port=_v(attributes, "Port"),
                description=_v(attributes, "Description"),
                # Written only: the upsert attributes default Version Identifier to "1.0".
                version=_v(attributes, "Version Identifier") if _given(attributes, "Version Identifier") else None,
                **extra,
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
                **extra,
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
                **extra,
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
                **extra,
            )
            display_name = _v(attributes, "Postgres Database Name")

        elif om_type == "DataFolder" and command_key == "Folder Element":
            guid = await client._async_create_folder_element_from_template(
                path_name=_v(attributes, "Directory Path Name"),
                folder_name=_v(attributes, "Folder Name"),
                file_system=_v(attributes, "File System Name"),
                description=_v(attributes, "Description"),
                version=_v(attributes, "Version Identifier"),
                is_own_anchor=_bool_or_none(attributes, "Is Own Anchor") is not False,
                **extra,
            )
            display_name = _v(attributes, "Folder Name")

        elif command_key in ("UC Server Element", "Unity Catalog Server Element"):  # the spec key is "UC ..."
            guid = await client._async_create_uc_server_element_from_template(
                server_name=_v(attributes, "UC Server Name"),
                host_url=_v(attributes, "Host URL"),
                port=_v(attributes, "Port"),
                description=_v(attributes, "Description"),
                version=_v(attributes, "Version Identifier"),
                **extra,
            )
            display_name = _v(attributes, "UC Server Name")

        elif om_type == "SoftwareCapability":
            guid = await client._async_create_uc_catalog_element_from_template(
                uc_catalog=_v(attributes, "UC Catalog Name"),
                network_address=_v(attributes, "Network Address"),
                description=_v(attributes, "Description"),
                version=_v(attributes, "Version Identifier"),
                **extra,
            )
            display_name = _v(attributes, "UC Catalog Name")

        elif command_key in ("UC Schema Element", "Unity Catalog Schema Element"):  # the spec key is "UC ..."
            guid = await client._async_create_uc_schema_element_from_template(
                uc_catalog=_v(attributes, "UC Catalog Name"),
                uc_schema=_v(attributes, "UC Schema Name"),
                network_address=_v(attributes, "Network Address"),
                description=_v(attributes, "Description"),
                version=_v(attributes, "Version Identifier"),
                **extra,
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
                **extra,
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
                **extra,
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
                **extra,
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

        properties, _sent = written_properties(template, attributes)
        if _given(attributes, "Qualified Name"):
            properties["qualifiedName"] = str(_v(attributes, "Qualified Name")).strip()
        options = self._template_options(template, attributes)
        if properties:
            options["replacement_properties"] = {"class": f"{template.om_type}Properties", **properties}
        guid = await self.client.automated_curation._async_create_element_from_generic_template(
            template.technology_type, template.template_guid, values, **options)
        guid = self.extract_guid_or_raise(guid, template.command)
        self.parsed_output["guid"] = guid
        name_placeholder = "serverName" if template.group == "server" else "displayName"
        display_name = values[name_placeholder]
        update_element_dictionary(display_name, {"guid": guid, "display_name": display_name})
        if _given(attributes, "Qualified Name"):    # a later command may name it that way
            update_element_dictionary(str(_v(attributes, "Qualified Name")).strip(),
                                      {"guid": guid, "display_name": display_name})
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
        options["deep_copy"] = _bool_or_none(attributes, "Deep Copy")
        if options["deep_copy"] is False:
            for attribute in CONNECTION_ATTRIBUTES:
                if _given(attributes, attribute):
                    record_not_applied(attributes, attribute, [
                        f"not applied: {attribute}: Deep Copy is False, so the element has no connection or "
                        f"capability to keep it"])
        for attribute, key in (("Effective From", "effective_from"), ("Effective To", "effective_to"),
                               ("External Source GUID", "external_source_guid"),
                               ("External Source Name", "external_source_name")):
            if _given(attributes, attribute):
                options[key] = _v(attributes, attribute)
        sent = ({attribute for _, attribute in template.placeholders} | {"Effective From", "Effective To"}
                | written_properties(template, attributes)[1])
        report_unsent_bundle(attributes, sent, f"a {template.om_type} element has no property for this value")
        return {k: v for k, v in options.items() if v is not None}

    def _report_unsent_on_update(self, template: GenericTemplate, attributes: dict) -> None:
        """An update from a template sends placeholders and the element's own properties (the parent is added
        afterwards by the shared parent sync): report every other written attribute that it cannot carry."""
        reason = f"an update from the {template.technology_type} template cannot change it"
        for attribute in ANCHOR_AND_EFFECTIVITY:
            if attribute in ("Effective From", "Effective To"):
                continue  # reported with the bundle attributes below
            if _given(attributes, attribute):
                record_not_applied(attributes, attribute, [f"not applied: {attribute}: {reason}"])
        report_unsent_bundle(attributes, {attribute for _, attribute in template.placeholders}
                             | written_properties(template, attributes)[1], reason)

    def _warn_kept_name(self, template: GenericTemplate, attributes: dict) -> None:
        """An update never changes a qualified name: say so when the one written is not the element's."""
        kept = getattr(self, "_found_qualified_name", None)
        written = str(_v(attributes, "Qualified Name") or "").strip()
        if written and kept and written != kept:
            command = template.update_command if self.command.verb == "Update" else template.command
            self._add_warning(f"{command}: the element keeps its qualified name '{kept}'. The one written "
                              f"here, '{written}', is not stored, so commands in other documents must use "
                              f"'{kept}' to find it.")

    async def _existing_generic_element(self, template, attributes: dict) -> Optional[str]:
        """For a generic Create: the GUID of the element it would make, if it is already in Egeria (by GUID, then
        Qualified Name, then name, of the template's type); None if not. A GUID that names an element of another
        type raises ValueError; a name that does is not this element, so the Create goes ahead.

        With a written Qualified Name, the new element would have that name, so the display name alone no longer
        says which element is meant. The lookup is then by GUID, the written name, and the name the template would
        have made, and the element found must really have the name looked for (the shared lookup also matches
        display names). Raises ValueError, so nothing is created, when the written name belongs to an element of
        another type or the lookup cannot tell.

        The type-specific creates other than the servers are always looked up that way, with or without a written name:
        the name their template makes says where the element is, which its display name does not."""
        by_made_name = isinstance(template, TypeSpecificTemplate) and not template.takes_qualified_name
        if not by_made_name and not _given(attributes, "Qualified Name"):
            guid, _tried = await self._lookup_generic_element(template, attributes, strict_guid_only=True)
            for attribute in template.lookup_attributes if not guid else ():
                self._raise_if_undecided(template.command, attribute, str(_v(attributes, attribute) or "").strip())
            return guid
        if not _blank(_v(attributes, "GUID")):
            guid, _tried = await self._lookup_generic_element(template, attributes, strict_guid_only=True,
                                                              lookup_attributes=("GUID",))
            if guid:
                return guid
        written = str(_v(attributes, "Qualified Name")).strip() if _given(attributes, "Qualified Name") else None
        for name in dict.fromkeys(n for n in (written, template_qualified_name(template, attributes)) if n):
            guid, element = await self._resolve_and_read(name, template.om_type)
            if guid and not element:
                raise ValueError(self._unreadable_words(template.command, "Qualified Name", name, guid))
            if element:
                self._found_qualified_name = (element.get("properties") or {}).get("qualifiedName")
                if self._found_qualified_name == name:
                    if self._is_of_type(element, template.om_type):
                        return guid
                    if name == written and not by_made_name:    # those never take the written name
                        type_name = ((element.get("elementHeader") or {}).get("type") or {}).get("typeName")
                        raise ValueError(f"{template.command}: the qualified name '{name}' already belongs to a "
                                         f"{type_name} element (GUID {guid}), not a {template.om_type}. Nothing was "
                                         f"sent to Egeria; use another Qualified Name.")
            self._raise_if_undecided(template.command, "Qualified Name", name)
        self._found_qualified_name = None       # any element read above only shares the display name
        return None

    @staticmethod
    def _is_of_type(element: dict, om_type: str) -> bool:
        type_info = (element.get("elementHeader") or {}).get("type") or {}
        return (not type_info.get("typeName")
                or om_type in [type_info["typeName"], *(type_info.get("superTypeNames") or [])])

    async def _resolve_and_read(self, name: str, om_type: Optional[str] = None) -> Tuple[Optional[str], Optional[dict]]:
        """The GUID a name or qualified name resolves to, and that element; (None, None) when there is none yet.
        (guid, None) means Egeria's own lookup found the element but it could not be read.

        The names this process remembers outlive a deleted element. So when a remembered one cannot be read, Egeria
        is asked, not this batch's own records of what it looked up or plans to create. The name is forgotten only
        when Egeria answers that there is no such element; the command looks it up again when it runs, and must then
        get the same answer."""
        guid = await self.resolve_element_guid(name, tech_type=om_type)
        batch, forgotten, element = self.context, {}, None
        try:
            while guid and not str(guid).startswith("(Planned:"):
                element = await self.fetch_element(guid)
                element = element if isinstance(element, dict) and element else None
                if element or not find_key_with_value(name):
                    break
                removed = forget_element(guid)
                if not removed:     # an entry without this GUID: asking again would not change the answer
                    break
                forgotten.update(removed)
                self.context = {**batch, "_resolve_guid_query_cache": {},
                                "planned_elements": set(batch.get("planned_elements") or ()) - {name}}
                guid = await self.resolve_element_guid(name, tech_type=om_type)
            else:
                guid = None
        finally:
            self.context = batch
        if forgotten and guid:
            update_element_dictionary(name, {"guid": guid, "display_name": name})
        elif forgotten and self._why_undecided("", name):
            for key, entry in forgotten.items():
                update_element_dictionary(key, entry)
        return guid, element

    @staticmethod
    def _unreadable_words(command: str, attribute: str, value: str, guid: str) -> str:
        return (f"{command}: {attribute} '{value}' is already in Egeria (GUID {guid}), but the element could not be "
                f"read, so this command cannot tell whether it is the one meant. Nothing was created; run it again.")

    def _why_undecided(self, attribute: str, value: str) -> str:
        """Why the lookup of value could not tell whether its element exists, or "" when it simply found nothing."""
        if (self._lookup_was_ambiguous(value)
                or f"Multiple elements found for name '{value}'" in " ".join(self.parsed_output.get("errors") or [])):
            return f"{attribute} '{value}' matches more than one element"
        return f"the lookup of {attribute} '{value}' failed" if self._lookup_was_unknown(value) else ""

    def _raise_if_undecided(self, command: str, attribute: str, value: str) -> None:
        """Raise ValueError when the lookup of value could not tell whether its element exists."""
        reason = self._why_undecided(attribute, value)
        if not reason:
            return
        raise ValueError(f"{command}: could not tell whether the element already exists ({reason}). "
                         f"Nothing was created, so a re-run cannot make a second element; give its GUID or "
                         f"Qualified Name.")

    async def _lookup_generic_element(self, template: GenericTemplate, attributes: dict,
                                      strict_guid_only: bool = False,
                                      lookup_attributes: Optional[Tuple[str, ...]] = None
                                      ) -> Tuple[Optional[str], List[str]]:
        """Look the element up by GUID, then Qualified Name, then the name attribute: (GUID or None, what was
        tried). An element of another type raises ValueError, or, with strict_guid_only, only when found by GUID."""
        tried = []
        for attribute in lookup_attributes or ("GUID", "Qualified Name", *template.lookup_attributes):
            value = _v(attributes, attribute)
            if _blank(value):
                continue
            guid = _guid(attributes, attribute) if attribute == "GUID" else None
            if guid:
                element = await self.fetch_element(guid)
            else:
                guid, element = await self._resolve_and_read(str(value).strip(), template.om_type)
            if guid:
                if isinstance(element, dict) and element:
                    if not self._is_of_type(element, template.om_type):
                        type_info = element["elementHeader"]["type"]
                        if strict_guid_only and attribute != "GUID":
                            tried.append(f"{attribute} '{value}'")
                            continue
                        command = template.command if strict_guid_only else template.update_command
                        raise ValueError(f"{command}: the element found by {attribute} '{value}' "
                                         f"is a {type_info.get('typeName')}, not a {template.om_type}. Nothing "
                                         f"was sent to Egeria.")
                    self._found_qualified_name = (element.get("properties") or {}).get("qualifiedName")
                    return guid, tried
                if strict_guid_only and attribute != "GUID":    # the lookup found it, so it does exist
                    raise ValueError(self._unreadable_words(template.command, attribute, value, guid))
            tried.append(f"{attribute} '{value}'")
        return None, tried

    @staticmethod
    def _report_unsent_on_type_specific_update(template: TypeSpecificTemplate, attributes: dict) -> None:
        report_unsent_bundle(attributes, {attribute for _, attribute in template.placeholders}
                             | written_properties(template, attributes)[1],
                             f"an update from the {template.technology_type} template cannot change it")

    @staticmethod
    def _type_specific_replacement(template: TypeSpecificTemplate, attributes: dict) -> Dict[str, Any]:
        """The replacement_properties argument of a type-specific create, or {} when nothing was written that no
        placeholder carries. What it cannot carry is reported as not applied."""
        properties, sent = written_properties(template, attributes)
        sent |= {attribute for _, attribute in template.placeholders}
        for attribute in ("Effective From", "Effective To"):
            if _given(attributes, attribute):
                record_not_applied(attributes, attribute, [
                    f"not applied: {attribute}: {template.command} is made from its technology type's template by a "
                    f"call that takes no effectivity dates"])
        report_unsent_bundle(attributes, sent | {"Effective From", "Effective To"},
                             f"a {template.om_type} element has no property for this value")
        if template.takes_qualified_name and _given(attributes, "Qualified Name"):
            properties["qualifiedName"] = str(_v(attributes, "Qualified Name")).strip()
        address = _v(attributes, "Network Address")
        if template.keeps_server_address and "additionalProperties" in properties and not _blank(address):
            properties["additionalProperties"] = {"serverNetworkAddress": address,
                                                  **properties["additionalProperties"]}
        return ({"replacement_properties": {"class": f"{template.om_type}Properties", **properties}} if properties
                else {})

    def _report_unused_qualified_name(self, template: TypeSpecificTemplate, attributes: dict) -> None:
        """A Qualified Name written on a create that cannot take one is reported, unless the element found has it."""
        if template.takes_qualified_name or self.command.verb == "Update" or not _given(attributes, "Qualified Name"):
            return
        kept = getattr(self, "_found_qualified_name", None)
        if kept == str(_v(attributes, "Qualified Name")).strip():
            return
        record_not_applied(attributes, "Qualified Name", [
            f"not applied: Qualified Name: {template.command} uses the standard name its template makes"
            + (f", '{kept}'" if kept else "") + ". Egeria's cataloguing finds these elements by that name, so "
            "another name could lead to a second copy"])

    def _report_type_specific_options(self, template: TypeSpecificTemplate, attributes: dict) -> None:
        """The anchor options a type-specific create call doesn't take are reported, not dropped. Parent ID is linked
        afterwards by the shared parent sync, but only with Parent Relationship Type Name."""
        folder_create = template.object_type == "Folder Element" and self.command.verb != "Update"
        for attribute in TYPE_SPECIFIC_UNSENT_OPTIONS:
            if attribute == "Is Own Anchor" and folder_create:
                continue
            if _given(attributes, attribute):
                record_not_applied(attributes, attribute, [
                    f"not applied: {attribute}: {template.command} is made from its technology type's template "
                    f"by a call that takes no anchor options"])
        parent = _guid(attributes, "Parent ID")
        if parent and _blank(_v(attributes, "Parent Relationship Type Name")):
            record_not_applied(attributes, "Parent ID", [
                "not applied: Parent ID: give Parent Relationship Type Name too; Egeria needs the relationship "
                "type to link the parent"])

    async def _update_from_type_specific_template(self, template: TypeSpecificTemplate, attributes: dict,
                                                  guid: Optional[str] = None) -> str:
        """Update a type-specific element from its technology type's catalog template, sending only the
        placeholders written with a value and the written properties no placeholder carries. guid is the element when
        a Create re-run already found it; otherwise it
        is found by GUID, Qualified Name or name, and an Update never creates one."""
        guid = guid or await self._find_generic_element(template, attributes)
        self._mark_found(guid)
        self._report_unsent_on_type_specific_update(template, attributes)
        values = update_placeholder_values(template, attributes)
        options = await self._update_options(template, attributes, guid, values)
        client = self.client.automated_curation
        template_guid = await client._async_get_template_guid_for_technology_type(template.technology_type)
        try:
            await client._async_update_element_from_template(guid, template_guid, values, **options)
        except PyegeriaException as err:
            raise ValueError(f"{template.command}: the {template.om_type} element is already in Egeria (GUID {guid}), "
                             f"and updating it from its {template.technology_type} template failed (the update "
                             f"route needs Egeria 6.4+): {err}. No second element was created.") from err
        self.parsed_output["guid"] = guid
        name = _v(attributes, template.name_attribute)
        if not _blank(name):
            update_element_dictionary(name, {"guid": guid, "display_name": name})
        logger.success(f"Updated {template.object_type} {guid} from template {template_guid} "
                       f"({', '.join(values) or 'no placeholders'})")
        return await self.render_result_markdown(guid)

    async def _find_generic_element(self, template: GenericTemplate, attributes: dict) -> str:
        """The GUID of the element an Update targets, from the most exact identifier written and only that one: GUID,
        else Qualified Name, else the name attribute (then the path, for the types that have one). A written GUID or
        Qualified Name that no element has is a mistake, so it never falls back to a name, which could belong to a
        different element. With a GUID, a written Qualified Name that no element has is only warned about: the
        element keeps its own. Raises ValueError, naming what was tried, when no element of the template's type is
        found, or when the GUID and Qualified Name written belong to different elements."""
        nothing_sent = f"Update never creates an element; use {template.command}. Nothing was sent to Egeria."
        guid_written = str(_v(attributes, "GUID") or "").strip()
        name_written = str(_v(attributes, "Qualified Name")).strip() if _given(attributes, "Qualified Name") else ""
        if not guid_written and not name_written:
            guid, tried = await self._lookup_generic_element(template, attributes)
            if guid:
                return guid
            for attribute in template.lookup_attributes:
                reason = self._why_undecided(attribute, str(_v(attributes, attribute) or "").strip())
                if reason:
                    raise ValueError(f"{template.update_command}: could not tell which element is meant ({reason}). "
                                     f"{nothing_sent}")
            if isinstance(template, TypeSpecificTemplate) and not tried:
                # The parser drops their name attributes from an Update (inUpdate false in the spec).
                usable = " or ".join(["its GUID", "Qualified Name", *template.extra_lookup])
                raise ValueError(f"{template.update_command}: {template.name_attribute} is not used to find the "
                                 f"element on an Update; give {usable}. {nothing_sent}")
            raise ValueError(f"{template.update_command}: no {template.om_type} element was found by "
                             f"{' or '.join(tried) or 'GUID, Qualified Name or ' + template.name_attribute}. "
                             f"{nothing_sent}")
        if guid_written:
            attribute, value = "GUID", guid_written
            guid = guid_written if is_guid_reference(guid_written) else None    # never a name written as a GUID
            element = await self.fetch_element(guid) if guid else None
            element = element if isinstance(element, dict) and element else None
        else:
            attribute, value = "Qualified Name", name_written
            guid, element = await self._resolve_and_read(name_written, template.om_type)
        kept = ((element or {}).get("properties") or {}).get("qualifiedName")
        if element is None or (not guid_written and kept != name_written):
            # The shared lookup also matches display names, so the element found must really have the name.
            reason = self._why_undecided(attribute, value)
            if reason:
                what = f"could not tell which element is meant ({reason})"
            elif element is None and guid:
                what = f"the {template.om_type} element with {attribute} '{value}' was not found, or could not be read"
            else:
                what = f"no {template.om_type} element has the {attribute} '{value}'"
            raise ValueError(f"{template.update_command}: {what}. The name is not tried instead, because it could "
                             f"belong to a different element. {nothing_sent}")
        if not self._is_of_type(element, template.om_type):
            raise ValueError(f"{template.update_command}: the element found by {attribute} '{value}' is a "
                             f"{element['elementHeader']['type'].get('typeName')}, not a {template.om_type}. Nothing "
                             f"was sent to Egeria.")
        self._found_qualified_name = kept
        if guid_written and name_written and kept != name_written:
            await self._refuse_if_anothers_name(template, guid_written, name_written)
            self._warn_kept_name(template, attributes)
        return guid

    async def _refuse_if_anothers_name(self, template: GenericTemplate, guid: str, name: str) -> None:
        """Raise ValueError when the Qualified Name written beside a GUID belongs to a different element, of any
        type, or when the lookup cannot tell."""
        owner, other = await self._resolve_and_read(name)
        wrong = None
        if owner:
            if not other:
                wrong = f"the Qualified Name '{name}' was found on element {owner}, which could not be read"
            elif owner != guid and (other.get("properties") or {}).get("qualifiedName") == name:
                wrong = f"the Qualified Name '{name}' belongs to a different element (GUID {owner})"
        else:
            reason = self._why_undecided("Qualified Name", name)
            wrong = f"could not tell whether another element has that name ({reason})" if reason else None
        if wrong:
            raise ValueError(f"{template.update_command}: the element with GUID '{guid}' has the qualified name "
                             f"'{self._found_qualified_name}', and {wrong}. Nothing was sent to Egeria; correct one "
                             f"of them, or leave one out.")

    async def _update_from_generic_template(self, template: GenericTemplate, attributes: dict,
                                            guid: Optional[str] = None) -> str:
        """Update an element from its generic asset template: send only the placeholders given a value, and the
        written properties no placeholder carries, after checking that the template is registered for its technology
        type (needs Egeria 6.4+). A merge update also sends back the element's own values that the template would
        reset, so it stops when the element cannot be read. guid is the element
        when a Create re-run already found it; otherwise it is found as Update finds it."""
        guid = guid or await self._find_generic_element(template, attributes)
        self._mark_found(guid)
        self._report_unsent_on_update(template, attributes)
        values = update_placeholder_values(template, attributes)
        options = await self._update_options(template, attributes, guid, values)
        await self.client.automated_curation._async_update_element_from_generic_template(
            template.technology_type, template.template_guid, guid, values, **options)
        self.parsed_output["guid"] = guid
        name = values.get("serverName" if template.group == "server" else "displayName")
        if name:
            update_element_dictionary(name, {"guid": guid, "display_name": name})
        logger.success(f"Updated {template.technology_type} Element {guid} from template {template.template_guid} "
                       f"({', '.join(values) or 'no placeholders'})")
        return await self.render_result_markdown(guid)

    async def _update_options(self, template, attributes: dict, guid: str, values: Dict[str, Any]) -> Dict[str, Any]:
        """The merge_update and properties arguments of an update from a generic or type-specific template: the
        written properties no placeholder carries and, on a merge update, the element's own values that the template
        would reset. Raises ValueError, so nothing is sent, when a merge update cannot read the element."""
        merge_update = _v(attributes, "Merge Update", True)
        if isinstance(merge_update, str):
            merge_update = merge_update.strip().lower() not in ("false", "no", "0")
        properties, _sent = written_properties(template, attributes)
        element = await self.fetch_element(guid)
        specific = isinstance(template, TypeSpecificTemplate)
        # The template's own map, which replaces the element's (without the address, with an empty one).
        address = values.get("serverNetworkAddress") if specific and template.keeps_server_address else None
        made = {"serverNetworkAddress": address} if address else {}
        if merge_update:
            if not (isinstance(element, dict) and element):
                raise ValueError(f"{template.update_command}: element {guid} could not be read, so this update could "
                                 f"overwrite values it should keep. Nothing was sent to Egeria; run it again.")
            would_reset = values_the_type_template_would_reset if specific else values_the_template_would_reset
            properties.update(would_reset(template, element.get("properties") or {}, properties, values))
        if "additionalProperties" in properties or (merge_update and specific and template.keeps_server_address):
            # Egeria replaces this map as a whole, so a merge update sends the stored keys too.
            stored = stored_additional_properties(element)
            written = properties.pop("additionalProperties", {})
            if not merge_update:
                written = {**made, **written}
                note = replace_note(stored, written)
                if note:
                    self._add_warning(note)
            elif stored is None:
                raise AdditionalPropertiesUnreadable(unreadable_message(f"element {guid}"))
            else:
                written = merge_additional_properties({**stored, **made}, written)
            if written != made:
                properties["additionalProperties"] = written
        options: Dict[str, Any] = {"merge_update": bool(merge_update)}
        if properties:
            options["properties"] = {"class": f"{template.om_type}Properties", **properties}
        return options
