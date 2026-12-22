# CLI SiteSearch Universal

**CLI SiteSearch Universal** (`site-searcher` / `ss`) is a configurable CLI website searcher that saves per-site HTML scraping and JSON API configurations in YAML and displays results directly in your terminal.

## Features

- **HTML & JSON modes**: Extract results using CSS selectors (`beautifulsoup4`) or dotted/indexed JSON paths.
- **Persistent YAML configs**: Save, edit, tag, export, and import per-site search templates.
- **Built-in presets**: Includes ready-to-use configs for Hacker News (`hn`), Wikipedia (`wikipedia`), GitHub (`github`), npm (`npm`), Open Library (`openlibrary`), MDN (`mdn`), DuckDuckGo (`ddg`), and PyPI (`pypi`).
- **Environment variable expansion**: Keep API keys out of your config file using `${ENV_VAR}`, `${ENV_VAR:-default}`, and `${ENV_VAR:+prefix}`.
- **Live diagnostics & inspection**: Debug selectors with `ss test` and probe new endpoints with `ss inspect`.
- **Flexible output**: Rich terminal formatting, `--plain`, `--json`, multi-site search (`--all` / `--tag`), and `--open` / `--open-index` browser launch.

## Installation

Using `pipx` (recommended for global CLI availability):

```bash
pipx install .
```

Or in a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Quick Start

```bash
# Initialize ~/.config/site-searcher/sites.yaml with starter presets
ss init

# List configured websites
ss list

# Search Hacker News
ss search hn "rust cli"

# Search multiple sites by tag or across all sites
ss search --tag code httpx
ss search --all "python packaging" --json

# Run diagnostic test on a site config
ss test hn "sqlite"

# Inspect a live URL / CSS selector before saving a config
ss inspect "https://example.com/search?q=test" --selector "article.result"
```

## Managing Website Configurations

Add a custom HTML website via CLI flags (`selector@attr` extracts an HTML attribute):

```bash
ss add lobsters \
  --name "Lobsters" \
  --mode html \
  --tag tech \
  --url "https://lobste.rs/search" \
  --param q="{query}" \
  --param what=stories \
  --base-url "https://lobste.rs" \
  --container "li.story" \
  --field title="a.u-url" \
  --field url="a.u-url@href" \
  --field score="div.score"
```

Or run `ss add mysite` without `--url` to use the interactive wizard.

Other config commands:
- `ss show <alias>` — view saved YAML configuration
- `ss edit <alias> --url ... --field ...` — update an existing configuration
- `ss rm <alias>` — remove a site configuration
- `ss preset list` / `ss preset install <name|--all>` — manage built-in presets
- `ss config path` / `ss config edit` / `ss config export` / `ss config import`

See [examples/sites.example.yaml](examples/sites.example.yaml) for a full YAML reference.

## Configuration Resolution

`site-searcher` looks for your YAML config in this order:
1. `--config /path/to/sites.yaml`
2. `SITE_SEARCHER_CONFIG` environment variable
3. `./sites.yaml` in the current directory
4. `~/.config/site-searcher/sites.yaml`

## Template Placeholders & Env Vars

- `{query}` — URL-encoded in URLs, raw in `params` / `json_body`
- `{query_raw}` — always unencoded query
- `{page}` — current page (adjusted by `start_page`)
- `{page_zero}` — 0-indexed page number
- `{offset}` — `(page - 1) * (page_size or limit)`
- `{limit}` — requested result count
- `${ENV_VAR}`, `${ENV_VAR:-default}`, `${ENV_VAR:+prefix}` — expanded at request time in `headers`, `cookies`, `params`, and bodies (empty headers are omitted automatically).

## Development

```bash
pytest -v
```
