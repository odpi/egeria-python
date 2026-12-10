# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Directory layouts without Egeria.

* Recognition (``recognize``, ``profiles``, ``grammar``, ``manifests``, ``configuration``, ``findings``, ``drift``, ``suggest``, ``paths``):
  what the folders of a tree are, judged from a list of names and sizes against a layout profile, with findings, a score and drift between
  two surveys. The profile format is provisional (``profiles.SCHEMA_VERSIONS``).
* Egeria's rules (``check_layout``, ``profile_to_template``): check names against a layout template as Egeria's folder survey does, and write
  a profile as a template.

Nothing here calls Egeria. Reading and writing layouts in Egeria is in pyegeria.core.directory_layout and the Schema Maker client.
"""
from pyegeria.core.directory_layout import LayoutTemplateError
from pyegeria.layout.egeria_check import check_layout
from pyegeria.layout.profiles import (
    SHIPPED_DIR,
    ProfileEntry,
    ProfileError,
    available_profiles,
    compose_profiles,
    load_profile,
    shipped_profiles,
)
from pyegeria.layout.translate import profile_to_template

__all__ = ["SHIPPED_DIR", "LayoutTemplateError", "ProfileEntry", "ProfileError", "available_profiles", "check_layout", "compose_profiles",
           "load_profile", "profile_to_template", "shipped_profiles"]
