"""Tests for HTML and JSON result extractors."""

from __future__ import annotations

from site_searcher.config import FieldRule, SiteConfig
from site_searcher.extractor import extract_html_results, extract_json_results, resolve_json_path


def test_resolve_json_path() -> None:
    payload = {
        "query": {
            "search": [
                {"title": "Python", "meta": {"tags": ["lang", "cli"]}},
            ]
        }
    }
    assert resolve_json_path(payload, "query.search[0].title") == "Python"
    assert resolve_json_path(payload, "query.search[0].meta.tags[1]") == "cli"
    assert resolve_json_path(payload, "query.missing") is None
    assert resolve_json_path(payload, "query.search[5]") is None


def test_extract_html_results_resolves_relative_urls_and_regex() -> None:
    html = """
    <html>
      <body>
        <div class="result">
          <a class="title" href="/pkg/httpx">httpx (0.29.0)</a>
          <p class="desc">A next generation HTTP client.</p>
        </div>
        <div class="result">
          <a class="title" href="https://example.org/rich">rich (15.0.0)</a>
          <p class="desc">Rich text formatting.</p>
        </div>
      </body>
    </html>
    """
    site = SiteConfig(
        alias="pkgs",
        mode="html",
        url="https://pkg.example.com/search?q={query}",
        container="div.result",
        fields={
            "title": FieldRule(selector="a.title", regex=r"^([^\(]+)"),
            "version": FieldRule(selector="a.title", regex=r"\(([^)]+)\)"),
            "url": FieldRule(selector="a.title", attr="href"),
            "snippet": FieldRule(selector="p.desc"),
        },
    )

    items, stats = extract_html_results(
        html, site, base_url="https://pkg.example.com", limit=10
    )
    assert stats.containers_matched == 2
    assert stats.items_extracted == 2
    assert items[0] == {
        "title": "httpx",
        "version": "0.29.0",
        "url": "https://pkg.example.com/pkg/httpx",
        "snippet": "A next generation HTTP client.",
    }
    assert items[1]["url"] == "https://example.org/rich"


def test_extract_json_results_with_templates_and_strip_html() -> None:
    data = {
        "hits": [
            {
                "objectID": "123",
                "title": "Ask HN: Best CLI tools?",
                "url": None,
                "author": "alice",
                "snippet": "Check out <span class='match'>site-searcher</span>!",
            },
            {
                "objectID": "456",
                "title": "Show HN: Fast parser",
                "url": "https://fast.example.com",
                "author": "bob",
                "snippet": "",
            },
        ]
    }
    site = SiteConfig(
        alias="hn",
        mode="json",
        url="https://hn.algolia.com/api/v1/search",
        results_path="hits",
        fields={
            "title": FieldRule(path="title"),
            "url": FieldRule(
                path="url",
                default_template="https://news.ycombinator.com/item?id={objectID}",
            ),
            "author": FieldRule(path="author"),
            "snippet": FieldRule(path="snippet", strip_html=True, default="-"),
        },
    )

    items, stats = extract_json_results(data, site, limit=5)
    assert stats.containers_matched == 2
    assert items[0]["url"] == "https://news.ycombinator.com/item?id=123"
    assert items[0]["snippet"] == "Check out site-searcher!"
    assert items[1]["url"] == "https://fast.example.com"
    assert items[1]["snippet"] == "-"
