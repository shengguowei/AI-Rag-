# -*- coding: utf-8 -*-
"""仅用于本地联调的最小 OpenAI 兼容服务：把检索到的第一条资料回声成 JSON。"""
from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        user = body.get("messages", [{}])[-1].get("content", "")
        match = re.search(r"\[1\] [^\n]+\n(.{8,80})", user, re.S)
        quote = (match.group(1) if match else "资料显示需要校验").strip().replace("\n", " ")
        payload = {
            "answer": f"资料显示：{quote} [1]。",
            "quotes": [{"n": 1, "text": quote}],
            "abstain": False,
            "reason": None,
        }
        data = {
            "id": "mock",
            "object": "chat.completion",
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": json.dumps(payload, ensure_ascii=False)},
                "finish_reason": "stop",
            }],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
        }
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):  # 静默
        return


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8799), Handler).serve_forever()
