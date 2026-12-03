# -*- coding: utf-8 -*-
"""从知识库主题生成 26 分类 × 5 道单点题（开发用）。

生成后仍需人工抽检；脚本只负责把「标题 + 摘要」变成用户口吻的问题。
"""
from __future__ import annotations

import json
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kbrag.config import load_config  # noqa: E402
from kbrag.llm import LLM, LLMError  # noqa: E402

TOPICS = Path(__file__).resolve().parent.parent / "eval" / "topics.tsv"
OUT = Path(__file__).resolve().parent.parent / "eval" / "questions_generated.jsonl"
PER_CATEGORY = 5

SYSTEM = """你是 RAG 评测出题人。给定一个知识条目的分类、标题、摘要，写一个真实用户会问的问题。
要求：
1. 这个问题必须能由该条目回答，不要问条目之外的内容。
2. 用用户口吻，不要出现「这条知识」「本文」「资料」等元话语。
3. 不要照抄标题原句；15~40 个汉字。
4. 只输出 JSON：{"question":"..."}"""


def load_topics() -> list[dict]:
    rows = []
    for line in TOPICS.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        while len(parts) < 5:
            parts.append("")
        cat, topic, title, level, summary = parts[:5]
        rows.append({"cat": cat, "topic": topic, "title": title,
                     "level": level, "summary": summary})
    return rows


def pick(rows: list[dict]) -> list[dict]:
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_cat[row["cat"]].append(row)
    picked = []
    for cat in sorted(by_cat):
        items = by_cat[cat]
        if len(items) <= PER_CATEGORY:
            picked.extend(items)
            continue
        for i in range(PER_CATEGORY):
            index = round(i * (len(items) - 1) / (PER_CATEGORY - 1))
            picked.append(items[index])
    return picked


def main() -> None:
    cfg = load_config()
    if not cfg.llm.ready:
        raise SystemExit("需要 LLM Key")
    cfg.llm.temperature = 0.6
    cfg.llm.max_tokens = 200
    llm = LLM(cfg)

    picked = pick(load_topics())
    print(f"topics={len(picked)} categories={len({p['cat'] for p in picked})}")
    out = []
    started = time.time()
    for index, topic in enumerate(picked, 1):
        user = (
            f"分类：{topic['cat']}\n"
            f"标题：{topic['title']}\n"
            f"摘要：{topic['summary']}\n\n"
            "请输出 JSON。"
        )
        try:
            data = llm.chat_json(SYSTEM, user).data
            question = str(data.get("question") or "").strip()
        except LLMError as exc:
            print(f"  ! {topic['cat']}/{topic['topic']}: {exc}")
            continue
        if not question:
            print(f"  ! 空问题 {topic['cat']}/{topic['topic']}")
            continue
        out.append({
            "id": f"s{len(out) + 1:03d}",
            "q": question,
            "expect": [f"{topic['cat']}/{topic['topic']}"],
            "kind": "single",
            "category": topic["cat"],
            "topic_title": topic["title"],
            "source": "generated",
        })
        if index % 10 == 0:
            elapsed = time.time() - started
            print(f"  {index}/{len(picked)}  {elapsed:.0f}s")

    OUT.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in out) + "\n",
                   encoding="utf-8")
    print(f"wrote {len(out)} -> {OUT}")


if __name__ == "__main__":
    main()
