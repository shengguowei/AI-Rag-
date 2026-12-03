# GitHub Pages 在线演示

这个目录是**纯静态**的在线 Demo，由 GitHub Pages 托管，不需要后端、数据库或 API Key。

## 它怎么工作

- `api-snapshot.json`：从真实运行的服务录制下来的 `/api/meta` 与 `/api/ask` 响应
- `snapshot.js`：在页面加载时包装 `window.fetch`
  - 命中 `/api/meta` → 直接返回快照
  - 命中 `/api/ask` → 按问题查快照；命中就返回真实回答，未命中返回明确的「静态快照未收录」提示
  - 一个网络请求都不会发到后端
- `app.js` / `style.css` / `index.html`：复用主应用的 UI；语音输入、温柔朗读仍然可用

因此它**不会挂、不花钱、不需要部署后端**；代价是回答冻结在录制那一刻，且只能回答已录制的问题。

## 录制快照

先在本机启动真实服务（Docker 版）：

```bash
docker compose -f compose.deploy.yaml up -d
```

然后：

```bash
# Windows PowerShell
$env:DEMO_BASE_URL="http://127.0.0.1:8080"
$env:DEMO_TOKEN="your-code"
python demo/record_snapshot.py

# macOS / Linux
DEMO_BASE_URL=http://127.0.0.1:8080 DEMO_TOKEN=your-code python demo/record_snapshot.py
```

脚本会逐题调用真实的 `/api/ask`，保存回答、引用和耗时；当前录制 20 条，覆盖开头 6 个示例和不同分类。想增加问题，编辑 `record_snapshot.py` 里的 `load_questions()`。

## 验证

本地：

```bash
python demo/verify_demo.py
```

部署后：

```bash
python demo/verify_demo.py --url https://shengguowei.github.io/AI-Rag-/
```

## 页面更新

`main` 推送后 `.github/workflows/pages.yml` 会把 `demo/` 发布到 GitHub Pages。页面没有构建步骤，改完
`demo/` 里的文件、重新录制快照即可。

## 限制

- 只有已录制的问题能返回完整 LLM 回答；未录制会提示，不会伪造。
- 快照数据是只读的，写操作/新问题不会影响服务端。
- 语音识别依赖浏览器（Chrome/Edge）和 HTTPS；GitHub Pages 默认 HTTPS，可用。
- 需要任意提问、完整 RAG，请用仓库根目录的 Docker 版。
