"""Задача 3 · Арена. Рейтинг Эло: как arena.ai и шахматы превращают «A лучше B» в таблицу.

Идея в одной фразе: перед матчем предсказываем результат, после матча поправляем рейтинг
на величину сюрприза. Ожидаемая победа почти ничего не даёт, неожиданная даёт много.

Написать нужно две маленькие функции: expected_score и update.
rate внизу уже готова — прочитайте её, она просто вызывает update для каждого матча.
Проверка: uv run pytest tests/test_task3_elo.py
"""

from typing import Literal, NamedTuple


class Match(NamedTuple):
    a: str                              # имя первой модели
    b: str                              # имя второй модели
    winner: Literal["a", "b", "tie"]    # кто победил: ваш голос или правильный ответ


def expected_score(rating_a: float, rating_b: float) -> float:
    """Шанс A победить B, число от 0 до 1. Это прогноз ДО матча.

    E_A = 1 / (1 + 10 ** ((R_B − R_A) / 400))

    Разница рейтингов → прогноз для A:   0 → 0.50,   100 → 0.64,   200 → 0.76,   400 → 0.91.

    >>> expected_score(1000, 1000)
    0.5
    """
    # TODO: одна строка по формуле из докстринга.
    raise NotImplementedError("expected_score")


def update(rating_a: float, rating_b: float, score_a: float, k: float = 32) -> tuple[float, float]:
    """Новые рейтинги A и B после ОДНОГО матча.

    score_a — что случилось на самом деле: 1 (A победил), 0.5 (ничья), 0 (A проиграл).

        сюрприз = score_a − expected_score(rating_a, rating_b)
        A получает k × сюрприз, B теряет ровно столько же.

    >>> update(1000, 1000, 1)     # равные, A победил: прогноз 0.5, сюрприз 0.5, ±16
    (1016.0, 984.0)
    """
    # TODO: посчитайте изменение = k × сюрприз и верните пару (новый рейтинг A, новый рейтинг B).
    raise NotImplementedError("update")


# ---- готово: прочитайте, писать не нужно ---------------------------------------------

SCORE = {"a": 1.0, "tie": 0.5, "b": 0.0}   # результат матча глазами модели A


def rate(matches: list[Match], k: float = 32, start: float = 1000) -> dict[str, float]:
    """Рейтинги всех моделей после серии матчей. Новичок начинает со start."""
    ratings: dict[str, float] = {}
    for match in matches:
        rating_a = ratings.get(match.a, start)
        rating_b = ratings.get(match.b, start)
        ratings[match.a], ratings[match.b] = update(rating_a, rating_b, SCORE[match.winner], k)
    return ratings
