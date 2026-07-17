# 5分デモ台本

同僚に「Excelでボタン一つでZabbixの設定を管理できるツールを作った」ことを、5分程度で
実演するための台本です。事前準備は `powershell demo\setup_demo.ps1` 一発で完了します
（Zabbix起動・APIトークン発行・デモ用Excel作成まで自動）。

コマンドはすべて **リポジトリ直下（`C:\repo\zabbix-excel`）** で実行してください。
`.venv\Scripts\python.exe` を直接呼ぶため、`$env:PYTHONPATH` の設定は不要です
（パッケージ未インストールのため、カレントディレクトリがリポジトリ直下であることが
重要です）。CLIの対象Excelは `demo\demo.xlsx`（`--excel demo\demo.xlsx`）です。

---

## つかみ（30秒）

> 「JP1 DAのZabbix版を作りました。Excelが設計書兼投入ツールになります。
> Excelに書いた内容が“あるべき状態”で、それとZabbixの現在の設定との差分を
> 見てから反映する、という流れです。」

---

## ① demo.xlsx のシートを見せる

`demo\demo.xlsx` をExcelで開き、シートを順に見せる。

- `Hosts` シート: `web-demo-01` / `web-demo-02` / `db-demo-01` の3行
- `Templates` / `Items` / `Triggers` シート: `Tpl Demo Web` テンプレート
  （アイテム3つ・トリガー2つ）
- `WebScenarios` / `WebSteps` シート: `web-demo-01` のURL死活監視

> 「1行目がヘッダー、2行目以降がデータです。空欄は"管理しない"という意味になります。」

---

## ② diff（作成予定一覧が出る）

```powershell
.venv\Scripts\python.exe -m zbxexcel diff --excel demo\demo.xlsx
```

ホストグループ・テンプレート・アイテム・トリガー・ホスト・Web監視シナリオ、
あわせて13件の `[create]` が一覧表示される（まだ何も変更していない）。

> 「これがExcelとZabbixの差分です。まだ何も変わっていません。」

---

## ③ apply（y入力 → 全件成功）

```powershell
.venv\Scripts\python.exe -m zbxexcel apply --excel demo\demo.xlsx
```

差分が再表示され、`上記の変更をZabbixに反映しますか？ [y/N]:` で **`y`** を入力する。
`集計: 成功 13 件 / 失敗 0 件` と表示されれば成功。

---

## ④ Zabbix UIで確認

ブラウザで `http://localhost:8080`（Admin / zabbix）を開き、
**データ収集 > ホスト** で `web-demo-01` / `web-demo-02` / `db-demo-01` の3台が
できていることを見せる。`web-demo-01` にはテンプレート `Tpl Demo Web` が
リンクされ、アイテム3つ・トリガー2つが継承されていることも見せる。

---

## ⑤ Excelでdelayを1mから30sに変えて diff（差分管理を強調）

`demo.xlsx` の `Items` シートで `agent.ping`（疎通確認）の `delay` 列を
`1m` → `30s` に変更して保存する。

```powershell
.venv\Scripts\python.exe -m zbxexcel diff --excel demo\demo.xlsx
```

`[update] item: Tpl Demo Web:agent.ping` の **1件だけ** が表示される。

> 「Excelを毎回まるごと流し込んでいるわけではなく、変わった項目だけを
> ピンポイントで検出しています。これがJP1 DAと同じ"差分確認してから反映"の流れです。」

---

## ⑥ apply（差分どおり1件だけ反映）

```powershell
.venv\Scripts\python.exe -m zbxexcel apply --excel demo\demo.xlsx
```

`y` を入力し、`集計: 成功 1 件 / 失敗 0 件` を確認する。

---

## ⑦ db-demo-01 の行に delete と書いて apply（消える）

`Hosts` シートの `db-demo-01` 行の `operation` 列に `delete` と入力して保存する。

```powershell
.venv\Scripts\python.exe -m zbxexcel diff --excel demo\demo.xlsx
```

`[delete] host: db-demo-01` の1件が表示される。

```powershell
.venv\Scripts\python.exe -m zbxexcel apply --excel demo\demo.xlsx
```

`y` を入力して反映し、Zabbix UIの **データ収集 > ホスト** から `db-demo-01` が
消えていることを見せる。

---

## ⑧ 締め: export で既存環境も取り込める

```powershell
.venv\Scripts\python.exe -m zbxexcel export --excel demo\imported.xlsx
```

> 「新規構築だけでなく、既にあるZabbix環境の設定をExcelに書き出すこともできます。
> 既存環境からの移行の起点にも使えます。」

---

## 想定問答

**Q1. 本番のZabbixに繋いで大丈夫？誤操作でホストが消えたりしない？**
A. `diff` は一切変更を加えません（プレビューのみ）。`apply` も必ず差分を表示してから
`y/N` の確認プロンプトを挟みます（`--yes` を付けない限り）。削除は `operation` 列に
明示的に `delete` と書いた行だけが対象で、Excelに書かれていないZabbix上の設定には
一切触れません（全量同期はしない設計です）。

**Q2. 対応しているZabbixのバージョンは？**
A. Zabbix 6.0以上です（5.x以前は非対応）。バージョンが6.0未満の場合は接続時点で
明示的にエラーとして終了します。このデモ環境はZabbix 7.0で動かしています。

**Q3. Excelが常に正になるの？Zabbix側で手動変更したらどうなる？**
A. 空欄セルは「その項目は管理しない」という意味なので、Excelで空欄にしている項目を
Zabbix側で手動変更しても差分には出ません。逆にExcelに値を書いた項目は、Zabbix側の
値と比較して差分があれば `update` として検出されます。運用ルールとして「Excelに
書いた項目は手動変更しない」を徹底する前提の設計です。

---

## デモ後の後片付け

```powershell
powershell demo\teardown_demo.ps1
```

確認プロンプトが出るので `y` で環境（コンテナ・データ）を破棄する。次回デモ前に
`powershell demo\setup_demo.ps1` を実行すれば、また新規にゼロから準備できる。
