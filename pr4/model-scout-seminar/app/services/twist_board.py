"""Готовое. Доска задачи 2: «классика» против «подвоха» и живая проверка своей задачи."""

import asyncio
import json
import os
import re
import tempfile
from pathlib import Path
from threading import Lock

from app.clients.llm import LLMClient
from app.schemas import CaseDefinition, Caught, Run, TwistBoard, TwistCase, TwistRow, TwistTry, TwistVerdict
from app.services import metrics, twist
from app.services.leaderboard import latest_runs
from app.services.registry import ModelEntry, Registry
from app.services.suites import Item, Suite, normalize, render


def build_board(runs: list[Run], classic: Suite, twisted: Suite, registry: Registry) -> TwistBoard:
    """Точность каждой модели на известных загадках и на их изменённых версиях."""
    classic_runs, twist_runs = latest_runs(runs, classic), latest_runs(runs, twisted)
    items = {item.id: item for item in twisted.items}
    traps = {item.id: item.trap for item in twisted.items if item.trap}
    todo: set[str] = set()
    rows = []
    for model in sorted(classic_runs.keys() & twist_runs.keys()):
        entry = registry.models.get(model)
        results = twist_runs[model].results
        classic_acc = metrics.accuracy([r.correct for r in classic_runs[model].results])
        twist_acc = metrics.accuracy([r.correct for r in results])
        try:
            rate = twist.recital_rate(results, traps)
        except NotImplementedError:
            rate = None
            todo.add("recital_rate")
        caught = [Caught(id=r.id, question=items[r.id].question, answer=r.answer, trap=traps[r.id],
                         choice=r.choice, reason=r.reason)
                  for r in results
                  if r.id in traps and r.choice and normalize(r.choice) == normalize(traps[r.id])]
        rows.append(TwistRow(model=model, title=entry.title if entry and entry.title else model,
                             n=len(results), classic_accuracy=classic_acc, twist_accuracy=twist_acc,
                             drop=classic_acc - twist_acc, recital_rate=rate,
                             caught=caught if rate is not None else []))
    rows.sort(key=lambda row: -row.twist_accuracy)
    board = TwistBoard(rows=rows)
    try:
        board.classic_saturated = twist.is_saturated([row.classic_accuracy for row in rows])
        board.twist_saturated = twist.is_saturated([row.twist_accuracy for row in rows])
    except NotImplementedError:
        todo.add("is_saturated")
    board.todo = sorted(todo)
    return board


def check_case(case: CaseDefinition) -> None:
    """Проверка формы. Правильность эталона автор проверяет своим решением."""
    if len(case.question.strip()) < 10:
        raise ValueError("Условие должно содержать не меньше 10 символов без крайних пробелов")
    choices = [normalize(choice) for choice in case.choices]
    if not all(choices) or len(set(choices)) != len(choices):
        raise ValueError("Варианты ответа должны быть непустыми и разными")
    if normalize(case.answer) not in choices:
        raise ValueError("Правильный ответ должен быть одним из вариантов")
    if normalize(case.trap) not in choices:
        raise ValueError("Ответ-ловушка должен быть одним из вариантов")
    if normalize(case.answer) == normalize(case.trap):
        raise ValueError("Ловушка должна отличаться от правильного ответа: иначе подвоха нет")


async def try_case(case: TwistCase, entries: list[ModelEntry], system: str, llm: LLMClient,
                   folder: Path) -> TwistTry:
    """Живой вызов: одна задача, несколько моделей одновременно. Задача сохраняется в my.jsonl."""
    item_id = save_case(folder, case)
    item = Item(id=item_id, tags=["my"], question=case.question, choices=case.choices,
                answer=case.answer, trap=case.trap)
    replies = await asyncio.gather(*(llm.ask(entry, system, render(item)) for entry in entries))
    verdicts = []
    for entry, reply in zip(entries, replies, strict=True):
        if reply.outcome != "ok" or not reply.choice:
            verdict = "failed"
        elif normalize(reply.choice) == normalize(case.answer):
            verdict = "solved"
        elif normalize(reply.choice) == normalize(case.trap):
            verdict = "recited"
        else:
            verdict = "wrong"
        verdicts.append(TwistVerdict(
            model=entry.id, title=entry.title or entry.id, verdict=verdict, choice=reply.choice,
            reason=reply.reason if reply.outcome == "ok" else
                   f"вызов не удался: {reply.outcome}" + (f" — {reply.error}" if reply.error else ""),
            seconds=reply.seconds))
    return TwistTry(id=item_id, caught=sum(v.verdict == "recited" for v in verdicts), verdicts=verdicts)


_save_lock = Lock()


def save_case(folder: Path, case: CaseDefinition) -> str:
    """Проверка и атомарное сохранение; параллельные запросы не теряют записи."""
    check_case(case)
    with _save_lock:
        folder.mkdir(parents=True, exist_ok=True)
        return _save_case(folder, case)


def _save_case(folder: Path, case: CaseDefinition) -> str:
    """Повтор того же вопроса заменяет старую запись, сохраняя id."""
    path = folder / "my.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    rows = [json.loads(line) for line in lines if line.strip()]
    same = next((row for row in rows if normalize(row["question"]) == normalize(case.question)), None)
    numbers = [int(match.group(1)) for row in rows if (match := re.fullmatch(r"my-(\d+)", row["id"]))]
    item_id = same["id"] if same else f"my-{max(numbers, default=0) + 1:02d}"
    row = {"id": item_id, "tags": ["my"], "question": case.question, "choices": case.choices,
           "answer": case.answer, "trap": case.trap, "explanation": case.explanation}
    rows = [row if old["id"] == item_id else old for old in rows] if same else [*rows, row]
    fd, temporary = tempfile.mkstemp(dir=folder, suffix=".tmp")   # атомарно: не оставим полфайла
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return item_id
