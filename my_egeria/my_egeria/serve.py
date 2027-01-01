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

If the portal's answer also names a "session", the person is known only as long as that
sign-in lasts: this server asks the portal about it (POST {"session": ...} to the same
address, 200 while it lasts) and, once it has ended, closes the app and refuses the browser.

  MY_EGERIA_SIGN_IN_URL (optional) -- the portal's sign-in page, e.g. /login

With MY_EGERIA_SIGN_IN_URL set, nobody gets in without a handover: every address here,
the WebSocket included, needs a valid cookie, and the default user is never used. A
browser that opens the page without one is sent to the sign-in page.

The page's asset and WebSocket URLs follow the address each browser actually used, so
the same container works whatever hostname it is reached by (localhost, the machine's
name, a demo site). Behind a proxy (X-Forwarded-Host present) only the *path* and the
default scheme come from the public URL; the host comes from the request.

The apps run with the same Python interpreter as this entry point, so this works
wherever pyegeria is installed (no `textual` CLI from textual-dev needed).

Author: Dan Wolfson
"""
import asyncio
import contextvars
import logging
import os
import re
import secrets
import sys
import time
from contextlib import suppress
from dataclasses import dataclass
from urllib.parse import urlsplit

# host[:port] or [ipv6][:port]
_VALID_HOST = re.compile(r"^(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?)(:\d{1,5})?$")

APPS = {
    # name: (module run with `python -m`, port env var, default port, public URL env var)
    "My Profile": ("my_egeria.my_profile", "MY_PROFILE_PORT", "8020", "MY_PROFILE_PUBLIC_URL"),
}


def _command(module: str) -> str:
    """Shell command that runs the given module with this interpreter (`python -m module`).

    exec: the app replaces the shell, so killing the process kills the app and not only its shell.
    """
    return f'{"" if sys.platform == "win32" else "exec "}"{sys.executable}" -m {module}'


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
SESSION_CHECK_SECONDS = 15  # how often a portal is asked whether a person is still signed in
SESSION_GRACE_SECONDS = 120  # how long a person is still let in while the portal can't be asked
STOP_SECONDS = 5  # how long an app gets to quit by itself

# The EGERIA_USER settings of the browser connection being served; None: the server's own
_person_env: contextvars.ContextVar[dict | None] = contextvars.ContextVar("my_egeria_person_env", default=None)

_REOPEN_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>My Egeria</title></head>
<body style="font-family:sans-serif;margin:3rem"><h1>Open My Egeria from the Portal again</h1>
<p>My Egeria no longer knows who you are: it was opened too long ago, or it has restarted since.</p>
</body></html>"""


async def _ask_portal(url: str, question: dict) -> tuple[int, dict]:
    """POST question to the portal; (status, answer), with status 0 if it can't be reached or doesn't answer in JSON."""
    import aiohttp

    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            async with session.post(url, json=question) as response:
                answer = await response.json() if response.status == 200 else {}
                return response.status, answer if isinstance(answer, dict) else {}
    except (aiohttp.ClientError, TimeoutError, ValueError) as error:
        # The type only: an error's text could repeat what was sent
        logging.getLogger(__name__).warning("the portal couldn't be asked: %s", type(error).__name__)
        return 0, {}


@dataclass
class _Person:
    """Someone a portal handed over: who they are, until when, and the portal sign-in they depend on, if any."""

    env: dict[str, str]
    expires: float
    session: str | None = None
    checked: float = 0.0  # when the portal last said the sign-in still lasts


async def redeem_ticket(url: str, ticket: str) -> _Person | None:
    """Exchange a portal's one-time ticket for the person it stands for.

    Returns None if the portal refuses the ticket, can't be reached or answers with something else.
    """
    _, answer = await _ask_portal(url, {"ticket": ticket})
    user_id, password, session = (answer.get(key) for key in ("user_id", "password", "session"))
    if not (isinstance(user_id, str) and user_id and isinstance(password, str) and password
            and (session is None or isinstance(session, str) and session)):
        return None
    now = time.monotonic()
    return _Person({"EGERIA_USER": user_id, "EGERIA_USER_PASSWORD": password},
                   expires=now + HANDOVER_HOURS * 3600, session=session, checked=now)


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

        async def stop(self) -> None:
            """Stop the app; one that doesn't quit in time is killed, so a sign-out always ends it."""
            # On a timeout AppService.stop() just returns, so ask the process itself whether it is gone
            with suppress(TimeoutError):
                await asyncio.wait_for(super().stop(), STOP_SECONDS)
            if self._process is not None and self._process.returncode is None:
                try:
                    await asyncio.wait_for(self._process.wait(), 1)
                except TimeoutError:
                    self._process.kill()

    # Server.handle_websocket builds AppService by this name and offers no other way to choose the class
    serve_module.AppService = _PersonAppService

    class _RequestAwareServer(Server):
        """textual-serve Server whose page URLs follow the address the browser used."""

        def __init__(self, *args, **kwargs):
            """Create the server, remembering the configured public_url for per-request rewriting."""
            super().__init__(*args, **kwargs)
            self._configured_public_url = kwargs.get("public_url")
            self._handover_url = os.getenv("MY_EGERIA_HANDOVER_URL") or None
            self._sign_in_url = os.getenv("MY_EGERIA_SIGN_IN_URL") or None
            self._people: dict[str, _Person] = {}  # by cookie value

        async def _make_app(self):
            """The usual web application, with the sign-in check in front of every address."""
            app = await super()._make_app()
            app.middlewares.append(self._check_sign_in)
            return app

        @web.middleware
        async def _check_sign_in(self, request, handler):
            """With a sign-in page set, let only handed-over people in; a browser opening the page is sent there."""
            taking_handover = self._handover_url and request.path == "/" and "handover" in request.query
            if self._sign_in_url and not taking_handover:
                try:
                    await self._person(request, max_age=SESSION_CHECK_SECONDS)
                except web.HTTPForbidden:
                    if request.path != "/":
                        raise
                    return self._refuse(request)
            return await handler(request)

        def _cookie_path(self, request) -> str:
            """The path this app is published under, which its cookie is kept to."""
            return urlsplit(public_url_for_request(
                request.scheme, request.host, request.headers, self._configured_public_url)).path + "/"

        def _refuse(self, request):
            """Send the browser to the portal's sign-in page, or say that it must come from the portal again."""
            response = web.HTTPFound(self._sign_in_url) if self._sign_in_url else \
                web.Response(status=403, text=_REOPEN_PAGE, content_type="text/html")
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.del_cookie(HANDOVER_COOKIE, path=self._cookie_path(request))
            return response

        async def _still_signed_in(self, person: _Person, max_age: float = 0.0) -> bool:
            """Whether the person's time isn't up and the portal still knows their sign-in, if they depend on one.

            An answer less than max_age seconds old is used again. While the portal can't be asked, its last
            answer counts for SESSION_GRACE_SECONDS.
            """
            now = time.monotonic()
            if person.expires < now:
                return False
            if person.session is None or now - person.checked < max_age:
                return True
            status, _ = await _ask_portal(self._handover_url, {"session": person.session})
            if status == 200:
                person.checked = now
            elif status and status < 500:
                person.expires = 0.0  # ended: nobody needs to ask again
            return status == 200 or (person.expires > 0 and now - person.checked < SESSION_GRACE_SECONDS)

        async def _person(self, request, max_age: float = 0.0) -> _Person | None:
            """The person this browser was handed over as, or None for the default user.

            Raises 403 for a cookie that isn't (or is no longer) valid and, with a sign-in page set, without one.
            """
            cookie = request.cookies.get(HANDOVER_COOKIE) if self._handover_url else None
            if not cookie and not self._sign_in_url:
                return None
            person = self._people.get(cookie or "")
            if person is None or not await self._still_signed_in(person, max_age):
                raise web.HTTPForbidden(text=_REOPEN_PAGE, content_type="text/html")
            return person

        async def _take_handover(self, request):
            """Redeem the ticket in ?handover=, set the cookie and redirect to the address without the ticket."""
            self._people.pop(request.cookies.get(HANDOVER_COOKIE, ""), None)
            ticket = request.query["handover"]
            person = await redeem_ticket(self._handover_url, ticket) if ticket else None
            if person is None and (ticket or self._sign_in_url):
                return self._refuse(request)
            path = self._cookie_path(request)
            response = web.HTTPFound("./")
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
            if person is None:
                response.del_cookie(HANDOVER_COOKIE, path=path)
                return response
            now = time.monotonic()
            self._people = {k: v for k, v in self._people.items() if v.expires >= now}
            cookie = secrets.token_urlsafe(32)
            self._people[cookie] = person
            public_url = public_url_for_request(
                request.scheme, request.host, request.headers, self._configured_public_url)
            # Lax: another site's page can't open the app's WebSocket as this person
            response.set_cookie(HANDOVER_COOKIE, cookie, path=path, httponly=True, samesite="Lax",
                                secure=public_url.startswith("https:"))
            return response

        async def _close_at_sign_out(self, person: _Person, serving: asyncio.Task) -> None:
            """Stop serving a connection once its person's time is up or their portal sign-in has ended.

            A check that fails in a way nobody expected stops it too: without checks, the app would stay open.
            """
            try:
                while await self._still_signed_in(person):
                    await asyncio.sleep(SESSION_CHECK_SECONDS)
            except asyncio.CancelledError:  # the connection ended by itself
                raise
            except Exception as error:  # the type only, as in _ask_portal
                logging.getLogger(__name__).error("the sign-in check failed: %s", type(error).__name__)
            serving.cancel()

        async def handle_websocket(self, request):
            """Start the app for this browser connection, as the person the portal handed over, if any."""
            person = await self._person(request)
            _person_env.set(person.env if person else None)
            if person is None:
                return await super().handle_websocket(request)
            # Server.handle_websocket answers a cancel by stopping the app and closing the connection
            watch = asyncio.create_task(self._close_at_sign_out(person, asyncio.current_task()))
            try:
                return await super().handle_websocket(request)
            finally:
                watch.cancel()

        async def handle_index(self, request):
            """Serve the index page with public_url temporarily set from the request's scheme, host and proxy headers."""
            if self._handover_url:
                if "handover" in request.query:
                    return await self._take_handover(request)
                await self._person(request)  # refuse an unknown cookie here, where the page can say so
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

