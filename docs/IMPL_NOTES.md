# IMPL_NOTES: zbxexcel 実装フェーズの裁量判断・仕様欠陥の記録

形式: `- [判断] 内容 / 理由 / SPEC改訂が必要か(はい・いいえ)`

## 差し戻し2回目（フェーズ⑤指摘12〜14 2026-07-13）対応時の裁量判断

指摘12〜14（docs/PHASE5_FINDINGS.md 差し戻し2回目セクション）はすべて改訂SPEC
（§4-2 enum拡張・export対象、§6 delete行の参照チェック免除）どおりに修正した。裁量判断:

- [判断] 指摘14の flags=4（LLD自動生成）除外は、API側 filter ではなく Python 側の
  除外で実装した（`str(obj.get("flags", "0")) == "4"` をスキップ）
  / 理由: FINDINGS 14 で「API側 filter でも Python 側除外でも可」と許可済み。
  API側 filter にすると FakeZabbixApi にも同等のフィルタ実装が必要になり実機等価性の
  検証範囲が広がるため、応答を受けてから除外する方が単純
  / SPEC改訂不要

- [判断] exporter の master_key 解決で、`master_itemid` が空または `"0"` の場合は
  「マスターなし」として扱う（実機Zabbixは非dependentアイテムに `master_itemid: "0"` を
  返すため） / SPEC改訂不要（APIレスポンス正規化の範囲）

- [判断] itemid→key の対応表は flags=4 のアイテムも含めて構築する（除外は書き出し行の
  判定のみ） / 理由: master が LLD 生成アイテムを指す端ケースでも master_key の解決自体は
  成立させるため / SPEC改訂不要

- [判断] 指摘12の修正で、delete 行の「対象が存在するか」の判定は従来どおり differ が
  取得済みの existing_*_by_key から行う（参照先チェックのみをスキップし、追加のAPI
  呼び出しは発生させない） / SPEC改訂不要

## 差し戻し1回目（フェーズ⑤指摘 2026-07-13）対応時の裁量判断

指摘1〜11（docs/PHASE5_FINDINGS.md）はすべて改訂SPECどおりに修正した。修正中の裁量判断:

- [判断] 指摘7対応で `cli.resolve_credentials` のシグネチャを
  `resolve_credentials(excel_path, config_url=None)` に変更した（`_connect` も同様）
  / 理由: _ConfigシートのURLフォールバック（改訂SPEC §4-1）には呼び出し側で読み込んだ
  ワークブックの値を渡す必要があるため。FINDINGS 7 で「シグネチャ変更が必要なら
  IMPL_NOTES に記録の上で変更してよい」と許可済み / SPEC改訂不要（cliの関数は§4-3の
  公開シグネチャ一覧に含まれない）

- [判断] `export` コマンドの _Config URLフォールバック用に `excel_io.read_config_url(path)`
  ヘルパーを追加した。export先xlsxが存在しない・xlsxとして開けない・_Configシートが無い
  場合は None を返す（openpyxlの InvalidFileException / BadZipFile / KeyError / OSError のみ
  捕捉。フォールバック解決専用であり形式検証は load_workbook_config の責務のため）
  / 理由: diff/apply は load_workbook_config 済みの cfg.zabbix_url を渡せるが、export は
  ワークブックを読み込まない（出力先が未存在でもよい）ため軽量な読み取りが必要
  / SPEC改訂不要（内部ヘルパー。§12 内部関数の分割の範囲）

- [判断] 指摘6対応で、item の `master_key` → `master_itemid` 解決に使う template_id の
  取得（_resolve_ref）は create/update 共通で維持し、`payload["hostid"]` の設定だけを
  create 分岐内に移した。httptest は所有者ID解決自体が create 時しか不要なため、
  解決処理ごと create 分岐内に移した / SPEC改訂不要

- [判断] FakeZabbixApi の実機模擬を次のとおり強化（FINDINGS テスト要件）:
  (a) trigger.get は expandExpression 無しなら縮約形 `{<triggerid>}=0` を返す、
  (b) trigger/httptest の hosts は selectHosts 指定時のみ応答に含める、
  (c) item.update / httptest.update に hostid があると `unexpected parameter "hostid"`
  エラー、(d) httptest の steps に null 値があると `a character string is expected` エラー、
  (e) trigger.create 時は expression からホスト/テンプレート名を推定して hosts を付与
  （新形式 `last(/T/key)` と旧形式 `{T:key.func()}` の両対応）、(f) host/template の
  create/update 時は groups/templates のID参照を実機のget応答と同じ形
  （name/host入りオブジェクト）に整形して格納（apply→再diff の冪等性テストを実機同様に
  行うため） / SPEC改訂不要（FakeZabbixApiの実装方式は§12の記録対象）

- [判断] WebSteps の差分比較は「新ステップに含まれるキーのみ比較する」方式にした
  （differ._steps_equal）。空欄セル=キー省略=管理対象外の項目は、Zabbix側の値が
  何であっても差分に出ない / 理由: 改訂SPEC §4-4「キーごと省略」と §4-2「空欄セル=
  管理しない」の整合を取るため / SPEC改訂不要

- [判断] test_cli.py では cli モジュール内の `ZabbixApi` 名を monkeypatch で
  FakeZabbixApi transport 付きファクトリに差し替える方式を採用（requestsの実通信なし。
  SPEC §9 モック方針準拠）。確認プロンプトは `builtins.input` の monkeypatch で自動化
  / SPEC改訂不要

### 解消済みの旧報告事項

初回実装時に「SPEC改訂が必要: はい」と報告した4点（validate()のapi欠如→DiffError方式、
Action.kindのtemplategroup表記、api.callのparams型（delete系はlist）、test_cli.pyの追加）は
2026-07-13 の SPEC 改訂（§3/§4-1/§4-2/§4-3/§4-4）で全て反映されたため、現実装は
改訂SPECに準拠している。以下の初回記録は経緯として残す。

## 仕様の欠陥として報告する事項（初回実装時の記録。SPEC改訂済み・解消済み）

- [判断] `validator.validate(cfg: DesiredConfig) -> list[ValidationError]`（SPEC §4-3）は
  `api` を受け取らないため、SPEC §5 の「Itemsのtemplate_nameがTemplatesにも**Zabbixにも**
  無い」という参照先不在チェックを validator.py だけでは実施できない
  / SPEC §4-3 のシグネチャがそのまま実装できない箇所であり、勝手に validate() のシグネチャに
  api を追加すると SPEC §4-3 逸脱になるため、この参照確認は `differ.build_plan(cfg, api)`
  内（api を持つ唯一の関数）で行い、未解決なら新設の `DiffError` を送出、cli.py が
  validator エラーと同様の形式・exit code 2 で表示する形に変更した
  / SPEC改訂が必要か: はい（§4-3 の validate() に api を渡す設計に改める、または
  「Zabbix側の参照確認は differ 側で行う」旨を明記すべき）

- [判断] SPEC §4-3 の `Action = (op, kind, name, changes)` の kind enum に
  `hostgroup|host|template|item|trigger|webscenario` はあるが `templategroup` が無い。
  一方 §4-4 は Zabbix 6.2以上で templategroup API の使用を明示的に要求している
  / 対応: Action.kind は常に `"hostgroup"` のままとし、実際にどちらのAPI
  （hostgroup.\* / templategroup.\*）を叩くかは Action.meta["scope"]（実装内部の付帯情報。
  下記参照）で区別する実装にした。副作用として、同名のホストグループとテンプレートグループが
  両方存在するケースでは diff の表示上区別がつかない
  / SPEC改訂が必要か: はい（kind に `templategroup` を追加するか、表示上の区別方法を
  明記すべき）

- [判断] SPEC §4-3 は `api.call(method: str, params: dict) -> Any` と型注釈しているが、
  実際の Zabbix JSON-RPC API では `*.delete` 系メソッドは配列（list）を params として要求する
  （dict ではない）
  / 対応: 型ヒントは `dict` のまま維持（Pythonは実行時に型を強制しないため）、
  applier.py から `*.delete` を呼ぶ際は実際には ID のリストを渡している。実際のZabbix
  ワイヤフォーマットに合わせるための必然的な対応
  / SPEC改訂が必要か: はい（`params: dict` の注記を実情に合わせて修正するか、
  「delete系はlistを渡す」旨を明記すべき）

- [判断] SPEC §3 のテストファイル一覧（conftest.py, test_excel_io.py, test_validator.py,
  test_differ.py, test_applier.py, test_api.py）に `test_cli.py` が含まれていないため、
  SPEC §9 が要求する CLI レベルの異常系テスト（トークン未設定時のヘルプ表示、認証エラー時の
  メッセージ、確認プロンプトで `n` を入力した場合の中断）を自動テストで検証できない
  / 対応: cli.py 内の該当ロジック（resolve_credentials / \_connect / cmd_apply の確認分岐）は
  実装済みで、`python -m zbxexcel diff --excel <未接続>` を手動実行し
  「ZABBIX_URL / ZABBIX_TOKEN が設定されていません」+ exit code 2 を確認済み（REVIEW.md参照）。
  これ以上の自動化は §3 のファイル構成変更が必要なため行っていない
  / SPEC改訂が必要か: はい（test_cli.py を §3 に追加するか、これらのシナリオを
  フェーズ⑤の手動受け入れ検証に委ねる旨を明記すべき）

- [判断] SPEC §4-2 は各シートの列を列挙しているが、「必須列」（空欄不可の列）を明示していない
  （明示されているのは一意キーのみ）
  / 対応: 各シートのキー列に加え、業務上意味のある最小集合を必須とした:
  Hosts=groups/interface_type/status、Items=item_name/type/value_type、
  Triggers=expression/priority、WebScenarios=name、WebSteps=step_name/url等。
  `operation=delete` の行はキー列のみ必須とし、`operation=skip` の行は検証をスキップする
  / SPEC改訂が必要か: いいえ（SPEC §12「判断を許す範囲」の内部裁量として妥当と判断）

## セルフレビュー中に発見・修正した不具合

- [判断] `apiinfo.version` は無認証で成功するAPIのため、不正なトークンを設定していても
  `_connect()` 内の `api.version()` 呼び出しだけでは認証エラーを検知できず、その後
  `differ.build_plan()` 内の最初の認証付き呼び出し（hostgroup.get等）で初めて
  `ZabbixApiError` が送出されていた。この結果、SPEC §5「認証失敗→exit code 2」ではなく
  cmd_diff/cmd_apply の汎用except節（EXIT_TRANSIENT=1）に落ちてしまうバグがあった
  / 修正: `_connect()` に軽量な認証確認呼び出し（`usermacro.get`。SPEC §4-4の許可
  メソッド一覧に含まれる）を追加し、バージョン確認の直後にトークンの有効性を検証する
  ようにした。疑似Zabbixサーバー（HTTPサーバー、apiinfo.version以外は
  "Not authorized" エラーを返す）で `zbxexcel diff` を実行し、修正前後の挙動を確認済み
  （修正前: exit 1 / 修正後: exit 2 + 再発行手順のメッセージ。REVIEW.md参照）
  / SPEC改訂不要（実装のバグ修正）

## 実装内部の裁量判断（SPEC逸脱ではないが記録すべき事項）

- [判断] `differ.Action` dataclass に SPEC §4-3 記載の4項目（op, kind, name, changes）に加えて
  `meta: dict` フィールドを追加した / applier.py が実際にAPIを呼び出すために必要な
  payload・依存関係（depends_on）・対象のZabbix ID・グループのscope等の実装内部情報を
  保持するため。公開契約である4項目はそのまま維持し、`format_plan()` の表示や
  他モジュールからの参照は4項目のみを前提にしている / SPEC改訂不要（内部実装の詳細）

- [判断] `*_json` 列の内部JSONスキーマは以下を採用した（SPEC未規定のため）:
  `macros_json`=`[{"macro":"{$X}","value":"Y","description":"..."}]`（Zabbix usermacro形式）、
  `tags_json`=`[{"tag":"...","value":"..."}]`（Zabbix tag形式）、
  `preprocessing_json`=Zabbix item.preprocessing オブジェクトのリストをそのまま、
  `dependencies_json`=`[{"template_name":"...","trigger_name":"..."}]`
  （トリガーをテンプレート名+トリガー名の組で参照し、apply実行時にtriggeridへ解決する）
  / 理由: 実際のZabbix APIオブジェクト形式に極力合わせ、変換ロジックを単純化するため
  / SPEC改訂不要だが、利用者向けにREADME/SPECへの記入例追記を推奨

- [判断] `Hosts.interface_type/ip/dns/port/use_ip` は個別セルだが、Zabbix API の
  `host.update` は `interfaces` を全体置換でしか受け付けない。そのため、いずれか1つの
  インターフェース列が管理対象（非空欄）であれば、他の未管理サブフィールドは
  既存値（更新時）またはデフォルト値（新規作成時: type=agent, ip=127.0.0.1, dns="",
  port=10050, useip=true）で補完し、常に完全な interface オブジェクトを送信する実装にした
  / SPEC改訂不要（Zabbix API制約への対応として必然）

- [判断] WebScenarios+WebSteps の差分は、ステップ全体（順序込みの配列）を
  ひとまとめに `changes["steps"] = (old_steps, new_steps)` として扱い、個々のステップの
  特定フィールド変更を細分化して表示しない / 理由: diff表示の整形詳細は SPEC §12 で
  実装者裁量とされている範囲 / SPEC改訂不要

- [判断] `apply` 実行時のログ（SPEC §7「各API呼び出し（method・対象名・結果）を記録」）は、
  Action単位（1 Actionはおおむね1回のcreate/update/delete呼び出しに対応）で記録している。
  ID解決のための補助的なget呼び出し（グループ名解決等）は個別にログしていない
  / 理由: `applier.apply_plan(plan, api) -> ApplyResult`（SPEC §4-3）にロガー引数を
  追加するとシグネチャ逸脱になるため、cli.py側でApplyResultの成功/失敗リストから
  ログを生成する設計にした / SPEC改訂不要だが、より厳密なログが必要な場合は
  シグネチャ拡張を検討

- [判断] `exporter.export_to_excel` の `host_filter` は Hosts シートの絞り込みにのみ適用し、
  Templates/Items/Triggers は常に全件エクスポートする（Web監視シナリオもHosts/Templates
  どちらにも紐づきうるため host_filter では絞り込まない） / 理由: SPECは
  「export対象ホストの絞り込み」としか記載しておらず、テンプレートは「ホスト」ではないため
  対象外と解釈した / SPEC改訂不要（妥当な解釈と判断）

- [判断] `FakeZabbixApi`（tests/conftest.py）の実装方式: 汎用インメモリストア
  （kind別dict）+ JSON-RPCディスパッチャとして実装。`filter` パラメータのみを解釈し、
  `selectXXX`・`templateids`等のサーバーサイド絞り込みは簡易的にしか模擬しない
  （差分計算ロジック自体は、フェイクが絞り込みを完全にサポートしなくても
  Python側で正しく動作するように書いてある） / SPEC改訂不要

- [判断] 各Excel行の dataclass（Host/Item/Trigger等）は、正規化前の生の文字列
  （またはNone=空欄）をそのまま保持する設計にした。型変換・enum変換は model.py の
  ヘルパー関数（to_bool/to_int/parse_json_field等）を通じて都度行う
  / 理由: `validator.validate()` が「全件収集してから返す」ためには、パース失敗を
  例外で即座に止めず、フィールドごとに捕捉できる必要があるため / SPEC改訂不要

- [判断] Zabbix `item.type` / `value_type` の文字列⇔数値ID対応表（ITEM_TYPE_MAP /
  VALUE_TYPE_MAP、model.py）は、SPEC が「model.pyに持つ」とだけ指示しているため、
  Zabbix公式ドキュメントの数値定義に基づいて実装した（例: zabbix_agent=0,
  zabbix_agent_active=7, trap=2 等） / SPEC改訂不要

## フェーズ⑤ 差し戻し3回目相当（上位モデル直接修正、2026-07-13）

spec-driven-build の規定（差し戻し2回で収束しない場合は上位モデルが直接修正）により、
指摘15〜20（docs/PHASE5_FINDINGS.md 参照）は受け入れ検証担当が直接修正した。

- [判断] テキスト比較（differ._text_changed）は改行を \n に正規化し前後空白を除いて行う
  / Zabbix標準テンプレートに \r\n・先頭改行付きの値が実在し、Excel読み込みのstrip()と
  恒久不一致になるため。末尾空白だけを変える更新は反映できなくなるが許容
  / SPEC改訂済み（§6）
- [判断] 同名トリガーの扱いは「export・diffとも最初の1件」で統一（setdefault）
  / trigger.get の返却順は同一呼び出しパターンで安定しており、export と diff が同じ側を
  選べば往復が成立する / SPEC改訂済み（§4-2, §6）
- [判断] export のトリガーはテンプレート所有のみ、Web監視は templateid≠0（継承分）を除外
  / §1 非目的（ホスト直下のアイテム・トリガー管理はしない）と整合させた / SPEC改訂済み（§4-2）
