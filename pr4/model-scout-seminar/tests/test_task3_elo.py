"""Задача 3 · Арена. Запуск: uv run pytest tests/test_task3_elo.py"""

import pytest

from app.services.elo import Match, expected_score, rate, update

# ---- expected_score: прогноз до матча --------------------------------------------


def test_equal_ratings_mean_fifty_fifty():
    assert expected_score(1000, 1000) == pytest.approx(0.5)


def test_stronger_player_is_favourite():
    assert expected_score(1200, 1000) == pytest.approx(0.76, abs=0.01), "200 очков разницы → примерно 0.76"
    assert expected_score(1400, 1000) == pytest.approx(10 / 11), "E = 1 / (1 + 10 ** ((Rb − Ra) / 400))"


def test_both_forecasts_sum_to_one():
    assert expected_score(1234, 987) + expected_score(987, 1234) == pytest.approx(1)


# ---- update: один матч -----------------------------------------------------------


def test_win_between_equals_is_plus_minus_16():
    assert update(1000, 1000, 1) == pytest.approx((1016, 984)), "прогноз 0.5, сюрприз 0.5, 32 × 0.5 = 16"


def test_loss_between_equals_is_minus_plus_16():
    assert update(1000, 1000, 0) == pytest.approx((984, 1016))


def test_tie_between_equals_changes_nothing():
    assert update(1000, 1000, 0.5) == pytest.approx((1000, 1000)), "ничья совпала с прогнозом — сюрприза нет"


def test_what_one_gains_the_other_loses():
    new_a, new_b = update(1100, 950, 0)
    assert new_a + new_b == pytest.approx(1100 + 950), "сколько A получил, столько B потерял"


def test_surprise_is_worth_more():
    favourite_gain = update(1400, 1000, 1)[0] - 1400
    underdog_gain = update(1000, 1400, 1)[0] - 1000
    assert 0 < favourite_gain < 16 < underdog_gain, "ожидаемая победа даёт мало, неожиданная — много"
    assert underdog_gain == pytest.approx(32 * 10 / 11)


def test_k_is_the_step_size():
    assert update(1000, 1000, 1, k=10) == pytest.approx((1005, 995)), "k — максимальный шаг за один матч"


# ---- rate уже готова: эти тесты проходят, когда работает ваша update ---------------------


def test_rate_runs_matches_in_order():
    assert rate([]) == {}
    assert rate([Match("x", "y", "a")]) == pytest.approx({"x": 1016, "y": 984})
    two_wins = rate([Match("x", "y", "a"), Match("x", "y", "a")])
    assert 1016 < two_wins["x"] < 1032, "вторая победа фаворита стоит меньше первой"


# ---- вместе с сервисом ------------------------------------------------------------


def test_arena_board_has_both_ratings(client, run_model):
    for model in ("luna", "oss-20b", "oss-120b"):
        for suite in ("detective", "twist"):
            run_model(model, suite)
    battle = client.post("/v1/arena/battles").json()
    client.post(f"/v1/arena/battles/{battle['id']}/vote", json={"winner": "left"})
    board = client.get("/v1/arena/board").json()
    assert board["todo"] == [], f"арена всё ещё ждёт функции: {board['todo']}"
    assert board["votes"] == 1 and len(board["by_votes"]) == 2
    ratings = {row["model"]: row["rating"] for row in board["by_votes"]}
    assert sorted(ratings.values()) == [984, 1016]
    assert len(board["by_truth"]) == 3 and board["truth_games"] > 0
