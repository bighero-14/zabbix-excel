Attribute VB_Name = "ZbxExcel"
' ============================================================================
' ZbxExcel.bas
'
' zbxexcel CLI を起動するだけの薄いラッパー（SPEC §1: VBAはボタン起動のみ）。
' ロジックは一切持たない。差分表示・確認・反映はすべて zbxexcel CLI 側（Python）で行う。
'
' 取込手順（README.md にも記載）:
'   1. Excelでマクロ有効ブック（.xlsm）を新規作成、または既存の管理台帳を.xlsm化する。
'   2. 開発タブ > Visual Basic > このブックに「標準モジュールの挿入」→ 本ファイルの
'      内容を貼り付ける（またはエクスプローラー経由でモジュールをインポート）。
'   3. 下記の PYTHON_EXE / REPO_DIR 定数を、実際の venv の python.exe パスと
'      リポジトリのパスに合わせて書き換える。
'   4. シートにボタン（フォームコントロール）を2つ配置し、それぞれに
'      RunDiff / RunApply マクロを割り当てる。
'   5. .xlsm を、diff/apply対象のシート（_Config, HostGroups, Hosts, ...）と
'      同じブック内に保存する（このブック自身が --excel の対象になる）。
'
' 注意: このマクロはWindows専用（Shell関数を使用）。Web版Excelでは実行できない
' （SPEC §1 非目的: Web版Excelからのボタン実行）。
' ============================================================================

Option Explicit

' 環境に合わせて書き換えること -------------------------------------------------
Private Const PYTHON_EXE As String = "C:\repo\zabbix-excel\.venv\Scripts\python.exe"
Private Const REPO_DIR As String = "C:\repo\zabbix-excel"
' -------------------------------------------------------------------------------

Private Sub RunZbxExcelCommand(ByVal subcommand As String, ByVal extraArgs As String)
    Dim excelPath As String
    Dim cmd As String

    ' 未保存の編集が反映対象から漏れないよう、CLI起動前に必ず保存する（SPEC §3 注記）
    ThisWorkbook.Save

    ' このブック自身を --excel の対象とする
    excelPath = ThisWorkbook.FullName

    If Dir(PYTHON_EXE) = "" Then
        MsgBox "PYTHON_EXE が見つかりません。ZbxExcel.bas 冒頭の定数を実際の" & _
               "venv の python.exe パスに書き換えてください。" & vbCrLf & PYTHON_EXE, vbCritical
        Exit Sub
    End If

    ' diff/apply の対話確認（y/N プロンプト）をユーザーが直接操作できるよう、
    ' 新しいコンソールウィンドウを開いて実行する（cmd /k で終了後も窓を残す）。
    cmd = "cmd /k ""cd /d """ & REPO_DIR & """ && """ & PYTHON_EXE & """ -m zbxexcel " & _
          subcommand & " --excel """ & excelPath & """ " & extraArgs & """"

    Shell cmd, vbNormalFocus
End Sub

' 差分プレビューを表示する（変更は加えない）
Public Sub RunDiff()
    RunZbxExcelCommand "diff", ""
End Sub

' 差分を表示 → 確認プロンプト（コンソール上でy/N入力）→ 反映
' SPEC §4-1: --yes はVBAからは使わない（必ずユーザーがコンソール上で確認する）
Public Sub RunApply()
    RunZbxExcelCommand "apply", ""
End Sub
