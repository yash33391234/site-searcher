"""Terminal and machine-readable output formatting for site-searcher."""

from __future__ import annotations

import json
from typing import Any

import yaml
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from .config import SiteConfig
from .runner import SearchResponse


def format_search_json(responses: list[SearchResponse]) -> str:
    """Serialize one or more SearchResponses to pretty JSON."""
    if len(responses) == 1:
        r = responses[0]
        payload: Any = {
            "site": r.site.alias,
            "query": r.query,
            "request_url": r.request_url,
            "status_code": r.status_code,
            "elapsed_ms": round(r.elapsed_ms, 1),
            "count": len(r.items),
            "results": r.items,
        }
    else:
        payload = [
            {
                "site": r.site.alias,
                "query": r.query,
                "request_url": r.request_url,
                "status_code": r.status_code,
                "elapsed_ms": round(r.elapsed_ms, 1),
                "count": len(r.items),
                "results": r.items,
            }
            for r in responses
        ]
    return json.dumps(payload, indent=2, ensure_ascii=False)


def render_search_plain(console: Console, response: SearchResponse) -> None:
    """Print search results in a concise plain-text format suitable for piping."""
    if not response.items:
        console.print(f"[{response.site.alias}] No results for '{response.query}'.")
        return
    for idx, item in enumerate(response.items, start=1):
        title = item.get("title") or next((v for v in item.values() if v), "(untitled)")
        url = item.get("url") or item.get("link") or ""
        snippet = item.get("snippet") or item.get("description") or ""
        extras = [
            f"{k}={v}"
            for k, v in item.items()
            if k not in {"title", "url", "link", "snippet", "description"} and v
        ]
        line = f"{idx}. {title}"
        if extras:
            line += f" ({', '.join(extras)})"
        console.print(line, markup=False, highlight=False)
        if url:
            console.print(f"   {url}", markup=False, highlight=False)
        if snippet:
            console.print(f"   {snippet[:180]}", markup=False, highlight=False)


def render_search_rich(console: Console, response: SearchResponse) -> None:
    """Render search results nicely with Rich formatting."""
    site_label = response.site.name or response.site.alias
    header = (
        f"[bold cyan]{site_label}[/] ([dim]{response.site.alias}[/]) · "
        f"query: [bold]{response.query}[/] · "
        f"[green]{len(response.items)}[/] results in {response.elapsed_ms:.0f}ms"
    )
    console.print(header)

    if not response.items:
        console.print(
            Panel(
                f"No results extracted for [bold]{response.query}[/].\n"
                f"HTTP {response.status_code} · matched {response.stats.containers_matched} container(s).\n"
                f"Try [cyan]site-searcher test {response.site.alias} \"{response.query}\"[/] to debug selectors.",
                border_style="yellow",
            )
        )
        return

    for idx, item in enumerate(response.items, start=1):
        title = item.get("title") or next((v for v in item.values() if v), "(untitled)")
        url = item.get("url") or item.get("link") or ""
        snippet = item.get("snippet") or item.get("description") or ""

        text = Text()
        text.append(f"{idx}. ", style="bold dim")
        text.append(title, style="bold white")

        meta_parts = [
            f"{k}: {v}"
            for k, v in item.items()
            if k not in {"title", "url", "link", "snippet", "description"} and v
        ]
        if meta_parts:
            text.append(f"  [{' · '.join(meta_parts)}]", style="cyan")

        if url:
            text.append(f"\n   {url}", style="blue underline")
        if snippet:
            trimmed = snippet if len(snippet) <= 220 else snippet[:217] + "..."
            text.append(f"\n   {trimmed}", style="dim")

        console.print(text)
    console.print()


def render_sites_table(console: Console, sites: list[SiteConfig], title: str = "Configured Websites") -> None:
    """Render a summary table of saved website configurations."""
    if not sites:
        console.print("[yellow]No website configurations found.[/]")
        return

    table = Table(title=title, show_lines=False)
    table.add_column("Alias", style="bold cyan", no_wrap=True)
    table.add_column("Name", style="white")
    table.add_column("Mode", style="magenta", no_wrap=True)
    table.add_column("Tags", style="green")
    table.add_column("URL Template", style="dim")

    for site in sites:
        table.add_row(
            site.alias,
            site.name or "-",
            f"{site.mode} ({site.method})",
            ", ".join(site.tags) if site.tags else "-",
            site.url,
        )
    console.print(table)


def render_site_detail(console: Console, site: SiteConfig) -> None:
    """Render a site configuration as syntax-highlighted YAML."""
    yaml_text = yaml.safe_dump(
        {site.alias: site.to_dict()},
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
    )
    console.print(
        Panel(
            Syntax(yaml_text.strip(), "yaml", theme="monokai", line_numbers=False),
            title=f"[bold cyan]{site.name or site.alias}[/] ({site.alias})",
            border_style="cyan",
        )
    )
