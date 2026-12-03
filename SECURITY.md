# 安全说明

## 密钥

- `DEEPSEEK_API_KEY` 只放在本地 `.env` 或部署平台的 Secret，不提交到 Git。
- 公开部署前请轮换一次 Key；任何在聊天、日志、截图里出现过的 Key 都视为已泄露。
- `.env` 已被 `.gitignore` / `.dockerignore` 排除。

## 公开 Demo 的防护

服务端提供三件最小防护（`kbrag/guard.py`）：

1. **访问码**：设置 `DEMO_TOKEN` 后，`/api/ask` 必须带 `X-Demo-Token` 或 `Authorization: Bearer`，否则 401。
2. **单 IP 限流**：默认 20 次/分钟，超出 429。
3. **每日请求预算**：默认 300 次/天，超出 429。

`DEMO_MODE=1` 会关闭 `/docs`、`/redoc` 和 `/openapi.json`。

这些是**单进程内存实现**，适合 Demo；多副本部署请换成 Redis 或网关限流。

## 数据与内容

- `data/chunks.jsonl` 是知识库正文的派生数据；仓库公开等于内容公开，请确认版权后再推。
- `eval/answers.jsonl`、`eval/human_review.jsonl` 包含模型回答与人工判定，不含 API Key；公开前建议快速扫一遍是否有敏感问题。

## 上报问题

发现密钥泄露或滥用，请先：

1. 在模型平台吊销/轮换 Key；
2. 修改 `DEMO_TOKEN`；
3. 检查访问日志与账单；
4. 必要时暂停 Demo。
