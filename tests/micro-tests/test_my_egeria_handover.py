"""
serve_my_profile: a portal can open My Egeria as the person its visitor picked.

The portal sends the browser to ?handover=<ticket>; the server redeems the ticket with the
portal and runs the app as that person. A bad ticket or an unknown cookie must be refused,
never served as the default user. On a site that needs a sign-in, nobody gets in without a
handover, and the app closes when the person signs out of the portal.
"""
import asyncio
import os
import sys
from dataclasses import replace
from pathlib import Path

import pytest
import pytest_asyncio
from aiohttp import WSMsgType, web
from aiohttp.test_utils import TestClient, TestServer

from my_egeria.serve import HANDOVER_COOKIE, _server_class

PEOPLE = {"t-erin": "erinoverview", "t-callie": "calliequartile"}
# Stands in for the app: textual-serve waits for __GANGLION__, then passes on D packets
APP = ("import os,struct,sys,time;o=sys.stdout.buffer;o.write(b'__GANGLION__\\n');"
       "d=(os.environ['EGERIA_USER']+'/'+os.environ['EGERIA_USER_PASSWORD']).encode();"
       "o.write(b'D'+struct.pack('>I',len(d))+d);o.flush();time.sleep(5)")


@pytest_asyncio.fixture
async def site(tmp_path, monkeypatch):
    """(client, tickets): My Egeria's server with a pretend portal that redeems each ticket once."""
    tickets = dict(PEOPLE)
    sessions = {}  # ticket: the portal sign-in it was made in, if the portal has any

    async def redeem(request):
        question = await request.json()
        if "session" in question:
            return web.json_response({}) if question["session"] in sessions.values() else web.Response(status=404)
        user = tickets.pop(question["ticket"], None)
        session = {"session": sessions[question["ticket"]]} if question["ticket"] in sessions else {}
        return web.json_response({"user_id": user, "password": f"pw-{user}", **session}) if user \
            else web.Response(status=404)

    portal_app = web.Application()
    portal_app.router.add_post("/redeem", redeem)
    script = tmp_path / "app.py"
    script.write_text(APP)
    monkeypatch.setenv("EGERIA_USER", "peterprofile")
    monkeypatch.setenv("EGERIA_USER_PASSWORD", "pw-default")
    async with TestServer(portal_app) as portal:
        monkeypatch.setenv("MY_EGERIA_HANDOVER_URL", str(portal.make_url("/redeem")))
        server = _server_class()(f'exec "{sys.executable}" "{script}"', host="127.0.0.1", port=0, title="My Profile")
        async with TestClient(TestServer(await server._make_app())) as client:
            client.sessions = sessions
            yield client, tickets, server


async def _runs_as(client, **kwargs) -> str:
    async with client.ws_connect("/ws", **kwargs) as ws:
        return (await ws.receive(timeout=10)).data.decode()


@pytest.mark.asyncio
async def test_without_a_handover_it_runs_as_the_default_user(site):
    client, _, _ = site
    assert (await client.get("/")).status == 200
    assert await _runs_as(client) == "peterprofile/pw-default"


@pytest.mark.asyncio
async def test_a_ticket_opens_the_app_as_that_person(site):
    client, _, _ = site
    response = await client.get("/?handover=t-erin", allow_redirects=False)
    assert response.status == 302 and response.headers["Location"] == "./"
    assert response.headers["Cache-Control"] == "no-store"
    cookie = response.cookies[HANDOVER_COOKIE]
    assert cookie["httponly"] and cookie["samesite"] == "Lax"
    assert "erin" not in cookie.value and "pw" not in cookie.value
    assert (await client.get("/")).status == 200
    assert await _runs_as(client) == "erinoverview/pw-erinoverview"


@pytest.mark.asyncio
async def test_two_browsers_keep_their_own_person(site):
    client, _, server = site
    await client.get("/?handover=t-erin")
    async with TestClient(TestServer(await server._make_app())) as other:
        await other.get("/?handover=t-callie")
        assert await _runs_as(other) == "calliequartile/pw-calliequartile"
        assert await _runs_as(client) == "erinoverview/pw-erinoverview"


@pytest.mark.asyncio
async def test_a_used_or_unknown_ticket_is_refused_and_ends_the_earlier_handover(site):
    client, _, server = site
    await client.get("/?handover=t-erin")
    for ticket in ("t-erin", "made-up"):
        response = await client.get(f"/?handover={ticket}", allow_redirects=False)
        assert response.status == 403 and "from the Portal again" in await response.text()
    assert server._people == {}


@pytest.mark.asyncio
async def test_an_unknown_or_expired_cookie_is_refused_not_served_as_the_default_user(site):
    client, _, server = site
    await client.get("/?handover=t-erin")
    server._people = {key: replace(person, expires=0.0) for key, person in server._people.items()}
    assert (await client.get("/")).status == 403
    assert (await client.get("/ws")).status == 403
    server._people.clear()  # restarted
    assert (await client.get("/")).status == 403
    assert (await client.get("/ws")).status == 403


@pytest.mark.asyncio
async def test_an_empty_handover_goes_back_to_the_default_user(site):
    client, _, _ = site
    await client.get("/?handover=t-erin")
    assert (await client.get("/?handover=")).status == 200
    assert await _runs_as(client) == "peterprofile/pw-default"


@pytest.mark.asyncio
async def test_behind_a_proxy_the_cookie_is_secure_and_kept_to_the_apps_path(site):
    client, _, server = site
    server._configured_public_url = "https://portal.example.com:8843/my-egeria"
    response = await client.get("/?handover=t-erin", allow_redirects=False,
                                headers={"X-Forwarded-Host": "localhost:8843"})
    cookie = response.cookies[HANDOVER_COOKIE]
    assert cookie["secure"] and cookie["path"] == "/my-egeria/"


@pytest.mark.asyncio
async def test_an_unreachable_portal_refuses(site):
    client, _, server = site
    server._handover_url = "http://127.0.0.1:1/redeem"
    assert (await client.get("/?handover=t-erin", allow_redirects=False)).status == 403


@pytest.mark.asyncio
async def test_without_the_setting_a_ticket_is_ignored(site):
    client, tickets, server = site
    server._handover_url = None
    assert (await client.get("/?handover=t-erin", allow_redirects=False)).status == 200
    assert "t-erin" in tickets


# --- sign-in required (MY_EGERIA_SIGN_IN_URL), and a portal sign-in the person depends on ---

@pytest.fixture
def quick(monkeypatch):
    """Ask the portal about a sign-in often, and give the app little time to quit, so a test doesn't wait."""
    monkeypatch.setattr("my_egeria.serve.STOP_SECONDS", 0.2)
    monkeypatch.setattr("my_egeria.serve.SESSION_CHECK_SECONDS", 0.1)


async def _sent_to_sign_in(client, path="/", **kwargs):
    response = await client.get(path, allow_redirects=False, **kwargs)
    return response.status == 302 and response.headers["Location"] == "/login"


@pytest.mark.asyncio
async def test_with_a_sign_in_page_nobody_gets_in_without_a_handover(site):
    client, _, server = site
    server._sign_in_url = "/login"
    assert await _sent_to_sign_in(client)
    assert await _sent_to_sign_in(client, "/?handover=")
    assert await _sent_to_sign_in(client, "/?handover=made-up")
    assert await _sent_to_sign_in(client, "/", headers={"Cookie": f"{HANDOVER_COOKIE}=forged"})
    for path in ("/ws", "/ws?handover=", "/download/key", "/download/key?handover=x", "/static/js/textual.js", "/login"):
        for headers in ({}, {"Cookie": f"{HANDOVER_COOKIE}=forged"}):
            assert (await client.get(path, headers=headers, allow_redirects=False)).status == 403, path


@pytest.mark.asyncio
async def test_with_a_sign_in_page_a_ticket_opens_the_app(site):
    client, _, server = site
    server._sign_in_url = "/login"
    assert (await client.get("/?handover=t-erin")).status == 200
    assert (await client.get("/static/js/textual.js")).status == 200
    assert await _runs_as(client) == "erinoverview/pw-erinoverview"
    server._people = {key: replace(person, expires=0.0) for key, person in server._people.items()}
    assert (await client.get("/ws")).status == 403
    assert await _sent_to_sign_in(client)


@pytest.mark.asyncio
async def test_a_sign_in_page_without_a_portal_to_ask_lets_nobody_in(site):
    client, _, server = site
    server._sign_in_url, server._handover_url = "/login", None
    assert await _sent_to_sign_in(client, "/?handover=t-erin")
    assert (await client.get("/ws")).status == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("sign_in_url", [None, "/login"])
async def test_signing_out_of_the_portal_closes_the_open_app_and_refuses_the_browser(site, quick, sign_in_url):
    client, _, server = site
    server._sign_in_url = sign_in_url
    client.sessions.update({"t-erin": "s-erin", "t-callie": "s-callie"})
    await client.get("/?handover=t-erin")
    async with TestClient(TestServer(await server._make_app())) as other:
        await other.get("/?handover=t-callie")
        async with client.ws_connect("/ws") as erin, other.ws_connect("/ws") as callie:
            assert (await erin.receive(timeout=10)).data.decode().startswith("erinoverview")
            assert (await callie.receive(timeout=10)).data.decode().startswith("calliequartile")
            del client.sessions["t-erin"]
            assert (await erin.receive(timeout=5)).type in (WSMsgType.CLOSE, WSMsgType.CLOSED)
            await callie.send_json(["ping", 1])
            assert (await callie.receive(timeout=5)).data == '["pong", 1]'
        assert (await client.get("/ws")).status == 403
        assert (await client.get("/", allow_redirects=False)).status == (302 if sign_in_url else 403)
        assert (await other.get("/")).status == 200


@pytest.mark.asyncio
async def test_a_portal_that_cannot_be_asked_ends_a_sign_in_only_after_a_while(site, quick, monkeypatch):
    client, _, server = site
    client.sessions["t-erin"] = "s-erin"
    await client.get("/?handover=t-erin")
    server._handover_url = "http://127.0.0.1:1/redeem"
    assert (await client.get("/")).status == 200
    async with client.ws_connect("/ws") as ws:
        await ws.receive(timeout=10)
        monkeypatch.setattr("my_egeria.serve.SESSION_GRACE_SECONDS", 0)
        assert (await ws.receive(timeout=5)).type in (WSMsgType.CLOSE, WSMsgType.CLOSED)


@pytest.mark.asyncio
async def test_a_sign_in_check_that_fails_unexpectedly_closes_the_app(site, quick, monkeypatch):
    client, _, _ = site
    client.sessions["t-erin"] = "s-erin"
    await client.get("/?handover=t-erin")
    async with client.ws_connect("/ws") as ws:
        await ws.receive(timeout=10)

        async def broken(*_):
            raise RuntimeError("unexpected")
        monkeypatch.setattr("my_egeria.serve._ask_portal", broken)
        assert (await ws.receive(timeout=5)).type in (WSMsgType.CLOSE, WSMsgType.CLOSED)


@pytest.mark.asyncio
async def test_an_app_that_does_not_quit_at_sign_out_is_killed(site, quick, tmp_path):
    client, _, server = site
    pid_file = tmp_path / "pid"
    stuck = APP.replace("o=sys", f"open({str(pid_file)!r},'w').write(str(os.getpid()));o=sys", 1)
    (tmp_path / "app.py").write_text(stuck.replace("time.sleep(5)", "time.sleep(60)"))
    client.sessions["t-erin"] = "s-erin"
    await client.get("/?handover=t-erin")
    async with client.ws_connect("/ws") as ws:
        await ws.receive(timeout=10)
        os.kill(int(pid_file.read_text()), 0)  # running
        client.sessions.clear()
        assert (await ws.receive(timeout=5)).type in (WSMsgType.CLOSE, WSMsgType.CLOSED)
    await asyncio.sleep(0.5)
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_file.read_text()), 0)
