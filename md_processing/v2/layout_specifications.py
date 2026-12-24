# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Dr.Egeria commands for folder layout specifications (Egeria model 0583).

From model 0583 a layout is a DataFolderLayoutSpecification: path segments (PathSegmentSpecification) joined by
Allowed, Required and Unchecked folder rules, with name tokens, data fields and content structures, bound to folders
through a LayoutStandardRule (DataFolderLayoutDefinition). Egeria's folder survey checks a folder against that
specification. A layout written the template way (a DirectorySchemaType with PathSegmentAttributes) is no longer
checked, so on a platform with 0583 the template commands in directory_layouts.py are refused and name
**Publish Layout Specification** instead.

- **Publish Layout Specification** (Schema Maker): a layout profile (a shipped profile id, or a path to a profile
  YAML file) through pyegeria.layout.specification.profile_to_specification and
  pyegeria.layout.publish.async_publish_specification. An optional Layout Standard Rule (GUID or qualified name)
  binds the specification to the rule. Running it again finds and updates what is there and never makes a second
  copy; the result says what was created, updated and left unchanged, which path segments the profile no longer has
  (listed, not deleted), and what the profile has that Egeria cannot check. A profile that extends another needs that
  base published first.
- **View Layout Specification** (Schema Maker): a published specification, by qualified name or GUID, or by Layout
  Profile and Profile Version, read with pyegeria.core.directory_layout.async_read_specification. Read only.

Both ask first whether the platform has the specification model (pyegeria.core.egeria_layout_gate); on one without
it they fail with words and nothing is sent.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from pyegeria.core import egeria_layout_names as names
from pyegeria.core.directory_layout import (async_find_specification, async_guid_by_qualified_name,
                                            async_read_specification, async_related, async_retrieve, element_guid, element_properties, element_type, is_type)
from pyegeria.core.egeria_layout_gate import PUBLISH_SPECIFICATION_COMMAND, async_require_specification_types
from pyegeria.layout.profiles import SHIPPED_DIR, ProfileError, load_profile
from pyegeria.layout.publish import async_publish_specification
from pyegeria.layout.specification import profile_to_specification, specification_qualified_name
from md_processing.v2.processors import AsyncBaseCommandProcessor

LAYOUT_PROFILE = "Layout Profile"
LAYOUT_STANDARD_RULE = "Layout Standard Rule"
LAYOUT_SPECIFICATION = "Layout Specification"
PROFILE_VERSION = "Profile Version"
LAYOUT_STANDARD_RULE_TYPE = "LayoutStandardRule"

PUBLISH_COMMAND = PUBLISH_SPECIFICATION_COMMAND      # the name the template commands' refusal gives
VIEW_COMMAND = "View Layout Specification"


def _text(attributes: Dict[str, Any], name: str) -> Optional[str]:
    v = (attributes.get(name) or {}).get("value")
    if v in (None, "", [], {}):
        return None
    return str(v).strip() or None


_GUID = re.compile(r"^(?:[A-Za-z]\w*-)?[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def _looks_like_guid(text: str) -> bool:
    """A GUID (8-4-4-4-12 hex), with or without Egeria's ``<TypeName>-`` prefix."""
    return bool(_GUID.match(text))


def load_profile_documents(name_or_path: str) -> Tuple[dict, Dict[str, dict]]:
    """The profile as parsed YAML, and every profile it extends (by id), for profile_to_specification.

    `name_or_path` is the id of a profile shipped with pyegeria or a path to a ``.yaml``/``.yml`` file. The profile is
    first loaded and checked by pyegeria.layout.profiles.load_profile (an id is looked up only among the shipped
    profiles); a base it extends is read from the profile's own folder, then from the shipped profiles. Raises
    ValueError, in words, when it cannot be read. The words never quote the file's content."""
    given = str(name_or_path).strip()
    path = Path(given).expanduser()
    is_path = path.suffix in (".yaml", ".yml")
    try:
        load_profile(path if is_path else given)
    except (ProfileError, OSError, ValueError) as exc:
        raise ValueError(f"{LAYOUT_PROFILE} {given!r} could not be loaded: {str(exc).splitlines()[0]}") from None
    main_file = path if is_path else SHIPPED_DIR / f"{given}.yaml"
    folders = [main_file.parent] + ([SHIPPED_DIR] if main_file.parent.resolve() != SHIPPED_DIR else [])

    def read(file: Path) -> dict:
        doc = yaml.safe_load(file.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            raise ValueError(f"{LAYOUT_PROFILE} {given!r}: {file.name} is not a profile document.")
        return doc

    profile = read(main_file)
    extended: Dict[str, dict] = {}
    pending = list(profile.get("extends") or [])
    while pending:
        base = str(pending.pop(0))
        if base in extended:
            continue
        found = next((d / f"{base}.yaml" for d in folders if (d / f"{base}.yaml").is_file()), None)
        if found is None:
            raise ValueError(f"{LAYOUT_PROFILE} {given!r} extends {base}, which is in neither the profile's folder "
                             f"nor the shipped profiles.")
        extended[base] = read(found)
        pending.extend(extended[base].get("extends") or [])
    return profile, extended


def _gap_sections(translation) -> List[str]:
    """What the profile has that Egeria does not check (not_carried), and the folders where Egeria checks only the
    requirements and does not judge anything else found there (not_judged), in plain words."""
    out = ["", "## What Egeria does not check for this profile\n"]
    out += [f"- {n['item']}: {n['what']} (gap {n['gap']})" for n in translation.not_carried] \
        or ["- Nothing: every rule of the profile is carried."]
    if translation.read_as_files:
        out += ["", "## Required names checked as files\n",
                "The profile doesn't say whether these are files or folders. For a folder, add a `path_grammar` item for it.\n"]
        out += [f"- `{n['name']}` ({n['item']})" for n in translation.read_as_files]
    out += ["", "## Folders where only the requirements are checked\n"]
    out += [f"- `{folder}`: Egeria reports a missing required entry there, but not an entry the profile does not "
            f"allow." for folder in translation.not_judged] or ["- None: every folder's allowed entries are checked."]
    return out


class LayoutSpecificationProcessor(AsyncBaseCommandProcessor):
    """Publish Layout Specification and View Layout Specification. No target element lookup: the specification is
    found by its qualified name, as the publisher finds it."""

    def supports_target_element_lookup(self) -> bool:
        return False

    async def fetch_as_is(self) -> Optional[Dict[str, Any]]:
        return None

    def _client(self) -> Any:
        """A client for the Data Designer and Classification Explorer requests: the data_designer subclient of
        EgeriaTech (a ServerClient with the bearer token), or the client itself."""
        return getattr(self.client, "data_designer", None) or self.client

    async def apply_changes(self) -> str:
        attributes = self.parsed_output["attributes"]
        if self.command.verb == "Publish":
            return await self._publish(attributes)
        return await self._view(attributes)

    # Publish ----------------------------------------------------------------------------------------------------

    async def _rule_guid(self, client: Any, rule: Optional[str]) -> Optional[str]:
        if rule is None:
            return None
        guid = rule if _looks_like_guid(rule) else await async_guid_by_qualified_name(client, rule, PUBLISH_COMMAND)
        if guid is None:
            raise ValueError(f"{PUBLISH_COMMAND}: no element is named {rule!r}; give the {LAYOUT_STANDARD_RULE}'s "
                             f"GUID or qualified name. Nothing was published.")
        element = await async_retrieve(client, names.ELEMENT_BY_GUID, graph_query_depth=0, elementGUID=guid)
        if element is None or not is_type(element, LAYOUT_STANDARD_RULE_TYPE):
            found = element_type(element) if element else "nothing Egeria could read"
            raise ValueError(f"{PUBLISH_COMMAND}: {rule} is {found}, not a {LAYOUT_STANDARD_RULE_TYPE}. Nothing "
                             f"was published.")
        return element_guid(element) or guid

    async def _bases(self, client: Any, translation, extended: Dict[str, dict]) -> Dict[str, str]:
        bases: Dict[str, str] = {}
        for base in translation.extends:
            version = str((extended.get(base) or {}).get("version") or "")
            qn = specification_qualified_name(base, version)
            guid = await async_find_specification(client, qn)
            if guid is None:
                raise ValueError(f"{PUBLISH_COMMAND}: {translation.profile_id} extends {base}, whose specification "
                                 f"{qn} is not published. Publish {base} first. Nothing was published.")
            bases[base] = guid
        return bases

    async def _publish(self, attributes: Dict[str, Any]) -> str:
        profile_name = _text(attributes, LAYOUT_PROFILE)
        if profile_name is None:
            raise ValueError(f"{PUBLISH_COMMAND} needs a {LAYOUT_PROFILE}: a shipped profile id or a profile file.")
        client = self._client()
        await async_require_specification_types(client, PUBLISH_COMMAND)
        profile, extended = load_profile_documents(profile_name)
        translation = profile_to_specification(profile, extended)
        rule_guid = await self._rule_guid(client, _text(attributes, LAYOUT_STANDARD_RULE))
        bases = await self._bases(client, translation, extended)
        result = await async_publish_specification(client, translation, rule_guid=rule_guid, bases=bases)
        self.last_body = {"profile": translation.profile_id, "version": translation.version, "rule": rule_guid}
        writes = result.created + result.updated + result.linked + result.relinked + result.detached
        out = [f"\n# Layout Specification {result.qualified_name}\n",
               f"- **Profile**: {translation.profile_id}",
               f"- **Version**: {translation.version}",
               f"- **GUID**: {result.specification_guid}",
               f"- **Layout Standard Rule**: {rule_guid or 'none given (not bound to a rule)'}",
               "",
               "## What this run did\n",
               f"- Elements: {result.created} created, {result.updated} updated, {result.unchanged} unchanged",
               f"- Links: {result.linked} made, {result.relinked} changed, {result.kept} kept, "
               f"{result.detached} removed",
               ("- Nothing was written: Egeria already held this specification as the profile describes it."
                if writes == 0 else f"- {writes} change(s) written to Egeria."),
               ]
        if result.stale:
            out += ["", "## Path segments the profile no longer has (left in place, not deleted)\n"]
            out += [f"- {qn}" for qn in result.stale]
        out += _gap_sections(translation)
        return "\n".join(out) + "\n"

    # View -------------------------------------------------------------------------------------------------------

    async def _view(self, attributes: Dict[str, Any]) -> str:
        client = self._client()
        await async_require_specification_types(client, VIEW_COMMAND)
        given = _text(attributes, LAYOUT_SPECIFICATION)
        profile_name = _text(attributes, LAYOUT_PROFILE)
        if given is None and profile_name is None:
            raise ValueError(f"{VIEW_COMMAND} needs a {LAYOUT_SPECIFICATION} (qualified name or GUID), or a "
                             f"{LAYOUT_PROFILE} (with a {PROFILE_VERSION}, or the version in its file).")
        if given is not None:
            qn = given
            guid = given if _looks_like_guid(given) else await async_find_specification(client, given)
        else:
            version = _text(attributes, PROFILE_VERSION)
            if version is None:
                profile, _ = load_profile_documents(profile_name)
                profile_id, version = str(profile.get("profile_id")), str(profile.get("version"))
            else:
                profile_id = Path(profile_name).stem if Path(profile_name).suffix in (".yaml", ".yml") \
                    else profile_name
            qn = specification_qualified_name(profile_id, version)
            guid = await async_find_specification(client, qn)
        found = await async_read_specification(client, guid) if guid else None
        if found is None:
            return (f"\n# Layout Specification {qn}\n\nNo folder layout specification is published under that name. "
                    f"Folders bound to it are not checked against any layout.\n")
        rules = await async_related(client, found["specification"]["guid"], names.DATA_FOLDER_LAYOUT_DEFINITION,
                                    start_at_end=2)
        return specification_markdown(found, [r for r in rules if is_type(r, LAYOUT_STANDARD_RULE_TYPE)])


def specification_markdown(found: dict, rules: List[dict]) -> str:
    """A specification read back (async_read_specification) as markdown: its properties, the rules it is bound to,
    the path segments, the folder rules and the name tokens, then the whole graph as JSON."""
    spec = found.get("specification") or {}
    out = [f"\n# Layout Specification {spec.get(names.QUALIFIED_NAME) or spec.get('guid')}\n"]
    out += [f"- **{k}**: {v}" for k, v in spec.items()]
    out.append("\n## Bound to\n")
    if rules:
        out += [f"- {element_properties(r).get(names.QUALIFIED_NAME) or element_guid(r)} ({element_guid(r)})"
                for r in rules]
    else:
        out.append("No LayoutStandardRule is bound to this specification, so no folder is checked against it.")
    out.append("\n## Path segments\n")
    if found.get("segments"):
        out.append("| Segment | Version |\n|---|---|")
        out += [f"| `{s['key']}` | {s.get(names.VERSION_IDENTIFIER, '')} |" for s in found["segments"]]
    else:
        out.append("None.")
    out.append("\n## Folder rules\n")
    if found.get("rules"):
        out.append("| Folder | Rule | Segment |\n|---|---|---|")
        out += [f"| `{r['folder']}` | {r['kind']} | `{r['segment']}` |" for r in found["rules"]]
    else:
        out.append("None.")
    out.append("\n## Name tokens\n")
    if found.get("tokens"):
        out.append("| Segment | Token | Position | Field |\n|---|---|---|---|")
        out += [f"| `{t['segment']}` | {t.get(names.TOKEN_NAME, '')} | {t.get(names.POSITION, '')} | {t['field']} |"
                for t in found["tokens"]]
    else:
        out.append("None.")
    if found.get("extends"):
        out.append("\n## Extends\n")
        out += [f"- {b}" for b in found["extends"]]
    out.append("\n## Specification\n")
    out.append("```json\n" + json.dumps(found, indent=2, default=str) + "\n```\n")
    return "\n".join(out)


def register_layout_specification_processors(reg) -> List[str]:
    """Register the specification commands; returns their names."""
    for name in (PUBLISH_COMMAND, VIEW_COMMAND):
        reg(name, LayoutSpecificationProcessor)
    return [PUBLISH_COMMAND, VIEW_COMMAND]
