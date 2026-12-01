# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
"""Issue #616: generated Mermaid HTML can load mermaid and svg-pan-zoom from a configurable asset base
(the Egeria Portal serves them under /vendor/) instead of the public CDNs. Without one, pages are unchanged."""
import pytest

import pyegeria.view.mermaid_utilities as mu

MERMAID = """---
title: Test Graph [a1b2c3d4-0000-4000-8000-000000000001]
---
flowchart LR
  A --> B
"""
CDNS = ("cdn.jsdelivr.net", "bumbu.me")
DEFAULTS = list(mu._MERMAID_ASSET_DEFAULTS)


def _pages(tmp_path, asset_base_url=None):
    web = mu.construct_mermaid_web(MERMAID, asset_base_url=asset_base_url)
    jup = mu.construct_mermaid_jup(MERMAID, asset_base_url=asset_base_url)
    graph = open(mu.save_mermaid_graph("g", MERMAID, folder=str(tmp_path), asset_base_url=asset_base_url)).read()
    html = open(mu.save_mermaid_html("h", MERMAID, folder=str(tmp_path), asset_base_url=asset_base_url)).read()
    return {"web": web, "jup": jup, "graph": graph, "html": html}


@pytest.fixture(autouse=True)
def _no_configured_base(monkeypatch):
    monkeypatch.setattr(mu.app_config, "egeria_mermaid_asset_base_url", "", raising=False)


def test_without_a_base_the_pages_keep_the_public_cdns(tmp_path):
    pages = _pages(tmp_path)
    assert all(any(d in page for d in DEFAULTS) for page in pages.values())
    empty = _pages(tmp_path, asset_base_url="")  # "" means the same as unset
    for name in ("web", "graph", "html"):  # deterministic pages: byte-identical
        assert empty[name] == pages[name], name
    # construct_mermaid_jup embeds a fresh random id per call, so compare the assets it loads
    assert [d for d in DEFAULTS if d in empty["jup"]] == [d for d in DEFAULTS if d in pages["jup"]]


def test_a_root_relative_base_replaces_every_cdn(tmp_path):
    pages = _pages(tmp_path, asset_base_url="/vendor/")
    for name, page in pages.items():
        assert not any(cdn in page for cdn in CDNS), name
    assert "/vendor/mermaid@11/mermaid.esm.min.mjs" in pages["web"]
    assert "/vendor/svg-pan-zoom@3/svg-pan-zoom.min.js" in pages["web"]
    assert "/vendor/mermaid@11/mermaid.min.js" in pages["jup"]
    assert "/vendor/svg-pan-zoom@3/svg-pan-zoom.min.js" in pages["jup"]


def test_the_configured_base_is_used_and_the_argument_wins(tmp_path, monkeypatch):
    monkeypatch.setattr(mu.app_config, "egeria_mermaid_asset_base_url", "https://portal.example/vendor/")
    assert "https://portal.example/vendor/mermaid@11/mermaid.esm.min.mjs" in mu.construct_mermaid_web(MERMAID)
    page = mu.construct_mermaid_web(MERMAID, asset_base_url="https://other.example/assets")
    assert "https://other.example/assets/mermaid@11/mermaid.esm.min.mjs" in page
    assert "portal.example" not in page


@pytest.mark.parametrize("bad", ["vendor", "ftp://example/vendor", "//cdn.example/vendor", "file:///tmp/vendor"])
def test_a_base_that_is_not_http_or_root_relative_is_refused(bad):
    with pytest.raises(ValueError, match="absolute http"):
        mu.construct_mermaid_web(MERMAID, asset_base_url=bad)
