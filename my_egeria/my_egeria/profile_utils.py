"""
   SPDX-License-Identifier: Apache-2.0
   Copyright Contributors to the ODPi Egeria project.

   Utility and data transformation functions for My Profile Textual App.

   Author: Peter Coldicott
"""

import re
import sys
from typing import Any

# pyegeria's declared minimum (pyproject.toml); older pydantic ignores serialize_by_alias
MIN_PYDANTIC_VERSION = "2.12.3"


def check_request_serialization() -> str | None:
    """Return an error message if pyegeria request bodies won't serialize the way Egeria expects.

    Under an older pydantic, request bodies go out with Python field names
    ("filter_string") rather than Egeria's ("filter"), so Egeria silently sees
    empty parameters. This happens when the app is run by a Python other than
    the project venv, e.g. a global `textual run`.
    """
    import pydantic
    from pyegeria.models.models import FilterRequestBody

    body = FilterRequestBody.model_validate({"class": "FilterRequestBody", "filter": "check"})
    if '"filter":"check"' in body.model_dump_json(exclude_none=True):
        return None
    return (f"This Python ({sys.executable}) has pydantic {pydantic.VERSION}, but pyegeria needs "
            f"pydantic >= {MIN_PYDANTIC_VERSION} - requests to Egeria would lose their parameters.\n"
            "Run the app from the project venv instead: `source .venv/bin/activate` in the egeria-python "
            "folder (then `textual run my_egeria.py --dev`), or `uv run python my_egeria.py`.")


def check_egeria_access(view_server: str, platform_url: str, user_name: str, user_password: str) -> str | None:
    """Return None if Egeria is reachable and accepts the credentials, otherwise a message saying why not.

    The client constructor checks that the platform answers, and the token request
    checks the credentials: create_egeria_bearer_token() raises on a 401/403.
    The messages are kept to one line, as they are shown on a screen; str() of a
    pyegeria exception is a multi-line diagnostic dump.
    """
    from pyegeria import (Egeria, PyegeriaConnectionException, PyegeriaException,
                          PyegeriaTimeoutException, PyegeriaUnauthorizedException)

    eclient = None
    try:
        eclient = Egeria(view_server, platform_url, user_name, user_password)
        eclient.create_egeria_bearer_token(user_name, user_password)
    except (PyegeriaConnectionException, PyegeriaTimeoutException):
        return f"Unable to connect to the Egeria platform at {platform_url}."
    except PyegeriaUnauthorizedException:
        return f"Egeria rejected the credentials for user {user_name}."
    except PyegeriaException as e:
        return f"Egeria at {platform_url} returned an error: {getattr(e, 'message', '') or type(e).__name__}"
    finally:
        if eclient:
            eclient.close_session()
    return None


def truncate_at_sequence(data: Any, target: str = "specificationMermaidGraph") -> tuple[Any, bool]:
    """
    Recursively traverses data. Truncates strings containing the target
    and drops all following sibling items within lists or dictionaries.
    Returns (truncated_data, should_terminate_parent_container)
    """
    # Handle Strings
    if isinstance(data, str):
        if target in data:
            # Drop the sequence and everything after it
            truncated_str = data.split(target)[0]
            return truncated_str, True
        return data, False

    # Handle Dictionaries
    elif isinstance(data, dict):
        new_dict = {}
        for key, value in data.items():
            # First, check if the key itself contains the target
            if isinstance(key, str) and target in key:
                truncated_key = key.split(target)[0]
                if truncated_key:  # Keep key fragment if not empty
                    new_dict[truncated_key] = value
                return new_dict, True

            # Recursively check the value
            updated_value, terminate = truncate_at_sequence(value, target)
            new_dict[key] = updated_value
            if terminate:
                return new_dict, True
        return new_dict, False

    # Handle Lists and Tuples
    elif isinstance(data, (list, tuple)):
        new_list = []
        for item in data:
            updated_item, terminate = truncate_at_sequence(item, target)
            new_list.append(updated_item)
            if terminate:
                break
        # Maintain original type integrity
        return (tuple(new_list) if isinstance(data, tuple) else new_list), terminate

    # Handle Booleans, Numbers, None
    return data, False


def clean_structure(data: Any, target: str = "specificationMermaidGraph") -> Any:
    """Helper wrapper for clean execution of truncate_at_sequence."""
    result, _ = truncate_at_sequence(data, target)
    return result


def bools_to_strings(data: Any) -> Any:
    """
    Recursively traverses data structures and converts
    all Boolean values into their corresponding string format.
    """
    # Check explicitly for bool first (since bool is a subclass of int in Python)
    if isinstance(data, bool):
        return str(data)

    # Handle Dictionaries
    elif isinstance(data, dict):
        return {key: bools_to_strings(value) for key, value in data.items()}

    # Handle Lists and Tuples
    elif isinstance(data, (list, tuple)):
        converted = [bools_to_strings(item) for item in data]
        return tuple(converted) if isinstance(data, tuple) else converted

    # Return all other types unchanged (ints, floats, strings, None)
    return data


def extract_glossary_terms(text: str) -> list[str]:
    """
    Extracts GlossaryTerm items from a string structure.
    Pattern: Starts with 'GlossaryTerm::', ends at the next ','.
    """
    pattern = r"GlossaryTerm::([^,\']+)"
    matches = re.findall(pattern, text)
    return [match.strip() for match in matches]


def element_summary(element: Any) -> dict[str, str]:
    """Flatten a raw (JSON-format) Egeria element into the fields the app's tables show.

    Accepts either an element itself or a relationship result that wraps one in
    'relatedElement' (as collection-member queries may return).
    """
    if not isinstance(element, dict):
        return {}
    inner = element.get("relatedElement") if isinstance(element.get("relatedElement"), dict) else element
    header = inner.get("elementHeader") or {}
    props = inner.get("properties") or {}
    versions = header.get("versions") or {}
    element_type = header.get("type") or {}
    return {
        "guid": str(header.get("guid") or ""),
        "name": str(props.get("displayName") or props.get("name") or props.get("qualifiedName") or ""),
        "description": str(props.get("description") or ""),
        "qualified_name": str(props.get("qualifiedName") or ""),
        "type": str(element_type.get("typeName") or ""),
        "created_by": str(versions.get("createdBy") or ""),
    }


def row_identity(table: Any, row_key: Any) -> tuple[str, str]:
    """(GUID, qualified name) of a DataTable row, read from its columns; either may be "".

    A GUID column is one labelled "GUID" or ending " GUID" (e.g. "Collection GUID").
    """
    guid = qualified_name = ""
    try:
        values = table.get_row(row_key)
    except Exception:
        return "", ""
    for index, column in enumerate(table.columns.values()):
        if index >= len(values):
            break
        label = column.label.plain.strip()
        if not guid and (label == "GUID" or label.endswith(" GUID")):
            guid = str(values[index] or "").strip()
        elif not qualified_name and label == "Qualified Name":
            qualified_name = str(values[index] or "").strip()
    return guid, qualified_name


def set_screen_heading(screen: Any, context: str = "", app: Any = None) -> None:
    """Give a screen the same header as the main screen: "Egeria - <context>",
    sub-titled "User: <name>, Karma Points: <points>".

    The user and karma points are the app's (the points are 0 until the profile has
    loaded). A screen calls this from on_mount, where screen.app is the running app;
    the app itself passes app=self.
    """
    from pyegeria import settings

    app = app or screen.app
    screen.title = f"Egeria - {context}" if context else "Egeria"
    user_name = getattr(app, "user_name", None) or settings.User_Profile.user_name
    karma_points = getattr(app, "karma_points", None) or 0
    screen.sub_title = f"User: {user_name}, Karma Points: {karma_points}"
