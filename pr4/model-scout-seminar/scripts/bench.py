"""Клиент сервиса из терминала: запускает живые прогоны и печатает лидерборд.

Сервер должен быть запущен в другом терминале: uv run fastapi dev

uv run python scripts/bench.py --suite detective                       только таблица по записям
uv run python scripts/bench.py --suite detective --models oss-20b      живой прогон, нужен ключ
uv run python scripts/bench.py --suite musr --models oss-20b --limit 5
"""

import argparse
import sys
import time

import httpx2

sys.stdout.reconfigure(encoding="utf-8")


def start(api, suite, models, limit):
    runs = {}
    for model in models:
        response = api.post("/v1/runs", json={"model": model, "suite": suite, "limit": limit})
        if response.status_code != 202:
            print(f"{model}: {response.json().get('detail', response.text)}")
            continue
        runs[model] = response.json()["id"]
    return runs


def wait(api, runs):
    started = time.time()
    while True:
        states = {model: api.get(f"/v1/runs/{run_id}").json() for model, run_id in runs.items()}
        line = "  ".join(f"{m} {s['done']}/{s['total']}" for m, s in states.items())
        print(f"\r{line}  {time.time() - started:.0f} с ", end="", flush=True)
        if all(s["status"] in ("finished", "failed") for s in states.values()):
            print()
            return states
        time.sleep(2)


def report(api, states):
    for model, run in states.items():
        if run["status"] == "failed":
            print(f"{model}: прогон упал: {run['error']}")
            continue
        results = api.get(f"/v1/runs/{run['id']}/results").json()
        problems = sorted({r["outcome"] for r in results if r["outcome"] != "ok"})
        print(f"{model}: {run['correct']}/{run['total']}. Прогон: {run['id']}")
        if problems:
            print(f"  без ответа остались задания, исходы: {', '.join(problems)}")
        if "error_429" in problems:
            print("  429 — лимит запросов провайдера. Подождите минуту и повторите прогон.")


def leaderboard(api, suite, sort_by):
    response = api.get("/v1/leaderboard", params={"suite": suite, "sort_by": sort_by})
    if response.is_error:
        print(f"Ошибка {response.status_code}: {response.json().get('detail', response.text)}")
        return
    board = response.json()
    print(f"\nЛидерборд {suite}, сортировка {sort_by}. Только полные прогоны по текущей версии набора.")
    print(f"{'модель':26} {'верно':>7} {'точность':>8} {'$ / 1000':>9} {'ток/с':>6} {'p95, с':>7}  зона")
    for r in board["rows"]:
        usd = "🔒" if r["usd_per_1k"] is None else f"{r['usd_per_1k']:.3f}"
        zone = {None: "🔒", True: "да", False: ""}[r["pareto"]]
        print(f"{r['title']:26} {r['correct']:>4}/{r['n']:<2} {r['accuracy']:>8.0%} {usd:>9}"
              f" {r['tokens_per_second']:>6.0f} {r['p95_seconds']:>7.1f}  {zone}")
    if board["todo"]:
        print(f"🔒 ждут вашего кода в app/services/metrics.py: {', '.join(board['todo'])}")


def main():
    parser = argparse.ArgumentParser(description="Прогоны моделей через сервис model-scout")
    parser.add_argument("--suite", required=True)
    parser.add_argument("--models", nargs="*", default=[])
    parser.add_argument("--limit", type=int, default=None, help="только первые N заданий")
    parser.add_argument("--sort", default="accuracy",
                        choices=["accuracy", "usd_per_1k", "p95_seconds", "tokens_per_second"])
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit должен быть положительным")
    with httpx2.Client(base_url=args.url, timeout=30) as api:
        try:
            api.get("/health")
        except httpx2.ConnectError:
            print(f"Сервис не отвечает на {args.url}. Запустите в другом терминале: uv run fastapi dev")
            return
        runs = start(api, args.suite, args.models, args.limit)
        if runs:
            report(api, wait(api, runs))
        leaderboard(api, args.suite, args.sort)


if __name__ == "__main__":
    main()
