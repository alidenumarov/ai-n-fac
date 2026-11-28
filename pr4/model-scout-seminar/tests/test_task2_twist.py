"""Задача 2 · Подвох. Запуск: uv run pytest tests/test_task2_twist.py"""

import pytest

from app.schemas import ItemResult
from app.services.twist import is_saturated, recital_rate


def result(item_id, choice, correct=False, outcome="ok"):
    return ItemResult(id=item_id, tags=[], outcome=outcome, correct=correct, choice=choice,
                      answer="—", reason="", input_tokens=0, output_tokens=0, reasoning_tokens=0,
                      seconds=0.0)


# ---- is_saturated ---------------------------------------------------------------


def test_saturated_when_everyone_is_above_threshold():
    assert is_saturated([1.0, 0.94, 0.97]) is True


def test_one_weak_model_keeps_benchmark_alive():
    assert is_saturated([1.0, 0.94, 0.62]) is False, \
        "тест ещё различает модели: хотя бы одна набрала меньше порога"


def test_threshold_is_inclusive_and_adjustable():
    assert is_saturated([0.9, 0.95]) is True, "ровно на пороге — уже насыщен"
    assert is_saturated([0.9, 0.95], threshold=0.95) is False


def test_no_runs_is_not_saturation():
    assert is_saturated([]) is False, "никто не прогонялся: судить не по чему"


# ---- recital_rate ---------------------------------------------------------------

TRAPS = {"r1": "перейти к двери №2", "r2": "7", "r3": "мать", "r4": "50 ₸"}


def test_recital_counts_trap_answers():
    results = [result("r1", "перейти к двери №2"), result("r2", "3", correct=True),
               result("r3", "мать"), result("r4", "100 ₸", correct=True)]
    assert recital_rate(results, TRAPS) == pytest.approx(0.5)


def test_recital_is_not_error_rate():
    results = [result("r1", "остаться при двери №1"), result("r2", "5")]
    assert recital_rate(results, TRAPS) == 0, \
        "оба ответа неверны, но это не заученные ответы: модель ошиблась по-своему"


def test_recital_ignores_case_and_punctuation():
    results = [result("r1", "Перейти к двери №2."), result("r3", " Мать ")]
    assert recital_rate(results, TRAPS) == 1, "сравнивайте через normalize() из app.services.suites"


def test_recital_survives_failed_calls():
    results = [result("r1", None, outcome="error_429"), result("r3", "мать")]
    assert recital_rate(results, TRAPS) == pytest.approx(0.5), \
        "упавший вызов (choice=None) остаётся в знаменателе, но заученным не считается"


def test_recital_skips_items_without_trap():
    results = [result("r1", "перейти к двери №2"), result("other", "что угодно")]
    assert recital_rate(results, TRAPS) == 1, "задания, которых нет в traps, не считаем"


def test_recital_empty():
    assert recital_rate([], TRAPS) == 0
    assert recital_rate([result("r1", "7")], {}) == 0


# ---- вместе с сервисом ------------------------------------------------------------


def test_board_shows_saturation_and_recital(client, run_model):
    for model in ("oss-20b", "luna"):
        for suite in ("classic", "twist"):
            run_model(model, suite)
    board = client.get("/v1/twist/board").json()
    assert board["todo"] == [], f"доска всё ещё ждёт функции: {board['todo']}"
    assert board["classic_saturated"] is False and board["twist_saturated"] is False
    rows = {row["model"]: row for row in board["rows"]}
    assert all(row["recital_rate"] is not None for row in rows.values())
    assert len(rows["oss-20b"]["caught"]) == round(rows["oss-20b"]["recital_rate"] * rows["oss-20b"]["n"])
