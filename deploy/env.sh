#!/bin/bash
# 统一给自动化脚本注入 node/pnpm 所在目录。
# 背景：launchd / 定时任务启动时 PATH 只有 /usr/bin:/bin:/usr/sbin:/sbin，
#       bare `node` 会报 command not found，导致「抓完数据但没生成前端、没部署」。
# 用法： source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/env.sh"

_mr_has_node() { command -v node >/dev/null 2>&1 && command -v pnpm >/dev/null 2>&1; }

if ! _mr_has_node; then
  _mr_prepend() {
    [ -d "$1" ] || return 0
    case ":$PATH:" in *":$1:"*) return 0 ;; esac
    PATH="$1:$PATH"
  }

  _mr_prepend /opt/homebrew/bin
  _mr_prepend /usr/local/bin

  # nvm 安装的 node（取版本号最大的一个）
  if [ -d "$HOME/.nvm/versions/node" ]; then
    _mr_nvm="$(ls -1d "$HOME"/.nvm/versions/node/*/bin 2>/dev/null | sort -V | tail -1)"
    [ -n "$_mr_nvm" ] && _mr_prepend "$_mr_nvm"
  fi

  # 本机无独立 node 时，退回豆包运行环境自带的 node/pnpm
  if ! _mr_has_node; then
    _mr_sb="$(ls -1d "$HOME/Library/Application Support/DoubaoWork/sandbox_runtime/bases"/*/bin 2>/dev/null | tail -1)"
    [ -n "$_mr_sb" ] && _mr_prepend "$_mr_sb"
  fi

  export PATH
fi

unset -f _mr_has_node _mr_prepend 2>/dev/null || true
