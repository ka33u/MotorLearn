#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
export DOCKER_CONFIG="$PWD/.local/docker-client"
export DOCKER_HOST="unix://$HOME/.colima/motorlearn/docker.sock"
export COMPOSE_PROJECT_NAME="motorlearn03"
config=.local/deploy03/docker.env
if [[ ! -f "$config" || ! -d "$DOCKER_CONFIG" || ! -f "$HOME/.colima/motorlearn/colima.yaml" ]]; then
  echo '这是已初始化的 Mac 专用入口，新机器请按照 docs/DEPLOYMENT.md 安装。'
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  colima start -p motorlearn --activate=false --ssh-config=false
fi
docker compose --env-file "$config" up --no-build -d --wait --wait-timeout 150
curl -fsS --noproxy '*' --retry 5 --retry-connrefused --max-time 5 http://127.0.0.1:8080/api/health >/dev/null
echo 'MotorLearn 已启动，请访问 http://127.0.0.1:8080 。登录信息保存在 .local/deploy03/docker.env。'
