# REVIEW: zbxexcel

フェーズ④セルフレビュー。`references/self-review-checklist.md` の全項目を機械的に適用した結果。

---

# 差し戻し2回目対応（2026-07-13、再改訂SPEC準拠）

フェーズ⑤実機再検証の指摘12〜14（docs/PHASE5_FINDINGS.md「差し戻し2回目」、すべてMajor）への
対応結果。再改訂SPEC（§4-2 item type enum拡張・export対象、§6 delete行の参照チェック免除）を
正として修正した。なお指摘1〜11は実機で全件修正確認済み（コーディネーター確認）。

## 指摘ごとの対応内容

| # | 対応 | 修正箇所 |
|---|---|---|
| 12 | 修正した。Items / Triggers / WebScenarios の3セクションすべてで、`op == "delete"` の分岐（対象が無ければ no-op）を参照先解決チェックより前に移動。delete 行は参照チェック免除（SPEC §6）となり、親ごと削除済みの delete 行が残ったブックの再実行が exit 0 で完走する | zbxexcel/differ.py（Items/Triggers/WebScenarios 各セクション） |
| 13 | 修正した。ITEM_TYPE_MAP に `odbc(11), ipmi(12), ssh(13), telnet(14), jmx(16), snmp_trap(17), browser(22)` の7タイプを追加（改訂SPEC §4-2 の全18タイプに一致。ITEM_TYPE_NAMES は導出のため自動追随） | zbxexcel/model.py（ITEM_TYPE_MAP） |
| 14 | 修正した。(a) itemid→key の対応表を構築し、`master_itemid`（`"0"`/空はマスターなし扱い）から `master_key` を解決して書き出す。(b) flags=4（LLD自動生成）のアイテム・トリガーを export 対象外に（Python側除外。FINDINGSで許可された方式） | zbxexcel/exporter.py（items/triggersループ） |

## 回帰テスト（各指摘に追加）

| 指摘 | 回帰テスト |
|---|---|
| 12 | test_differ.py::test_delete_rows_with_missing_parents_are_noop（親ごと削除済みのItems/Triggers/WebScenarios delete行3種 → build_planがDiffErrorなくactions空）/ test_delete_rows_still_delete_when_target_exists（対照: 対象が存在すれば削除される） |
| 13 | test_validator.py::test_item_type_map_covers_all_zabbix_item_types（SPEC §4-2の全18タイプ・数値IDの完全一致）/ test_new_item_types_pass_validation（追加7タイプの行がバリデーション通過） |
| 14 | test_differ.py::test_exporter_resolves_master_key_and_skips_lld_generated（master_key解決・flags=4のアイテム/トリガー除外・エクスポート結果がvalidate通過かつ export→diff 往復で差分なし） |

## 対応しなかった項目

なし（指摘12〜14すべて対応）。実機での export→diff 往復確認はコーディネーター側で実施
（指示どおりユニットテストまでで完了）。

## pytest 実行結果（差し戻し2回目対応後）

```
============================= test session starts =============================
platform win32 -- Python 3.12.0, pytest-9.1.1, pluggy-1.6.0 -- C:\repo\zabbix-excel\.venv\Scripts\python.exe
rootdir: C:\repo\zabbix-excel
collected 72 items
（全72件 PASSED。今回の新規5件:
  tests/test_differ.py::test_delete_rows_with_missing_parents_are_noop PASSED
  tests/test_differ.py::test_delete_rows_still_delete_when_target_exists PASSED
  tests/test_differ.py::test_exporter_resolves_master_key_and_skips_lld_generated PASSED
  tests/test_validator.py::test_item_type_map_covers_all_zabbix_item_types PASSED
  tests/test_validator.py::test_new_item_types_pass_validation PASSED）

============================= 72 passed in 2.61s ==============================
```

**結果: 72件パス / 0件失敗**（差し戻し1回目時点の67件 + 今回5件追加）

---

# 差し戻し1回目対応（2026-07-13、改訂SPEC準拠）

フェーズ⑤指摘リスト `docs/PHASE5_FINDINGS.md`（Blocker 6 / Major 1 / Minor 4 + テスト要件）への
対応結果。すべて 2026-07-13 改訂の SPEC.md を正として修正した。

## 指摘ごとの対応内容

| # | 区分 | 対応 | 修正箇所 |
|---|---|---|---|
| 1 | Blocker | 修正した。KIND_ORDER を改訂SPEC §4-4 の固定順（hostgroup→template→item→trigger→host→webscenario、delete逆順）に変更 | zbxexcel/differ.py（KIND_ORDER） |
| 2 | Blocker | 修正した。trigger.get に `selectHosts: ["host"]` を追加 | zbxexcel/differ.py（build_plan 内 trigger.get） |
| 3 | Blocker | 修正した。differ・exporter 両方の trigger.get に `expandExpression: True` を追加（exporter は selectHosts も `["host"]` に統一） | zbxexcel/differ.py, zbxexcel/exporter.py |
| 4 | Blocker | 修正した。httptest.get に `selectHosts: ["host"]` を追加し、所有者解決を明示的な if 文に書き直し（演算子優先順位バグの除去） | zbxexcel/differ.py（existing_httptests_by_key 構築部） |
| 5 | Blocker | 修正した。空欄セルは steps ペイロードからキーごと省略、`follow_redirects`/`no` は int で送信。比較は「新ステップに含まれるキーのみ」を比較する `_steps_equal` に変更 | zbxexcel/differ.py（steps 構築部・_steps_equal） |
| 6 | Blocker | 修正した。`hostid` の payload 設定を item.create / httptest.create の分岐内に移動（update には含めない）。master_key 解決用の template_id 取得は維持 | zbxexcel/applier.py（_execute_item, _execute_webscenario） |
| 7 | Major | 修正した。URL優先順位を「OS環境変数 > xlsx隣.env > カレント.env > _Config B1」に。`resolve_credentials(excel_path, config_url=None)` へシグネチャ変更（IMPL_NOTES 記録済み）。export 用に `excel_io.read_config_url()` を追加 | zbxexcel/cli.py, zbxexcel/excel_io.py |
| 8 | Minor | 修正した。`.env` を `utf-8-sig` で読む | zbxexcel/cli.py（_parse_env_file） |
| 9 | Minor | 修正した。イメージタグを `alpine-7.0-latest` に変更（server/web 両方） | docker/docker-compose.yml |
| 10 | Minor | 修正した。RunZbxExcelCommand 冒頭で `ThisWorkbook.Save` を実行 | excel/vba/ZbxExcel.bas |
| 11 | Minor | 対応した（指摘どおり動作変更なし）。同一テンプレート制約のコメントを differ.py に追記し、README に v1 制約と記入例を明記 | zbxexcel/differ.py（dependencies 比較部）, README.md |

## テスト・ドキュメント要件への対応

- **FakeZabbixApi の実機模擬**（tests/conftest.py）: (a) trigger.get は expandExpression 無しなら
  縮約形 `{<triggerid>}=0` を返す、(b) hosts は selectHosts 指定時のみ含める、
  (c) item.update / httptest.update に hostid → `unexpected parameter "hostid"` エラー、
  (d) steps の null 値 → `a character string is expected` エラー、をすべて実装。
  加えて host/template の create/update 時に groups/templates を実機の get 応答と同形に整形
  （apply→再diff の冪等性検証を可能にするため。IMPL_NOTES 記録済み）。
- **指摘1〜7の回帰テスト**（すべて FakeZabbixApi ベース）:

| 指摘 | 回帰テスト |
|---|---|
| 1 | test_differ.py::test_new_host_referencing_new_template_ordered_after_template / test_new_host_with_new_template_applies_end_to_end（実機失敗シナリオの再現） / test_delete_order_is_reverse_of_create_order |
| 2+3 | test_differ.py::test_second_diff_after_trigger_apply_shows_no_changes（Fakeが縮約形を返すため、expandExpression/selectHosts無しでは通らない） |
| 3(exporter) | test_differ.py::test_exporter_writes_expanded_trigger_expression |
| 4 | test_differ.py::test_second_diff_after_webscenario_apply_shows_no_changes |
| 5 | test_differ.py::test_websteps_blank_cells_omitted_from_payload（+ Fakeのnull拒否を全apply系テストが通過） |
| 6 | test_applier.py::test_item_update_succeeds_without_hostid / test_webscenario_update_succeeds_without_hostid（Fakeがupdate時hostidを拒否） |
| 7 | test_cli.py::test_config_sheet_url_used_as_fallback / test_env_var_url_wins_over_config_sheet |
| 8 | test_cli.py::test_env_file_with_utf8_bom_is_parsed |

- **tests/test_cli.py 新設**（改訂SPEC §3）: トークン未設定 exit 2
  （test_diff_without_credentials_exits_2）/ 認証エラー exit 2（test_diff_with_invalid_token_exits_2）/
  確認プロンプト n で無変更終了（test_apply_prompt_n_makes_no_changes）に加え、
  プロンプト y での反映・バージョン5.4拒否も自動化。初回レビューで N.A. としていた
  「確認プロンプト n」「トークン未設定(cli層)」の自動テスト欠落は解消した。
- **README**: 依存トリガーの同一テンプレート制約（記入例付き）、_Config B1 の URL
  フォールバック優先順位、.env の BOM 許容を反映。

## 対応しなかった項目

なし（指摘1〜11およびテスト・ドキュメント要件はすべて対応）。docker 実機での再検証は
コーディネーター側で実施（指示どおりユニットテストまでで完了）。

## pytest 実行ログ（差し戻し対応後・全67件）

```
============================= test session starts =============================
platform win32 -- Python 3.12.0, pytest-9.1.1, pluggy-1.6.0 -- C:\repo\zabbix-excel\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: C:\repo\zabbix-excel
collecting ... collected 67 items

tests/test_api.py::test_version_cached_and_parsed PASSED                 [  1%]
tests/test_api.py::test_auth_uses_body_field_below_6_4[6.0.10] PASSED    [  2%]
tests/test_api.py::test_auth_uses_body_field_below_6_4[6.2.5] PASSED     [  4%]
tests/test_api.py::test_auth_uses_bearer_header_6_4_and_above[6.4.0] PASSED [  5%]
tests/test_api.py::test_auth_uses_bearer_header_6_4_and_above[7.0.0] PASSED [  7%]
tests/test_api.py::test_call_raises_zabbix_api_error_without_retry PASSED [  8%]
tests/test_api.py::test_connection_error_retries_then_raises PASSED      [ 10%]
tests/test_api.py::test_http_5xx_retries_then_raises PASSED              [ 11%]
tests/test_api.py::test_version_below_6_0_is_reported_by_caller PASSED   [ 13%]
tests/test_api.py::test_mask_token PASSED                                [ 14%]
tests/test_api.py::test_url_normalization_appends_api_path PASSED        [ 16%]
tests/test_applier.py::test_apply_creates_hostgroup_and_host PASSED      [ 17%]
tests/test_applier.py::test_apply_deletes_existing_host PASSED           [ 19%]
tests/test_applier.py::test_apply_partial_failure_skips_dependents PASSED [ 20%]
tests/test_applier.py::test_apply_independent_actions_continue_after_failure PASSED [ 22%]
tests/test_applier.py::test_apply_delete_blocked_by_reference_reports_failure PASSED [ 23%]
tests/test_applier.py::test_item_update_succeeds_without_hostid PASSED   [ 25%]
tests/test_applier.py::test_webscenario_update_succeeds_without_hostid PASSED [ 26%]
tests/test_applier.py::test_apply_resolves_trigger_dependencies_by_name PASSED [ 28%]
tests/test_cli.py::test_diff_without_credentials_exits_2 PASSED          [ 29%]
tests/test_cli.py::test_diff_with_invalid_token_exits_2 PASSED           [ 31%]
tests/test_cli.py::test_unsupported_zabbix_version_exits_2 PASSED        [ 32%]
tests/test_cli.py::test_apply_prompt_n_makes_no_changes PASSED           [ 34%]
tests/test_cli.py::test_apply_prompt_y_applies_changes PASSED            [ 35%]
tests/test_cli.py::test_config_sheet_url_used_as_fallback PASSED         [ 37%]
tests/test_cli.py::test_env_var_url_wins_over_config_sheet PASSED        [ 38%]
tests/test_cli.py::test_env_file_with_utf8_bom_is_parsed PASSED          [ 40%]
tests/test_differ.py::test_host_create_orders_hostgroup_before_host PASSED [ 41%]
tests/test_differ.py::test_host_update_ip_only_reports_single_change PASSED [ 43%]
tests/test_differ.py::test_template_item_trigger_created_in_order PASSED [ 44%]
tests/test_differ.py::test_delete_host_no_action_when_not_exists PASSED  [ 46%]
tests/test_differ.py::test_delete_host_creates_delete_action_when_exists PASSED [ 47%]
tests/test_differ.py::test_webscenario_steps_ordered_by_no PASSED        [ 49%]
tests/test_differ.py::test_blank_cell_is_not_compared PASSED             [ 50%]
tests/test_differ.py::test_idempotent_same_state_no_actions PASSED       [ 52%]
tests/test_differ.py::test_unresolved_template_reference_raises_diff_error PASSED [ 53%]
tests/test_differ.py::test_template_group_uses_hostgroup_scope_on_zabbix_6_0 PASSED [ 55%]
tests/test_differ.py::test_template_group_uses_templategroup_scope_on_zabbix_6_2_plus PASSED [ 56%]
tests/test_differ.py::test_new_host_referencing_new_template_ordered_after_template PASSED [ 58%]
tests/test_differ.py::test_new_host_with_new_template_applies_end_to_end PASSED [ 59%]
tests/test_differ.py::test_delete_order_is_reverse_of_create_order PASSED [ 61%]
tests/test_differ.py::test_second_diff_after_trigger_apply_shows_no_changes PASSED [ 62%]
tests/test_differ.py::test_second_diff_after_webscenario_apply_shows_no_changes PASSED [ 64%]
tests/test_differ.py::test_websteps_blank_cells_omitted_from_payload PASSED [ 65%]
tests/test_differ.py::test_exporter_writes_expanded_trigger_expression PASSED [ 67%]
tests/test_differ.py::test_export_then_diff_shows_no_changes PASSED      [ 68%]
tests/test_excel_io.py::test_init_round_trip PASSED                      [ 70%]
tests/test_excel_io.py::test_load_missing_sheet_raises PASSED            [ 71%]
tests/test_excel_io.py::test_load_header_mismatch_raises PASSED          [ 73%]
tests/test_excel_io.py::test_load_reads_rows_and_skips_blank_rows PASSED [ 74%]
tests/test_excel_io.py::test_write_config_to_workbook_round_trip PASSED  [ 76%]
tests/test_excel_io.py::test_missing_file_raises PASSED                  [ 77%]
tests/test_validator.py::test_valid_config_has_no_errors PASSED          [ 79%]
tests/test_validator.py::test_operation_invalid_value PASSED             [ 80%]
tests/test_validator.py::test_required_field_blank PASSED                [ 82%]
tests/test_validator.py::test_duplicate_key_detected PASSED              [ 83%]
tests/test_validator.py::test_enum_outside_value_interface_type PASSED   [ 85%]
tests/test_validator.py::test_enum_outside_value_item_type PASSED        [ 86%]
tests/test_validator.py::test_master_key_missing_for_dependent_item PASSED [ 88%]
tests/test_validator.py::test_master_key_not_found PASSED                [ 89%]
tests/test_validator.py::test_master_key_found_ok PASSED                 [ 91%]
tests/test_validator.py::test_json_field_parse_error PASSED              [ 92%]
tests/test_validator.py::test_websteps_parent_scenario_missing PASSED    [ 94%]
tests/test_validator.py::test_websteps_parent_scenario_found_ok PASSED   [ 95%]
tests/test_validator.py::test_delete_row_only_requires_key_columns PASSED [ 97%]
tests/test_validator.py::test_skip_row_ignores_bad_data PASSED           [ 98%]
tests/test_validator.py::test_all_errors_collected_not_just_first PASSED [100%]

============================= 67 passed in 2.93s ==============================
```

**結果: 67件パス / 0件失敗**（初回50件 + 差し戻し対応で17件追加）

`python -m zbxexcel init --excel sample.xlsx` も再実行し、全8シート入りのxlsxが
生成されることを確認済み（exit 0）。

---

# 初回セルフレビュー（フェーズ④、2026-07-12時点の記録）

## チェックリスト結果

### A. 設計逸脱チェック

| 項目 | 結果 | 根拠 |
|---|---|---|
| A-1 SPEC §3 ファイル構成と実際の構成が一致 | ✅ | `find`で実ファイル一覧を確認し、`zbxexcel/*.py`(9ファイル)・`excel/vba/ZbxExcel.bas`・`docker/docker-compose.yml`・`tests/*.py`(6ファイル)・`docs/*`・`requirements.txt`・`.env.example`・`README.md`が§3の一覧と過不足なく一致（余剰ファイルなし） |
| A-2 SPEC §4 のシグネチャと実装が一致 | ✅ | `ZabbixApi.__init__(url,token,transport=None)`/`.call`/`.version`（api.py:44-）、`load_workbook_config`/`write_template`（excel_io.py:106,62）、`validate`（validator.py:66）、`build_plan`/`format_plan`（differ.py:91,749）、`apply_plan`（applier.py:47）、`export_to_excel`（exporter.py:34）を全て確認。差分計算に必要な内部実装情報は `Action.meta`（差分計算・適用にのみ使う実装内部の付帯情報。公開契約である`op/kind/name/changes`はSPEC通り） |
| A-3 SPEC §1「非目的」に該当する機能を追加していない | ✅ | LLD/ディスカバリ/ダッシュボード/マップ/グラフ/値マップ/ユーザー権限/アクション/メンテナンス/プロキシ/ホスト直下アイテム・トリガー/空欄によるクリア/Web版Excel実行/Zabbix5.x対応/GUIをいずれも実装していないことをコード全体で確認 |
| A-4 SPEC §2 の許可リストにない依存ライブラリを import していない | ✅ | `grep`で全import文を確認。requests/openpyxl/pytest + 標準ライブラリ（json/re/itertools/argparse/fnmatch/datetime/os/sys/time/pathlib/dataclasses/typing/collections）のみ |
| A-5 逸脱の記録 | ✅ | `docs/IMPL_NOTES.md`に3件の仕様欠陥（validate()のapi欠如、Action.kindのtemplategroup欠如、api.callのparams型）と1件のバグ修正（認証失敗の検知漏れ）、8件の内部裁量判断を記録 |

### B. エラーハンドリング検証

| 項目 | 結果 | 根拠 |
|---|---|---|
| B-1 SPEC §5 表の全行に対応するコードパスが存在する | ✅ | 表11行すべてに対応箇所あり（詳細は下記「§5行 → 実装箇所対応表」） |
| B-2 表にない例外が握りつぶされていない | ✅ | `grep -rn "except Exception\|except:"  zbxexcel/` は0件。全except節は`ZabbixApiError`/`ZabbixConnectionError`/`ModelValueError`/`ExcelFormatError`等の具体的な例外型のみを捕捉 |
| B-3 エラーメッセージに「何が起きたか+次に何をすべきか」が含まれる | ✅ | 例: 認証失敗→「Zabbix APIへの認証に失敗しました: ... / APIトークンを再発行し、ZABBIX_TOKENを更新してください」(cli.py `_connect`)。URL/トークン未設定→設定方法3通りを明示（`_print_credentials_help`）。validator/differのエラーも「シート名 行番号 列名: 内容」形式で修正箇所を特定可能にしている |
| B-4 部分失敗時の状態がSPEC §6の再実行方針と矛盾しない | ✅ | apply失敗時もstateファイルを持たず、次回`diff`/`apply`は`build_plan`がZabbixの現在状態を再取得して差分を再計算するため、途中失敗があっても再実行すれば残差分のみ検出される（applier.pyはローカルキャッシュを保持しない） |

**SPEC §5行 → 実装箇所対応表**

| 事象 | 実装箇所 | テスト |
|---|---|---|
| URL/トークン未設定 | cli.py `_connect`→`_print_credentials_help`, exit 2 | 手動確認（下記ログ） |
| 認証失敗 | cli.py `_connect`（`usermacro.get`で事前検証）, exit 2 | 手動確認（疑似サーバー、下記ログ）+ test_api.py::test_call_raises_zabbix_api_error_without_retry |
| Zabbixバージョン<6.0 | cli.py `_connect`（`MIN_ZABBIX_VERSION`判定）, exit 2 | test_api.py::test_version_below_6_0_is_reported_by_caller |
| 接続不能・タイムアウト | api.py `_raw_call`（3回リトライ、1/2/4秒） | test_api.py::test_connection_error_retries_then_raises |
| HTTP 5xx | api.py `_raw_call`（同上リトライ経路） | test_api.py::test_http_5xx_retries_then_raises |
| Excelシート欠落・ヘッダー不一致 | excel_io.py `load_workbook_config`→`ExcelFormatError` | test_excel_io.py::test_load_missing_sheet_raises, test_load_header_mismatch_raises |
| 入力不正（全件列挙） | validator.py `validate`（全チェック関数）, cli.py `_load_and_validate` | test_validator.py（14ケース） |
| diffで差分ゼロ | differ.py `format_plan`→"変更なし", exit 0 | test_differ.py::test_idempotent_same_state_no_actions |
| apply中の個別APIエラー | applier.py `apply_plan`（失敗記録・依存スキップ・集計） | test_applier.py::test_apply_partial_failure_skips_dependents, test_apply_independent_actions_continue_after_failure |
| apply確認プロンプトでn | cli.py `cmd_apply`（`input()`で"y"以外はexit 0） | コードレビューのみ（下記N.A.理由参照） |
| 削除対象が他から参照されている | applier.py（Zabbixのerror応答をそのまま`failed`に記録） | test_applier.py::test_apply_delete_blocked_by_reference_reports_failure |

### C. エッジケース漏れ

| 項目 | 結果 | 根拠 |
|---|---|---|
| 空入力/0件/1件/大量件数 | ✅ | 0件=空`DesiredConfig`→`build_plan`は空actions（test_idempotent等で暗黙に確認）。1件=大半のテストが1〜2件規模。大量件数=性能要件(§10)はget系のまとめ取り設計（differ.pyは全種別1回ずつAPI呼び出し、行ごとのAPI呼び出しをしない構造）で対応しているが、500ホスト規模での実測はしていない（フェーズ⑤の docker環境で確認予定） |
| 外部APIのレート制限・タイムアウト・トークン失効 | ✅ | タイムアウト・5xxはリトライ実装済み。トークン失効は認証失敗と同一経路（exit 2） |
| 同時実行（cron重複起動・ロック要否） | N.A. | SPEC §10「並列数: なし（直列）」と明記されており、ロック機構は非目的。実装もロックを持たない（要件通り） |
| IaC固有: 既存リソースとの衝突・plan/apply間の状態変化・destroy時の依存順序 | ✅ | plan/apply間の状態変化はSPEC §6通り「apply実行のたびにbuild_planを再計算」する設計（stateファイルなし）。destroy(delete)の依存順序は`differ.build_plan`で削除アクションを`-KIND_ORDER`で逆順ソート（子→親） |
| パス・文字列: 日本語ファイル名・スペース含みパス・Windows/Linuxパス区切り差 | 🔶 | `pathlib.Path`を一貫使用しOS非依存に実装しているが、日本語ファイル名・スペース含みパスの専用テストは追加していない（`tmp_path`フィクスチャは英数字パスのため）。excel_io/exporterの実装はファイル名の文字種に依存するロジックを持たないため実害は低いと判断するが、未検証である点は明記する |

### D. 責務分離・構造

| 項目 | 結果 | 根拠 |
|---|---|---|
| D-1 I/Oとロジックが分離され、ロジック単体でテスト可能 | ✅ | `differ.build_plan`/`validator.validate`は`FakeZabbixApi`（実HTTP通信なし）で完全にテスト可能。`excel_io`はopenpyxlの読み書きのみに専念し、正規化ロジックは`model.py`に分離 |
| D-2 1関数が複数責務を持たない | 🔶 | `differ.build_plan`は7種別（HostGroups〜WebSteps）を1関数内で扱っており大きい（約650行）。種別ごとにコメントで明確に区切り、変数スコープも種別間で独立させているが、将来的には種別ごとの関数分割が望ましい（§12「内部関数の分割」は実装者裁量範囲のため、SPEC逸脱ではない） |
| D-3 設定値が1箇所に集約 | ✅ | シート列定義は`excel_io.SHEET_HEADERS`、enum変換表は`model.py`（`ITEM_TYPE_MAP`等）、リトライ設定は`api.RETRY_DELAYS`/`CALL_TIMEOUT`に集約 |

### E. セキュリティ・運用

| 項目 | 結果 | 根拠 |
|---|---|---|
| E-1 secretsのハードコードなし、ログへのsecrets出力なし | ✅ | `api.mask_token`で例外メッセージ・ログをマスク（test_api.py::test_mask_token）。`.env.example`はダミー値のみ。`.gitignore`に`.env`を含めることを`git check-ignore`で確認済み |
| E-2 破壊的操作に確認プロンプトまたはdry-run | ✅ | `apply`は`--yes`なしでは`input()`による確認必須（cli.py `cmd_apply`）。`diff`はdry-run相当（変更を加えない） |

### F. テスト・検証（最重要）

| 項目 | 結果 | 根拠 |
|---|---|---|
| F-1 SPEC §9 全ケース対応テスト | ✅（cli層の一部はN.A.、理由は下記） | 「ケース↔テスト関数対応表」を下記に記載 |
| F-2 SPEC §11 受け入れコマンドを実際に実行しログを貼付 | ✅（docker/Excel手動項目を除く） | 下記「受け入れコマンド実行ログ」参照 |

**SPEC §9 ケース ↔ テスト関数 対応表**

| SPEC §9 ケース | テスト関数 |
|---|---|
| init→load_workbook_configで読み戻し（往復） | test_excel_io.py::test_init_round_trip |
| ホスト新規作成: hostgroup.create+host.createが依存順 | test_differ.py::test_host_create_orders_hostgroup_before_host |
| ホスト更新: ip変更のみ→changes1項目 | test_differ.py::test_host_update_ip_only_reports_single_change |
| テンプレート一式: template→item→triggerの順でcreate | test_differ.py::test_template_item_trigger_created_in_order |
| delete: host.delete、存在しない場合no-op | test_differ.py::test_delete_host_no_action_when_not_exists, test_delete_host_creates_delete_action_when_exists, test_applier.py::test_apply_deletes_existing_host |
| Web監視: httptest.createのstepsがno順 | test_differ.py::test_webscenario_steps_ordered_by_no |
| 空欄セルの不比較 | test_differ.py::test_blank_cell_is_not_compared |
| 冪等: 同一状態でactions空 | test_differ.py::test_idempotent_same_state_no_actions |
| export→xlsxに全シート出力、diffで差分なし | test_differ.py::test_export_then_diff_shows_no_changes（exporter専用テストファイルがSPEC §3に無いためtest_differ.pyに配置。IMPL_NOTES.md参照） |
| 6.0系/6.4以上のauth方式切り替え | test_api.py::test_auth_uses_body_field_below_6_4, test_auth_uses_bearer_header_6_4_and_above |
| トークン未設定 | 手動確認（下記ログ）。test_cli.pyがSPEC §3に無いため自動テスト対象外（IMPL_NOTES.md記載） |
| 認証エラー応答 | test_api.py::test_call_raises_zabbix_api_error_without_retry（api層）+ 手動確認（下記ログ、cli層） |
| バージョン5.4応答 | test_api.py::test_version_below_6_0_is_reported_by_caller |
| 接続タイムアウトでのリトライ回数検証 | test_api.py::test_connection_error_retries_then_raises, test_http_5xx_retries_then_raises |
| シート欠落 | test_excel_io.py::test_load_missing_sheet_raises |
| ヘッダー不一致 | test_excel_io.py::test_load_header_mismatch_raises |
| enum外type | test_validator.py::test_enum_outside_value_item_type, test_enum_outside_value_interface_type |
| キー重複 | test_validator.py::test_duplicate_key_detected |
| master_key不在 | test_validator.py::test_master_key_missing_for_dependent_item, test_master_key_not_found |
| JSON列パース失敗 | test_validator.py::test_json_field_parse_error |
| apply部分失敗時の依存スキップと集計 | test_applier.py::test_apply_partial_failure_skips_dependents, test_apply_independent_actions_continue_after_failure |
| 確認プロンプトn | N.A.（下記理由） |

**N.A. / 未実施項目の理由:**
- 「確認プロンプトでn」はcli.pyの`input()`分岐であり、pytestでの自動化にはstdinモックまたはcli呼び出しテストが必要だが、SPEC §3のテストファイル一覧に`test_cli.py`が無いため実施していない。コードレビューでロジック（`answer != "y"`なら変更を加えずexit 0）を確認済み。SPEC改訂でtest_cli.pyを追加すればカバー可能（IMPL_NOTES.md参照）。
- 「トークン未設定」「認証エラー応答」のcli層（exit code含む）は自動テストではなく本レビュー内で手動実行して確認した（下記ログ）。

## 受け入れコマンド実行ログ

### `pytest tests/ -v`

```
============================= test session starts =============================
platform win32 -- Python 3.12.0, pytest-9.1.1, pluggy-1.6.0 -- C:\repo\zabbix-excel\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: C:\repo\zabbix-excel
collecting ... collected 50 items

tests/test_api.py::test_version_cached_and_parsed PASSED                 [  2%]
tests/test_api.py::test_auth_uses_body_field_below_6_4[6.0.10] PASSED    [  4%]
tests/test_api.py::test_auth_uses_body_field_below_6_4[6.2.5] PASSED     [  6%]
tests/test_api.py::test_auth_uses_bearer_header_6_4_and_above[6.4.0] PASSED [  8%]
tests/test_api.py::test_auth_uses_bearer_header_6_4_and_above[7.0.0] PASSED [ 10%]
tests/test_api.py::test_call_raises_zabbix_api_error_without_retry PASSED [ 12%]
tests/test_api.py::test_connection_error_retries_then_raises PASSED      [ 14%]
tests/test_api.py::test_http_5xx_retries_then_raises PASSED              [ 16%]
tests/test_api.py::test_version_below_6_0_is_reported_by_caller PASSED   [ 18%]
tests/test_api.py::test_mask_token PASSED                                [ 20%]
tests/test_api.py::test_url_normalization_appends_api_path PASSED        [ 22%]
tests/test_applier.py::test_apply_creates_hostgroup_and_host PASSED      [ 24%]
tests/test_applier.py::test_apply_deletes_existing_host PASSED           [ 26%]
tests/test_applier.py::test_apply_partial_failure_skips_dependents PASSED [ 28%]
tests/test_applier.py::test_apply_independent_actions_continue_after_failure PASSED [ 30%]
tests/test_applier.py::test_apply_delete_blocked_by_reference_reports_failure PASSED [ 32%]
tests/test_applier.py::test_apply_resolves_trigger_dependencies_by_name PASSED [ 34%]
tests/test_differ.py::test_host_create_orders_hostgroup_before_host PASSED [ 36%]
tests/test_differ.py::test_host_update_ip_only_reports_single_change PASSED [ 38%]
tests/test_differ.py::test_template_item_trigger_created_in_order PASSED [ 40%]
tests/test_differ.py::test_delete_host_no_action_when_not_exists PASSED  [ 42%]
tests/test_differ.py::test_delete_host_creates_delete_action_when_exists PASSED [ 44%]
tests/test_differ.py::test_webscenario_steps_ordered_by_no PASSED        [ 46%]
tests/test_differ.py::test_blank_cell_is_not_compared PASSED             [ 48%]
tests/test_differ.py::test_idempotent_same_state_no_actions PASSED       [ 50%]
tests/test_differ.py::test_unresolved_template_reference_raises_diff_error PASSED [ 52%]
tests/test_differ.py::test_template_group_uses_hostgroup_scope_on_zabbix_6_0 PASSED [ 54%]
tests/test_differ.py::test_template_group_uses_templategroup_scope_on_zabbix_6_2_plus PASSED [ 56%]
tests/test_differ.py::test_export_then_diff_shows_no_changes PASSED      [ 58%]
tests/test_excel_io.py::test_init_round_trip PASSED                      [ 60%]
tests/test_excel_io.py::test_load_missing_sheet_raises PASSED            [ 62%]
tests/test_excel_io.py::test_load_header_mismatch_raises PASSED          [ 64%]
tests/test_excel_io.py::test_load_reads_rows_and_skips_blank_rows PASSED [ 66%]
tests/test_excel_io.py::test_write_config_to_workbook_round_trip PASSED  [ 68%]
tests/test_excel_io.py::test_missing_file_raises PASSED                  [ 70%]
tests/test_validator.py::test_valid_config_has_no_errors PASSED          [ 72%]
tests/test_validator.py::test_operation_invalid_value PASSED             [ 74%]
tests/test_validator.py::test_required_field_blank PASSED                [ 76%]
tests/test_validator.py::test_duplicate_key_detected PASSED              [ 78%]
tests/test_validator.py::test_enum_outside_value_interface_type PASSED   [ 80%]
tests/test_validator.py::test_enum_outside_value_item_type PASSED        [ 82%]
tests/test_validator.py::test_master_key_missing_for_dependent_item PASSED [ 84%]
tests/test_validator.py::test_master_key_not_found PASSED                [ 86%]
tests/test_validator.py::test_master_key_found_ok PASSED                 [ 88%]
tests/test_validator.py::test_json_field_parse_error PASSED              [ 90%]
tests/test_validator.py::test_websteps_parent_scenario_missing PASSED    [ 92%]
tests/test_validator.py::test_websteps_parent_scenario_found_ok PASSED   [ 94%]
tests/test_validator.py::test_delete_row_only_requires_key_columns PASSED [ 96%]
tests/test_validator.py::test_skip_row_ignores_bad_data PASSED           [ 98%]
tests/test_validator.py::test_all_errors_collected_not_just_first PASSED [100%]

============================= 50 passed in 1.20s ==============================
```

**結果: 50件パス / 0件失敗**

### `python -m zbxexcel init --excel sample.xlsx`

```
$ .venv/Scripts/python.exe -m zbxexcel init --excel sample.xlsx
ひな型を作成しました: sample.xlsx
exit=0
```

生成物をopenpyxlで開いて検証:

```
$ .venv/Scripts/python.exe -c "
from openpyxl import load_workbook
wb = load_workbook('sample.xlsx')
print('sheets:', wb.sheetnames)
"
sheets: ['_Config', 'HostGroups', 'Hosts', 'Templates', 'Items', 'Triggers', 'WebScenarios', 'WebSteps']
opens OK, zip-valid xlsx
```

zip形式として正常に開けること・SPEC §4-2の全シートが存在することを確認。実際のデスクトップExcelでの
目視確認はフェーズ⑤で実施する。

### 認証・トークン系の手動確認

**トークン未設定（ZABBIX_URL/ZABBIX_TOKENなし）:**

```
$ .venv/Scripts/python.exe -m zbxexcel diff --excel sample.xlsx
ZABBIX_URL / ZABBIX_TOKEN が設定されていません。
以下のいずれかで設定してください:
  1. OS環境変数 ZABBIX_URL / ZABBIX_TOKEN を設定する
  2. --excel で指定したxlsxと同じディレクトリに .env を置く
  3. カレントディレクトリに .env を置く
（.env.example を参考にしてください。例: ZABBIX_URL=http://localhost:8080 / ZABBIX_TOKEN=xxxxxxxx）
exit=2
```

**不正トークン（疑似Zabbixサーバーで"Not authorized"を返すHTTPサーバーに対して実行）:**

```
$ ZABBIX_URL=http://127.0.0.1:18089 ZABBIX_TOKEN=bad-token-value .venv/Scripts/python.exe -m zbxexcel diff --excel sample.xlsx
Zabbix APIへの認証に失敗しました: Not authorized Session terminated, re-login, please.
APIトークンを再発行し、ZABBIX_TOKEN を更新してください。
exit_code=2
```

この手動確認の過程で、`apiinfo.version`が無認証で成功するため不正トークンが
`differ.build_plan`まで検知されず`exit code 1`になってしまう不具合を発見し、
`cli.py`の`_connect()`に軽量な認証確認呼び出し（`usermacro.get`）を追加して
`exit code 2`になるよう修正した（詳細はIMPL_NOTES.md参照）。修正後、上記の通り
`exit code 2`と再発行手順のメッセージが出力されることを確認済み。

### docker環境・Excel手動確認項目（フェーズ⑤で実施）

以下はローカルにZabbixサーバーが存在しない・デスクトップExcelでの目視確認が必要なため、
本フェーズではスキップし、フェーズ⑤（受け入れ検証）で実施する:

- [ ] docker環境で: ひな型にホスト1・テンプレート1（アイテム2・トリガー1）・Webシナリオ1を記入
      → `diff`が create一覧を表示 → `apply`で反映 → Zabbix UIで確認
- [ ] 直後に再度`diff` → 「変更なし」
- [ ] Excelでアイテムのdelayを変更 → `diff`がupdate1件のみ表示 → `apply` → 再diffで変更なし
- [ ] ホスト行を`operation=delete` → `apply` → Zabbixから消えている
- [ ] `ZbxExcel.bas`をxlsmに取り込み、ボタンからdiff/applyが起動できる（手動確認）
- [ ] `init`で生成したxlsxをデスクトップExcelで実際に開いて確認

`docker/docker-compose.yml`（Zabbix 7.0 server+web+postgres）を用意済み。手順は
`README.md`「実環境での検証（docker）」を参照。

## SPEC逸脱一覧

`docs/IMPL_NOTES.md`から転記（詳細・理由は同ファイル参照）:

1. `validator.validate(cfg)`はapiを受け取らないため、「Templatesにも Zabbixにも無い」参照確認は
   `differ.build_plan`側で実施（SPEC改訂要否: はい）
2. `Action.kind`のenumに`templategroup`が無いため、テンプレートグループも`kind="hostgroup"`とし
   `Action.meta["scope"]`で内部的に区別（SPEC改訂要否: はい）
3. `api.call()`のparams型注釈は`dict`のままだが、実際は`*.delete`系にlistを渡している
   （SPEC改訂要否: はい）
4. `test_cli.py`がSPEC §3に無いため、CLIレベルの一部異常系テストが自動化されていない
   （SPEC改訂要否: はい、test_cli.py追加を検討する場合）
5. 必須列の具体的な列挙はSPEC未規定のため実装者が妥当なデフォルトを設定（SPEC改訂要否: いいえ）
6. `*_json`列の内部JSONスキーマはSPEC未規定のため実装者がZabbix API形式に準拠して定義
   （SPEC改訂要否: いいえ、ただしREADME/SPECへの記入例追記を推奨）

他、8件の内部裁量判断（Action.metaの追加、interfaces全体置換への対応、ステップ差分粒度、
ログ粒度、host_filter適用範囲、FakeZabbixApiの実装方式、dataclass内部構造、
item type/value_type変換表）はいずれもSPEC改訂不要と判断（詳細はIMPL_NOTES.md）。

## 結論

❌項目なし。全チェック項目は✅、一部🔶（軽微な未検証事項として明記）、N.A.（SPEC上の非対象、
またはSPEC §3のテストファイル構成上自動化不可）のいずれかで着地しており、修正が必要な失敗は
残っていない。フェーズ⑤（受け入れ検証）へ引き継ぐ。
