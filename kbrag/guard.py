"""公开 Demo 的最小防护：访问令牌 + 按 IP 限流 + 每日请求预算。

单进程内存实现，够 Demo/单机用；多副本部署要换成 Redis 计数。
"""
from __future__ import annotations

import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import date

from fastapi import Request
from fastapi.responses import JSONResponse

from .config import Config


class Guard:
    def __init__(self, cfg: Config):
        self.token = cfg.security.demo_token
        self.per_ip = cfg.security.per_ip_per_minute
        self.daily = cfg.security.daily_requests
        self.trust_proxy = cfg.security.trust_proxy
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._day = date.today()
        self._count = 0

    def _client_ip(self, request: Request) -> str:
        if self.trust_proxy:
            forwarded = request.headers.get("x-forwarded-for", "")
            if forwarded:
                return forwarded.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    def _provided_token(self, request: Request) -> str:
        token = request.headers.get("x-demo-token", "")
        if token:
            return token
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return ""

    def check(self, request: Request) -> JSONResponse | None:
        if not request.url.path.startswith("/api/ask"):
            return None

        if self.token:
            provided = self._provided_token(request)
            if not provided or not secrets.compare_digest(provided, self.token):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "需要演示访问码"},
                    headers={"WWW-Authenticate": "Bearer"},
                )

        now = time.time()
        ip = self._client_ip(request)
        with self._lock:
            today = date.today()
            if today != self._day:
                self._day, self._count = today, 0
            if self.daily and self._count >= self.daily:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "今日演示额度已用完，请明天再试"},
                    headers={"Retry-After": "3600"},
                )
            if self.per_ip:
                bucket = self._buckets[ip]
                while bucket and now - bucket[0] > 60:
                    bucket.popleft()
                if len(bucket) >= self.per_ip:
                    return JSONResponse(
                        status_code=429,
                        content={"detail": "请求太频繁，请稍后再试"},
                        headers={"Retry-After": "30"},
                    )
                bucket.append(now)
            self._count += 1
            if len(self._buckets) > 2000:
                self._buckets = defaultdict(deque, {
                    key: value for key, value in self._buckets.items() if value
                })
        return None
