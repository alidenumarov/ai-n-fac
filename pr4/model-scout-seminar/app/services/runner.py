"""Прогон модели на наборе: задания идут параллельно, каждое оценивается точным совпадением."""

import asyncio
import logging
import uuid
from datetime import UTC, datetime

from app.clients.llm import LLMClient, Reply
from app.schemas import ItemResult, Run
from app.services.registry import ModelEntry
from app.services.suites import Item, Suite, normalize, render
from app.storage import RunStore

log = logging.getLogger("model_scout")


def new_run(model: str, suite: Suite, limit: int | None) -> Run:
    total = min(limit or len(suite.items), len(suite.items))
    run_id = f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{model}-{suite.name}-{uuid.uuid4().hex[:4]}"
    return Run(id=run_id, model=model, suite=suite.name, status="queued", total=total,
               created_at=datetime.now(UTC), suite_fingerprint=suite.fingerprint())


def score(item: Item, reply: Reply) -> ItemResult:
    outcome = reply.outcome
    if outcome == "ok" and (not isinstance(reply.choice, str)
                            or normalize(reply.choice) not in [normalize(c) for c in item.choices]):
        outcome = "invalid"   # модель выбрала то, чего нет среди вариантов
    correct = outcome == "ok" and normalize(reply.choice) == normalize(item.answer)
    return ItemResult(id=item.id, tags=item.tags, outcome=outcome, correct=correct,
                      choice=reply.choice, answer=item.answer, reason=reply.reason,
                      input_tokens=reply.input_tokens, output_tokens=reply.output_tokens,
                      reasoning_tokens=reply.reasoning_tokens, seconds=reply.seconds,
                      error=reply.error, request_id=reply.request_id, response_id=reply.response_id,
                      response_model=reply.response_model, retry_after_seconds=reply.retry_after_seconds)


async def execute(run: Run, suite: Suite, entry: ModelEntry, llm: LLMClient, store: RunStore):
    """Фоновая задача. Ошибка вызова модели становится исходом задания, а не падением прогона."""
    run.status = "running"
    store.save(run)

    async def one(item: Item):
        reply = await llm.ask(entry, suite.system_prompt(), render(item))
        result = score(item, reply)
        log.info("llm model=%s item=%s outcome=%s in=%d out=%d reasoning=%d seconds=%.2f",
                 entry.id, item.id, result.outcome, reply.input_tokens, reply.output_tokens,
                 reply.reasoning_tokens, reply.seconds)
        run.results.append(result)
        run.done += 1
        run.correct += result.correct
        store.save(run)   # прогресс виден в GET /v1/runs/{id}

    try:
        # TaskGroup отменяет остальные задания при ошибке: failed-прогон больше не меняется.
        async with asyncio.TaskGroup() as group:
            for item in suite.items[: run.total]:
                group.create_task(one(item))
        order = {item.id: i for i, item in enumerate(suite.items)}
        run.results.sort(key=lambda r: order[r.id])
        run.status = "finished"
    except Exception as error:   # ошибка в нашем коде: прогон помечаем, сервер живёт дальше
        log.exception("run %s failed", run.id)
        run.status, run.error = "failed", f"{type(error).__name__}: {error}"
    run.finished_at = datetime.now(UTC)
    store.save(run)
