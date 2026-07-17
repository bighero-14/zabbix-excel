"""demo.xlsx にデモ用データを書き込む。

前提: 事前に `python -m zbxexcel init --excel demo/demo.xlsx` でひな型が生成済みであること
（setup_demo.ps1 が呼び出す）。

このスクリプトは zbxexcel パッケージに依存しない。各シートの1行目（ヘッダー）から
列位置をその都度解決して書き込むため、列順が変わっても壊れにくい。使用ライブラリは
openpyxl のみ（標準ライブラリ以外の依存追加はしない）。

書き込むデータは docs/SPEC.md の非目的・列仕様の範囲内。空欄セル＝管理しない仕様
（SPEC §4-2）に従い、使わない列はあえて書き込まない（デフォルトの空欄のまま）。
"""

from __future__ import annotations

import sys
from pathlib import Path

from openpyxl import load_workbook

DEMO_XLSX = Path(__file__).resolve().parent / "demo.xlsx"


def _write_rows(ws, rows: list[dict]) -> None:
    """ヘッダー行(1行目)から列位置を解決し、rows の各dictを1行として追記する。

    dictに無いキーの列は空欄のまま（=そのシートの既定=管理しない扱い）。
    """
    headers = [cell.value for cell in ws[1]]
    header_index = {h: i for i, h in enumerate(headers) if h is not None}
    for row in rows:
        values: list = [None] * len(headers)
        for key, value in row.items():
            if key not in header_index:
                raise KeyError(
                    f"シート '{ws.title}' に列 '{key}' がありません（ヘッダー: {headers}）"
                )
            values[header_index[key]] = value
        ws.append(values)


# --- デモデータ本体 -----------------------------------------------------------------------

HOSTGROUPS = [
    {"name": "Demo/Web servers"},
    {"name": "Demo/DB servers"},
]

# "Demo/Templates" は HostGroups には書かず、Templates.groups の参照から自動作成させる
# （SPEC §4-2: Templates.groups に存在しないグループ名があれば自動作成対象として差分に含む）。
TEMPLATES = [
    {
        "template_name": "Tpl Demo Web",
        "groups": "Demo/Templates",
    },
]

ITEMS = [
    {
        "template_name": "Tpl Demo Web",
        "item_name": "疎通確認",
        "key": "agent.ping",
        "type": "zabbix_agent",
        "value_type": "unsigned",
        "delay": "1m",
    },
    {
        "template_name": "Tpl Demo Web",
        "item_name": "CPU負荷",
        "key": "system.cpu.load",
        "type": "zabbix_agent",
        "value_type": "float",
        "delay": "1m",
    },
    {
        "template_name": "Tpl Demo Web",
        "item_name": "空きメモリ",
        "key": "vm.memory.size[available]",
        "type": "zabbix_agent",
        "value_type": "unsigned",
        "delay": "1m",
    },
]

# トリガー名はテンプレート内で一意にすること（README・SPEC §4-2の制約）。
TRIGGERS = [
    {
        "template_name": "Tpl Demo Web",
        "trigger_name": "疎通ロスト",
        "expression": "last(/Tpl Demo Web/agent.ping)=0",
        "priority": "4",
    },
    {
        "template_name": "Tpl Demo Web",
        "trigger_name": "CPU高負荷",
        "expression": "last(/Tpl Demo Web/system.cpu.load)>5",
        "priority": "3",
    },
]

HOSTS = [
    {
        "host": "web-demo-01",
        "visible_name": "デモWebサーバ01",
        "groups": "Demo/Web servers",
        "templates": "Tpl Demo Web",
        "interface_type": "agent",
        "ip": "127.0.0.1",
        "use_ip": "TRUE",
        "status": "enabled",
    },
    {
        "host": "web-demo-02",
        "visible_name": "デモWebサーバ02",
        "groups": "Demo/Web servers",
        "templates": "Tpl Demo Web",
        "interface_type": "agent",
        "ip": "127.0.0.1",
        "use_ip": "TRUE",
        "status": "enabled",
    },
    {
        "host": "db-demo-01",
        "visible_name": "デモDBサーバ01",
        "groups": "Demo/DB servers",
        # templates は空欄（テンプレート紐付けなし）
        "interface_type": "agent",
        "ip": "127.0.0.1",
        "use_ip": "TRUE",
        "status": "enabled",
    },
]

WEBSCENARIOS = [
    {
        "host_or_template": "web-demo-01",
        "name": "トップページ死活",
        "delay": "1m",
    },
]

WEBSTEPS = [
    {
        "host_or_template": "web-demo-01",
        "scenario_name": "トップページ死活",
        "no": "1",
        "step_name": "トップページ確認",
        "url": "http://example.com/",
        "status_codes": "200",
        "follow_redirects": "TRUE",
    },
]


def main() -> int:
    if not DEMO_XLSX.exists():
        print(
            f"{DEMO_XLSX} が見つかりません。先に "
            f"`python -m zbxexcel init --excel demo\\demo.xlsx` を実行してください。",
            file=sys.stderr,
        )
        return 1

    wb = load_workbook(DEMO_XLSX)
    _write_rows(wb["HostGroups"], HOSTGROUPS)
    _write_rows(wb["Templates"], TEMPLATES)
    _write_rows(wb["Items"], ITEMS)
    _write_rows(wb["Triggers"], TRIGGERS)
    _write_rows(wb["Hosts"], HOSTS)
    _write_rows(wb["WebScenarios"], WEBSCENARIOS)
    _write_rows(wb["WebSteps"], WEBSTEPS)
    wb.save(DEMO_XLSX)
    print(f"デモデータを書き込みました: {DEMO_XLSX}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
