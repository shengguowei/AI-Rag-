#!/usr/bin/env bash
# 一键部署已构建好的镜像（Linux/macOS）
# 用法：
#   DEMO_TOKEN=your-code ./scripts/deploy.sh
#   IMAGE=ghcr.io/shengguowei/ai-rag:latest PORT=8080 DEMO_TOKEN=your-code ./scripts/deploy.sh
set -euo pipefail

IMAGE="${IMAGE:-ghcr.io/shengguowei/ai-rag:latest}"
PORT="${PORT:-8080}"
NAME="${NAME:-ai-kb-rag}"
DEMO_TOKEN="${DEMO_TOKEN:-}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ ! -f "$ROOT/.env" ]]; then
  echo "缺少 $ROOT/.env，请先复制 .env.example 并填写 DEEPSEEK_API_KEY" >&2
  exit 1
fi
if [[ -z "$DEMO_TOKEN" ]]; then
  echo "请设置 DEMO_TOKEN（公开部署必须）" >&2
  exit 1
fi

echo "==> 检查镜像 $IMAGE"
if docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "==> 使用本地镜像"
else
  echo "==> 拉取镜像"
  docker pull "$IMAGE"
fi

if docker ps -a --format '{{.Names}}' | grep -qx "$NAME"; then
  echo "==> 移除旧容器 $NAME"
  docker rm -f "$NAME" >/dev/null
fi

echo "==> 启动容器，端口 $PORT"
docker run -d \
  --name "$NAME" \
  --restart unless-stopped \
  -p "${PORT}:8000" \
  --env-file "$ROOT/.env" \
  -e PORT=8000 \
  -e DEMO_MODE=1 \
  -e "DEMO_TOKEN=$DEMO_TOKEN" \
  -e TRUST_PROXY=0 \
  "$IMAGE" >/dev/null

echo "==> 等待健康检查"
for _ in $(seq 1 30); do
  sleep 2
  if curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then
    echo ""
    echo "已启动："
    echo "  本机：http://127.0.0.1:${PORT}/?demo=${DEMO_TOKEN}"
    echo "  分享：http://<你的域名或公网IP>:${PORT}/?demo=${DEMO_TOKEN}"
    echo "  日志：docker logs -f ${NAME}"
    echo "  停止：docker rm -f ${NAME}"
    exit 0
  fi
done

docker logs --tail 40 "$NAME"
echo "健康检查失败" >&2
exit 1
