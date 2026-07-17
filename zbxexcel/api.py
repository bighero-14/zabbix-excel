"""Zabbix JSON-RPCクライアント。認証・リトライ・バージョン検出。"""

from __future__ import annotations

import itertools
import time
from typing import Any, Callable, Optional

import requests

RETRY_DELAYS = (1, 2, 4)  # 秒。SPEC §5: 指数バックオフ 1,2,4秒、計3回リトライ
CALL_TIMEOUT = 30  # 秒。SPEC §10


def mask_token(text: str, token: Optional[str]) -> str:
    """ログ・例外メッセージ中のトークンを伏せ字にする（SPEC §7）。"""
    if not token:
        return text
    return text.replace(token, "***")


class ZabbixApiError(Exception):
    """Zabbix APIがJSON-RPCのerror応答を返した場合。"""

    def __init__(self, message: str, code: Optional[int] = None, data: Optional[str] = None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.data = data


class ZabbixConnectionError(Exception):
    """接続不能・タイムアウト・HTTP 5xxがリトライ上限を超えた場合。"""


class ZabbixVersionError(Exception):
    """Zabbixバージョンが6.0未満の場合。"""


def _default_transport(url: str, payload: dict, headers: dict, timeout: float):
    return requests.post(url, json=payload, headers=headers, timeout=timeout)


class ZabbixApi:
    """Zabbix JSON-RPC 2.0 クライアント。

    transport はテスト差し替え用。省略時は requests.post を使う。
    シグネチャ: transport(url, payload, headers, timeout) -> レスポンス様オブジェクト
    （.status_code:int と .json():dict を持つこと。接続不能時は requests の例外
    （ConnectionError/Timeout等）を送出すること）。
    """

    def __init__(self, url: str, token: str, transport: Optional[Callable] = None):
        self._url = self._normalize_url(url)
        self._token = token
        self._transport = transport or _default_transport
        self._id_counter = itertools.count(1)
        self._version_cache: Optional[tuple[int, int]] = None

    @staticmethod
    def _normalize_url(url: str) -> str:
        url = url.rstrip("/")
        if not url.endswith("api_jsonrpc.php"):
            url = url + "/api_jsonrpc.php"
        return url

    def _mask(self, text: str) -> str:
        return mask_token(text, self._token)

    def version(self) -> tuple[int, int]:
        """apiinfo.version の結果をキャッシュして返す。認証不要。"""
        if self._version_cache is None:
            raw = self._raw_call("apiinfo.version", {}, use_auth=False)
            self._version_cache = self._parse_version(raw)
        return self._version_cache

    @staticmethod
    def _parse_version(raw: str) -> tuple[int, int]:
        parts = str(raw).split(".")
        try:
            major, minor = int(parts[0]), int(parts[1])
        except (IndexError, ValueError):
            raise ZabbixApiError(f"apiinfo.versionの応答が不正です: {raw!r}")
        return (major, minor)

    def call(self, method: str, params: dict) -> Any:
        """認証付きでJSON-RPCメソッドを呼び出す。"""
        return self._raw_call(method, params, use_auth=True)

    def _auth_mode(self) -> str:
        """6.4以上は'bearer'、6.0-6.2は'body'。"""
        major, minor = self.version()
        if (major, minor) >= (6, 4):
            return "bearer"
        return "body"

    def _raw_call(self, method: str, params: dict, use_auth: bool) -> Any:
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params,
            "id": next(self._id_counter),
        }
        headers = {"Content-Type": "application/json-rpc"}

        if use_auth:
            mode = self._auth_mode()
            if mode == "bearer":
                headers["Authorization"] = f"Bearer {self._token}"
            else:
                payload["auth"] = self._token

        last_error: Optional[Exception] = None
        attempts = 1 + len(RETRY_DELAYS)
        for attempt in range(attempts):
            try:
                response = self._transport(self._url, payload, headers, CALL_TIMEOUT)
            except requests.exceptions.RequestException as e:
                last_error = e
            else:
                status = getattr(response, "status_code", 200)
                if status >= 500:
                    last_error = ZabbixConnectionError(
                        f"Zabbix APIがHTTP {status} を返しました"
                    )
                else:
                    body = response.json()
                    if "error" in body:
                        err = body["error"]
                        raise ZabbixApiError(
                            self._mask(
                                f"{err.get('message', '')} {err.get('data', '')}".strip()
                            ),
                            code=err.get("code"),
                            data=err.get("data"),
                        )
                    return body.get("result")

            # ここに来るのは接続失敗 or 5xx。リトライ対象。
            if attempt < len(RETRY_DELAYS):
                time.sleep(RETRY_DELAYS[attempt])

        raise ZabbixConnectionError(
            self._mask(
                f"Zabbix APIへの接続に失敗しました（{attempts}回試行）: {last_error}"
            )
        )
