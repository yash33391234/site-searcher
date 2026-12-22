"""Click CLI entrypoint for site-searcher."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Any

import click
from rich.console import Console
from rich.panel import Panel

from . import __version__
from .config import AppConfig, ConfigError, ConfigStore, FieldRule, SiteConfig
from .fetcher import FetchError, build_open_url
from .formatter import (
    format_search_json,
    render_search_plain,
    render_search_rich,
    render_site_detail,
    render_sites_table,
)
from .presets import (
    DEFAULT_STARTER_ALIASES,
    PRESET_DEFINITIONS,
    get_preset,
    list_presets,
)
from .runner import SearchResponse, inspect_url, run_site_search

console = Console()
err_console = Console(stderr=True)


def _parse_kv_pairs(items: tuple[str, ...], sep: str = "=") -> dict[str, str]:
    parsed: dict[str, str] = {}
    for item in items:
        if sep not in item:
            raise click.BadParameter(f"Expected 'KEY{sep}VALUE', got '{item}'.")
        k, v = item.split(sep, 1)
        parsed[k.strip()] = v.strip()
    return parsed


def _parse_field_specs(specs: tuple[str, ...], mode: str) -> dict[str, FieldRule]:
    """Parse --field name=spec options, supporting selector@attr shorthand in HTML mode."""
    fields: dict[str, FieldRule] = {}
    for spec in specs:
        if "=" not in spec:
            raise click.BadParameter(f"Expected 'NAME=SELECTOR_OR_PATH', got '{spec}'.")
        name, expr = spec.split("=", 1)
        name = name.strip()
        expr = expr.strip()
        if mode == "html" and "@" in expr:
            selector, attr = expr.rsplit("@", 1)
            fields[name] = FieldRule(selector=selector.strip() or ".", attr=attr.strip())
        else:
            fields[name] = FieldRule.from_raw(expr, mode)
    return fields


def _get_store(ctx: click.Context) -> ConfigStore:
    return ctx.obj["store"]


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, "-V", "--version")
@click.option(
    "-c",
    "--config",
    "config_path",
    type=click.Path(dir_okay=False, path_type=Path),
    default=None,
    help="Path to sites YAML configuration file.",
)
@click.pass_context
def cli(ctx: click.Context, config_path: Path | None) -> None:
    """CLI SiteSearch Universal — search configured websites directly from your terminal."""
    ctx.ensure_object(dict)
    ctx.obj["store"] = ConfigStore(config_path)


@cli.command("init")
@click.option("--empty", is_flag=True, help="Create an empty configuration without starter presets.")
@click.option("--force", is_flag=True, help="Overwrite existing configuration file.")
@click.pass_context
def init_cmd(ctx: click.Context, empty: bool, force: bool) -> None:
    """Initialize the website configuration file (optionally with starter presets)."""
    store = _get_store(ctx)
    if store.exists() and not force:
        raise click.ClickException(
            f"Config already exists at {store.path}. Pass --force to overwrite."
        )
    config = AppConfig() if force else store.load_or_create_empty()
    if not empty:
        for alias in DEFAULT_STARTER_ALIASES:
            config.sites[alias] = get_preset(alias)
    saved_path = store.save(config)
    console.print(
        f"[green]Initialized config[/] at [bold]{saved_path}[/] "
        f"with {len(config.sites)} site(s)."
    )


@cli.command("search")
@click.argument("args", nargs=-1, required=True, metavar="[SITE] QUERY...")
@click.option("-n", "--limit", type=int, default=None, help="Maximum results per site.")
@click.option("-p", "--page", type=int, default=1, help="Starting page number.")
@click.option("--pages", type=int, default=1, help="Number of pages to fetch.")
@click.option("--all", "search_all", is_flag=True, help="Search all configured websites.")
@click.option("-t", "--tag", default=None, help="Search all configured sites with this tag.")
@click.option("--json", "as_json", is_flag=True, help="Output results as JSON.")
@click.option("--plain", is_flag=True, help="Output plain text without Rich formatting.")
@click.option("-o", "--open", "open_browser", is_flag=True, help="Open the search URL in your browser.")
@click.option("--open-index", type=int, default=None, help="Open the N-th result URL (1-indexed) in your browser.")
@click.option("-H", "--header", "headers", multiple=True, help="Extra HTTP header ('Key: Value').")
@click.option("--timeout", type=float, default=None, help="Request timeout in seconds.")
@click.pass_context
def search_cmd(
    ctx: click.Context,
    args: tuple[str, ...],
    limit: int | None,
    page: int,
    pages: int,
    search_all: bool,
    tag: str | None,
    as_json: bool,
    plain: bool,
    open_browser: bool,
    open_index: int | None,
    headers: tuple[str, ...],
    timeout: float | None,
) -> None:
    """Search one or more configured websites for QUERY."""
    store = _get_store(ctx)
    extra_headers = _parse_kv_pairs(headers, sep=":")

    try:
        app_config = store.load()
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc

    if search_all or tag:
        query_str = " ".join(args).strip()
        if not query_str:
            raise click.ClickException("Please provide a search query.")
        targets = list(app_config.sites.values())
        if tag:
            tag_lower = tag.lower()
            targets = [s for s in targets if any(t.lower() == tag_lower for t in s.tags)]
        if not targets:
            raise click.ClickException("No matching configured websites found.")
    else:
        site = args[0]
        query_str = " ".join(args[1:]).strip()
        if site not in app_config.sites:
            available = ", ".join(sorted(app_config.sites.keys())) or "(none)"
            raise click.ClickException(f"Unknown site '{site}'. Configured: {available}")
        if not query_str:
            raise click.ClickException("Please provide a search query after the site alias.")
        targets = [app_config.sites[site]]

    effective_limit = limit if limit is not None else app_config.defaults.limit

    if open_browser:
        for target in targets:
            url = build_open_url(target, query_str, page=page, limit=effective_limit)
            webbrowser.open(url)
            console.print(f"[green]Opened[/] {url}")
        if open_index is None and not as_json:
            return

    responses: list[SearchResponse] = []
    errors: list[tuple[str, str]] = []
    for target in targets:
        try:
            resp = run_site_search(
                site=target,
                query=query_str,
                defaults=app_config.defaults,
                limit=effective_limit,
                page=page,
                pages=pages,
                extra_headers=extra_headers or None,
                timeout_override=timeout,
            )
            responses.append(resp)
        except FetchError as exc:
            if len(targets) == 1:
                raise click.ClickException(str(exc)) from exc
            errors.append((target.alias, str(exc)))

    if open_index is not None and responses:
        all_items = [item for r in responses for item in r.items]
        if open_index < 1 or open_index > len(all_items):
            raise click.ClickException(
                f"--open-index {open_index} out of range (1..{len(all_items)})."
            )
        chosen = all_items[open_index - 1]
        target_url = chosen.get("url") or chosen.get("link")
        if not target_url:
            raise click.ClickException(f"Result #{open_index} has no URL field.")
        webbrowser.open(target_url)
        console.print(f"[green]Opened[/] {target_url}")

    if as_json:
        click.echo(format_search_json(responses))
    elif plain:
        for resp in responses:
            render_search_plain(console, resp)
    else:
        for resp in responses:
            render_search_rich(console, resp)

    for alias, msg in errors:
        err_console.print(f"[red]Error[/] ({alias}): {msg}")


@cli.command("list")
@click.option("-t", "--tag", default=None, help="Filter sites by tag.")
@click.option("--json", "as_json", is_flag=True, help="Output site configs as JSON.")
@click.pass_context
def list_cmd(ctx: click.Context, tag: str | None, as_json: bool) -> None:
    """List saved website configurations."""
    store = _get_store(ctx)
    try:
        sites = store.list_sites(tag=tag)
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc

    if as_json:
        click.echo(
            json.dumps(
                {s.alias: s.to_dict() for s in sites},
                indent=2,
                ensure_ascii=False,
            )
        )
        return
    render_sites_table(console, sites, title=f"Configured Websites ({store.path})")


@cli.command("show")
@click.argument("alias")
@click.pass_context
def show_cmd(ctx: click.Context, alias: str) -> None:
    """Show the saved configuration for a website."""
    store = _get_store(ctx)
    try:
        _, site = store.get_site(alias)
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc
    render_site_detail(console, site)


@cli.command("add")
@click.argument("alias")
@click.option("--name", default=None, help="Human-readable website name.")
@click.option("--description", default=None, help="Short description.")
@click.option("-t", "--tag", "tags", multiple=True, help="Tag (repeatable).")
@click.option("--mode", type=click.Choice(["html", "json"], case_sensitive=False), default=None)
@click.option("--method", type=click.Choice(["GET", "POST"], case_sensitive=False), default="GET")
@click.option("--url", default=None, help="Search URL template (supports {query}, {page}, {limit}).")
@click.option("--container", default=None, help="CSS selector for each result container (html mode).")
@click.option("--results-path", default=None, help="JSON path to results array (json mode).")
@click.option("--field", "fields", multiple=True, help="Field rule 'name=selector' or 'name=selector@attr'.")
@click.option("-H", "--header", "headers", multiple=True, help="HTTP header 'Key: Value'.")
@click.option("-p", "--param", "params", multiple=True, help="Query param 'key=value'.")
@click.option("--base-url", default=None, help="Base URL for resolving relative links.")
@click.option("--open-url", default=None, help="Browser URL template if different from --url.")
@click.option("--timeout", type=float, default=None, help="Request timeout in seconds.")
@click.option("--overwrite", is_flag=True, help="Overwrite if alias already exists.")
@click.pass_context
def add_cmd(
    ctx: click.Context,
    alias: str,
    name: str | None,
    description: str | None,
    tags: tuple[str, ...],
    mode: str | None,
    method: str,
    url: str | None,
    container: str | None,
    results_path: str | None,
    fields: tuple[str, ...],
    headers: tuple[str, ...],
    params: tuple[str, ...],
    base_url: str | None,
    open_url: str | None,
    timeout: float | None,
    overwrite: bool,
) -> None:
    """Save a new website configuration (via flags or interactive prompts)."""
    store = _get_store(ctx)

    # Interactive wizard when --url is omitted
    if url is None:
        console.print(f"[bold cyan]Adding website configuration:[/] {alias}")
        name = name or click.prompt("Display name", default=alias)
        mode = (mode or click.prompt("Mode", type=click.Choice(["html", "json"]), default="html")).lower()
        url = click.prompt("Search URL template (use {query} placeholder)")
        if mode == "html":
            container = container or click.prompt("Result item CSS container selector")
        else:
            results_path = results_path if results_path is not None else click.prompt(
                "JSON path to results array (blank for root)", default=""
            )
        parsed_fields: dict[str, FieldRule] = {}
        if not fields:
            console.print("[dim]Define fields to extract (HTML supports selector@attr, e.g. a@href).[/]")
            title_spec = click.prompt("Title selector/path", default="h2" if mode == "html" else "title")
            url_spec = click.prompt("URL selector/path", default="a@href" if mode == "html" else "url")
            snippet_spec = click.prompt("Snippet selector/path (blank to skip)", default="")
            raw_specs = [f"title={title_spec}", f"url={url_spec}"]
            if snippet_spec:
                raw_specs.append(f"snippet={snippet_spec}")
            parsed_fields = _parse_field_specs(tuple(raw_specs), mode)
        else:
            parsed_fields = _parse_field_specs(fields, mode)
    else:
        mode = (mode or "html").lower()
        if not fields:
            raise click.ClickException("Specify at least one --field (e.g. --field title=h2 --field url=a@href).")
        parsed_fields = _parse_field_specs(fields, mode)

    site = SiteConfig(
        alias=alias,
        name=name,
        description=description,
        tags=list(tags),
        mode=mode,
        method=method.upper(),
        url=url,
        params=_parse_kv_pairs(params, sep="="),
        headers=_parse_kv_pairs(headers, sep=":"),
        container=container,
        results_path=results_path,
        fields=parsed_fields,
        base_url=base_url,
        open_url=open_url,
        timeout=timeout,
    )

    try:
        saved_path = store.upsert_site(site, overwrite=overwrite)
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc

    console.print(f"[green]Saved[/] '{alias}' to [bold]{saved_path}[/].")


@cli.command("edit")
@click.argument("alias")
@click.option("--name", default=None)
@click.option("--description", default=None)
@click.option("-t", "--tag", "tags", multiple=True, help="Replace tags with these values.")
@click.option("--mode", type=click.Choice(["html", "json"], case_sensitive=False), default=None)
@click.option("--method", type=click.Choice(["GET", "POST"], case_sensitive=False), default=None)
@click.option("--url", default=None)
@click.option("--container", default=None)
@click.option("--results-path", default=None)
@click.option("--field", "fields", multiple=True, help="Add/update field 'name=spec'.")
@click.option("--remove-field", "remove_fields", multiple=True, help="Remove field by name.")
@click.option("-H", "--header", "headers", multiple=True, help="Add/update header 'Key: Value'.")
@click.option("--remove-header", "remove_headers", multiple=True, help="Remove header by name.")
@click.option("-p", "--param", "params", multiple=True, help="Add/update query param 'key=value'.")
@click.option("--base-url", default=None)
@click.option("--open-url", default=None)
@click.option("--timeout", type=float, default=None)
@click.pass_context
def edit_cmd(
    ctx: click.Context,
    alias: str,
    name: str | None,
    description: str | None,
    tags: tuple[str, ...],
    mode: str | None,
    method: str | None,
    url: str | None,
    container: str | None,
    results_path: str | None,
    fields: tuple[str, ...],
    remove_fields: tuple[str, ...],
    headers: tuple[str, ...],
    remove_headers: tuple[str, ...],
    params: tuple[str, ...],
    base_url: str | None,
    open_url: str | None,
    timeout: float | None,
) -> None:
    """Update an existing website configuration."""
    store = _get_store(ctx)
    try:
        _, site = store.get_site(alias)
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc

    if name is not None:
        site.name = name
    if description is not None:
        site.description = description
    if tags:
        site.tags = list(tags)
    if mode is not None:
        site.mode = mode.lower()
    if method is not None:
        site.method = method.upper()
    if url is not None:
        site.url = url
    if container is not None:
        site.container = container
    if results_path is not None:
        site.results_path = results_path
    if base_url is not None:
        site.base_url = base_url
    if open_url is not None:
        site.open_url = open_url
    if timeout is not None:
        site.timeout = timeout

    if headers:
        site.headers.update(_parse_kv_pairs(headers, sep=":"))
    for h in remove_headers:
        site.headers.pop(h, None)
    if params:
        site.params.update(_parse_kv_pairs(params, sep="="))
    if fields:
        site.fields.update(_parse_field_specs(fields, site.mode))
    for f in remove_fields:
        site.fields.pop(f, None)

    try:
        saved_path = store.upsert_site(site, overwrite=True)
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc
    console.print(f"[green]Updated[/] '{alias}' in [bold]{saved_path}[/].")


@cli.command("remove")
@click.argument("alias")
@click.pass_context
def remove_cmd(ctx: click.Context, alias: str) -> None:
    """Remove a saved website configuration."""
    store = _get_store(ctx)
    try:
        saved_path = store.remove_site(alias)
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc
    console.print(f"[green]Removed[/] '{alias}' from {saved_path}.")


@cli.command("test")
@click.argument("alias")
@click.argument("query", nargs=-1, required=True)
@click.option("-n", "--limit", type=int, default=5)
@click.pass_context
def test_cmd(ctx: click.Context, alias: str, query: tuple[str, ...], limit: int) -> None:
    """Run a diagnostic search against a configured site."""
    store = _get_store(ctx)
    query_str = " ".join(query).strip()
    try:
        app_config, site = store.get_site(alias)
        resp = run_site_search(site, query_str, defaults=app_config.defaults, limit=limit)
    except (ConfigError, FetchError) as exc:
        raise click.ClickException(str(exc)) from exc

    diag = (
        f"URL: {resp.request_url}\n"
        f"Status: {resp.status_code} ({resp.elapsed_ms:.0f} ms)\n"
        f"Mode: {site.mode}\n"
        f"Matched containers/items: {resp.stats.containers_matched}\n"
        f"Extracted results: {resp.stats.items_extracted}"
    )
    console.print(Panel(diag, title=f"Diagnostics: {alias}", border_style="cyan"))
    if resp.items:
        render_search_rich(console, resp)
    else:
        target = site.container if site.mode == "html" else (site.results_path or ".")
        console.print(
            f"[yellow]Hint:[/] No items extracted. Verify '{target}' matches the response."
        )


@cli.command("inspect")
@click.argument("url")
@click.option("-s", "--selector", default=None, help="CSS selector to test against HTML.")
@click.option("-n", "--limit", type=int, default=5, help="Sample count.")
@click.option("-H", "--header", "headers", multiple=True, help="HTTP header 'Key: Value'.")
def inspect_cmd(url: str, selector: str | None, limit: int, headers: tuple[str, ...]) -> None:
    """Fetch a URL to inspect JSON structure or test CSS selectors live."""
    extra_headers = _parse_kv_pairs(headers, sep=":")
    try:
        info = inspect_url(url, selector=selector, headers=extra_headers or None, limit=limit)
    except Exception as exc:
        raise click.ClickException(f"Inspect failed: {exc}") from exc

    console.print_json(json.dumps(info, indent=2, ensure_ascii=False))


@cli.group("preset")
def preset_group() -> None:
    """Browse and install built-in website presets."""


@preset_group.command("list")
def preset_list_cmd() -> None:
    """List available built-in website presets."""
    render_sites_table(console, list_presets(), title="Built-in Website Presets")


@preset_group.command("install")
@click.argument("names", nargs=-1)
@click.option("--all", "install_all", is_flag=True, help="Install all built-in presets.")
@click.option("--overwrite", is_flag=True, help="Overwrite existing sites with the same alias.")
@click.pass_context
def preset_install_cmd(
    ctx: click.Context, names: tuple[str, ...], install_all: bool, overwrite: bool
) -> None:
    """Install one or more built-in presets into your config."""
    store = _get_store(ctx)
    selected = list(PRESET_DEFINITIONS.keys()) if install_all else list(names)
    if not selected:
        raise click.ClickException("Specify preset name(s) or pass --all.")

    config = store.load_or_create_empty()
    installed: list[str] = []
    skipped: list[str] = []
    for alias in selected:
        try:
            preset_site = get_preset(alias)
        except KeyError as exc:
            raise click.ClickException(str(exc)) from exc
        if alias in config.sites and not overwrite:
            skipped.append(alias)
            continue
        config.sites[alias] = preset_site
        installed.append(alias)

    saved_path = store.save(config)
    if installed:
        console.print(f"[green]Installed[/] {', '.join(installed)} into {saved_path}.")
    if skipped:
        console.print(
            f"[yellow]Skipped existing[/] {', '.join(skipped)} (pass --overwrite to replace)."
        )


@cli.group("config")
def config_group() -> None:
    """Inspect, edit, export, or import the configuration file."""


@config_group.command("path")
@click.pass_context
def config_path_cmd(ctx: click.Context) -> None:
    """Print the resolved configuration file path."""
    store = _get_store(ctx)
    click.echo(str(store.path))


@config_group.command("edit")
@click.pass_context
def config_edit_cmd(ctx: click.Context) -> None:
    """Open the configuration file in $EDITOR."""
    store = _get_store(ctx)
    if not store.exists():
        store.save(store.load_or_create_empty())
    editor = os.environ.get("EDITOR") or os.environ.get("VISUAL") or "vi"
    subprocess.run([editor, str(store.path)], check=False)


@config_group.command("export")
@click.argument("output", type=click.Path(dir_okay=False, path_type=Path), required=False)
@click.pass_context
def config_export_cmd(ctx: click.Context, output: Path | None) -> None:
    """Export the current configuration YAML to stdout or a file."""
    store = _get_store(ctx)
    try:
        store.load()
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc
    content = store.path.read_text(encoding="utf-8")
    if output is None:
        click.echo(content, nl=False)
    else:
        output.write_text(content, encoding="utf-8")
        console.print(f"[green]Exported[/] config to {output}.")


@config_group.command("import")
@click.argument("source", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--overwrite", is_flag=True, help="Overwrite conflicting site aliases.")
@click.pass_context
def config_import_cmd(ctx: click.Context, source: Path, overwrite: bool) -> None:
    """Import site configurations from another YAML file."""
    store = _get_store(ctx)
    try:
        incoming = ConfigStore(source).load()
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc

    current = store.load_or_create_empty()
    added = 0
    for alias, site in incoming.sites.items():
        if alias in current.sites and not overwrite:
            continue
        current.sites[alias] = site
        added += 1
    saved_path = store.save(current)
    console.print(f"[green]Imported[/] {added} site(s) into {saved_path}.")


# Helpful short aliases
cli.add_command(search_cmd, name="s")
cli.add_command(list_cmd, name="ls")
cli.add_command(remove_cmd, name="rm")


def main() -> None:
    cli(obj={})


if __name__ == "__main__":
    main()
