#!/usr/bin/env python3
"""Verify the static GitHub Pages demo snapshot and files."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo"
SNAPSHOT = DEMO / "api-snapshot.json"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", help="optional deployed Pages URL")
    args = parser.parse_args()

    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    answers = snapshot.get("answers") or []
    assert snapshot.get("meta"), "snapshot.meta missing"
    assert len(answers) >= 6, f"only {len(answers)} answers"
    for item in answers:
        response = item.get("response") or {}
        assert response.get("answer"), f"empty answer: {item.get('q')}"
        assert response.get("mode") in {"llm", "extractive"}, f"unexpected mode: {response.get('mode')}"

    index = (DEMO / "index.html").read_text(encoding="utf-8")
    assert "snapshot.js" in index, "index.html does not load snapshot.js"
    assert (DEMO / "app.js").exists()
    assert (DEMO / "style.css").exists()
    print(f"local snapshot ok · {len(answers)} answers · {SNAPSHOT.stat().st_size / 1024:.1f} KB")

    if args.url:
        base = args.url.rstrip("/")
        page = httpx.get(base + "/", timeout=30, follow_redirects=True)
        data = httpx.get(base + "/api-snapshot.json", timeout=30, follow_redirects=True)
        print(f"pages / -> {page.status_code} · snapshot -> {data.status_code}")
        assert page.status_code == 200
        assert data.status_code == 200
        assert "snapshot.js" in page.text
        print("deployed demo ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
