#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
missing=()
for command_name in python ffmpeg systemctl docker; do command -v "$command_name" >/dev/null || missing+=("$command_name"); done
if ((${#missing[@]})); then
  echo "缺少依赖: ${missing[*]}"
  echo "请先执行: sudo pacman -S --needed python ffmpeg"
  exit 1
fi
if [[ ! -f "$PROJECT_DIR/.env" ]]; then echo "缺少 .env；请参考 .env.example 配置后重试"; exit 1; fi
if ! env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY docker image inspect recording-agent:local >/dev/null 2>&1; then
  env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY docker build -t recording-agent:local "$PROJECT_DIR"
fi
SERVICE_DIR="$HOME/.config/systemd/user"
mkdir -p "$SERVICE_DIR"
sed "s|@PROJECT_DIR@|$PROJECT_DIR|g" "$PROJECT_DIR/deploy/recording-agent.service.in" > "$SERVICE_DIR/recording-agent.service"
systemctl --user daemon-reload
systemctl --user enable --now recording-agent.service
echo "安装完成：http://127.0.0.1:8765"
