"""LLM 接入：直接走 OpenAI 兼容的 /chat/completions。

不依赖 openai SDK：一是少一层依赖，二是避免 SDK 与 httpx/解码器版本冲突；
DeepSeek、百炼、智谱、Kimi、Ollama、vLLM 都是同一套请求形状。
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

import httpx

from .config import Config


class LLMError(RuntimeError):
    def __init__(self, message: str, kind: str = "unknown"):
        super().__init__(message)
        self.kind = kind


@dataclass
class LLMResult:
    data: dict
    usage: dict
    raw: str


def _parse_json(raw: str) -> dict:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {"answer": str(value)}
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        try:
            value = json.loads(text[start:end + 1])
            return value if isinstance(value, dict) else {"answer": str(value)}
        except json.JSONDecodeError:
            pass
    # 最后兜底：把整段文本当成 answer，交给校验器决定是否可用
    return {"answer": text, "quotes": [], "abstain": False}


class LLM:
    def __init__(self, cfg: Config):
        self.cfg = cfg.llm

    @property
    def ready(self) -> bool:
        return self.cfg.ready

    def _endpoint(self) -> str:
        base = (self.cfg.base_url or "").rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return base + "/chat/completions"

    def _post(self, payload: dict) -> httpx.Response:
        headers = {
            "Authorization": f"Bearer {self.cfg.api_key}",
            "Content-Type": "application/json",
        }
        timeout = httpx.Timeout(self.cfg.timeout, connect=10.0)
        return httpx.post(self._endpoint(), headers=headers, json=payload, timeout=timeout)

    def update(self, *, base_url: str, model: str, api_key: str) -> None:
        self.cfg.base_url = base_url.rstrip("/")
        self.cfg.model = model
        self.cfg.api_key = api_key

    def test_connection(self, *, base_url: str, model: str, api_key: str) -> dict:
        """用最小请求验证新配置；不修改当前配置，失败时抛 LLMError。"""
        base = (base_url or "").rstrip("/")
        endpoint = base if base.endswith("/chat/completions") else base + "/chat/completions"
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": "你是一个连接测试助手。"},
                {"role": "user", "content": "只回复两个字：正常"},
            ],
            "temperature": 0,
            "max_tokens": 8,
        }
        started = time.perf_counter()
        try:
            response = httpx.post(
                endpoint,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload,
                timeout=httpx.Timeout(30, connect=10.0),
            )
        except httpx.TimeoutException as exc:
            raise LLMError("连接超时，请检查 Base URL 或网络", kind="timeout") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"网络连接失败：{exc}", kind="connection") from exc

        if response.status_code >= 400:
            detail = response.text[:240].replace("\n", " ")
            kind = "auth" if response.status_code in (401, 403) else (
                "rate_limit" if response.status_code == 429 else "api"
            )
            raise LLMError(f"HTTP {response.status_code}：{detail}", kind=kind)

        try:
            data = response.json()
        except ValueError as exc:
            raise LLMError("返回不是 JSON，可能 Base URL 不是 OpenAI 兼容接口", kind="api") from exc
        try:
            reply = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("返回结构不含 choices[0].message.content", kind="api") from exc

        return {
            "reply": str(reply).strip()[:80],
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "usage": data.get("usage") or {},
            "model": data.get("model") or model,
        }

    def chat_json(self, system: str, user: str, *, temperature: float | None = None) -> LLMResult:
        if not self.ready:
            raise LLMError("未配置 API Key", kind="no_key")

        payload = {
            "model": self.cfg.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.cfg.temperature if temperature is None else temperature,
            "max_tokens": self.cfg.max_tokens,
            "response_format": {"type": "json_object"},
        }

        started = time.time()
        try:
            resp = self._post(payload)
            if resp.status_code == 400 and "response_format" in resp.text:
                payload.pop("response_format", None)
                resp = self._post(payload)
        except httpx.TimeoutException as exc:
            raise LLMError("模型响应超时", kind="timeout") from exc
        except httpx.ConnectError as exc:
            raise LLMError("无法连接模型服务，检查 base_url 与网络", kind="connection") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"模型调用失败：{type(exc).__name__}", kind="api") from exc

        if resp.status_code in (401, 403):
            raise LLMError("API Key 无效或没有权限", kind="auth")
        if resp.status_code == 429:
            raise LLMError("触发限流，请稍后重试", kind="rate_limit")
        if resp.status_code >= 500:
            raise LLMError(f"模型服务异常（HTTP {resp.status_code}）", kind="api")
        if resp.status_code >= 400:
            detail = ""
            try:
                detail = (resp.json().get("error") or {}).get("message", "")
            except Exception:
                detail = resp.text[:200]
            raise LLMError(f"模型调用失败（HTTP {resp.status_code}）：{detail[:200]}", kind="api")

        try:
            body = resp.json()
            raw = (body["choices"][0]["message"].get("content") or "").strip()
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError("模型返回格式异常", kind="api") from exc
        if not raw:
            raise LLMError("模型返回空内容", kind="api")

        usage = body.get("usage") or {}
        return LLMResult(
            data=_parse_json(raw),
            usage={
                "prompt_tokens": usage.get("prompt_tokens", 0),
                "completion_tokens": usage.get("completion_tokens", 0),
                "total_tokens": usage.get("total_tokens", 0),
                "cache_hit_tokens": usage.get("prompt_cache_hit_tokens", 0),
                "latency_ms": int((time.time() - started) * 1000),
            },
            raw=raw,
        )
