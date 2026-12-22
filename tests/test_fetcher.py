"""Tests for HTTP request rendering, env var expansion, and MockTransport fetching."""

from __future__ import annotations

import json

import httpx
import pytest

from site_searcher.config import FieldRule, SiteConfig
from site_searcher.fetcher import (
    build_open_url,
    expand_env_vars,
    fetch_search,
    render_url_template,
)
from site_searcher.runner import run_site_search


def test_expand_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_KEY", "secret123")
    monkeypatch.delenv("MISSING_KEY", raising=False)

    assert expand_env_vars("Token ${API_KEY}") == "Token secret123"
    assert expand_env_vars("${MISSING_KEY:-fallback}") == "fallback"
    assert expand_env_vars("${API_KEY:+Bearer ${API_KEY}}") == "Bearer secret123"
    assert expand_env_vars("${MISSING_KEY:+Bearer ${MISSING_KEY}}") == ""


def test_render_url_template_encoding() -> None:
    rendered = render_url_template(
        "https://example.com/search/{query}?page={page}&q={query}",
        {"query": "hello world", "page": 2},
    )
    assert rendered == "https://example.com/search/hello%20world?page=2&q=hello+world"


def test_run_site_search_with_mock_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GH_TOKEN", raising=False)
    captured_headers: dict[str, str] = {}
    captured_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_urls.append(str(request.url))
        captured_headers.update(dict(request.headers))
        page = request.url.params.get("page", "1")
        payload = {
            "items": [
                {"name": f"repo-{page}-a", "html_url": f"https://github.com/u/repo-{page}-a"},
                {"name": f"repo-{page}-b", "html_url": f"https://github.com/u/repo-{page}-b"},
            ]
        }
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            content=json.dumps(payload).encode("utf-8"),
        )

    site = SiteConfig(
        alias="gh",
        mode="json",
        url="https://api.github.com/search/repositories",
        params={"q": "{query}", "page": "{page}"},
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "${GH_TOKEN:+Bearer ${GH_TOKEN}}",
        },
        results_path="items",
        fields={"title": FieldRule(path="name"), "url": FieldRule(path="html_url")},
    )

    resp = run_site_search(
        site,
        query="python cli",
        limit=3,
        page=1,
        pages=2,
        transport=httpx.MockTransport(handler),
    )

    assert len(captured_urls) == 2
    assert "authorization" not in {k.lower() for k in captured_headers}
    assert len(resp.items) == 3
    assert [item["title"] for item in resp.items] == ["repo-1-a", "repo-1-b", "repo-2-a"]


def test_build_open_url() -> None:
    site = SiteConfig(
        alias="wiki",
        mode="json",
        url="https://en.wikipedia.org/w/api.php",
        open_url="https://en.wikipedia.org/w/index.php?search={query}",
        fields={"title": FieldRule(path="title")},
    )
    assert build_open_url(site, "python cli") == "https://en.wikipedia.org/w/index.php?search=python+cli"
