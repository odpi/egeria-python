"""
SPDX-License-Identifier: Apache-2.0
Copyright Contributors to the ODPi Egeria project.

Entry point for running the My Profile Textual app in a browser.

Local browser mode (textual-serve): each browser connection gets its own app process.
  serve_my_profile
  MY_EGERIA_HOST        (default: 0.0.0.0)   -- host to listen on
  MY_PROFILE_PORT       (default: 8020)      -- port to listen on
  MY_PROFILE_PUBLIC_URL / MY_EGERIA_PUBLIC_URL (optional) -- where the app is published
                        behind a reverse proxy, e.g. https://example.com/my-egeria;
                        MY_EGERIA_PUBLIC_URL is used if MY_PROFILE_PUBLIC_URL isn't set

  MY_EGERIA_HANDOVER_URL (optional) -- where a portal redeems its handover tickets

With MY_EGERIA_HANDOVER_URL set, a portal can open the app as the person its visitor
picked: it sends the browser to ?handover=<one-time ticket>, this server redeems the
ticket with the portal (POST {"ticket": ...} -> {"user_id", "password"}) and remembers
the person under a random cookie. The browser never sees the password. A ticket or
cookie that isn't valid is refused, never treated as the default user. ?handover= with
no ticket goes back to the default user (EGERIA_USER).

The page's asset and WebSocket URLs follow the address each browser actually used, so
the same container works whatever hostname it is reached by (localhost, the machine's
name, a demo site). Behind a proxy (X-Forwarded-Host present) only the *path* and the
default scheme come from the public URL; the host comes from the request.

The apps run with the same Python interpreter as this entry point, so this works
wherever pyegeria is installed (no `textual` CLI from textual-dev needed).

Author: Dan Wolfson
"""
import contextvars
import logging
import os
import re
import secrets
import sys
import time
from urllib.parse import urlsplit

# host[:port] or [ipv6][:port]
_VALID_HOST = re.compile(r"^(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?)(:\d{1,5})?$")

APPS = {
    # name: (module run with `python -m`, port env var, default port, public URL env var)
    "My Profile": ("my_egeria.my_profile", "MY_PROFILE_PORT", "8020", "MY_PROFILE_PUBLIC_URL"),
}


def _command(module: str) -> str:
    """Shell command that runs the given module with this interpreter (`python -m module`)."""
    return f'"{sys.executable}" -m {module}'


def public_url_for_request(scheme: str, host: str, headers, configured_public_url: str | None) -> str:
    """The base URL a browser should use for this page's assets and WebSocket.

    textual-serve builds every URL in the page from one fixed public_url, so a page
    reached by a different hostname than the configured one points the browser at
    another origin, which the page's CSP blocks: the page then shows only its title.
    Behind a proxy (X-Forwarded-Host), keep the configured path and default scheme
    but use the host the browser used; on a direct connection use the request's own
    scheme and host, with no path prefix.
    """
    forwarded_host = headers.get("X-Forwarded-Host")
    if forwarded_host or headers.get("X-Forwarded-For"):
        # Use the first X-Forwarded-Host entry that is a real host name: proxies append
        # entries, and a misconfigured one can add junk (egeria-workspaces' Apache sends
        # "i=99, localhost:8843" from `RequestHeader set X-Forwarded-Host "%{Host}i"`).
        # Fall back to Host, which is the browser's host under ProxyPreserveHost On.
        candidates = [h.strip() for h in (forwarded_host or "").split(",")]
        public_host = next((h for h in candidates if _VALID_HOST.match(h)), host)
        configured = urlsplit(configured_public_url) if configured_public_url else None
        forwarded_proto = headers.get("X-Forwarded-Proto")
        base_scheme = (forwarded_proto.split(",")[0].strip() if forwarded_proto else None) \
            or (configured.scheme if configured and configured.scheme else None) or scheme
        path = configured.path.rstrip("/") if configured else ""
        return f"{base_scheme}://{public_host}{path}"
    return f"{scheme}://{host}"


HANDOVER_COOKIE = "my_egeria_person"
HANDOVER_HOURS = 12  # how long a handed-over person is remembered

# The EGERIA_USER settings of the browser connection being served; None: the server's own
_person_env: contextvars.ContextVar[dict | None] = contextvars.ContextVar("my_egeria_person_env", default=None)

_REOPEN_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>My Egeria</title></head>
<body style="font-family:sans-serif;margin:3rem"><h1>Open My Egeria from the Portal again</h1>
<p>My Egeria no longer knows who you are: it was opened too long ago, or it has restarted since.</p>
</body></html>"""


async def redeem_ticket(url: str, ticket: str) -> dict | None:
    """Exchange a portal's one-time ticket for the person it stands for.

    Returns {"EGERIA_USER": ..., "EGERIA_USER_PASSWORD": ...}, or None if the portal refuses
    the ticket, can't be reached or answers with something else.
    """
    import aiohttp

    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            async with session.post(url, json={"ticket": ticket}) as response:
                if response.status != 200:
                    return None
                person = await response.json()
        user_id, password = person["user_id"], person["password"]
    except (aiohttp.ClientError, TimeoutError, ValueError, KeyError, TypeError) as error:
        # The type only: an error's text could repeat what was sent
        logging.getLogger(__name__).warning("handover ticket not redeemed: %s", type(error).__name__)
        return None
    if not (isinstance(user_id, str) and user_id and isinstance(password, str) and password):
        return None
    return {"EGERIA_USER": user_id, "EGERIA_USER_PASSWORD": password}


def _server_class():
    """Build and return a textual-serve Server subclass that sets public_url per request.

    Defined lazily so textual_serve is only imported when serving.
    """
    from aiohttp import web
    from textual_serve import server as serve_module
    from textual_serve.app_service import AppService
    from textual_serve.server import Server

    class _PersonAppService(AppService):
        """AppService whose app process runs as the person of the connection that started it."""

        def _build_environment(self, width: int = 80, height: int = 24) -> dict[str, str]:
            """The usual environment, with the handed-over person's user and password, if there is one."""
            return {**super()._build_environment(width=width, height=height), **(_person_env.get() or {})}

    # Server.handle_websocket builds AppService by this name and offers no other way to choose the class
    serve_module.AppService = _PersonAppService

    class _RequestAwareServer(Server):
        """textual-serve Server whose page URLs follow the address the browser used."""

        def __init__(self, *args, **kwargs):
            """Create the server, remembering the configured public_url for per-request rewriting."""
            super().__init__(*args, **kwargs)
            self._configured_public_url = kwargs.get("public_url")
            self._handover_url = os.getenv("MY_EGERIA_HANDOVER_URL") or None
            self._people: dict[str, tuple[float, dict]] = {}  # cookie value: (expires, person's environment)

        def _person(self, request) -> dict | None:
            """The person this browser was handed over as; None without a cookie. Raises 403 for an unknown cookie."""
            cookie = request.cookies.get(HANDOVER_COOKIE) if self._handover_url else None
            if not cookie:
                return None
            expires, person = self._people.get(cookie, (0.0, {}))
            if expires < time.monotonic():
                raise web.HTTPForbidden(text=_REOPEN_PAGE, content_type="text/html")
            return person

        async def _take_handover(self, request):
            """Redeem the ticket in ?handover=, set the cookie and redirect to the address without the ticket."""
            self._people.pop(request.cookies.get(HANDOVER_COOKIE, ""), None)
            base = urlsplit(public_url_for_request(
                request.scheme, request.host, request.headers, self._configured_public_url))
            path = f"{base.path}/"
            ticket = request.query["handover"]
            person = await redeem_ticket(self._handover_url, ticket) if ticket else None
            if ticket and person is None:
                response = web.Response(status=403, text=_REOPEN_PAGE, content_type="text/html")
            else:
                response = web.HTTPFound("./")
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
            if person is None:
                response.del_cookie(HANDOVER_COOKIE, path=path)
                return response
            now = time.monotonic()
            self._people = {k: v for k, v in self._people.items() if v[0] >= now}
            cookie = secrets.token_urlsafe(32)
            self._people[cookie] = (now + HANDOVER_HOURS * 3600, person)
            # Lax: another site's page can't open the app's WebSocket as this person
            response.set_cookie(HANDOVER_COOKIE, cookie, path=path, httponly=True, samesite="Lax",
                                secure=base.scheme == "https")
            return response

        async def handle_websocket(self, request):
            """Start the app for this browser connection, as the person the portal handed over, if any."""
            _person_env.set(self._person(request))
            return await super().handle_websocket(request)

        async def handle_index(self, request):
            """Serve the index page with public_url temporarily set from the request's scheme, host and proxy headers."""
            if self._handover_url:
                if "handover" in request.query:
                    return await self._take_handover(request)
                self._person(request)  # refuse an unknown cookie here, where the page can say so
            # Server.handle_index builds every URL from self.public_url synchronously
            # (no await while building), so swapping it per request can't interleave
            # with another request.
            configured = self.public_url
            self.public_url = public_url_for_request(
                request.scheme, request.host, request.headers, self._configured_public_url)
            try:
                return await super().handle_index(request)
            finally:
                self.public_url = configured

    return _RequestAwareServer


def _serve(name: str) -> None:
    """Serve the named app from APPS in the browser, taking host, port and public URL from the environment."""
    module, port_env, default_port, public_url_env = APPS[name]
    _server_class()(
        _command(module),
        host=os.getenv("MY_EGERIA_HOST", "0.0.0.0"),
        port=int(os.getenv(port_env, default_port)),
        title=name,
        # MY_EGERIA_PUBLIC_URL is what egeria-workspaces' my-profile container sets
        # (one app per container), so honour it as a fallback.
        public_url=os.getenv(public_url_env) or os.getenv("MY_EGERIA_PUBLIC_URL") or None,
    ).serve()


def serve_my_profile() -> None:
    """Console entry point: serve the My Profile app in the browser (port MY_PROFILE_PORT, default 8020)."""
    _serve("My Profile")

