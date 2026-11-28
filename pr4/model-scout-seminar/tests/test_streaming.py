"""Стриминг без сети: usage, неизвестные токены и освобождение потока."""

import asyncio
from types import SimpleNamespace

import pytest

from app.clients.llm import LLMClient
from app.services.registry import load_registry
from tests.conftest import ROOT


@pytest.mark.parametrize("with_usage", [True, False])
@pytest.mark.parametrize("with_text", [True, False])
def test_stream_usage_not_chunk_count(settings, with_usage, with_text):
    class FakeStream:
        closed = False

        def __aiter__(self):
            async def chunks():
                yield SimpleNamespace(choices=[SimpleNamespace(
                    delta=SimpleNamespace(content="Алматы" if with_text else None),
                    finish_reason="stop" if with_text else "length")], usage=None)
                if with_usage:
                    yield SimpleNamespace(choices=[], usage=SimpleNamespace(
                        completion_tokens=12, completion_tokens_details=SimpleNamespace(reasoning_tokens=7)))
            return chunks()

        async def close(self):
            self.closed = True

    async def scenario():
        llm = LLMClient(load_registry(ROOT / "models.toml"), settings)
        entry = llm.registry.models["luna"]
        stream = FakeStream()

        class FakeClient:
            closed = False

            def __init__(self):
                self.chat = SimpleNamespace(completions=self)

            async def create(self, **kwargs):
                assert kwargs["stream"] and kwargs["stream_options"]["include_usage"]
                return stream

            async def close(self):
                self.closed = True

        fake = FakeClient()
        llm.clients[entry.provider] = fake
        llm.limits[entry.provider] = asyncio.Semaphore(1)
        reply = await llm.stream(entry, "hello")
        assert stream.closed and reply.text_chunks == int(with_text)
        assert (reply.ttft is not None) == with_text, "no visible text means no TTFT measurement"
        assert reply.finish_reason == ("stop" if with_text else "length")
        assert reply.output_tokens == (12 if with_usage else None)
        assert reply.reasoning_tokens == (7 if with_usage else None)
        await llm.close()
        assert fake.closed
    asyncio.run(scenario())
