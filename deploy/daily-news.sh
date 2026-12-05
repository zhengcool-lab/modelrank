#!/bin/bash
# ModelRank 每日更新（launchd：com.modelrank.daily-news，每天 08:30）
#
# 2026-12-05 起本脚本只做转发：统一走 deploy/run-all.sh（管道 → 前端数据 → 构建 → 部署 → git）。
# 旧版本是第二条独立路径，只更新新闻，且在 launchd 的极简 PATH 下 bare `node` 报
# command not found，结果「数据抓下来了、前端没生成、也没部署」，属于静默失败，故合并。
set -uo pipefail

ROOT="/Users/zhengyingbo/development/ModelRank"
LOG="$ROOT/deploy/daily-news.log"

{
  echo "[$(date '+%F %T')] daily-news: 转交 run-all.sh"
  bash "$ROOT/deploy/run-all.sh"
  rc=$?
  echo "[$(date '+%F %T')] daily-news: run-all.sh 退出码 ${rc}"
} >>"$LOG" 2>&1

exit "${rc:-0}"
