#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/bin/override:$PATH"
if [[ ! -f .env || ! -x .venv/bin/python || ! -f frontend/dist/index.html ]]; then
  echo '请先按 docs/DEPLOYMENT.md 完成初始化。'
  exit 1
fi
echo '启动后请访问 http://127.0.0.1:8079 ，按 Ctrl+C 停止本机服务。'
exec .venv/bin/python -m scripts.launch
