"""Задача 1 · Замер. Запуск: uv run pytest tests/test_task1_metrics.py"""

import pytest

from app.services.metrics import cost_usd, pareto_front

# ---- cost_usd -------------------------------------------------------------------


def test_cost_from_docstring():
    assert cost_usd(2000, 500, price_in=0.10, price_out=0.50) == pytest.approx(0.00045), \
        "прайс указан за 1 000 000 токенов: (2000 × 0.10 + 500 × 0.50) / 1 000 000"


def test_input_and_output_are_priced_separately():
    assert cost_usd(1_000_000, 0, price_in=0.8, price_out=4.0) == pytest.approx(0.8)
    assert cost_usd(0, 1_000_000, price_in=0.8, price_out=4.0) == pytest.approx(4.0), \
        "выходные токены стоят по price_out, а не по price_in"


def test_zero_tokens_cost_nothing():
    assert cost_usd(0, 0, price_in=10, price_out=50) == 0


def test_cheap_token_can_mean_expensive_task():
    """Главная мысль задачи: цена задачи = цена токена × число токенов."""
    chatty = cost_usd(300, 4000, price_in=0.075, price_out=0.30)   # дешёвый токен, длинное рассуждение
    brief = cost_usd(300, 100, price_in=0.80, price_out=4.00)      # дорогой токен, короткий ответ
    assert chatty > brief


# ---- pareto_front ---------------------------------------------------------------


def test_front_from_docstring():
    points = {"a": (0.9, 5.0), "b": (0.7, 1.0), "c": (0.6, 2.0)}
    assert pareto_front(points) == {"a", "b"}, "c хуже b и по точности, и по цене"


def test_single_model_is_on_the_front():
    assert pareto_front({"only": (0.5, 1.0)}) == {"only"}


def test_empty():
    assert pareto_front({}) == set()


def test_one_model_dominates_everyone():
    points = {"best": (0.95, 0.1), "slow": (0.9, 0.2), "weak": (0.5, 0.1)}
    assert pareto_front(points) == {"best"}, \
        "weak стоит столько же, но менее точна: равенство по цене не спасает"


def test_twins_do_not_dominate_each_other():
    points = {"a": (0.8, 1.0), "b": (0.8, 1.0), "c": (0.7, 2.0)}
    assert pareto_front(points) == {"a", "b"}, \
        "для доминирования нужно быть строго лучше хотя бы по одному показателю"


def test_same_accuracy_cheaper_wins():
    assert pareto_front({"cheap": (0.8, 1.0), "pricey": (0.8, 3.0)}) == {"cheap"}


def test_front_returns_a_set_of_names():
    front = pareto_front({"a": (1.0, 1.0)})
    assert isinstance(front, set) and all(isinstance(name, str) for name in front)


# ---- вместе с сервисом ------------------------------------------------------------


def test_leaderboard_shows_price_and_green_zone(client, run_model):
    for model in ("luna", "oss-120b", "oss-20b"):
        run_model(model)
    board = client.get("/v1/leaderboard", params={"suite": "toy"}).json()
    assert board["todo"] == [], f"лидерборд всё ещё ждёт функции: {board['todo']}"
    rows = {row["model"]: row for row in board["rows"]}
    # luna: 4 задания × (100 входных × $0.10 + 10 выходных × $0.50) / 1M, в пересчёте на 1000 задач
    assert rows["luna"]["usd_per_1k"] == pytest.approx(0.015)
    assert {m for m, row in rows.items() if row["pareto"]} == {"luna", "oss-120b"}, \
        "oss-20b дороже luna и менее точна: в зелёную зону не попадает"
