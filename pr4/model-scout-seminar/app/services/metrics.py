"""Задача 1 · Замер. Метрики лидерборда: чистые функции без сети и файлов.

Написать нужно две функции: cost_usd и pareto_front. Остальные готовы.
Проверка: uv run pytest tests/test_task1_metrics.py
"""

import math


def cost_usd(input_tokens: int, output_tokens: int, price_in: float, price_out: float) -> float:
    """Цена одного вызова модели в долларах.

    Прайс в models.toml указан за 1 000 000 токенов, входные и выходные токены стоят по-разному.
    output_tokens уже включает токены рассуждения: провайдер берёт за них как за выходные.

    >>> cost_usd(2000, 500, price_in=0.10, price_out=0.50)   # 0.0002 + 0.00025
    0.00045
    """
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000


def pareto_front(points: dict[str, tuple[float, float]]) -> set[str]:
    """Модели из «зелёной зоны»: те, которых не доминирует ни одна другая.

    points: имя модели → (accuracy, цена задачи). Точность — чем выше, тем лучше,
    цена — чем ниже, тем лучше.

    Модель B доминирует модель A, если B не хуже по обоим показателям
    и строго лучше хотя бы по одному. Двойники (точность и цена равны) друг друга
    не доминируют: в зелёную зону попадают оба.

    >>> sorted(pareto_front({"a": (0.9, 5.0), "b": (0.7, 1.0), "c": (0.6, 2.0)}))
    ['a', 'b']
    """
    def dominates(b: tuple[float, float], a: tuple[float, float]) -> bool:
        (acc_b, cost_b), (acc_a, cost_a) = b, a
        not_worse = acc_b >= acc_a and cost_b <= cost_a
        strictly_better = acc_b > acc_a or cost_b < cost_a
        return not_worse and strictly_better

    return {
        name
        for name, point in points.items()
        if not any(dominates(other, point) for other_name, other in points.items() if other_name != name)
    }


# ---- готовое: переписывать не нужно ---------------------------------------------


def accuracy(correct: list[bool]) -> float:
    """Доля верных ответов. Пустой список → 0.0."""
    if not correct:
        return 0.0
    return sum(correct) / len(correct)


def percentile(values: list[float], p: float) -> float:
    """Перцентиль p (0–100) с линейной интерполяцией, как numpy.percentile. Пусто → 0.0.

    >>> percentile([1, 2, 3, 4], 50)
    2.5
    """
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * p / 100
    lo = math.floor(k)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)


def wilson(correct: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% доверительный интервал Уилсона для доли. На малых n он честнее, чем ±2σ."""
    if n == 0:
        return 0.0, 0.0
    p = correct / n
    center = (p + z * z / (2 * n)) / (1 + z * z / n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, center - margin), min(1.0, center + margin)


def tokens_per_second(tokens: int, seconds: float) -> float:
    """Скорость генерации. Ноль секунд → 0.0, чтобы не делить на ноль."""
    return tokens / seconds if seconds > 0 else 0.0
