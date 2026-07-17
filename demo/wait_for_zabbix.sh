#!/bin/sh
# Zabbixサーバコンテナのログに "server #0 started" が出るまで待つ。
# setup_demo.ps1 から `wsl.exe -d Ubuntu-24.04 -- bash /mnt/c/.../wait_for_zabbix.sh` として
# 1つのwsl.exeプロセス内でループを完結させる（PowerShell側からwsl.exeを10秒おきに
# 何度も起動し直すより安定するため）。
#
# 引数: $1=コンテナ名 $2=タイムアウト秒 $3=ポーリング間隔秒

CONTAINER="${1:-docker-zabbix-server-1}"
TIMEOUT="${2:-900}"
INTERVAL="${3:-10}"

elapsed=0
while [ "$elapsed" -lt "$TIMEOUT" ]; do
    if docker logs "$CONTAINER" 2>&1 | grep -q "server #0 started"; then
        echo "READY"
        exit 0
    fi
    sleep "$INTERVAL"
    elapsed=$((elapsed + INTERVAL))
    echo "  ...待機中（経過 ${elapsed} 秒 / 最大 ${TIMEOUT} 秒）"
done

echo "TIMEOUT"
exit 1
