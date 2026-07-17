"""望ましい状態 vs 現在のZabbix の差分計算（DiffPlan生成）。

内部実装メモ（IMPL_NOTES.md にも判断として記録）:
- Action は SPEC §4-3 のとおり (op, kind, name, changes) の4項目が「公開契約」。
  実装上どうしても必要な付帯情報（API呼び出しに使うペイロード・依存関係・
  対象のZabbix ID等）は Action.meta という追加フィールドに格納する。
  meta は applier.py だけが読む実装内部の詳細であり、format_plan() の表示や
  テストの主張対象には含めない。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional

from zbxexcel.api import ZabbixApi
from zbxexcel.model import (
    DesiredConfig,
    HOST_STATUS_NAMES,
    Host,
    HostGroup,
    INTERFACE_TYPE_NAMES,
    ITEM_TYPE_NAMES,
    Item,
    Template,
    Trigger,
    VALUE_TYPE_NAMES,
    WebScenario,
    WebStep,
    host_status_to_id,
    interface_type_to_id,
    item_type_to_id,
    normalize_expression,
    normalize_newlines,
    parse_json_field,
    parse_operation,
    priority_to_int,
    split_multi,
    to_bool,
    to_int,
    value_type_to_id,
)


class DiffError(Exception):
    """差分計算中に解決できない参照等（SPEC §5「参照先不在」）があった場合。"""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("\n".join(errors))


@dataclass
class Action:
    op: str  # "create" | "update" | "delete"
    kind: str  # "hostgroup" | "host" | "template" | "item" | "trigger" | "webscenario"
    name: str
    changes: Optional[dict[str, tuple[Any, Any]]] = None
    meta: dict = field(default_factory=dict, repr=False, compare=False)


@dataclass
class DiffPlan:
    actions: list[Action] = field(default_factory=list)


# 適用順序（SPEC §4-4 固定）: create/update は hostgroup(templategroup)→template→item→
# trigger→host→webscenario の順、delete はその逆順。ホストは templates 列で新規テンプレートを
# 参照しうるため、必ずテンプレートより後に作成する。
KIND_ORDER = {
    "hostgroup": 0,
    "template": 1,
    "item": 2,
    "trigger": 3,
    "host": 4,
    "webscenario": 5,
}


def _op(row) -> str:
    return parse_operation(row.operation)


def _sorted_dictlist(items: Optional[list[dict]], sort_key: str) -> list[dict]:
    if not items:
        return []
    return sorted(items, key=lambda d: d.get(sort_key, ""))


def _names_equal_unordered(a: Optional[list[str]], b: Optional[list[str]]) -> bool:
    return sorted(a or []) == sorted(b or [])


def _text_changed(old, new) -> bool:
    """文字列フィールドの変更判定。改行コードを \\n に正規化し、前後の空白・改行を除いて
    比較する（SPEC §6: Excelセルは読み込み時に前後空白が除去されるため、意味に影響しない
    差だけで偽更新を出さない）。"""
    if isinstance(old, str):
        old = normalize_newlines(old).strip()
    if isinstance(new, str):
        new = normalize_newlines(new).strip()
    return old != new


def _steps_equal(new_steps: list[dict], old_steps: Optional[list[dict]]) -> bool:
    """Webシナリオのステップ比較。新ステップに含まれるキーのみを比較する
    （省略されたキー=管理対象外の項目は比較しない。SPEC §4-2 空欄セル方針）。
    文字列は改行コードを正規化して比較する（SPEC §6）。"""
    if old_steps is None or len(new_steps) != len(old_steps):
        return False
    for new, old in zip(new_steps, old_steps):
        for key, value in new.items():
            if _text_changed(old.get(key), value):
                return False
    return True


def build_plan(cfg: DesiredConfig, api: ZabbixApi) -> DiffPlan:
    major, minor = api.version()
    use_templategroup = (major, minor) >= (6, 2)

    errors: list[str] = []
    actions: list[Action] = []

    existing_hostgroups = {g["name"]: g for g in api.call("hostgroup.get", {"output": "extend"})}
    if use_templategroup:
        existing_templategroups = {
            g["name"]: g for g in api.call("templategroup.get", {"output": "extend"})
        }
    else:
        existing_templategroups = existing_hostgroups

    existing_hosts = {
        h["host"]: h
        for h in api.call("host.get", {
            "output": "extend",
            "selectParentTemplates": ["host"],
            "selectGroups": "extend",
            "selectInterfaces": "extend",
            "selectMacros": "extend",
            "selectTags": "extend",
        })
    }
    existing_templates = {
        t["host"]: t
        for t in api.call("template.get", {
            "output": "extend",
            "selectGroups": "extend",
            "selectMacros": "extend",
            "selectTags": "extend",
        })
    }
    existing_items = list(api.call("item.get", {"output": "extend", "selectTags": "extend"}))
    # SPEC §4-4: trigger.get は expandExpression + selectHosts 必須（生expressionは
    # 縮約形 {36082}=0 で返るため比較不能・hosts無しではテンプレートに紐付け不能）。
    # httptest.get も selectHosts 必須（所有ホスト/テンプレート名の解決に必要）。
    existing_triggers = list(api.call("trigger.get", {
        "output": "extend", "selectTags": "extend", "selectDependencies": "extend",
        "selectHosts": ["host"], "expandExpression": True,
    }))
    existing_httptests = list(api.call("httptest.get", {
        "output": "extend", "selectSteps": "extend", "selectTags": "extend",
        "selectHosts": ["host"],
    }))

    known_template_names = {
        t.template_name for t in cfg.templates if t.template_name and _op(t) != "delete"
    }
    known_host_names = {
        h.host for h in cfg.hosts if h.host and _op(h) != "delete"
    }

    # --- 1. HostGroups（明示行） ---------------------------------------------------------
    for hg in cfg.hostgroups:
        op = _op(hg)
        if op == "skip" or hg.name is None:
            continue
        exists = hg.name in existing_hostgroups
        if op == "delete":
            if exists:
                actions.append(Action(
                    op="delete", kind="hostgroup", name=hg.name,
                    meta={"scope": "hostgroup", "id": existing_hostgroups[hg.name]["groupid"],
                          "dep_key": ("hostgroup", hg.name)},
                ))
        else:
            if not exists:
                actions.append(Action(
                    op="create", kind="hostgroup", name=hg.name,
                    changes={"name": (None, hg.name)},
                    meta={"scope": "hostgroup", "payload": {"name": hg.name},
                          "dep_key": ("hostgroup", hg.name)},
                ))

    # --- 2. Hosts.groups / Templates.groups からの自動作成対象 ----------------------------
    auto_hostgroup_names = set()
    for h in cfg.hosts:
        if _op(h) == "apply":
            auto_hostgroup_names.update(split_multi(h.groups))
    already_planned_hg = {hg.name for hg in cfg.hostgroups if hg.name}
    for name in sorted(auto_hostgroup_names - already_planned_hg):
        if name not in existing_hostgroups:
            actions.append(Action(
                op="create", kind="hostgroup", name=name,
                changes={"name": (None, name)},
                meta={"scope": "hostgroup", "payload": {"name": name},
                      "dep_key": ("hostgroup", name)},
            ))

    auto_templategroup_names = set()
    for t in cfg.templates:
        if _op(t) == "apply":
            auto_templategroup_names.update(split_multi(t.groups))

    if use_templategroup:
        for name in sorted(auto_templategroup_names):
            if name not in existing_templategroups:
                actions.append(Action(
                    op="create", kind="hostgroup", name=name,
                    changes={"name": (None, name)},
                    meta={"scope": "templategroup", "payload": {"name": name},
                          "dep_key": ("templategroup", name)},
                ))
    else:
        # 6.0: テンプレートグループもhostgroupとして扱う（SPEC §4-4）
        for name in sorted(auto_templategroup_names - auto_hostgroup_names - already_planned_hg):
            if name not in existing_hostgroups:
                actions.append(Action(
                    op="create", kind="hostgroup", name=name,
                    changes={"name": (None, name)},
                    meta={"scope": "hostgroup", "payload": {"name": name},
                          "dep_key": ("hostgroup", name)},
                ))

    def group_dep_key(name: str) -> tuple[str, str]:
        return ("hostgroup", name)

    def templategroup_dep_key(name: str) -> tuple[str, str]:
        return ("templategroup", name) if use_templategroup else ("hostgroup", name)

    # --- 3. Hosts --------------------------------------------------------------------
    for h in cfg.hosts:
        op = _op(h)
        if op == "skip" or h.host is None:
            continue
        existing = existing_hosts.get(h.host)
        if op == "delete":
            if existing is not None:
                actions.append(Action(
                    op="delete", kind="host", name=h.host,
                    meta={"id": existing["hostid"], "dep_key": ("host", h.host)},
                ))
            continue

        changes: dict[str, tuple[Any, Any]] = {}
        payload: dict[str, Any] = {"host": h.host}
        depends_on = []

        if h.visible_name is not None:
            old = existing.get("name") if existing else None
            if _text_changed(old, h.visible_name):
                changes["visible_name"] = (old, h.visible_name)
            payload["name"] = h.visible_name

        if h.groups is not None:
            new_groups = split_multi(h.groups)
            old_groups = (
                sorted(g["name"] for g in existing.get("groups", [])) if existing else None
            )
            if not _names_equal_unordered(old_groups, new_groups):
                changes["groups"] = (old_groups, sorted(new_groups))
            payload["groups"] = new_groups
            depends_on.extend(group_dep_key(g) for g in new_groups)

        if h.templates is not None:
            new_templates = split_multi(h.templates)
            old_templates = (
                sorted(t["host"] for t in existing.get("parentTemplates", []))
                if existing else None
            )
            if not _names_equal_unordered(old_templates, new_templates):
                changes["templates"] = (old_templates, sorted(new_templates))
            payload["templates"] = new_templates
            depends_on.extend(("template", t) for t in new_templates)

        if h.interface_type is not None or h.ip is not None or h.dns is not None \
                or h.port is not None or h.use_ip is not None:
            # SPEC §12 判断: interfacesはZabbix API上「全体置換」のため、管理対象外の
            # サブフィールドは既存値（更新時）またはデフォルト値（新規時）で補完し、
            # 完全な interface オブジェクトを組み立てる（IMPL_NOTES.md参照）。
            iface = (existing.get("interfaces") or [{}])[0] if existing else {}

            def _iface_default(key, default):
                return iface.get(key, default) if existing else default

            if h.interface_type is not None:
                old = None
                if existing and iface.get("type") is not None:
                    old = INTERFACE_TYPE_NAMES.get(int(iface.get("type")))
                if old != h.interface_type:
                    changes["interface_type"] = (old, h.interface_type)
                new_type_id = interface_type_to_id(h.interface_type, "interface_type")
            else:
                new_type_id = int(_iface_default("type", 1))

            if h.ip is not None:
                old = iface.get("ip") if existing else None
                if old != h.ip:
                    changes["ip"] = (old, h.ip)
                new_ip = h.ip
            else:
                new_ip = _iface_default("ip", "127.0.0.1")

            if h.dns is not None:
                old = iface.get("dns") if existing else None
                if old != h.dns:
                    changes["dns"] = (old, h.dns)
                new_dns = h.dns
            else:
                new_dns = _iface_default("dns", "")

            if h.port is not None:
                old = iface.get("port") if existing else None
                if old != h.port:
                    changes["port"] = (old, h.port)
                new_port = h.port
            else:
                new_port = _iface_default("port", "10050")

            if h.use_ip is not None:
                new_use_ip = to_bool(h.use_ip, "use_ip")
                old = bool(int(iface.get("useip"))) if (existing and iface.get("useip") is not None) else None
                if old != new_use_ip:
                    changes["use_ip"] = (old, new_use_ip)
            else:
                new_use_ip = bool(int(_iface_default("useip", 1)))

            payload["interfaces"] = [{
                "type": new_type_id, "ip": new_ip, "dns": new_dns, "port": str(new_port),
                "useip": 1 if new_use_ip else 0, "main": 1,
            }]

        if h.status is not None:
            new_status = host_status_to_id(h.status, "status")
            old_status_raw = existing.get("status") if existing else None
            old_status = int(old_status_raw) if old_status_raw is not None else None
            if old_status != new_status:
                old_name = HOST_STATUS_NAMES.get(old_status) if old_status is not None else None
                changes["status"] = (old_name, h.status)
            payload["status"] = new_status

        if h.macros_json is not None:
            new_macros = _sorted_dictlist(parse_json_field(h.macros_json, "macros_json"), "macro")
            old_macros = _sorted_dictlist(existing.get("macros") if existing else None, "macro")
            if new_macros != old_macros:
                changes["macros"] = (old_macros, new_macros)
            payload["macros"] = new_macros

        if h.tags_json is not None:
            new_tags = _sorted_dictlist(parse_json_field(h.tags_json, "tags_json"), "tag")
            old_tags = _sorted_dictlist(existing.get("tags") if existing else None, "tag")
            if new_tags != old_tags:
                changes["tags"] = (old_tags, new_tags)
            payload["tags"] = new_tags

        if h.description is not None:
            old = existing.get("description") if existing else None
            if _text_changed(old, h.description):
                changes["description"] = (old, h.description)
            payload["description"] = h.description

        if existing is None:
            actions.append(Action(
                op="create", kind="host", name=h.host,
                changes={k: (None, v[1]) for k, v in changes.items()} or None,
                meta={"payload": payload, "depends_on": depends_on, "dep_key": ("host", h.host)},
            ))
        elif changes:
            actions.append(Action(
                op="update", kind="host", name=h.host, changes=changes,
                meta={"id": existing["hostid"], "payload": payload,
                      "depends_on": depends_on, "dep_key": ("host", h.host)},
            ))

    # --- 4. Templates ------------------------------------------------------------------
    for t in cfg.templates:
        op = _op(t)
        if op == "skip" or t.template_name is None:
            continue
        existing = existing_templates.get(t.template_name)
        if op == "delete":
            if existing is not None:
                actions.append(Action(
                    op="delete", kind="template", name=t.template_name,
                    meta={"id": existing["templateid"], "dep_key": ("template", t.template_name)},
                ))
            continue

        changes = {}
        payload = {"host": t.template_name}
        depends_on = []

        if t.visible_name is not None:
            old = existing.get("name") if existing else None
            if _text_changed(old, t.visible_name):
                changes["visible_name"] = (old, t.visible_name)
            payload["name"] = t.visible_name

        if t.groups is not None:
            new_groups = split_multi(t.groups)
            old_groups = (
                sorted(g["name"] for g in existing.get("groups", [])) if existing else None
            )
            if not _names_equal_unordered(old_groups, new_groups):
                changes["groups"] = (old_groups, sorted(new_groups))
            payload["groups"] = new_groups
            depends_on.extend(templategroup_dep_key(g) for g in new_groups)

        if t.macros_json is not None:
            new_macros = _sorted_dictlist(parse_json_field(t.macros_json, "macros_json"), "macro")
            old_macros = _sorted_dictlist(existing.get("macros") if existing else None, "macro")
            if new_macros != old_macros:
                changes["macros"] = (old_macros, new_macros)
            payload["macros"] = new_macros

        if t.tags_json is not None:
            new_tags = _sorted_dictlist(parse_json_field(t.tags_json, "tags_json"), "tag")
            old_tags = _sorted_dictlist(existing.get("tags") if existing else None, "tag")
            if new_tags != old_tags:
                changes["tags"] = (old_tags, new_tags)
            payload["tags"] = new_tags

        if t.description is not None:
            old = existing.get("description") if existing else None
            if _text_changed(old, t.description):
                changes["description"] = (old, t.description)
            payload["description"] = t.description

        if existing is None:
            actions.append(Action(
                op="create", kind="template", name=t.template_name,
                changes={k: (None, v[1]) for k, v in changes.items()} or None,
                meta={"payload": payload, "depends_on": depends_on,
                      "dep_key": ("template", t.template_name)},
            ))
        elif changes:
            actions.append(Action(
                op="update", kind="template", name=t.template_name, changes=changes,
                meta={"id": existing["templateid"], "payload": payload,
                      "depends_on": depends_on, "dep_key": ("template", t.template_name)},
            ))

    # 参照解決用: テンプレート名の集合（Excel apply分 + Zabbix既存分）
    resolvable_templates = known_template_names | set(existing_templates.keys())
    resolvable_hosts = known_host_names | set(existing_hosts.keys())

    existing_items_by_key: dict[tuple[str, str], dict] = {}
    template_id_to_name = {t["templateid"]: name for name, t in existing_templates.items()}
    for it in existing_items:
        tname = template_id_to_name.get(it.get("hostid"))
        if tname:
            existing_items_by_key[(tname, it["key_"])] = it

    existing_triggers_by_key: dict[tuple[str, str], dict] = {}
    for tr in existing_triggers:
        hosts_of_trigger = tr.get("hosts") or []
        for h_ in hosts_of_trigger:
            tname = h_.get("host")
            if tname:
                # SPEC §6: 同名トリガーが複数ある場合は最初の1件のみを既存として扱う
                # （export のスキップ規則と同じ側を採用し、往復で偽差分を出さない）。
                existing_triggers_by_key.setdefault((tname, tr["description"]), tr)

    # --- 5. Items --------------------------------------------------------------------
    for i in cfg.items:
        op = _op(i)
        if op == "skip" or i.template_name is None or i.key is None:
            continue

        # SPEC §6: delete 行には参照先の存在チェックを適用しない（親テンプレートごと
        # 削除済みの delete 行が残ったブックの再実行が no-op で完走すること）。
        existing = existing_items_by_key.get((i.template_name, i.key))
        if op == "delete":
            if existing is not None:
                actions.append(Action(
                    op="delete", kind="item", name=f"{i.template_name}:{i.key}",
                    meta={"id": existing["itemid"],
                          "dep_key": ("item", f"{i.template_name}:{i.key}")},
                ))
            continue

        if i.template_name not in resolvable_templates:
            errors.append(
                f"Items 行{i.row}: template_name '{i.template_name}' が Templates シートにも"
                " Zabbix にも見つかりません"
            )
            continue

        changes = {}
        payload = {"key_": i.key}
        depends_on = [("template", i.template_name)]

        if i.item_name is not None:
            old = existing.get("name") if existing else None
            if _text_changed(old, i.item_name):
                changes["item_name"] = (old, i.item_name)
            payload["name"] = i.item_name

        if i.type is not None:
            new_type_id = item_type_to_id(i.type, "type")
            old_type_id = int(existing["type"]) if existing else None
            if old_type_id != new_type_id:
                old_name = ITEM_TYPE_NAMES.get(old_type_id) if old_type_id is not None else None
                changes["type"] = (old_name, i.type)
            payload["type"] = new_type_id

        if i.value_type is not None:
            new_vt_id = value_type_to_id(i.value_type, "value_type")
            old_vt_id = int(existing["value_type"]) if existing else None
            if old_vt_id != new_vt_id:
                old_name = VALUE_TYPE_NAMES.get(old_vt_id) if old_vt_id is not None else None
                changes["value_type"] = (old_name, i.value_type)
            payload["value_type"] = new_vt_id

        for field_name, api_field in (
            ("delay", "delay"), ("units", "units"), ("history", "history"),
            ("trends", "trends"), ("params", "params"), ("timeout", "timeout"),
            ("description", "description"),
        ):
            cell_value = getattr(i, field_name)
            if cell_value is not None:
                old = existing.get(api_field) if existing else None
                if old is not None:
                    old = str(old)
                if _text_changed(old, cell_value):
                    changes[field_name] = (old, cell_value)
                payload[api_field] = cell_value

        if i.master_key is not None:
            master_existing = existing_items_by_key.get((i.template_name, i.master_key))
            old = None
            if existing and existing.get("master_itemid"):
                for (tn, k), obj in existing_items_by_key.items():
                    if obj.get("itemid") == existing.get("master_itemid"):
                        old = k
                        break
            if old != i.master_key:
                changes["master_key"] = (old, i.master_key)
            payload["master_key"] = i.master_key  # applier が master_itemid に変換する

        if i.preprocessing_json is not None:
            new_pp = parse_json_field(i.preprocessing_json, "preprocessing_json") or []
            old_pp = existing.get("preprocessing") if existing else None
            if new_pp != (old_pp or []):
                changes["preprocessing"] = (old_pp, new_pp)
            payload["preprocessing"] = new_pp

        if i.tags_json is not None:
            new_tags = _sorted_dictlist(parse_json_field(i.tags_json, "tags_json"), "tag")
            old_tags = _sorted_dictlist(existing.get("tags") if existing else None, "tag")
            if new_tags != old_tags:
                changes["tags"] = (old_tags, new_tags)
            payload["tags"] = new_tags

        name = f"{i.template_name}:{i.key}"
        if existing is None:
            actions.append(Action(
                op="create", kind="item", name=name,
                changes={k: (None, v[1]) for k, v in changes.items()} or None,
                meta={"payload": payload, "depends_on": depends_on, "template_name": i.template_name,
                      "dep_key": ("item", name)},
            ))
        elif changes:
            actions.append(Action(
                op="update", kind="item", name=name, changes=changes,
                meta={"id": existing["itemid"], "payload": payload, "depends_on": depends_on,
                      "template_name": i.template_name, "dep_key": ("item", name)},
            ))

    # --- 6. Triggers -------------------------------------------------------------------
    for t in cfg.triggers:
        op = _op(t)
        if op == "skip" or t.template_name is None or t.trigger_name is None:
            continue

        # SPEC §6: delete 行には参照先の存在チェックを適用しない
        existing = existing_triggers_by_key.get((t.template_name, t.trigger_name))
        name = f"{t.template_name}:{t.trigger_name}"
        if op == "delete":
            if existing is not None:
                actions.append(Action(
                    op="delete", kind="trigger", name=name,
                    meta={"id": existing["triggerid"], "dep_key": ("trigger", name)},
                ))
            continue

        if t.template_name not in resolvable_templates:
            errors.append(
                f"Triggers 行{t.row}: template_name '{t.template_name}' が Templates シートにも"
                " Zabbix にも見つかりません"
            )
            continue

        changes = {}
        payload = {"description": t.trigger_name}
        depends_on = [("template", t.template_name)]

        if t.expression is not None:
            new_expr = normalize_expression(t.expression)
            old_expr = normalize_expression(existing.get("expression")) if existing else None
            if old_expr != new_expr:
                changes["expression"] = (old_expr, t.expression)
            payload["expression"] = t.expression

        if t.priority is not None:
            new_pri = priority_to_int(t.priority, "priority")
            old_pri = int(existing["priority"]) if existing else None
            if old_pri != new_pri:
                changes["priority"] = (old_pri, new_pri)
            payload["priority"] = new_pri

        if t.recovery_expression is not None:
            new_re = normalize_expression(t.recovery_expression)
            old_re = normalize_expression(existing.get("recovery_expression")) if existing else None
            if old_re != new_re:
                changes["recovery_expression"] = (old_re, t.recovery_expression)
            payload["recovery_expression"] = t.recovery_expression

        if t.manual_close is not None:
            new_mc = to_bool(t.manual_close, "manual_close")
            old_mc_raw = existing.get("manual_close") if existing else None
            old_mc = bool(int(old_mc_raw)) if old_mc_raw is not None else None
            if old_mc != new_mc:
                changes["manual_close"] = (old_mc, new_mc)
            payload["manual_close"] = int(new_mc)

        if t.dependencies_json is not None:
            # SPEC §4-2: 依存先は同一テンプレート内のトリガーのみサポート（v1制約）。
            # そのため旧値の template_name は自トリガーのものと同一とみなしてよい。
            new_deps = parse_json_field(t.dependencies_json, "dependencies_json") or []
            old_deps = [
                {"template_name": t.template_name, "trigger_name": d.get("description")}
                for d in (existing.get("dependencies") if existing else []) or []
            ]
            if new_deps != old_deps:
                changes["dependencies"] = (old_deps, new_deps)
            payload["dependencies"] = new_deps

        if t.tags_json is not None:
            new_tags = _sorted_dictlist(parse_json_field(t.tags_json, "tags_json"), "tag")
            old_tags = _sorted_dictlist(existing.get("tags") if existing else None, "tag")
            if new_tags != old_tags:
                changes["tags"] = (old_tags, new_tags)
            payload["tags"] = new_tags

        if t.description is not None:
            old = existing.get("comments") if existing else None
            if _text_changed(old, t.description):
                changes["description"] = (old, t.description)
            payload["comments"] = t.description

        if existing is None:
            actions.append(Action(
                op="create", kind="trigger", name=name,
                changes={k: (None, v[1]) for k, v in changes.items()} or None,
                meta={"payload": payload, "depends_on": depends_on, "template_name": t.template_name,
                      "dep_key": ("trigger", name)},
            ))
        elif changes:
            actions.append(Action(
                op="update", kind="trigger", name=name, changes=changes,
                meta={"id": existing["triggerid"], "payload": payload, "depends_on": depends_on,
                      "template_name": t.template_name, "dep_key": ("trigger", name)},
            ))

    # --- 7. WebScenarios + WebSteps ------------------------------------------------------
    steps_by_scenario: dict[tuple[str, str], list[WebStep]] = {}
    for s in cfg.websteps:
        if s.host_or_template and s.scenario_name:
            steps_by_scenario.setdefault((s.host_or_template, s.scenario_name), []).append(s)

    existing_httptests_by_key: dict[tuple[str, str], dict] = {}
    for ht in existing_httptests:
        # 所有者は selectHosts で取得した hosts[0].host から解決する（フェーズ⑤指摘4:
        # 旧実装は演算子優先順位の誤りで hosts キーが無いと常に None になっていた）。
        owner = None
        hosts_of_httptest = ht.get("hosts") or []
        if hosts_of_httptest:
            owner = hosts_of_httptest[0].get("host")
        if owner:
            existing_httptests_by_key[(owner, ht["name"])] = ht

    for w in cfg.webscenarios:
        op = _op(w)
        if op == "skip" or w.host_or_template is None or w.name is None:
            continue

        # SPEC §6: delete 行には参照先の存在チェックを適用しない（親ホストごと
        # 削除済みの delete 行が残ったブックの再実行が no-op で完走すること）。
        existing = existing_httptests_by_key.get((w.host_or_template, w.name))
        name = f"{w.host_or_template}:{w.name}"
        if op == "delete":
            if existing is not None:
                actions.append(Action(
                    op="delete", kind="webscenario", name=name,
                    meta={"id": existing["httptestid"], "dep_key": ("webscenario", name)},
                ))
            continue

        if w.host_or_template not in (resolvable_templates | resolvable_hosts):
            errors.append(
                f"WebScenarios 行{w.row}: host_or_template '{w.host_or_template}' が"
                " Hosts/Templates シートにも Zabbix にも見つかりません"
            )
            continue

        owner_kind = "template" if w.host_or_template in resolvable_templates else "host"

        changes = {}
        payload = {"name": w.name}
        depends_on = [(owner_kind, w.host_or_template)]

        for field_name, api_field in (("delay", "delay"), ("agent", "agent"), ("retries", "retries")):
            cell_value = getattr(w, field_name)
            if cell_value is not None:
                old = existing.get(api_field) if existing else None
                if old is not None:
                    old = str(old)
                if _text_changed(old, cell_value):
                    changes[field_name] = (old, cell_value)
                payload[api_field] = cell_value

        if w.tags_json is not None:
            new_tags = _sorted_dictlist(parse_json_field(w.tags_json, "tags_json"), "tag")
            old_tags = _sorted_dictlist(existing.get("tags") if existing else None, "tag")
            if new_tags != old_tags:
                changes["tags"] = (old_tags, new_tags)
            payload["tags"] = new_tags

        # SPEC §4-4: 空欄セル（管理対象外）はAPIペイロードからキーごと省略する
        # （nullを送ると実機で "a character string is expected" エラー）。
        # follow_redirects / no は数値（0/1, int）で送る。
        steps = sorted(
            steps_by_scenario.get((w.host_or_template, w.name), []),
            key=lambda s: to_int(s.no, "no") or 0,
        )
        new_steps = []
        for s in steps:
            step_payload: dict[str, Any] = {
                "no": to_int(s.no, "no"),
                "name": s.step_name,
                "url": s.url,
            }
            if s.status_codes is not None:
                step_payload["status_codes"] = s.status_codes
            if s.required_string is not None:
                step_payload["required"] = s.required_string
            if s.timeout is not None:
                step_payload["timeout"] = s.timeout
            if s.posts is not None:
                step_payload["posts"] = s.posts
            follow = to_bool(s.follow_redirects, "follow_redirects")
            if follow is not None:
                step_payload["follow_redirects"] = 1 if follow else 0
            new_steps.append(step_payload)

        old_steps = None
        if existing is not None:
            old_steps = [
                {
                    "no": int(st.get("no")),
                    "name": st.get("name"),
                    "url": st.get("url"),
                    "status_codes": st.get("status_codes"),
                    "required": st.get("required"),
                    "timeout": st.get("timeout"),
                    "posts": st.get("posts"),
                    "follow_redirects": int(st.get("follow_redirects", 0)),
                }
                for st in sorted(existing.get("steps", []), key=lambda st: int(st.get("no")))
            ]
        if not _steps_equal(new_steps, old_steps):
            changes["steps"] = (old_steps, new_steps)
        payload["steps"] = new_steps

        if existing is None:
            actions.append(Action(
                op="create", kind="webscenario", name=name,
                changes={k: (None, v[1]) for k, v in changes.items()} or None,
                meta={"payload": payload, "depends_on": depends_on, "owner_kind": owner_kind,
                      "owner_name": w.host_or_template, "dep_key": ("webscenario", name)},
            ))
        elif changes:
            actions.append(Action(
                op="update", kind="webscenario", name=name, changes=changes,
                meta={"id": existing["httptestid"], "payload": payload, "depends_on": depends_on,
                      "owner_kind": owner_kind, "owner_name": w.host_or_template,
                      "dep_key": ("webscenario", name)},
            ))

    if errors:
        raise DiffError(errors)

    # --- 依存順序でソート -------------------------------------------------------------
    creates_updates = [a for a in actions if a.op in ("create", "update")]
    deletes = [a for a in actions if a.op == "delete"]
    creates_updates.sort(key=lambda a: KIND_ORDER.get(a.kind, 99))
    deletes.sort(key=lambda a: -KIND_ORDER.get(a.kind, 99))

    return DiffPlan(actions=creates_updates + deletes)


def format_plan(plan: DiffPlan, as_json: bool) -> str:
    if not plan.actions:
        if as_json:
            return json.dumps({"actions": []}, ensure_ascii=False)
        return "変更なし"

    if as_json:
        payload = {
            "actions": [
                {
                    "op": a.op, "kind": a.kind, "name": a.name,
                    "changes": _changes_to_json(a.changes),
                }
                for a in plan.actions
            ]
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    lines = []
    for a in plan.actions:
        lines.append(f"[{a.op}] {a.kind}: {a.name}")
        if a.changes:
            for field_name, (old, new) in a.changes.items():
                if a.op == "create":
                    lines.append(f"    {field_name}: {new!r}")
                else:
                    lines.append(f"    {field_name}: {old!r} -> {new!r}")
    return "\n".join(lines)


def _changes_to_json(changes):
    if not changes:
        return None
    return {k: {"old": v[0], "new": v[1]} for k, v in changes.items()}
