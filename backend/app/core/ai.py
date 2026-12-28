"""Calling an AI text model: one question in, one text answer out.

AI_PROVIDER=off (the default) means the feature is not set up: `complete()` raises NOT_CONFIGURED.
`openai` speaks the OpenAI chat completions format (OpenAI itself, or Azure OpenAI with
AI_BASE_URL=https://<resource>.openai.azure.com/openai/v1), `anthropic` the Anthropic Messages
format. No provider or model is preselected: the operator picks them in the environment. Another
one is one more function in `_PROVIDERS`.

The caller decides what may be sent; this module only sends it. Nothing of a request or an answer
is ever logged, only the provider's status, the time and the token counts. A failed call is never
repeated here: every call costs money, so trying again is the user's decision.
"""

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)

ANTHROPIC_VERSION = "2026-10-21"
MAX_RESPONSE_BYTES = 1024 * 1024


class AiFailure(StrEnum):
    NOT_CONFIGURED = "not_configured"
    UNAVAILABLE = "unavailable"
    RATE_LIMITED = "rate_limited"
    TIMEOUT = "timeout"
    INVALID = "invalid"  # empty, cut off, refused or not in the provider's format


class AiError(Exception):
    def __init__(self, failure: AiFailure, detail: str = "") -> None:
        super().__init__(f"{failure.value}: {detail}" if detail else failure.value)
        self.failure = failure


@dataclass(frozen=True)
class AiRequest:
    system: str  # our own instructions
    user: str  # the data and the user's wish, never trusted


@dataclass(frozen=True)
class AiAnswer:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None


async def _post(
    client: httpx.AsyncClient, url: str, headers: dict[str, str], body: dict[str, Any]
) -> dict[str, Any]:
    async with client.stream("POST", url, headers=headers, json=body) as response:
        if response.status_code == 429:
            raise AiError(AiFailure.RATE_LIMITED, "HTTP 429")
        if response.status_code in (408, 504):
            raise AiError(AiFailure.TIMEOUT, f"HTTP {response.status_code}")
        if response.status_code != 200:
            # 401 or 404 = a wrong key or model name: the log line tells the operator.
            raise AiError(AiFailure.UNAVAILABLE, f"HTTP {response.status_code}")
        data = bytearray()
        async for chunk in response.aiter_bytes():
            data += chunk
            if len(data) > MAX_RESPONSE_BYTES:
                raise AiError(AiFailure.INVALID, "response too large")
    try:
        parsed = json.loads(data)
    except ValueError:
        raise AiError(AiFailure.INVALID, "not JSON") from None
    if not isinstance(parsed, dict):
        raise AiError(AiFailure.INVALID, "not a JSON object")
    return parsed


async def _openai(client: httpx.AsyncClient, request: AiRequest, settings: Settings) -> AiAnswer:
    body = await _post(
        client,
        f"{settings.ai_url}/chat/completions",
        {"Authorization": f"Bearer {settings.ai_api_key}"},
        {
            "model": settings.ai_model,
            "max_completion_tokens": settings.ai_max_output_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
        },
    )
    choice = body["choices"][0]
    if choice["finish_reason"] != "stop":
        raise AiError(AiFailure.INVALID, f"finish_reason {choice['finish_reason']}")
    usage = body.get("usage") or {}
    return AiAnswer(
        choice["message"]["content"] or "",
        usage.get("prompt_tokens"),
        usage.get("completion_tokens"),
    )


async def _anthropic(client: httpx.AsyncClient, request: AiRequest, settings: Settings) -> AiAnswer:
    body = await _post(
        client,
        f"{settings.ai_url}/messages",
        {"x-api-key": settings.ai_api_key, "anthropic-version": ANTHROPIC_VERSION},
        {
            "model": settings.ai_model,
            "max_tokens": settings.ai_max_output_tokens,
            "system": request.system,
            "messages": [{"role": "user", "content": request.user}],
        },
    )
    if body["stop_reason"] != "end_turn":
        raise AiError(AiFailure.INVALID, f"stop_reason {body['stop_reason']}")
    usage = body.get("usage") or {}
    return AiAnswer(
        "".join(block["text"] for block in body["content"] if block["type"] == "text"),
        usage.get("input_tokens"),
        usage.get("output_tokens"),
    )


_PROVIDERS: dict[str, Callable[[httpx.AsyncClient, AiRequest, Settings], Awaitable[AiAnswer]]] = {
    "openai": _openai,
    "anthropic": _anthropic,
}


def _http_client(settings: Settings) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=settings.ai_timeout_seconds)


async def deliver(request: AiRequest, settings: Settings) -> AiAnswer:
    """The one place that reaches the provider. Tests replace this function."""
    async with _http_client(settings) as client:
        return await _PROVIDERS[settings.ai_provider](client, request, settings)


async def complete(request: AiRequest, settings: Settings) -> str:
    """The model's answer, or AiError. The time limit covers the whole call."""
    if not settings.ai_configured:
        raise AiError(AiFailure.NOT_CONFIGURED)
    started = time.monotonic()
    try:
        async with asyncio.timeout(settings.ai_timeout_seconds):
            answer = await deliver(request, settings)
        if not answer.text.strip():
            raise AiError(AiFailure.INVALID, "empty answer")
    except AiError as exc:
        failed = exc
    except (TimeoutError, httpx.TimeoutException):
        failed = AiError(AiFailure.TIMEOUT)
    except httpx.HTTPError as exc:
        failed = AiError(AiFailure.UNAVAILABLE, type(exc).__name__)
    except (KeyError, IndexError, TypeError, AttributeError):
        failed = AiError(AiFailure.INVALID, "unexpected response format")
    else:
        logger.info(
            "AI answer from %s (%s) in %.1f s, tokens in=%s out=%s",
            settings.ai_provider,
            settings.ai_model,
            time.monotonic() - started,
            answer.input_tokens,
            answer.output_tokens,
        )
        return answer.text
    logger.warning(
        "AI call to %s (%s) failed after %.1f s: %s",
        settings.ai_provider,
        settings.ai_model,
        time.monotonic() - started,
        failed,
    )
    raise failed
