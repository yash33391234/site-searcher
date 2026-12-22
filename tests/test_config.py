"""Tests for configuration loading, validation, and persistence."""

from __future__ import annotations

from pathlib import Path

import pytest

from site_searcher.config import (
    AppConfig,
    ConfigError,
    ConfigStore,
    FieldRule,
    SiteConfig,
    resolve_config_path,
)
from site_searcher.presets import PRESET_DEFINITIONS, get_preset


def test_presets_all_valid() -> None:
    for alias in PRESET_DEFINITIONS:
        site = get_preset(alias)
        assert site.alias == alias
        assert site.fields


def test_config_roundtrip_yaml(tmp_path: Path) -> None:
    cfg_path = tmp_path / "sites.yaml"
    store = ConfigStore(cfg_path)
    site = SiteConfig(
        alias="docs",
        name="My Docs",
        tags=["docs", "internal"],
        mode="html",
        url="https://docs.example.com/search?q={query}",
        headers={"Authorization": "Bearer ${DOCS_TOKEN}"},
        container="div.result",
        fields={
            "title": FieldRule(selector="h3"),
            "url": FieldRule(selector="a", attr="href"),
            "snippet": FieldRule(selector="p.desc", default="No description"),
        },
    )
    store.upsert_site(site)

    loaded = store.load()
    assert "docs" in loaded.sites
    loaded_site = loaded.sites["docs"]
    assert loaded_site.name == "My Docs"
    assert loaded_site.tags == ["docs", "internal"]
    assert loaded_site.headers["Authorization"] == "Bearer ${DOCS_TOKEN}"
    assert loaded_site.fields["url"].attr == "href"


def test_upsert_prevents_accidental_overwrite(tmp_path: Path) -> None:
    store = ConfigStore(tmp_path / "sites.yaml")
    site = get_preset("hn")
    store.upsert_site(site)
    with pytest.raises(ConfigError, match="already exists"):
        store.upsert_site(site, overwrite=False)

    store.upsert_site(site, overwrite=True)
    assert len(store.list_sites()) == 1


def test_invalid_site_validation() -> None:
    with pytest.raises(ConfigError, match="container"):
        SiteConfig.from_dict(
            "bad",
            {
                "mode": "html",
                "url": "https://example.com/?q={query}",
                "fields": {"title": "h1"},
            },
        )

    with pytest.raises(ConfigError, match="alias"):
        SiteConfig.from_dict(
            "bad alias!",
            {
                "mode": "json",
                "url": "https://example.com/?q={query}",
                "fields": {"title": "title"},
            },
        )


def test_resolve_config_path_priority(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SITE_SEARCHER_CONFIG", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))

    assert resolve_config_path() == tmp_path / "xdg" / "site-searcher" / "sites.yaml"

    local = tmp_path / "sites.yaml"
    local.write_text("version: 1\n", encoding="utf-8")
    assert resolve_config_path() == local

    env_cfg = tmp_path / "env.yaml"
    monkeypatch.setenv("SITE_SEARCHER_CONFIG", str(env_cfg))
    assert resolve_config_path() == env_cfg

    explicit = tmp_path / "explicit.yaml"
    assert resolve_config_path(explicit) == explicit
