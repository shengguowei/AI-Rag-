#!/usr/bin/env python3
"""Record a static API snapshot for the GitHub Pages demo.

Usage:
  python demo/record_snapshot.py
  DEMO_BASE_URL=http://127.0.0.1:8080 DEMO_TOKEN=xxx python demo/record_snapshot.py

The script talks to a real running server, so the snapshot contains real
answers, citations and timings. It does not invent data.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent / "api-snapshot.json"
BASE = os.getenv("DEMO_BASE_URL", "http://127.0.0.1:8080").rstrip("/")
TOKEN = os.getenv("DEMO_TOKEN", "")

EXAMPLES = [
    "pgvector 在百万级数据以内够用吗？",
    "RAG 和微调怎么选？",
    "幻觉治理的五道闸门是什么？",
    "Docker 数据卷怎么持久化？",
    "中文 Embedding 模型怎么选？",
    "提示缓存为什么要求前缀完全一致？",
]


def load_questions() -> list[str]:
    questions = list(EXAMPLES)
    path = ROOT / "eval" / "questions.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    # 均匀取样，覆盖不同分类；示例题优先
    for row in rows[::6][:24]:
        questions.append(row["q"])
    seen = set()
    unique = []
    for q in questions:
        if q not in seen:
            seen.add(q)
            unique.append(q)
    return unique


def main() -> int:
    headers = {"X-Demo-Token": TOKEN} if TOKEN else {}
    with httpx.Client(timeout=120, headers=headers) as client:
        meta_response = client.get(f"{BASE}/api/meta")
        meta_response.raise_for_status()
        meta = meta_response.json()
        answers = []
        for index, question in enumerate(load_questions(), 1):
            response = client.post(f"{BASE}/api/ask", json={"question": question, "tone": "gentle"})
            if response.status_code != 200:
                print(f"[skip] {index:02d} HTTP {response.status_code}: {question}")
                continue
            data = response.json()
            if data.get("mode") == "abstain" or not data.get("answer"):
                print(f"[skip] {index:02d} {data.get('mode')}: {question}")
                continue
            answers.append({"q": question, "response": data})
            print(f"[ok] {index:02d} {data.get('mode')} {len(data.get('citations') or [])} cites: {question}")

    snapshot = {
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": BASE,
        "meta": meta,
        "answers": answers,
    }
    OUT.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nwrote {OUT} · {len(answers)} answers · {OUT.stat().st_size / 1024:.1f} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
