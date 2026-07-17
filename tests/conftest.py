"""FakeZabbixApi（api.pyのtransport差し替え）とフィクスチャ。

IMPL_NOTES.md 記載の判断（FakeZabbixApiの実装方式）:
汎用インメモリストア＋JSON-RPCディスパッチャとして実装する。get系メソッドは
`filter` パラメータのみを解釈して絞り込む（selectXXX/templateids等の
サーバーサイド絞り込みパラメータは模擬しない）。実際のZabbix APIではこれらの
パラメータも機能するため、differ.py側は「filterで絞り込めなかった分は
Python側で絞り込む」実装にしてあり、フェイク・実環境どちらでも動作する。
"""

from __future__ import annotations

import itertools
from typing import Any, Callable, Optional

import pytest

from zbxexcel.api import ZabbixApi

ID_FIELD = {
    "hostgroup": "groupid",
    "templategroup": "groupid",
    "host": "hostid",
    "template": "templateid",
    "item": "itemid",
    "trigger": "triggerid",
    "httptest": "httptestid",
}


class _FakeResponse:
    def __init__(self, body: dict, status_code: int = 200):
        self._body = body
        self.status_code = status_code

    def json(self) -> dict:
        return self._body


class FakeZabbixApi:
    """api.ZabbixApi の transport 差し替え用フェイク実装。

    使い方:
        fake = FakeZabbixApi(version="7.0.0")
        api = ZabbixApi("http://localhost", "token", transport=fake.transport)
    """

    def __init__(self, version: str = "7.0.0", fail_methods: Optional[dict] = None):
        self.version_str = version
        self.store: dict[str, dict[str, dict]] = {
            "hostgroup": {}, "templategroup": {}, "host": {}, "template": {},
            "item": {}, "trigger": {}, "httptest": {},
        }
        self._id_seq = {k: itertools.count(1) for k in self.store}
        self.calls: list[tuple[str, Any]] = []
        # fail_methods: {"host.create": "Not authorized"} のように、指定メソッドを
        # 呼んだ際に ZabbixApiError 相当のerror応答を返す（部分失敗テスト用）。
        self.fail_methods = fail_methods or {}
        # 接続断シミュレーション用カウンタ（Noneなら常に成功）
        self.connection_failures_remaining = 0

    # --- シードデータ投入用ヘルパー ------------------------------------------------------

    def seed(self, kind: str, obj: dict) -> dict:
        idfield = ID_FIELD[kind]
        if idfield not in obj:
            obj = {**obj, idfield: str(next(self._id_seq[kind]))}
        self.store[kind][obj[idfield]] = obj
        return obj

    # --- transport本体 -----------------------------------------------------------------

    def transport(self, url: str, payload: dict, headers: dict, timeout: float):
        if self.connection_failures_remaining > 0:
            self.connection_failures_remaining -= 1
            import requests
            raise requests.exceptions.ConnectionError("fake connection failure")

        method = payload["method"]
        params = payload.get("params")
        self.calls.append((method, params))

        if method == "apiinfo.version":
            return _FakeResponse({"jsonrpc": "2.0", "result": self.version_str, "id": payload["id"]})

        if method in self.fail_methods:
            return _FakeResponse({
                "jsonrpc": "2.0",
                "error": {"code": -32500, "message": self.fail_methods[method], "data": ""},
                "id": payload["id"],
            })

        kind, action = method.split(".", 1)
        try:
            result = self._dispatch(kind, action, params)
        except _FakeApiError as e:
            return _FakeResponse({
                "jsonrpc": "2.0",
                "error": {"code": -32602, "message": str(e), "data": ""},
                "id": payload["id"],
            })
        return _FakeResponse({"jsonrpc": "2.0", "result": result, "id": payload["id"]})

    @staticmethod
    def _matches_id(obj: dict, idfield: str, ids: list) -> bool:
        if obj.get(idfield) in ids:
            return True
        if obj.get("hostid") in ids:
            return True
        hosts_field = obj.get("hosts")
        if isinstance(hosts_field, list) and any(h.get("hostid") in ids for h in hosts_field):
            return True
        return False

    # --- 実機（Zabbix 7.0.28）挙動の模擬 --------------------------------------------------

    @staticmethod
    def _infer_trigger_hosts(expression: str) -> list[dict]:
        """トリガー式からホスト/テンプレート名を推定する（実機はexpressionから所属を解決する）。

        新形式 `last(/Tmpl1/cpu.load)=0` と旧形式 `{Tmpl1:cpu.load.last()}>5` の両方に対応。
        """
        import re
        m = re.search(r"\(/([^/]+)/", expression or "")
        if not m:
            m = re.search(r"\{([^:}]+):", expression or "")
        return [{"host": m.group(1)}] if m else []

    def _postprocess_get(self, kind: str, objs: list[dict], params) -> list[dict]:
        """get応答の実機模擬: selectHosts指定時のみhostsを含め、triggerのexpressionは
        expandExpression無しなら縮約形（{<triggerid>}=0 形式）を返す。"""
        params = params or {}
        out = []
        for o in objs:
            obj = dict(o)
            obj.pop("_expression_expanded", None)
            if kind == "trigger":
                if params.get("expandExpression"):
                    obj["expression"] = o.get("_expression_expanded", o.get("expression"))
                else:
                    obj["expression"] = "{" + str(o["triggerid"]) + "}=0"
            if kind in ("trigger", "httptest"):
                if params.get("selectHosts"):
                    obj["hosts"] = o.get("hosts", [])
                else:
                    obj.pop("hosts", None)
            out.append(obj)
        return out

    def _enrich_host_like(self, kind: str, obj: dict) -> None:
        """host.create/update等が受け取るID参照（groups/templates）を、実機のget応答と
        同じ形（name/host入りのオブジェクト）に整形して格納する。"""
        groups = obj.get("groups")
        if isinstance(groups, list):
            enriched = []
            for g in groups:
                gid = g.get("groupid") if isinstance(g, dict) else None
                src = (self.store["hostgroup"].get(gid)
                       or self.store["templategroup"].get(gid) or {})
                enriched.append({"groupid": gid, "name": g.get("name") or src.get("name")})
            obj["groups"] = enriched
        if kind == "host":
            templates = obj.pop("templates", None)
            if isinstance(templates, list):
                parent_templates = []
                for t in templates:
                    tid = t.get("templateid") if isinstance(t, dict) else None
                    src = self.store["template"].get(tid) or {}
                    parent_templates.append(
                        {"templateid": tid, "host": t.get("host") or src.get("host")}
                    )
                obj["parentTemplates"] = parent_templates
            obj.setdefault("parentTemplates", [])
            obj.setdefault("interfaces", [])
        obj.setdefault("macros", [])
        obj.setdefault("tags", [])

    @staticmethod
    def _validate_steps_not_null(params) -> None:
        """httptestのstepsにnull値があると実機はエラーを返す。"""
        for i, step in enumerate(params.get("steps") or [], start=1):
            for key, value in step.items():
                if value is None:
                    raise _FakeApiError(
                        f'Invalid parameter "/1/steps/{i}/{key}": a character string is expected'
                    )

    def _dispatch(self, kind: str, action: str, params):
        if kind == "usermacro" and action == "get":
            return []  # cli._connect の認証確認プローブ用（認証成功なら空リスト）

        if kind not in self.store:
            raise _FakeApiError(f"unknown kind: {kind}")

        if action == "get":
            objs = list(self.store[kind].values())
            filt = (params or {}).get("filter")
            if filt:
                for field_name, want in filt.items():
                    wanted = want if isinstance(want, list) else [want]
                    objs = [o for o in objs if o.get(field_name) in wanted]
            for id_key in ("hostids", "templateids", "groupids", "itemids", "triggerids"):
                ids = (params or {}).get(id_key)
                if ids:
                    idfield = ID_FIELD.get(kind, "id")
                    objs = [o for o in objs if self._matches_id(o, idfield, ids)]
            return self._postprocess_get(kind, objs, params)

        if action == "create":
            if kind == "httptest":
                self._validate_steps_not_null(params)
            idfield = ID_FIELD[kind]
            new_id = str(next(self._id_seq[kind]))
            obj = {**params, idfield: new_id}
            if kind == "trigger":
                obj["_expression_expanded"] = params.get("expression")
                obj.setdefault("hosts", self._infer_trigger_hosts(params.get("expression", "")))
            if kind == "httptest" and "hostid" in params:
                owner = (self.store["host"].get(params["hostid"])
                         or self.store["template"].get(params["hostid"]))
                if owner:
                    obj["hosts"] = [{"hostid": params["hostid"], "host": owner.get("host")}]
            if kind in ("host", "template"):
                self._enrich_host_like(kind, obj)
            self.store[kind][new_id] = obj
            return {f"{idfield}s": [new_id]}

        if action == "update":
            # 実機確認済み: update系にcreate専用パラメータhostidを渡すとエラー
            if kind in ("item", "httptest") and "hostid" in (params or {}):
                raise _FakeApiError('Invalid parameter "/1": unexpected parameter "hostid"')
            if kind == "httptest":
                self._validate_steps_not_null(params)
            idfield = ID_FIELD[kind]
            obj_id = params.get(idfield)
            if obj_id not in self.store[kind]:
                raise _FakeApiError(f"{kind} id {obj_id} not found")
            self.store[kind][obj_id].update(params)
            if kind == "trigger" and "expression" in params:
                self.store[kind][obj_id]["_expression_expanded"] = params["expression"]
            if kind in ("host", "template"):
                self._enrich_host_like(kind, self.store[kind][obj_id])
            return {f"{idfield}s": [obj_id]}

        if action == "delete":
            idfield = ID_FIELD[kind]
            ids = params if isinstance(params, list) else []
            removed = []
            for obj_id in ids:
                obj_id = str(obj_id)
                if obj_id in self.store[kind]:
                    del self.store[kind][obj_id]
                    removed.append(obj_id)
            return {f"{idfield}s": removed}

        raise _FakeApiError(f"unsupported method: {kind}.{action}")


class _FakeApiError(Exception):
    pass


@pytest.fixture
def fake_zabbix():
    return FakeZabbixApi()


@pytest.fixture
def zabbix_api(fake_zabbix):
    return ZabbixApi("http://localhost:8080", "test-token", transport=fake_zabbix.transport)
