"""xlsxの読み込み・ひな型生成・export書き出し（openpyxl）。"""

from __future__ import annotations

from pathlib import Path
from typing import Optional
from zipfile import BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.worksheet import Worksheet

from zbxexcel.model import (
    DesiredConfig,
    Host,
    HostGroup,
    Item,
    Template,
    Trigger,
    WebScenario,
    WebStep,
    clean_str,
    normalize_newlines,
)

CONFIG_SHEET = "_Config"

SHEET_HEADERS: dict[str, list[str]] = {
    "HostGroups": ["operation", "name"],
    "Hosts": [
        "operation", "host", "visible_name", "groups", "templates",
        "interface_type", "ip", "dns", "port", "use_ip", "status",
        "macros_json", "tags_json", "description",
    ],
    "Templates": [
        "operation", "template_name", "visible_name", "groups",
        "macros_json", "tags_json", "description",
    ],
    "Items": [
        "operation", "template_name", "item_name", "key", "type", "value_type",
        "delay", "units", "history", "trends", "master_key", "params",
        "timeout", "preprocessing_json", "tags_json", "description",
    ],
    "Triggers": [
        "operation", "template_name", "trigger_name", "expression", "priority",
        "recovery_expression", "manual_close", "dependencies_json", "tags_json",
        "description",
    ],
    "WebScenarios": [
        "operation", "host_or_template", "name", "delay", "agent", "retries", "tags_json",
    ],
    "WebSteps": [
        "host_or_template", "scenario_name", "no", "step_name", "url",
        "status_codes", "required_string", "timeout", "posts", "follow_redirects",
    ],
}

REQUIRED_SHEETS = [CONFIG_SHEET, *SHEET_HEADERS.keys()]


class ExcelFormatError(Exception):
    """シート欠落・ヘッダー不一致。"""


def write_template(path: Path) -> None:
    """ひな型xlsxを生成する（init用）。"""
    wb = Workbook()
    default_sheet = wb.active
    wb.remove(default_sheet)

    config_ws = wb.create_sheet(CONFIG_SHEET)
    config_ws["A1"] = "zabbix_url"
    config_ws["B1"] = ""
    config_ws["A2"] = "# 環境変数 ZABBIX_URL があればそちらが優先されます。トークンはここに書かないこと。"

    for sheet_name, headers in SHEET_HEADERS.items():
        ws = wb.create_sheet(sheet_name)
        ws.append(headers)

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def _row_is_blank(values: list) -> bool:
    return all(clean_str(v) is None for v in values)


def _read_sheet_rows(ws: Worksheet, headers: list[str]) -> list[dict]:
    """row1=ヘッダーを検証済みの前提で、row2以降を dict のリストとして返す（空行は除外）。"""
    rows = []
    for row_idx in range(2, ws.max_row + 1):
        values = [ws.cell(row=row_idx, column=col + 1).value for col in range(len(headers))]
        if _row_is_blank(values):
            continue
        rows.append({"row": row_idx, **dict(zip(headers, values))})
    return rows


def _validate_headers(ws: Worksheet, sheet_name: str, expected: list[str]) -> None:
    actual = [ws.cell(row=1, column=col + 1).value for col in range(len(expected))]
    actual_clean = [clean_str(v) for v in actual]
    if actual_clean != expected:
        raise ExcelFormatError(
            f"シート '{sheet_name}' のヘッダーが仕様と一致しません。"
            f" 期待値: {expected} / 実際: {actual_clean}"
        )


def load_workbook_config(path: Path) -> DesiredConfig:
    """xlsxを読み込み DesiredConfig を返す。シート欠落・ヘッダー不一致は ExcelFormatError。"""
    if not Path(path).exists():
        raise ExcelFormatError(f"ファイルが見つかりません: {path}")

    wb = load_workbook(path, data_only=True)

    missing = [s for s in REQUIRED_SHEETS if s not in wb.sheetnames]
    if missing:
        raise ExcelFormatError(
            f"必須シートがありません: {missing}（必要なシート: {REQUIRED_SHEETS}）"
        )

    for sheet_name, headers in SHEET_HEADERS.items():
        _validate_headers(wb[sheet_name], sheet_name, headers)

    cfg = DesiredConfig()
    cfg.zabbix_url = clean_str(wb[CONFIG_SHEET]["B1"].value)

    for r in _read_sheet_rows(wb["HostGroups"], SHEET_HEADERS["HostGroups"]):
        cfg.hostgroups.append(HostGroup(
            row=r["row"], operation=r["operation"], name=clean_str(r["name"]),
        ))

    for r in _read_sheet_rows(wb["Hosts"], SHEET_HEADERS["Hosts"]):
        cfg.hosts.append(Host(
            row=r["row"], operation=r["operation"], host=clean_str(r["host"]),
            visible_name=clean_str(r["visible_name"]), groups=clean_str(r["groups"]),
            templates=clean_str(r["templates"]), interface_type=clean_str(r["interface_type"]),
            ip=clean_str(r["ip"]), dns=clean_str(r["dns"]), port=clean_str(r["port"]),
            use_ip=clean_str(r["use_ip"]), status=clean_str(r["status"]),
            macros_json=clean_str(r["macros_json"]), tags_json=clean_str(r["tags_json"]),
            description=clean_str(r["description"]),
        ))

    for r in _read_sheet_rows(wb["Templates"], SHEET_HEADERS["Templates"]):
        cfg.templates.append(Template(
            row=r["row"], operation=r["operation"],
            template_name=clean_str(r["template_name"]),
            visible_name=clean_str(r["visible_name"]), groups=clean_str(r["groups"]),
            macros_json=clean_str(r["macros_json"]), tags_json=clean_str(r["tags_json"]),
            description=clean_str(r["description"]),
        ))

    for r in _read_sheet_rows(wb["Items"], SHEET_HEADERS["Items"]):
        cfg.items.append(Item(
            row=r["row"], operation=r["operation"],
            template_name=clean_str(r["template_name"]), item_name=clean_str(r["item_name"]),
            key=clean_str(r["key"]), type=clean_str(r["type"]),
            value_type=clean_str(r["value_type"]), delay=clean_str(r["delay"]),
            units=clean_str(r["units"]), history=clean_str(r["history"]),
            trends=clean_str(r["trends"]), master_key=clean_str(r["master_key"]),
            params=clean_str(r["params"]), timeout=clean_str(r["timeout"]),
            preprocessing_json=clean_str(r["preprocessing_json"]),
            tags_json=clean_str(r["tags_json"]), description=clean_str(r["description"]),
        ))

    for r in _read_sheet_rows(wb["Triggers"], SHEET_HEADERS["Triggers"]):
        cfg.triggers.append(Trigger(
            row=r["row"], operation=r["operation"],
            template_name=clean_str(r["template_name"]),
            trigger_name=clean_str(r["trigger_name"]), expression=clean_str(r["expression"]),
            priority=clean_str(r["priority"]),
            recovery_expression=clean_str(r["recovery_expression"]),
            manual_close=clean_str(r["manual_close"]),
            dependencies_json=clean_str(r["dependencies_json"]),
            tags_json=clean_str(r["tags_json"]), description=clean_str(r["description"]),
        ))

    for r in _read_sheet_rows(wb["WebScenarios"], SHEET_HEADERS["WebScenarios"]):
        cfg.webscenarios.append(WebScenario(
            row=r["row"], operation=r["operation"],
            host_or_template=clean_str(r["host_or_template"]), name=clean_str(r["name"]),
            delay=clean_str(r["delay"]), agent=clean_str(r["agent"]),
            retries=clean_str(r["retries"]), tags_json=clean_str(r["tags_json"]),
        ))

    for r in _read_sheet_rows(wb["WebSteps"], SHEET_HEADERS["WebSteps"]):
        cfg.websteps.append(WebStep(
            row=r["row"], host_or_template=clean_str(r["host_or_template"]),
            scenario_name=clean_str(r["scenario_name"]), no=clean_str(r["no"]),
            step_name=clean_str(r["step_name"]), url=clean_str(r["url"]),
            status_codes=clean_str(r["status_codes"]),
            required_string=clean_str(r["required_string"]), timeout=clean_str(r["timeout"]),
            posts=clean_str(r["posts"]),
            follow_redirects=clean_str(r["follow_redirects"]),
        ))

    return cfg


def read_config_url(path: Path) -> Optional[str]:
    """xlsxの `_Config` シート B1（zabbix_url）だけを読み取る。

    exportコマンドのURLフォールバック用（SPEC §4-1）。ファイルが存在しない・
    xlsxとして開けない・_Configシートが無い場合は None を返す（このヘルパーは
    フォールバック解決専用であり、形式検証は load_workbook_config が担うため）。
    """
    p = Path(path)
    if not p.exists():
        return None
    try:
        wb = load_workbook(p, data_only=True)
    except (InvalidFileException, BadZipFile, KeyError, OSError):
        return None
    if CONFIG_SHEET not in wb.sheetnames:
        return None
    return clean_str(wb[CONFIG_SHEET]["B1"].value)


def write_config_to_workbook(cfg: DesiredConfig, path: Path) -> None:
    """DesiredConfig をxlsxに書き出す（exporter.pyから使用）。"""
    wb = Workbook()
    default_sheet = wb.active
    wb.remove(default_sheet)

    config_ws = wb.create_sheet(CONFIG_SHEET)
    config_ws["A1"] = "zabbix_url"
    config_ws["B1"] = cfg.zabbix_url or ""

    def _write_sheet(name: str, headers: list[str], rows: list[list]):
        ws = wb.create_sheet(name)
        ws.append(headers)
        for row in rows:
            # SPEC §6: \r はxlsxセルに安全に格納できないため、書き出しは \n に正規化する
            ws.append([normalize_newlines(v) if isinstance(v, str) else v for v in row])

    _write_sheet("HostGroups", SHEET_HEADERS["HostGroups"],
                 [[hg.operation or "", hg.name or ""] for hg in cfg.hostgroups])

    _write_sheet("Hosts", SHEET_HEADERS["Hosts"], [
        [h.operation or "", h.host or "", h.visible_name or "", h.groups or "",
         h.templates or "", h.interface_type or "", h.ip or "", h.dns or "",
         h.port or "", h.use_ip or "", h.status or "", h.macros_json or "",
         h.tags_json or "", h.description or ""]
        for h in cfg.hosts
    ])

    _write_sheet("Templates", SHEET_HEADERS["Templates"], [
        [t.operation or "", t.template_name or "", t.visible_name or "", t.groups or "",
         t.macros_json or "", t.tags_json or "", t.description or ""]
        for t in cfg.templates
    ])

    _write_sheet("Items", SHEET_HEADERS["Items"], [
        [i.operation or "", i.template_name or "", i.item_name or "", i.key or "",
         i.type or "", i.value_type or "", i.delay or "", i.units or "",
         i.history or "", i.trends or "", i.master_key or "", i.params or "",
         i.timeout or "", i.preprocessing_json or "", i.tags_json or "",
         i.description or ""]
        for i in cfg.items
    ])

    _write_sheet("Triggers", SHEET_HEADERS["Triggers"], [
        [t.operation or "", t.template_name or "", t.trigger_name or "", t.expression or "",
         t.priority or "", t.recovery_expression or "", t.manual_close or "",
         t.dependencies_json or "", t.tags_json or "", t.description or ""]
        for t in cfg.triggers
    ])

    _write_sheet("WebScenarios", SHEET_HEADERS["WebScenarios"], [
        [w.operation or "", w.host_or_template or "", w.name or "", w.delay or "",
         w.agent or "", w.retries or "", w.tags_json or ""]
        for w in cfg.webscenarios
    ])

    _write_sheet("WebSteps", SHEET_HEADERS["WebSteps"], [
        [s.host_or_template or "", s.scenario_name or "", s.no or "", s.step_name or "",
         s.url or "", s.status_codes or "", s.required_string or "", s.timeout or "",
         s.posts or "", s.follow_redirects or ""]
        for s in cfg.websteps
    ])

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
