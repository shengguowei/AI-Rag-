#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -f data/chunks.jsonl ]; then
  echo "data/chunks.jsonl is missing" >&2
  exit 1
fi

if [ ! -f data/index/manifest.json ]; then
  echo "First run: building index (5-10 minutes)..."
  python -m kbrag build
fi

echo "Demo: http://127.0.0.1:8000"
exec python -m kbrag serve
