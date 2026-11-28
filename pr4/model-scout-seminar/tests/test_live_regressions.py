"""Regression tests derived from authenticated probes; no network or real credentials."""

import asyncio
from types import SimpleNamespace

import httpx2
import openai
import pytest

from app.clients.llm import Reply, StreamReply, retry_after
from app.services.registry import load_registry
from app.services.runner import score
from app.services.speed import speed_test
from app.services.suites import load_suite
from tests.conftest import ROOT
from tests.test_llm_client import ask, completion


def test_open_arena_pairs_are_reserved_before_vote(client, run_model, monkeypatch):
    for model in ("luna", "oss-20b"):
        run_model(model, "detective")
    monkeypatch.setattr("app.services.arena.random.choice", lambda pairs: pairs[0])
    first = client.post("/v1/arena/battles").json()
    second = client.post("/v1/arena/battles").json()
    assert first["question"] != second["question"], "pending pairs must not be shown twice"


def test_model_availability_respects_global_switch(client, settings, fake_llm):
    settings.live_calls = False
    models = client.get("/v1/models").json()
    assert not any(m["available"] for m in models)
    luna = next(m for m in models if m["id"] == "luna")
    assert luna["key_configured"] and "LIVE_CALLS=0" in luna["unavailable_reason"]
    assert client.post("/v1/runs", json={"model": "luna", "suite": "toy"}).status_code == 403
    assert fake_llm.calls == 0


def test_retired_endpoint_is_disabled_even_with_key(client, settings, fake_llm):
    settings.nvidia_api_key = "test-nvidia"
    entry = client.app.state.registry.models["nemotron-super"]   # как было с DeepSeek 16.11.2026
    entry.live_enabled, entry.disabled_reason = False, "Endpoint NVIDIA удалён (410 Gone)"
    model = next(m for m in client.get("/v1/models").json() if m["id"] == "nemotron-super")
    assert model["key_configured"] and not model["available"] and not model["live_enabled"]
    assert "410" in model["unavailable_reason"]
    response = client.post("/v1/runs", json={"model": "nemotron-super", "suite": "toy"})
    assert response.status_code == 410
    assert fake_llm.calls == 0


def test_transient_outage_is_not_permanently_disabled():
    models = load_registry(ROOT / "models.toml").models
    assert models["gemini-flash"].live_enabled, "503 в часы пик — не повод отключать модель навсегда"
    assert all(m.live_enabled for m in models.values() if m.provider == "nvidia")


def test_output_budget_uses_smaller_model_or_global_limit(settings):
    from app.clients.llm import LLMClient

    registry = load_registry(ROOT / "models.toml")
    llm = LLMClient(registry, settings)
    assert llm._params(registry.models["qwen"])["max_completion_tokens"] == 512
    assert llm._params(registry.models["qwen-think"])["max_completion_tokens"] == 8000
    settings.max_output_tokens = 128
    assert llm._params(registry.models["qwen"])["max_completion_tokens"] == 128


def test_provider_error_is_actionable_redacted_and_persisted(settings):
    response = httpx2.Response(429, headers={"retry-after": "11.88", "x-request-id": "req-quota"},
                              request=httpx2.Request("POST", "https://example.com"))
    error = openai.RateLimitError("quota", response=response,
                                 body={"error": {"message": "OTPM limit 1000; key sk-test"}})
    reply, _ = ask(settings, "nemotron-super", error)
    assert reply.outcome == "error_429" and "OTPM limit 1000" in reply.error
    assert "sk-test" not in reply.error and "[REDACTED]" in reply.error
    assert reply.request_id == "req-quota" and reply.retry_after_seconds == 11.88
    item = load_suite(ROOT / "data/suites", "detective").items[0]
    result = score(item, reply)
    assert result.error == reply.error and result.request_id == reply.request_id
    assert result.retry_after_seconds == 11.88


@pytest.mark.parametrize("header, expected", [("0", 0), ("2.5", 2.5), ("-1", 0),
                                               ("NaN", None), ("inf", None), ("invalid", None)])
def test_retry_after_invalid_or_numeric(header, expected):
    response = httpx2.Response(429, headers={"retry-after": header},
                              request=httpx2.Request("POST", "https://example.com"))
    assert retry_after(openai.RateLimitError("quota", response=response, body=None)) == expected


def test_response_identifiers_and_reasoning_usage_are_retained(settings):
    value = completion('{"reason":"r","choice":"да"}')
    value.id, value.model, value._request_id = "completion-1", "served-model", "req-1"
    value.usage.completion_tokens_details = SimpleNamespace(reasoning_tokens=3)
    reply, _ = ask(settings, "nemotron-super", value)
    assert (reply.request_id, reply.response_id, reply.response_model) == (
        "req-1", "completion-1", "served-model")
    assert reply.output_tokens == 5 and reply.reasoning_tokens == 3, "do not add reasoning twice"


@pytest.mark.parametrize("reply", [
    StreamReply(None, 2, 768, reasoning_tokens=768, text_chunks=0, finish_reason="length"),
    StreamReply(None, 2, None, text_chunks=0),
    StreamReply(1, 2, 12, reasoning_tokens=None, text_chunks=3),
    StreamReply(1, 2, 5, reasoning_tokens=7, text_chunks=3),
    StreamReply(1, 2, 12, reasoning_tokens=0, text_chunks=3, finish_reason="length"),
])
def test_incomplete_or_unknown_stream_has_no_speed(settings, reply):
    class Client:
        async def stream(self, entry, prompt):
            return reply

    entry = load_registry(ROOT / "models.toml").models["luna"]
    result = asyncio.run(speed_test(Client(), entry))
    assert result.tokens_per_second is None
    assert result.ttft_seconds == reply.ttft
    assert result.finish_reason == reply.finish_reason


def test_visible_completed_stream_has_speed():
    class Client:
        async def stream(self, entry, prompt):
            return StreamReply(1, 3, 14, reasoning_tokens=4, text_chunks=3, finish_reason="stop")

    entry = load_registry(ROOT / "models.toml").models["luna"]
    result = asyncio.run(speed_test(Client(), entry))
    assert result.tokens_per_second == 5 and result.ttft_seconds == 1


@pytest.mark.parametrize("kind, status", [("timeout", 504), ("quota", 502)])
def test_speed_errors_do_not_leak_keys(client, fake_llm, kind, status):
    async def stream(entry, prompt):
        request = httpx2.Request("POST", "https://example.com")
        if kind == "timeout":
            raise openai.APITimeoutError(request=request)
        response = httpx2.Response(429, request=request, headers={"retry-after": "3"})
        raise openai.RateLimitError("key sk-test", response=response, body=None)

    fake_llm.stream = stream
    response = client.post("/v1/speed-tests", json={"model": "luna"})
    assert response.status_code == status and "sk-test" not in response.text
    if kind == "quota":
        assert response.headers["retry-after"] == "3"


def test_error_defaults_keep_historical_results_loadable():
    from app.schemas import ItemResult

    result = ItemResult(id="old", tags=[], outcome="ok", correct=True, choice="yes", answer="yes",
                        reason="r", input_tokens=1, output_tokens=1, reasoning_tokens=0, seconds=1)
    assert result.attempts == 1 and result.request_id == "" and result.error == ""


def test_runner_keeps_error_reason_separate_from_model_explanation():
    item = load_suite(ROOT / "data/suites", "detective").items[0]
    result = score(item, Reply("error_410", error="endpoint retired", request_id="req-retired"))
    assert not result.correct and result.reason == "" and result.error == "endpoint retired"
