# -*- coding: utf-8 -*-
"""生成人工抽检清单：优先覆盖 partial、误拒与降级样本。"""
from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kbrag.config import load_config  # noqa: E402
from kbrag.store import Index  # noqa: E402

CITE = re.compile(r"\[(\d{1,2})\]")


def main() -> None:
    cfg = load_config()
    idx = Index.load(cfg)
    idx.warmup()
    rows = [json.loads(line) for line in
            (cfg.root / "eval" / "answers.jsonl").open(encoding="utf-8")]
    by_id = {r["id"]: r for r in rows}

    partial = [r["id"] for r in rows if r["judge"] == "partial"]
    refused = [r["id"] for r in rows if r["mode"] == "abstain" and r["kind"] != "unanswerable"]
    fallback = [r["id"] for r in rows if r["mode"] == "extractive"]
    passed = [r["id"] for r in rows if r["mode"] == "llm" and r["judge"] == "pass"]

    random.seed(7)
    selected = []
    for group in (partial[:14], fallback[:1], random.sample(passed, 5)):
        for item in group:
            if item not in selected:
                selected.append(item)
    selected = selected[:20]

    out = []
    for qid in selected:
        row = by_id[qid]
        hits = idx.search(row["q"], k=6)
        cited = sorted({int(n) for n in CITE.findall(row["answer"])})
        sources = []
        for n in cited:
            if 1 <= n <= len(hits):
                hit = hits[n - 1]
                sources.append({
                    "n": n,
                    "title": hit.chunk.title_path,
                    "text": hit.chunk.text[:900],
                })
        out.append({
            "id": qid,
            "q": row["q"],
            "kind": row["kind"],
            "mode": row["mode"],
            "judge": row["judge"],
            "answer": row["answer"],
            "sources": sources,
            "errors": row["errors"],
            "warnings": row["warnings"],
        })

    (cfg.root / "eval" / "review_sheet.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in out) + "\n", encoding="utf-8")

    lines = ["# 人工抽检清单（20 条）", ""]
    for i, row in enumerate(out, 1):
        lines.append(f"## {i}. {row['id']} · {row['q']}")
        lines.append(f"- mode: {row['mode']} · judge: {row['judge']}")
        if row["errors"]:
            lines.append(f"- errors: {row['errors']}")
        lines.append("")
        lines.append("**答案**")
        lines.append("")
        lines.append(row["answer"][:1200])
        lines.append("")
        lines.append("**引用片段**")
        for src in row["sources"]:
            lines.append(f"- [{src['n']}] {src['title']}")
            lines.append(f"  {src['text'][:220]}")
        lines.append("")
    (cfg.root / "eval" / "review_sheet.md").write_text("\n".join(lines), encoding="utf-8")
    print("selected", len(out), "-> eval/review_sheet.md")


if __name__ == "__main__":
    main()
