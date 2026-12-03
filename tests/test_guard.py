# -*- coding: utf-8 -*-
from types import SimpleNamespace

from starlette.datastructures import Headers

from kbrag.config import load_config
from kbrag.guard import Guard


def request(path="/api/ask", token="", ip="1.2.3.4"):
    headers = Headers({"x-demo-token": token} if token else {})
    return SimpleNamespace(
        url=SimpleNamespace(path=path),
        headers=headers,
        client=SimpleNamespace(host=ip),
    )


def make_guard(token="code", per_ip=2, daily=10):
    cfg = load_config()
    cfg.security.demo_token = token
    cfg.security.per_ip_per_minute = per_ip
    cfg.security.daily_requests = daily
    return Guard(cfg)


def test_token_required():
    guard = make_guard()
    assert guard.check(request()).status_code == 401
    assert guard.check(request(token="bad")).status_code == 401
    assert guard.check(request(token="code")) is None


def test_rate_limit_per_ip():
    guard = make_guard(per_ip=2)
    assert guard.check(request(token="code")) is None
    assert guard.check(request(token="code")) is None
    assert guard.check(request(token="code")).status_code == 429


def test_daily_limit():
    guard = make_guard(per_ip=100, daily=1)
    assert guard.check(request(token="code", ip="1.1.1.1")) is None
    assert guard.check(request(token="code", ip="2.2.2.2")).status_code == 429


def test_health_not_limited():
    guard = make_guard(per_ip=1, daily=1)
    assert guard.check(request(path="/api/health")) is None
    assert guard.check(request(path="/api/health")) is None
