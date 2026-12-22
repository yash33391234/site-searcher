"""High-level search orchestration, multi-page fetching, and inspection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
from bs4 import BeautifulSoup

from .config import GlobalDefaults, SiteConfig
from .extractor import ExtractionStats, extract_results
from .fetcher import derive_base_url, fetch_search


@dataclass
class SearchResponse:
    """Complete result of executing a search against a configured site."""

    site: SiteConfig
    query: str
    request_url: str
    status_code: int
    elapsed_ms: float
    items: list[dict[str, str]]
    stats: ExtractionStats


def run_site_search(
    site: SiteConfig,
    query: str,
    defaults: GlobalDefaults | None = None,
    limit: int = 10,
    page: int = 1,
    pages: int = 1,
    extra_headers: dict[str, str] | None = None,
    timeout_override: float | None = None,
    transport: httpx.BaseTransport | None = None,
) -> SearchResponse:
    """Execute one or more pages of search requests and collect up to `limit` items."""
    all_items: list[dict[str, str]] = []
    total_matched = 0
    total_elapsed = 0.0
    last_url = ""
    last_status = 0

    for offset_page in range(pages):
        current_page = page + offset_page
        remaining = limit - len(all_items)
        if remaining <= 0:
            break

        fetched = fetch_search(
            site=site,
            query=query,
            defaults=defaults,
            page=current_page,
            limit=limit,
            extra_headers=extra_headers,
            timeout_override=timeout_override,
            transport=transport,
        )
        base_url = derive_base_url(fetched.url, site.base_url)
        items, stats = extract_results(
            site=site,
            text=fetched.text,
            json_data=fetched.json_data,
            base_url=base_url,
            limit=remaining,
        )
        all_items.extend(items)
        total_matched += stats.containers_matched
        total_elapsed += fetched.elapsed_ms
        last_url = fetched.url
        last_status = fetched.status_code

        if stats.containers_matched == 0:
            break

    return SearchResponse(
        site=site,
        query=query,
        request_url=last_url,
        status_code=last_status,
        elapsed_ms=total_elapsed,
        items=all_items[:limit],
        stats=ExtractionStats(
            containers_matched=total_matched,
            items_extracted=len(all_items[:limit]),
        ),
    )


def inspect_url(
    url: str,
    selector: str | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 15.0,
    limit: int = 5,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Fetch an arbitrary URL to inspect JSON structure or test CSS selectors."""
    req_headers = {
        "User-Agent": GlobalDefaults.user_agent,
        "Accept": "text/html,application/xhtml+xml,application/json,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        **(headers or {}),
    }
    with httpx.Client(timeout=timeout, follow_redirects=True, transport=transport) as client:
        response = client.get(url, headers=req_headers)
        response.raise_for_status()

    content_type = response.headers.get("content-type", "")
    result: dict[str, Any] = {
        "url": str(response.url),
        "status_code": response.status_code,
        "content_type": content_type,
    }

    if "json" in content_type.lower():
        data = response.json()
        result["kind"] = "json"
        if isinstance(data, dict):
            result["top_keys"] = list(data.keys())
            list_candidates = {
                k: len(v) for k, v in data.items() if isinstance(v, list)
            }
            result["list_fields"] = list_candidates
            if list_candidates:
                first_list_key = next(iter(list_candidates))
                sample = data[first_list_key][:1]
                if sample and isinstance(sample[0], dict):
                    result["sample_item_keys"] = list(sample[0].keys())
        elif isinstance(data, list):
            result["length"] = len(data)
            if data and isinstance(data[0], dict):
                result["sample_item_keys"] = list(data[0].keys())
        return result

    soup = BeautifulSoup(response.text, "html.parser")
    result["kind"] = "html"
    result["page_title"] = soup.title.get_text(strip=True) if soup.title else ""
    if selector:
        matches = soup.select(selector)
        result["selector"] = selector
        result["match_count"] = len(matches)
        result["samples"] = [
            {
                "text": " ".join(m.get_text(" ", strip=True).split())[:160],
                "attrs": dict(m.attrs),
                "links": [a.get("href") for a in m.select("a[href]")[:3]],
            }
            for m in matches[:limit]
        ]
    return result
