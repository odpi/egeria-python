"""
This file contains general utility functions for processing Egeria Markdown
"""
import os
import sys
import io
import copy
import argparse
from typing import Optional, List
from collections import defaultdict
from loguru import logger
from rich import print
from rich.console import Console

from md_processing.md_processing_utils import md_processing_constants
from md_processing.md_processing_utils.md_processing_constants import (load_commands,
                                                                       add_default_link_attributes,
                                                                       add_default_upsert_attributes)

from pyegeria import settings, ServerClient, EgeriaTech
from pyegeria.core.config import get_app_config


# Load application configuration
config = get_app_config()
env = config.Environment
user_profile = config.User_Profile

EGERIA_WIDTH = settings.Environment.egeria_width
EGERIA_ROOT_PATH = env.pyegeria_root
EGERIA_INBOX_PATH = env.egeria_inbox

console = Console(width=EGERIA_WIDTH)

debug_level = config.Debug.debug_mode

# ---------------------------------------------------------------------------
# Level ordering and visibility
# ---------------------------------------------------------------------------

LEVEL_ORDER = ["Common", "Domain", "Basic", "Advanced", "Expert", "Invisible"]

# ---------------------------------------------------------------------------
# Relationship-only Update commands must not get the generic Referenceable
# upsert attributes (GUID, Qualified Name, Status, Category, ...) injected --
# they update a relationship's own properties by its own GUID, not a
# Referenceable element's. Confirmed 2026-09-16: the prior `command_verb in
# ["Create", "Update"]` gate here matched every "Update" command regardless
# of target, which is a different (broader) signal than compact_loader.py's
# actual runtime gate (`spec.get("upsert")` -- that flag means "does this
# command's Create variant auto-generate an Update synonym", not "does it
# target a Referenceable element", so it can't be reused here either: ~50
# legitimate element Create commands have upsert=False and still need these
# defaults). The processor's own `supports_target_element_lookup()` override
# (see AsyncBaseCommandProcessor and its relationship-only subclass
# overrides -- LineageLinkProcessor, GovernanceLinkProcessor, etc.) is the
# actual runtime source of truth for this distinction, so this generator
# reads it directly from the registered dispatcher rather than re-deriving
# a second, possibly-diverging heuristic from the compact spec.
_dispatcher_processors: Optional[dict] = None


def _get_dispatcher_processors() -> dict:
    global _dispatcher_processors
    if _dispatcher_processors is None:
        from md_processing.dr_egeria import setup_dispatcher
        # No live calls happen at registration time -- a dummy client is fine,
        # this dispatcher is only ever used here to inspect registered classes.
        _dispatcher_processors = setup_dispatcher(None).processors
    return _dispatcher_processors


def _update_targets_referenceable_element(command_name: str) -> bool:
    """True unless the command's registered processor declares itself
    relationship-only via `supports_target_element_lookup() -> False`.
    Defaults to True (preserve prior behaviour) if the command isn't
    registered or the check can't be made -- never silently strips an
    element command's attributes."""
    try:
        processor_cls = _get_dispatcher_processors().get(command_name)
        if processor_cls is None or "supports_target_element_lookup" not in vars(processor_cls):
            return True
        return bool(processor_cls.supports_target_element_lookup(None))
    except Exception as e:
        logger.warning(f"Could not determine target-element support for '{command_name}': {e}")
        return True


def _level_visible(attr_level: str, usage_level: str = "Advanced") -> bool:
    """Return True if attr_level should be rendered at the given usage_level ceiling.

    'Invisible' is never rendered in templates.
    'Expert' and 'Advanced' are only rendered when usage_level is 'Advanced'.
    """
    attr_level = (attr_level or "Basic").strip()
    if attr_level == "Invisible":
        return False

    # User's definition:
    # Basic usage: Common, Domain, Basic
    # Advanced usage: Common, Domain, Basic, Advanced, Expert
    if usage_level == "Basic":
        return attr_level in ("Common", "Domain", "Basic")

    # Advanced usage level (or any other) defaults to everything except Invisible
    return True

load_commands('commands.json')

log_format = "D {time} | {level} | {function} | {line} | {message} | {extra}"
logger.remove()
logger.add(sys.stderr, level="INFO", format=log_format, colorize=True)
full_file_path = os.path.join(EGERIA_ROOT_PATH, EGERIA_INBOX_PATH, "data_designer_debug.log")
# logger.add(full_file_path, rotation="1 day", retention="1 week", compression="zip", level="TRACE", format=log_format,
#            colorize=True)
logger.add("debug_log", rotation="1 day", retention="1 week", compression="zip", level="TRACE", format=log_format,
           colorize=True)


# ---------------------------------------------------------------------------
# Attribute block writer (shared by file output and console output)
# ---------------------------------------------------------------------------

NOT_READ_NO_CONNECTION = "valid values not read (no Egeria connection)"


def _join_server_values(valid_elements: list) -> str:
    """The preferred values the server lists, sorted: the server's own order differs between servers
    and runs, which made every regeneration rewrite the templates (PY-51)."""
    values = [el.get("preferredValue") for el in valid_elements if el.get("preferredValue")]
    return "; ".join(sorted(values, key=lambda v: (v.lower(), v)))


def _resolve_valid_values(value: dict, client: Optional[ServerClient]) -> tuple:
    """The valid values and dynamic default for one attribute: the spec's own list, else the server's.

    An attribute that is looked up (it has a property_name and no values of its own) and cannot be, because there is
    no connection or the lookup failed, gets a marker saying so instead of silently losing the line (PY-52).
    The marker keeps refresh_specs usable offline, and the difference shows up in the diff.
    """
    valid_values = value.get("valid_values") or ""
    prop_name = value.get("property_name")
    dynamic_default = None
    if not prop_name:
        return valid_values, dynamic_default
    if client is None:
        return (valid_values or NOT_READ_NO_CONNECTION), dynamic_default
    try:
        valid_elements = client.get_valid_metadata_values(prop_name)
    except Exception as exc:
        return (valid_values or f"valid values not read (Egeria lookup failed: {type(exc).__name__})"), dynamic_default
    if valid_elements:
        if not valid_values:
            valid_values = _join_server_values(valid_elements)
        for el in valid_elements:
            if el.get("additionalProperties", {}).get("isDefaultValue") == "true":
                dynamic_default = el.get("preferredValue")
                break
    return valid_values, dynamic_default


def _write_attr_block(out: io.StringIO, key: str, value: dict, client: Optional[ServerClient] = None) -> None:
    """Write a single ### attribute block into the StringIO buffer."""
    out.write(f"\n### {key}\n")
    out.write(f">\t**Input Required**: {value.get('input_required', 'false')}\n\n")
    
    attr_type = value.get("data_type") or value.get("style") or ""
    if attr_type:
        out.write(f">\t**Attribute Type**: {attr_type}\n\n")
        
    out.write(f">\t**Description**: {value.get('description', '')}\n\n")

    labels = value.get("attr_labels") or ""
    if labels.strip():
        out.write(f">\t**Alternative Labels**: {labels}\n\n")

    valid_values, dynamic_default = _resolve_valid_values(value, client)

    if isinstance(valid_values, str):
        vv = valid_values.strip()
    elif isinstance(valid_values, list):
        vv = ",".join(valid_values)
    else:
        vv = valid_values

    if vv:
        out.write(f">\t**Valid Values**: {vv}\n\n")

    default_value = value.get("default_value") or dynamic_default or ""
    if str(default_value).strip():
        out.write(f">\t**Default Value**: {default_value}\n\n")

    if attr_type and attr_type.strip().lower() in ("dictionary", "keyvalue", "named dict"):
        out.write(">\t| Parameter Name | Parameter Value |\n")
        out.write(">\t|---|---|\n")
        out.write(">\t| example_key | example_value |\n\n")


def _print_attr(key: str, value: dict, client: Optional[ServerClient] = None) -> None:
    """Mirror of _write_attr_block for console output."""
    print(f"\n### {key}")
    print(f">\tInput Required: {value.get('input_required', 'false')}")
    
    attr_type = value.get("data_type") or value.get("style") or ""
    if attr_type:
        print(f">\tAttribute Type: {attr_type}")
        
    print(f">\tDescription: {value.get('description', '')}")
    labels = value.get("attr_labels") or ""
    if labels.strip():
        print(f">\tAlternative Labels: {labels}")
        
    valid_values, dynamic_default = _resolve_valid_values(value, client)

    if isinstance(valid_values, str):
        vv = valid_values.strip()
    elif isinstance(valid_values, list):
        vv = ",".join(valid_values)
    else:
        vv = valid_values

    if vv:
        print(f">\tValid Values: {vv}")

    default_value = value.get("default_value") or dynamic_default or ""
    if str(default_value).strip():
        print(f">\tDefault Value: {default_value}")

    if attr_type and attr_type.strip().lower() in ("dictionary", "keyvalue", "named dict"):
        print(">\t| Parameter Name | Parameter Value |")
        print(">\t|---|---|")
        print(">\t| example_key | example_value |\n")


@logger.catch
def main():
    """Generate markdown command templates organised by family.

    Each command file is structured as:

        ## <Command Name>
        > <description>

        ## Required
        ### <attr>  ...   (input_required=true, any visible level)

        ## Common Properties
        ### <attr>  ...   (level=Common, optional)

        ## <DisplayName> Properties
        ### <attr>  ...   (level=Domain, optional; heading uses command display_name)

        ## Additional Properties
        ### <attr>  ...   (level=Basic, optional)

        ## Advanced Properties
        ### <attr>  ...   (level=Advanced, optional)

    Sections with no attributes are omitted entirely.
    Link commands only ever produce Required and Advanced sections from defaults;
    their Domain section is populated once Tinderbox re-exports level=Domain on
    command-specific attributes.
    """
    parser = argparse.ArgumentParser(description="Generate markdown command templates organised by family.")
    parser.add_argument("--usage-level", dest="usage_level", choices=["Basic", "Advanced"], default=None,
                        help="Egeria usage level (Basic or Advanced)")
    parser.add_argument("--advanced", action="store_true", default=False, help="Enable advanced level attributes (deprecated: use --usage-level)")
    parser.add_argument("--family", type=str, default=None, help="Generate for a specific family")
    parser.add_argument("--server", default=env.egeria_view_server, help="Egeria view server name")
    parser.add_argument("--url", default=env.egeria_view_server_url, help="Egeria platform URL")
    parser.add_argument("--userid", default=user_profile.user_name, help="Egeria user ID")
    parser.add_argument("--pass", dest="user_pass", default=user_profile.user_pwd, help="Egeria user password")
    args = parser.parse_args()

    client = None
    if args.url:
        try:
            client = ServerClient(args.server, args.url, user_id=args.userid)
            client.create_egeria_bearer_token(args.userid, args.user_pass)
            logger.info(f"Connected to Egeria at {args.url} for dynamic valid values")
        except Exception as e:
            client = None  # PY-52: a client whose sign-in failed reads no values; the templates say so
            logger.warning(f"Could not connect to Egeria: {e}. Falling back to static values.")

    commands = md_processing_constants.COMMAND_DEFINITIONS.get("Command Specifications", {})

    # Determine usage level
    usage_level = args.usage_level
    if not usage_level:
        usage_level = "Advanced" if args.advanced else (os.environ.get("EGERIA_USAGE_LEVEL") or user_profile.egeria_usage_level or "Advanced")
    
    # Create base output directory if it doesn't exist
    usage_folder = usage_level.lower()
    base_output_dir = os.path.join(EGERIA_ROOT_PATH, "templates", usage_folder)
    os.makedirs(base_output_dir, exist_ok=True)

    # -----------------------------------------------------------------------
    # Group commands by family — include any command with a visible level
    # -----------------------------------------------------------------------
    families: dict[str, list[str]] = {}
    for command, values in commands.items():
        if command == "exported":
            continue
        cmd_level = values.get("level", "")
        if not _level_visible(cmd_level, usage_level=usage_level):
            continue
        family = values.get("family", "Other")

        if args.family and family != args.family:
            continue

        families.setdefault(family, []).append(command)

    # -----------------------------------------------------------------------
    # Process each family
    # -----------------------------------------------------------------------
    for family, command_list in sorted(families.items()):

        family_dir = os.path.join(base_output_dir, family)
        os.makedirs(family_dir, exist_ok=True)
        print(f"\n## Family: {family}\n")

        # Remove stale template files for commands no longer in this family
        # (e.g. a command was removed or renamed upstream) -- otherwise they
        # linger indefinitely since this loop only ever writes, never deletes.
        expected_filenames = {
            command.replace(" ", "_").replace(":", "").replace("/", "_") + ".md"
            for command in command_list
        }
        for existing_file in os.listdir(family_dir):
            if existing_file.endswith(".md") and existing_file not in expected_filenames:
                stale_path = os.path.join(family_dir, existing_file)
                os.remove(stale_path)
                logger.info(f"Removed stale template for a no-longer-existing command: {stale_path}")

        for command in sorted(command_list):
            values = commands[command]
            command_description = values.get("description", "")
            command_verb        = values.get("verb", "")
            # display_name drives the Domain section heading, e.g. "Data Field Properties"
            display_name        = values.get("display_name") or command
            alternate_names_raw = values.get("alternate_names")
            if isinstance(alternate_names_raw, list):
                alternate_names = ", ".join(alternate_names_raw)
            else:
                alternate_names = alternate_names_raw or ""

            # Build full attribute list (command-specific + injected defaults)
            distinguished_attributes = values['Attributes']
            alternate_names = values.get("alternate_names") or ""

            from md_processing.md_processing_utils.md_processing_constants import LINK_VERBS
            if command_verb in LINK_VERBS:
                attributes = add_default_link_attributes(copy.deepcopy(distinguished_attributes))
            elif command_verb == "Create" or (command_verb == "Update" and _update_targets_referenceable_element(command)):
                # Create always targets a Referenceable element in this codebase (confirmed);
                # Update only sometimes does -- see _update_targets_referenceable_element.
                attributes = add_default_upsert_attributes(copy.deepcopy(distinguished_attributes))
            else:
                attributes = copy.deepcopy(distinguished_attributes)

            # -----------------------------------------------------------
            # Bucket attributes into sections.
            # Required attrs (input_required=True) are pulled out first
            # regardless of their level, then optional attrs are grouped
            # by level.  Within each bucket, order follows the attribute
            # list so Tinderbox export ordering is preserved.
            #
            # required_keys prevents an attr appearing in both Required
            # and a level section when input_required=True and the attr
            # also has a Common/Domain level set.
            # -----------------------------------------------------------
            required_attrs: list[tuple[str, dict]] = []
            sectioned_attrs: dict[str, list[tuple[str, dict]]] = defaultdict(list)
            required_keys: set[str] = set()

            for attribute in attributes:
                if "name" in attribute:
                    key = attribute["name"]
                    value = attribute
                else:
                    # Fallback for old single-key dict structure
                    if not attribute:
                        continue
                    key, value = list(attribute.items())[0]

                attr_level = (value.get("level") or "Basic").strip()

                # A required attribute is always shown: without it, a filled-in basic template can't run.
                if not value.get("input_required") and not _level_visible(attr_level, usage_level=usage_level):
                    continue

                if value.get("input_required", False) is True:
                    if key not in required_keys:
                        required_attrs.append((key, value))
                        required_keys.add(key)
                else:
                    sectioned_attrs[attr_level].append((key, value))

            # -----------------------------------------------------------
            # Build the output buffer
            # -----------------------------------------------------------
            command_output = io.StringIO()
            command_output.write("___\n\n")
            command_output.write(f"## {command}\n")
            if command_description:
                command_output.write(f"> {command_description}\n")
            if alternate_names:
                command_output.write(f">\n>\t**Alternative Names**: {alternate_names}\n")

            print(f"\n## {command}")
            if command_description:
                print(f"> {command_description}")
            if alternate_names:
                print(f">\n>\t**Alternative Names**: {alternate_names}")

            # Section order and labels.
            # The Domain section heading is personalised with display_name.
            section_plan = [
                ("_required_", "Required",                   required_attrs),
                ("Domain",     f"{display_name} Properties", sectioned_attrs.get("Domain",   [])),
                ("Common",     "Common Properties",          sectioned_attrs.get("Common",   [])),
                ("Basic",      "Additional Properties",      sectioned_attrs.get("Basic",    [])),
                ("Advanced",   "Advanced Properties",        sectioned_attrs.get("Advanced", [])),
            ]

            for _level_key, section_title, attr_list in section_plan:
                if not attr_list:
                    continue   # omit empty sections entirely

                # command_output.write(f"\n## {section_title}\n")
                # print(f"\n## {section_title}")

                for key, value in attr_list:
                    _write_attr_block(command_output, key, value, client=client)
                    _print_attr(key, value, client=client)

            command_output.write("\n___\n")

            # -----------------------------------------------------------
            # Save to file
            # -----------------------------------------------------------
            command_filename = command.replace(" ", "_").replace(":", "").replace("/", "_")
            command_file_path = os.path.join(family_dir, f"{command_filename}.md")

            with open(command_file_path, 'w') as f:
                f.write(command_output.getvalue())

            logger.info(f"Saved command documentation to {command_file_path}")
            print("\n___\n")

    # Remove stale family directories left over from a family being renamed
    # or removed entirely upstream. Only safe to do on a full run -- a
    # --family-scoped run only knows about the one family it was asked to
    # generate, so it can't tell a genuinely-removed family from one that
    # was simply out of scope for this invocation.
    if not args.family and os.path.isdir(base_output_dir):
        for existing_dir in os.listdir(base_output_dir):
            existing_dir_path = os.path.join(base_output_dir, existing_dir)
            if os.path.isdir(existing_dir_path) and existing_dir not in families:
                import shutil
                shutil.rmtree(existing_dir_path)
                logger.info(f"Removed stale family template directory: {existing_dir_path}")


#

if __name__ == "__main__":
    main()