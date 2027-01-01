"""
A server command for a server that Egeria doesn't know stops with words.

The lookup answers "No elements found" when nothing matches. Several commands put that into the
address as the server's id and sent it, so Egeria answered with an error about an unknown GUID.
"""
import ast
import asyncio
import inspect

import pytest

from pyegeria.core import _server_client
from pyegeria.core._exceptions import PyegeriaInvalidParameterException
from pyegeria.core._globals import NO_ELEMENTS_FOUND
from pyegeria.core._server_client import ServerClient
from pyegeria.omvs import runtime_manager
from pyegeria.omvs.runtime_manager import RuntimeManager

# Each command that looks its server up by name, with the arguments it needs
COMMANDS = {
    "_async_add_archive_file": ("x.omarchive",),
    "_async_add_archive_content": ({},),
    "_async_get_integration_connector_config_properties": ("connector",),
    "_async_connect_to_cohort": ("cohort",),
    "_async_disconnect_from_cohort": ("cohort",),
    "_async_unregister_from_cohort": ("cohort",),
    "_async_get_server_report": (),
}


class _Answer:
    def json(self):
        return {}  # what Egeria answers when no element has the name


def _client(cls, sent):
    client = cls.__new__(cls)
    client.platform_url, client.server_name, client.view_server = "https://egeria:9443", "view", "view"
    client.user_id, client.organization_name = "erin", "Coco"
    client.command_root = client.runtime_command_root = "https://egeria:9443/"

    async def request(method, url, *args, **kwargs):
        sent.append(url)
        return _Answer()

    client._async_make_request = request
    return client


def _run(client, method, args):
    call = getattr(client, method)
    name = next(p for p in ("display_name", "server_name") if p in inspect.signature(call).parameters)
    return asyncio.run(call(*args, **{name: "no-such-server"}))


@pytest.mark.parametrize("cls, method", [(ServerClient, "_async_add_archive_file"),
                                         *((RuntimeManager, method) for method in COMMANDS)])
def test_nothing_is_sent_for_a_server_that_is_not_found(cls, method):
    sent = []
    with pytest.raises(PyegeriaInvalidParameterException, match="No server found for display_name='no-such-server'"):
        _run(_client(cls, sent), method, COMMANDS[method])
    assert sent and all(url.endswith("/guid-by-unique-name") for url in sent)


def test_nothing_is_sent_for_a_platform_that_is_not_found():
    sent = []
    with pytest.raises(PyegeriaInvalidParameterException, match="No platform found"):
        asyncio.run(_client(RuntimeManager, sent)._async_get_platform_report(platform_name="no-such-platform"))
    assert all(url.endswith("/guid-by-unique-name") for url in sent)


def test_a_given_guid_is_used_as_it_is():
    sent = []
    asyncio.run(_client(RuntimeManager, sent)._async_add_archive_file("x.omarchive", server_guid="g-1"))
    assert [url.split("/omag-servers/")[1] for url in sent] == ["g-1/instance/load/open-metadata-archives/file"]


def test_no_server_command_looks_its_server_up_unchecked():
    """`__get_guid__` answers NO_ELEMENTS_FOUND as if it were a GUID; server commands use `_resolved_server_guid`."""
    assert NO_ELEMENTS_FOUND == "No elements found"
    for module, allowed in ((runtime_manager, set()), (_server_client, {"_resolved_server_guid"})):
        for function in ast.walk(ast.parse(inspect.getsource(module))):
            if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)) and function.name not in allowed:
                calls = [n for n in ast.walk(function) if isinstance(n, ast.Attribute) and n.attr == "__get_guid__"]
                assert not calls, function.name
