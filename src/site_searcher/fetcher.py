"""HTTP request construction and execution for site-searcher."""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, quote_plus, urlsplit

import httpx

from .config import GlobalDefaults, SiteConfig

_TEMPLATE_VAR_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


class FetchError(Exception):
    """Raised when an HTTP search request fails."""


@dataclass
class FetchResult:
    """Raw HTTP response along with request diagnostics."""

    status_code: int
    url: str
    elapsed_ms: float
    content_type: str
    text: str
    json_data: Any | None = None


def expand_env_vars(value: str) -> str:
    """Expand ${VAR}, ${VAR:-default}, and ${VAR:+alt} with balanced brace support."""
    out: list[str] = []
    i = 0
    n = len(value)
    while i < n:
        if value[i] == "$" and i + 1 < n and value[i + 1] == "{":
            depth = 1
            j = i + 2
            while j < n and depth > 0:
                if value[j] == "{":
                    depth += 1
                elif value[j] == "}":
                    depth -= 1
                j += 1
            if depth == 0:
                expr = value[i + 2 : j - 1]
                out.append(_eval_env_expr(expr))
                i = j
                continue
        out.append(value[i])
        i += 1
    return "".join(out)


def _eval_env_expr(expr: str) -> str:
    for op in (":-", ":+"):
        if op in expr:
            var_name, operand = expr.split(op, 1)
            env_val = os.environ.get(var_name, "")
            if op == ":-":
                return env_val if env_val else expand_env_vars(operand)
            return expand_env_vars(operand) if env_val else ""
    return os.environ.get(expr, "")


def _format_vars(template: str, variables: dict[str, Any]) -> str:
    """Replace {var} placeholders safely without failing on unrelated braces."""

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in variables:
            return str(variables[key])
        return match.group(0)

    return _TEMPLATE_VAR_RE.sub(_replace, template)


def build_template_vars(
    query: str,
    site: SiteConfig,
    page: int = 1,
    limit: int = 10,
) -> dict[str, Any]:
    """Build standard placeholder values for URL, params, and body templates."""
    effective_page = site.start_page + (page - 1)
    page_size = site.page_size or limit
    offset = (page - 1) * page_size
    return {
        "query": query,
        "query_raw": query,
        "page": effective_page,
        "page_one": page,
        "page_zero": max(0, page - 1),
        "offset": max(0, offset),
        "limit": limit,
    }


def render_url_template(template: str, variables: dict[str, Any]) -> str:
    """Render a URL string, URL-encoding {query} according to path vs query position."""
    query_str = str(variables.get("query", ""))
    if "?" in template:
        path_part, query_part = template.split("?", 1)
    else:
        path_part, query_part = template, ""

    path_vars = {**variables, "query": quote(query_str, safe="")}
    rendered_path = _format_vars(path_part, path_vars)
    if not query_part:
        return rendered_path

    query_vars = {**variables, "query": quote_plus(query_str)}
    rendered_query = _format_vars(query_part, query_vars)
    return f"{rendered_path}?{rendered_query}"


def render_value(value: Any, variables: dict[str, Any], expand_env: bool = False) -> Any:
    """Recursively interpolate placeholders inside dicts, lists, and strings."""
    if isinstance(value, str):
        expanded = expand_env_vars(value) if expand_env else value
        return _format_vars(expanded, variables)
    if isinstance(value, list):
        return [render_value(item, variables, expand_env=expand_env) for item in value]
    if isinstance(value, dict):
        return {
            str(k): render_value(v, variables, expand_env=expand_env)
            for k, v in value.items()
        }
    return value


def build_open_url(site: SiteConfig, query: str, page: int = 1, limit: int = 10) -> str:
    """Build the human-facing browser URL for a search query."""
    variables = build_template_vars(query, site, page=page, limit=limit)
    if site.open_url:
        return render_url_template(site.open_url, variables)
    rendered_url = render_url_template(site.url, variables)
    if site.params:
        rendered_params = render_value(site.params, variables)
        req = httpx.Request("GET", rendered_url, params=rendered_params)
        return str(req.url)
    return rendered_url


def derive_base_url(url: str, configured_base: str | None = None) -> str:
    """Return configured base_url or derive scheme://netloc from request URL."""
    if configured_base:
        return configured_base
    parts = urlsplit(url)
    if parts.scheme and parts.netloc:
        return f"{parts.scheme}://{parts.netloc}"
    return ""


def fetch_search(
    site: SiteConfig,
    query: str,
    defaults: GlobalDefaults | None = None,
    page: int = 1,
    limit: int | None = None,
    extra_headers: dict[str, str] | None = None,
    timeout_override: float | None = None,
    transport: httpx.BaseTransport | None = None,
) -> FetchResult:
    """Execute the configured HTTP request for a site search."""
    effective_defaults = defaults or GlobalDefaults()
    effective_limit = limit if limit is not None else effective_defaults.limit
    effective_timeout = (
        timeout_override
        if timeout_override is not None
        else (site.timeout if site.timeout is not None else effective_defaults.timeout)
    )
    variables = build_template_vars(query, site, page=page, limit=effective_limit)

    url = render_url_template(site.url, variables)
    params = render_value(site.params, variables, expand_env=True) if site.params else None

    accept_header = (
        "application/json,text/plain,*/*"
        if site.mode == "json"
        else "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
    )
    headers: dict[str, str] = {
        "User-Agent": effective_defaults.user_agent,
        "Accept": accept_header,
        "Accept-Language": "en-US,en;q=0.9",
    }
    lower_keys = {k.lower(): k for k in headers}
    for k, v in site.headers.items():
        rendered = render_value(v, variables, expand_env=True)
        if rendered != "":
            existing = lower_keys.get(k.lower())
            if existing and existing != k:
                del headers[existing]
            headers[k] = rendered
            lower_keys[k.lower()] = k
    if extra_headers:
        for k, v in extra_headers.items():
            existing = lower_keys.get(k.lower())
            if existing and existing != k:
                del headers[existing]
            headers[k] = v
            lower_keys[k.lower()] = k

    cookies = (
        {
            k: render_value(v, variables, expand_env=True)
            for k, v in site.cookies.items()
        }
        if site.cookies
        else None
    )

    json_payload = (
        render_value(site.json_body, variables, expand_env=True)
        if site.json_body is not None
        else None
    )
    data_payload = (
        render_value(site.body, variables, expand_env=True)
        if site.body is not None
        else None
    )

    start = time.perf_counter()
    try:
        with httpx.Client(
            timeout=effective_timeout,
            follow_redirects=site.follow_redirects,
            transport=transport,
        ) as client:
            request_kwargs: dict[str, Any] = {
                "method": site.method,
                "url": url,
                "params": params,
                "headers": headers,
                "cookies": cookies,
            }
            if json_payload is not None:
                request_kwargs["json"] = json_payload
            elif data_payload is not None:
                if isinstance(data_payload, dict):
                    request_kwargs["data"] = data_payload
                else:
                    request_kwargs["content"] = str(data_payload)

            response = client.request(**request_kwargs)
            response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise FetchError(
            f"HTTP {exc.response.status_code} from {exc.request.url}"
        ) from exc
    except httpx.HTTPError as exc:
        raise FetchError(f"Request to {url} failed: {exc}") from exc

    elapsed_ms = (time.perf_counter() - start) * 1000.0
    content_type = response.headers.get("content-type", "")
    json_data: Any | None = None
    if site.mode == "json" or "json" in content_type.lower():
        try:
            json_data = response.json()
        except ValueError as exc:
            if site.mode == "json":
                raise FetchError(
                    f"Expected JSON response from {response.url}, but failed to parse JSON: {exc}"
                ) from exc

    return FetchResult(
        status_code=response.status_code,
        url=str(response.url),
        elapsed_ms=elapsed_ms,
        content_type=content_type,
        text=response.text,
        json_data=json_data,
    )
