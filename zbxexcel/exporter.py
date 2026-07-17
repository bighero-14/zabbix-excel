"""Zabbix → Excel 書き出し。"""

from __future__ import annotations

import fnmatch
import json
import sys
from pathlib import Path
from typing import Optional

from zbxexcel.api import ZabbixApi
from zbxexcel.excel_io import write_config_to_workbook
from zbxexcel.model import (
    HOST_STATUS_NAMES,
    INTERFACE_TYPE_NAMES,
    ITEM_TYPE_NAMES,
    VALUE_TYPE_NAMES,
    DesiredConfig,
    Host,
    HostGroup,
    Item,
    Template,
    Trigger,
    WebScenario,
    WebStep,
)


def _dumps(value) -> Optional[str]:
    if not value:
        return None
    return json.dumps(value, ensure_ascii=False)


def export_to_excel(api: ZabbixApi, path: Path, host_filter: Optional[str] = None) -> None:
    """Zabbixの現在設定をxlsxに書き出す。"""
    cfg = DesiredConfig(zabbix_url=None)

    row = 2  # 表示用の行番号（実データはExcel保存時に採番し直されるため厳密でなくてよい）

    hostgroups = api.call("hostgroup.get", {"output": "extend"})
    for g in hostgroups:
        cfg.hostgroups.append(HostGroup(row=row, operation="", name=g["name"]))
        row += 1

    hosts = api.call("host.get", {
        "output": "extend",
        "selectParentTemplates": ["host"],
        "selectGroups": "extend",
        "selectInterfaces": "extend",
        "selectMacros": "extend",
        "selectTags": "extend",
    })
    if host_filter:
        hosts = [h for h in hosts if fnmatch.fnmatch(h["host"], host_filter)]

    row = 2
    for h in hosts:
        iface = (h.get("interfaces") or [{}])[0]
        cfg.hosts.append(Host(
            row=row, operation="", host=h["host"], visible_name=h.get("name") or None,
            groups=";".join(sorted(g["name"] for g in h.get("groups", []))) or None,
            templates=";".join(sorted(t["host"] for t in h.get("parentTemplates", []))) or None,
            interface_type=INTERFACE_TYPE_NAMES.get(int(iface["type"])) if iface.get("type") else None,
            ip=iface.get("ip") or None, dns=iface.get("dns") or None,
            port=iface.get("port") or None,
            use_ip=("TRUE" if str(iface.get("useip")) == "1" else "FALSE") if iface.get("useip") is not None else None,
            status=HOST_STATUS_NAMES.get(int(h["status"])),
            macros_json=_dumps(h.get("macros")), tags_json=_dumps(h.get("tags")),
            description=h.get("description") or None,
        ))
        row += 1

    templates = api.call("template.get", {
        "output": "extend", "selectGroups": "extend", "selectMacros": "extend",
        "selectTags": "extend",
    })
    template_id_to_name = {t["templateid"]: t["host"] for t in templates}
    template_names = set(template_id_to_name.values())

    row = 2
    for t in templates:
        cfg.templates.append(Template(
            row=row, operation="", template_name=t["host"], visible_name=t.get("name") or None,
            groups=";".join(sorted(g["name"] for g in t.get("groups", []))) or None,
            macros_json=_dumps(t.get("macros")), tags_json=_dumps(t.get("tags")),
            description=t.get("description") or None,
        ))
        row += 1

    items = api.call("item.get", {"output": "extend", "selectTags": "extend"})

    # SPEC §4-2: dependent アイテムの master_key は master_itemid から key に解決して
    # 書き出す（export→diff で差分なしの往復を成立させるため）。
    itemid_to_key = {i.get("itemid"): i.get("key_") for i in items}

    row = 2
    for i in items:
        # SPEC §4-2: LLDにより自動生成されたアイテム（flags=4）は定義として
        # 管理できないため export 対象外。
        if str(i.get("flags", "0")) == "4":
            continue
        tname = template_id_to_name.get(i.get("hostid"))
        if tname is None:
            continue
        master_itemid = i.get("master_itemid")
        master_key = None
        if master_itemid and str(master_itemid) != "0":
            master_key = itemid_to_key.get(master_itemid)
        cfg.items.append(Item(
            row=row, operation="", template_name=tname, item_name=i.get("name"),
            key=i.get("key_"), type=ITEM_TYPE_NAMES.get(int(i["type"])),
            value_type=VALUE_TYPE_NAMES.get(int(i["value_type"])),
            delay=i.get("delay") or None, units=i.get("units") or None,
            history=i.get("history") or None, trends=i.get("trends") or None,
            master_key=master_key, params=i.get("params") or None,
            timeout=i.get("timeout") or None,
            preprocessing_json=_dumps(i.get("preprocessing")),
            tags_json=_dumps(i.get("tags")), description=i.get("description") or None,
        ))
        row += 1

    # SPEC §4-4: expandExpression 必須（生expressionは縮約形 {36082}=0 で返るため、
    # そのまま書き出すと diff で恒久不一致になる）。selectHosts も必須。
    triggers = api.call("trigger.get", {
        "output": "extend", "selectTags": "extend", "selectDependencies": "extend",
        "selectHosts": ["host"], "expandExpression": True,
    })
    row = 2
    seen_trigger_keys: set[tuple[str, str]] = set()
    skipped_duplicate_triggers: list[str] = []
    for t in triggers:
        # SPEC §4-2: LLDにより自動生成されたトリガー（flags=4）は export 対象外。
        if str(t.get("flags", "0")) == "4":
            continue
        hosts_of_trigger = t.get("hosts") or []
        tname = hosts_of_trigger[0]["host"] if hosts_of_trigger else None
        # SPEC §4-2: 所有者がテンプレートのトリガーのみ export する（ホスト上のトリガー＝
        # 継承分・ホスト直下定義は対象外。§1 非目的と整合）。
        if tname is None or tname not in template_names:
            continue
        # SPEC §4-2: 同一テンプレート内の同名トリガー（expression違い）は本ツールの
        # 一意キー (template_name, trigger_name) で表現できないため、2つ目以降はスキップし警告する。
        trigger_key = (tname, t.get("description"))
        if trigger_key in seen_trigger_keys:
            skipped_duplicate_triggers.append(f"{tname}: {t.get('description')}")
            continue
        seen_trigger_keys.add(trigger_key)
        cfg.triggers.append(Trigger(
            row=row, operation="", template_name=tname, trigger_name=t.get("description"),
            expression=t.get("expression"), priority=str(t.get("priority")),
            recovery_expression=t.get("recovery_expression") or None,
            manual_close=("TRUE" if str(t.get("manual_close")) == "1" else "FALSE"),
            dependencies_json=_dumps([
                {"template_name": tname, "trigger_name": d.get("description")}
                for d in (t.get("dependencies") or [])
            ]),
            tags_json=_dumps(t.get("tags")), description=t.get("comments") or None,
        ))
        row += 1

    httptests = api.call("httptest.get", {
        "output": "extend", "selectSteps": "extend", "selectTags": "extend",
        "selectHosts": ["host"],
    })
    row = 2
    step_row = 2
    for ht in httptests:
        # SPEC §4-2: テンプレートからの継承分（templateid≠0）は export 対象外。
        if str(ht.get("templateid") or "0") != "0":
            continue
        owner_hosts = ht.get("hosts") or []
        owner = owner_hosts[0]["host"] if owner_hosts else None
        if owner is None:
            continue
        # host_filter は Hosts シートの絞り込みのみに適用する（IMPL_NOTES.md参照）。
        cfg.webscenarios.append(WebScenario(
            row=row, operation="", host_or_template=owner, name=ht.get("name"),
            delay=ht.get("delay") or None, agent=ht.get("agent") or None,
            retries=ht.get("retries") or None, tags_json=_dumps(ht.get("tags")),
        ))
        row += 1
        for st in sorted(ht.get("steps", []), key=lambda s: int(s.get("no"))):
            cfg.websteps.append(WebStep(
                row=step_row, host_or_template=owner, scenario_name=ht.get("name"),
                no=str(st.get("no")), step_name=st.get("name"), url=st.get("url"),
                status_codes=st.get("status_codes") or None,
                required_string=st.get("required") or None,
                timeout=st.get("timeout") or None, posts=st.get("posts") or None,
                follow_redirects=("TRUE" if str(st.get("follow_redirects")) == "1" else "FALSE"),
            ))
            step_row += 1

    if skipped_duplicate_triggers:
        print(
            "警告: 同一テンプレート内に同名のトリガーが複数存在するため、"
            "2つ目以降をエクスポート対象外にしました（本ツールではトリガー名を一意にしてください）:",
            file=sys.stderr,
        )
        for entry in skipped_duplicate_triggers:
            print(f"  - {entry}", file=sys.stderr)

    write_config_to_workbook(cfg, path)
