"""编排：检索 → 回答 → 校验 → 重试/降级 → 返回可展示的结果。"""
from __future__ import annotations

import time
from pathlib import Path

from .config import Config
from .llm import LLM, LLMError
from .prompt import build_retry, build_user, system_prompt
from .rewrite import rewrite_queries
from .schema import Hit
from .store import Index
from .text import plain, query_terms, short_title, text_for_speech, truncate
from .verify import sanitize_payload, verify

REFUSAL = "这次资料中未找到相关信息，我不想凭空猜测。可以换个说法，或把筛选范围放宽一点再试。"


def _citation(hit: Hit, n: int, quote: str = "") -> dict:
    chunk = hit.chunk
    return {
        "n": n,
        "id": chunk.id,
        "cat": chunk.cat,
        "cat_name": chunk.cat_name,
        "topic": chunk.topic,
        "topic_title": chunk.topic_title,
        "section": chunk.section,
        "anchor": chunk.anchor,
        "type": chunk.type,
        "level": chunk.level,
        "tags": chunk.tags,
        "title_path": short_title(chunk.title_path),
        "text": chunk.text,
        "url": f"#/topic/{chunk.cat}/{chunk.topic}",
        "quote": quote or plain(chunk.text, 220),
        "score": round(hit.dense_score, 4),
        "bm25": round(hit.bm25_score, 2),
        "rrf": round(hit.rrf_score, 4),
        "used": True,
    }


class Pipeline:
    def __init__(self, cfg: Config, index: Index, llm: LLM | None = None):
        self.cfg = cfg
        self.index = index
        self.llm = llm or LLM(cfg)

    @classmethod
    def load(cls, cfg: Config, *, build_if_missing: bool = True) -> "Pipeline":
        index = Index.load(cfg, build_if_missing=build_if_missing)
        return cls(cfg, index)

    # ------------------------------------------------------------------
    def ask(self, question: str, *, category: str | None = None, level: str | None = None,
            mode: str = "hybrid", k: int | None = None, tone: str = "gentle") -> dict:
        started = time.perf_counter()
        question = (question or "").strip()
        if not question:
            return self._error("问题不能为空")

        t0 = time.perf_counter()
        hits = self.index.search(question, category=category, level=level, mode=mode, k=k)
        retrieve_ms = int((time.perf_counter() - t0) * 1000)

        base = {
            "question": question,
            "filters": {"category": category, "level": level, "mode": mode},
            "retrieve_ms": retrieve_ms,
            "llm_ready": self.llm.ready,
            "llm_model": self.cfg.llm.model if self.llm.ready else None,
            "terms": query_terms(question),
            "tone": tone,
        }

        if not hits:
            return self._finish(base, mode="abstain", answer=REFUSAL, hits=[],
                                checks={"passed": True, "errors": [], "warnings": ["没有召回任何片段"]},
                                low_confidence=True, note="无召回")

        low_conf = self._low_confidence(hits[0])
        if mode == "bm25":
            low_conf = False

        rewrite_ms = 0
        rewrite_usage: dict = {}
        rewrite_done = False
        if low_conf and self.llm.ready:
            t1 = time.perf_counter()
            best_query, best_hits, rewrite_usage = self._try_rewrite(
                question, hits, category=category, level=level, mode=mode, k=k
            )
            rewrite_ms = int((time.perf_counter() - t1) * 1000)
            rewrite_done = True
            if best_hits:
                hits = best_hits
                base["search_query"] = best_query
                low_conf = self._low_confidence(hits[0])

        if low_conf and not self.llm.ready:
            return self._finish(
                base, mode="abstain", answer=REFUSAL, hits=hits,
                checks={"passed": True, "errors": [],
                        "warnings": ["向量、BM25 与融合分同时低于阈值，判定为资料不足"]},
                low_confidence=True, note="低置信拒答",
            )

        if self.llm.ready:
            try:
                result, checks, llm_ms, gen_usage = self._answer_with_llm(question, hits, tone)
                if result.get("abstain") and not rewrite_done:
                    # 阈值没触发改写、但模型认为资料不够：再给检索一次机会，只重试一次
                    t1 = time.perf_counter()
                    best_query, best_hits, extra_rewrite = self._try_rewrite(
                        question, hits, category=category, level=level, mode=mode, k=k,
                        accept_any=True,
                    )
                    rewrite_ms += int((time.perf_counter() - t1) * 1000)
                    rewrite_usage = self._merge_usage(rewrite_usage, extra_rewrite)
                    rewrite_done = True
                    if best_hits:
                        hits = best_hits
                        base["search_query"] = best_query
                        result, checks, extra_ms, extra_usage = self._answer_with_llm(
                            question, hits, tone
                        )
                        llm_ms += extra_ms
                        gen_usage = self._merge_usage(gen_usage, extra_usage)

                if result.get("abstain"):
                    return self._finish(base, mode="abstain", answer=result.get("answer") or REFUSAL,
                                        hits=hits, checks=checks, low_confidence=low_conf,
                                        note="模型判断资料不足", llm_ms=llm_ms,
                                        rewrite_ms=rewrite_ms,
                                        usage=self._merge_usage(rewrite_usage, gen_usage))
                if checks["passed"]:
                    answer = str(result.get("answer") or "")
                    citations = self._citations_from_payload(result, hits)
                    return self._finish(base, mode="llm", answer=answer, hits=hits,
                                        citations=citations, checks=checks,
                                        low_confidence=low_conf, llm_ms=llm_ms,
                                        rewrite_ms=rewrite_ms,
                                        usage=self._merge_usage(rewrite_usage, gen_usage))
                # 校验失败：不展示未通过校验的生成结果，降级为原文
                return self._finish(
                    base, mode="extractive",
                    answer=self._extractive_note(hits, tone, reason="生成结果未通过引用/数字校验，已降级为原文"),
                    hits=hits, checks=checks, low_confidence=low_conf, llm_ms=llm_ms,
                    note="校验未通过，降级", rewrite_ms=rewrite_ms,
                    usage=self._merge_usage(rewrite_usage, gen_usage),
                )
            except LLMError as exc:
                return self._finish(
                    base, mode="extractive",
                    answer=self._extractive_note(hits, tone, reason=f"模型调用失败（{exc.kind}），已降级为检索模式"),
                    hits=hits, checks={"passed": True, "errors": [], "warnings": [str(exc)]},
                    low_confidence=low_conf, note=str(exc), rewrite_ms=rewrite_ms,
                    usage=rewrite_usage,
                )

        return self._finish(base, mode="extractive",
                            answer=self._extractive_note(hits, tone), hits=hits,
                            checks={"passed": True, "errors": [],
                                    "warnings": ["未配置大模型，仅返回检索结果"]},
                            low_confidence=low_conf,
                            note="未配置 LLM_API_KEY")

    # ------------------------------------------------------------------
    def _low_confidence(self, hit: Hit) -> bool:
        """双信号：向量与 BM25 都低才判为「资料不足」。

        只用余弦阈值会误杀「表述泛但确实有答案」的问题（如「System Prompt 能放密钥吗」），
        加入 BM25 可以区分「语义相近但只是泛泛而谈」与「确实命中关键词」。
        """
        ret = self.cfg.retrieval
        return (hit.dense_score < ret.abstain_dense
                and hit.bm25_score < ret.abstain_bm25
                and hit.rrf_score < ret.abstain_rrf)

    def _try_rewrite(self, question: str, hits: list[Hit], *, category: str | None,
                     level: str | None, mode: str, k: int | None,
                     accept_any: bool = False):
        """改写并重新检索；只有 top1 明显变好才采用，避免改坏。

        accept_any 用于「模型已拒答」后的二次尝试：此时原 top1 可能是高分噪声，
        只要改写查询能召回更贴近标题的块，就值得让模型再看一眼。
        """
        queries, usage = rewrite_queries(question, self.llm)
        if not queries:
            return None, None, usage
        best_query, best_hits = self._search_best(
            [question] + queries, category=category, level=level, mode=mode, k=k
        )
        if not best_hits:
            return None, None, usage
        improved = best_hits[0].dense_score >= hits[0].dense_score - 0.02
        if accept_any or improved:
            return best_query, best_hits, usage
        return None, None, usage

    def _search_best(self, queries: list[str], *, category: str | None,
                     level: str | None, mode: str, k: int | None) -> tuple[str, list[Hit]]:
        """合并多条改写查询的召回，避免多子问题被单条查询收窄。"""
        pool: dict[str, tuple[float, Hit, str]] = {}
        for query in queries:
            hits = self.index.search(query, category=category, level=level, mode=mode, k=k)
            for hit in hits:
                score = hit.dense_score + 0.01 * min(hit.bm25_score, 100.0)
                current = pool.get(hit.chunk.id)
                if current is None or score > current[0]:
                    pool[hit.chunk.id] = (score, hit, query)
        if not pool:
            return queries[0], []
        limit = k or self.cfg.retrieval.final_k
        ordered = sorted(pool.values(), key=lambda item: item[0], reverse=True)[:limit]
        return ordered[0][2], [item[1] for item in ordered]

    def _answer_with_llm(self, question: str, hits: list[Hit], tone: str = "gentle"):
        system = system_prompt(self.cfg.kb.title, self.cfg.kb.version, tone)
        t0 = time.perf_counter()
        first = self.llm.chat_json(system, build_user(question, hits))
        llm_ms = int((time.perf_counter() - t0) * 1000)
        usage = dict(first.usage or {})

        checks = verify(first.data, hits)
        if checks["passed"] or first.data.get("abstain"):
            return first.data, checks, llm_ms, usage

        # 失败重试一次：把校验错误回传给模型，比让它「自我反思」更具体
        t1 = time.perf_counter()
        second = self.llm.chat_json(system, build_retry(question, hits, checks["errors"]),
                                    temperature=0.0)
        llm_ms += int((time.perf_counter() - t1) * 1000)
        usage = self._merge_usage(usage, second.usage)
        second_checks = verify(second.data, hits)
        if len(second_checks["errors"]) < len(checks["errors"]):
            return second.data, second_checks, llm_ms, usage

        # 最后一道确定性修复：删掉无出处数字句、丢掉不匹配摘录，再验一次
        for candidate in (second.data, first.data):
            fixed, changed = sanitize_payload(candidate, hits)
            if changed:
                fixed_checks = verify(fixed, hits)
                if fixed_checks["passed"]:
                    return fixed, fixed_checks, llm_ms, usage

        return first.data, checks, llm_ms, usage

    @staticmethod
    def _merge_usage(a: dict, b: dict) -> dict:
        merged = dict(a or {})
        for key, value in (b or {}).items():
            if isinstance(value, (int, float)):
                merged[key] = merged.get(key, 0) + value
            elif key not in merged:
                merged[key] = value
        return merged

    def _citations_from_payload(self, payload: dict, hits: list[Hit]) -> list[dict]:
        quoted: dict[int, str] = {}
        for quote in payload.get("quotes") or []:
            try:
                quoted[int(quote.get("n"))] = str(quote.get("text") or "")
            except (TypeError, ValueError, AttributeError):
                continue
        cited: list[int] = []
        import re

        for raw in re.findall(r"\[(\d{1,2})\]", str(payload.get("answer") or "")):
            n = int(raw)
            if 1 <= n <= len(hits) and n not in cited:
                cited.append(n)
        return [_citation(hits[n - 1], n, quoted.get(n, "")) for n in cited]

    def _extractive_note(self, hits: list[Hit], tone: str = "gentle", reason: str = "") -> str:
        head = "**我先帮你把相关资料找出来**" if tone == "gentle" else "**检索模式**"
        if reason:
            head += f" · {reason}"
        head = head.rstrip("。") + "。"
        intro = "下面这几段最贴近你的问题：" if tone == "gentle" else f"找到 {len(hits)} 段相关资料，按相关度排序："
        lines = [head, "", intro]
        for i, hit in enumerate(hits[:3], 1):
            snippet = plain(hit.chunk.text, 120)
            lines.append(f"{i}. **{short_title(hit.chunk.title_path)}** — {snippet}")
        if not self.llm.ready:
            lines.append("")
            lines.append("配置 `.env` 里的 `DEEPSEEK_API_KEY` 后，我可以用更自然的一段话讲给你听。")
        return "\n".join(lines)

    def _finish(self, base: dict, *, mode: str, answer: str, hits: list[Hit],
                checks: dict, low_confidence: bool, note: str = "",
                citations: list[dict] | None = None, llm_ms: int = 0,
                rewrite_ms: int = 0, usage: dict | None = None) -> dict:
        if citations is None:
            if mode == "abstain":
                citations = []
            else:
                citations = [_citation(h, i) for i, h in enumerate(hits, 1)]
        used_ids = {c["id"] for c in citations if c.get("used", True)}
        hit_dicts = []
        for i, hit in enumerate(hits, 1):
            item = _citation(hit, i)
            item["used"] = hit.chunk.id in used_ids
            hit_dicts.append(item)

        return {
            **{k: v for k, v in base.items() if k != "_started"},
            "mode": mode,
            "answer": answer,
            "speech_text": text_for_speech(answer),
            "tone": base.get("tone", "gentle"),
            "citations": citations,
            "hits": hit_dicts,
            "checks": checks,
            "low_confidence": low_confidence,
            "note": note,
            "timings": {
                "retrieve_ms": base["retrieve_ms"],
                "rewrite_ms": rewrite_ms,
                "llm_ms": llm_ms,
                "total_ms": base["retrieve_ms"] + rewrite_ms + llm_ms,
            },
            "usage": usage or {},
        }

    def _error(self, message: str) -> dict:
        return {
            "question": "",
            "answer": message,
            "speech_text": text_for_speech(message),
            "tone": "gentle",
            "mode": "error",
            "citations": [],
            "hits": [],
            "checks": {"passed": False, "errors": [message], "warnings": []},
            "low_confidence": True,
            "note": message,
            "timings": {"retrieve_ms": 0, "rewrite_ms": 0, "llm_ms": 0, "total_ms": 0},
            "usage": {},
            "llm_ready": self.llm.ready,
            "terms": [],
            "filters": {},
        }
