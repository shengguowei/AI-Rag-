/* AI 知识库 · 本地 RAG Demo（无框架、无外部依赖） */
(function () {
  "use strict";

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  const state = {
    meta: null,
    mode: "hybrid",
    busy: false,
    last: null,
    voice: {
      sr: null,
      supported: false,
      listening: false,
      speaking: false,
      autoRead: true,
      voices: [],
      voice: null,
    },
  };

  const MODE_LABEL = {
    llm: ["LLM 生成", "llm"],
    extractive: ["检索模式", "extractive"],
    abstain: ["已拒答", "abstain"],
    error: ["出错", "bad"],
  };

  const TYPE_LABEL = {
    text: "正文", table: "表格", code: "代码", list: "清单",
    steps: "步骤", callout: "提示", term: "术语", quote: "引用",
  };

  // ---------------------------------------------------------------- utils
  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function num(value) {
    return Number(value || 0).toLocaleString("en-US");
  }

  function pct(value) {
    return (Number(value || 0) * 100).toFixed(1).replace(/\.0$/, "");
  }

  function toast(message) {
    const el = $("#toast");
    el.textContent = message;
    el.classList.remove("hidden");
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => el.classList.add("hidden"), 3200);
  }

  const demoFromUrl = new URLSearchParams(location.search).get("demo");
  if (demoFromUrl) sessionStorage.setItem("demo_token", demoFromUrl.trim());

  async function apiFetch(url, options) {
    const opts = options || {};
    const headers = new Headers(opts.headers || {});
    const saved = sessionStorage.getItem("demo_token");
    if (saved) headers.set("X-Demo-Token", saved);
    let response = await fetch(url, Object.assign({}, opts, { headers }));
    if (response.status === 401) {
      const entered = window.prompt("这个演示需要访问码，请输入 DEMO_TOKEN：");
      if (entered && entered.trim()) {
        sessionStorage.setItem("demo_token", entered.trim());
        headers.set("X-Demo-Token", entered.trim());
        response = await fetch(url, Object.assign({}, opts, { headers }));
      }
    }
    return response;
  }

  function inline(text) {
    // text 已经过 esc，这里只处理行内语法
    const parts = text.split(/(`[^`\n]+`)/g);
    return parts.map((part) => {
      if (part.length > 1 && part[0] === "`" && part[part.length - 1] === "`") {
        return "<code>" + part.slice(1, -1) + "</code>";
      }
      let out = part.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
      out = out.replace(/\[(\d{1,2})\]/g, (m, n) =>
        '<button class="cite" type="button" data-n="' + n +
        '" title="跳转到第 ' + n + " 段资料\">" + n + "</button>");
      return out;
    }).join("");
  }

  function splitRow(line) {
    return line.trim().replace(/^\|/, "").replace(/\|$/, "")
      .split("|").map((cell) => cell.trim());
  }

  function renderMarkdown(markdown) {
    const lines = esc(markdown || "").replace(/\r\n/g, "\n").split("\n");
    const out = [];
    let i = 0;

    while (i < lines.length) {
      const line = lines[i];

      if (/^\s*```/.test(line)) {
        const lang = line.replace(/^\s*```/, "").trim();
        const buf = [];
        i += 1;
        while (i < lines.length && !/^\s*```/.test(lines[i])) {
          buf.push(lines[i]);
          i += 1;
        }
        i += 1;
        out.push('<pre><code class="lang-' + esc(lang) + '">' + buf.join("\n") + "</code></pre>");
        continue;
      }

      if (/^\s*#{1,4}\s+/.test(line)) {
        out.push("<h4>" + inline(line.replace(/^\s*#{1,4}\s+/, "")) + "</h4>");
        i += 1;
        continue;
      }

      if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length &&
          /^\s*\|[\s:|-]+\|?\s*$/.test(lines[i + 1])) {
        const head = splitRow(line);
        i += 2;
        const rows = [];
        while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) {
          rows.push(splitRow(lines[i]));
          i += 1;
        }
        out.push(
          "<table><thead><tr>" +
          head.map((c) => "<th>" + inline(c) + "</th>").join("") +
          "</tr></thead><tbody>" +
          rows.map((row) => "<tr>" + row.map((c) => "<td>" + inline(c) + "</td>").join("") + "</tr>").join("") +
          "</tbody></table>"
        );
        continue;
      }

      if (/^\s*[-*]\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
          items.push(lines[i].replace(/^\s*[-*]\s+/, ""));
          i += 1;
        }
        out.push("<ul>" + items.map((x) => "<li>" + inline(x) + "</li>").join("") + "</ul>");
        continue;
      }

      if (/^\s*\d+[.、)]\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*\d+[.、)]\s+/.test(lines[i])) {
          items.push(lines[i].replace(/^\s*\d+[.、)]\s+/, ""));
          i += 1;
        }
        out.push("<ol>" + items.map((x) => "<li>" + inline(x) + "</li>").join("") + "</ol>");
        continue;
      }

      if (/^\s*>\s?/.test(line)) {
        const buf = [];
        while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
          buf.push(lines[i].replace(/^\s*>\s?/, ""));
          i += 1;
        }
        out.push("<blockquote>" + buf.map(inline).join("<br>") + "</blockquote>");
        continue;
      }

      if (!line.trim()) {
        i += 1;
        continue;
      }

      const buf = [line];
      i += 1;
      while (i < lines.length && lines[i].trim() &&
             !/^\s*(```|#{1,4}\s|\||[-*]\s|\d+[.、)]\s|>)/.test(lines[i])) {
        buf.push(lines[i]);
        i += 1;
      }
      out.push("<p>" + inline(buf.join(" ")) + "</p>");
    }
    return out.join("");
  }

  function highlight(text, terms) {
    let out = esc(text);
    const unique = Array.from(new Set(terms || []))
      .filter((t) => t && t.length >= 2)
      .sort((a, b) => b.length - a.length)
      .slice(0, 8);
    unique.forEach((term) => {
      const safe = term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      out = out.replace(new RegExp(safe, "gi"), (m) => "<mark>" + m + "</mark>");
    });
    return out;
  }

  function tag(text, cls) {
    return '<span class="tag' + (cls ? " " + cls : "") + '">' + esc(text) + "</span>";
  }

  function shortTitle(path) {
    const parts = String(path || "").split(" › ").filter(Boolean);
    const out = [];
    parts.forEach((part) => {
      if (out[out.length - 1] !== part) out.push(part);
    });
    return out.join(" › ");
  }

  function plainSnippet(text) {
    return String(text || "")
      .replace(/```[a-zA-Z0-9+#-]*\n?/g, "")
      .replace(/```/g, "")
      .split("\n")
      .map((line) => line.trim())
      .filter((line) => line && !/^\|?[\s:|-]+\|?$/.test(line))
      .map((line) => line.replace(/\|/g, " ").replace(/^#+\s*/, "").trim())
      .join(" ");
  }

  // ---------------------------------------------------------------- init
  function setupSettings() {
    const modal = $("#settingsModal");
    const button = $("#settingsBtn");
    if (!modal || !button) return;
    const base = $("#setBase");
    const model = $("#setModel");
    const key = $("#setKey");
    const status = $("#settingsStatus");
    const save = $("#settingsSave");

    function showStatus(text, kind) {
      status.textContent = text;
      status.className = "settings-status" + (kind ? " " + kind : "");
    }
    function close() {
      modal.classList.add("hidden");
    }
    async function open() {
      showStatus("");
      key.value = "";
      try {
        const res = await fetch("/api/settings");
        if (!res.ok) throw new Error("HTTP " + res.status);
        const data = await res.json();
        base.value = data.base_url || "";
        model.value = data.model || "";
        key.placeholder = data.has_key
          ? "已保存（尾号 " + data.key_hint + "），留空不修改"
          : "sk-...";
        modal.classList.remove("hidden");
        setTimeout(() => base.focus(), 50);
      } catch (err) {
        toast("读取 API 设置失败：" + err.message);
      }
    }
    async function saveSettings() {
      const payload = {
        base_url: base.value.trim(),
        model: model.value.trim(),
        api_key: key.value.trim(),
      };
      if (!payload.base_url || !payload.model) {
        showStatus("Base URL 和模型名不能为空", "bad");
        return;
      }
      save.disabled = true;
      showStatus("正在调用一次模型验证…");
      try {
        const res = await fetch("/api/settings/llm", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        let data = {};
        try { data = await res.json(); } catch (err) { data = {}; }
        if (!res.ok) {
          const detail = data.detail;
          const message = detail && typeof detail === "object" ? detail.message : detail;
          showStatus(message || "验证失败", "bad");
          return;
        }
        const name = data.model || payload.model;
        showStatus(
          "连接成功 · " + name + " · " + data.latency_ms + "ms" +
          " · 回复「" + (data.reply || "OK") + "」" +
          (data.persisted ? " · 已写入 .env" : " · 仅当前进程"),
          "ok"
        );
        const pill = $("#pillLlm");
        if (pill) {
          pill.classList.add("on");
          const span = pill.querySelector("span");
          if (span) span.textContent = "LLM · " + name;
        }
        toast("接入成功 · " + name + " · " + data.latency_ms + "ms");
        setTimeout(close, 1400);
      } catch (err) {
        showStatus("验证失败：" + err.message, "bad");
      } finally {
        save.disabled = false;
      }
    }

    button.addEventListener("click", open);
    $("#settingsClose").addEventListener("click", close);
    $("#settingsCancel").addEventListener("click", close);
    modal.addEventListener("click", (event) => {
      if (event.target === modal) close();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !modal.classList.contains("hidden")) close();
    });
    save.addEventListener("click", saveSettings);
    key.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        saveSettings();
      }
    });
  }

  async function init() {
    wireEvents();
    setupSpeech();
    setupVoice();
    setupSettings();
    try {
      const res = await apiFetch("/api/meta");
      if (!res.ok) throw new Error("HTTP " + res.status);
      state.meta = await res.json();
      hydrate();
    } catch (err) {
      $("#pillStats").textContent = "服务未就绪";
      toast("无法连接后端：" + err.message);
    }
  }

  function hydrate() {
    const meta = state.meta;
    const stats = meta.stats || {};

    $("#pillStats").textContent = num(stats.chunks) + " 片段 · " + num(stats.topics) + " 条知识";
    const llm = meta.llm || {};
    const pill = $("#pillLlm");
    pill.classList.toggle("on", !!llm.ready);
    pill.querySelector("span").textContent = llm.ready
      ? "LLM · " + llm.model
      : "检索模式（未配置 Key）";

    $("#statChunks").textContent = num(stats.chunks);
    $("#statTopics").textContent = num(stats.topics);
    $("#statCats").textContent = num(stats.categories);

    const report = meta.eval;
    if (report && report.metrics) {
      $("#statEval").textContent = pct(report.metrics.hit_at_5) + "%";
      $("#statEvalWrap").hidden = false;
      $("#statEvalWrap").title =
        "recall@5 " + pct(report.metrics.recall_at_5) + "% · " +
        "误拒 " + pct(report.metrics.false_refusal_rate) + "% · " +
        "p50 " + report.metrics.latency_ms_p50 + "ms";
    }

    const category = $("#category");
    (meta.categories || []).forEach((item) => {
      const option = document.createElement("option");
      option.value = item.id;
      option.textContent = item.name + "（" + item.count + "）";
      category.appendChild(option);
    });

    const chips = $("#chips");
    (meta.examples || []).slice(0, 5).forEach((question) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "chip";
      button.textContent = question;
      button.addEventListener("click", () => {
        $("#q").value = question;
        ask(question);
      });
      chips.appendChild(button);
    });
    if (meta.examples && meta.examples.length) {
      $("#q").placeholder = "试试：" + meta.examples[0];
    }

    if (!llm.ready) {
      const notice = $("#notice");
      notice.classList.remove("hidden");
      notice.innerHTML =
        "<strong>当前为检索模式</strong>：未检测到 LLM Key。在 <code>.env</code> 里填 " +
        "<code>DEEPSEEK_API_KEY</code> 并重启，即可生成带 <code>[n]</code> 引用的回答。";
    }
  }

  // ---------------------------------------------------------------- ask
  async function ask(question, source) {
    question = (question || "").trim();
    if (!question || state.busy) return;

    state.busy = true;
    $("#askBtn").disabled = true;
    if (state.voice.listening) stopRecognition();
    stopSpeaking();
    document.body.classList.add("searched");
    showLoading(question);

    const payload = {
      question: question,
      category: $("#category").value || null,
      level: $("#level").value || null,
      mode: state.mode,
      tone: "gentle",
    };

    try {
      const res = await apiFetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || "HTTP " + res.status);
      }
      const data = await res.json();
      hideLoading();
      renderResult(data);
    } catch (err) {
      hideLoading();
      $("#intro").classList.remove("hidden");
      toast("请求失败：" + (err.message || err));
    } finally {
      state.busy = false;
      $("#askBtn").disabled = false;
    }
  }

  let loadTimer = null;

  function showLoading(question) {
    $("#intro").classList.add("hidden");
    $("#result").classList.add("hidden");
    $("#loading").classList.remove("hidden");
    const chunks = state.meta ? num(state.meta.stats.chunks) : "";
    $("#loadTip").textContent = "正在检索 " + chunks + " 个片段：" + question.slice(0, 28);

    const steps = $$(".load-steps span");
    steps.forEach((step, index) => { step.className = index === 0 ? "on" : ""; });
    let current = 0;
    clearInterval(loadTimer);
    loadTimer = setInterval(() => {
      current = Math.min(current + 1, 2);
      steps.forEach((step, index) => {
        step.className = index < current ? "done" : index === current ? "on" : "";
      });
      if (current === 2) {
        $("#loadTip").textContent = "正在核对引用与数字…";
      }
    }, 900);
  }

  function hideLoading() {
    clearInterval(loadTimer);
    $("#loading").classList.add("hidden");
  }

  // ---------------------------------------------------------------- render
  function renderResult(data) {
    state.last = data;
    $("#intro").classList.add("hidden");
    $("#result").classList.remove("hidden");

    const mode = MODE_LABEL[data.mode] || ["未知", "abstain"];
    const modeBadge = $("#modeBadge");
    modeBadge.className = "badge " + mode[1];
    modeBadge.textContent = mode[0];

    const checks = data.checks || {};
    let checkClass = "abstain";
    let checkText = "未作答";
    if (data.mode === "llm") {
      checkClass = checks.passed ? "ok" : "bad";
      checkText = checks.passed ? "引用校验通过" : "校验未通过";
    } else if (data.mode === "extractive") {
      checkClass = "warn";
      checkText = "仅检索，未生成";
    } else if (data.mode === "error") {
      checkClass = "bad";
      checkText = "出错";
    }
    const checkBadge = $("#checkBadge");
    checkBadge.className = "badge " + checkClass;
    checkBadge.textContent = checkText;

    const timing = data.timings || {};
    $("#timing").textContent =
      "检索 " + (timing.retrieve_ms || 0) + "ms" +
      (timing.rewrite_ms ? " · 改写 " + timing.rewrite_ms + "ms" : "") +
      (timing.llm_ms ? " · 生成 " + timing.llm_ms + "ms" : "");

    const body = $("#answerBody");
    body.innerHTML = renderMarkdown(data.answer || "");

    renderChecks(data);
    renderSources(data);
    $("#srcCount").textContent = data.mode === "abstain"
      ? "可能相关，未采用"
      : (data.hits || []).length + " 段" +
        ((data.citations || []).length ? " · 引用 " + data.citations.length : "");

    const speech = String(data.speech_text || plainSnippet(data.answer || "")).trim();
    const speakBtn = $("#speakBtn");
    stopSpeaking();
    if (speech && data.mode !== "error") {
      speakBtn.classList.remove("hidden");
      speakBtn.dataset.text = speech;
      if (state.voice.autoRead) {
        clearTimeout(speakTimer);
        speakTimer = setTimeout(() => {
          if (state.voice.autoRead) speak(speech);
        }, 120);
      }
    } else {
      speakBtn.classList.add("hidden");
    }

    if (window.innerWidth < 1000) {
      $("#result").scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  function checkRow(kind, icon, text, detail) {
    return '<div class="check ' + kind + '"><span class="ic">' + icon + "</span><span>" +
      esc(text) + (detail ? " <em>" + esc(detail) + "</em>" : "") + "</span></div>";
  }

  function renderChecks(data) {
    const panel = $("#checkPanel");
    const checks = data.checks || {};
    const stats = checks.stats || {};
    panel.innerHTML = "";

    if (data.mode === "extractive") {
      panel.innerHTML += checkRow("warn", "i", "检索模式：只展示原文片段，未生成答案");
      if (data.note && /降级|失败|校验/.test(data.note)) {
        panel.innerHTML += checkRow("warn", "i", data.note);
      }
      return;
    } else if (data.mode === "abstain") {
      panel.innerHTML += checkRow("warn", "i", "没有足够依据，已拒答（不猜测）");
    } else if (data.mode === "error") {
      panel.innerHTML += checkRow("bad", "!", data.answer || "请求失败");
    } else if (checks.passed) {
      const detail = stats.citations
        ? stats.citations + " 条引用 · " + (stats.quotes || 0) + " 条摘录 · " +
          (stats.matched_numbers || 0) + "/" + (stats.numbers || 0) + " 个数字有出处"
        : "";
      panel.innerHTML += checkRow("ok", "✓", "引用回链 · 数字一致 · 专名核验通过", detail);
    } else {
      const errors = (checks.errors || []).slice(0, 2).join("；");
      panel.innerHTML += checkRow("bad", "!", "生成结果未通过校验，已降级为原文", errors);
    }

    (checks.warnings || []).slice(0, 2).forEach((warning) => {
      panel.innerHTML += checkRow("warn", "!", warning);
    });
  }

  function renderSources(data) {
    const list = $("#sourceList");
    list.innerHTML = "";
    const hits = data.hits || [];
    if (!hits.length) {
      list.innerHTML = '<p class="muted" style="padding:8px 4px">没有检索到相关资料。</p>';
      return;
    }
    const terms = data.terms || [];
    const publicUrl = (state.meta && state.meta.kb && state.meta.kb.public_url) || "";

    hits.forEach((hit) => {
      const article = document.createElement("article");
      article.className = "source" + (hit.used ? " used" : "");
      article.id = "src-" + hit.n;

      const original = publicUrl
        ? '<a href="' + esc(publicUrl + (hit.url || "")) + '" target="_blank" rel="noopener">原文</a>'
        : "";

      article.innerHTML =
        '<div class="src-top"><span class="num">' + hit.n + "</span>" +
        '<div class="src-title">' + esc(shortTitle(hit.title_path)) + "</div></div>" +
        '<div class="src-meta">' + tag(TYPE_LABEL[hit.type] || hit.type, "hot") +
        tag(hit.level) + tag(hit.cat_name) + "</div>" +
        '<p class="snippet">' + highlight(plainSnippet(hit.quote || hit.text), terms) + "</p>" +
        '<div class="score-row"><span>向量 <b>' + Number(hit.score || 0).toFixed(3) + "</b></span>" +
        "<span>BM25 <b>" + Number(hit.bm25 || 0).toFixed(1) + "</b></span>" +
        "<span>RRF <b>" + Number(hit.rrf || 0).toFixed(3) + "</b></span></div>" +
        '<div class="src-actions"><button type="button" data-act="expand">展开全文</button>' +
        original + "</div>" +
        '<div class="full hidden">' + renderMarkdown(hit.text) + "</div>";

      list.appendChild(article);
    });
  }

  // ---------------------------------------------------------------- voice
  let voiceTimer = null;
  let speakTimer = null;

  function showVoiceStatus(text) {
    clearTimeout(voiceTimer);
    $("#voiceText").textContent = text;
    $("#voiceStatus").classList.remove("hidden");
  }

  function showMicHelp(message) {
    if (message) $("#micHelpMsg").textContent = message;
    $("#micHelp").classList.remove("hidden");
  }

  function hideMicHelp() {
    $("#micHelp").classList.add("hidden");
  }

  function hideVoiceStatus(delay) {
    clearTimeout(voiceTimer);
    voiceTimer = setTimeout(() => $("#voiceStatus").classList.add("hidden"), delay || 0);
  }

  function stopRecognition() {
    const rec = state.voice.sr;
    if (rec && state.voice.listening) {
      try { rec.stop(); } catch (err) { /* ignore */ }
    }
  }

  function setupVoice() {
    const mic = $("#micBtn");
    $("#micHelpClose").addEventListener("click", hideMicHelp);
    if (!window.isSecureContext) {
      mic.classList.add("unsupported");
      mic.title = "当前不是 localhost / HTTPS，浏览器禁用麦克风";
      mic.addEventListener("click", () => {
        showMicHelp("当前地址不是 localhost 或 HTTPS，浏览器会直接禁用麦克风。请改用 http://127.0.0.1:8000 打开。");
      });
      return;
    }
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      mic.classList.add("unsupported");
      mic.title = "当前浏览器不支持语音识别（建议 Edge / Chrome）";
      mic.addEventListener("click", () => {
        toast("这个浏览器不支持语音识别，建议用 Edge 或 Chrome，也可以直接打字。");
      });
      return;
    }

    const rec = new SR();
    rec.lang = "zh-CN";
    rec.interimResults = true;
    rec.continuous = false;
    rec.maxAlternatives = 1;
    state.voice.sr = rec;
    state.voice.supported = true;

    rec.onstart = () => {
      state.voice.listening = true;
      mic.classList.add("listening");
      hideMicHelp();
      $("#q").placeholder = "我在听，请慢慢说…";
      showVoiceStatus("我在听，请慢慢说。");
    };

    rec.onresult = (event) => {
      let interim = "";
      let final = "";
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        const transcript = result[0] ? result[0].transcript : "";
        if (result.isFinal) final += transcript;
        else interim += transcript;
      }
      if (interim) {
        $("#q").value = interim;
        showVoiceStatus("我在听：" + interim);
      }
      if (final.trim()) {
        const text = final.trim();
        $("#q").value = text;
        showVoiceStatus("听到了：" + text);
        stopRecognition();
        ask(text, "voice");
      }
    };

    rec.onerror = (event) => {
      state.voice.listening = false;
      mic.classList.remove("listening");
      $("#q").placeholder = "试试：pgvector 的索引类型怎么选？";
      const reason = event.error || "unknown";
      if (reason === "aborted") return;
      const messages = {
        "not-allowed": "麦克风权限被拒绝，请在地址栏允许麦克风后再试。",
        "service-not-allowed": "浏览器禁用了语音识别服务，换 Edge / Chrome 试试。",
        "audio-capture": "没有找到麦克风，检查一下设备。",
        "no-speech": "没有听到声音，靠近麦克风再试一次？",
        network: "语音识别服务连不上（部分浏览器需要联网）。",
      };
      toast(messages[reason] || "语音识别失败了，改用文字输入也可以。");
      if (reason === "not-allowed" || reason === "service-not-allowed" || reason === "audio-capture") {
        showMicHelp(messages[reason] || "麦克风不可用，按下面三步检查权限和地址。");
      }
      hideVoiceStatus(1800);
    };

    rec.onend = () => {
      state.voice.listening = false;
      mic.classList.remove("listening");
      $("#q").placeholder = "试试：pgvector 的索引类型怎么选？";
      hideVoiceStatus(1200);
    };

    mic.addEventListener("click", () => {
      if (state.busy) {
        toast("等这次回答完成，再试语音。");
        return;
      }
      if (state.voice.listening) {
        stopRecognition();
        return;
      }
      try {
        rec.start();
      } catch (err) {
        toast("麦克风启动失败，检查权限后再试。");
      }
    });
  }

  function setupSpeech() {
    if (!("speechSynthesis" in window)) {
      $("#speakBtn").classList.add("hidden");
      return;
    }
    loadVoices();
    window.speechSynthesis.onvoiceschanged = loadVoices;

    $("#speakBtn").addEventListener("click", () => {
      const text = $("#speakBtn").dataset.text || "";
      if (state.voice.speaking) stopSpeaking();
      else speak(text);
    });

    $("#autoRead").addEventListener("change", (event) => {
      state.voice.autoRead = event.target.checked;
      if (!state.voice.autoRead) stopSpeaking();
    });
  }

  function loadVoices() {
    const voices = window.speechSynthesis.getVoices() || [];
    state.voice.voices = voices;
    state.voice.voice = pickVoice(voices);
  }

  function pickVoice(voices) {
    let best = null;
    let bestScore = -1;
    (voices || []).forEach((voice) => {
      const name = String(voice.name || "").toLowerCase();
      const lang = String(voice.lang || "").toLowerCase();
      if (lang.indexOf("zh") !== 0) return;
      let score = 0;
      if (lang.indexOf("cn") > -1 || lang.indexOf("hans") > -1) score += 3;
      if (/female|女|xiaoxiao|xiaoyi|huihui|yaoyao|tingting|lili|meijia/.test(name)) score += 6;
      if (/natural|online|neural/.test(name)) score += 2;
      if (score > bestScore) {
        best = voice;
        bestScore = score;
      }
    });
    return best;
  }

  function splitForSpeech(text) {
    const clean = String(text || "").replace(/\s+/g, " ").trim();
    if (!clean) return [];
    const parts = clean.match(/[^。！？!?；;]+[。！？!?；;]?/g) || [clean];
    const chunks = [];
    let current = "";
    parts.forEach((part) => {
      if (current && current.length + part.length > 90) {
        chunks.push(current);
        current = "";
      }
      current += part;
    });
    if (current) chunks.push(current);
    return chunks;
  }

  function speak(text) {
    if (!("speechSynthesis" in window)) {
      toast("这个浏览器不支持语音朗读。");
      return;
    }
    if (!text) return;
    stopSpeaking();
    const chunks = splitForSpeech(text);
    if (!chunks.length) return;
    const voices = state.voice.voices.length
      ? state.voice.voices
      : (window.speechSynthesis.getVoices() || []);
    if (!voices.length) {
      setSpeaking(false);
      return;
    }
    const voice = state.voice.voice || pickVoice(voices);
    let started = false;
    try {
      chunks.forEach((chunk, index) => {
        const utterance = new SpeechSynthesisUtterance(chunk);
        utterance.lang = "zh-CN";
        utterance.rate = 0.94;
        utterance.pitch = 1.05;
        utterance.volume = 1;
        if (voice) utterance.voice = voice;
        if (index === 0) {
          utterance.onstart = () => {
            started = true;
            setSpeaking(true);
          };
        }
        if (index === chunks.length - 1) {
          utterance.onend = () => setSpeaking(false);
          utterance.onerror = () => setSpeaking(false);
        }
        window.speechSynthesis.speak(utterance);
      });
      setSpeaking(true);
      setTimeout(() => {
        if (!started && !window.speechSynthesis.speaking) setSpeaking(false);
      }, 1200);
    } catch (err) {
      setSpeaking(false);
      toast("朗读启动失败，点「朗读」再试一次。");
    }
  }

  function stopSpeaking() {
    clearTimeout(speakTimer);
    if ("speechSynthesis" in window) {
      try { window.speechSynthesis.cancel(); } catch (err) { /* ignore */ }
    }
    setSpeaking(false);
  }

  function setSpeaking(on) {
    state.voice.speaking = on;
    const button = $("#speakBtn");
    if (!button) return;
    button.classList.toggle("speaking", on);
    button.textContent = on ? "⏹ 停止" : "🔊 朗读";
  }

  // ---------------------------------------------------------------- events
  function wireEvents() {
    $("#askForm").addEventListener("submit", (event) => {
      event.preventDefault();
      ask($("#q").value);
    });

    $("#modeSeg").addEventListener("click", (event) => {
      const button = event.target.closest("button[data-mode]");
      if (!button) return;
      state.mode = button.dataset.mode;
      $$("#modeSeg button").forEach((item) => {
        item.classList.toggle("on", item === button);
      });
      $("#filterHint").textContent = state.mode === "hybrid"
        ? "BM25 + 向量 + RRF"
        : "仅 BM25 · 适合 API 名 / 型号";
    });

    $("#answerBody").addEventListener("click", (event) => {
      const button = event.target.closest(".cite");
      if (!button) return;
      const target = document.getElementById("src-" + button.dataset.n);
      if (!target) {
        toast("第 " + button.dataset.n + " 段资料不在当前结果里");
        return;
      }
      target.scrollIntoView({ behavior: "smooth", block: "center" });
      target.classList.remove("flash");
      void target.offsetWidth;
      target.classList.add("flash");
    });

    $("#sourceList").addEventListener("click", (event) => {
      const button = event.target.closest('[data-act="expand"]');
      if (!button) return;
      const full = button.closest(".source").querySelector(".full");
      const hidden = full.classList.toggle("hidden");
      button.textContent = hidden ? "展开全文" : "收起";
    });

    document.addEventListener("keydown", (event) => {
      const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
      if ((event.key === "k" || event.key === "K") && (event.metaKey || event.ctrlKey)) {
        event.preventDefault();
        $("#q").focus();
      } else if (event.key === "/" && !typing) {
        event.preventDefault();
        $("#q").focus();
      } else if (event.key === "Escape" && typing) {
        document.activeElement.blur();
      }
    });
  }

  init();
})();
