"""api.py: 認証・リトライ・バージョン検出のテスト。"""

from __future__ import annotations

import pytest
import requests

from zbxexcel.api import ZabbixApi, ZabbixApiError, ZabbixConnectionError, mask_token


class _Resp:
    def __init__(self, body, status_code=200):
        self._body = body
        self.status_code = status_code

    def json(self):
        return self._body


def test_version_cached_and_parsed():
    calls = []

    def transport(url, payload, headers, timeout):
        calls.append(payload["method"])
        return _Resp({"jsonrpc": "2.0", "result": "7.0.4", "id": payload["id"]})

    api = ZabbixApi("http://localhost", "tok", transport=transport)
    assert api.version() == (7, 0)
    assert api.version() == (7, 0)
    assert calls == ["apiinfo.version"]  # キャッシュされ2回目は呼ばれない


@pytest.mark.parametrize("version_str", ["6.0.10", "6.2.5"])
def test_auth_uses_body_field_below_6_4(version_str):
    seen_payloads = []

    def transport(url, payload, headers, timeout):
        seen_payloads.append((payload, headers))
        if payload["method"] == "apiinfo.version":
            return _Resp({"jsonrpc": "2.0", "result": version_str, "id": payload["id"]})
        return _Resp({"jsonrpc": "2.0", "result": [], "id": payload["id"]})

    api = ZabbixApi("http://localhost", "secret-token", transport=transport)
    api.call("host.get", {})

    call_payload, call_headers = seen_payloads[-1]
    assert call_payload.get("auth") == "secret-token"
    assert "Authorization" not in call_headers


@pytest.mark.parametrize("version_str", ["6.4.0", "7.0.0"])
def test_auth_uses_bearer_header_6_4_and_above(version_str):
    seen_payloads = []

    def transport(url, payload, headers, timeout):
        seen_payloads.append((payload, headers))
        if payload["method"] == "apiinfo.version":
            return _Resp({"jsonrpc": "2.0", "result": version_str, "id": payload["id"]})
        return _Resp({"jsonrpc": "2.0", "result": [], "id": payload["id"]})

    api = ZabbixApi("http://localhost", "secret-token", transport=transport)
    api.call("host.get", {})

    call_payload, call_headers = seen_payloads[-1]
    assert "auth" not in call_payload
    assert call_headers["Authorization"] == "Bearer secret-token"


def test_call_raises_zabbix_api_error_without_retry():
    attempts = {"n": 0}

    def transport(url, payload, headers, timeout):
        attempts["n"] += 1
        if payload["method"] == "apiinfo.version":
            return _Resp({"jsonrpc": "2.0", "result": "7.0.0", "id": payload["id"]})
        return _Resp({
            "jsonrpc": "2.0",
            "error": {"code": -32602, "message": "Not authorized", "data": ""},
            "id": payload["id"],
        })

    api = ZabbixApi("http://localhost", "tok", transport=transport)
    with pytest.raises(ZabbixApiError):
        api.call("host.get", {})
    assert attempts["n"] == 2  # version1回 + host.get1回（リトライなし）


def test_connection_error_retries_then_raises(monkeypatch):
    attempts = {"n": 0}

    def transport(url, payload, headers, timeout):
        if payload["method"] == "apiinfo.version":
            return _Resp({"jsonrpc": "2.0", "result": "7.0.0", "id": payload["id"]})
        attempts["n"] += 1
        raise requests.exceptions.ConnectionError("boom")

    monkeypatch.setattr("zbxexcel.api.time.sleep", lambda s: None)

    api = ZabbixApi("http://localhost", "tok", transport=transport)
    with pytest.raises(ZabbixConnectionError):
        api.call("host.get", {})
    assert attempts["n"] == 4  # 初回+3リトライ


def test_http_5xx_retries_then_raises(monkeypatch):
    def transport(url, payload, headers, timeout):
        if payload["method"] == "apiinfo.version":
            return _Resp({"jsonrpc": "2.0", "result": "7.0.0", "id": payload["id"]})
        return _Resp({}, status_code=502)

    monkeypatch.setattr("zbxexcel.api.time.sleep", lambda s: None)

    api = ZabbixApi("http://localhost", "tok", transport=transport)
    with pytest.raises(ZabbixConnectionError):
        api.call("host.get", {})


def test_version_below_6_0_is_reported_by_caller():
    def transport(url, payload, headers, timeout):
        return _Resp({"jsonrpc": "2.0", "result": "5.4.1", "id": payload["id"]})

    api = ZabbixApi("http://localhost", "tok", transport=transport)
    major, minor = api.version()
    assert (major, minor) < (6, 0)


def test_mask_token():
    assert mask_token("error near secrettoken123 in url", "secrettoken123") == \
        "error near *** in url"
    assert mask_token("no token here", None) == "no token here"


def test_url_normalization_appends_api_path():
    seen = {}

    def transport(url, payload, headers, timeout):
        seen["url"] = url
        return _Resp({"jsonrpc": "2.0", "result": "7.0.0", "id": payload["id"]})

    api = ZabbixApi("http://localhost:8080/", "tok", transport=transport)
    api.version()
    assert seen["url"] == "http://localhost:8080/api_jsonrpc.php"
