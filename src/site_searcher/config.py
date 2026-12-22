"""Configuration schema, validation, and YAML persistence for site-searcher."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

VALID_MODES = ("html", "json")
VALID_METHODS = ("GET", "POST")
ALIAS_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")


class ConfigError(Exception):
    """Raised when a site configuration or config file is invalid."""


@dataclass
class FieldRule:
    """Extraction rule for a single field on a search result item."""

    selector: str | None = None
    path: str | None = None
    attr: str | None = None
    regex: str | None = None
    template: str | None = None
    default: str | None = None
    default_template: str | None = None
    strip: bool = True
    strip_html: bool = False
    all: bool = False
    join: str = ", "
    resolve_url: bool = False

    @classmethod
    def from_raw(cls, raw: str | dict[str, Any], mode: str) -> FieldRule:
        """Parse a field rule from either a shorthand string or a dict."""
        if isinstance(raw, str):
            if mode == "json":
                return cls(path=raw)
            return cls(selector=raw)
        if not isinstance(raw, dict):
            raise ConfigError(f"Field rule must be a string or mapping, got {type(raw).__name__}")
        return cls(
            selector=raw.get("selector"),
            path=raw.get("path"),
            attr=raw.get("attr"),
            regex=raw.get("regex"),
            template=raw.get("template"),
            default=raw.get("default"),
            default_template=raw.get("default_template"),
            strip=bool(raw.get("strip", True)),
            strip_html=bool(raw.get("strip_html", False)),
            all=bool(raw.get("all", False)),
            join=str(raw.get("join", ", ")),
            resolve_url=bool(raw.get("resolve_url", False)),
        )

    def to_raw(self, mode: str) -> str | dict[str, Any]:
        """Serialize to compact YAML-friendly string or dict."""
        only_primary = (
            self.attr is None
            and self.regex is None
            and self.template is None
            and self.default is None
            and self.default_template is None
            and self.strip is True
            and self.strip_html is False
            and self.all is False
            and self.join == ", "
            and self.resolve_url is False
        )
        if only_primary:
            if mode == "json" and self.path is not None and self.selector is None:
                return self.path
            if mode == "html" and self.selector is not None and self.path is None:
                return self.selector

        data: dict[str, Any] = {}
        if self.selector is not None:
            data["selector"] = self.selector
        if self.path is not None:
            data["path"] = self.path
        if self.attr is not None:
            data["attr"] = self.attr
        if self.regex is not None:
            data["regex"] = self.regex
        if self.template is not None:
            data["template"] = self.template
        if self.default is not None:
            data["default"] = self.default
        if self.default_template is not None:
            data["default_template"] = self.default_template
        if not self.strip:
            data["strip"] = False
        if self.strip_html:
            data["strip_html"] = True
        if self.all:
            data["all"] = True
        if self.join != ", ":
            data["join"] = self.join
        if self.resolve_url:
            data["resolve_url"] = True
        return data


@dataclass
class SiteConfig:
    """Configuration for searching a single website."""

    alias: str
    url: str
    mode: str = "html"
    name: str | None = None
    description: str | None = None
    tags: list[str] = field(default_factory=list)
    method: str = "GET"
    params: dict[str, Any] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)
    cookies: dict[str, str] = field(default_factory=dict)
    body: str | dict[str, Any] | None = None
    json_body: dict[str, Any] | list[Any] | None = None
    container: str | None = None
    results_path: str | None = None
    fields: dict[str, FieldRule] = field(default_factory=dict)
    base_url: str | None = None
    open_url: str | None = None
    timeout: float | None = None
    start_page: int = 1
    page_size: int | None = None
    follow_redirects: bool = True

    def validate(self) -> None:
        """Validate required fields and mode-specific settings."""
        if not ALIAS_RE.match(self.alias):
            raise ConfigError(
                f"Invalid site alias '{self.alias}': use letters, numbers, '-' or '_'."
            )
        if not self.url or not self.url.strip():
            raise ConfigError(f"Site '{self.alias}' must define a non-empty 'url'.")
        if self.mode not in VALID_MODES:
            raise ConfigError(
                f"Site '{self.alias}' has invalid mode '{self.mode}'. Expected one of {VALID_MODES}."
            )
        if self.method.upper() not in VALID_METHODS:
            raise ConfigError(
                f"Site '{self.alias}' has invalid method '{self.method}'. Expected one of {VALID_METHODS}."
            )
        self.method = self.method.upper()
        if self.mode == "html" and not self.container:
            raise ConfigError(
                f"Site '{self.alias}' uses mode 'html' and must define a 'container' CSS selector."
            )
        if not self.fields:
            raise ConfigError(f"Site '{self.alias}' must define at least one field in 'fields'.")

    @classmethod
    def from_dict(cls, alias: str, raw: dict[str, Any]) -> SiteConfig:
        """Construct and validate a SiteConfig from a parsed YAML dict."""
        if not isinstance(raw, dict):
            raise ConfigError(f"Site '{alias}' configuration must be a mapping.")
        mode = str(raw.get("mode", "html")).lower()
        raw_fields = raw.get("fields") or {}
        if not isinstance(raw_fields, dict):
            raise ConfigError(f"Site '{alias}' 'fields' must be a mapping.")
        fields = {
            str(k): FieldRule.from_raw(v, mode) for k, v in raw_fields.items()
        }
        tags_raw = raw.get("tags") or []
        if isinstance(tags_raw, str):
            tags = [t.strip() for t in tags_raw.split(",") if t.strip()]
        else:
            tags = [str(t) for t in tags_raw]

        site = cls(
            alias=alias,
            url=str(raw.get("url", "")),
            mode=mode,
            name=raw.get("name"),
            description=raw.get("description"),
            tags=tags,
            method=str(raw.get("method", "GET")).upper(),
            params=dict(raw.get("params") or {}),
            headers={str(k): str(v) for k, v in (raw.get("headers") or {}).items()},
            cookies={str(k): str(v) for k, v in (raw.get("cookies") or {}).items()},
            body=raw.get("body"),
            json_body=raw.get("json_body"),
            container=raw.get("container"),
            results_path=raw.get("results_path"),
            fields=fields,
            base_url=raw.get("base_url"),
            open_url=raw.get("open_url"),
            timeout=float(raw["timeout"]) if raw.get("timeout") is not None else None,
            start_page=int(raw.get("start_page", 1)),
            page_size=int(raw["page_size"]) if raw.get("page_size") is not None else None,
            follow_redirects=bool(raw.get("follow_redirects", True)),
        )
        site.validate()
        return site

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a clean YAML-friendly dict without null/default clutter."""
        data: dict[str, Any] = {}
        if self.name:
            data["name"] = self.name
        if self.description:
            data["description"] = self.description
        if self.tags:
            data["tags"] = self.tags
        data["mode"] = self.mode
        if self.method != "GET":
            data["method"] = self.method
        data["url"] = self.url
        if self.params:
            data["params"] = self.params
        if self.headers:
            data["headers"] = self.headers
        if self.cookies:
            data["cookies"] = self.cookies
        if self.body is not None:
            data["body"] = self.body
        if self.json_body is not None:
            data["json_body"] = self.json_body
        if self.base_url:
            data["base_url"] = self.base_url
        if self.open_url:
            data["open_url"] = self.open_url
        if self.container:
            data["container"] = self.container
        if self.results_path is not None:
            data["results_path"] = self.results_path
        if self.timeout is not None:
            data["timeout"] = self.timeout
        if self.start_page != 1:
            data["start_page"] = self.start_page
        if self.page_size is not None:
            data["page_size"] = self.page_size
        if not self.follow_redirects:
            data["follow_redirects"] = False
        data["fields"] = {k: v.to_raw(self.mode) for k, v in self.fields.items()}
        return data


@dataclass
class GlobalDefaults:
    """Global defaults shared across sites unless overridden per-site."""

    timeout: float = 15.0
    limit: int = 10
    user_agent: str = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> GlobalDefaults:
        if not raw:
            return cls()
        return cls(
            timeout=float(raw.get("timeout", 15.0)),
            limit=int(raw.get("limit", 10)),
            user_agent=str(raw.get("user_agent", cls.user_agent)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "timeout": self.timeout,
            "limit": self.limit,
            "user_agent": self.user_agent,
        }


@dataclass
class AppConfig:
    """Top-level configuration document."""

    version: int = 1
    defaults: GlobalDefaults = field(default_factory=GlobalDefaults)
    sites: dict[str, SiteConfig] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> AppConfig:
        if not isinstance(raw, dict):
            raise ConfigError("Root config must be a YAML mapping.")
        defaults = GlobalDefaults.from_dict(raw.get("defaults"))
        raw_sites = raw.get("sites") or {}
        if not isinstance(raw_sites, dict):
            raise ConfigError("'sites' must be a mapping of alias -> config.")
        sites = {
            str(alias): SiteConfig.from_dict(str(alias), cfg)
            for alias, cfg in raw_sites.items()
        }
        return cls(
            version=int(raw.get("version", 1)),
            defaults=defaults,
            sites=sites,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "defaults": self.defaults.to_dict(),
            "sites": {alias: site.to_dict() for alias, site in self.sites.items()},
        }


def resolve_config_path(explicit_path: str | Path | None = None) -> Path:
    """Determine which configuration file path to use."""
    if explicit_path is not None:
        return Path(explicit_path).expanduser()
    env_path = os.environ.get("SITE_SEARCHER_CONFIG")
    if env_path:
        return Path(env_path).expanduser()
    local_path = Path.cwd() / "sites.yaml"
    if local_path.exists():
        return local_path
    xdg_home = Path(os.environ.get("XDG_CONFIG_HOME", "~/.config")).expanduser()
    return xdg_home / "site-searcher" / "sites.yaml"


class ConfigStore:
    """Loads, validates, mutates, and persists website configurations."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = resolve_config_path(path)

    def exists(self) -> bool:
        return self.path.exists()

    def load(self) -> AppConfig:
        """Load configuration from disk, or raise ConfigError if missing/invalid."""
        if not self.path.exists():
            raise ConfigError(
                f"Config file not found at {self.path}. "
                "Run 'site-searcher init' or 'site-searcher add <alias>' to create one."
            )
        try:
            content = self.path.read_text(encoding="utf-8")
            raw = yaml.safe_load(content)
        except yaml.YAMLError as exc:
            raise ConfigError(f"Failed to parse YAML in {self.path}: {exc}") from exc
        if raw is None:
            return AppConfig()
        return AppConfig.from_dict(raw)

    def load_or_create_empty(self) -> AppConfig:
        """Load existing config or return an empty AppConfig if file does not exist."""
        if not self.path.exists():
            return AppConfig()
        return self.load()

    def save(self, config: AppConfig) -> Path:
        """Persist configuration cleanly to YAML."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        dumped = yaml.safe_dump(
            config.to_dict(),
            sort_keys=False,
            allow_unicode=True,
            default_flow_style=False,
        )
        self.path.write_text(dumped, encoding="utf-8")
        return self.path

    def get_site(self, alias: str) -> tuple[AppConfig, SiteConfig]:
        config = self.load()
        if alias not in config.sites:
            available = ", ".join(sorted(config.sites.keys())) or "(none)"
            raise ConfigError(
                f"Unknown site '{alias}'. Configured sites: {available}"
            )
        return config, config.sites[alias]

    def upsert_site(self, site: SiteConfig, overwrite: bool = False) -> Path:
        site.validate()
        config = self.load_or_create_empty()
        if site.alias in config.sites and not overwrite:
            raise ConfigError(
                f"Site '{site.alias}' already exists. Pass --overwrite or use 'edit'."
            )
        config.sites[site.alias] = site
        return self.save(config)

    def remove_site(self, alias: str) -> Path:
        config = self.load()
        if alias not in config.sites:
            raise ConfigError(f"Site '{alias}' does not exist.")
        del config.sites[alias]
        return self.save(config)

    def list_sites(self, tag: str | None = None) -> list[SiteConfig]:
        config = self.load()
        sites = list(config.sites.values())
        if tag:
            tag_lower = tag.lower()
            sites = [s for s in sites if any(t.lower() == tag_lower for t in s.tags)]
        return sites
