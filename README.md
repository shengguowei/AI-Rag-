# AI 知识库 · 本地 RAG Demo

把一本 **551 条、约 139 万字**的 AI 全栈知识库，切成 **4,285 个结构化片段**，用 **BM25 + bge-small-zh** 做混合检索；答案必须带回链引用，引用或数字对不上就降级为原文。

也可以直接对着麦克风说一句：浏览器负责听，后端用「温柔语气契约」回答，再由浏览器读出来。没有大模型 Key 也能跑：默认进入**检索模式**，直接展示最相关的原文片段与打分；配置 Key 后进入**问答模式**，按 JSON 契约生成带 `[n]` 引用的回答，并做引用回链、数字一致、专名核验。

> **在线演示（GitHub Pages，静态快照）**：<https://shengguowei.github.io/AI-Rag-/>
>
> 浏览器直接打开，点页面上的示例问题即可；未收录的问题会明确提示。需要任意提问、完整 RAG + 大模型，请用仓库里的 Docker 版。

![首页](docs/screenshots/01-home.png)

## 这个 Demo 有什么不同

- **不是「上传 PDF 问一句」的玩具**：数据来自结构化知识库（26 分类 / 168 组 / 551 条），切分按「小节」而不是按字数，表格、代码、术语分别处理。
- **答案可核对**：每个 `[n]` 都能点回原文片段；校验器检查编号越界、摘录改写、数字无出处，失败先重试一次，仍失败就降级为原文而不是硬答。
- **本地优先**：嵌入与检索在本机完成，资料不出机；生成模型可选 DeepSeek / Qwen / Ollama。
- **有评测**：150 道自建题（130 单点、10 跨条、10 库外，覆盖 26/26 分类），`python -m kbrag eval` 可复现。

![问答与出处](docs/screenshots/02-answer.png)

## 能力一览

| 能力 | 实现 |
|---|---|
| 结构感知切分 | 小节级切分；长节按段落二次切；表格重复表头；代码独立成块；术语一条一块 |
| 混合检索 | BM25（标题权重 ×2）+ bge-small-zh-v1.5 向量 + RRF 融合 + 标题命中加成 + MMR 去重 |
| 查询改写 | 首次低置信或模型拒答时，改写 1~3 条查询再检索；正常问题不多一次调用 |
| 过滤 | 分类（26 个）、难度（入门/进阶/实战） |
| 拒答 | 向量、BM25、RRF 三信号同时偏低才拒答，阈值在 `eval/` 上校准 |
| 生成契约 | JSON：`answer` / `quotes` / `abstain`；先摘录后作答，逐句 `[n]` |
| 输出校验 | 引用越界、摘录逐字匹配、数字必须在所引片段中、反引号专名核验 |
| 确定性修复 | 校验失败时先删无出处数字句、丢掉不匹配摘录，再重新校验；仍失败才降级 |
| 降级 | 校验失败重试 1 次 → 仍失败降级为原文；模型不可用同样降级 |
| 语音提问 | 浏览器 `SpeechRecognition`（zh-CN）→ 文本 → 同一套检索/生成/校验 |
| 温柔朗读 | `tone=gentle` 提示词 + `SpeechSynthesis` 中文女声；可自动读、可停止 |
| 访问控制 | `DEMO_TOKEN` 访问码 + 单 IP 20 次/分 + 每日 300 次；`DEMO_MODE=1` 关闭 `/docs` |
| API 设置 | 页面右上角「⚙ API 设置」填 Base URL / 模型 / Key，保存前先调一次模型验证，成功才切换 |
| 可观测 | 每次返回检索/生成耗时、命中片段、dense/BM25/RRF 分数 |

## 快速开始

```bash
# 1. 安装（Python 3.10+）
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate
pip install -r requirements.txt

# 2. 可选：配置大模型。不配也能启动，进入检索模式
cp .env.example .env
# 编辑 .env，填入 DEEPSEEK_API_KEY

# 3. 启动
python -m kbrag serve
```

打开 <http://127.0.0.1:8000>。

右上角有 **「⚙ API 设置」**：填写 Base URL、模型名、API Key，点「保存并验证」。后端会先发一次最小模型请求（大约 1 秒），成功后才替换当前配置；本地运行时还会写回 `.env`，Docker 未挂载 `.env` 时只在当前进程生效。Key 不会返回前端。

### Windows 安装包（无需 Python / Docker）

打包产物：

- `AIKB-Setup.exe`：一键安装（per-user），装完自动启动
- `AI知识库-portable.zip`：免安装，解压后双击 `AI知识库.exe`

两者都内置索引和嵌入模型，首次启动不下载。它们体积较大（安装包约 114MB、ZIP 约 147MB），不提交到 Git；构建方法见 [`packaging/README.md`](packaging/README.md)。

> exe 未做代码签名，Windows SmartScreen / 企业 AppLocker 可能提示或拦截；被拦时用便携 ZIP，或把安装包移到纯 ASCII 路径（如 `D:\`、`C:\Users\Public`）再运行。

### Docker 一键启动（Windows）

在仓库根目录双击 [`一键启动.bat`](一键启动.bat)：- 自动检查并启动 Docker Desktop；没装会询问是否通过 winget 自动安装
- 本地没有镜像时，先拉 `ghcr.io/shengguowei/ai-rag:latest`，失败再本地构建
- 创建/复用 `ai-kb-rag` 容器，等待健康检查，自动打开浏览器
- 首次运行会生成访问码，保存在 `.demo_token`（已 gitignore）
- 可选同时开一个公网临时隧道（新窗口里会打印 `https://...` 地址）

不需要安装 Python；只需要 Docker Desktop。首次拉取镜像约 1GB，之后启动几秒。

首次启动会自动构建索引：需要下载约 90MB 的嵌入模型（默认走 `hf-mirror.com` 镜像），CPU 编码约 **7 分钟**。之后启动只需几秒。

> 语音提问需要 **Chrome / Edge** 和麦克风权限；首次点麦克风时浏览器会弹权限框。Firefox 不支持 Web Speech 识别，Safari 支持不完整，可直接用文字输入。

Windows 一键：`.\run.ps1`；macOS / Linux：`./run.sh`。

### 命令行

```bash
python -m kbrag ask "幻觉治理的五道闸门是什么？"   # 终端问答
python -m kbrag ask "pgvector 的索引类型怎么选？" --mode bm25
python -m kbrag eval                              # 跑 150 题评测，写 eval/report.json
python -m kbrag build --force                     # 重建索引
python -m kbrag export                            # 从知识库源码重新导出 chunks（开发者）
# 重新 export 后，记得重建索引：
python -m kbrag build --force
```

### 接入其他模型

任何 OpenAI 兼容服务都行，只改三个环境变量：

```dotenv
# DeepSeek（默认）
DEEPSEEK_API_KEY=sk-...

# 通义百炼
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_MODEL=qwen-plus
LLM_API_KEY=sk-...

# 本地 Ollama
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=qwen2.5:7b-instruct
LLM_API_KEY=ollama
```

服务启动时会在 `api/meta` 里显示 `llm.ready`；未配置时前端顶部显示「检索模式（未配置 Key）」。

### 发布到 GitHub

仓库已按「可直接上传」准备：`.gitignore` 排除了索引、模型缓存与 `.env`，`data/chunks.jsonl` 已提交（约 5MB）。本地 `.git` 已初始化并提交到 `main`，只需添加远程地址：

```bash
git remote add origin https://github.com/<you>/ai-kb-rag.git
git push -u origin main
```

> 本机没有可用的系统 Git；可以用 GitHub Desktop 打开该目录后直接 Publish，或安装 Git 后执行上面的命令。提交作者目前是占位身份 `AI KB Demo <demo@local>`，推送前可改成你自己的。

> 如果要把 Demo 直接公开，请先确认 `data/chunks.jsonl` 里的知识内容可以公开；不想公开就删掉它，让使用者自行 `export`。

## 语音问答：说一句，温柔地答

链路很短，但分层很清楚：

```text
麦克风
  → 浏览器 SpeechRecognition（zh-CN，interim 结果实时回填）
  → 同一套 /api/ask（检索 → 生成 → 校验 → 降级）
  → speech_text（去掉 Markdown/引用编号/代码/表格）
  → 浏览器 SpeechSynthesis（优先中文女声）
```

**听**：点麦克风按钮开始，说完自动提交；中间结果会实时写进输入框，识别失败会提示权限、设备或网络原因。

**答**：请求带 `tone=gentle`，系统提示词追加一段语气要求——先接住问题，再给结论；少用命令式；资料没有就温和而明确地说没有。引用与校验规则不变。

**读**：优先选 `zh-CN` 女声（Xiaoxiao / Huihui 等），`rate=0.94`、`pitch=1.05`；回答后自动朗读，也可以点「停止」或关掉「温柔朗读」。朗读文本由后端生成，不会把 `[1]`、表格竖线、代码块念出来。若浏览器拦截自动播放，点一下「朗读」即可，这是浏览器策略而不是失败。

**隐私边界**：

- `SpeechRecognition` 的具体实现由浏览器决定，Chrome / Edge 可能把音频发到厂商的识别服务；如果要求音频绝不出机，请用文字输入，或后续换成服务端本地 ASR（如 faster-whisper）。
- `SpeechSynthesis` 使用操作系统本地语音，通常不联网。

![语音入口与朗读控制](docs/screenshots/06-voice.png)

## 公开 Demo / 其他机器

同一份 Docker 镜像可以跑在 Hugging Face Spaces、VPS 或内网机器上；索引和嵌入模型会烘进镜像，冷启动不需要重建。

```bash
docker compose up -d --build
# 域名 + HTTPS（Caddy 自动证书）
DOMAIN=demo.example.com docker compose --profile https up -d --build
```

公开部署必须：

```dotenv
DEEPSEEK_API_KEY=sk-xxx   # 用平台 Secret，不要进 Git
DEMO_TOKEN=your-code      # 访问码；浏览器首次提问会弹输入框
DEMO_MODE=1               # 关闭 /docs
TRUST_PROXY=1             # 在 Caddy/Nginx 后面时设 1
```

分享链接可以直接带访问码，访客打开后会自动写入 `sessionStorage`，不用手输：

```text
https://your-demo.example.com/?demo=your-code
```

### 可复用 Docker 镜像

`main` 每次推送都会由 GitHub Actions 构建并发布镜像（`.github/workflows/docker-publish.yml`）：

```text
ghcr.io/shengguowei/ai-rag:latest
```

任何装了 Docker 的机器都可以直接跑：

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

Windows 一键：

```powershell
$env:DEMO_TOKEN="your-code"
.\scripts\deploy.ps1 -Port 8080
```

Linux/macOS：

```bash
DEMO_TOKEN=your-code ./scripts/deploy.sh
```

> GHCR 包默认可能是 private。公开给访问者/托管平台拉取时，到 GitHub 的 Packages 页面把 `ai-rag` 设为 public；private 包需要先 `docker login ghcr.io`。

Hugging Face Spaces 选 Docker Space，配好 Secret/Variable 即可；完整步骤、离线镜像、上线检查清单见 [`docs/DEPLOY.md`](docs/DEPLOY.md)。

> 麦克风只在 `localhost` 或 HTTPS 下可用；局域网 `http://IP:8000` 会被浏览器禁用。

## 评测结果

**150 题**，覆盖 **26/26 个分类**：130 单点 + 10 跨条 + 10 库外。`python -m kbrag eval` 复现检索层；`python -m kbrag eval --with-answers --judge` 复现回答层。

### 检索层

| 指标 | 结果 | 说明 |
|---|---|---|
| 题数 | 150 | 130 单点 + 10 跨条 + 10 库外 |
| hit@5 | **97.1%** | 期望条目出现在前 5 |
| recall@5 | **95.7%** | 跨条问题的期望条目覆盖率 |
| MRR@10 | **0.879** | 第一个正确条目的平均倒数排名 |
| 误拒率 | **1.4%** | 可答问题被三信号阈值拒掉 |
| 拒答准确率 | **70%** | 仅阈值层：10 道库外题拒掉 7 道 |
| 检索延迟 | **p50 33.0ms / p95 50.0ms** | CPU、单条查询、索引常驻内存 |

### 回答层（真实 DeepSeek 调用）

| 指标 | 结果 | 说明 |
|---|---|---|
| 可答问题生成成功 | **139 / 140** | 其余 1 条校验失败降级，无拒答 |
| 库外问题拒答 | **10 / 10** | LLM 层全部 `mode=abstain` |
| 引用校验通过 | **100%** | 编号、摘录、数字、专名规则全部通过 |
| 数字一致 | **95.9%** | 含数字答案中的数字有出处比例 |
| 断言支撑率 | **99.5%** | 996 个带 `[n]` 的句子，991 个词面重合达标（代理指标） |
| 模型自审 | **125 pass / 14 partial / 0 fail** | 同模型审核，仅作筛查 |
| 误拒率 | **0%** | 140 道可答题全部生成或降级 |
| 拒答准确率 | **100%** | 10 道库外题全部拒答 |
| 回答延迟 | **p50 2.7s / p95 4.9s** | 含检索 + 改写 + 生成 + 校验（不含自审） |
| 用量 | **375k tokens** | 生成侧约 ¥0.85，审核另计 |

### 人工抽检（20 条，定向覆盖全部 partial 与降级样本）

| 结论 | 数量 | 说明 |
|---|---|---|
| pass | 5 | 事实有依据、回答切题 |
| partial | 14 | 有依据但存在过度外推、引用归属或遗漏 |
| fail | 1 | 1 条校验失败降级 |

说明：

- 这是**自建评测集**，不是公开 benchmark；单点题由知识库主题生成，跨条/库外题人工编写，难度不等于真实用户分布。
- 检索层 97.1% 仍有 4 条漏召回：`s019`、`s044`、`s055`、`s103`。注意：`s103` 在**回答层已通过查询改写救回**；检索 eval 直接调 `index.search`，不走改写，所以仍记为 miss。
- 拒答准确率 70% 是**阈值层**的结果；到 LLM 层 10/10 全部拒答，可答误拒为 **0**。
- 断言支撑率是**词面重合代理**，不是 NLI；它能抓「引错段」，但会放过同义改写，也会误伤高度概括的句子。
- 自审与生成同模型，存在自我背书偏差；人工抽检**全部挑了 partial 与降级样本**，25% 的通过率不代表整体通过率。
- 人工抽检暴露的主要问题不是「编事实」，而是**过度外推**：答案常把相邻条目的结论补进当前问题，或把「资料没覆盖」说成「资料就是这样」。
- 查询改写只在**低置信或模型拒答**时触发；正常问题不会多一次模型调用。

> 旧版 53 题的结果保留在 `eval/questions_v1.jsonl` / `eval/answers_v1.jsonl`，便于对比，不再作为主结论。

## 架构

```mermaid
flowchart LR
  A["知识库源码<br/>551 条 / 26 分类"] --> B["export.py<br/>结构感知切分"]
  B --> C["chunks.jsonl<br/>4,285 块"]
  C --> D["bge-small-zh<br/>512 维向量"]
  C --> E["BM25<br/>标题权重 ×2"]
  D --> F["RRF 融合<br/>标题加成 + MMR"]
  E --> F
  F --> G{"三信号拒答"}
  G -->|低置信| H["拒答<br/>资料中未找到"]
  G -->|正常| I["LLM<br/>JSON 契约"]
  I --> J["校验<br/>引用 / 数字 / 专名"]
  J -->|通过| K["带 [n] 的回答"]
  J -->|失败| L["重试 1 次<br/>仍失败降级原文"]
```

## 关键设计

### 1. 切分：按小节，不按字数

每个小节的目标长度 460 字（embedding 模型上限 512 token），只有超长小节才二次切分。全库 4,285 块，平均 324 字，最长 947 字（代码块）。这样做的原因：

- 本库小节中位数只有 242 字，天然「一节一义」，硬切会切断定义与例子；
- 表格整块保留并重复表头，避免跨页/跨行丢语义；
- 代码块单独成块（中位 635 字），避免正文把代码截断；
- 术语库 459 条术语一条一块，`t / en / short / detail / scene / warn` 全进索引。

### 2. 检索：BM25 与向量各管一段

- BM25 对专名、型号、API 名更敏感（`pgvector`、`HNSW`、`top_k`），向量对口语化改写更稳；
- BM25 文档里标题路径重复两次，让「主题词出现在标题」的块排得更靠前；
- RRF（k=60）融合两路，再给标题命中加最多 0.005 的加成；
- MMR（λ=0.82）避免同一主题占满上下文，同时限制每个条目最多 2 块。

### 2.1 查询改写：只在必要时多一次调用

- 首次检索低置信，或 LLM 认为资料不足时，才让模型把问题改写成 1~3 条检索式；
- 改写查询按「向量 + BM25 标题命中」综合选优，只有明显更好才替换原检索结果；
- 改写后会再跑一次生成；如果模型仍说资料不足，就拒答。
- 正常问题不触发改写，避免每条都多一次模型调用。

### 3. 拒答：三个信号同时低才拒

只用余弦阈值会误杀「语义泛但确实有答案」的问题。这里用三个条件同时成立才拒：

```yaml
abstain_dense: 0.58   # top1 向量相似度
abstain_bm25: 20.0    # top1 BM25 分数
abstain_rrf: 0.033    # top1 融合分
```

在 150 题上：阈值层的库外拒答是 7/10、可答误拒 1.4%；到 LLM 层库外 10/10 全部拒答，可答误拒 **0%**（1 条校验失败降级）。阈值必须按语料重新校准（`python scripts/calibrate.py` 会打印分布与误判）。

### 4. 生成：把「不要编造」写成契约

模型输出固定 JSON，`quotes` 必须逐字摘自资料；每个事实句带 `[n]`；资料不足时 `abstain=true`。完整提示词在 [`kbrag/prompt.py`](kbrag/prompt.py)。

### 5. 校验：程序能证明的事才阻断

- 引用编号越界 → 错误；
- `quotes` 与原文不逐字匹配 → 错误（归一化全半角、空白、Markdown 符号后比对）；
- 答案中的数字不在所引片段中 → 错误（年份/百分比严格，1–10 的小整数只告警）；
- 反引号里的专名不在所引片段中 → 告警；
- 失败先重试 1 次，仍失败降级为原文，**不展示未通过校验的生成结果**。

### 6. 降级路径

| 情况 | 行为 |
|---|---|
| 未配置 LLM Key | 检索模式：展示原文片段与打分 |
| LLM 调用失败（401/超时/限流） | 降级检索模式，前端提示原因类别 |
| 校验不通过 | 重试 1 次；仍不通过降级检索模式，附校验错误 |
| 三信号低置信 | 检索模式：拒答；LLM 模式：先查询改写，再让模型判断是否拒答 |
| 无召回 | 拒答 |

## 项目结构

```
ai-kb-rag/
├─ Dockerfile / compose.yaml / deploy/Caddyfile
├─ requirements.txt / requirements.lock
├─ kbrag/
│  ├─ export.py      # 知识库源码 → chunks.jsonl
│  ├─ store.py       # 向量 + BM25 索引、混合检索、MMR
│  ├─ rewrite.py     # 低置信查询改写
│  ├─ pipeline.py    # 检索 → 生成 → 校验 → 降级
│  ├─ prompt.py      # JSON 契约与提示词
│  ├─ verify.py      # 引用 / 数字 / 专名 / 断言校验
│  ├─ llm.py         # OpenAI 兼容 HTTP 客户端
│  ├─ guard.py       # 访问码 / 限流 / 每日预算
│  ├─ evaluate.py    # 评测
│  ├─ server.py      # FastAPI + 静态前端
│  └─ cli.py         # export / build / ask / serve / eval
├─ web/              # 零依赖前端（原生 JS/CSS）
├─ data/
│  ├─ chunks.jsonl   # 已提交，4,285 块
│  └─ index/         # 构建产物（gitignore）
├─ eval/
│  ├─ questions.jsonl      # 150 题
│  ├─ answers.jsonl        # 逐题回答与判定
│  ├─ human_review.jsonl   # 20 条人工抽检
│  └─ report.json
├─ tests/            # 32 个测试
├─ scripts/          # 出题、校准、抽检、截图、mock LLM
└─ docs/screenshots/
```

## 配置

主要项在 [`config.yaml`](config.yaml)：

| 配置 | 默认 | 说明 |
|---|---|---|
| `embedding.model` | `BAAI/bge-small-zh-v1.5` | 512 维，CPU 可跑 |
| `embedding.hf_endpoint` | `https://hf-mirror.com` | 国内下载镜像 |
| `retrieval.final_k` | 6 | 喂给 LLM 的片段数 |
| `retrieval.max_per_topic` | 2 | 同一主题最多几块 |
| `retrieval.mmr_lambda` | 0.82 | 越大越偏相关性 |
| `llm.base_url` / `model` | DeepSeek | 可被环境变量覆盖 |
| `kb.public_url` | 空 | 配置后「原文」按钮可跳回知识库页面 |

## 已验证

- `pytest`：32 passed（切分、校验、语音文本、查询改写、检索、Pipeline、数据完整性、访问控制）。
- Docker：`ai-kb-rag:test` 约 981MB，容器 `healthy`；`/docs` 404、无访问码 401、正确访问码 200。
- 访问控制：`DEMO_TOKEN` 校验、单 IP 限流、每日预算、`/api/health` 不限额，均有单元测试。
- 语音 UI 冒烟：`scripts/check_voice.py` 验证麦克风按钮、温柔朗读开关、朗读按钮与页面无 JS 报错（无头浏览器不测真实收音）。
- LLM 链路：真实 DeepSeek 调用跑通 150 题（139 生成 + 10 拒答 + 1 降级）；失败路径用 [`scripts/mock_llm.py`](scripts/mock_llm.py) 验证——改写摘录被拦下并降级，401/超时同样降级。
- 评测：`python -m kbrag eval` 复现检索层；`python -m kbrag eval --with-answers --judge` 复现回答层。
- 首条查询延迟：索引常驻后 p50 约 33ms（已预热 jieba 与 ONNX session）。

## 限制与后续

- **没有重排模型**：为了控制仓库体积，默认不加 cross-encoder；加 `bge-reranker-base` 通常能把 top1 再抬一截，代价是 1GB 模型与 20–50ms 延迟。
- **4,285 块用 numpy 全量打分**：百万级需要换 pgvector / Milvus / Qdrant，当前实现故意保持在「一个文件就能看懂」的规模。
- **仍有 1 条降级**：`s079` 的摘录被模型改写，重试与确定性修复后仍不匹配，按规则降级为原文，不展示未校验答案。
- **评测集仍需扩充与复核**：150 题已覆盖 26/26 分类，但单点题由主题生成、人工只定向抽检了 20 条；回答级仍以「程序校验 + 同模型自审 + 定向人工抽检」为主，还没有全量人工标注。
- **普通 eval 会覆盖回答报告**：`python -m kbrag eval` 只写检索层并覆盖 `eval/report.json`；回答层要用 `python -m kbrag eval --with-answers --judge` 重新生成。
- **单机单进程**：没有登录、限流、多租户；仅作为本地 Demo，不要直接暴露公网。
- **语音识别受环境影响**：口音、噪声、专业缩写（如 `pgvector`）都可能识别错；识别结果会先落到输入框，可以直接改字再提问。
- **浏览器兼容性**：Chrome / Edge 最稳，Firefox 不支持识别，Safari 支持不完整；语音识别在离线或企业网络下可能不可用。
- **没有服务端 ASR/TTS**：音频链路完全交给浏览器；如果要求音频不出机，应换成 faster-whisper 等本地 ASR，成本是模型与延迟。
- **温柔语气依赖 LLM**：检索模式下只有温和的引导语；真正的「像同事一样解释」需要配置生成模型。
- **知识有时效**：内容截至 2026-11；提示词里已要求「资料与记忆冲突时以资料为准」。

## 数据与版权

- 知识内容来自「AI 全栈知识库」（2026-11），版权归原作者；本仓库仅用于 RAG Demo 展示。
- `data/chunks.jsonl` 是知识库正文的派生数据，随仓库提交以便开箱即用；如不希望公开，删除该文件并自行运行 `export`。
- 代码可自由用于学习与演示；商用前请自行确认内容授权。

## 截图

| 首页 | 问答 |
|---|---|
| ![首页](docs/screenshots/01-home.png) | ![问答](docs/screenshots/03-answer-rag.png) |

| 语音入口 + 朗读控制 | 库外问题拒答 |
|---|---|
| ![语音](docs/screenshots/06-voice.png) | ![拒答](docs/screenshots/05-abstain.png) |

移动端：

<img src="docs/screenshots/04-mobile.png" width="360" alt="移动端">



