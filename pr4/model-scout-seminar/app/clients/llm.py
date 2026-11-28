"""Один OpenAI-совместимый клиент для всех провайдеров: меняются только base_url и ключ."""

import asyncio
import math
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import openai
from pydantic import BaseModel, ValidationError

from app.config import Settings
from app.services.registry import ModelEntry, Registry

JSON_HINT = '\n\nОтветь только JSON-объектом: {"reason": "коротко почему", "choice": "один вариант"}'


class Answer(BaseModel):
    reason: str
    choice: str


@dataclass
class Reply:
    outcome: str                 # ok или причина, почему ответа нет
    choice: str | None = None
    reason: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    seconds: float = 0.0
    error: str = ""
    request_id: str = ""
    response_id: str = ""
    response_model: str = ""
    retry_after_seconds: float | None = None


@dataclass
class StreamReply:
    ttft: float | None
    total: float
    output_tokens: int | None
    reasoning_tokens: int | None = None
    text_chunks: int = 0
    finish_reason: str | None = None


def provider_error_message(error: Exception, settings: Settings) -> str:
    """Preserve actionable diagnostics without echoing credentials in errors/logs."""
    body = getattr(error, "body", None)
    if isinstance(body, list) and body:
        body = body[0]
    if isinstance(body, dict):
        body = body.get("error", body)
    message = (body.get("message") or body.get("detail")) if isinstance(body, dict) else None
    message = str(message or getattr(error, "message", None) or error)
    for name in type(settings).model_fields:
        if name.endswith("_api_key") or name == "hf_token":
            secret = getattr(settings, name)
            if secret:
                message = message.replace(secret, "[REDACTED]")
    return message[:1000]


def retry_after(error: openai.APIStatusError) -> float | None:
    value = error.response.headers.get("retry-after")
    if value is None:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            date = parsedate_to_datetime(value)
            seconds = (date.replace(tzinfo=date.tzinfo or UTC) - datetime.now(UTC)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return None
    return max(0.0, seconds) if math.isfinite(seconds) else None


class LLMClient:
    def __init__(self, registry: Registry, settings: Settings):
        self.registry = registry
        self.settings = settings
        self.clients: dict[str, openai.AsyncOpenAI] = {}
        self.limits: dict[str, asyncio.Semaphore] = {}   # свой лимит на каждого провайдера

    async def close(self) -> None:
        await asyncio.gather(*(client.close() for client in self.clients.values()))

    def _client(self, entry: ModelEntry) -> openai.AsyncOpenAI:
        if entry.provider not in self.clients:
            provider = self.registry.provider_of(entry)
            key = self.settings.key_for(provider.key_env) or "not-configured"
            self.clients[entry.provider] = openai.AsyncOpenAI(
                base_url=provider.base_url, api_key=key,
                timeout=self.settings.request_timeout, max_retries=self.settings.max_retries)
            limit = min(provider.concurrency, self.settings.max_concurrency)
            self.limits[entry.provider] = asyncio.Semaphore(limit)
        return self.clients[entry.provider]

    def _params(self, entry: ModelEntry) -> dict:
        provider = self.registry.provider_of(entry)
        limit = min(self.settings.max_output_tokens,
                    entry.max_output_tokens or self.settings.max_output_tokens)
        params = {"model": entry.model, provider.limit_param: limit}
        if entry.reasoning_effort:              # отправляем, только если задано в реестре
            params["reasoning_effort"] = entry.reasoning_effort
        if entry.extra_body:
            params["extra_body"] = entry.extra_body
        return params

    async def ask(self, entry: ModelEntry, system: str, user: str) -> Reply:
        client = self._client(entry)
        json_mode = self.registry.provider_of(entry).structured == "json"
        messages = [{"role": "system", "content": system + (JSON_HINT if json_mode else "")},
                    {"role": "user", "content": user}]
        async with self.limits[entry.provider]:
            started = time.perf_counter()
            reply = await self._call(client, entry, messages, json_mode)
            reply.seconds = round(time.perf_counter() - started, 3)
        return reply

    async def _call(self, client, entry, messages, json_mode) -> Reply:
        params = self._params(entry)
        try:
            if json_mode:
                completion = await client.chat.completions.create(
                    messages=messages, response_format={"type": "json_object"}, **params)
            else:
                completion = await client.chat.completions.parse(
                    messages=messages, response_format=Answer, **params)
        except openai.LengthFinishReasonError as error:
            return with_usage(Reply("length"), error.completion)
        except openai.APITimeoutError as error:
            return Reply("timeout", error=provider_error_message(error, self.settings))
        except openai.APIConnectionError as error:
            return Reply("no_connection", error=provider_error_message(error, self.settings))
        except openai.APIStatusError as error:   # 429 сюда попадает, когда повторы SDK кончились
            return Reply(f"error_{error.status_code}", error=provider_error_message(error, self.settings),
                         request_id=getattr(error, "request_id", None) or "",
                         retry_after_seconds=retry_after(error))
        except ValidationError as error:         # ответ не по схеме; usage SDK здесь не возвращает
            return Reply("bad_json", error=provider_error_message(error, self.settings))
        except openai.OpenAIError as error:
            return Reply(f"error_{type(error).__name__}", error=provider_error_message(error, self.settings))
        if not completion.choices:
            return with_usage(Reply("bad_json"), completion)
        choice = completion.choices[0]
        if choice.finish_reason == "length":
            return with_usage(Reply("length"), completion)
        if choice.message.refusal:
            return with_usage(Reply("refusal"), completion)
        try:
            answer = choice.message.parsed if not json_mode else \
                Answer.model_validate_json(choice.message.content or "")
        except ValidationError:
            answer = None
        if answer is None:
            return with_usage(Reply("bad_json"), completion)
        return with_usage(Reply("ok", answer.choice, answer.reason), completion)

    async def stream(self, entry: ModelEntry, prompt: str) -> StreamReply:
        """TTFT до видимого текста. Кусок текста не равен токену: без usage скорость неизвестна."""
        client = self._client(entry)
        params = self._params(entry)
        async with self.limits[entry.provider]:
            started = time.perf_counter()
            first, tokens, reasoning, chunks, finish = None, None, None, 0, None
            stream = await client.chat.completions.create(
                messages=[{"role": "user", "content": prompt}], stream=True,
                stream_options={"include_usage": True}, **params)
            try:
                async for chunk in stream:
                    if chunk.choices:
                        finish = getattr(chunk.choices[0], "finish_reason", None) or finish
                    if chunk.choices and chunk.choices[0].delta.content:
                        first = first if first is not None else time.perf_counter() - started
                        chunks += 1
                    if chunk.usage:
                        tokens = chunk.usage.completion_tokens
                        details = chunk.usage.completion_tokens_details
                        reasoning = (details.reasoning_tokens or 0) if details else None
            finally:
                await stream.close()
            total = time.perf_counter() - started
        return StreamReply(first, total, tokens, reasoning, chunks, finish)


def with_usage(reply: Reply, completion) -> Reply:
    if completion:
        reply.request_id = getattr(completion, "_request_id", None) or ""
        reply.response_id = getattr(completion, "id", None) or ""
        reply.response_model = getattr(completion, "model", None) or ""
    usage = completion.usage if completion else None
    if usage:
        reply.input_tokens = usage.prompt_tokens
        reply.output_tokens = usage.completion_tokens
        details = usage.completion_tokens_details
        reply.reasoning_tokens = (details.reasoning_tokens or 0) if details else 0
    return reply
