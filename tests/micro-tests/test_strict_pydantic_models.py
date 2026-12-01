# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""pyegeria's pydantic *Properties models under Egeria's strict property validation (298e4ec1).

Egeria rejects a property its class doesn't declare with OPEN-METADATA-400-028, even when the value is null. The
collection-manager helpers that build a body from display_name etc. embed one of these models, so every model field
Egeria doesn't declare reached Egeria as a null and the call failed. These tests check the bytes the helpers send, and
that every model only declares what its Egeria class reads (md_processing/.../properties_class_fields.py, Egeria
35dd41699b). No server is needed.
"""
import importlib
import inspect
import json
import pkgutil
import typing
from datetime import datetime

import pytest
from pydantic import BaseModel

import pyegeria
from md_processing.md_processing_utils.properties_class_fields import PROPERTIES_CLASS_FIELDS

# The collection-manager helpers that build `properties` from a pydantic model when no body is given.
BUILDERS = [
    ("_async_create_collection", "CollectionProperties"),
    ("_async_create_data_spec_collection", "DataSpecProperties"),
    ("_async_create_report_type_collection", "ReportTypeProperties"),
    ("_async_create_report_spec", "ReportSpecProperties"),
    ("_async_create_question_spec_folder", "CollectionFolderProperties"),
    ("_async_create_data_dictionary_collection", "DataDictionaryProperties"),
    ("_async_create_skill_set_collection", "SkillSetProperties"),
    ("_async_create_reference_list_collection", "ReferenceListProperties"),
]


def _sent_properties(method_name: str) -> dict:
    """Call the helper with only display_name/description and return the `properties` object it puts on the wire."""
    from pyegeria.omvs.collection_manager import CollectionManager
    sent = []
    cm = CollectionManager.__new__(CollectionManager)
    cm.collection_command_root = "https://egeria.example/servers/v/api/open-metadata/collection-manager/collections"
    cm.__create_qualified_name__ = lambda prefix, name, *a, **k: f"{prefix}::{name}"

    class _Response:
        def json(self):
            return {"guid": "new-guid"}

    async def make_request(method, url, payload=None, *args, **kwargs):
        sent.append(json.loads(payload) if isinstance(payload, str) else payload)
        return _Response()

    cm._async_make_request = make_request
    import asyncio
    asyncio.run(getattr(cm, method_name)(display_name="W0 probe", description="strict check"))
    assert sent, f"{method_name} sent nothing"
    return sent[-1]["properties"]


@pytest.mark.parametrize("method_name, cls", BUILDERS)
def test_builder_sends_only_keys_its_class_reads(method_name, cls):
    props = _sent_properties(method_name)
    assert props["class"] == cls
    unread = set(props) - {"class"} - set(PROPERTIES_CLASS_FIELDS[cls][1])
    assert not unread, f"{method_name} sends {sorted(unread)}, which {cls} doesn't declare (a 400 on Egeria 6.4)"
    assert None not in props.values(), f"{method_name} sends nulls: {sorted(k for k, v in props.items() if v is None)}"


def test_create_collection_sends_exactly_the_given_values():
    """The W0 finding: create_collection(display_name=...) sent `usage: null` and Egeria 6.4 answered 400-028."""
    props = _sent_properties("_async_create_collection")
    assert set(props) == {"class", "qualifiedName", "displayName", "description", "typeName"}


# ---------------------------------------------------------------- renamed fields keep their old input names

def _model(path):
    mod, name = path.rsplit(".", 1)
    return getattr(importlib.import_module(mod), name)


RENAMES = [
    ("pyegeria.omvs.collection_manager.AgreementProperties", "user_defined_status", "userDefinedContentStatus", "s"),
    ("pyegeria.omvs.collection_manager.DigitalSubscriptionProperties", "userDefinedStatus", "userDefinedContentStatus", "s"),
    ("pyegeria.omvs.collection_manager.DigitalProductProperties", "user_defined_status", "userDefinedContentStatus", "s"),
    ("pyegeria.omvs.collection_manager.DigitalProductProperties", "withdrawal_date", "withdrawDate", datetime(2027, 1, 1)),
    ("pyegeria.omvs.collection_manager.DigitalProductFamilyProperties", "withdrawalDate", "withdrawDate", datetime(2027, 1, 1)),
    ("pyegeria.omvs.glossary_manager.GlossaryTermProperties", "user_defined_status", "userDefinedContentStatus", "s"),
    ("pyegeria.omvs.governance_officer.GovernanceDefinitionProperties", "userDefinedStatus", "userDefinedContentStatus", "s"),
    ("pyegeria.omvs.schema_maker.SchemaAttributeProperties", "is_ordered_values", "orderedValues", True),
    ("pyegeria.omvs.schema_maker.SchemaTypeProperties", "namespace", "namespacePath", "ns"),
    ("pyegeria.models.models.ConnectorTypeProperties", "supportedAssetType", "supportedAssetTypeName", "DataSet"),
]


@pytest.mark.parametrize("path, old, new, value", RENAMES)
def test_old_input_name_reaches_the_egeria_property(path, old, new, value):
    model = _model(path)
    cls = typing.get_args(model.model_fields["class_"].annotation)[0]
    out = model.model_validate({"class": cls, "qualifiedName": "q", "displayName": "d", old: value}).model_dump(
        exclude_none=True, by_alias=True)
    assert new in out and old not in out
    assert new in PROPERTIES_CLASS_FIELDS[cls][1]


# ---------------------------------------------------------------- guard: models declare only what Egeria reads

# Request bodies whose `class` is an "other"-kind (search/option) class: 298e4ec1 validates Entity-, Classification- and
# RelationshipProperties only, so these keys can't be a 400. Egeria ignores them.
ALLOWED = {
    "FindPropertyNamesRequestBody": {"externalSourceGUID": "search body (FindPropertyNamesProperties, kind other)",
                                     "externalSourceName": "search body (FindPropertyNamesProperties, kind other)"},
    "LevelIdentifierQueryBody": {"externalSourceGUID": "search body (LevelIdentifierQueryProperties, kind other)",
                                 "externalSourceName": "search body (LevelIdentifierQueryProperties, kind other)"},
}


def _models():
    seen = {}
    for info in pkgutil.walk_packages(pyegeria.__path__, "pyegeria."):
        try:
            mod = importlib.import_module(info.name)
        except Exception:  # noqa: BLE001 -- optional extras; the models live in importable modules
            continue
        for name, obj in inspect.getmembers(mod, inspect.isclass):
            if issubclass(obj, BaseModel) and obj.__module__ == mod.__name__ and "class_" in obj.model_fields:
                literals = [a for a in typing.get_args(obj.model_fields["class_"].annotation) if isinstance(a, str)]
                if literals and literals[0] in PROPERTIES_CLASS_FIELDS:
                    seen[f"{obj.__module__}.{name}"] = (obj, literals[0])
    return seen


def test_every_properties_model_declares_only_egeria_properties():
    problems = []
    for path, (model, cls) in sorted(_models().items()):
        keys = set(PROPERTIES_CLASS_FIELDS[cls][1])
        allowed = ALLOWED.get(model.__name__, {})
        gen = model.model_config.get("alias_generator") or (lambda s: s)
        for name, field in model.model_fields.items():
            if name == "class_":
                continue
            alias = field.serialization_alias or field.alias or gen(name)
            if alias not in keys and alias not in allowed:
                problems.append(f"{path}.{name} -> {alias} ({cls})")
    assert problems == []


def test_the_allow_list_is_still_needed():
    names = {m.__name__ for m, _ in _models().values()}
    assert set(ALLOWED) <= names
