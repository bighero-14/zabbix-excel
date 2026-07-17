<#
.SYNOPSIS
    デモ環境を破棄する（docker compose down -v）。

.DESCRIPTION
    demo\setup_demo.ps1 で作成した検証用Zabbixコンテナ・ボリュームを削除する。
    データは失われる（-v でボリュームごと削除するため、Zabbix上のデータは復元不可）。
    既定では確認プロンプトを表示する。-Force を付けると確認なしで実行する。

.EXAMPLE
    powershell demo\teardown_demo.ps1

.EXAMPLE
    powershell demo\teardown_demo.ps1 -Force
#>

param(
    [switch]$Force
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$ComposeFile = "/mnt/c/repo/zabbix-excel/docker/docker-compose.yml"

Write-Host "=== デモ環境の破棄 ===" -ForegroundColor Cyan

if (-not $Force) {
    $answer = Read-Host "デモ環境（Zabbixコンテナ・データ）を破棄します。よろしいですか？ [y/N]"
    if ($answer -ne "y") {
        Write-Host "中止しました。何も変更していません。"
        exit 0
    }
}

Write-Host "[1/1] docker compose down -v を実行しています..." -ForegroundColor Yellow
wsl.exe -d Ubuntu-24.04 -- docker compose -f $ComposeFile down -v
if ($LASTEXITCODE -ne 0) {
    Write-Host "docker compose down -v が失敗しました（終了コード $LASTEXITCODE）。" -ForegroundColor Red
    exit 1
}
Write-Host "  -> 完了しました。コンテナ・ボリュームを削除しました。" -ForegroundColor Green

$envPath = Join-Path $PSScriptRoot ".env"
if (Test-Path $envPath) {
    Remove-Item $envPath -Force
    Write-Host "  -> demo\.env を削除しました（次回セットアップ時に再発行されます）。"
}

Write-Host ""
Write-Host "デモ環境を破棄しました。再度デモを行う場合は powershell demo\setup_demo.ps1 を実行してください。"
