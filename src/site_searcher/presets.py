"""Built-in starter website configurations (presets)."""

from __future__ import annotations

from typing import Any

from .config import SiteConfig

PRESET_DEFINITIONS: dict[str, dict[str, Any]] = {
    "hn": {
        "name": "Hacker News",
        "description": "Search Hacker News stories via the Algolia API",
        "tags": ["tech", "news"],
        "mode": "json",
        "url": "https://hn.algolia.com/api/v1/search",
        "params": {
            "query": "{query}",
            "page": "{page_zero}",
            "hitsPerPage": "{limit}",
            "tags": "story",
        },
        "results_path": "hits",
        "open_url": "https://hn.algolia.com/?q={query}",
        "fields": {
            "title": "title",
            "url": {
                "path": "url",
                "default_template": "https://news.ycombinator.com/item?id={objectID}",
            },
            "author": "author",
            "points": "points",
            "comments": "num_comments",
            "date": "created_at",
        },
    },
    "wikipedia": {
        "name": "Wikipedia",
        "description": "Search English Wikipedia articles via MediaWiki API",
        "tags": ["reference", "wiki"],
        "mode": "json",
        "url": "https://en.wikipedia.org/w/api.php",
        "params": {
            "action": "query",
            "list": "search",
            "srsearch": "{query}",
            "sroffset": "{offset}",
            "srlimit": "{limit}",
            "format": "json",
            "utf8": "1",
        },
        "results_path": "query.search",
        "open_url": "https://en.wikipedia.org/w/index.php?search={query}",
        "fields": {
            "title": "title",
            "url": {
                "path": "pageid",
                "template": "https://en.wikipedia.org/?curid={value}",
            },
            "snippet": {
                "path": "snippet",
                "strip_html": True,
            },
            "words": "wordcount",
        },
    },
    "github": {
        "name": "GitHub Repositories",
        "description": "Search GitHub repositories (uses GITHUB_TOKEN env var if set)",
        "tags": ["code", "tech"],
        "mode": "json",
        "url": "https://api.github.com/search/repositories",
        "params": {
            "q": "{query}",
            "page": "{page}",
            "per_page": "{limit}",
        },
        "headers": {
            "Accept": "application/vnd.github+json",
            "Authorization": "${GITHUB_TOKEN:+Bearer ${GITHUB_TOKEN}}",
        },
        "results_path": "items",
        "open_url": "https://github.com/search?q={query}&type=repositories",
        "fields": {
            "title": "full_name",
            "url": "html_url",
            "snippet": "description",
            "stars": "stargazers_count",
            "language": "language",
        },
    },
    "npm": {
        "name": "npm Registry",
        "description": "Search JavaScript/TypeScript packages on npm",
        "tags": ["code", "packages"],
        "mode": "json",
        "url": "https://registry.npmjs.org/-/v1/search",
        "params": {
            "text": "{query}",
            "from": "{offset}",
            "size": "{limit}",
        },
        "results_path": "objects",
        "open_url": "https://www.npmjs.com/search?q={query}",
        "fields": {
            "title": "package.name",
            "version": "package.version",
            "url": "package.links.npm",
            "snippet": "package.description",
        },
    },
    "openlibrary": {
        "name": "Open Library",
        "description": "Search books on Open Library",
        "tags": ["books", "reference"],
        "mode": "json",
        "url": "https://openlibrary.org/search.json",
        "params": {
            "q": "{query}",
            "page": "{page}",
            "limit": "{limit}",
        },
        "base_url": "https://openlibrary.org",
        "open_url": "https://openlibrary.org/search?q={query}",
        "results_path": "docs",
        "fields": {
            "title": "title",
            "author": "author_name[0]",
            "year": "first_publish_year",
            "url": {
                "path": "key",
                "template": "https://openlibrary.org{value}",
            },
        },
    },
    "mdn": {
        "name": "MDN Web Docs",
        "description": "Search web development documentation on MDN",
        "tags": ["code", "docs"],
        "mode": "json",
        "url": "https://developer.mozilla.org/api/v1/search",
        "params": {
            "q": "{query}",
            "page": "{page}",
            "size": "{limit}",
        },
        "base_url": "https://developer.mozilla.org",
        "open_url": "https://developer.mozilla.org/en-US/search?q={query}",
        "results_path": "documents",
        "fields": {
            "title": "title",
            "url": "mdn_url",
            "snippet": "summary",
        },
    },
    "ddg": {
        "name": "DuckDuckGo",
        "description": "Search the web via DuckDuckGo HTML endpoint",
        "tags": ["web"],
        "mode": "html",
        "url": "https://html.duckduckgo.com/html/",
        "params": {
            "q": "{query}",
        },
        "headers": {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        },
        "base_url": "https://html.duckduckgo.com",
        "open_url": "https://duckduckgo.com/?q={query}",
        "container": "div.result",
        "fields": {
            "title": "a.result__a",
            "url": {
                "selector": "a.result__a",
                "attr": "href",
            },
            "snippet": "a.result__snippet",
        },
    },
    "pypi": {
        "name": "PyPI Packages",
        "description": "Search Python packages on PyPI (HTML)",
        "tags": ["code", "packages", "python"],
        "mode": "html",
        "url": "https://pypi.org/search/",
        "params": {
            "q": "{query}",
            "page": "{page}",
        },
        "base_url": "https://pypi.org",
        "open_url": "https://pypi.org/search/?q={query}",
        "container": "a.package-snippet",
        "fields": {
            "title": "span.package-snippet__name",
            "version": "span.package-snippet__version",
            "url": {
                "selector": ".",
                "attr": "href",
            },
            "snippet": "p.package-snippet__description",
        },
    },
}

DEFAULT_STARTER_ALIASES = ("hn", "wikipedia", "github", "npm", "mdn", "ddg")


def get_preset(alias: str) -> SiteConfig:
    """Return a validated SiteConfig for a built-in preset."""
    if alias not in PRESET_DEFINITIONS:
        available = ", ".join(sorted(PRESET_DEFINITIONS.keys()))
        raise KeyError(f"Unknown preset '{alias}'. Available: {available}")
    return SiteConfig.from_dict(alias, PRESET_DEFINITIONS[alias])


def list_presets() -> list[SiteConfig]:
    """Return all built-in preset SiteConfig objects."""
    return [get_preset(alias) for alias in PRESET_DEFINITIONS]
