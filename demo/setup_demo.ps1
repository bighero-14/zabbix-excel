<#
.SYNOPSIS
    「5分デモ」用の検証環境をワンコマンドで準備する。

.DESCRIPTION
    以下を自動で行う:
      1. WSL(Ubuntu-24.04)のDockerで検証用Zabbix（docker/docker-compose.yml）を起動する
      2. WSLが自動終了しないようキーパープロセスを起動する
      3. Zabbixサーバの起動完了をログでポーリング待ちする（初回は数分かかる）
      4. Admin/zabbix でAPIトークンを発行し、demo\.env に保存する
      5. demo\demo.xlsx にデモ用のホスト・テンプレート・アイテム・トリガー等を記入する

    Windows PowerShell 5.1 で動作する（&& や三項演算子は使用しない）。

.EXAMPLE
    powershell demo\setup_demo.ps1
#>

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$ComposeFile = "/mnt/c/repo/zabbix-excel/docker/docker-compose.yml"
$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$ZabbixContainer = "docker-zabbix-server-1"
$MaxWaitSeconds = 900
$PollIntervalSeconds = 10

function Write-Step {
    param([string]$Message)
    Write-Host ""
    Write-Host "=== $Message ===" -ForegroundColor Cyan
}

function Write-Done {
    param([string]$Message)
    Write-Host "  -> $Message" -ForegroundColor Green
}

function Fail {
    param([string]$Message)
    Write-Host $Message -ForegroundColor Red
    exit 1
}

if (-not (Test-Path $Python)) {
    Fail "venvのPythonが見つかりません: $Python `n先に README.md のセットアップ手順（py -3.12 -m venv .venv / pip install -r requirements.txt）を実行してください。"
}

Push-Location $RepoRoot
try {
    Write-Step "1/5 WSL上のDockerで検証用Zabbixを起動しています"
    wsl.exe -d Ubuntu-24.04 -- docker compose -f $ComposeFile up -d
    if ($LASTEXITCODE -ne 0) {
        Fail "docker compose up -d に失敗しました（終了コード $LASTEXITCODE）。WSLとDockerが使える状態か確認してください。"
    }
    Write-Done "コンテナを起動しました（postgres / zabbix-server / zabbix-web）。"

    Write-Step "2/5 WSLの自動終了を防ぐキーパープロセスを起動しています"
    # WSLはフォアグラウンドプロセスが無いと自動終了するため、スリーププロセスを裏で起動しておく。
    # 既に起動済みでも重複起動して害はない。
    Start-Process wsl -ArgumentList '-d', 'Ubuntu-24.04', '--', 'sleep', '14400' -WindowStyle Hidden
    Write-Done "キーパープロセスを起動しました（最大4時間、デモ準備～実演を通して維持されます）。"

    Write-Step "3/5 Zabbixサーバの起動を待っています（初回はDBスキーマ投入で数分かかります）"
    # 待機ループは1回のwsl.exe呼び出し（demo\wait_for_zabbix.sh）の中で完結させる。
    # PowerShell側からwsl.exeを10秒おきに何度も起動し直す方式は、環境によっては
    # WSLのネットワーク（localhostのポートフォワード）が不安定になることがあるため。
    $waitScript = "/mnt/c/repo/zabbix-excel/demo/wait_for_zabbix.sh"
    wsl.exe -d Ubuntu-24.04 -- bash $waitScript $ZabbixContainer $MaxWaitSeconds $PollIntervalSeconds
    if ($LASTEXITCODE -ne 0) {
        Write-Host "タイムアウトしました。直近のログ:" -ForegroundColor Red
        wsl.exe -d Ubuntu-24.04 -- docker logs $ZabbixContainer --tail 50
        Fail "Zabbixサーバが $MaxWaitSeconds 秒以内に起動しませんでした。上記ログを確認してください。"
    }
    Write-Done "Zabbixサーバが起動しました（server #0 started）。"

    Write-Step "4/5 APIトークンを発行しています（Admin/zabbix）"
    # zabbix-serverのログに"server #0 started"が出た後も、DBスキーマ完了直後は
    # user.login が一時的にエラーを返すことがあるため、issue_token.py内部で
    # ログイン～トークン発行の一連の流れ全体をリトライする（10秒間隔・最大30回=5分）。
    & $Python "demo\issue_token.py"
    if ($LASTEXITCODE -ne 0) {
        Fail "APIトークンの発行に失敗しました。少し待ってから `".venv\Scripts\python.exe demo\issue_token.py`" を再実行してください。"
    }
    Write-Done "demo\.env にAPIトークンを保存しました。"

    Write-Step "5/5 デモ用Excel（demo\demo.xlsx）を作成しています"
    & $Python "-m" "zbxexcel" "init" "--excel" "demo\demo.xlsx"
    if ($LASTEXITCODE -ne 0) {
        Fail "demo\demo.xlsx のひな型生成に失敗しました。"
    }
    & $Python "demo\make_demo_xlsx.py"
    if ($LASTEXITCODE -ne 0) {
        Fail "demo\demo.xlsx へのデモデータ書き込みに失敗しました。"
    }
    Write-Done "demo\demo.xlsx を作成しました（ホスト3台・テンプレート1・Web監視シナリオ1件）。"
}
finally {
    Pop-Location
}

Write-Host ""
Write-Host "=====================================================" -ForegroundColor Cyan
Write-Host " デモ準備が完了しました。次にやること" -ForegroundColor Cyan
Write-Host "=====================================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "  Zabbix UI       : http://localhost:8080  (Admin / zabbix)"
Write-Host "  デモ台本        : demo\DEMO.md を参照してください"
Write-Host ""
Write-Host "  差分プレビュー  : .venv\Scripts\python.exe -m zbxexcel diff --excel demo\demo.xlsx"
Write-Host "  反映            : .venv\Scripts\python.exe -m zbxexcel apply --excel demo\demo.xlsx"
Write-Host ""
Write-Host "  デモ環境の破棄  : powershell demo\teardown_demo.ps1"
Write-Host ""
