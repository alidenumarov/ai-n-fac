"""Клиент LLM без сети: подменяем внутренний AsyncOpenAI заглушкой."""

import asyncio
import json
from types import SimpleNamespace

import httpx2
import openai

from app.clients.llm import LLMClient
from app.services.registry import load_registry
from tests.conftest import ROOT


def completion(content, finish="stop"):
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5, completion_tokens_details=None)
    message = SimpleNamespace(content=content, refusal=None, parsed=None)
    return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason=finish)],
                           usage=usage)


class FakeCompletions:
    def __init__(self, result):
        self.result, self.kwargs = result, None

    async def create(self, **kwargs):
        self.kwargs = kwargs
        if isinstance(result := self.result, Exception):
            raise result
        return result


def ask(settings, alias, result):
    llm = LLMClient(load_registry(ROOT / "models.toml"), settings)
    entry = llm.registry.models[alias]
    llm._client(entry)   # создаёт семафор провайдера
    fake = FakeCompletions(result)
    llm.clients[entry.provider] = SimpleNamespace(chat=SimpleNamespace(completions=fake))
    return asyncio.run(llm.ask(entry, "system", "user")), fake.kwargs


def test_json_mode_provider(settings):
    reply, sent = ask(settings, "nemotron-super", completion(json.dumps({"reason": "r", "choice": "да"})))
    assert reply.outcome == "ok" and reply.choice == "да" and reply.input_tokens == 10
    assert sent["response_format"] == {"type": "json_object"}
    assert "JSON" in sent["messages"][0]["content"], "в JSON mode схему подсказываем в промпте"
    assert "reasoning_effort" not in sent, "в реестре не задан — не отправляем"


def test_json_mode_bad_json(settings):
    reply, _ = ask(settings, "nemotron-super", completion("не JSON"))
    assert reply.outcome == "bad_json"


def test_persistent_429_is_outcome(settings):
    response = httpx2.Response(429, request=httpx2.Request("POST", "https://example.com"))
    error = openai.RateLimitError("rate limit", response=response, body=None)
    reply, _ = ask(settings, "nemotron-super", error)
    assert reply.outcome == "error_429"


def test_params_follow_registry(settings):
    llm = LLMClient(load_registry(ROOT / "models.toml"), settings)
    models = llm.registry.models
    assert "reasoning_effort" not in llm._params(models["gemini-lite"]), "не задан в реестре — не шлём"
    assert llm._params(models["luna-think"])["reasoning_effort"] == "high"
    assert "max_completion_tokens" in llm._params(models["luna"])
    assert llm._params(models["qwen"])["extra_body"] == {"reasoning_format": "parsed"}


def test_every_model_has_a_provider():
    registry = load_registry(ROOT / "models.toml")
    for entry in registry.models.values():
        assert entry.provider in registry.providers, entry.id
