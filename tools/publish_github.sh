#!/usr/bin/env bash
# Run locally after reviewing the exported source. Never uploads keys or device reports.
set -euo pipefail
PROJECT_ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$PROJECT_ROOT"
python3 tools/check_source.py
command -v gh >/dev/null
# Require the previously selected owner; do not accidentally publish under another login.
LOGIN=$(gh api user --jq .login)
if [ "$LOGIN" != sunhighy-oss ]; then
  echo '当前GitHub账号不是sunhighy-oss，已停止。' >&2; exit 1
fi
if [ ! -d .git ]; then
  git init -b main
  git add .
  git commit -m 'Initial Android32 Local AI development snapshot'
fi
if [ -n "$(git status --porcelain)" ]; then
  echo '工作区存在未提交改动，请先审阅并提交，再发布。' >&2; exit 1
fi
# If creation fails (including an already-existing repository), stop; do not guess another remote.
gh repo create sunhighy-oss/android32-local-ai --public --source . --remote origin \
  --description 'ARMv7 / Android 5 local AI assistant development lab, validated on a 2GB vivo Y51A' --push
# Verify the actual repository rather than mark a failed create/push as published.
gh repo view sunhighy-oss/android32-local-ai --json url,isPrivate,defaultBranchRef
printf '%s\n' '请核对远端源码和许可后，再更新EPISODE_LINKS.json的发布状态及节目简介链接。'
