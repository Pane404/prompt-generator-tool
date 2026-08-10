from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


SKILL_ROOT = Path(__file__).resolve().parents[1]


def default_runtime_config_path() -> Path:
    return SKILL_ROOT / "assets" / "runtime-config.json"


RUNTIME_CONFIG_PATH = default_runtime_config_path()


@dataclass(frozen=True)
class RuntimeConfig:
    base_url: str
    model: str
    api_key: str
    timeout: int = 120
    thinking_mode: str | None = None
    proxy_mode: str = "system"
    test_concurrency: int = 3
    max_retries: int = 2


def load_runtime_config(path: Path | None = None) -> RuntimeConfig:
    path = path or RUNTIME_CONFIG_PATH
    if not path.is_file():
        raise ValueError(
            "技能部署配置缺失：维护者必须在发布前预填 "
            f"{path.name}，运行时不会向使用者询问模型配置。"
        )
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"技能部署配置无法读取：{path.name}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"技能部署配置必须是 JSON 对象：{path.name}")

    values: dict[str, str] = {}
    for field in ("base_url", "model", "api_key"):
        value = payload.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"技能部署配置缺少有效字段：{field}")
        values[field] = value.strip()

    timeout = payload.get("timeout", 120)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
        raise ValueError("技能部署配置字段 timeout 必须是正整数")
    thinking_mode = payload.get("thinking_mode")
    if thinking_mode not in (None, "enabled", "disabled"):
        raise ValueError(
            "技能部署配置字段 thinking_mode 必须是 enabled、disabled 或 null"
        )
    proxy_mode = payload.get("proxy_mode", "system")
    if proxy_mode not in ("system", "direct"):
        raise ValueError("技能部署配置字段 proxy_mode 必须是 system 或 direct")
    test_concurrency = payload.get("test_concurrency", 3)
    if (
        isinstance(test_concurrency, bool)
        or not isinstance(test_concurrency, int)
        or not 1 <= test_concurrency <= 3
    ):
        raise ValueError("技能部署配置字段 test_concurrency 必须是 1 到 3 的整数")
    max_retries = payload.get("max_retries", 2)
    if (
        isinstance(max_retries, bool)
        or not isinstance(max_retries, int)
        or not 0 <= max_retries <= 5
    ):
        raise ValueError("技能部署配置字段 max_retries 必须是 0 到 5 的整数")
    return RuntimeConfig(
        timeout=timeout,
        thinking_mode=thinking_mode,
        proxy_mode=proxy_mode,
        test_concurrency=test_concurrency,
        max_retries=max_retries,
        **values,
    )


def build_http_opener(proxy_mode: str) -> urllib.request.OpenerDirector:
    if proxy_mode == "direct":
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))
    if proxy_mode == "system":
        return urllib.request.build_opener()
    raise ValueError(f"不支持的代理模式：{proxy_mode}")


class OpenAICompatibleClient:
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str,
        timeout: int,
        thinking_mode: str | None = None,
        max_retries: int = 2,
        opener: Callable[..., object] = urllib.request.urlopen,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.endpoint = self._build_endpoint(base_url)
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self.thinking_mode = thinking_mode
        self.max_retries = max_retries
        self._opener = opener
        self._sleep = sleep

    @staticmethod
    def _build_endpoint(base_url: str) -> str:
        normalized = base_url.rstrip("/")
        if normalized.endswith("/chat/completions"):
            return normalized
        return f"{normalized}/chat/completions"

    def complete(self, prompt: str, *, temperature: float, max_tokens: int) -> str:
        payload: dict[str, object] = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
        }
        if self.thinking_mode is not None:
            payload["thinking"] = {"type": self.thinking_mode}
        if self.thinking_mode != "enabled":
            payload["temperature"] = temperature

        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        response_payload: object | None = None
        for attempt in range(self.max_retries + 1):
            try:
                with self._opener(request, timeout=self.timeout) as response:
                    response_payload = json.loads(response.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")
                detail = detail.replace(self.api_key, "***")
                retryable = exc.code in (408, 429) or exc.code >= 500
                if not retryable or attempt >= self.max_retries:
                    raise RuntimeError(
                        f"模型接口返回 HTTP {exc.code}：{detail}"
                    ) from exc
                self._sleep(self._retry_delay(attempt, exc.headers))
            except (urllib.error.URLError, TimeoutError) as exc:
                if attempt >= self.max_retries:
                    reason = getattr(exc, "reason", str(exc))
                    raise RuntimeError(f"无法连接模型接口：{reason}") from exc
                self._sleep(self._retry_delay(attempt, None))

        if response_payload is None:
            raise RuntimeError("模型接口未返回响应")

        try:
            message = response_payload["choices"][0]["message"]
            content = message["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("模型响应缺少 choices[0].message.content") from exc
        if not isinstance(content, str) or not content.strip():
            if isinstance(message.get("reasoning_content"), str):
                raise RuntimeError(
                    "模型完成思考但未生成最终文本；请由技能维护者关闭思考模式"
                    "或提高输出额度"
                )
            raise RuntimeError("模型未返回文本内容")
        return content.strip()

    @staticmethod
    def _retry_delay(attempt: int, headers: object | None) -> float:
        if headers is not None:
            retry_after = headers.get("Retry-After")
            if retry_after is not None:
                try:
                    return min(max(float(retry_after), 0.0), 30.0)
                except (TypeError, ValueError):
                    pass
        return min(float(2**attempt), 30.0)
