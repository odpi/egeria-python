"""
serve_my_profile: a portal can open My Egeria as the person its visitor picked.

The portal sends the browser to ?handover=<ticket>; the server redeems the ticket with the
portal and runs the app as that person. A bad ticket or an unknown cookie must be refused,
never served as the default user.
"""
import sys

import pytest
import pytest_asyncio
from aiohttp import web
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

    async def redeem(request):
        user = tickets.pop((await request.json())["ticket"], None)
        return web.json_response({"user_id": user, "password": f"pw-{user}"}) if user else web.Response(status=404)

    portal_app = web.Application()
    portal_app.router.add_post("/redeem", redeem)
    script = tmp_path / "app.py"
    script.write_text(APP)
    monkeypatch.setenv("EGERIA_USER", "peterprofile")
    monkeypatch.setenv("EGERIA_USER_PASSWORD", "pw-default")
    async with TestServer(portal_app) as portal:
        monkeypatch.setenv("MY_EGERIA_HANDOVER_URL", str(portal.make_url("/redeem")))
        server = _server_class()(f'"{sys.executable}" "{script}"', host="127.0.0.1", port=0, title="My Profile")
        async with TestClient(TestServer(await server._make_app())) as client:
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
    server._people = {key: (0.0, person) for key, (_, person) in server._people.items()}  # expired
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
