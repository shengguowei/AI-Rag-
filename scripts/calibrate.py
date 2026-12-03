# -*- coding: utf-8 -*-
"""校准拒答阈值：在 eval/questions.jsonl 上打印分数分布与误判。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kbrag.config import load_config  # noqa: E402
from kbrag.store import Index  # noqa: E402


def main() -> None:
    cfg = load_config()
    idx = Index.load(cfg)
    idx.warmup()
    questions = [json.loads(line) for line in
                 (cfg.root / "eval" / "questions.jsonl").open(encoding="utf-8")]
    rows = []
    for item in questions:
        hits = idx.search(item["q"], k=1)
        if not hits:
            continue
        hit = hits[0]
        rows.append((item["kind"], hit.dense_score, hit.bm25_score, hit.rrf_score, item["q"]))

    answerable = [r for r in rows if r[0] != "unanswerable"]
    unanswerable = [r for r in rows if r[0] == "unanswerable"]
    print(f"answerable={len(answerable)} unanswerable={len(unanswerable)}")
    print(f"answerable  min dense={min(r[1] for r in answerable):.3f} "
          f"min bm25={min(r[2] for r in answerable):.1f} "
          f"min rrf={min(r[3] for r in answerable):.4f}")
    print(f"unanswerable max dense={max(r[1] for r in unanswerable):.3f} "
          f"max bm25={max(r[2] for r in unanswerable):.1f} "
          f"max rrf={max(r[3] for r in unanswerable):.4f}")

    ret = cfg.retrieval
    refused_ok = sum(1 for r in unanswerable
                     if r[1] < ret.abstain_dense and r[2] < ret.abstain_bm25 and r[3] < ret.abstain_rrf)
    refused_bad = [r for r in answerable
                   if r[1] < ret.abstain_dense and r[2] < ret.abstain_bm25 and r[3] < ret.abstain_rrf]
    print(f"阈值 dense<{ret.abstain_dense} bm25<{ret.abstain_bm25} rrf<{ret.abstain_rrf}")
    print(f"库外问题正确拒答：{refused_ok}/{len(unanswerable)}；可答问题误拒：{len(refused_bad)}")
    for row in refused_bad:
        print("  误拒：", row[4])


if __name__ == "__main__":
    main()
