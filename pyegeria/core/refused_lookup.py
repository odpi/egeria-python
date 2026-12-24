# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Which failed lookups may be remembered for a platform: the one rule every gate uses.

pyegeria asks a platform what it can do and remembers the answer for everyone who uses that platform. A lookup refused
with 401 or 403 is about the sign-in or its permissions and says nothing about the platform, so it is never remembered:
the next call asks again. Any other failure is about the platform, and may be."""
from __future__ import annotations

import json
from typing import Any

WHY_SIGN_IN = "sign-in"          # the lookup was refused with 401: the sign-in is missing, wrong or expired
WHY_PERMISSION = "permission"    # the lookup was refused with 403
_REFUSED = {"401": WHY_SIGN_IN, "403": WHY_PERMISSION}


def why_refused(result: Any) -> str:
    """WHY_SIGN_IN, WHY_PERMISSION, or "" when a lookup was not refused. `result` is what it gave: the exception it raised,
    or the body of an answer that arrived normally (Egeria can put an error inside one), parsed or as text.

    Egeria also uses 403 for errors that have nothing to do with permission (ISSUE-142), so a 403 that names an exception
    class other than UserNotAuthorizedException is not a refusal."""
    if isinstance(result, BaseException):
        # Egeria's own code, else the HTTP status: a bare 403 is a PyegeriaClientException, which has only the status
        code = getattr(result, "related_http_code", None) or getattr(result, "http_status_code", None)
        result = getattr(result, "additional_info", None)
    else:
        if isinstance(result, (str, bytes)):
            try:
                result = json.loads(result)
            except ValueError:
                return ""
        code = result.get("relatedHTTPCode") if isinstance(result, dict) else None
    named = str(result.get("exceptionClassName") or "") if isinstance(result, dict) else ""
    if str(code) == "403" and named and not named.endswith("UserNotAuthorizedException"):
        return ""
    return _REFUSED.get(str(code), "")
