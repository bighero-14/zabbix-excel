# SPEC: zbxexcel — Zabbix設定のExcel一括管理ツール（JP1 DA相当）

## 1. 目的と非目的

- 目的:
  - Excelの定義シートを正として、Zabbix（6.0以上）のホスト・ホストグループ・テンプレート（アイテム・トリガー含む）・Web監視シナリオを登録・更新・削除する。
  - 実行前に「Excel vs 現在のZabbix」の差分プレビューを表示し、確認後に反映する（JP1 DAのチェック→反映と同じ流れ）。
  - 既存Zabbixの設定をExcelに書き出す（export）ことで、既存環境からの移行起点を作れる。
  - 利用者は運用担当者。デスクトップExcelのボタン（薄いVBA）または CLI から実行する。
- 非目的（実装者はこれらを追加してはならない）:
  - LLDルール・アイテムプロトタイプ・ディスカバリ、ダッシュボード、マップ、グラフ定義、値マップ
  - ユーザー・ユーザーグループ・権限、アクション（通知設定）、メンテナンス期間、プロキシ設定
  - ホスト直下への個別アイテム/トリガー定義（アイテム・トリガーはテンプレート経由のみ）
  - セル空欄値による「値のクリア」（空欄＝管理対象外。§6参照）
  - Web版Excelからのボタン実行（シート編集のみWeb版可。実行はデスクトップExcelまたはCLI）
  - Zabbix 5.x以前への対応
  - GUI（Webアプリ化・TUI）。CLIの対話確認まで。

## 2. 実行環境・制約

- 言語/ランタイム: Python 3.12（3.10以上で動作すること）。VBAはボタン起動のみの薄いラッパー。
- 依存ライブラリ（許可リスト・これ以外の追加禁止）:
  - `requests`（Zabbix API通信）
  - `openpyxl`（xlsx読み書き）
  - `pytest`（テストのみ）
  - 標準ライブラリは自由に使用可
- 実行形態: CLI（`python -m zbxexcel <subcommand>`）。ExcelのVBAボタンは同CLIを起動するだけ。
- 実行OS: Windows（主）。パスは `pathlib` を使いOS非依存に書く。コンソール出力はUTF-8（`PYTHONIOENCODING`ではなくコード側で `sys.stdout.reconfigure(encoding="utf-8")`）。
- 準拠すべき既存コード: なし（新規リポジトリ）。シート設計の参考として `C:\repo\Zabbix\V2\readme.md` の「フラット構成＋複雑属性はJSON列」の方針を踏襲する。

## 3. ファイル構成（固定）

    C:\repo\zabbix-excel\
    ├── zbxexcel\
    │   ├── __init__.py      # バージョン定数のみ
    │   ├── __main__.py      # `python -m zbxexcel` エントリ（cli.main() を呼ぶだけ）
    │   ├── cli.py           # argparse。サブコマンド分岐と対話確認。ロジックは持たない
    │   ├── api.py           # Zabbix JSON-RPCクライアント。認証・リトライ・バージョン検出
    │   ├── model.py         # dataclass定義（Host/HostGroup/Template/Item/Trigger/WebScenario/WebStep）と正規化
    │   ├── excel_io.py      # xlsxの読み込み・ひな型生成・export書き出し（openpyxl）
    │   ├── validator.py     # 読み込んだ定義の検証（§5の入力不正を全て検知）
    │   ├── differ.py        # 望ましい状態 vs 現在のZabbix の差分計算（DiffPlan生成）
    │   ├── applier.py       # DiffPlanの実行（依存順序制御・結果集計）
    │   └── exporter.py      # Zabbix → Excel 書き出し
    ├── excel\
    │   └── vba\ZbxExcel.bas # VBAモジュール（差分確認・反映ボタン用）。xlsmへの取込手順はREADMEに記載。
    │                        # CLI起動前に必ず ThisWorkbook.Save を実行する（未保存の編集が反映対象から漏れるのを防ぐ）
    ├── docker\
    │   └── docker-compose.yml  # 検証用 Zabbix 7.0（server+web+postgres）
    ├── tests\
    │   ├── conftest.py      # FakeZabbixApi（api.pyのtransport差し替え）とフィクスチャ
    │   ├── test_excel_io.py
    │   ├── test_validator.py
    │   ├── test_differ.py
    │   ├── test_applier.py
    │   ├── test_cli.py      # CLIレベル異常系（トークン未設定・認証エラー・確認プロンプトn等）
    │   └── test_api.py
    ├── docs\SPEC.md / IMPL_NOTES.md / REVIEW.md
    ├── requirements.txt
    ├── .env.example         # ダミー値のみ
    └── README.md            # セットアップ・xlsm作成手順・運用手順

- 新規ファイルの追加・構成変更は SPEC 改訂が必要（実装者の判断で変えない）。

## 4. インターフェース設計

### 4-1. CLI引数 / 環境変数 / 設定ファイル

サブコマンド:

| サブコマンド | 説明 |
|---|---|
| `init` | 定義用ひな型xlsxを生成する |
| `export` | Zabbixの現在設定をxlsxに書き出す |
| `diff` | Excel vs Zabbix の差分プレビューを表示（変更は加えない） |
| `apply` | 差分を表示→確認プロンプト→反映 |

| 名前 | 型 | 必須 | デフォルト | 説明 |
|---|---|---|---|---|
| `--excel PATH` | str | init/export/diff/apply で必須 | なし | 対象xlsxパス |
| `--yes` | flag | 任意 | false | applyの確認プロンプトを省略（VBAからは使わない） |
| `--json` | flag | 任意 | false | diff結果をJSONで出力（機械可読。VBAやテストで使用） |
| `--host-filter PATTERN` | str | 任意 | なし | export対象ホストの絞り込み（ワイルドカード `*` 可） |
| 環境変数 `ZABBIX_URL` | str | ○(下記フォールバックあり) | なし | 例 `http://localhost:8080`（末尾の `/api_jsonrpc.php` は付けても付けなくても可）。優先順位: OS環境変数 > xlsx隣の.env > カレントの.env > **xlsxの `_Config` シート `zabbix_url`（B1）** |
| 環境変数 `ZABBIX_TOKEN` | str | ○ | なし | APIトークン。`.env`（カレントまたはxlsxと同じディレクトリ）からも読み込む。優先順位: OS環境変数 > xlsx隣の.env > カレントの.env（トークンはExcelには書かない） |

`.env` のパースは標準ライブラリで自前実装する（`KEY=VALUE` 形式、`#` 行無視。python-dotenvは追加しない）。**BOM付きUTF-8を許容する（`utf-8-sig` で読む。PowerShellの既定出力対策）**。

### 4-2. Excelシート仕様（固定。列の追加・削除はSPEC改訂）

全シート共通:
- 1行目=ヘッダー（列名固定・英字）。2行目以降がデータ。
- `operation` 列: 空欄=`apply`（あるべき状態として作成/更新）、`delete`=削除、`skip`=無視。それ以外の値はバリデーションエラー。
- 空欄セル=「その項目は管理しない」（作成時はZabbixデフォルト、更新時は比較・変更しない）。
- 複数値は `;` 区切り（例 groups）。構造化属性は `*_json` 列にJSON文字列。

| シート | 列 |
|---|---|
| `_Config` | `zabbix_url`（B1セル。環境変数があればそちら優先）。トークンは書かない |
| `HostGroups` | operation, name |
| `Hosts` | operation, host, visible_name, groups, templates, interface_type(agent/snmp), ip, dns, port, use_ip(TRUE/FALSE), status(enabled/disabled), macros_json, tags_json, description |
| `Templates` | operation, template_name, visible_name, groups, macros_json, tags_json, description |
| `Items` | operation, template_name, item_name, key, type, value_type, delay, units, history, trends, master_key, params, timeout, preprocessing_json, tags_json, description |
| `Triggers` | operation, template_name, trigger_name, expression, priority(0-5), recovery_expression, manual_close(TRUE/FALSE), dependencies_json, tags_json, description |
| `WebScenarios` | operation, host_or_template, name, delay, agent, retries, tags_json |
| `WebSteps` | host_or_template, scenario_name, no, step_name, url, status_codes, required_string, timeout, posts, follow_redirects(TRUE/FALSE) |

- `Items.type` は文字列enum（Zabbix 6.0+ の全アイテムタイプ）: `zabbix_agent(0), trap(2), simple(3), internal(5), zabbix_agent_active(7), external(10), odbc(11), ipmi(12), ssh(13), telnet(14), calculated(15), jmx(16), snmp_trap(17), dependent(18), http_agent(19), snmp_agent(20), script(21), browser(22)`。`value_type`: `float(0), character(1), log(2), unsigned(3), text(4), binary(5)`（binaryは7.0以降のみ。6.xに投入すればZabbix側がエラーを返す）。数値IDへの変換表は model.py に持つ。
- export は **LLDにより自動生成されたアイテム・トリガー（flags=4）を対象外とする**（定義として管理できないため書き出さない）。dependent アイテムの `master_key` は `master_itemid` から key に解決して書き出す（export→diff で差分なしの往復が成立すること）。
- export のトリガーは **所有者がテンプレートのもののみ** を対象とする（ホスト上のトリガー＝テンプレートからの継承分・ホスト直下定義は書き出さない。§1 非目的「ホスト直下への個別アイテム/トリガー定義」と整合）。Web監視シナリオも **テンプレートからの継承分（templateid≠0）は export 対象外**（ホスト直下に定義されたシナリオは対象）。
- Zabbix上は同一テンプレート内に**同名トリガー**（expressionが異なる）が存在しうるが、本ツールの一意キー `(template_name, trigger_name)` では表現できないため、export では **2つ目以降の同名トリガーをスキップし、スキップした一覧を stderr に警告として出力する**（Zabbix標準テンプレートで実在。本ツールで管理する定義はトリガー名を一意にすること、と README に明記）。
- `Triggers.dependencies_json` の依存先は**同一テンプレート内のトリガーのみサポート**する（v1制約。他テンプレートのトリガーへの依存は非対応と README に明記する）。
- `Hosts.groups` に存在しないグループ名があれば自動作成対象として差分に含める（HostGroupsシートへの記載は不要）。`Templates.groups` も同様（テンプレートグループとして作成。§4-3の注記参照）。
- `WebSteps` に operation 列はない（シナリオ単位で管理。stepはシナリオの一部として比較する）。
- 一意キー: HostGroups=name、Hosts=host、Templates=template_name、Items=(template_name,key)、Triggers=(template_name,trigger_name)、WebScenarios=(host_or_template,name)、WebSteps=(host_or_template,scenario_name,no)。Excel内の重複はバリデーションエラー。

### 4-3. 公開関数のシグネチャ

- `api.ZabbixApi(url: str, token: str, transport: Callable | None = None)` — transport はテスト差し替え用（省略時requests）。
  - `.call(method: str, params: dict | list) -> Any` — `*.delete` 系はZabbixのワイヤ仕様どおりID配列（list）を渡す。raise: `ZabbixApiError`（APIがerror応答）、`ZabbixConnectionError`（接続不能・タイムアウト超過）
  - `.version() -> tuple[int, int]` — `apiinfo.version` の結果をキャッシュ
- `excel_io.load_workbook_config(path: Path) -> DesiredConfig` — raise: `ExcelFormatError`（シート欠落・ヘッダー不一致）
- `excel_io.write_template(path: Path) -> None`（init用）
- `validator.validate(cfg: DesiredConfig) -> list[ValidationError]` — 全件収集して返す（最初の1件で止めない）。Excel内で完結する検証のみを担当し、**Zabbix側との突合が必要な参照確認（template_name等がZabbixにも無い）は `differ.build_plan` が行い、未解決なら `DiffError(errors: list[str])` を送出する**。cli は validator エラーと同形式・exit code 2 で表示する
- `differ.build_plan(cfg: DesiredConfig, api: ZabbixApi) -> DiffPlan` — DiffPlan は `actions: list[Action]`。`Action = (op: create|update|delete, kind: hostgroup|host|template|item|trigger|webscenario, name: str, changes: dict[field, (old, new)] | None)`。テンプレートグループも kind は `hostgroup` とし、どちらのAPIを叩くかは実装内部の付帯情報で区別してよい（表示上の区別は不要）
- `differ.format_plan(plan: DiffPlan, as_json: bool) -> str`
- `applier.apply_plan(plan: DiffPlan, api: ZabbixApi) -> ApplyResult` — `ApplyResult = (succeeded: list[Action], failed: list[(Action, str)])`
- `exporter.export_to_excel(api: ZabbixApi, path: Path, host_filter: str | None) -> None`

### 4-4. 外部API / 外部システム

| 対象 | エンドポイント/コマンド | 認証方式 | レート制限 |
|---|---|---|---|
| Zabbix API | `{ZABBIX_URL}/api_jsonrpc.php`（JSON-RPC 2.0, POST） | APIトークン。6.4以上: `Authorization: Bearer` ヘッダー / 6.0〜6.2: リクエストボディ `auth` フィールド。`apiinfo.version`（認証不要）で判定して切り替える | なし（直列呼び出しのみ） |

使用メソッド: `apiinfo.version`, `hostgroup.get/create/delete`, `templategroup.get/create/delete`（6.2以上。6.0はテンプレートも `hostgroup` を使う。version()で分岐）, `host.get/create/update/delete`, `template.get/create/update/delete`, `item.get/create/update/delete`, `trigger.get/create/update/delete`, `httptest.get/create/update/delete`, `usermacro.get`。
- `host.get` は `selectParentTemplates, selectGroups(6.2以上はselectHostGroups), selectInterfaces, selectMacros, selectTags` を併用し呼び出し回数を抑える。
- `trigger.get` は **`expandExpression: true` と `selectHosts: ["host"]` を必ず指定する**。生のexpressionは縮約形（例 `{36082}=0`）で返るため比較に使えず、hostsが無いと既存トリガーをテンプレートに紐付けられない（Zabbix 7.0.28実機で確認済み）。expression比較は展開済みの式同士を空白正規化（連続空白を1つに）して行う。exporter も展開済みの式を書き出す。
- `httptest.get` は **`selectHosts: ["host"]` を必ず指定する**（所有ホスト/テンプレート名の解決に必要）。
- **update系のペイロードには create 専用パラメータを含めない**。実機確認済みの例: `item.update` に `hostid` を渡すと `unexpected parameter "hostid"` エラー。`hostid` は `item.create` / `httptest.create` のみ。
- 空欄セル（管理対象外の項目）は **APIペイロードからキーごと省略する**（`null` を送らない。実機確認済みの例: WebSteps の `posts` に null → `a character string is expected` エラー）。WebSteps の `follow_redirects` / `no` は数値（0/1, int）で送る。
- **適用順序（固定）**: create/update は hostgroup(templategroup) → template → item → trigger → host → webscenario の順、delete はその逆順で実行する。ホストは `templates` 列で新規テンプレートを参照しうるため、必ずテンプレートより後に作成する。

## 5. エラーハンドリング方針

| 事象 | 検知方法 | 挙動 | リトライ | exit code / ログレベル |
|---|---|---|---|---|
| URL/トークン未設定 | 起動時チェック | 設定方法（.env例）をstderrに出力し終了 | しない | 2 / ERROR |
| 認証失敗 | API error `Not authorized`等 | トークン再発行手順を出力し終了 | しない | 2 / ERROR |
| Zabbixバージョン < 6.0 | `apiinfo.version` | 非対応と明示し終了 | しない | 2 / ERROR |
| 接続不能・タイムアウト | requests例外 / 30s超過 | 指数バックオフ（1,2,4秒）後も失敗なら終了 | 3回 | 1 / WARN→ERROR |
| HTTP 5xx | ステータスコード | 同上 | 3回 | 1 / WARN→ERROR |
| Excelシート欠落・ヘッダー不一致 | excel_io | シート名・列名を明示して終了 | しない | 2 / ERROR |
| 入力不正（enum外の値、必須列空欄、Excel内キー重複、operation不正値、参照先不在=Itemsのtemplate_nameがTemplatesにもZabbixにも無い、master_key不在、WebStepsの親シナリオ不在、JSON列のパース失敗） | validator | **全件**を「シート名/行番号/列名/内容」形式で列挙して終了。diff/applyに進まない | しない | 2 / ERROR |
| diffで差分ゼロ | differ | 「変更なし」と表示し正常終了 | - | 0 / INFO |
| apply中の個別APIエラー | API error応答 | 該当Actionを失敗記録し、**それに依存しない**残りは続行。依存する後続（例: 失敗したテンプレートのアイテム）はスキップ扱いで失敗に計上。最後に成功/失敗/スキップの集計表を表示 | しない | 1 / ERROR（1件でも失敗があれば） |
| apply確認プロンプトで n 入力 | cli | 何も変更せず終了 | - | 0 / INFO |
| 削除対象が他から参照されている（例: 他ホストにリンク中のテンプレート削除でAPIエラー） | API error応答 | 部分失敗として扱い、エラーメッセージに参照元を含めて表示 | しない | 1 / ERROR |

## 6. 冪等性・再実行

- 宣言的動作: Excel記載の行が「あるべき状態」。同じExcelで2回 apply すると2回目は「変更なし」になること（受け入れ基準に含む）。
- `operation=delete` の行は、対象が既に存在しなければ差分なし（no-op）として扱う。**参照先（template_name / host_or_template / master_key 等）の存在チェックは delete 行には適用しない**（親ごと削除済みの行が残っていても再実行がエラーにならないこと。削除→同一ブック再実行、の運用を保証する）。
- Excelに書かれていないZabbix上のオブジェクトには一切触れない（削除は明示 `delete` のみ。全量同期はしない）。
- 空欄セルは比較対象外のため、Zabbix側でその項目だけ手動変更されていても差分に出ない（仕様として明記）。
- **テキスト比較は改行コードを `\n` に正規化し、前後の空白・改行を除いて行う**（Zabbix APIは `\r\n` や先頭改行を含む値を返しうるが、Excelセルは読み込み時に前後空白を除去するため、意味に影響しないこれらの差だけで偽更新を出さない）。export の書き出しも `\n` に正規化する（`\r` はxlsxセルに安全に格納できない）。
- Zabbix上に同名トリガーが同一テンプレート内に複数ある場合、diff の既存判定は **最初の1件のみを対象とする**（export のスキップ規則と同じ側を採用し、export→diff の往復で偽差分を出さない）。
- 中断からの再開: stateファイルなし。再実行すれば残差分だけが検出される（宣言的なので再開処理は不要）。
- diff→apply の間に外部で状態が変わった場合: apply は内部で差分を再計算してから実行する（diffの結果を使い回さない）。

## 7. ログ・可観測性

- フォーマット: plain text（人間向け・日本語）。`--json` 指定時のdiff出力のみJSON。
- 出力先: stdout（diff・集計）/ stderr（WARN以上）。加えて apply 実行時は `logs/apply_YYYYMMDD_HHMMSS.log` に同内容＋各API呼び出し（method・対象名・結果）を記録。
- マスク対象: APIトークン（ログ・例外メッセージ・デバッグ出力のいずれにも出さない。URLにトークンが含まれる場合も伏せ字化）。

## 8. secrets 管理

- `ZABBIX_TOKEN` は環境変数または `.env` のみ。Excel・コード・ログへの記載禁止。
- `.env.example` にはダミー値のみ（`ZABBIX_TOKEN=xxxxxxxx` 等）。`.gitignore` に `.env` と `logs/` を含める。

## 9. テスト観点

### 正常系
- init → 生成xlsxを load_workbook_config で読み戻せる（往復）
- ホスト新規作成: Hosts 1行 → plan に hostgroup.create（未存在グループ）+ host.create が依存順で並ぶ
- ホスト更新: ip変更のみ → changes に (old,new) が1項目だけ入る
- テンプレート一式: Templates+Items+Triggers → template→item→trigger の順で create
- delete: operation=delete のホスト → host.delete。存在しない場合 no-op
- Web監視: シナリオ＋ステップ2行 → httptest.create のstepsが no 順
- 空欄セルの不比較: Zabbix側 description が異なっても空欄列なら差分なし
- 冪等: 同一状態で build_plan → actions 空
- export: FakeZabbixApi の応答 → xlsx に全シート出力され、それを diff すると差分なし
- 6.0系/6.4以上での auth 方式切り替え（ボディauth / Bearerヘッダー）

### 異常系（§5の各行につき最低1ケース）
- トークン未設定 / 認証エラー応答 / バージョン5.4応答 / 接続タイムアウト（transport例外）でのリトライ回数検証 / シート欠落 / ヘッダー不一致 / enum外type / キー重複 / master_key不在 / JSON列パース失敗 / apply部分失敗時の依存スキップと集計 / 確認プロンプト n

### モック方針
- 外部APIは transport 差し替えの FakeZabbixApi（conftest.py）でモック。requestsの実通信テストはしない。
- 実環境検証は docker/docker-compose.yml の Zabbix 7.0 に対して手動シナリオ（§11）で行う。

## 10. 非機能要件

- 性能目標: ホスト500件・アイテム5000行規模のExcelで diff 完了60秒以内（get系はまとめ取りし、行ごとにAPIを呼ばない）。
- タイムアウト: API呼び出し個別30秒。全体タイムアウトなし。
- 並列数: なし（直列）。コスト上限: なし。

## 11. 受け入れ基準（検証コマンド）

- [ ] `pytest tests/ -v` が全パス
- [ ] `python -m zbxexcel init --excel sample.xlsx` でひな型生成され、Excelで開ける
- [ ] docker環境で: ひな型にホスト1・テンプレート1（アイテム2・トリガー1）・Webシナリオ1を記入 → `diff` が create 一覧を表示 → `apply` で反映 → Zabbix UIで確認
- [ ] 直後に再度 `diff` → 「変更なし」
- [ ] Excelでアイテムの delay を変更 → `diff` が update 1件のみ表示 → `apply` → 再diffで変更なし
- [ ] ホスト行を `operation=delete` → `apply` → Zabbixから消えている
- [ ] トークンを誤値にして実行 → exit code 2 と修復手順の表示
- [ ] `ZbxExcel.bas` をxlsmに取り込み、ボタンから diff / apply が起動できる（手動確認）

## 12. 実装者への裁量許可範囲

- 判断を許す範囲: 内部関数の分割・命名、docstring文面、diff表示の整形詳細（列幅等）、テストの追加（削減は不可）
- 判断したら IMPL_NOTES.md に記録すべき範囲: Zabbix APIレスポンスの正規化方法（型変換・デフォルト値の扱い）、dataclassの内部構造、FakeZabbixApiの実装方式
- 必ず確認を戻す範囲: §3構成変更、依存追加、シート列の増減、§5にない例外の扱い、Zabbix APIの仕様がSPECの想定と異なった場合（例: 6.0でtemplategroupが使えない等の版差異が想定と違う）
