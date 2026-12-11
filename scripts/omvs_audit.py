#!/usr/bin/env python3
"""Audit pyegeria's OMVS clients against the Egeria .http collections.

The .http files under ``pyegeria/http-clients/`` are the ground truth for REST
URLs, verbs, and request-body classes (see CLAUDE.md). This script reconciles
every ``_async_*`` method in ``pyegeria/omvs/*.py`` against them and reports:

  * MISSING        - a documented request with no SDK method
  * VERB MISMATCH  - SDK uses a different HTTP verb than the API
  * PATH MISMATCH  - SDK builds a different URL path than the API
  * BODY MISMATCH  - SDK sends a different request-body class than the API
  * ELSEWHERE      - method exists, but in a different OMVS module
  * RENAMED        - method exists in the right module and its verb+path
                     match exactly, just under a name unrelated to the .http
                     @name (no amount of snake_case guessing would find it)
  * LINT           - malformed URLs (``//``, missing separators) in the SDK

RENAMED matches get the verb and body checks too (they used to be skipped).

With an Egeria Java checkout (``--java-dir``, ``$EGERIA_JAVA_DIR``, default
``~/localGit/egeria-v6/egeria``) the Spring resources are a second ground
truth, because the .http files can name the same wrong class the SDK sends:

  * JAVA-BODY REJECTED      - the helper's body class is not assignable to the
                              declared @RequestBody type, and that type sits
                              under a @JsonTypeInfo(property="class") base, so
                              Egeria returns 400 (defect)
  * JAVA-BODY CLASS-IGNORED - a different class, but Egeria ignores "class"
                              there and maps fields by name (review)
  * UNKNOWN-CLASS           - a "...Properties"/"...RequestBody" string in the
                              SDK that is no Egeria Java class (defect: under a
                              polymorphic properties base this is a 400)
  * JAVA-MISSING            - no Spring mapping for the SDK's verb+path (review)
  * HTTP-vs-JAVA            - the .http body class disagrees with Java (info)
  * FIELD-DROP              - the method passes an argument whose JSON key the
                              server-side class does not declare; Egeria's
                              ignoreUnknown=true discards it, no error (defect)
  * CLIENT-DROP             - a dict naming a pyegeria model uses a key the model
                              reads neither as alias nor field name; Pydantic
                              discards it before sending (defect)
  * MODEL-FIELD gaps        - pyegeria model fields the Java class lacks (review)

Usage
-----
    python scripts/omvs_audit.py [--report PATH] [--service NAME] [--quiet]
                                  [--live [URL]] [--live-verify-tls]

``--live`` additionally cross-checks every .http request against a running
platform's live OpenAPI doc (GET {URL}/v3/api-docs) - the ultimate ground
truth for whether the .http collections themselves are stale, independent of
whether the SDK matches them. Defaults to $PYEGERIA_PLATFORM_URL or
https://localhost:9443. Best-effort: an unreachable platform just skips live
verification rather than failing the run.

Exit status is 1 when any confirmed defect (verb/path/body mismatch, lint,
JAVA-BODY REJECTED, UNKNOWN-CLASS, FIELD-DROP or CLIENT-DROP) is found, so this can gate CI.

Note: ``pyegeria/http-clients/`` is gitignored. It must be present locally or
the audit cannot run - the script fails loudly rather than reporting a clean
sheet against zero inputs.
"""

from __future__ import annotations

import argparse
import ast
import glob
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, field

# The collection folder was renamed from "http clients" to "http-clients"; fall back to
# the old name for checkouts that still have it.
HTTP_DIR = next((d for d in ("pyegeria/http-clients", "pyegeria/http clients") if os.path.isdir(d)),
                "pyegeria/http-clients")
OMVS_DIR = "pyegeria/omvs"
SERVER_CLIENT = "pyegeria/core/_server_client.py"
BASE_PLATFORM_CLIENT = "pyegeria/core/_base_platform_client.py"

# Services documented in .http files that intentionally have no OMVS client.
SKIP_SERVICES = {"data-officer", "devops-pipeline", "multi-language"}

# .http @name -> SDK method name, where the SDK deliberately diverges.
NAME_OVERRIDES = {
    "get_omag__server__platform__origin": "get_platform_origin",
    "get_omag__server__platform__organization": "get_platform_organization",
    "get__platform__security__connection": "get_security_connection",
    "set__platform__security__connection": "set_security_connection",
    "delete__platform__security__connection": "delete_security_connection",
    "get__user__list": "get_security_user_list",
    "get_all_services": "get_registered_all_services",
    "get_governance_services": "get_registered_governance_services",
    "get_common_services": "get_registered_common_services",
    "query_if_a_specific_server_is_known": "is_server_known",
    "get_all_known_servers": "get_known_server_list",
    "get_all_active_servers": "get_active_server_list",
    "query_the_status_of_a_specific_server": "get_active_server_status",
    "start_server_-_using_stored_configuration": "activate_server_stored_config",
    "start_server_-_using_supplied_configuration": "activate_server_supplied_config",
    "move_glossary_term": "move_term",
    "delete_glossary_term": "delete_term",
    "get_glossary_terms_by_name": "get_terms_by_name",
    "get_glossary_term_by_guid": "get_term_by_guid",
    "get_glossary_term_relationship_statuses": "get_glossary_term_rel_statuses",
    "create_glossary_term_from_template": "create_term_copy",
    "setup_term_relationship": "add_relationship_between_terms",
    "update_term_relationship": "update_relationship_between_terms",
    "clear_term_relationship": "remove_relationship_between_terms",
    "set_term_as_abstract_concept": "add_is_abstract_concept",
    "clear_term_as_abstract_concept": "remove_is_abstract_concept",
    "set_term_as_prime_word": "set_is_prime_word",
    "clear_term_as_prime_word": "clear_is_prime_word",
    "set_term_as_modifier": "set_is_modifier",
    "clear_term_as_modifier": "clear_is_modifier",
    "set_term_as_class_word": "set_is_class_word",
    "clear_term_as_class_word": "clear_is_class_word",
    "set_term_as_data_value": "add_is_data_value",
    "clear_term_as_data_value": "remove_is_data_value",
    "set_term_as_activity": "add_activity_description",
    "clear_term_as_activity": "remove_activity_description",
    "set_term_as_context": "add_is_context_definition",
    "clear_term_as_context": "remove_is_context_definition",
    "get_metadata_element_guid_by_unique_name": "get_metadata_guid_by_unique_name",
    "get_governance_action_process_by_guid": "get_governance_action_process",
    "get_governance_action_processes_by_name": "get_governance_action_process_by_name",
    "link_peer_definitions": "link_peer_definition",
    "detach_peer_definitions": "detach_peer_definition",
    "get_actions_for_requester": "get_actions_for_requester",
    # These 5 .http entries are separate worked examples of one generic SDK
    # method (get_classified_elements_by(classification_name, ...)) whose URL
    # embeds a runtime f-string segment (.../elements/by-{classification_name}).
    # Static AST analysis can't resolve a variable to a literal path, so the
    # reverse (verb, path) lookup can't find this match either - only a name
    # override can.
    "get_impact_classified_elements": "get_classified_elements_by",
    "get_confidence_classified_elements": "get_classified_elements_by",
    "get_criticality_classified_elements": "get_classified_elements_by",
    "get_confidentiality_classified_elements": "get_classified_elements_by",
    "get_retention_classified_elements": "get_classified_elements_by",
    # "Query a connector" (Egeria-platform-services.http) bakes a real,
    # literal Java class name straight into the URL instead of a
    # {{javaClassName}} placeholder - the only .http entry seen doing this.
    # The reverse (verb, path) lookup does exact matching, so an SDK path
    # ending in the templated "{}" this method actually needs can never equal
    # a literal example value; only a name override (which routes through the
    # direct-match branch, where paths_compatible allows a templated trailing
    # segment) can find it.
    "query_a_connector": "get_connector_type",
}

# Attributes holding a bare service marker that gets interpolated into a URL
# (e.g. self.url_marker = "governance-officer"), and the shape their value
# must have to be treated as a literal path segment.
URL_SEGMENT_ATTR_RE = re.compile(r"(url_marker|marker|url_fragment|service_name)$")
URL_SEGMENT_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

# Transparent wrappers around a URL expression, e.g. str(HttpUrl(f"...")).
URL_WRAPPERS = {"str", "HttpUrl", "AnyUrl", "quote", "urljoin"}

# Helpers that build a trailing "?key=value&..." query string (or "" when no
# params are set) - safe to elide entirely for path comparison, since
# canon_path already splits on "?". Appearing as f"{root}/foo{query_string(...)}"
# with no resolvable value otherwise renders as an opaque "{expr}" glued
# straight onto the path, producing false PATH mismatches
# (solution_architect.py / collection_manager.py's query_string() helper).
QUERY_STRING_FUNCS = {"query_string"}

# Internal helpers that resolve a name/GUID before the real call. They issue
# their own request, so they must not be mistaken for the method's own verb.
LOOKUP_HELPER_RE = re.compile(r"get_guid__|__async_get_guid")

# helper -> (ordered params, {param: JSON key}); filled by audit() before parsing.
HELPER_FIELDS: dict[str, tuple[list[str], dict[str, set[str]]]] = {}
# Known-duplicate endpoints: same verb+path by design, differing only by body.
EXPECTED_DUPLICATE_PATHS = {
    "POST platform-services/server-platform/servers/{}/instance",
}


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def to_snake(name: str) -> str:
    name = name.replace(" ", "_")
    name = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower()


def canon_path(path: str) -> str:
    """Normalise a URL path for comparison.

    Collapses every path parameter to ``{}`` and strips the host/prefix so both
    sides are rooted at the OMVS service segment. Deliberately does NOT strip
    trailing verbs (``/attach`` vs ``/detach``) - that distinction is exactly
    the class of bug this audit exists to catch.
    """
    path = path.split("?", 1)[0]
    # Strip copy/paste junk seen on some .http lines. Deliberately excludes '}'
    # and ']' so a path ending in a parameter ("/{{guid}}") stays intact.
    path = path.rstrip('"\'`),;')
    path = re.sub(r'"\}+$', "", path)          # 'retrieve"}' junk seen on some .http lines
    path = re.sub(r"\{\{[^}]+\}\}", "{}", path)   # {{guid}} -> {}
    path = re.sub(r"\{[^}]*\}", "{}", path)       # {guid}   -> {}
    path = re.sub(r"\{\}(?=\{\})", "", path)      # collapse adjacent params
    m = re.search(r"/api/open-metadata/(.*)", path)
    if m:
        path = m.group(1)
    else:
        m = re.search(r"/open-metadata/(.*)", path)
        if m:
            path = m.group(1)
    return "/" + path.strip("/")


def paths_compatible(sdk_path: str, api_path: str) -> bool:
    """True if two canonicalised paths match, allowing for a runtime-built
    trailing segment on the SDK side.

    A method like ``f".../elements/by-{classification_name}"`` renders its
    final segment as the opaque placeholder ``by-{}`` (see ``_flatten``) since
    a local variable's runtime value can't be resolved statically. That one
    generic method legitimately serves several distinct ground-truth paths
    that differ only in that final segment (``by-impact``, ``by-confidence``,
    ...) - a byte match on the whole path is the wrong bar there. Only the
    trailing segment is allowed to differ, and only when the SDK's version of
    it is templated (contains ``{}``); every other segment must match exactly.
    """
    if sdk_path == api_path:
        return True
    sdk_parts, api_parts = sdk_path.rstrip("/").split("/"), api_path.rstrip("/").split("/")
    if len(sdk_parts) != len(api_parts) or sdk_parts[:-1] != api_parts[:-1]:
        return False
    return "{}" in sdk_parts[-1]


def trailing_wildcard_match(p1: str, p2: str) -> bool:
    """True if two canonicalised paths match segment-for-segment, allowing the
    final segment to differ when either side's final segment is a bare ``{}``
    template. Covers Egeria's springdoc-documented generic endpoints whose
    last path element is a genuine runtime parameter (e.g.
    ``get-valid-metadata-values/{propertyName}`` matching ...``/severityLevel``,
    ...``/confidenceLevel``, one concrete value per registered valid-value set).
    """
    parts1, parts2 = p1.rstrip("/").split("/"), p2.rstrip("/").split("/")
    if len(parts1) != len(parts2) or parts1[:-1] != parts2[:-1]:
        return False
    return parts1[-1] == parts2[-1] or "{}" in (parts1[-1], parts2[-1])


def fetch_live_index(live_url: str, insecure: bool, timeout: float = 10.0
                      ) -> tuple[set[tuple[str, str]], set[tuple[str, str]]] | None:
    """Fetch and index a running Egeria platform's live OpenAPI doc.

    Returns ``(literal, generic)`` where ``literal`` is every (VERB, path) pair
    exactly as documented, and ``generic`` is the subset registered under
    Egeria's shared ``{urlMarker}`` handler classes (one Spring controller
    serving many differently-named OMVS services - e.g. every collection-based
    service shares one ``/{urlMarker}/collections/...`` handler), reindexed
    with the ``{urlMarker}`` segment stripped so it can be matched against
    *any* service's literal first path segment, per each service's own view
    of the endpoint. Returns None (never raises) if the server can't be
    reached - live verification is best-effort, not a hard requirement to run
    the audit.
    """
    url = live_url.rstrip("/") + "/v3/api-docs"
    ctx = ssl._create_unverified_context() if insecure else None
    try:
        with urllib.request.urlopen(url, timeout=timeout, context=ctx) as resp:
            spec = json.loads(resp.read())
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        print(f"  ! --live: could not reach {url}: {exc}", file=sys.stderr)
        return None

    literal: set[tuple[str, str]] = set()
    generic: set[tuple[str, str]] = set()
    for path, methods in spec.get("paths", {}).items():
        p = canon_path(path)
        for verb in methods:
            literal.add((verb.upper(), p))
            if p.startswith("/{}/"):
                generic.add((verb.upper(), p[len("/{}"):]))
    return literal, generic


def live_matches(verb: str, path: str, literal: set[tuple[str, str]],
                  generic: set[tuple[str, str]]) -> bool:
    """True if a (verb, canon_path) .http request is present on a live server,
    either under its own literal service segment or under a generic
    ``{urlMarker}`` handler shared with other services."""
    if (verb, path) in literal:
        return True
    m = re.match(r"/[a-z0-9-]+(/.*)$", path)
    suffix = m.group(1) if m else None
    if suffix and (verb, suffix) in generic:
        return True
    for v, gp in generic:
        if v == verb and suffix and trailing_wildcard_match(suffix, gp):
            return True
    for v, lp in literal:
        if v == verb and trailing_wildcard_match(path, lp):
            return True
    return False


def lint_url(raw: str) -> list[str]:
    """Structural problems detectable without ground truth."""
    problems = []
    body = re.sub(r"^https?://", "", raw)
    if "//" in body:
        problems.append("double slash in path")

    # A path parameter must follow a separator: ".../agreements{guid}" is the
    # concatenation bug that "/agreements" + "{guid}/..." produces. Only flag
    # placeholders that hold an identifier - a trailing "{query_params}" or a
    # dynamic segment like "by-{name}" is legitimate.
    for m in re.finditer(r"(?<=[A-Za-z0-9])\{(\w+)\}", raw):
        var = m.group(1).lower()
        if re.search(r"query|param|filter|suffix|string", var):
            continue
        if raw[m.start() - 1] == "-":          # "by-{name}" style segment
            continue
        if re.search(r"guid|_id$|^id$", var):
            problems.append(f"missing '/' before interpolated '{m.group(1)}'")

    literal = re.sub(r"\{\w*\}", "", body.split("?", 1)[0])
    if "_" in literal:
        problems.append("underscore in path segment (Egeria uses hyphens)")
    return problems


# --------------------------------------------------------------------------
# ground truth: .http collections
# --------------------------------------------------------------------------

@dataclass
class HttpRequest:
    name: str
    verb: str
    path: str
    body_class: str | None


def parse_http_file(filepath: str) -> dict[str, HttpRequest]:
    requests: dict[str, HttpRequest] = {}
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()

    for block in content.split("###"):
        nm = re.search(r"#\s*@name\s+([^(\n\r]+)", block)
        if not nm:
            continue
        um = re.search(r"^(GET|POST|PUT|DELETE|PATCH)\s+(\S+)", block, re.M)
        if not um:
            continue
        bm = re.search(r'"class"\s*:\s*"([^"]+)"', block)
        name = nm.group(1).strip()
        # First definition wins; later ones are usually worked examples of the
        # same endpoint with concrete GUIDs substituted in.
        requests.setdefault(name, HttpRequest(
            name=name,
            verb=um.group(1),
            path=canon_path(um.group(2)),
            body_class=bm.group(1) if bm else None,
        ))
    return requests


# --------------------------------------------------------------------------
# subject: pyegeria OMVS clients
# --------------------------------------------------------------------------

def discover_helper_verbs(path: str) -> dict[str, str]:
    """Map ``_async_*_request`` helpers to the verb they actually issue.

    Derived from the source rather than hardcoded, so the audit stays correct
    when helpers change. (Historically every helper is POST - a hardcoded
    table in an earlier version wrongly mapped the get_* helpers to GET, which
    is how a batch of GET-vs-POST defects went undetected.)
    """
    verbs: dict[str, str] = {}
    if not os.path.exists(path):
        return verbs
    tree = ast.parse(open(path, encoding="utf-8").read())
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        found = set()
        for node in ast.walk(fn):
            if (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "_async_make_request"
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)):
                found.add(node.args[0].value.replace("POST-DATA", "POST").upper())
        if len(found) == 1:
            verbs[fn.name] = found.pop()
    return verbs


def discover_helper_bodies(path: str) -> dict[str, frozenset[str]]:
    """Map each ``_async_*_request`` helper to the body models it accepts.

    A method that delegates to a helper sends *that helper's* model, whatever
    its own ``body`` annotation claims - so this is what must be compared
    against the ``"class"`` in the .http file.

    The value is a *set*, because several helpers accept a union (e.g.
    ``dict | UpdateElementRequestBody | UpdateClassificationRequestBody``).
    Picking a single name out of a union produced false mismatches.
    """
    bodies: dict[str, frozenset[str]] = {}
    if not os.path.exists(path):
        return bodies
    tree = ast.parse(open(path, encoding="utf-8").read())
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for a in list(fn.args.args) + list(fn.args.kwonlyargs):
            if a.arg == "body" and a.annotation is not None:
                names = re.findall(r"\b(\w+RequestBody)\b", ast.unparse(a.annotation))
                if names:
                    bodies[fn.name] = frozenset(names)
    return bodies


# --------------------------------------------------------------------------
# second ground truth: Egeria's Java source
# --------------------------------------------------------------------------
# The .http collections are hand-maintained and can be wrong in exactly the
# way that hides an SDK bug: for actor-roles/{guid}/delete and
# is-context-definition/delete they named the same wrong body class the SDK
# sent, so the .http comparison reported OK (ISSUE-163). The Spring resource
# classes' @RequestBody types are what the server actually deserialises.

JAVA_DIR_DEFAULT = os.environ.get("EGERIA_JAVA_DIR",
                                  os.path.expanduser("~/localGit/egeria-v6/egeria"))
MAPPING_RE = re.compile(r"@(Get|Post|Put|Delete|Patch)Mapping\s*\(")
CLASS_MAPPING_RE = re.compile(r"@RequestMapping\s*\(")
REQUEST_BODY_RE = re.compile(r"@RequestBody\s*(?:\([^)]*\))?\s*([A-Z]\w*)")
EXTENDS_RE = re.compile(r"\bclass\s+(\w+)(?:<[^>]*>)?\s+extends\s+(\w+)")
FIELD_RE = re.compile(r'(?:@JsonProperty\s*\(\s*(?:value\s*=\s*)?"(\w+)"\s*\)\s*)?'
                      r'^[ \t]*(?:private|protected|public)\s+(?!static\b)(?:final\s+)?'
                      r'[\w.<>\[\],? ]+?\s+(\w+)\s*(?:=[^;]*)?;', re.M)
# String constants in the SDK that name an Egeria Java class.
# Wire names Jackson accepts: @JsonSubTypes.Type(value = X.class, name = "N",
# names = {"Alias", ...}). The alias list keeps old names working, e.g.
# RetentionProperties is also registered as "RetentionClassificationProperties".
SUBTYPE_RE = re.compile(r'@JsonSubTypes\.Type\(\s*value\s*=\s*\w+\.class\s*,\s*name\s*=\s*"(\w+)"'
                        r'(?:\s*,\s*names\s*=\s*\{([^}]*)\})?')
CLASS_CONST_RE = re.compile(r"^[A-Z][A-Za-z0-9]*(?:Properties|RequestBody)$")


def _balanced(text: str, open_at: int) -> str:
    """Text between the '(' at ``open_at`` and its matching ')'."""
    depth = 0
    for i in range(open_at, len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return text[open_at + 1:i]
    return text[open_at + 1:]


@dataclass
class JavaTruth:
    # (verb, canonical path) -> {body class or None}. A generic resource
    # mapped under {urlMarker} has "{}" as its service segment.
    endpoints: dict[tuple[str, str], set[str | None]]
    # class -> superclass, for every Java class seen (Jackson accepts a
    # subclass of the declared @RequestBody type, nothing else).
    parents: dict[str, str]
    # Stems of every *Properties.java / *RequestBody.java file.
    known_classes: set[str]
    # Classes annotated @JsonTypeInfo(property="class"). Below one of these,
    # Jackson resolves "class" as a type id and a non-assignable value is a
    # 400 (DeleteRequestBody -> Delete{Element,Relationship,Classification}).
    # Everywhere else "class" is an ignored unknown property and fields map
    # by name, so a wrong class there is harmless unless fields are dropped.
    polymorphic: set[str] = field(default_factory=set)
    # class -> JSON property names declared directly on it (instance fields,
    # honouring @JsonProperty renames). Inherited ones come via json_fields().
    fields: dict[str, set[str]] = field(default_factory=dict)

    def json_fields(self, cls: str) -> set[str] | None:
        """Every JSON property ``cls`` deserialises, or None if its own source
        was not parsed (then nothing can be said about dropped fields)."""
        if cls not in self.fields:
            return None
        out: set[str] = set()
        for a in self.ancestors(cls):
            out |= self.fields.get(a, set())
        return out

    def lookup(self, verb: str, path: str) -> set[str | None] | None:
        hit = self.endpoints.get((verb, path))
        if hit is None:
            parts = path.split("/")
            if len(parts) > 2:
                hit = self.endpoints.get((verb, "/".join(["", "{}"] + parts[2:])))
        return hit

    def ancestors(self, cls: str) -> list[str]:
        chain, seen = [], set()
        while cls and cls not in seen:
            chain.append(cls)
            seen.add(cls)
            cls = self.parents.get(cls)
        return chain

    def rejects(self, declared: str, sent: str) -> bool:
        """True when Egeria refuses ``sent`` where ``declared`` is expected."""
        return (not self.accepts(declared, sent)
                and any(a in self.polymorphic for a in self.ancestors(declared)))

    def accepts(self, declared: str, sent: str) -> bool:
        seen = set()
        while sent and sent not in seen:
            if sent == declared:
                return True
            seen.add(sent)
            sent = self.parents.get(sent)
        return False


def load_java_truth(java_dir: str) -> JavaTruth | None:
    impl = os.path.join(java_dir, "open-metadata-implementation")
    if not os.path.isdir(impl):
        return None
    endpoints: dict[tuple[str, str], set[str | None]] = defaultdict(set)
    parents: dict[str, str] = {}
    known: set[str] = set()
    polymorphic: set[str] = set()
    fields: dict[str, set[str]] = {}
    for root, _dirs, files in os.walk(impl):
        if {"test", "build", "target"} & set(os.path.relpath(root, impl).split(os.sep)):
            continue
        for fname in files:
            if not fname.endswith(".java"):
                continue
            stem = fname[:-5]
            if stem.endswith(("Properties", "RequestBody")):
                known.add(stem)
            if not (stem.endswith(("Properties", "RequestBody", "Options", "Resource"))
                    or "properties" in root or "rest" in root):
                continue
            # Connector-internal DTOs reuse API class names (the Unity Catalog
            # adapter has its own UpdateElementRequestBody); never let them
            # shadow the REST API's classes.
            if "adapters" in os.path.relpath(root, impl).split(os.sep):
                continue
            text = open(os.path.join(root, fname), encoding="utf-8", errors="ignore").read()
            for child, parent in EXTENDS_RE.findall(text):
                parents.setdefault(child, parent)
            for name, aliases in SUBTYPE_RE.findall(text):
                known.add(name)
                known.update(re.findall(r'"(\w+)"', aliases))
            if "@JsonTypeInfo" in text and 'property = "class"' in text.replace("property=", "property = "):
                polymorphic.add(stem)
            if stem.endswith(("Properties", "RequestBody", "Options")) and f"class {stem}" in text:
                fields[stem] = {renamed or name for renamed, name in FIELD_RE.findall(text)
                                if name != "serialVersionUID"}
            if not (stem.endswith("Resource") and "spring" in root.split(os.sep)):
                continue
            cm = CLASS_MAPPING_RE.search(text)
            base = ""
            if cm:
                strs = re.findall(r'"([^"]*)"', _balanced(text, cm.end() - 1))
                base = strs[0] if strs else ""
            for mm in MAPPING_RE.finditer(text):
                verb = mm.group(1).upper()
                args = _balanced(text, mm.end() - 1)
                paths = [s for s in re.findall(r'"([^"]*)"', args) if s.startswith("/")] or [""]
                sig_open = text.find("(", text.find("public", mm.end()))
                body = None
                if sig_open > 0:
                    rb = REQUEST_BODY_RE.search(_balanced(text, sig_open))
                    body = rb.group(1) if rb else None
                for p in paths:
                    endpoints[(verb, canon_path(base + p))].add(body)
    return JavaTruth(dict(endpoints), parents, known, polymorphic, fields)


def class_constants(filepath: str) -> list[tuple[int, str]]:
    """(line, name) for every string constant that names a Properties /
    RequestBody class - prop lists, default bodies, module-level lists."""
    try:
        tree = ast.parse(open(filepath, encoding="utf-8").read())
    except SyntaxError as exc:
        print(f"  ! skipping {filepath}: {exc}", file=sys.stderr)
        return []
    # The fixed tail of f"{type}StatusRequestBody" is not a class name on its own.
    fragments = {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values}
    return [(n.lineno, n.value) for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and id(n) not in fragments and CLASS_CONST_RE.match(n.value)]


def discover_helper_fields(path: str) -> dict[str, tuple[list[str], dict[str, set[str]]]]:
    """For each ``_async_*_request`` helper that builds its own default body:
    (ordered parameter names, {parameter: JSON keys it can fill}).

    A parameter can fill different keys in different branches
    (``_async_find_request`` puts ``search_string`` in ``searchString`` or, with
    property names, in ``propertyValue``), so the value is a set.

    Read from the helper's dict literals, e.g. ``"filter": filter_string``
    maps ``filter_string`` -> ``filter``. Lets the audit tell whether a method
    actually sets a field the server will drop, not just whether it could.
    """
    out: dict[str, tuple[list[str], dict[str, set[str]]]] = {}
    if not os.path.exists(path):
        return out
    tree = ast.parse(open(path, encoding="utf-8").read())
    for fn in ast.walk(tree):
        if not (isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                and fn.name.startswith("_async_") and fn.name.endswith("_request")):
            continue
        params = [a.arg for a in fn.args.args if a.arg != "self"]
        mapping: dict[str, set[str]] = defaultdict(set)
        # Locals derived from a parameter, e.g. ``effective_search_string =
        # None if search_string == "*" else search_string`` -> search_string.
        alias: dict[str, set[str]] = {}
        for a in ast.walk(fn):
            if (isinstance(a, ast.Assign) and len(a.targets) == 1
                    and isinstance(a.targets[0], ast.Name) and a.targets[0].id not in params):
                srcs = {n.id for n in ast.walk(a.value) if isinstance(n, ast.Name) and n.id in params}
                if srcs:
                    alias.setdefault(a.targets[0].id, set()).update(srcs)
        for d in ast.walk(fn):
            if not isinstance(d, ast.Dict):
                continue
            for k, v in zip(d.keys, d.values):
                if isinstance(k, ast.Constant) and isinstance(k.value, str) and k.value != "class":
                    for n in ast.walk(v):
                        if isinstance(n, ast.Name):
                            for src in ({n.id} if n.id in params else alias.get(n.id, set())):
                                mapping[src].add(k.value)
        out[fn.name] = (params, dict(mapping))
    return out


def model_fields(name: str) -> set[str] | None:
    """JSON keys a pyegeria request-body model can serialise (aliases), or
    None if pyegeria has no model of that name."""
    try:
        from pyegeria import models
    except Exception:                                   # pragma: no cover
        return None
    cls = getattr(models, name, None)
    if cls is None or not hasattr(cls, "model_fields"):
        return None
    return {f.serialization_alias or f.alias or k for k, f in cls.model_fields.items()} - {"class"}


def model_accepts(name: str) -> set[str] | None:
    """Keys a pyegeria model reads from an input dict: aliases and, because
    PyegeriaModel sets populate_by_name, field names. Anything else is
    discarded by extra='ignore' before the request is sent."""
    try:
        from pyegeria import models
    except Exception:                                   # pragma: no cover
        return None
    cls = getattr(models, name, None)
    if cls is None or not hasattr(cls, "model_fields"):
        return None
    keys = set(cls.model_fields) | {"class"}
    for k, f in cls.model_fields.items():
        keys.add(f.alias or k)
        va = f.validation_alias
        if isinstance(va, str):
            keys.add(va)
        elif va is not None:                            # AliasChoices
            keys |= {c for c in getattr(va, "choices", []) if isinstance(c, str)}
    return keys


def client_drops(filepath: str) -> list[tuple[int, str, list[str]]]:
    """(line, model, keys) for dict literals in code that name a pyegeria
    request model via "class" but use keys that model does not read.

    These never leave the client: Pydantic validates the dict and silently
    drops the unknown keys (e.g. "anchorScopeGuid" where the model reads
    anchorScopeGUID). Docstring examples are strings, not dicts, so they are
    not scanned."""
    try:
        tree = ast.parse(open(filepath, encoding="utf-8").read())
    except SyntaxError:
        return []
    out = []
    for d in ast.walk(tree):
        if not isinstance(d, ast.Dict):
            continue
        keys = [k.value for k in d.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
        cls = next((v.value for k, v in zip(d.keys, d.values)
                    if isinstance(k, ast.Constant) and k.value == "class"
                    and isinstance(v, ast.Constant) and isinstance(v.value, str)), None)
        if not cls or not cls.endswith("RequestBody"):
            continue
        accepted = model_accepts(cls)
        if accepted is None:
            continue
        bad = sorted(k for k in keys if k not in accepted)
        if bad:
            out.append((d.lineno, cls, bad))
    return out


@dataclass
class PyMethod:
    name: str
    verb: str | None
    path: str | None
    raw_url: str | None
    body_class: frozenset[str] | None
    lint: list[str] = field(default_factory=list)
    # Every "url = ..." assignment seen in the method, canonicalised. Most
    # methods have exactly one, so this always contains `path`. A method with
    # if/else branches building a different URL per branch (e.g.
    # RuntimeManager._async_refresh_gov_engine, one branch per whether an
    # engine name was supplied) has more than one - ground truth may document
    # either branch under the same or a different @name, and `path` alone
    # (whichever assignment the walk sees first) isn't enough to match both.
    all_paths: list[str] = field(default_factory=list)
    # "helper" when body_class is what a shared _async_*_request helper
    # validates and sends; "signature" when it is only the method's own type
    # hint (the method posts whatever the caller passes).
    body_source: str | None = None
    lineno: int = 0
    # The body-building helper this method calls, and the helper parameters it
    # passes explicitly with a value other than None.
    helper: str | None = None
    passed: frozenset[str] = frozenset()


def _flatten(node: ast.AST, roots: dict[str, str]) -> str:
    """Render a URL expression to a literal path with ``{}`` for each variable.

    Handles the three shapes used across the OMVS clients: f-strings, ``+``
    concatenation, and plain constants - including nesting of all three.
    Regex cannot do this reliably (multi-line f-strings silently yielded an
    empty path in an earlier version, masking every mismatch in the module).
    """
    if isinstance(node, ast.Constant):
        return str(node.value)
    if isinstance(node, ast.JoinedStr):
        return "".join(_flatten(v, roots) for v in node.values)
    if isinstance(node, ast.FormattedValue):
        return _flatten(node.value, roots)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _flatten(node.left, roots) + _flatten(node.right, roots)
    if isinstance(node, ast.Name):
        if node.id in roots:
            return roots[node.id]
        return "{%s}" % node.id
    if isinstance(node, ast.Attribute):
        if isinstance(node.value, ast.Name) and node.value.id == "self":
            if node.attr == "platform_url":
                return ""
            if node.attr in roots:
                return roots[node.attr]
        return "{%s}" % node.attr
    if isinstance(node, ast.Call):
        fname = (node.func.id if isinstance(node.func, ast.Name)
                 else getattr(node.func, "attr", None))
        # A module-level helper that just returns the service root, e.g.
        # url = f"{base_path(self, self.view_server)}/metadata-elements/{guid}".
        # Its args (self, view_server) are irrelevant here - both already
        # collapse to "" / "{}" - so look it up by name, not by call shape.
        if fname in roots:
            return roots[fname]
        if fname in QUERY_STRING_FUNCS:
            return ""
        # Unwrap URL-normalising wrappers, e.g. str(HttpUrl(f"...")).
        if fname in URL_WRAPPERS and node.args:
            return _flatten(node.args[0], roots)
        # e.g. name.lower() - name the receiver so lint can classify it
        if isinstance(node.func, ast.Attribute):
            return _flatten(node.func.value, roots)
        return "{expr}"
    return "{expr}"


def resolve_roots(tree: ast.AST) -> dict[str, str]:
    """Resolve the service-root URL prefixes assigned in __init__.

    Detected by *value*, not by name: any ``self.<attr>`` assigned a string
    containing ``/open-metadata/`` is a service root. Name-matching missed
    ``self.base_url`` in connection_maker.py, which made all 34 of its
    endpoints report a bogus path mismatch.
    """
    roots: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for t in targets:
            if not (isinstance(t, ast.Attribute)
                    and isinstance(t.value, ast.Name) and t.value.id == "self"
                    and node.value is not None):
                continue
            if t.attr == "platform_url":
                continue
            value = _flatten(node.value, roots)
            if "/open-metadata/" in value or re.search(
                    r"(command_root|command_base|base_path|command_url)$", t.attr):
                roots[t.attr] = value
            # A bare service marker interpolated straight into a URL, e.g.
            # self.url_marker = "governance-officer". Restricted to constants
            # that look like a URL path segment so identity/credential
            # attributes are never substituted into a path.
            elif (URL_SEGMENT_ATTR_RE.search(t.attr)
                  and isinstance(node.value, ast.Constant)
                  and isinstance(node.value.value, str)
                  and URL_SEGMENT_RE.fullmatch(node.value.value)):
                roots[t.attr] = node.value.value
    return roots


def resolve_module_root_funcs(tree: ast.Module) -> dict[str, str]:
    """Resolve module-level helper functions that just return the service root.

    Several modules (metadata_expert, governance_officer, solution_architect)
    define ``def base_path(client, view_server): return f"{client.platform_url}
    /servers/{view_server}/api/open-metadata/<service>"`` and call it as
    ``f"{base_path(self, self.view_server)}/..."``. Its own args are irrelevant
    - only the literal path segments in its return value matter - so this
    resolves by function name for lookup in ``_flatten``'s Call handling.
    """
    funcs: dict[str, str] = {}
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        returns = [n for n in ast.walk(node) if isinstance(n, ast.Return) and n.value is not None]
        if len(returns) != 1:
            continue
        value = _flatten(returns[0].value, {})
        if "/open-metadata/" in value:
            funcs[node.name] = value
    return funcs


def parse_py_file(filepath: str, helper_verbs: dict[str, str],
                  helper_bodies: dict[str, str] | None = None) -> dict[str, PyMethod]:
    content = open(filepath, encoding="utf-8").read()
    try:
        tree = ast.parse(content)
    except SyntaxError as exc:                      # pragma: no cover
        print(f"  ! skipping {filepath}: {exc}", file=sys.stderr)
        return {}

    roots = resolve_roots(tree)
    roots.update(resolve_module_root_funcs(tree))
    methods: dict[str, PyMethod] = {}
    sync_names: list[str] = []

    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not fn.name.startswith("_async_"):
            if not fn.name.startswith("_"):
                sync_names.append(fn.name)
            continue

        raw_url = path = body_class = None
        direct_verb = helper_verb = helper_body = None
        helper_name = None
        helper_passed: frozenset[str] = frozenset()
        lint: list[str] = []
        helper_bodies = helper_bodies or {}

        # What the method's own signature claims - the fallback when it does
        # not delegate to a helper.
        for a in list(fn.args.args) + list(fn.args.kwonlyargs):
            if a.arg == "body" and a.annotation is not None:
                names = re.findall(r"\b(\w+RequestBody)\b", ast.unparse(a.annotation))
                if names:
                    body_class = frozenset(names)

        # Local variables assigned a URL prefix inside the method body, rather
        # than in __init__ (resolve_roots only sees self.<attr> assignments
        # there) - covers two shapes seen in the OMVS clients:
        #   base = f"{self.platform_url}/servers/{...}/api/open-metadata/..."
        #   possible_query_params = query_string([...])
        # both later interpolated straight into the url f-string. Scoped to
        # this function only.
        fn_roots = dict(roots)
        for node in ast.walk(fn):
            if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)):
                continue
            target = node.targets[0].id
            if isinstance(node.value, ast.Call):
                callee = (node.value.func.id if isinstance(node.value.func, ast.Name) else None)
                if callee in QUERY_STRING_FUNCS:
                    fn_roots[target] = ""
            else:
                value = _flatten(node.value, fn_roots)
                if "/open-metadata/" in value:
                    fn_roots[target] = value

        all_paths: list[str] = []
        for node in ast.walk(fn):
            # url = ... - collect every assignment (if/else branches each get
            # their own), not just the first one seen.
            if (isinstance(node, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "url" for t in node.targets)):
                branch_raw = _flatten(node.value, fn_roots)
                branch_path = canon_path(branch_raw)
                if raw_url is None:
                    raw_url = branch_raw
                    lint = lint_url(branch_raw)
                    path = branch_path
                if branch_path not in all_paths:
                    all_paths.append(branch_path)

            # verb: a direct _async_make_request wins over any helper, because
            # some methods first call a GUID-resolution helper (which issues its
            # own unrelated request) before making the real call.
            if isinstance(node, ast.Call):
                fname = (node.func.attr if isinstance(node.func, ast.Attribute)
                         else getattr(node.func, "id", None))
                if fname == "_async_make_request" and node.args:
                    a0 = node.args[0]
                    if direct_verb is None and isinstance(a0, ast.Constant) and isinstance(a0.value, str):
                        direct_verb = a0.value.replace("POST-DATA", "POST").upper()
                elif (fname in helper_verbs
                      and not LOOKUP_HELPER_RE.search(fname or "")):
                    if helper_verb is None:
                        helper_verb = helper_verbs[fname]
                    if helper_body is None and fname in helper_bodies:
                        helper_body = helper_bodies[fname]
                    if helper_name is None:
                        helper_name = fname
                        order = HELPER_FIELDS.get(fname, ([], {}))[0]
                        given = {order[i]: a for i, a in enumerate(node.args) if i < len(order)}
                        given.update({k.arg: k.value for k in node.keywords if k.arg})
                        helper_passed = frozenset(
                            k for k, v in given.items()
                            if not (isinstance(v, ast.Constant) and v.value is None))

        methods[fn.name] = PyMethod(
            name=fn.name, verb=direct_verb or helper_verb, path=path,
            raw_url=raw_url, body_class=helper_body or body_class, lint=lint,
            all_paths=all_paths,
            body_source="helper" if helper_body else ("signature" if body_class else None),
            lineno=fn.lineno, helper=helper_name, passed=helper_passed,
        )

    for sm in sync_names:
        methods.setdefault(sm, PyMethod(sm, None, None, None, None))

    return methods


# --------------------------------------------------------------------------
# audit
# --------------------------------------------------------------------------

def audit(service_filter: str | None, report_path: str, quiet: bool,
          http_dir: str = HTTP_DIR, live_url: str | None = None,
          live_insecure: bool = True, java_dir: str | None = JAVA_DIR_DEFAULT) -> int:
    if not os.path.isdir(http_dir):
        sys.exit(
            f"ERROR: '{http_dir}' not found.\n"
            "This directory is gitignored and holds the audit's ground truth.\n"
            "It is absent in fresh worktrees - point --http-dir (or "
            "PYEGERIA_HTTP_DIR) at a checkout that has it."
        )

    http_files = sorted(glob.glob(f"{http_dir}/Egeria-api-*.http"))
    extra = f"{http_dir}/Egeria-platform-services.http"
    if os.path.exists(extra):
        http_files.append(extra)
    if not http_files:
        sys.exit(f"ERROR: no .http collections found under '{http_dir}'.")

    live_index = fetch_live_index(live_url, live_insecure) if live_url else None
    if live_url and live_index is None:
        print("  ! --live requested but unreachable; continuing without live "
              "verification", file=sys.stderr)

    helper_verbs = discover_helper_verbs(SERVER_CLIENT)
    helper_bodies = discover_helper_bodies(SERVER_CLIENT)
    HELPER_FIELDS.update(discover_helper_fields(SERVER_CLIENT))
    java = load_java_truth(java_dir) if java_dir else None
    if java_dir and java is None:
        print(f"  ! Egeria Java source not found at '{java_dir}'; skipping the "
              "JAVA-BODY / UNKNOWN-CLASS checks (--java-dir or $EGERIA_JAVA_DIR)",
              file=sys.stderr)

    http_by_service = {}
    for hf in http_files:
        svc = (os.path.basename(hf)
               .replace("Egeria-api-", "").replace("Egeria-", "").replace(".http", ""))
        http_by_service[svc] = parse_http_file(hf)

    py_by_service = {}
    for pf in sorted(glob.glob(f"{OMVS_DIR}/*.py")):
        svc = os.path.basename(pf).replace(".py", "").replace("_omvs", "").replace("_", "-")
        py_by_service[svc] = parse_py_file(pf, helper_verbs, helper_bodies)

    # feedback-manager has no dedicated pyegeria/omvs/*.py module - Egeria's
    # comment/tag/like/rating/note-log API is implemented once, directly on
    # the shared ServerClient base class in _server_client.py, and inherited
    # by every OMVS subclient rather than duplicated per-module. Merge those
    # methods into the feedback-manager bucket so they're checked as that
    # service's own coverage, not reported as an entire missing module.
    if os.path.exists(SERVER_CLIENT):
        shared = parse_py_file(SERVER_CLIENT, helper_verbs, helper_bodies)
        py_by_service.setdefault("feedback-manager", {}).update(shared)

    # Same blind spot, different base class: get_platform_origin lives only
    # on BasePlatformClient (_base_platform_client.py), inherited by
    # platform_services.py's Platform class - not defined there itself.
    if os.path.exists(BASE_PLATFORM_CLIENT):
        shared_platform = parse_py_file(BASE_PLATFORM_CLIENT, helper_verbs, helper_bodies)
        py_by_service.setdefault("platform-services", {}).update(shared_platform)

    flat = {m: (svc, d) for svc, ms in py_by_service.items() for m, d in ms.items()}

    # Reverse index: (verb, path) -> [(svc, method_name), ...]. Name-based
    # matching misses methods that exist and are correctly wired but whose
    # snake_case name doesn't resemble the .http @name at all (e.g. ground
    # truth's "addSecurityTags" implemented as set_security_tags_classification).
    # This catches those before they're wrongly reported MISSING.
    by_path: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    for svc, ms in py_by_service.items():
        for m, d in ms.items():
            if not d.verb:
                continue
            for p in (d.all_paths or ([d.path] if d.path else [])):
                if (svc, m) not in by_path[(d.verb, p)]:
                    by_path[(d.verb, p)].append((svc, m))

    counts = defaultdict(int)
    lines: list[str] = []
    defects = 0

    # ---- lint pass -------------------------------------------------------
    lint_rows = []
    for svc, ms in py_by_service.items():
        if service_filter and service_filter != svc:
            continue
        for m, d in ms.items():
            for problem in d.lint:
                lint_rows.append(f"- `{svc}.py` `{m}`: {problem}\n      `{d.raw_url}`")
    if lint_rows:
        lines.append("## URL Lint (malformed SDK URLs)\n")
        lines.extend(lint_rows)
        lines.append("")
        defects += len(lint_rows)
        counts["lint"] = len(lint_rows)

    # ---- duplicate pass --------------------------------------------------
    dupes = defaultdict(list)
    for svc, ms in py_by_service.items():
        for m, d in ms.items():
            if d.path and d.verb:
                dupes[f"{d.verb} {d.path}"].append((svc, m))
    dupe_rows = []
    for key, occ in sorted(dupes.items()):
        if len(occ) > 1 and key not in EXPECTED_DUPLICATE_PATHS:
            dupe_rows.append(f"- `{key}`")
            dupe_rows += [f"  - `{s}.py`: `{m}`" for s, m in occ]
    if dupe_rows:
        lines.append("## Duplicate endpoints (same verb + path)\n")
        lines.append("_Review only - cross-service overlap is often intentional._\n")
        lines.extend(dupe_rows)
        lines.append("")

    def compare(d: PyMethod, req: HttpRequest) -> list[str]:
        issues = []
        if d.verb and d.verb != req.verb:
            issues.append(f"VERB {d.verb} != {req.verb}")
        candidate_paths = d.all_paths or ([d.path] if d.path else [])
        if candidate_paths and not any(paths_compatible(p, req.path) for p in candidate_paths):
            issues.append(f"PATH\n      SDK: {d.path}\n      API: {req.path}")
        # Mismatch only when the documented class is not among those the
        # SDK path accepts (several helpers accept a union).
        if (d.body_class and req.body_class
                and "RequestBody" in req.body_class
                and req.body_class not in d.body_class
                and not java_confirms(d)):
            issues.append(
                f"BODY sends {'|'.join(sorted(d.body_class))} != {req.body_class}")
        return issues

    def java_confirms(d: PyMethod) -> bool:
        """The Spring @RequestBody type accepts what the SDK sends, so a
        disagreeing .http file is the stale side (listed under HTTP-vs-JAVA)."""
        if java is None or not (d.verb and d.path and d.body_class):
            return False
        declared = {b for p in (d.all_paths or [d.path])
                    for b in (java.lookup(d.verb, p) or ()) if b}
        return bool(declared) and any(java.accepts(x, sent) for x in declared for sent in d.body_class)

    # ---- coverage pass ---------------------------------------------------
    for svc, requests in sorted(http_by_service.items()):
        if svc in SKIP_SERVICES:
            continue
        if service_filter and service_filter != svc:
            continue

        lines.append(f"\n### Service: {svc}\n")
        py_methods = py_by_service.get(svc, {})

        for name, req in requests.items():
            if name == "Token":
                continue

            live_tag = ""
            if live_index is not None:
                literal, generic = live_index
                if live_matches(req.verb, req.path, literal, generic):
                    counts["live_ok"] += 1
                else:
                    counts["live_stale"] += 1
                    live_tag = "  **[LIVE: not found on running server]**"

            snake = to_snake(name)
            cands = [snake, f"_async_{snake}"]
            for prefix in ("glossary_", "asset_", "location_", "project_",
                           "collection_", "actor_"):
                if snake.startswith(prefix):
                    stem = snake[len(prefix):]
                    cands += [stem, f"_async_{stem}"]
            if snake in NAME_OVERRIDES:
                ov = NAME_OVERRIDES[snake]
                cands += [ov, f"_async_{ov}"]

            match = next((c for c in cands if c in py_methods), None)

            if not match:
                elsewhere = next((c for c in cands if c in flat), None)
                by_path_hit = by_path.get((req.verb, req.path))
                if not by_path_hit:
                    # Fall back to a trailing-wildcard match: several .http
                    # entries are worked examples of one generic SDK method
                    # whose final path segment is a runtime value (e.g.
                    # get-valid-metadata-values/{severityLevel} vs the SDK's
                    # own get-valid-metadata-values/{property_name}) - a byte
                    # match on the whole path is the wrong bar here, same
                    # reasoning as paths_compatible() for the direct-match
                    # branch above.
                    for (v, p), hits in by_path.items():
                        if v == req.verb and trailing_wildcard_match(p, req.path):
                            by_path_hit = hits
                            break
                if elsewhere:
                    counts["elsewhere"] += 1
                    lines.append(f"- {name}: ELSEWHERE -> `{flat[elsewhere][0]}.py`{live_tag}")
                elif by_path_hit:
                    counts["renamed"] += 1
                    hits = ", ".join(f"`{s}.py`:`{m}`" for s, m in by_path_hit)
                    # A path match says nothing about the body: the IT-profile
                    # role and profile-identity detaches (ISSUE-163) matched
                    # here and sent the wrong body class unchecked.
                    renamed_issues = [
                        f"`{m}`: {i}" for s, m in by_path_hit
                        for i in compare(py_by_service[s][m], req)]
                    if renamed_issues:
                        counts["mismatch"] += 1
                        defects += 1
                        lines.append(f"- {name}: MISMATCH (renamed) -> {hits}{live_tag}")
                        lines += [f"    - {i}" for i in renamed_issues]
                    else:
                        lines.append(f"- {name}: RENAMED -> {hits}{live_tag}")
                else:
                    counts["missing"] += 1
                    lines.append(f"- {name}: MISSING  (`{req.verb} {req.path}`){live_tag}")
                continue

            check = match if match.startswith("_async_") else f"_async_{match}"
            d = py_methods.get(check) or py_methods[match]

            issues = compare(d, req)

            if issues:
                counts["mismatch"] += 1
                defects += 1
                lines.append(f"- {name}: MISMATCH `{match}`{live_tag}")
                lines += [f"    - {i}" for i in issues]
            else:
                counts["ok"] += 1
                if not quiet or live_tag:
                    lines.append(f"- {name}: OK{live_tag}")

    # ---- Java ground-truth pass -------------------------------------------
    java_rows: list[str] = []
    java_soft: list[str] = []
    java_ignored: list[str] = []
    unknown_rows: list[str] = []
    http_vs_java: list[str] = []
    java_missing: list[str] = []
    field_rows: list[str] = []
    client_rows: list[str] = []
    model_gaps: dict[tuple[str, str], set[str]] = {}
    gap_methods: dict[tuple[str, str], list[str]] = defaultdict(list)

    def check_fields(svc: str, m: str, d: PyMethod, declared: set[str]) -> None:
        """Fields the SDK model can send that the class Egeria instantiates
        does not declare are dropped silently (ignoreUnknown=true)."""
        for sent in sorted(d.body_class):
            sdk = model_fields(sent)
            if not sdk:
                continue
            for decl in sorted(declared):
                # Under a polymorphic base Jackson builds the class named by
                # "class" when it is assignable; otherwise the declared one.
                polymorphic = any(a in java.polymorphic for a in java.ancestors(decl))
                target = sent if (polymorphic and java.accepts(decl, sent)) else decl
                known = java.json_fields(target)
                if known is None:
                    continue
                dropped = sdk - known
                if not dropped:
                    continue
                model_gaps.setdefault((sent, target), set()).update(dropped)
                gap_methods[(sent, target)].append(f"{svc}.{m.removeprefix('_async_')}")
                mapping = HELPER_FIELDS.get(d.helper or "", ([], {}))[1]
                # A passed parameter is lost only if every key it can fill is dropped.
                set_here = sorted({k for p in d.passed if mapping.get(p) and mapping[p] <= dropped
                                   for k in mapping[p]})
                if set_here:
                    field_rows.append(
                        f"- `{svc}.py:{d.lineno}` `{m}` `{d.verb} {d.path}`: sets "
                        f"{', '.join(f'`{x}`' for x in set_here)}, which {target} does not have "
                        f"(sent as {sent})")

    if java is not None:
        # Names of pyegeria's own Python classes (e.g. the SpecificationProperties
        # OMVS client, or FindPropertyNamesRequestBody, a local model) appear as
        # strings in __all__ lists; they are not wire class names.
        py_classes = {n.name for f in glob.glob("pyegeria/**/*.py", recursive=True)
                      for n in ast.walk(ast.parse(open(f, encoding="utf-8").read()))
                      if isinstance(n, ast.ClassDef)}
        for svc, ms in sorted(py_by_service.items()):
            if service_filter and service_filter != svc:
                continue
            for m, d in sorted(ms.items()):
                if not (m.startswith("_async_") and d.verb and d.path):
                    continue
                declared: set[str] = set()
                mapped = False
                for p in (d.all_paths or [d.path]):
                    hit = java.lookup(d.verb, p) if p else None
                    if hit is not None:
                        mapped = True
                        declared |= {b for b in hit if b}
                if not mapped and "{" not in d.path.split("/")[1] and d.path.count("/") > 1:
                    # With --live, the running platform's OpenAPI doc settles it:
                    # the Java scan can miss a mapping it cannot parse.
                    tag = ""
                    if live_index is not None:
                        tag = ("  **[LIVE: served, so a Java-scan false positive]**"
                               if live_matches(d.verb, d.path, *live_index)
                               else "  **[LIVE: absent, so a confirmed 404]**")
                    # An endpoint can move between view services with the same tail
                    # (e.g. process-step links went to action-author); say where.
                    tail = "/" + "/".join(d.path.split("/")[2:])
                    moved = sorted({p for (v, p) in java.endpoints
                                    if v == d.verb and p.endswith(tail) and p != d.path})
                    if moved:
                        tag += f"  **[MOVED? Egeria serves `{moved[0]}`" + (
                            f" (+{len(moved) - 1} more)" if len(moved) > 1 else "") + "]**"
                    java_missing.append(f"- `{svc}.py:{d.lineno}` `{m}` `{d.verb} {d.path}`{tag}")
                if not d.body_class:
                    continue
                if not declared:
                    continue
                if d.body_source == "helper":
                    check_fields(svc, m, d, declared)
                if any(java.accepts(decl, sent) for decl in declared for sent in d.body_class):
                    counts["java_ok"] += 1
                    continue
                row = (f"- `{svc}.py:{d.lineno}` `{m}` `{d.verb} {d.path}`: sends "
                       f"{'|'.join(sorted(d.body_class))}, Java declares "
                       f"{'|'.join(sorted(declared))}")
                rejected = all(java.rejects(decl, sent) for decl in declared for sent in d.body_class)
                if d.body_source != "helper":
                    java_soft.append(row)
                elif rejected:
                    java_rows.append(row)
                else:
                    java_ignored.append(row)

        # Dr.Egeria and the CLI build bodies too (curation.py's Retention spec
        # sent the non-existent RetentionClassificationProperties, ISSUE-163).
        omvs_files = sorted(glob.glob(f"{OMVS_DIR}/*.py")) + [SERVER_CLIENT]
        other_files = sorted(glob.glob("md_processing/**/*.py", recursive=True)
                             + glob.glob("commands/**/*.py", recursive=True))
        for pf in omvs_files + ([] if service_filter else other_files):
            svc = os.path.basename(pf).replace(".py", "").replace("_omvs", "").replace("_", "-")
            if service_filter and service_filter != svc:
                continue
            for lineno, cls, bad in client_drops(pf):
                client_rows.append(f"- `{pf}:{lineno}` {cls}: "
                                   f"{', '.join(f'`{k}`' for k in bad)} not read by the model")
            seen: set[str] = set()
            for lineno, cls in class_constants(pf):
                if cls in java.known_classes or cls in py_classes or cls in seen:
                    continue
                seen.add(cls)
                unknown_rows.append(f"- `{pf}:{lineno}`: `{cls}` is not an Egeria Java class")

        for svc, requests in sorted(http_by_service.items()):
            if service_filter and service_filter != svc:
                continue
            for name, req in requests.items():
                if not (req.body_class and req.body_class.endswith("RequestBody")):
                    continue
                hit = java.lookup(req.verb, req.path)
                declared = {b for b in (hit or ()) if b}
                if declared and not any(java.accepts(decl, req.body_class) for decl in declared):
                    http_vs_java.append(
                        f"- {svc}: {name} `{req.verb} {req.path}`: .http says "
                        f"{req.body_class}, Java declares {'|'.join(sorted(declared))}")

        lines.append("\n## Java ground truth (Spring @RequestBody types)\n")
        lines.append(f"_Source: `{java_dir}`._\n")
        lines.append("### JAVA-BODY REJECTED: the endpoint refuses the body class the SDK sends (HTTP 400)\n")
        lines.append("_The declared class sits under a `@JsonTypeInfo(property=\"class\")` base, so "
                     "`class` is a type id and a non-assignable value fails deserialisation._\n")
        lines.extend(java_rows or ["_none_"])
        lines.append("\n### JAVA-BODY CLASS-IGNORED: a different class, but Egeria ignores `class` here\n")
        lines.append("_No `@JsonTypeInfo` on the declared class, so fields map by name. Harmless unless "
                     "the SDK relies on a field only its own class has; that field is silently dropped._\n")
        lines.extend(java_ignored or ["_none_"])
        lines.append("\n### JAVA-BODY (low confidence): the method's own type hint disagrees; "
                     "it posts whatever the caller passes\n")
        lines.extend(java_soft or ["_none_"])
        lines.append("\n### UNKNOWN-CLASS: SDK names a Properties/RequestBody class Egeria does not have\n")
        lines.extend(unknown_rows or ["_none_"])
        lines.append("\n### FIELD-DROP: the method sets a field the server-side class does not have\n")
        lines.append("_Egeria's DTOs are `@JsonIgnoreProperties(ignoreUnknown=true)`, so the field is "
                     "discarded without an error and the call runs as if it had not been set._\n")
        lines.extend(sorted(set(field_rows)) or ["_none_"])
        lines.append("\n### CLIENT-DROP: keys pyegeria's own model discards before sending\n")
        lines.append("_A dict names a pyegeria request model via `class`, but a key matches neither a "
                     "field name nor its alias, so Pydantic (`extra='ignore'`) drops it silently._\n")
        lines.extend(client_rows or ["_none_"])
        lines.append("\n### MODEL-FIELD gaps (review): pyegeria model fields the Java class lacks\n")
        lines.append("_Dropped whenever a caller sets them. A near-miss spelling (`cascadeDelete` vs "
                     "`cascadedDelete`) is a bug; a pyegeria-only convenience field may be intended._\n")
        for (sent, target), gap in sorted(model_gaps.items()):
            users = sorted(set(gap_methods[(sent, target)]))
            eg = ", ".join(users[:3]) + (f" (+{len(users) - 3} more)" if len(users) > 3 else "")
            lines.append(f"- {sent} -> {target}: {', '.join(f'`{x}`' for x in sorted(gap))}  \n"
                         f"  used by {len(users)}: {eg}")
        if not model_gaps:
            lines.append("_none_")
        lines.append("\n### JAVA-MISSING (review): no Spring mapping for this verb+path\n")
        lines.append("_Removed or renamed in Egeria, or an endpoint the SDK guessed. Static path "
                     "resolution can also miss a runtime-built segment, so confirm before changing. "
                     "Run with `--live` to check each one against the platform's OpenAPI doc._\n")
        lines.extend(java_missing or ["_none_"])
        lines.append("\n### HTTP-vs-JAVA (informational): the .http file disagrees with Java\n")
        lines.extend(http_vs_java or ["_none_"])
        lines.append("")
        defects += len(java_rows) + len(unknown_rows) + len(set(field_rows)) + len(client_rows)
        counts["java_body"] = len(java_rows)
        counts["unknown_class"] = len(unknown_rows)

    header = [
        "# OMVS Audit Report",
        "",
        f"Ground truth: `{HTTP_DIR}` ({len(http_files)} collections)",
        f"Subject: `{OMVS_DIR}` ({len(py_by_service)} modules)",
        "",
        "| Result | Count |",
        "|---|---|",
        f"| OK | {counts['ok']} |",
        f"| Mismatch (verb/path/body) | {counts['mismatch']} |",
        f"| Missing | {counts['missing']} |",
        f"| Renamed (implemented, verb+path matches under a different name) | {counts['renamed']} |",
        f"| Found in another module | {counts['elsewhere']} |",
        f"| URL lint | {counts['lint']} |",
    ]
    if java is not None:
        header += [
            f"| Java-verified body classes | {counts['java_ok']} |",
            f"| JAVA-BODY REJECTED (helper sends a class the endpoint refuses) | {len(java_rows)} |",
            f"| JAVA-BODY CLASS-IGNORED (different class, `class` ignored by Egeria) | {len(java_ignored)} |",
            f"| JAVA-BODY low confidence (type hint only) | {len(java_soft)} |",
            f"| UNKNOWN-CLASS | {len(unknown_rows)} |",
            f"| FIELD-DROP (method sets a field Egeria discards) | {len(set(field_rows))} |",
            f"| CLIENT-DROP (key pyegeria's model discards before sending) | {len(client_rows)} |",
            f"| MODEL-FIELD gaps (model/Java class pairs; review) | {len(model_gaps)} |",
            f"| JAVA-MISSING (no Spring mapping; review) | {len(java_missing)} |",
            f"| HTTP-vs-JAVA disagreements (informational) | {len(http_vs_java)} |",
        ]
    if live_index is not None:
        header += [
            f"| Live-verified against {live_url} | {counts['live_ok']} |",
            f"| Live-stale (not found on running server) | {counts['live_stale']} |",
        ]
    header.append("")

    os.makedirs(os.path.dirname(os.path.abspath(report_path)), exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(header + lines) + "\n")

    print(f"Audit complete -> {report_path}")
    print(f"  OK={counts['ok']} mismatch={counts['mismatch']} "
          f"missing={counts['missing']} elsewhere={counts['elsewhere']} "
          f"lint={counts['lint']}")
    if java is not None:
        print(f"  java_ok={counts['java_ok']} java_rejected={len(java_rows)} "
              f"java_class_ignored={len(java_ignored)} "
              f"java_soft={len(java_soft)} unknown_class={len(unknown_rows)} "
              f"java_missing={len(java_missing)} field_drop={len(set(field_rows))} "
              f"model_gaps={len(model_gaps)} client_drop={len(client_rows)} "
              f"http_vs_java={len(http_vs_java)}")
    if live_index is not None:
        print(f"  live_ok={counts['live_ok']} live_stale={counts['live_stale']}")
    return 1 if defects else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", default="reports/omvs_audit_report.md", help="output path (reports/ is gitignored)")
    ap.add_argument("--service", help="audit a single service, e.g. location-arena")
    ap.add_argument("--quiet", action="store_true", help="omit OK rows from the report")
    ap.add_argument(
        "--http-dir",
        default=os.environ.get("PYEGERIA_HTTP_DIR", HTTP_DIR),
        help="path to the .http ground-truth collections (gitignored; "
             "defaults to $PYEGERIA_HTTP_DIR or the in-repo location)",
    )
    ap.add_argument(
        "--live",
        nargs="?", const=os.environ.get("PYEGERIA_PLATFORM_URL", "https://localhost:9443"),
        default=None, metavar="URL",
        help="also cross-check every .http request against a running "
             "platform's live OpenAPI doc (GET {URL}/v3/api-docs), accounting "
             "for Egeria's generic {urlMarker}-shared endpoints. Defaults to "
             "$PYEGERIA_PLATFORM_URL or https://localhost:9443 if given with "
             "no value. Best-effort: unreachable just skips live verification.",
    )
    ap.add_argument(
        "--live-verify-tls", action="store_true",
        help="verify TLS when fetching --live (default: off, for self-signed "
             "local dev platforms)",
    )
    ap.add_argument(
        "--java-dir", default=JAVA_DIR_DEFAULT,
        help="Egeria Java checkout used as a second ground truth for request-body "
             "classes and class names (defaults to $EGERIA_JAVA_DIR or "
             "~/localGit/egeria-v6/egeria; skipped with a warning if absent)",
    )
    ap.add_argument("--no-java", action="store_true", help="skip the Java checks")
    args = ap.parse_args()
    return audit(args.service, args.report, args.quiet, args.http_dir,
                 live_url=args.live, live_insecure=not args.live_verify_tls,
                 java_dir=None if args.no_java else args.java_dir)


if __name__ == "__main__":
    sys.exit(main())
