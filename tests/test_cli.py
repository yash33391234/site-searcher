"""End-to-end CLI tests using Click's CliRunner."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from site_searcher.cli import cli
from site_searcher.config import ConfigStore
from site_searcher.extractor import ExtractionStats
from site_searcher.runner import SearchResponse


def test_cli_init_list_add_edit_remove(tmp_path: Path) -> None:
    cfg = tmp_path / "sites.yaml"
    runner = CliRunner()

    res = runner.invoke(cli, ["--config", str(cfg), "init"])
    assert res.exit_code == 0, res.output
    assert cfg.exists()

    res = runner.invoke(cli, ["--config", str(cfg), "list", "--json"])
    assert res.exit_code == 0, res.output
    listed = json.loads(res.output)
    assert "hn" in listed
    assert "wikipedia" in listed

    res = runner.invoke(
        cli,
        [
            "--config",
            str(cfg),
            "add",
            "lobste",
            "--name",
            "Lobsters",
            "--mode",
            "html",
            "--tag",
            "tech",
            "--url",
            "https://lobste.rs/search?q={query}",
            "--container",
            "li.story",
            "--field",
            "title=a.u-url",
            "--field",
            "url=a.u-url@href",
        ],
    )
    assert res.exit_code == 0, res.output

    res = runner.invoke(cli, ["--config", str(cfg), "show", "lobste"])
    assert res.exit_code == 0, res.output
    assert "lobste.rs" in res.output

    res = runner.invoke(
        cli,
        [
            "--config",
            str(cfg),
            "edit",
            "lobste",
            "--name",
            "Lobsters Tech",
            "--field",
            "score=div.score",
        ],
    )
    assert res.exit_code == 0, res.output

    store = ConfigStore(cfg)
    _, site = store.get_site("lobste")
    assert site.name == "Lobsters Tech"
    assert site.fields["url"].attr == "href"
    assert site.fields["score"].selector == "div.score"

    res = runner.invoke(cli, ["--config", str(cfg), "rm", "lobste"])
    assert res.exit_code == 0, res.output
    assert "lobste" not in store.load().sites


def test_cli_search_all_and_single(tmp_path: Path, monkeypatch) -> None:
    cfg = tmp_path / "sites.yaml"
    runner = CliRunner()
    runner.invoke(cli, ["--config", str(cfg), "init"])

    def fake_run_site_search(site, query, **kwargs):
        return SearchResponse(
            site=site,
            query=query,
            request_url=f"https://mock/{site.alias}?q={query}",
            status_code=200,
            elapsed_ms=12.5,
            items=[{"title": f"{site.alias}: {query}", "url": f"https://mock/{site.alias}/1"}],
            stats=ExtractionStats(containers_matched=1, items_extracted=1),
        )

    monkeypatch.setattr("site_searcher.cli.run_site_search", fake_run_site_search)

    res = runner.invoke(cli, ["--config", str(cfg), "search", "hn", "rust", "cli", "--json"])
    assert res.exit_code == 0, res.output
    data = json.loads(res.output)
    assert data["site"] == "hn"
    assert data["query"] == "rust cli"
    assert data["results"][0]["title"] == "hn: rust cli"

    res_all = runner.invoke(cli, ["--config", str(cfg), "search", "--tag", "code", "httpx", "--json"])
    assert res_all.exit_code == 0, res_all.output
    multi = json.loads(res_all.output)
    assert isinstance(multi, list)
    assert len(multi) >= 2
    assert all(entry["query"] == "httpx" for entry in multi)
