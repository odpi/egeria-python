# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Every command in pyproject.toml's [project.scripts] can start: its function exists and can be called with nothing, as
the installed command calls it. Three commands could not (egeria_login, list_assets and view_schema_tree)."""
import asyncio
import importlib
import inspect
import sys
import tomllib
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"
SCRIPTS = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["scripts"]


def _load(name):
    module, _, function = SCRIPTS[name].partition(":")
    return getattr(importlib.import_module(module), function)


@pytest.mark.unit
@pytest.mark.parametrize("name", sorted(SCRIPTS))
def test_command_can_be_called_with_no_arguments(name):
    target = _load(name)
    if isinstance(target, click.Command):
        return
    inspect.signature(target).bind()


@pytest.mark.unit
@pytest.mark.parametrize("name", ["egeria_login", "view_schema_tree"])
def test_click_command_shows_its_help(name):
    result = CliRunner().invoke(_load(name), ["--help"])
    assert result.exit_code == 0, result.output
    assert "Usage:" in result.output


@pytest.mark.unit
@pytest.mark.parametrize("arguments, timeout", [([], 60), (["--timeout", "90"], 90)])
def test_list_assets_reads_its_options_and_searches(monkeypatch, arguments, timeout):
    from commands.cat import list_assets
    calls = []
    monkeypatch.setattr(sys, "argv", ["list_assets", "--server", "a-server", *arguments])
    monkeypatch.setattr(list_assets.Prompt, "ask", lambda *a, **k: "customer")
    monkeypatch.setattr(list_assets, "display_assets", lambda *a, **k: calls.append((a[:2], k)))
    list_assets.main()
    assert calls == [(("customer", "a-server"), {"timeout": timeout})]


@pytest.mark.unit
def test_egeria_login_opens_the_screen_and_ends_normally(monkeypatch):
    from commands.cli import egeria_login_tui
    opened = []
    monkeypatch.setattr(egeria_login_tui.Egeria_login, "run", lambda self: opened.append(self))
    result = CliRunner().invoke(_load("egeria_login"), [])
    assert result.exit_code == 0, result.output
    assert len(opened) == 1


TYPED = {"username": "typed-user", "password": "typed-password", "platform_url": "https://typed:9443",
         "view_server": "typed-server"}


def _login_screens(monkeypatch, typed, button="#submit"):
    """Fill the login form, press `button`, and return (all text drawn before, all text drawn after, has it ended)."""
    from textual.widgets import Input

    from commands.cli import egeria_login_tui
    for name, value in (("EGERIA_USER", "env-user"), ("EGERIA_USER_PASSWORD", "env-password"),
                        ("EGERIA_PLATFORM_URL", "https://env:9443"), ("EGERIA_VIEW_SERVER", "env-server")):
        monkeypatch.setattr(egeria_login_tui, name, value)
    monkeypatch.setattr(egeria_login_tui, "system", lambda command: 0)

    def drawn(app):
        return "\n".join("".join(segment.text for segment in line)
                         for screen in app.screen_stack for line in screen._compositor.render_strips())

    async def run():
        app = egeria_login_tui.Egeria_login()
        async with app.run_test(size=(120, 50)) as pilot:
            await pilot.pause()
            for field, value in typed.items():
                app.screen.query_one(f"#{field}", Input).value = value
            await pilot.pause()
            before = drawn(app)
            await pilot.click(button)
            await pilot.pause()
            return before, "" if app._exit else drawn(app), app._exit
    return asyncio.run(run())


@pytest.mark.unit
def test_egeria_login_shows_what_was_entered_and_never_a_password(monkeypatch):
    before, after, ended = _login_screens(monkeypatch, TYPED)
    assert "typed-user" in before
    assert not ended
    assert "User: typed-user, password: set" in after
    assert "Platform: https://typed:9443, View Server: typed-server" in after
    for text in (before, after):
        assert "typed-password" not in text
        assert "env-password" not in text


@pytest.mark.unit
def test_egeria_login_says_when_no_password_was_entered(monkeypatch):
    before, after, _ = _login_screens(monkeypatch, {"username": "typed-user"})
    assert "User: typed-user, password: not set" in after
    assert "env-password" not in before + after
    assert "secret" not in before + after


@pytest.mark.unit
def test_egeria_login_cancel_ends_it(monkeypatch):
    assert _login_screens(monkeypatch, {}, button="#cancel")[2]
