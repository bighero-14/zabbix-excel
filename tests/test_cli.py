"""cli.py: CLIレベル異常系のテスト（SPEC §3改訂で追加。§5・§9のcli層シナリオ）。

ZabbixApi の生成は cli モジュール内の名前を monkeypatch で FakeZabbixApi transport 付きの
ファクトリに差し替える（requests の実通信はしない。SPEC §9 モック方針）。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import load_workbook

from tests.conftest import FakeZabbixApi
from zbxexcel import cli as cli_mod
from zbxexcel.api import ZabbixApi
from zbxexcel.excel_io import write_template


@pytest.fixture
def sample_xlsx(tmp_path: Path) -> Path:
    path = tmp_path / "sample.xlsx"
    write_template(path)
    return path


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    """環境変数と.env探索パスを隔離する（開発機の実設定に依存しない）。"""
    monkeypatch.delenv("ZABBIX_URL", raising=False)
    monkeypatch.delenv("ZABBIX_TOKEN", raising=False)
    monkeypatch.chdir(tmp_path)


def _patch_api_factory(monkeypatch, fake: FakeZabbixApi) -> list[str]:
    """cli.ZabbixApi を fake transport 付きのファクトリに差し替え、渡されたURLを記録する。"""
    seen_urls: list[str] = []

    def factory(url: str, token: str) -> ZabbixApi:
        seen_urls.append(url)
        return ZabbixApi(url, token, transport=fake.transport)

    monkeypatch.setattr(cli_mod, "ZabbixApi", factory)
    return seen_urls


def test_diff_without_credentials_exits_2(sample_xlsx, clean_env, capsys):
    rc = cli_mod.main(["diff", "--excel", str(sample_xlsx)])

    assert rc == 2
    err = capsys.readouterr().err
    assert "ZABBIX_URL" in err
    assert ".env" in err  # 修復手順（設定方法）が表示される


def test_diff_with_invalid_token_exits_2(sample_xlsx, clean_env, monkeypatch, capsys):
    fake = FakeZabbixApi(version="7.0.0", fail_methods={
        "usermacro.get": "Not authorized.",
    })
    _patch_api_factory(monkeypatch, fake)
    monkeypatch.setenv("ZABBIX_URL", "http://localhost:8080")
    monkeypatch.setenv("ZABBIX_TOKEN", "bad-token")

    rc = cli_mod.main(["diff", "--excel", str(sample_xlsx)])

    assert rc == 2
    err = capsys.readouterr().err
    assert "認証に失敗" in err
    assert "再発行" in err  # トークン再発行手順


def test_unsupported_zabbix_version_exits_2(sample_xlsx, clean_env, monkeypatch, capsys):
    fake = FakeZabbixApi(version="5.4.1")
    _patch_api_factory(monkeypatch, fake)
    monkeypatch.setenv("ZABBIX_URL", "http://localhost:8080")
    monkeypatch.setenv("ZABBIX_TOKEN", "tok")

    rc = cli_mod.main(["diff", "--excel", str(sample_xlsx)])

    assert rc == 2
    assert "6.0以上" in capsys.readouterr().err


def test_apply_prompt_n_makes_no_changes(sample_xlsx, clean_env, monkeypatch, capsys):
    fake = FakeZabbixApi(version="7.0.0")
    _patch_api_factory(monkeypatch, fake)
    monkeypatch.setenv("ZABBIX_URL", "http://localhost:8080")
    monkeypatch.setenv("ZABBIX_TOKEN", "tok")
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")

    wb = load_workbook(sample_xlsx)
    wb["Hosts"].append([
        "", "web01", "", "Linux servers", "", "agent", "10.0.0.1", "", "10050",
        "TRUE", "enabled", "", "", "",
    ])
    wb.save(sample_xlsx)

    rc = cli_mod.main(["apply", "--excel", str(sample_xlsx)])

    assert rc == 0
    assert fake.store["host"] == {}  # 何も作成されていない
    assert fake.store["hostgroup"] == {}
    assert "変更を行わず" in capsys.readouterr().out


def test_apply_prompt_y_applies_changes(sample_xlsx, clean_env, monkeypatch):
    fake = FakeZabbixApi(version="7.0.0")
    _patch_api_factory(monkeypatch, fake)
    monkeypatch.setenv("ZABBIX_URL", "http://localhost:8080")
    monkeypatch.setenv("ZABBIX_TOKEN", "tok")
    monkeypatch.setattr("builtins.input", lambda prompt="": "y")

    wb = load_workbook(sample_xlsx)
    wb["Hosts"].append([
        "", "web01", "", "Linux servers", "", "agent", "10.0.0.1", "", "10050",
        "TRUE", "enabled", "", "", "",
    ])
    wb.save(sample_xlsx)

    rc = cli_mod.main(["apply", "--excel", str(sample_xlsx)])

    assert rc == 0
    assert any(o.get("host") == "web01" for o in fake.store["host"].values())


def test_config_sheet_url_used_as_fallback(sample_xlsx, clean_env, monkeypatch):
    """指摘7回帰: _ConfigシートB1のzabbix_urlがURLフォールバックとして使われる
    （SPEC §4-1: OS環境変数 > xlsx隣.env > カレント.env > _Config B1）。"""
    fake = FakeZabbixApi(version="7.0.0")
    seen_urls = _patch_api_factory(monkeypatch, fake)
    monkeypatch.setenv("ZABBIX_TOKEN", "tok")  # URLは環境変数に設定しない

    wb = load_workbook(sample_xlsx)
    wb["_Config"]["B1"] = "http://from-config-sheet:8080"
    wb.save(sample_xlsx)

    rc = cli_mod.main(["diff", "--excel", str(sample_xlsx)])

    assert rc == 0
    assert seen_urls and "from-config-sheet" in seen_urls[0]


def test_env_var_url_wins_over_config_sheet(sample_xlsx, clean_env, monkeypatch):
    fake = FakeZabbixApi(version="7.0.0")
    seen_urls = _patch_api_factory(monkeypatch, fake)
    monkeypatch.setenv("ZABBIX_URL", "http://from-env:8080")
    monkeypatch.setenv("ZABBIX_TOKEN", "tok")

    wb = load_workbook(sample_xlsx)
    wb["_Config"]["B1"] = "http://from-config-sheet:8080"
    wb.save(sample_xlsx)

    rc = cli_mod.main(["diff", "--excel", str(sample_xlsx)])

    assert rc == 0
    assert seen_urls and "from-env" in seen_urls[0]


def test_env_file_with_utf8_bom_is_parsed(sample_xlsx, clean_env, monkeypatch, tmp_path):
    """指摘8回帰: BOM付きUTF-8の.env（PowerShell Set-Content既定）でも先頭キーを読める。"""
    fake = FakeZabbixApi(version="7.0.0")
    seen_urls = _patch_api_factory(monkeypatch, fake)

    env_path = sample_xlsx.parent / ".env"
    env_path.write_bytes(
        b"\xef\xbb\xbf"  # UTF-8 BOM
        b"ZABBIX_URL=http://from-bom-env:8080\n"
        b"ZABBIX_TOKEN=tok-from-env\n"
    )

    rc = cli_mod.main(["diff", "--excel", str(sample_xlsx)])

    assert rc == 0
    assert seen_urls and "from-bom-env" in seen_urls[0]
