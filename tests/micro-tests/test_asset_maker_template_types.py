# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""The element type of each type-specific create is the one Egeria declares for its technology type.

DECLARED is copied from Egeria's source at 4cdda168d9, not from our table: the associated type name of each entry in
DeployedImplementationType, and in the PostgreSQL, Kafka and Unity Catalog ones (the archive writers build the
templates from them). A wrong type makes an Update refuse its own element, and a re-run Create miss it.
"""
import pytest

from md_processing.md_processing_utils.properties_class_fields import PROPERTIES_CLASS_FIELDS
from md_processing.v2.asset_maker import TYPE_SPECIFIC_TEMPLATES

DECLARED = {
    "Secrets Store Element": "KeyStoreFile",            # YAML_SECRETS_COLLECTION_FILE
    "Kafka Server Element": "SoftwareServer",
    "CSV Data File Element": "CSVFile",
    "Postgres Server Element": "SoftwareServer",
    "Postgres Database Element": "RelationalDatabase",
    "Folder Element": "FileFolder",                     # FILE_FOLDER, "File System Directory"
    "UC Server Element": "SoftwareServer",
    "UC Catalog Element": "Namespace",                  # NAMESPACE_COLLECTION
    "UC Schema Element": "DeployedDatabaseSchema",
    "UC Table Element": "VirtualRelationalTable",
    "UC Function Element": "DeployedAPI",
    "UC Volume Element": "DataFolder",
}


def test_every_type_specific_create_is_listed():
    assert {t.object_type for t in TYPE_SPECIFIC_TEMPLATES} == set(DECLARED)


@pytest.mark.parametrize("row", TYPE_SPECIFIC_TEMPLATES, ids=[t.object_type for t in TYPE_SPECIFIC_TEMPLATES])
def test_the_type_is_the_one_egeria_declares(row):
    assert row.om_type == DECLARED[row.object_type]
    assert f"{row.om_type}Properties" in PROPERTIES_CLASS_FIELDS
