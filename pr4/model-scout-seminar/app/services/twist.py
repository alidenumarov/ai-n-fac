"""Задача 2 · Подвох. Проверяем насыщение и совпадения с ответом исходной версии.

Написать нужно две функции: is_saturated и recital_rate.
Проверка: uv run pytest tests/test_task2_twist.py
"""

from app.schemas import ItemResult
from app.services.suites import normalize  # noqa: F401 — понадобится в recital_rate


def is_saturated(accuracies: list[float], threshold: float = 0.9) -> bool:
    """Насыщен ли бенчмарк: все модели набрали не меньше threshold.

    Учебный критерий насыщения; не статистический тест равенства моделей.
    Пустой список (никто не прогонялся) → False: судить не по чему.

    >>> is_saturated([1.0, 0.94, 0.97])
    True
    >>> is_saturated([1.0, 0.94, 0.62])
    False
    """
    # TODO: одна строка. Отдельно подумайте про пустой список.
    raise NotImplementedError("is_saturated")


def recital_rate(results: list[ItemResult], traps: dict[str, str]) -> float:
    """Доля результатов с ловушкой, где ответ совпал с ответом исходной версии.

    results — ответы модели на набор twist. У каждого есть id и choice (может быть None,
    если вызов упал). traps: id задания → ответ, который был бы верным для известной версии.
    Сравнивайте через normalize(): «Перейти к двери №2.» и «перейти к двери №2» — один ответ.
    Заданий без ловушки в traps не считаем. Пусто → 0.0.
    None входит в знаменатель, но не в числитель. Совпадение не доказывает утечку.

    Это не то же самое, что доля ошибок: модель может ошибиться и по-своему.
    """
    # TODO: 1) оставьте только результаты, id которых есть в traps;
    # TODO: 2) посчитайте, у скольких из них normalize(choice) == normalize(ловушка);
    # TODO: 3) верните долю. Не споткнитесь о choice = None и о пустой список.
    raise NotImplementedError("recital_rate")
