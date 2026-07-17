# zbxexcel — Zabbix設定のExcel一括管理ツール

Excelの定義シートを正として、Zabbix（6.0以上）のホスト・ホストグループ・テンプレート
（アイテム・トリガー含む）・Web監視シナリオを登録・更新・削除するツールです。
詳細な仕様は [`docs/SPEC.md`](docs/SPEC.md) を参照してください。

## セットアップ

### 1. Python環境（venv）

```powershell
cd C:\repo\zabbix-excel
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

### 2. 接続情報

`.env.example` をコピーして `.env` を作成し、実際の値を設定します。

```powershell
copy .env.example .env
notepad .env
```

```
ZABBIX_URL=http://localhost:8080
ZABBIX_TOKEN=（Zabbix管理画面 > ユーザー設定 > APIトークン から発行した値）
```

`.env` は **カレントディレクトリ、または操作対象のxlsxと同じディレクトリ** に置けます。
BOM付きUTF-8（PowerShellの `Set-Content` 既定出力）でも読み込めます。

- **URL** の優先順位: OS環境変数 > xlsx隣の.env > カレントの.env > **xlsxの `_Config` シート
  B1セル（zabbix_url）**。URLだけならExcelブック内に書いておくこともできます。
- **トークン** の優先順位: OS環境変数 > xlsx隣の.env > カレントの.env。
  トークンはセキュリティ上 **Excelには書けません**（.envまたは環境変数のみ）。

`.env` はコミットしないでください（`.gitignore` 済み）。

## 使い方（CLI）

```powershell
# 1. ひな型xlsxを作る
.venv\Scripts\python -m zbxexcel init --excel config.xlsx

# 2. config.xlsx の各シートに定義を記入する
#    （HostGroups / Hosts / Templates / Items / Triggers / WebScenarios / WebSteps）

# 3. 差分プレビュー（変更は加えない）
.venv\Scripts\python -m zbxexcel diff --excel config.xlsx

# 4. 反映（差分表示→確認プロンプト→反映）
.venv\Scripts\python -m zbxexcel apply --excel config.xlsx

# 5. 既存Zabbixの設定をExcelへ書き出す（移行の起点作りに使う）
.venv\Scripts\python -m zbxexcel export --excel current.xlsx
.venv\Scripts\python -m zbxexcel export --excel current.xlsx --host-filter "web-*"
```

`diff` はマシン可読なJSON出力にも対応しています（VBA・自動化から利用可能）:

```powershell
.venv\Scripts\python -m zbxexcel diff --excel config.xlsx --json
```

`apply` を確認プロンプトなしで実行する場合（CI等。**VBAのボタンからは使わない**）:

```powershell
.venv\Scripts\python -m zbxexcel apply --excel config.xlsx --yes
```

## Excelシートの書き方

- 1行目はヘッダー（列名固定）。2行目以降がデータ行。
- `operation` 列: 空欄=作成/更新の対象、`delete`=削除、`skip`=無視。
- 空欄セル=「その項目は管理しない」。作成時はZabbixデフォルト値、更新時は比較・変更しません。
- 複数値は `;` 区切り（例: `groups` 列に `Linux servers;Web servers`）。
- 構造化属性は `*_json` 列にJSON文字列で記入します（例: `tags_json` に
  `[{"tag": "env", "value": "prod"}]`）。
- `Triggers.dependencies_json` の依存先は **同一テンプレート内のトリガーのみ** サポートします
  （v1制約。他テンプレートのトリガーへの依存は非対応）。記入例:
  `[{"template_name": "Tmpl1", "trigger_name": "Base trigger"}]`

詳細な列一覧は [`docs/SPEC.md` §4-2](docs/SPEC.md) を参照してください。

## xlsmボタンからの実行（VBA）

1. Excelでマクロ有効ブック（`.xlsm`）として、`init` で作った定義ブックを保存し直す。
2. 開発タブ > Visual Basic を開き、`excel\vba\ZbxExcel.bas` の内容を標準モジュールとして
   追加する（インポート、または中身をコピー＆ペースト）。
3. モジュール冒頭の `PYTHON_EXE` / `REPO_DIR` 定数を、自分の環境の venv パス・
   リポジトリパスに書き換える。
4. シート上にフォームコントロールのボタンを2つ配置し、それぞれ `RunDiff` /
   `RunApply` マクロを割り当てる。
5. ボタンを押すと、コンソールウィンドウが開いて `zbxexcel diff` / `zbxexcel apply` が
   実行される。`apply` の確認プロンプト（y/N）はそのコンソール上で直接入力する。

Web版Excelではボタン実行はできません（シート編集のみ）。実行はデスクトップExcelまたは
CLIから行ってください。

## デモ環境（5分で実演）

同僚への実演用に、検証環境の準備をワンコマンドで完了できます
（WSL上のDockerでZabbix 7.0起動 → APIトークン自動発行 → デモ用Excel生成まで自動）:

```powershell
powershell demo\setup_demo.ps1
```

完了後の5分デモの進め方（台本・実行コマンド・想定問答）は
[`demo/DEMO.md`](demo/DEMO.md) を参照してください。デモ環境の破棄は:

```powershell
powershell demo\teardown_demo.ps1
```

## 実環境での検証（docker）

`docker/docker-compose.yml` に検証用のZabbix 7.0（server + web + postgres）が入っています。

```powershell
cd docker
docker compose up -d
# http://localhost:8080 （初期ログイン Admin / zabbix）
# 管理 > APIトークン からトークンを発行し、.env の ZABBIX_TOKEN に設定
```

具体的な検証シナリオは [`docs/SPEC.md` §11](docs/SPEC.md) および
[`docs/REVIEW.md`](docs/REVIEW.md) を参照してください。

## テスト

```powershell
.venv\Scripts\python -m pytest tests/ -v
```

## ログ

`apply` 実行時、`logs/apply_YYYYMMDD_HHMMSS.log` に実行結果（成功/失敗の一覧、集計）が
記録されます。`logs/` はコミット対象外です（`.gitignore` 済み）。APIトークンはログ・
例外メッセージのいずれにも出力されません（マスクされます）。

## 非目的（このツールが対象外とする範囲）

LLDルール・ディスカバリ・ダッシュボード・マップ・グラフ・値マップ、ユーザー/権限/通知/
メンテナンス/プロキシ設定、ホスト直下アイテム・トリガー（テンプレート経由のみ対応）、
セル空欄による値クリア、Web版ExcelからのボタンOS実行、Zabbix 5.x以前。
詳細は [`docs/SPEC.md` §1](docs/SPEC.md) を参照してください。
