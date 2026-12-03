/*
 * 静态快照层：把 /api/meta 与 /api/ask 的请求拦下来，直接返回仓库里的快照。
 * 与真实服务完全解耦：GitHub Pages 上没有后端，也不会发出任何 API 请求。
 */
(function () {
  const originalFetch = window.fetch.bind(window);
  const snapshotPromise = originalFetch("./api-snapshot.json", { cache: "no-store" })
    .then((response) => (response.ok ? response.json() : null))
    .catch(() => null);

  function jsonResponse(data, status) {
    return new Response(JSON.stringify(data), {
      status: status || 200,
      headers: {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store",
      },
    });
  }

  function normalize(text) {
    return String(text || "")
      .toLowerCase()
      .replace(/[\s，。！？、；：,.!?;:'"“”‘’（）()【】\[\]《》<>《》\-—]/g, "");
  }

  function findAnswer(snapshot, question) {
    const key = normalize(question);
    if (!key) return null;
    return (snapshot.answers || []).find((item) => normalize(item.q) === key) || null;
  }

  function missResponse(question) {
    return {
      mode: "snapshot",
      answer:
        "这是在线静态快照演示，没有收录这个问题。\n\n" +
        "你可以直接点页面上的「更多已录制问题」；需要任意提问、完整 RAG + 大模型回答，请用仓库里的 Docker 版。",
      citations: [],
      hits: [],
      checks: { passed: true, errors: [], warnings: ["静态快照未收录该问题"] },
      timings: { retrieve_ms: 0, rewrite_ms: 0, llm_ms: 0, total_ms: 0 },
      speech_text:
        "这是在线静态快照演示，没有收录这个问题。可以点页面上的已录制问题，或者用仓库里的 Docker 版体验完整问答。",
      search_query: null,
      snapshot_question: question,
    };
  }

  window.fetch = async function (input, init) {
    let url;
    try {
      const raw = typeof input === "string" ? input : input.url;
      url = new URL(raw, window.location.href);
    } catch (error) {
      return originalFetch(input, init);
    }

    if (url.origin !== window.location.origin) {
      return originalFetch(input, init);
    }

    if (url.pathname.endsWith("/api/meta")) {
      const snapshot = await snapshotPromise;
      if (!snapshot) return jsonResponse({ detail: "快照未加载" }, 503);
      return jsonResponse(snapshot.meta);
    }

    if (url.pathname.endsWith("/api/ask")) {
      const method = (init && init.method ? init.method : "GET").toUpperCase();
      if (method !== "POST") return jsonResponse({ detail: "只支持 POST" }, 405);
      const snapshot = await snapshotPromise;
      if (!snapshot) return jsonResponse(missResponse(""), 200);
      let question = "";
      try {
        question = JSON.parse((init && init.body) || "{}").question || "";
      } catch (error) {
        question = "";
      }
      const hit = findAnswer(snapshot, question);
      return jsonResponse(hit ? hit.response : missResponse(question));
    }

    return originalFetch(input, init);
  };

  snapshotPromise.then((snapshot) => {
    if (!snapshot) return;
    const count = document.querySelector("#snapCount");
    if (count) count.textContent = snapshot.answers.length;

    const box = document.querySelector("#snapshotQuestions");
    if (!box) return;
    snapshot.answers.slice(0, 30).forEach((item) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "chip";
      button.textContent = item.q;
      button.title = item.q;
      button.addEventListener("click", () => {
        const input = document.querySelector("#q");
        const form = document.querySelector("#askForm");
        if (!input || !form) return;
        input.value = item.q;
        input.dispatchEvent(new Event("input", { bubbles: true }));
        form.requestSubmit();
      });
      box.appendChild(button);
    });
  });
})();
