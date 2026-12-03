# 部署指南

目标：同一份镜像可以跑在 Hugging Face Spaces、VPS、公司内网或其他机器上。

## 1. 先决定三件事

| 决策 | 建议 |
|---|---|
| 公网演示平台 | Hugging Face Spaces（免费、自动 HTTPS）或 VPS + Caddy |
| 是否公开知识内容 | `data/chunks.jsonl` 会随仓库公开；不能公开就删掉它并让使用者自行 export |
| 访问控制 | 公开 Demo 必须设 `DEMO_TOKEN`，并限制每日请求数 |

## 2. 本地 Docker 验证

```bash
docker build -t ai-kb-rag:local .
docker run --rm -p 8000:8000 \
  -e DEEPSEEK_API_KEY=sk-xxx \
  ai-kb-rag:local
```

打开 <http://127.0.0.1:8000>。

镜像构建时会跑一次 `python -m kbrag build`，把 **索引 + 嵌入模型**烘进镜像，所以容器启动只需要几秒，不会在冷启动时下载 90MB 模型。代价是镜像约 1–1.5GB、首次构建 5–10 分钟。

国内构建默认走 `HF_ENDPOINT=https://hf-mirror.com`；海外构建可加：

```bash
docker build --build-arg HF_ENDPOINT=https://huggingface.co -t ai-kb-rag:local .
```

## 3. 用已构建好的镜像（推荐复用）

GitHub Actions 在每次 `main` 推送时构建并发布：

```text
ghcr.io/shengguowei/ai-rag:latest
```

任何 Docker 主机：

```bash
docker pull ghcr.io/shengguowei/ai-rag:latest
docker run -d --name ai-kb-rag --restart unless-stopped \
  -p 8080:8000 \
  --env-file .env \
  -e PORT=8000 \
  -e DEMO_MODE=1 \
  -e DEMO_TOKEN=your-code \
  ghcr.io/shengguowei/ai-rag:latest
```

或只用镜像的 Compose：

```bash
DEMO_TOKEN=your-code APP_PORT=8080 \
  docker compose -f compose.deploy.yaml up -d
```

Windows：

```powershell
$env:DEMO_TOKEN="your-code"
.\scripts\deploy.ps1 -Port 8080
```

> GHCR 包默认可能是 private；到 GitHub Packages 把 `ai-rag` 设为 public，或在目标机器 `docker login ghcr.io`。镜像内已包含索引与嵌入模型，运行期不需要重建。

## 4. Hugging Face Spaces（公开 Demo）

1. 新建 **Docker Space**，连接 GitHub 仓库。
2. 在 Space 的 **Settings → Variables and secrets** 添加：
   - `DEEPSEEK_API_KEY`：你的 Key（Secret）
   - `DEMO_TOKEN`：访问码（Secret）
   - `DEMO_MODE=1`（Variable，关闭 `/docs`）
   - `PORT=7860`（HF Spaces 默认端口）
3. Space 会读取根目录 `Dockerfile` 构建；构建时会把索引烘进镜像。
4. 部署完成后，访问 `https://<user>-<space>.hf.space`；首次提问会弹访问码输入框。

> HF Spaces 免费 CPU 约 2 vCPU / 16GB，够跑 bge-small；如果构建时访问 Hugging Face 失败，把 `HF_ENDPOINT` 改成 `https://hf-mirror.com` 或使用预构建镜像。

## 5. VPS / 其他机器（Docker Compose）

```bash
git clone <repo>
cd ai-kb-rag
cp .env.example .env
# 编辑 .env：DEEPSEEK_API_KEY、DEMO_TOKEN、DEMO_MODE=1
docker compose up -d --build
```

带域名与 HTTPS：

```bash
# deploy/Caddyfile 已配置反向代理；把域名解析到服务器
DOMAIN=demo.example.com docker compose --profile https up -d --build
```

- Caddy 会自动申请证书；麦克风在 HTTPS 下才可用。
- 只开 80/443，**不要**把 8000 直接暴露公网。
- 如果放在 Nginx/Caddy 后面，设置 `TRUST_PROXY=1`，限流才能拿到真实 IP。

### 完全离线 / 内网机器

在有网机器上构建镜像并导出：

```bash
docker build -t ai-kb-rag:offline .
docker save ai-kb-rag:offline | gzip > ai-kb-rag.tar.gz
# 内网机器
docker load < ai-kb-rag.tar.gz
docker run -d -p 8000:8000 --env-file .env ai-kb-rag:offline
```

索引和模型已在镜像内；运行期不需要联网（LLM API 除外）。

## 6. 环境变量

| 变量 | 说明 | 公开 Demo 建议 |
|---|---|---|
| `DEEPSEEK_API_KEY` | LLM Key | 必填，放在平台 Secret |
| `DEMO_TOKEN` | 访问码；留空则不校验 | 必填 |
| `DEMO_MODE` | `1` 关闭 `/docs`、`/openapi.json` | `1` |
| `TRUST_PROXY` | `1` 时信任 `X-Forwarded-For` | 反向代理后设 `1` |
| `PORT` | 监听端口 | HF 设 `7860`，VPS 设 `8000` |
| `HF_ENDPOINT` | 模型下载源 | 国内 `https://hf-mirror.com` |

## 7. 上线检查清单

- [ ] Key 已轮换，且只存在于平台 Secret / `.env`，没有进 Git。
- [ ] `DEMO_TOKEN` 已设置；输入错误时返回 401。
- [ ] 每日请求上限与单 IP 限流已按预算设置。
- [ ] 域名 HTTPS 可用；`http://` 局域网 IP 下麦克风不可用。
- [ ] `/docs` 已关闭（`DEMO_MODE=1`）。
- [ ] 容器 `healthcheck` 正常，重启策略为 `unless-stopped`。
- [ ] 日志不包含 Key、完整用户隐私；保留 request_id、耗时、token。
- [ ] `data/chunks.jsonl` 的版权允许公开。
- [ ] 预算告警：平台侧设置消费上限，避免公开链接被刷。

## 8. 常见问题

**容器启动就退出？** 看 `docker logs`；最常见是 `DEEPSEEK_API_KEY` 没传或 `data/chunks.jsonl` 缺失。

**构建卡在下载模型？** 换 `HF_ENDPOINT`；或先在本地构建好索引，改成运行时挂载 `data/index` 与 `.cache`。

**麦克风仍然被拒？** 必须 HTTPS 或 localhost；局域网 IP + HTTP 会被浏览器直接禁用。页面上的黄色面板有排查步骤。

**多副本怎么限流？** 当前限流是单进程内存；多副本要换 Redis 计数，或把限流放到网关层。

**回答慢/内存高？** 单进程 ONNX + 索引用约 1GB 内存；不要开多个 worker，先限流。
