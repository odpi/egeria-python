# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Every command in pyproject.toml's [project.scripts] can start: its function exists and can be called with nothing, as
the installed command calls it. Three commands could not (egeria_login, list_assets and view_schema_tree)."""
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
