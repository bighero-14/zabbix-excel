"""検証用ZabbixにAdmin/zabbixでログインし、APIトークンを発行して demo/.env に書き込む。

setup_demo.ps1 から `.venv\\Scripts\\python.exe demo\\issue_token.py` として呼び出される。
zbxexcel パッケージには依存しない（トークン発行専用の使い捨てスクリプトのため、
JSON-RPC呼び出しは requests で自前実装する）。追加依存はしない（requestsのみ。
zbxexcel/requirements.txt に既に含まれる許可済みライブラリ）。

流れ: user.login → user.get(Admin) → 既存の同名トークンがあれば削除 → token.create →
token.generate → demo/.env に ZABBIX_URL / ZABBIX_TOKEN を書く（BOMなしUTF-8）。
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import requests

ZABBIX_URL = "http://localhost:8080"
API_URL = ZABBIX_URL.rstrip("/") + "/api_jsonrpc.php"
ADMIN_USER = "Admin"
ADMIN_PASS = "zabbix"
TOKEN_NAME = "zbxexcel-demo"

# zabbix-serverコンテナのログに "server #0 started" が出た後も、実際にAPIが
# 使える状態になるまでには追加でラグがあることがある（nginx/php-fpmは先に
# ヘルスチェックを通るが、DBスキーマ未完了だと user.login が
# "Unable to select configuration" 等のエラーを返す）。setup_demo.ps1は
# zabbix-serverのログ行しか見ていないため、ここでログイン～トークン発行の
# 一連の流れ全体を、接続エラー・APIエラーの両方についてリトライする。
RETRY_COUNT = 30
RETRY_INTERVAL_SECONDS = 10

ENV_PATH = Path(__file__).resolve().parent / ".env"


class TokenIssueError(RuntimeError):
    pass


def _call(method: str, params, auth: str | None, req_id: int):
    payload = {"jsonrpc": "2.0", "method": method, "params": params, "id": req_id}
    headers = {"Content-Type": "application/json-rpc"}
    if auth:
        headers["Authorization"] = f"Bearer {auth}"
    resp = requests.post(API_URL, json=payload, headers=headers, timeout=30)
    resp.raise_for_status()
    body = resp.json()
    if "error" in body:
        raise TokenIssueError(f"{method} に失敗しました: {body['error']}")
    return body["result"]


def _issue_token() -> str:
    """ログイン→トークン発行の一連の流れを1回実行し、トークン文字列を返す。"""
    session = _call(
        "user.login",
        {"username": ADMIN_USER, "password": ADMIN_PASS},
        auth=None,
        req_id=1,
    )

    users = _call(
        "user.get",
        {"output": ["userid"], "filter": {"username": [ADMIN_USER]}},
        auth=session,
        req_id=2,
    )
    if not users:
        raise TokenIssueError(f"ユーザー '{ADMIN_USER}' が見つかりませんでした。")
    userid = users[0]["userid"]

    existing = _call(
        "token.get",
        {"output": ["tokenid"], "filter": {"name": [TOKEN_NAME]}},
        auth=session,
        req_id=3,
    )
    for t in existing:
        _call("token.delete", [t["tokenid"]], auth=session, req_id=4)

    created = _call(
        "token.create",
        {"name": TOKEN_NAME, "userid": userid},
        auth=session,
        req_id=5,
    )
    tokenid = created["tokenids"][0]

    generated = _call("token.generate", [tokenid], auth=session, req_id=6)
    return generated[0]["token"]


def main() -> int:
    token_value: str | None = None
    last_error: Exception | None = None

    for attempt in range(1, RETRY_COUNT + 1):
        try:
            token_value = _issue_token()
            break
        except (requests.exceptions.RequestException, TokenIssueError) as e:
            last_error = e
            if attempt < RETRY_COUNT:
                print(
                    f"  ...Zabbix APIがまだ使える状態ではないようです"
                    f"（{attempt}/{RETRY_COUNT}回目、{RETRY_INTERVAL_SECONDS}秒後に再試行）: {e}"
                )
                time.sleep(RETRY_INTERVAL_SECONDS)

    if token_value is None:
        print(f"APIトークンの発行に失敗しました: {last_error}", file=sys.stderr)
        return 1

    content = f"ZABBIX_URL={ZABBIX_URL}\nZABBIX_TOKEN={token_value}\n"
    # BOMなしUTF-8で書く（PowerShellのSet-Content既定BOM付き出力を避ける）。
    with open(ENV_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)

    print(f"APIトークンを発行しました: {ENV_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
