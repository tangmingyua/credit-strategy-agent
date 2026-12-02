"""OpenAI 兼容的 Chat Completions 客户端。

一次模型调用 = 向模型服务发一次请求（可能返回文本，也可能返回工具调用）。
密钥只放在请求头中，不要打印、不要写入日志或事件。
本模块不依赖 Pi 或其他 Agent 运行时。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from credit_strategy_agent.config import settings
from credit_strategy_agent.harness.errors import HarnessError


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ModelResponse:
    content: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str | None = None
    raw_assistant_message: dict[str, Any] = field(default_factory=dict)


class ModelClient(Protocol):
    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        model: str | None = None,
    ) -> ModelResponse: ...


def _normalize_base_url(url: str) -> str:
    return url.rstrip("/")


def _parse_arguments(raw: Any) -> dict[str, Any]:
    import json

    if raw is None or raw == "":
        return {}
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise HarnessError("MODEL_INVALID_TOOL_ARGS", "模型返回的工具参数不是合法 JSON。") from exc
        if not isinstance(value, dict):
            raise HarnessError("MODEL_INVALID_TOOL_ARGS", "模型返回的工具参数必须是 JSON 对象。")
        return value
    raise HarnessError("MODEL_INVALID_TOOL_ARGS", "模型返回的工具参数类型不受支持。")


class OpenAICompatibleClient:
    """调用 OpenAI 兼容的 /chat/completions。"""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float = 60.0,
    ) -> None:
        self._base_url = _normalize_base_url(base_url if base_url is not None else settings.model_base_url)
        self._api_key = api_key if api_key is not None else settings.model_api_key
        self._model = model if model is not None else settings.model_name
        self._timeout = timeout

    def _ensure_configured(self) -> None:
        if not self._api_key:
            raise HarnessError(
                "MODEL_NOT_CONFIGURED",
                "未配置 MODEL_API_KEY，无法发起模型调用。请在本地 .env 中填写后重试。",
            )
        if not self._base_url:
            raise HarnessError(
                "MODEL_NOT_CONFIGURED",
                "未配置 MODEL_BASE_URL，无法发起模型调用。请在本地 .env 中填写兼容 OpenAI 的接口根地址（含 /v1，不含 /chat/completions）。",
            )
        if not self._model:
            raise HarnessError(
                "MODEL_NOT_CONFIGURED",
                "未配置 MODEL_NAME，无法发起模型调用。请在本地 .env 中填写模型名称。",
            )

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        model: str | None = None,
    ) -> ModelResponse:
        self._ensure_configured()
        model_name = model or self._model
        url = f"{self._base_url}/chat/completions"
        payload: dict[str, Any] = {
            "model": model_name,
            "messages": messages,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        # 外部接口：OpenAI 兼容 Chat Completions。密钥只出现在 Authorization 头，不记录请求头。
        try:
            with httpx.Client(timeout=self._timeout) as client:
                response = client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise HarnessError("MODEL_HTTP_FAILED", "调用模型接口失败，请稍后重试。") from exc

        if response.status_code >= 400:
            raise HarnessError(
                "MODEL_HTTP_FAILED",
                f"模型接口返回 HTTP {response.status_code}。",
                details={"status_code": response.status_code},
            )
        try:
            body = response.json()
        except ValueError as exc:
            raise HarnessError("MODEL_HTTP_FAILED", "模型接口返回的不是合法 JSON。") from exc

        try:
            choice = body["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise HarnessError("MODEL_HTTP_FAILED", "模型接口返回结构不符合 Chat Completions 约定。") from exc

        tool_calls: list[ToolCall] = []
        for item in message.get("tool_calls") or []:
            function = item.get("function") or {}
            tool_calls.append(
                ToolCall(
                    id=str(item.get("id") or ""),
                    name=str(function.get("name") or ""),
                    arguments=_parse_arguments(function.get("arguments")),
                )
            )
        return ModelResponse(
            content=message.get("content"),
            tool_calls=tool_calls,
            finish_reason=choice.get("finish_reason"),
            raw_assistant_message=message,
        )
