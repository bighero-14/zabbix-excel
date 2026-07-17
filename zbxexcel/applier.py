"""DiffPlanの実行（依存順序制御・結果集計）。

SPEC §5: apply中の個別APIエラーは該当Actionを失敗記録し、それに依存しない残りは続行。
依存する後続はスキップ扱いで失敗に計上する。

内部実装メモ（IMPL_NOTES.md参照）:
- 各 Action の実行に必要なAPIペイロードや依存関係は differ.py が Action.meta に
  格納している（SPEC §4-3 の公開タプルには含まれない実装内部の付帯情報）。
- グループ・テンプレート・ホストのID解決は、同一apply内で先行作成されたIDは
  id_cache（メモリ内）から、既存オブジェクトは differ.py がdiff計算時に取得した
  IDを meta["id"] からそのまま使う。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from zbxexcel.api import ZabbixApi, ZabbixApiError, ZabbixConnectionError
from zbxexcel.differ import Action, DiffPlan

ID_FIELD = {
    "hostgroup": "groupid",
    "templategroup": "groupid",
    "host": "hostid",
    "template": "templateid",
    "item": "itemid",
    "trigger": "triggerid",
    "webscenario": "httptestid",
}

METHOD_PREFIX = {
    "host": "host",
    "template": "template",
    "item": "item",
    "trigger": "trigger",
    "webscenario": "httptest",
}


@dataclass
class ApplyResult:
    succeeded: list[Action] = field(default_factory=list)
    failed: list[tuple[Action, str]] = field(default_factory=list)


def apply_plan(plan: DiffPlan, api: ZabbixApi) -> ApplyResult:
    succeeded: list[Action] = []
    failed: list[tuple[Action, str]] = []
    failed_keys: set[tuple[str, str]] = set()
    id_cache: dict[tuple[str, str], str] = {}

    for action in plan.actions:
        dep_key = action.meta.get("dep_key", (action.kind, action.name))
        deps = action.meta.get("depends_on", [])
        blocked = [d for d in deps if d in failed_keys]
        if blocked:
            failed.append((
                action,
                f"依存先の作成/更新に失敗またはスキップされたため、このActionはスキップされました: {blocked}",
            ))
            failed_keys.add(dep_key)
            continue

        try:
            new_id = _execute(action, api, id_cache)
            if new_id is not None:
                id_cache[dep_key] = new_id
            succeeded.append(action)
        except (ZabbixApiError, ZabbixConnectionError) as e:
            failed.append((action, str(e)))
            failed_keys.add(dep_key)

    return ApplyResult(succeeded=succeeded, failed=failed)


def _group_method_prefix(scope: str) -> str:
    return "templategroup" if scope == "templategroup" else "hostgroup"


def _resolve_group_ref(scope: str, name: str, id_cache: dict, api: ZabbixApi) -> str:
    key = (scope, name)
    if key in id_cache:
        return id_cache[key]
    prefix = _group_method_prefix(scope)
    result = api.call(f"{prefix}.get", {"output": "extend", "filter": {"name": [name]}})
    if not result:
        raise ZabbixApiError(f"参照先のグループ '{name}'（{scope}）が見つかりません")
    gid = result[0]["groupid"]
    id_cache[key] = gid
    return gid


def _resolve_ref(kind: str, name: str, id_cache: dict, api: ZabbixApi, method: str, id_field: str) -> str:
    key = (kind, name)
    if key in id_cache:
        return id_cache[key]
    filt_field = {"host": "host", "template": "host"}.get(kind, "name")
    result = api.call(f"{method}.get", {"output": "extend", "filter": {filt_field: [name]}})
    if not result:
        raise ZabbixApiError(f"参照先の {kind} '{name}' が見つかりません")
    rid = result[0][id_field]
    id_cache[key] = rid
    return rid


def _execute(action: Action, api: ZabbixApi, id_cache: dict) -> Any:
    if action.kind == "hostgroup":
        return _execute_group(action, api, id_cache)
    if action.kind == "host":
        return _execute_host(action, api, id_cache)
    if action.kind == "template":
        return _execute_template(action, api, id_cache)
    if action.kind == "item":
        return _execute_item(action, api, id_cache)
    if action.kind == "trigger":
        return _execute_trigger(action, api, id_cache)
    if action.kind == "webscenario":
        return _execute_webscenario(action, api, id_cache)
    raise ZabbixApiError(f"未知のAction種別です: {action.kind}")


def _execute_group(action: Action, api: ZabbixApi, id_cache: dict):
    scope = action.meta.get("scope", "hostgroup")
    prefix = _group_method_prefix(scope)
    if action.op == "create":
        result = api.call(f"{prefix}.create", action.meta["payload"])
        return result["groupids"][0]
    if action.op == "delete":
        api.call(f"{prefix}.delete", [action.meta["id"]])
        return None
    raise ZabbixApiError(f"hostgroupはupdateをサポートしません: {action.name}")


def _resolve_group_list(names: list[str], scope: str, id_cache: dict, api: ZabbixApi) -> list[dict]:
    return [{"groupid": _resolve_group_ref(scope, n, id_cache, api)} for n in names]


def _execute_host(action: Action, api: ZabbixApi, id_cache: dict):
    if action.op == "delete":
        api.call("host.delete", [action.meta["id"]])
        return None

    payload = dict(action.meta["payload"])
    if "groups" in payload:
        payload["groups"] = _resolve_group_list(payload["groups"], "hostgroup", id_cache, api)
    if "templates" in payload:
        payload["templates"] = [
            {"templateid": _resolve_ref("template", n, id_cache, api, "template", "templateid")}
            for n in payload["templates"]
        ]

    if action.op == "create":
        result = api.call("host.create", payload)
        return result["hostids"][0]
    else:
        payload["hostid"] = action.meta["id"]
        api.call("host.update", payload)
        return action.meta["id"]


def _execute_template(action: Action, api: ZabbixApi, id_cache: dict):
    if action.op == "delete":
        api.call("template.delete", [action.meta["id"]])
        return None

    payload = dict(action.meta["payload"])
    if "groups" in payload:
        # テンプレートグループは6.2未満ではhostgroupを流用する（SPEC §4-4）。
        # まずtemplategroupとして解決を試み、失敗したらhostgroupにフォールバックする。
        resolved = []
        for n in payload["groups"]:
            try:
                gid = _resolve_group_ref("templategroup", n, id_cache, api)
            except ZabbixApiError:
                gid = _resolve_group_ref("hostgroup", n, id_cache, api)
            resolved.append({"groupid": gid})
        payload["groups"] = resolved

    if action.op == "create":
        result = api.call("template.create", payload)
        return result["templateids"][0]
    else:
        payload["templateid"] = action.meta["id"]
        api.call("template.update", payload)
        return action.meta["id"]


def _execute_item(action: Action, api: ZabbixApi, id_cache: dict):
    if action.op == "delete":
        api.call("item.delete", [action.meta["id"]])
        return None

    payload = dict(action.meta["payload"])
    template_name = action.meta["template_name"]
    template_id = _resolve_ref("template", template_name, id_cache, api, "template", "templateid")

    if "master_key" in payload:
        master_key = payload.pop("master_key")
        master = api.call("item.get", {
            "output": "extend", "hostids": [template_id], "filter": {"key_": [master_key]},
        })
        if not master:
            raise ZabbixApiError(
                f"master_key '{master_key}' が template '{template_name}' 内に見つかりません"
            )
        payload["master_itemid"] = master[0]["itemid"]

    if action.op == "create":
        # SPEC §4-4: hostid は create 専用パラメータ。update に含めると
        # `unexpected parameter "hostid"` エラーになる（実機確認済み）。
        payload["hostid"] = template_id
        result = api.call("item.create", payload)
        return result["itemids"][0]
    else:
        payload["itemid"] = action.meta["id"]
        api.call("item.update", payload)
        return action.meta["id"]


def _execute_trigger(action: Action, api: ZabbixApi, id_cache: dict):
    if action.op == "delete":
        api.call("trigger.delete", [action.meta["id"]])
        return None

    payload = dict(action.meta["payload"])

    if payload.get("dependencies"):
        resolved_deps = []
        for dep in payload["dependencies"]:
            dep_template = dep.get("template_name")
            dep_trigger = dep.get("trigger_name")
            dep_template_id = _resolve_ref(
                "template", dep_template, id_cache, api, "template", "templateid"
            )
            found = api.call("trigger.get", {
                "output": "extend", "templateids": [dep_template_id],
                "filter": {"description": [dep_trigger]},
            })
            if not found:
                raise ZabbixApiError(
                    f"依存先トリガー '{dep_template}:{dep_trigger}' が見つかりません"
                )
            resolved_deps.append({"triggerid": found[0]["triggerid"]})
        payload["dependencies"] = resolved_deps
    elif "dependencies" in payload:
        payload["dependencies"] = []

    if action.op == "create":
        result = api.call("trigger.create", payload)
        return result["triggerids"][0]
    else:
        payload["triggerid"] = action.meta["id"]
        api.call("trigger.update", payload)
        return action.meta["id"]


def _execute_webscenario(action: Action, api: ZabbixApi, id_cache: dict):
    if action.op == "delete":
        api.call("httptest.delete", [action.meta["id"]])
        return None

    payload = dict(action.meta["payload"])

    if action.op == "create":
        # SPEC §4-4: hostid は create 専用パラメータ（updateに含めるとエラー）。
        owner_kind = action.meta["owner_kind"]
        owner_name = action.meta["owner_name"]
        if owner_kind == "template":
            owner_id = _resolve_ref("template", owner_name, id_cache, api, "template", "templateid")
        else:
            owner_id = _resolve_ref("host", owner_name, id_cache, api, "host", "hostid")
        payload["hostid"] = owner_id
        result = api.call("httptest.create", payload)
        return result["httptestids"][0]
    else:
        payload["httptestid"] = action.meta["id"]
        api.call("httptest.update", payload)
        return action.meta["id"]
