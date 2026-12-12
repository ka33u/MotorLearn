#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/bin/override:$PATH"
if [[ ! -x .venv/bin/python || ! -f frontend/dist/index.html ]]; then
  echo '请先按 docs/DEPLOYMENT.md 完成初始化。'
  exit 1
fi
echo '本机独立试用，按 Ctrl+C 停止。请用试用根证书核验证书，不要忽略浏览器的安全提示。'
if [[ -x .local/recognition/vision && -f .local/recognition/ggml-base-q5_1.bin && -x .local/recognition/venv/bin/python ]]; then
  exec .venv/bin/python -m scripts.https_pilot --recognize
fi
exec .venv/bin/python -m scripts.https_pilot
