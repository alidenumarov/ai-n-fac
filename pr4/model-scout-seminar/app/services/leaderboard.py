"""Готовое. Лидерборд замеров по набору: точность, цена задачи, скорость, зелёная зона.

Цена считается из токенов по текущему прайсу models.toml вашей функцией metrics.cost_usd,
зелёная зона — вашей pareto_front. Пока функция не написана, её колонка остаётся пустой.
"""

from app.schemas import LeaderboardRow, Recommendation, RecommendationRequest, Rejected, Run
from app.services import metrics
from app.services.registry import Registry
from app.services.suites import Suite

SORT_KEYS = {
    "accuracy": lambda row: (-row.accuracy, row.usd_per_1k or 0),
    "usd_per_1k": lambda row: (row.usd_per_1k or 0, -row.accuracy),
    "p95_seconds": lambda row: (row.p95_seconds, -row.accuracy),
    "tokens_per_second": lambda row: (-row.tokens_per_second, -row.accuracy),
}


def comparable(run: Run, definition: Suite) -> bool:
    """Не смешиваем поднаборы и версии: прогон должен быть полным и по текущим заданиям."""
    if run.suite_fingerprint != definition.fingerprint():
        return False
    expected = {item.id for item in definition.items}
    actual = {result.id for result in run.results}
    return (run.total == run.done == len(run.results) == len(definition.items)
            and actual == expected and len(actual) == len(run.results))


def latest_runs(runs: list[Run], definition: Suite) -> dict[str, Run]:
    """Последний завершённый полный прогон каждой модели на текущей версии набора."""
    latest: dict[str, Run] = {}
    for run in runs:
        if run.suite == definition.name and run.status == "finished" and comparable(run, definition):
            if run.model not in latest or run.created_at > latest[run.model].created_at:
                latest[run.model] = run
    return latest


def build_row(run: Run, registry: Registry, todo: set[str]) -> LeaderboardRow | None:
    entry = registry.models.get(run.model)
    if entry is None:   # модель убрали из models.toml: прайса нет, строку не показываем
        return None
    results, n = run.results, len(run.results)
    correct = sum(r.correct for r in results)
    low, high = metrics.wilson(correct, n)
    output = sum(r.output_tokens for r in results)
    answered = [r for r in results if r.output_tokens > 0]   # время и скорость — где был ответ
    seconds = [r.seconds for r in answered]
    try:
        usd = sum(metrics.cost_usd(r.input_tokens, r.output_tokens, entry.price_in, entry.price_out)
                  for r in results)
        usd_per_1k = usd / n * 1000 if n else 0.0
    except NotImplementedError:
        usd_per_1k = None
        todo.add("cost_usd")
    return LeaderboardRow(
        model=run.model, title=entry.title or run.model, provider=entry.provider,
        license=entry.license, run_id=run.id, recorded=run.recorded, n=n, correct=correct,
        accuracy=metrics.accuracy([r.correct for r in results]), ci_low=low, ci_high=high,
        not_ok=sum(r.outcome not in ("ok", "invalid") for r in results),   # сбои API, не ошибки модели
        price_in=entry.price_in, price_out=entry.price_out,
        tokens_per_task=output / n if n else 0.0,
        reasoning_share=sum(r.reasoning_tokens for r in results) / output if output else 0.0,
        p50_seconds=metrics.percentile(seconds, 50), p95_seconds=metrics.percentile(seconds, 95),
        tokens_per_second=metrics.tokens_per_second(sum(r.output_tokens for r in answered), sum(seconds)),
        usd_per_1k=usd_per_1k)


def build_leaderboard(runs: list[Run], definition: Suite, registry: Registry,
                      sort_by: str = "accuracy") -> tuple[list[LeaderboardRow], list[str]]:
    """Строки лидерборда и список функций задачи 1, которые ещё не написаны."""
    todo: set[str] = set()
    rows = [row for run in latest_runs(runs, definition).values()
            if (row := build_row(run, registry, todo)) is not None]
    if rows and "cost_usd" not in todo:
        try:
            front = metrics.pareto_front({row.model: (row.accuracy, row.usd_per_1k) for row in rows})
            for row in rows:
                row.pareto = row.model in front
        except NotImplementedError:
            todo.add("pareto_front")
    elif rows:
        todo.add("pareto_front")   # без цены зелёную зону не построить
    return sorted(rows, key=SORT_KEYS[sort_by]), sorted(todo)


def recommend(rows: list[LeaderboardRow], request: RecommendationRequest) -> Recommendation:
    """Самая дешёвая модель, прошедшая все ограничения. Остальным — причины отказа."""
    passed, rejected = [], []
    for row in sorted(rows, key=SORT_KEYS["usd_per_1k"]):
        reasons = []
        if row.not_ok:
            reasons.append(f"сбой API на {row.not_ok} заданиях: повторите прогон")
        if row.accuracy < request.min_accuracy:
            reasons.append(f"точность {row.accuracy:.0%} < {request.min_accuracy:.0%}")
        if request.max_p95_seconds is not None and row.p95_seconds > request.max_p95_seconds:
            reasons.append(f"p95 {row.p95_seconds:.1f} с > {request.max_p95_seconds:g} с")
        if request.max_usd_per_1k is not None and row.usd_per_1k > request.max_usd_per_1k:
            reasons.append(f"${row.usd_per_1k:.2f} за 1000 задач > ${request.max_usd_per_1k:g}")
        if reasons:
            rejected.append(Rejected(model=row.model, reasons=reasons))
        else:
            passed.append(row)
    best = passed[0] if passed else None   # строки уже отсортированы по цене задачи
    return Recommendation(suite=request.suite, model=best.model if best else None, row=best,
                          rejected=rejected)
