"""评测：检索命中、MRR、拒答阈值；可选回答链路与独立审核。"""
from __future__ import annotations

import json
import os
import statistics
import time
from datetime import datetime
from pathlib import Path

from .config import Config
from .llm import LLM, LLMError
from .pipeline import Pipeline

# DeepSeek 公开价（元 / 百万 token），仅用于量级估算；换模型请改环境变量
PRICE_INPUT_MISS = float(os.getenv("PRICE_INPUT_MISS", "2.0"))
PRICE_INPUT_HIT = float(os.getenv("PRICE_INPUT_HIT", "0.5"))
PRICE_OUTPUT = float(os.getenv("PRICE_OUTPUT", "8.0"))


def load_questions(path: Path) -> list[dict]:
    rows: list[dict] = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _pct(value: float) -> float:
    return round(value * 100, 1)


def _mean(values) -> float:
    values = list(values)
    return round(statistics.mean(values), 3) if values else 0.0


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return round(ordered[max(0, int(len(ordered) * 0.95) - 1)], 1)


def _merge_usage(total: dict, usage: dict) -> None:
    for key in ("prompt_tokens", "completion_tokens", "total_tokens", "cache_hit_tokens"):
        total[key] = total.get(key, 0) + int((usage or {}).get(key, 0) or 0)


def _cost_cny(usage: dict) -> float:
    prompt = int(usage.get("prompt_tokens", 0) or 0)
    cache_hit = int(usage.get("cache_hit_tokens", 0) or 0)
    completion = int(usage.get("completion_tokens", 0) or 0)
    miss = max(prompt - cache_hit, 0)
    cost = (miss * PRICE_INPUT_MISS + cache_hit * PRICE_INPUT_HIT + completion * PRICE_OUTPUT) / 1_000_000
    return round(cost, 4)


def _judge_prompt(item: dict, result: dict) -> tuple[str, str]:
    citations = result.get("citations") or []
    parts = []
    # 保留原始编号：审核器看到 [3] 就必须对应答案里的 [3]，不能重新编号
    for cite in citations[:6]:
        number = cite.get("n")
        parts.append(f"[{number}] {cite.get('title_path', '')}\n{cite.get('text', '')[:1200]}")
    if not parts:
        for index, hit in enumerate((result.get("hits") or [])[:6], 1):
            parts.append(f"[{index}] {hit.get('title_path', '')}\n{hit.get('text', '')[:1000]}")
    system = (
        "你是严格的 RAG 答案审核员。只判断答案中的事实是否被给定资料支持，"
        "不评价语气、长度和格式。回答必须是一个 JSON 对象：\n"
        '{"verdict":"pass|partial|fail","unsupported":["..."],"reason":"..."}\n'
        "pass：关键事实都能被资料支持，且回答了问题；"
        "partial：有支持的结论，但存在无依据扩展、遗漏关键点或表述过强；"
        "fail：关键事实无依据、答非所问，或本应拒答却作答。"
    )
    user = f"""<资料>
{chr(10).join(parts)}
</资料>

问题：{item['q']}

答案：
{result.get('answer', '')}

只输出 JSON。"""
    return system, user


def _run_answers(cfg: Config, pipe: Pipeline, rows: list[dict], *, judge: bool) -> dict:
    judge_llm = LLM(cfg) if judge and pipe.llm.ready else None
    usage_total: dict = {}
    answer_rows: list[dict] = []
    answered = fallback = abstained = errors = 0
    citation_passed = 0
    numbers_total = numbers_matched = 0
    claims_total = claims_supported = 0
    latency: list[float] = []
    judge_counts = {"pass": 0, "partial": 0, "fail": 0, "error": 0, "skipped": 0}
    judge_failures: list[dict] = []

    for item in rows:
        result = pipe.ask(item["q"], tone="gentle")
        mode = result.get("mode")
        checks = result.get("checks") or {}
        stats = checks.get("stats") or {}
        usage = result.get("usage") or {}
        _merge_usage(usage_total, usage)
        latency.append(float((result.get("timings") or {}).get("total_ms", 0)))

        if mode == "llm":
            answered += 1
            if checks.get("passed"):
                citation_passed += 1
        elif mode == "extractive":
            fallback += 1
        elif mode == "abstain":
            abstained += 1
        else:
            errors += 1

        numbers_total += int(stats.get("numbers", 0) or 0)
        numbers_matched += int(stats.get("matched_numbers", 0) or 0)
        claims_total += int(stats.get("claims", 0) or 0)
        claims_supported += int(stats.get("supported_claims", 0) or 0)

        verdict = None
        if judge_llm is not None and mode == "llm":
            try:
                system, user = _judge_prompt(item, result)
                judged = judge_llm.chat_json(system, user).data
                verdict = str(judged.get("verdict") or "").lower()
                if verdict not in ("pass", "partial", "fail"):
                    verdict = "error"
                judge_counts[verdict] += 1
                if verdict in ("partial", "fail"):
                    judge_failures.append({
                        "id": item.get("id"),
                        "q": item["q"],
                        "verdict": verdict,
                        "unsupported": judged.get("unsupported") or [],
                        "reason": judged.get("reason", ""),
                    })
            except LLMError:
                judge_counts["error"] += 1
                verdict = "error"
        elif judge:
            judge_counts["skipped"] += 1

        answer_rows.append({
            "id": item.get("id"),
            "kind": item.get("kind", "single"),
            "q": item["q"],
            "mode": mode,
            "passed": bool(checks.get("passed")),
            "errors": checks.get("errors") or [],
            "warnings": checks.get("warnings") or [],
            "citations": len(result.get("citations") or []),
            "stats": stats,
            "timings": result.get("timings") or {},
            "usage": usage,
            "judge": verdict,
            "answer": result.get("answer", ""),
        })

    answerable = [r for r in answer_rows if r["kind"] != "unanswerable"]
    unanswerable = [r for r in answer_rows if r["kind"] == "unanswerable"]
    refused_answerable = sum(1 for r in answerable if r["mode"] == "abstain")
    refused_unanswerable = sum(1 for r in unanswerable if r["mode"] == "abstain")
    judged = judge_counts["pass"] + judge_counts["partial"] + judge_counts["fail"]

    metrics = {
        "questions": len(answer_rows),
        "llm_answered": answered,
        "fallback_extractive": fallback,
        "abstained": abstained,
        "errors": errors,
        "citation_pass_rate": round(citation_passed / answered, 3) if answered else 0.0,
        "number_consistency": round(numbers_matched / numbers_total, 3) if numbers_total else None,
        "claim_support_rate": round(claims_supported / claims_total, 3) if claims_total else None,
        "claims": claims_total,
        "supported_claims": claims_supported,
        "false_refusal_rate": round(refused_answerable / len(answerable), 3) if answerable else 0.0,
        "refusal_accuracy": round(refused_unanswerable / len(unanswerable), 3) if unanswerable else 0.0,
        "latency_ms_p50": round(statistics.median(latency), 1) if latency else 0.0,
        "latency_ms_p95": _p95(latency),
        "tokens": usage_total,
        "cost_cny_estimate": _cost_cny(usage_total),
        "judge": {
            "pass": judge_counts["pass"],
            "partial": judge_counts["partial"],
            "fail": judge_counts["fail"],
            "error": judge_counts["error"],
            "skipped": judge_counts["skipped"],
            "pass_rate": round(judge_counts["pass"] / judged, 3) if judged else None,
            "note": "同模型自评，仅作筛查；不作为唯一质量结论" if judge_llm else "未启用",
        },
    }

    return {
        "metrics": metrics,
        "failures": [
            {
                "id": r["id"],
                "q": r["q"],
                "mode": r["mode"],
                "errors": r["errors"][:3],
            }
            for r in answer_rows if r["mode"] in ("extractive", "error")
        ][:15],
        "judge_failures": judge_failures[:15],
        "rows": answer_rows,
    }


def _load_human_review(cfg: Config) -> dict | None:
    path = cfg.root / "eval" / "human_review.jsonl"
    if not path.exists():
        return None
    rows = [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]
    counts = {"pass": 0, "partial": 0, "fail": 0}
    for row in rows:
        verdict = row.get("verdict")
        if verdict in counts:
            counts[verdict] += 1
    return {"n": len(rows), **counts}


def run_eval(cfg: Config, *, limit: int = 0, with_answers: bool = False,
             judge: bool = False) -> dict:
    path = cfg.root / "eval" / "questions.jsonl"
    if not path.exists():
        raise FileNotFoundError(f"缺少评测集：{path}")
    questions = load_questions(path)
    if limit:
        questions = questions[:limit]

    pipe = Pipeline.load(cfg)
    k = 5
    threshold = {
        "dense": cfg.retrieval.abstain_dense,
        "bm25": cfg.retrieval.abstain_bm25,
        "rrf": cfg.retrieval.abstain_rrf,
    }
    rows: list[dict] = []
    latencies: list[float] = []

    for item in questions:
        started = time.perf_counter()
        hits = pipe.index.search(item["q"], category=item.get("category"), k=10)
        latencies.append((time.perf_counter() - started) * 1000)
        topics = [f"{h.chunk.cat}/{h.chunk.topic}" for h in hits]
        expect = item.get("expect") or []
        top5 = topics[:k]
        hit5 = any(t in top5 for t in expect) if expect else None
        recall5 = (len(set(expect) & set(top5)) / len(expect)) if expect else None
        mrr = 0.0
        for rank, topic in enumerate(topics, 1):
            if topic in expect:
                mrr = 1.0 / rank
                break
        low_conf = bool(hits) and hits[0].dense_score < threshold["dense"] and \
            hits[0].bm25_score < threshold["bm25"] and hits[0].rrf_score < threshold["rrf"]
        rows.append({
            "id": item.get("id"),
            "kind": item.get("kind", "single"),
            "q": item["q"],
            "expect": expect,
            "top5": top5,
            "hit5": hit5,
            "recall5": recall5,
            "mrr": round(mrr, 3),
            "low_conf": low_conf,
            "top1_dense": round(hits[0].dense_score, 3) if hits else 0.0,
        })

    scored = [r for r in rows if r["expect"]]
    unanswerable = [r for r in rows if r["kind"] == "unanswerable"]
    answerable = [r for r in rows if r["expect"]]

    metrics = {
        "questions": len(rows),
        "answerable": len(answerable),
        "unanswerable": len(unanswerable),
        "hit_at_5": _mean([1.0 if r["hit5"] else 0.0 for r in scored]),
        "recall_at_5": _mean([r["recall5"] for r in scored]),
        "mrr_at_10": _mean([r["mrr"] for r in scored]),
        "false_refusal_rate": _mean([1.0 if r["low_conf"] else 0.0 for r in answerable]),
        "refusal_accuracy": _mean([1.0 if r["low_conf"] else 0.0 for r in unanswerable]),
        "latency_ms_p50": round(statistics.median(latencies), 1) if latencies else 0,
        "latency_ms_p95": _p95(latencies),
    }

    by_kind: dict[str, dict] = {}
    for kind in sorted({r["kind"] for r in rows}):
        subset = [r for r in rows if r["kind"] == kind and r["expect"]]
        if not subset:
            continue
        by_kind[kind] = {
            "n": len(subset),
            "hit_at_5": _mean([1.0 if r["hit5"] else 0.0 for r in subset]),
            "recall_at_5": _mean([r["recall5"] for r in subset]),
        }

    failures = [
        {"id": r["id"], "q": r["q"], "expect": r["expect"], "top5": r["top5"]}
        for r in scored if not r["hit5"]
    ][:12]

    notes: list[str] = []
    answer_report = None
    if with_answers:
        if not pipe.llm.ready:
            notes.append("未配置 LLM Key，回答链路评测已跳过")
        else:
            answer_report = _run_answers(cfg, pipe, rows, judge=judge)
            metrics["answer"] = answer_report["metrics"]
            if judge:
                notes.append("judge 使用同模型自评，结论仅作筛查，不能替代人工评审")
            with (cfg.root / "eval" / "answers.jsonl").open("w", encoding="utf-8") as fh:
                for row in answer_report["rows"]:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            answer_report = {k: v for k, v in answer_report.items() if k != "rows"}

    report = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "kb_version": cfg.kb.version,
        "retrieval": {"k": k, "abstain": threshold, "mode": "hybrid"},
        "metrics": metrics,
        "percent": {
            "hit_at_5": _pct(metrics["hit_at_5"]),
            "recall_at_5": _pct(metrics["recall_at_5"]),
            "false_refusal_rate": _pct(metrics["false_refusal_rate"]),
            "refusal_accuracy": _pct(metrics["refusal_accuracy"]),
        },
        "by_kind": by_kind,
        "failures": failures,
        "answers": answer_report,
        "human_review": _load_human_review(cfg),
        "notes": notes,
    }
    out = cfg.root / "eval" / "report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
