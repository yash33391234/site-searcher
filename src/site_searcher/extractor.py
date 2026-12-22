"""HTML (CSS selector) and JSON path extraction for search results."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from .config import FieldRule, SiteConfig

_PATH_TOKEN_RE = re.compile(r"([^\.\[\]]+)|\[(\d+)\]")
_URL_FIELD_NAMES = {"url", "link", "href"}


class ExtractionError(Exception):
    """Raised when extracting results from a response fails."""


@dataclass
class ExtractionStats:
    """Diagnostic metadata about an extraction pass."""

    containers_matched: int
    items_extracted: int


class _SafeDict(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return ""


def resolve_json_path(data: Any, path: str | None) -> Any:
    """Resolve a dotted/indexed path such as 'package.links.npm' or 'author[0]'."""
    if path is None or path == "" or path == ".":
        return data
    current = data
    for match in _PATH_TOKEN_RE.finditer(path):
        key, index = match.group(1), match.group(2)
        if key is not None:
            if isinstance(current, dict) and key in current:
                current = current[key]
            else:
                return None
        elif index is not None:
            idx = int(index)
            if isinstance(current, list) and 0 <= idx < len(current):
                current = current[idx]
            else:
                return None
    return current


def _strip_html_tags(raw: str) -> str:
    if "<" not in raw and "&" not in raw:
        return raw.strip()
    text = BeautifulSoup(raw, "html.parser").get_text()
    return " ".join(text.split())


def _apply_postprocessing(
    raw_value: Any,
    field_name: str,
    rule: FieldRule,
    context: dict[str, Any],
    base_url: str,
) -> str:
    value_str = "" if raw_value is None else str(raw_value)
    if rule.strip:
        value_str = " ".join(value_str.split()) if "\n" in value_str else value_str.strip()
    if rule.strip_html and value_str:
        value_str = _strip_html_tags(value_str)

    if rule.regex and value_str:
        match = re.search(rule.regex, value_str)
        if match:
            value_str = match.group(1) if match.lastindex else match.group(0)
            if rule.strip:
                value_str = value_str.strip()
        else:
            value_str = ""

    if value_str and rule.template:
        fmt_ctx = _SafeDict({**context, "value": value_str})
        value_str = rule.template.format_map(fmt_ctx)
    elif not value_str:
        if rule.default_template:
            fmt_ctx = _SafeDict({**context, "value": ""})
            value_str = rule.default_template.format_map(fmt_ctx)
        elif rule.default is not None:
            value_str = rule.default

    if value_str and base_url and (rule.resolve_url or field_name in _URL_FIELD_NAMES):
        value_str = urljoin(base_url, value_str)

    return value_str


def _extract_html_raw(container: Tag, rule: FieldRule) -> str:
    selector = rule.selector
    if selector is None or selector == ".":
        elements = [container]
    elif rule.all:
        elements = container.select(selector)
    else:
        found = container.select_one(selector)
        elements = [found] if found is not None else []

    if not elements:
        return ""

    extracted_parts: list[str] = []
    for el in elements:
        if rule.attr:
            attr_val = el.get(rule.attr)
            if isinstance(attr_val, list):
                part = " ".join(str(x) for x in attr_val)
            elif attr_val is not None:
                part = str(attr_val)
            else:
                part = ""
        else:
            part = el.get_text(" ", strip=rule.strip) if rule.strip else el.get_text()
        if part:
            extracted_parts.append(part)

    return rule.join.join(extracted_parts)


def extract_html_results(
    html_text: str,
    site: SiteConfig,
    base_url: str = "",
    limit: int | None = None,
) -> tuple[list[dict[str, str]], ExtractionStats]:
    """Extract structured search results from an HTML document."""
    if not site.container:
        raise ExtractionError(f"Site '{site.alias}' has no container selector configured.")

    soup = BeautifulSoup(html_text, "html.parser")
    containers = soup.select(site.container)
    results: list[dict[str, str]] = []

    for container in containers:
        if limit is not None and len(results) >= limit:
            break
        item: dict[str, str] = {}
        for field_name, rule in site.fields.items():
            raw_val = _extract_html_raw(container, rule)
            item[field_name] = _apply_postprocessing(
                raw_val,
                field_name=field_name,
                rule=rule,
                context=item,
                base_url=base_url,
            )
        if any(item.values()):
            results.append(item)

    return results, ExtractionStats(
        containers_matched=len(containers),
        items_extracted=len(results),
    )


def extract_json_results(
    json_data: Any,
    site: SiteConfig,
    base_url: str = "",
    limit: int | None = None,
) -> tuple[list[dict[str, str]], ExtractionStats]:
    """Extract structured search results from a parsed JSON response."""
    items_node = resolve_json_path(json_data, site.results_path)
    if items_node is None:
        return [], ExtractionStats(containers_matched=0, items_extracted=0)
    if not isinstance(items_node, list):
        raise ExtractionError(
            f"Expected list at results_path '{site.results_path or '.'}', "
            f"got {type(items_node).__name__}."
        )

    results: list[dict[str, str]] = []
    for raw_item in items_node:
        if limit is not None and len(results) >= limit:
            break
        context = raw_item if isinstance(raw_item, dict) else {"value": raw_item}
        extracted: dict[str, str] = {}
        for field_name, rule in site.fields.items():
            if rule.path is not None:
                raw_val = resolve_json_path(raw_item, rule.path)
            else:
                raw_val = None
            if isinstance(raw_val, list):
                raw_val = rule.join.join(str(x) for x in raw_val if x is not None)
            extracted[field_name] = _apply_postprocessing(
                raw_val,
                field_name=field_name,
                rule=rule,
                context={**context, **extracted},
                base_url=base_url,
            )
        if any(extracted.values()):
            results.append(extracted)

    return results, ExtractionStats(
        containers_matched=len(items_node),
        items_extracted=len(results),
    )


def extract_results(
    site: SiteConfig,
    text: str,
    json_data: Any | None = None,
    base_url: str = "",
    limit: int | None = None,
) -> tuple[list[dict[str, str]], ExtractionStats]:
    """Dispatch extraction based on site mode ('html' or 'json')."""
    if site.mode == "json":
        return extract_json_results(json_data, site, base_url=base_url, limit=limit)
    return extract_html_results(text, site, base_url=base_url, limit=limit)
