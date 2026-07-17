"""dataclass定義（Host/HostGroup/Template/Item/Trigger/WebScenario/WebStep）と正規化。

Excelから読み込んだ生の値は基本的に文字列（またはNone=空欄）のまま dataclass に格納する。
型変換・enum変換・JSONパース等の正規化は本モジュールの関数群（to_bool/to_int/...）が担い、
validator.py が「正規化できない値」を収集してエラーにする。differ.py 以降は
validator.validate() がエラー0件であることを前提に、これらの正規化関数を
（例外を握りつぶさず）そのまま使ってよい。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Optional


class ModelValueError(ValueError):
    """セル値を正規化できない場合に送出する。validator.py が捕捉して収集する。"""


# --- Zabbix enum <-> Excel文字列 変換表 -------------------------------------------------

# Items.type（SPEC §4-2 enum）→ Zabbix item.type 数値ID
ITEM_TYPE_MAP: dict[str, int] = {
    "zabbix_agent": 0,
    "trap": 2,
    "simple": 3,
    "internal": 5,
    "zabbix_agent_active": 7,
    "external": 10,
    "odbc": 11,
    "ipmi": 12,
    "ssh": 13,
    "telnet": 14,
    "calculated": 15,
    "jmx": 16,
    "snmp_trap": 17,
    "dependent": 18,
    "http_agent": 19,
    "snmp_agent": 20,
    "script": 21,
    "browser": 22,
}
ITEM_TYPE_NAMES: dict[int, str] = {v: k for k, v in ITEM_TYPE_MAP.items()}

# Items.value_type（SPEC §4-2 enum）→ Zabbix item.value_type 数値ID
# binary(5) は Zabbix 7.0 以降のみ（6.x に投入すれば Zabbix 側がエラーを返す）
VALUE_TYPE_MAP: dict[str, int] = {
    "float": 0,
    "character": 1,
    "log": 2,
    "unsigned": 3,
    "text": 4,
    "binary": 5,
}
VALUE_TYPE_NAMES: dict[int, str] = {v: k for k, v in VALUE_TYPE_MAP.items()}

# Hosts.interface_type
INTERFACE_TYPE_MAP: dict[str, int] = {"agent": 1, "snmp": 2}
INTERFACE_TYPE_NAMES: dict[int, str] = {v: k for k, v in INTERFACE_TYPE_MAP.items()}

# Hosts.status
HOST_STATUS_MAP: dict[str, int] = {"enabled": 0, "disabled": 1}
HOST_STATUS_NAMES: dict[int, str] = {v: k for k, v in HOST_STATUS_MAP.items()}

VALID_OPERATIONS = {"apply", "delete", "skip"}
VALID_PRIORITIES = {0, 1, 2, 3, 4, 5}


# --- 正規化ヘルパー -----------------------------------------------------------------------

def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def clean_str(value: Any) -> Optional[str]:
    """空欄をNoneに、それ以外は前後空白を除いた文字列にする。"""
    if _blank(value):
        return None
    return str(value).strip()


def parse_operation(value: Any, field_name: str = "operation") -> str:
    """空欄→apply、delete/skipはそのまま。それ以外はModelValueError。"""
    if _blank(value):
        return "apply"
    v = str(value).strip().lower()
    if v in ("delete", "skip"):
        return v
    raise ModelValueError(
        f"{field_name} は 空欄(apply)/delete/skip のいずれかで指定してください（値: {value!r}）"
    )


def to_bool(value: Any, field_name: str) -> Optional[bool]:
    """TRUE/FALSE文字列またはbool型をboolに。空欄はNone。"""
    if _blank(value):
        return None
    if isinstance(value, bool):
        return value
    v = str(value).strip().upper()
    if v == "TRUE":
        return True
    if v == "FALSE":
        return False
    raise ModelValueError(f"{field_name} は TRUE/FALSE で指定してください（値: {value!r}）")


def to_int(value: Any, field_name: str) -> Optional[int]:
    if _blank(value):
        return None
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        raise ModelValueError(f"{field_name} は整数で指定してください（値: {value!r}）")


def split_multi(value: Any) -> list[str]:
    """`;` 区切りの複数値をリストに分解する。空欄は空リスト。"""
    if _blank(value):
        return []
    return [v.strip() for v in str(value).split(";") if v.strip()]


def parse_json_field(value: Any, field_name: str) -> Any:
    """`*_json` 列をパースする。空欄はNone。"""
    if _blank(value):
        return None
    try:
        return json.loads(value)
    except (TypeError, ValueError) as e:
        raise ModelValueError(f"{field_name} のJSONが不正です（{e}）")


def normalize_newlines(value: Optional[str]) -> Optional[str]:
    """改行コードを \\n に正規化する（SPEC §6: Zabbix APIの \\r\\n とxlsxの \\n を同一視）。"""
    if value is None:
        return None
    return value.replace("\r\n", "\n").replace("\r", "\n")


def normalize_expression(expr: Optional[str]) -> Optional[str]:
    """トリガー式の比較用正規化: 連続空白を1つに。"""
    if expr is None:
        return None
    return re.sub(r"\s+", " ", expr.strip())


def item_type_to_id(value: Any, field_name: str = "type") -> Optional[int]:
    if _blank(value):
        return None
    v = str(value).strip()
    if v not in ITEM_TYPE_MAP:
        raise ModelValueError(
            f"{field_name} は {sorted(ITEM_TYPE_MAP)} のいずれかで指定してください（値: {value!r}）"
        )
    return ITEM_TYPE_MAP[v]


def value_type_to_id(value: Any, field_name: str = "value_type") -> Optional[int]:
    if _blank(value):
        return None
    v = str(value).strip()
    if v not in VALUE_TYPE_MAP:
        raise ModelValueError(
            f"{field_name} は {sorted(VALUE_TYPE_MAP)} のいずれかで指定してください（値: {value!r}）"
        )
    return VALUE_TYPE_MAP[v]


def interface_type_to_id(value: Any, field_name: str = "interface_type") -> Optional[int]:
    if _blank(value):
        return None
    v = str(value).strip()
    if v not in INTERFACE_TYPE_MAP:
        raise ModelValueError(
            f"{field_name} は {sorted(INTERFACE_TYPE_MAP)} のいずれかで指定してください（値: {value!r}）"
        )
    return INTERFACE_TYPE_MAP[v]


def host_status_to_id(value: Any, field_name: str = "status") -> Optional[int]:
    if _blank(value):
        return None
    v = str(value).strip()
    if v not in HOST_STATUS_MAP:
        raise ModelValueError(
            f"{field_name} は {sorted(HOST_STATUS_MAP)} のいずれかで指定してください（値: {value!r}）"
        )
    return HOST_STATUS_MAP[v]


def priority_to_int(value: Any, field_name: str = "priority") -> Optional[int]:
    n = to_int(value, field_name)
    if n is None:
        return None
    if n not in VALID_PRIORITIES:
        raise ModelValueError(f"{field_name} は 0-5 の範囲で指定してください（値: {value!r}）")
    return n


# --- dataclass 定義 -----------------------------------------------------------------------
# row: Excel上の行番号（1始まり。ヘッダーが1行目なのでデータは2以上）。エラー表示に使う。


@dataclass
class HostGroup:
    row: int
    operation: Optional[str]
    name: Optional[str]


@dataclass
class Host:
    row: int
    operation: Optional[str]
    host: Optional[str]
    visible_name: Optional[str]
    groups: Optional[str]
    templates: Optional[str]
    interface_type: Optional[str]
    ip: Optional[str]
    dns: Optional[str]
    port: Optional[str]
    use_ip: Optional[str]
    status: Optional[str]
    macros_json: Optional[str]
    tags_json: Optional[str]
    description: Optional[str]


@dataclass
class Template:
    row: int
    operation: Optional[str]
    template_name: Optional[str]
    visible_name: Optional[str]
    groups: Optional[str]
    macros_json: Optional[str]
    tags_json: Optional[str]
    description: Optional[str]


@dataclass
class Item:
    row: int
    operation: Optional[str]
    template_name: Optional[str]
    item_name: Optional[str]
    key: Optional[str]
    type: Optional[str]
    value_type: Optional[str]
    delay: Optional[str]
    units: Optional[str]
    history: Optional[str]
    trends: Optional[str]
    master_key: Optional[str]
    params: Optional[str]
    timeout: Optional[str]
    preprocessing_json: Optional[str]
    tags_json: Optional[str]
    description: Optional[str]


@dataclass
class Trigger:
    row: int
    operation: Optional[str]
    template_name: Optional[str]
    trigger_name: Optional[str]
    expression: Optional[str]
    priority: Optional[str]
    recovery_expression: Optional[str]
    manual_close: Optional[str]
    dependencies_json: Optional[str]
    tags_json: Optional[str]
    description: Optional[str]


@dataclass
class WebScenario:
    row: int
    operation: Optional[str]
    host_or_template: Optional[str]
    name: Optional[str]
    delay: Optional[str]
    agent: Optional[str]
    retries: Optional[str]
    tags_json: Optional[str]


@dataclass
class WebStep:
    row: int
    host_or_template: Optional[str]
    scenario_name: Optional[str]
    no: Optional[str]
    step_name: Optional[str]
    url: Optional[str]
    status_codes: Optional[str]
    required_string: Optional[str]
    timeout: Optional[str]
    posts: Optional[str]
    follow_redirects: Optional[str]


@dataclass
class DesiredConfig:
    zabbix_url: Optional[str] = None
    hostgroups: list[HostGroup] = field(default_factory=list)
    hosts: list[Host] = field(default_factory=list)
    templates: list[Template] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    triggers: list[Trigger] = field(default_factory=list)
    webscenarios: list[WebScenario] = field(default_factory=list)
    websteps: list[WebStep] = field(default_factory=list)
