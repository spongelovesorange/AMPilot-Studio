"""Bounded connectivity checks for the local provider editor. No user data is sent."""
from __future__ import annotations

import asyncio
import json
import re
from urllib.parse import urlsplit

import httpx

from runtime.provider_registry import valid_model_id


class ProbeError(Exception):
    """A message safe to display. Never expose transport errors or upstream bodies."""


_NON_CHAT = re.compile(
    r"(?:^|[/:._-])(?:embed(?:dings?)?|rerank(?:er)?|moderation|whisper|speech|audio|"
    r"tts|asr|realtime|images?|dall-?e|stable-diffusion|flux|video|sora|music|bge)(?:$|[/:._-])",
    re.I,
)
_STATUS = {
    401: "密钥未通过验证，请检查或更换密钥。",
    403: "访问被拒绝，请检查密钥权限或额度。",
    404: "接口或模型不存在，请核对地址并刷新模型列表。",
    429: "服务限流或额度不足，请稍后重试。",
}


async def _fetch(base_url: str, api_key: str, body: dict | None = None) -> bytes:
    chat = body is not None
    deadline = 35 if chat else 12
    limit = 128 * 1024 if chat else 1024 * 1024
    try:
        url = urlsplit(base_url)
        if (url.scheme not in {"http", "https"} or not url.hostname or url.username is not None
                or url.query or url.fragment):
            raise ProbeError("请检查 API 地址。")
        if not api_key or not all(33 <= ord(c) <= 126 for c in api_key):
            raise ProbeError("请检查密钥格式。")
        endpoint = base_url.rstrip("/") + ("/chat/completions" if chat else "/models")
        headers = {"Authorization": "Bearer " + api_key, "Accept-Encoding": "identity"}
        # A slow stream of keepalives must not reset the overall deadline.
        async with asyncio.timeout(deadline), httpx.AsyncClient(
            trust_env=False, follow_redirects=False, timeout=httpx.Timeout(deadline, connect=5)
        ) as client:
            async with client.stream("POST" if chat else "GET", endpoint, headers=headers, json=body) as response:
                code = response.status_code
                if 300 <= code < 400:
                    raise ProbeError("接口要求重定向，已停止。请核对 API 地址。")
                if code != 200:
                    raise ProbeError(f"HTTP {code} · " + _STATUS.get(code, "服务未接受请求，请检查来源或稍后重试。"))
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(data) + len(chunk) > limit:
                        raise ProbeError("服务返回的数据过大，已停止检查。")
                    data.extend(chunk)
                    if chat and data[-64:].rstrip().endswith((b"data: [DONE]", b"data:[DONE]")):
                        break
                return bytes(data)
    except (httpx.TimeoutException, TimeoutError):
        raise ProbeError("连接或响应超时，请稍后重试。") from None
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, TypeError):
        raise ProbeError("无法连接服务，请检查地址和网络。") from None


def _chat_model(name: object, api_key: str) -> bool:
    return (valid_model_id(name) and api_key not in name and not _NON_CHAT.search(name))


def catalog(base_url: str, api_key: str) -> list[str]:
    data = asyncio.run(_fetch(base_url, api_key))
    try:
        rows = json.loads(data)["data"]
        if not isinstance(rows, list):
            raise ValueError
    except (ValueError, KeyError, TypeError, RecursionError):
        raise ProbeError("模型列表格式不兼容，请检查接口地址。") from None
    models = {row["id"] for row in rows if isinstance(row, dict) and _chat_model(row.get("id"), api_key)}
    if not models:
        raise ProbeError("未找到可用的对话模型，请检查密钥权限。")
    return sorted(models)


def check_model(base_url: str, api_key: str, model: str) -> None:
    """Require a complete streamed tool call, without executing anything it returns."""
    if not _chat_model(model, api_key):
        raise ProbeError("模型标识无效，请刷新列表后重选。")
    body = {
        "model": model, "stream": True, "tool_choice": "auto", "max_tokens": 1024,
        "messages": [{"role": "user", "content": "Call check_color exactly once with color blue. No text."}],
        "tools": [{"type": "function", "function": {
            "name": "check_color",
            "description": "Check a sample color.",
            "parameters": {"type": "object", "required": ["color"], "additionalProperties": False,
                           "properties": {"color": {"type": "string", "enum": ["blue", "green"]}}},
        }}],
    }
    data = asyncio.run(_fetch(base_url, api_key, body))
    name = arguments = call_id = ""
    finish = None
    try:
        for line in data.decode("utf-8").splitlines():
            if not line.startswith("data:"):
                continue
            raw = line[5:].strip()
            if raw == "[DONE]":
                break
            event = json.loads(raw)
            if event.get("error"):
                raise ProbeError("服务中断了测试，请稍后重试。")
            if not event.get("choices"):
                continue
            choice = event["choices"][0]
            finish = choice.get("finish_reason") or finish
            for part in choice.get("delta", {}).get("tool_calls", []):
                if part.get("index", 0) != 0 or part.get("type", "function") != "function":
                    raise ValueError
                call_id = part.get("id") or call_id
                function = part.get("function", {})
                name += function.get("name", "")
                arguments += function.get("arguments", "")
        if finish == "length":
            raise ProbeError("测试回复超出长度限制，未完成工具调用。")
        if (finish not in ("tool_calls", "stop") or not isinstance(call_id, str) or not call_id
                or name != "check_color" or json.loads(arguments) != {"color": "blue"}):
            raise ValueError
    except (AttributeError, TypeError, ValueError, KeyError, IndexError, RecursionError):
        raise ProbeError("未收到完整的流式工具调用，请换一个模型或稍后重试。") from None
