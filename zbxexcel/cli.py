"""argparse。サブコマンド分岐と対話確認。ロジックは持たない。"""

from __future__ import annotations

import argparse
import datetime
import os
import sys
from pathlib import Path
from typing import Optional

from zbxexcel import __version__
from zbxexcel.api import ZabbixApi, ZabbixApiError, ZabbixConnectionError, mask_token
from zbxexcel.applier import apply_plan
from zbxexcel.differ import DiffError, build_plan, format_plan
from zbxexcel.excel_io import (
    ExcelFormatError,
    load_workbook_config,
    read_config_url,
    write_template,
)
from zbxexcel.exporter import export_to_excel
from zbxexcel.validator import validate

EXIT_OK = 0
EXIT_TRANSIENT = 1
EXIT_CONFIG = 2

MIN_ZABBIX_VERSION = (6, 0)


def _parse_env_file(path: Path) -> dict[str, str]:
    """`.env` を自前パースする（KEY=VALUE形式、#行無視。python-dotenvは使わない）。

    SPEC §4-1: BOM付きUTF-8を許容する（utf-8-sig。PowerShellのSet-Content既定出力対策）。
    """
    result: dict[str, str] = {}
    if not path.exists():
        return result
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        result[key.strip()] = value.strip()
    return result


def resolve_credentials(
    excel_path: Optional[Path], config_url: Optional[str] = None,
) -> tuple[Optional[str], Optional[str]]:
    """接続情報を解決する。

    URLの優先順位（SPEC §4-1）: OS環境変数 > xlsx隣の.env > カレントの.env >
    xlsxの `_Config` シート zabbix_url（B1）= config_url 引数。
    トークンの優先順位: OS環境変数 > xlsx隣の.env > カレントの.env（Excelには書かない）。
    """
    url = os.environ.get("ZABBIX_URL")
    token = os.environ.get("ZABBIX_TOKEN")

    env_paths = []
    if excel_path is not None:
        env_paths.append(Path(excel_path).resolve().parent / ".env")
    env_paths.append(Path.cwd() / ".env")

    for env_path in env_paths:
        if url is not None and token is not None:
            break
        env = _parse_env_file(env_path)
        if url is None:
            url = env.get("ZABBIX_URL")
        if token is None:
            token = env.get("ZABBIX_TOKEN")

    if url is None:
        url = config_url

    return url, token


def _print_credentials_help() -> None:
    print(
        "ZABBIX_URL / ZABBIX_TOKEN が設定されていません。\n"
        "以下のいずれかで設定してください:\n"
        "  1. OS環境変数 ZABBIX_URL / ZABBIX_TOKEN を設定する\n"
        "  2. --excel で指定したxlsxと同じディレクトリに .env を置く\n"
        "  3. カレントディレクトリに .env を置く\n"
        "  4. URLのみ: xlsxの _Config シート B1（zabbix_url）に記入する\n"
        "（.env.example を参考にしてください。例: ZABBIX_URL=http://localhost:8080 /"
        " ZABBIX_TOKEN=xxxxxxxx。トークンはExcelには書けません）",
        file=sys.stderr,
    )


def _connect(
    excel_path: Optional[Path], config_url: Optional[str] = None,
) -> tuple[Optional[ZabbixApi], int]:
    url, token = resolve_credentials(excel_path, config_url)
    if not url or not token:
        _print_credentials_help()
        return None, EXIT_CONFIG

    api = ZabbixApi(url, token)
    try:
        major, minor = api.version()
    except ZabbixApiError as e:
        print(
            f"Zabbix APIへの認証に失敗しました: {mask_token(str(e), token)}\n"
            "APIトークンを再発行し、ZABBIX_TOKEN を更新してください。",
            file=sys.stderr,
        )
        return None, EXIT_CONFIG
    except ZabbixConnectionError as e:
        print(f"Zabbixへの接続に失敗しました: {mask_token(str(e), token)}", file=sys.stderr)
        return None, EXIT_TRANSIENT

    if (major, minor) < MIN_ZABBIX_VERSION:
        print(
            f"このツールはZabbix 6.0以上のみ対応しています（検出されたバージョン: {major}.{minor}）。",
            file=sys.stderr,
        )
        return None, EXIT_CONFIG

    # apiinfo.version は無認証で成功するため、トークンの有効性はここで別途確認する
    # （SPEC §5「認証失敗」を diff/apply の本処理より前に検知するため）。
    try:
        api.call("usermacro.get", {"output": ["macroid"], "globalmacro": True})
    except ZabbixApiError as e:
        print(
            f"Zabbix APIへの認証に失敗しました: {mask_token(str(e), token)}\n"
            "APIトークンを再発行し、ZABBIX_TOKEN を更新してください。",
            file=sys.stderr,
        )
        return None, EXIT_CONFIG
    except ZabbixConnectionError as e:
        print(f"Zabbixへの接続に失敗しました: {mask_token(str(e), token)}", file=sys.stderr)
        return None, EXIT_TRANSIENT

    return api, EXIT_OK


def _load_and_validate(excel_path: Path):
    """戻り値: (cfg, exit_code)。exit_code!=0 の場合 cfg は None。"""
    try:
        cfg = load_workbook_config(excel_path)
    except ExcelFormatError as e:
        print(f"Excelファイルの形式が不正です: {e}", file=sys.stderr)
        return None, EXIT_CONFIG

    errors = validate(cfg)
    if errors:
        print("入力内容に不正があります。修正してから再実行してください。", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return None, EXIT_CONFIG

    return cfg, EXIT_OK


def cmd_init(args) -> int:
    write_template(args.excel)
    print(f"ひな型を作成しました: {args.excel}")
    return EXIT_OK


def cmd_export(args) -> int:
    # export先xlsxが既に存在すれば、その _Config B1 もURLフォールバックに使う
    api, code = _connect(args.excel, read_config_url(args.excel))
    if api is None:
        return code
    try:
        export_to_excel(api, args.excel, args.host_filter)
    except (ZabbixApiError, ZabbixConnectionError) as e:
        print(f"エクスポート中にエラーが発生しました: {e}", file=sys.stderr)
        return EXIT_TRANSIENT
    print(f"Zabbixの設定を書き出しました: {args.excel}")
    return EXIT_OK


def cmd_diff(args) -> int:
    cfg, code = _load_and_validate(args.excel)
    if cfg is None:
        return code

    api, code = _connect(args.excel, cfg.zabbix_url)
    if api is None:
        return code

    try:
        plan = build_plan(cfg, api)
    except DiffError as e:
        print("参照エラー: 以下の項目を解決できません。", file=sys.stderr)
        for msg in e.errors:
            print(f"  - {msg}", file=sys.stderr)
        return EXIT_CONFIG
    except (ZabbixApiError, ZabbixConnectionError) as e:
        print(f"差分計算中にエラーが発生しました: {e}", file=sys.stderr)
        return EXIT_TRANSIENT

    print(format_plan(plan, as_json=args.json))
    return EXIT_OK


def _write_apply_log(lines: list[str]) -> Path:
    logs_dir = Path("logs")
    logs_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = logs_dir / f"apply_{ts}.log"
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return log_path


def cmd_apply(args) -> int:
    cfg, code = _load_and_validate(args.excel)
    if cfg is None:
        return code

    api, code = _connect(args.excel, cfg.zabbix_url)
    if api is None:
        return code

    try:
        plan = build_plan(cfg, api)
    except DiffError as e:
        print("参照エラー: 以下の項目を解決できません。", file=sys.stderr)
        for msg in e.errors:
            print(f"  - {msg}", file=sys.stderr)
        return EXIT_CONFIG
    except (ZabbixApiError, ZabbixConnectionError) as e:
        print(f"差分計算中にエラーが発生しました: {e}", file=sys.stderr)
        return EXIT_TRANSIENT

    print(format_plan(plan, as_json=False))

    if not plan.actions:
        return EXIT_OK

    if not args.yes:
        answer = input("上記の変更をZabbixに反映しますか？ [y/N]: ").strip().lower()
        if answer != "y":
            print("変更を行わず終了しました。")
            return EXIT_OK

    # diff→apply の間の状態変化に対応するため、直前に再計算したplanをそのまま実行する
    # （build_planはここまでで1回しか呼んでいないため、常に最新の差分を使う）。
    result = apply_plan(plan, api)

    log_lines = [f"apply実行: {datetime.datetime.now().isoformat()}"]
    for action in result.succeeded:
        line = f"OK [{action.op}] {action.kind}: {action.name}"
        print(line)
        log_lines.append(line)
    for action, reason in result.failed:
        line = f"NG [{action.op}] {action.kind}: {action.name} - {reason}"
        print(line, file=sys.stderr)
        log_lines.append(line)

    print(
        f"集計: 成功 {len(result.succeeded)} 件 / 失敗 {len(result.failed)} 件"
    )
    log_lines.append(f"集計: 成功 {len(result.succeeded)} 件 / 失敗 {len(result.failed)} 件")

    log_path = _write_apply_log(log_lines)
    print(f"ログ: {log_path}")

    return EXIT_TRANSIENT if result.failed else EXIT_OK


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="zbxexcel", description="Zabbix設定のExcel一括管理ツール")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="定義用ひな型xlsxを生成する")
    p_init.add_argument("--excel", required=True, type=Path)
    p_init.set_defaults(func=cmd_init)

    p_export = sub.add_parser("export", help="Zabbixの現在設定をxlsxに書き出す")
    p_export.add_argument("--excel", required=True, type=Path)
    p_export.add_argument("--host-filter", default=None)
    p_export.set_defaults(func=cmd_export)

    p_diff = sub.add_parser("diff", help="Excel vs Zabbix の差分プレビューを表示")
    p_diff.add_argument("--excel", required=True, type=Path)
    p_diff.add_argument("--json", action="store_true")
    p_diff.set_defaults(func=cmd_diff)

    p_apply = sub.add_parser("apply", help="差分を表示→確認プロンプト→反映")
    p_apply.add_argument("--excel", required=True, type=Path)
    p_apply.add_argument("--yes", action="store_true")
    p_apply.set_defaults(func=cmd_apply)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    parser = build_arg_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
