# フェーズ⑤ 受け入れ検証 指摘リスト

## 最終結果（2026-07-13）: 合格

指摘12〜14はSonnetが修正、指摘15〜20は差し戻し2回超過のため上位モデルが直接修正
（spec-driven-build のエスカレーション規定）。最終状態:

- pytest **79件 / 0失敗**
- 実機（Zabbix 7.0.28, WSL2 Docker）で受け入れシナリオ全項目合格:
  作成8/8成功（依存順序どおり）→ 再diff「変更なし」→ delay更新1件のみ検出→apply→再diffクリーン
  → host/webscenario削除 → 孤児delete行の再実行no-op → 誤トークンexit 2
  → _Config B1 URLフォールバック → BOM付き.env → **export→diff往復「変更なし」**
  （標準テンプレート約280個・アイテム数千件、export 17s / diff 35s。§10の60s以内を充足）
- 未実施（ユーザーの手動確認が必要）: ZbxExcel.bas のxlsm取込とボタン実行（§11最終項目）

### 差し戻し3回目相当（上位モデル直接修正）: 指摘15〜20

15. value_type=binary(5, 7.0+) が enum に無く export 往復が失敗 → model.py に追加（SPEC §4-2 改訂）
16. 同一テンプレート内の同名トリガーで export の一意キー重複 → 2つ目以降をスキップ+警告（SPEC §4-2 改訂、exporter.py）
17. ホスト所有トリガー（継承分）を export が template_name として書き出し参照エラー → テンプレート所有のみ export（SPEC §4-2 改訂、exporter.py。Web監視の継承分 templateid≠0 も除外）
18. Zabbix側 \r\n と xlsx側 \n の改行差で偽更新が大量発生 → 比較を \n 正規化、書き出しも \n 正規化（SPEC §6 改訂、model.py normalize_newlines / differ.py _text_changed / excel_io.py）
19. Zabbix側の先頭改行・末尾空白（script系itemのparams等）で偽更新 → 比較は前後空白も無視（SPEC §6 改訂、differ.py）
20. differ の同名トリガー既存判定が後勝ちで export のスキップ規則と不整合 → setdefault で最初の1件採用（SPEC §6 改訂、differ.py）

各指摘に回帰テストあり（tests/test_differ.py 指摘15〜20コメント付き、計6件）。

---

## 差し戻し2回目（2026-07-13 実機再検証）

差し戻し1回目の指摘1〜11は全件修正を実機確認済み（apply 8/8成功・再diff「変更なし」・
更新/削除/認証異常系/BOM付き.env/_Config URLフォールバック/イメージタグ、すべてOK）。
再検証で新たに以下3件を発見。SPEC.md は本日再改訂済み（§4-2 enum拡張とexport対象、§6 delete行の参照チェック免除）。

12. **[Major] delete 行が参照先不在で exit 2 になる（no-op になるべき）**
    - 実機手順: ホスト+Webシナリオを delete で apply（成功）→ 同じブックでもう一度 diff →
      `WebScenarios 行2: host_or_template 'host-zbxexcel-01' が … 見つかりません` で exit 2。
    - 原因: differ.py の Items / Triggers / WebScenarios 各セクションで、参照先の解決チェックが
      `op == "delete"` の分岐より前にある。
    - 修正: delete 行は参照チェックをスキップし、「対象が見つからなければ no-op」へ
      （改訂SPEC §6）。3セクションすべて対象。回帰テスト: 「親ごと削除済みの delete 行が
      残ったブックで build_plan → actions 空・エラーなし」。

13. **[Major] ITEM_TYPE_MAP が Zabbix の全アイテムタイプを網羅していない**
    - 実機手順: `export --excel exported.xlsx`（Zabbix 7.0 標準テンプレート込み）→
      `diff --excel exported.xlsx` が「Items 行115 列type: type は必須です」等の大量エラー。
      odbc(11)/ipmi(12)/ssh(13)/telnet(14)/jmx(16)/snmp_trap(17)/browser(22) が
      ITEM_TYPE_NAMES に無く、exporter が type を空欄で書き出すため。
    - 修正: model.py の ITEM_TYPE_MAP に上記7タイプを追加（改訂SPEC §4-2 の enum が正）。

14. **[Major] exporter が dependent アイテムの master_key を解決せず、LLD自動生成分も書き出す**
    - 実機で「Items 行3851 列master_key: type=dependent の場合 master_key は必須です」等が多数。
      exporter.py が `master_key=None` 固定なのが原因。また flags=4（LLD自動生成）の
      アイテム・トリガーも書き出してしまう。
    - 修正（改訂SPEC §4-2）: itemid→key の対応表を作り master_itemid から master_key を解決。
      item.get / trigger.get の応答で flags=4 のものは export 対象外にする
      （API側 filter でも Python 側除外でも可）。
    - 受け入れ条件: 実機で `export → diff` が「変更なし」で完走すること（この確認は
      コーディネーター側で実施する）。

対応後: pytest 全件再実行 + docs/REVIEW.md 更新 + IMPL_NOTES.md 追記。

---

# （完了済み）差し戻し1回目

検証者: Fable5（受け入れ検証担当）/ 検証日: 2026-07-13
検証環境: Zabbix 7.0.28（WSL2 Ubuntu-24.04 の Docker、docker-compose.yml ベース）に対する
§11 実機シナリオ + 全ソースの SPEC 突合。pytest 50/50 パスは確認済み。

**SPEC.md は本日改訂済み**（§3 test_cli.py 追加、§4-1 URL優先順位と.env BOM、§4-2 依存の
同一テンプレート制約、§4-3 DiffError/params型/templategroup表記、§4-4 expandExpression・
selectHosts・update系パラメータ・null禁止・適用順序）。以下の修正は改訂後 SPEC が正。

## Blocker（実機で失敗を確認済み）

1. **適用順序: host が template より先に実行される**
   - differ.py:67-74（KIND_ORDER）で host と template が同順位(1)。actions への追加順が
     Hosts→Templates のため、新規テンプレートを参照する新規ホストの作成が
     「参照先の template 'Tpl Test ZbxExcel' が見つかりません」で失敗し、webscenario も連鎖スキップ。
   - 修正: 改訂SPEC §4-4 の適用順序（hostgroup→template→item→trigger→host→webscenario、
     delete は逆順）に合わせる。

2. **トリガーの既存判定が常に不成立（2回目 apply で "already exists"）**
   - differ.py:127 の trigger.get に `selectHosts` が無く、`tr.get("hosts")` が常に欠落 →
     existing_triggers_by_key が空 → 毎回 create 扱い。実機で
     `Trigger "Ping lost" already exists on "Tpl Test ZbxExcel"` を確認。
   - 修正: `selectHosts: ["host"]` を追加。

3. **トリガー式の比較が縮約形 vs 展開形で恒久不一致**
   - trigger.get の生 expression は `{36082}=0` の縮約形で返る（実機確認）。Excel の
     `last(/Tpl/agent.ping)=0` とは一致し得ない。
   - 修正: differ.py:127 に `expandExpression: True` を追加（改訂SPEC §4-4）。
     exporter.py:108-111 も同様（現状は縮約形をエクスポートしてしまう）。

4. **Web監視シナリオの既存判定が常に不成立**
   - differ.py:637-641: httptest.get に `selectHosts` が無い。さらに
     `ht.get("host") or ht.get("hosts", [{}])[0].get("host") if ht.get("hosts") else None`
     は演算子優先順位により「hosts キーが無ければ常に None」となる。
   - 修正: `selectHosts: ["host"]` を追加し、所有者解決を明示的な if 文に書き直す。

5. **WebSteps の空欄セルが null のまま API に送られる**
   - differ.py:690-702: required/timeout/posts 等が None のまま steps payload に入り、実機で
     `Invalid parameter "/1/steps/1/posts": a character string is expected` を確認。
   - 修正: None の項目はキーごと省略（改訂SPEC §4-4）。`follow_redirects` は bool でなく
     0/1 の int、`no` も int で送る。既存側との比較関数も「省略された項目は比較しない」に合わせる。

6. **item.update に create 専用パラメータ hostid を渡している**
   - applier.py:194-197: 更新時も `payload["hostid"]` を設定し、実機で
     `Invalid parameter "/1": unexpected parameter "hostid"` を確認。
   - 修正: hostid の設定と master_key 解決用の template_id 取得は維持しつつ、
     **update 時は payload に hostid を入れない**。applier.py:268（httptest.update）の
     hostid も同様に update 時は外すこと（同系統の検証のため）。

## Major

7. **_Config シートの zabbix_url が接続に使われていない**
   - excel_io.py:123 で cfg.zabbix_url に読み込むだけで、cli.py:41-60
     （resolve_credentials）が参照していない。
   - 修正: 改訂SPEC §4-1 の優先順位（OS環境変数 > xlsx隣.env > カレント.env > _Config B1）で
     URL のフォールバックに組み込む。resolve_credentials のシグネチャ変更が必要なら
     IMPL_NOTES に記録の上で変更してよい。

## Minor

8. **.env が BOM 付き UTF-8 だと先頭キーを読めない**
   - cli.py:32: `encoding="utf-8"` → `utf-8-sig` に（PowerShell の Set-Content 既定で実害確認）。

9. **docker-compose.yml のイメージタグが存在しない**
   - docker/docker-compose.yml:26,39: `7.0-alpine` は manifest unknown（実機確認）。
     `alpine-7.0-latest` に修正。

10. **VBA がブック未保存のまま CLI を起動する**
    - excel/vba/ZbxExcel.bas:30-49: RunZbxExcelCommand 冒頭で `ThisWorkbook.Save` を
      実行してから Shell を呼ぶ（改訂SPEC §3 注記）。

11. **トリガー依存の旧値比較が他テンプレート跨ぎを想定していない**
    - differ.py:594-601: 依存先 template_name を自トリガーと同一と仮定。改訂SPEC §4-2 で
      「同一テンプレート内のみサポート」と制約化したので、コードコメントと README に明記すれば可
      （動作変更は不要）。

## テスト・ドキュメント要件

- 指摘 1〜7 それぞれに FakeZabbixApi ベースの回帰テストを追加すること。FakeZabbixApi は
  「trigger.get は expandExpression 無しなら縮約形を返す」「selectHosts 指定時のみ hosts を
  含める」「item.update で hostid を受けたらエラーを返す」「steps の null をエラーにする」を
  模擬し、実機の挙動と一致させる。
- tests/test_cli.py を新設（改訂SPEC §3）: トークン未設定 exit 2 / 認証エラー exit 2 /
  確認プロンプト n で無変更終了、を自動化。
- 修正完了後: pytest 全件を再実行し docs/REVIEW.md を更新、裁量判断は IMPL_NOTES.md に追記。
- README: 依存トリガーの同一テンプレート制約、_Config の URL フォールバックを反映。
