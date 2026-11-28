"""Тест скорости: один короткий запрос со стримингом."""

import logging

from app.clients.llm import LLMClient
from app.schemas import SpeedTestOut
from app.services.registry import ModelEntry

log = logging.getLogger("model_scout")

PROMPT = "Перечисли через запятую 30 городов Казахстана. Только названия, без пояснений."


async def speed_test(llm: LLMClient, entry: ModelEntry) -> SpeedTestOut:
    reply = await llm.stream(entry, PROMPT)
    # Не смешиваем скрытые reasoning-токены (до TTFT) с видимым ответом (после TTFT).
    visible = (reply.output_tokens - reply.reasoning_tokens
               if reply.output_tokens is not None and reply.reasoning_tokens is not None else None)
    seconds = reply.total - reply.ttft if reply.ttft is not None else 0
    speed = (visible / seconds if visible is not None and visible > 0 and seconds > 0
             and reply.text_chunks and reply.finish_reason != "length" else None)
    log.info("llm model=%s speed-test ttft=%s total=%.2f out=%s tps=%s",
             entry.id, reply.ttft, reply.total, reply.output_tokens, speed)
    return SpeedTestOut(model=entry.id,
                        ttft_seconds=round(reply.ttft, 3) if reply.ttft is not None else None,
                        finish_reason=reply.finish_reason,
                        total_seconds=round(reply.total, 3), output_tokens=reply.output_tokens,
                        reasoning_tokens=reply.reasoning_tokens, text_chunks=reply.text_chunks,
                        tokens_per_second=round(speed, 1) if speed is not None else None)
