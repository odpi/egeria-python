# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Directory layouts without Egeria.

* Recognition (``recognize``, ``profiles``, ``grammar``, ``manifests``, ``configuration``, ``findings``, ``drift``, ``suggest``, ``paths``):
  what the folders of a tree are, judged from a list of names and sizes against a layout profile, with findings, a score and drift between
  two surveys. The profile format is provisional (``profiles.SCHEMA_VERSIONS``).
* Egeria's rules, folder layout specification model (0583): ``profile_to_specification`` writes a profile as a
  specification graph; ``pyegeria.layout.publish`` publishes it (the one module here that calls Egeria) and
  ``pyegeria.layout.survey_results`` reads what a folder survey wrote.
* Egeria's rules, template model (an Egeria without 0583): ``profile_to_template`` writes a profile as a layout
  template, and ``check_layout`` checks names against a template as that folder survey does. Neither follows 0583.

Apart from ``publish``, nothing here calls Egeria. Reading layouts in Egeria is in pyegeria.core.directory_layout, and
writing a template is in the Schema Maker client.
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
from pyegeria.layout.specification import profile_to_specification
from pyegeria.layout.translate import profile_to_template

__all__ = ["SHIPPED_DIR", "LayoutTemplateError", "ProfileEntry", "ProfileError", "available_profiles", "check_layout", "compose_profiles",
           "load_profile", "profile_to_specification", "profile_to_template", "shipped_profiles"]
