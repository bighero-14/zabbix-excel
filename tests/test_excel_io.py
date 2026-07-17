"""excel_io.py: xlsx読み込み・ひな型生成のテスト。"""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from zbxexcel.excel_io import (
    ExcelFormatError,
    SHEET_HEADERS,
    load_workbook_config,
    write_config_to_workbook,
    write_template,
)
from zbxexcel.model import DesiredConfig, Host, HostGroup


def test_init_round_trip(tmp_path: Path):
    path = tmp_path / "sample.xlsx"
    write_template(path)
    assert path.exists()

    cfg = load_workbook_config(path)
    assert cfg.zabbix_url is None
    assert cfg.hostgroups == []
    assert cfg.hosts == []
    assert cfg.templates == []
    assert cfg.items == []
    assert cfg.triggers == []
    assert cfg.webscenarios == []
    assert cfg.websteps == []


def test_load_missing_sheet_raises(tmp_path: Path):
    path = tmp_path / "broken.xlsx"
    wb = Workbook()
    wb.active.title = "_Config"
    wb.save(path)

    with pytest.raises(ExcelFormatError) as exc_info:
        load_workbook_config(path)
    assert "HostGroups" in str(exc_info.value)


def test_load_header_mismatch_raises(tmp_path: Path):
    path = tmp_path / "badheader.xlsx"
    write_template(path)

    wb = load_workbook(path)
    wb["Hosts"]["A1"] = "wrong_column"
    wb.save(path)

    with pytest.raises(ExcelFormatError) as exc_info:
        load_workbook_config(path)
    assert "Hosts" in str(exc_info.value)


def test_load_reads_rows_and_skips_blank_rows(tmp_path: Path):
    path = tmp_path / "data.xlsx"
    write_template(path)

    wb = load_workbook(path)
    wb["_Config"]["B1"] = "http://zabbix.example.com"
    wb["HostGroups"].append(["", "Linux servers"])
    wb["HostGroups"].append([None, None, None])  # 空行は無視される
    wb["Hosts"].append([
        "", "web01", "Web Server 1", "Linux servers", "Base Linux",
        "agent", "10.0.0.1", "", "10050", "TRUE", "enabled", "", "", "",
    ])
    wb.save(path)

    cfg = load_workbook_config(path)
    assert cfg.zabbix_url == "http://zabbix.example.com"
    assert len(cfg.hostgroups) == 1
    assert cfg.hostgroups[0].name == "Linux servers"
    assert len(cfg.hosts) == 1
    assert cfg.hosts[0].host == "web01"
    assert cfg.hosts[0].ip == "10.0.0.1"
    assert cfg.hosts[0].use_ip == "TRUE"


def test_write_config_to_workbook_round_trip(tmp_path: Path):
    path = tmp_path / "export.xlsx"
    cfg = DesiredConfig(zabbix_url="http://z")
    cfg.hostgroups.append(HostGroup(row=2, operation="", name="Linux servers"))
    cfg.hosts.append(Host(
        row=2, operation="", host="web01", visible_name=None, groups="Linux servers",
        templates=None, interface_type="agent", ip="10.0.0.1", dns=None, port="10050",
        use_ip="TRUE", status="enabled", macros_json=None, tags_json=None, description=None,
    ))

    write_config_to_workbook(cfg, path)
    loaded = load_workbook_config(path)

    assert loaded.zabbix_url == "http://z"
    assert len(loaded.hostgroups) == 1
    assert loaded.hostgroups[0].name == "Linux servers"
    assert len(loaded.hosts) == 1
    assert loaded.hosts[0].host == "web01"
    assert loaded.hosts[0].ip == "10.0.0.1"


def test_missing_file_raises(tmp_path: Path):
    with pytest.raises(ExcelFormatError):
        load_workbook_config(tmp_path / "does_not_exist.xlsx")
