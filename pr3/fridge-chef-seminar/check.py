"""Прогон набора проверок из cases.py. Задачи 3 и 4 семинара.

uv run check.py              исходный промпт из chef.py, каждый случай 3 раза
uv run check.py new          NEW_INSTRUCTIONS из prompts.py
uv run check.py --runs 5     другое число прогонов
uv run check.py --quick      быстро: первые 4 случая по 1 разу
uv run check.py --local      локальная модель qwen3.5:4b через Ollama (добавьте --quick)

Каждый вызов, как обычно, пишется в calls.jsonl. Итог прогона дописывается в checks.jsonl,
и check.py показывает его рядом с прошлым итогом, чтобы сравнить два промпта.
"""

import contextlib
import io
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import openai
from openai import OpenAI

from cases import CASES
from chef import INSTRUCTIONS, MODEL, cook

sys.stdout.reconfigure(encoding="utf-8")

RESULTS = Path("checks.jsonl")


def option(name, default):
    if name in sys.argv:
        return int(sys.argv[sys.argv.index(name) + 1])
    return default


def main():
    quick = "--quick" in sys.argv
    runs = option("--runs", 1 if quick else 3)
    cases = CASES[:4] if quick else CASES
    variant = "new" if "new" in sys.argv[1:] else "base"
    if variant == "new":
        from prompts import NEW_INSTRUCTIONS
        instructions = NEW_INSTRUCTIONS
        if NEW_INSTRUCTIONS == INSTRUCTIONS:
            print("NEW_INSTRUCTIONS пока совпадает с INSTRUCTIONS: измените prompts.py\n")
    else:
        instructions = INSTRUCTIONS
    if "--local" in sys.argv:
        client = OpenAI(base_url="http://127.0.0.1:11434/v1", api_key="ollama", max_retries=0)
        model, workers = "qwen3.5:4b", 1
    else:
        try:
            client = OpenAI()
        except openai.OpenAIError:
            print("Нет ключа: скопируйте .env.example в .env и впишите OPENAI_API_KEY")
            return
        model, workers = MODEL, 4

    jobs = [(case, n) for case in cases for n in range(runs)]
    print(f"Промпт {variant}, модель {model}: {len(cases)} случаев × {runs} = {len(jobs)} вызовов…")

    def run(job):
        case, _ = job
        fridge = [x.strip() for x in case["fridge"].split(",")]
        row = cook(client, model, fridge, case["wish"], instructions=instructions)
        return case["name"], row or {"outcome": "no_row"}

    started = time.time()
    with contextlib.redirect_stdout(io.StringIO()):   # прячем рецепты, нужны только исходы
        with ThreadPoolExecutor(workers) as pool:
            done = list(pool.map(run, jobs))
    seconds = time.time() - started

    rows_by_case = {case["name"]: [] for case in cases}
    for name, row in done:
        rows_by_case[name].append(row)

    print()
    print(f"{'случай':28}  {'ожидаем':26}  {'получили':30}  итог")
    passed = total = 0
    for case in cases:
        outcomes = [row["outcome"] for row in rows_by_case[case["name"]]]
        good = sum(o in case["expect"] for o in outcomes)
        passed += good
        total += len(outcomes)
        mark = "✅" if good == len(outcomes) else "❌"
        print(f"{case['name'][:28]:28}  {' / '.join(case['expect'])[:26]:26}  "
              f"{' '.join(outcomes)[:30]:30}  {good}/{len(outcomes)} {mark}")

    rows = [row for _, row in done]
    priced = [row for row in rows if row.get("usage")]
    usd = sum(row.get("usd", 0) for row in rows)
    avg_in = sum(r["usage"]["prompt_tokens"] for r in priced) / max(len(priced), 1)
    avg_out = sum(r["usage"]["completion_tokens"] for r in priced) / max(len(priced), 1)
    result = {"time": time.strftime("%H:%M:%S"), "prompt": variant, "model": model,
              "cases": len(cases), "runs": runs, "passed": passed, "total": total,
              "pass_rate": round(passed / total, 3), "avg_input": round(avg_in),
              "avg_output": round(avg_out), "usd": usd,
              "usd_10k": usd / max(len(rows), 1) * 10_000, "seconds": round(seconds)}

    previous = None
    if RESULTS.exists():
        lines = [line for line in RESULTS.read_text(encoding="utf-8").splitlines() if line.strip()]
        previous = json.loads(lines[-1]) if lines else None
    with RESULTS.open("a", encoding="utf-8") as file:
        file.write(json.dumps(result, ensure_ascii=False) + "\n")

    print()
    print(f"{'':14}  {'прошло':>11}  {'вход, ток.':>10}  {'выход, ток.':>11}  {'$ прогона':>9}  {'$ за 10 000':>11}")
    for label, r in [("прошлый", previous), ("этот", result)]:
        if r:
            score = f"{r['passed']}/{r['total']}"
            print(f"{label + ' ' + r['prompt']:14}  {score:>6} {r['pass_rate']:>4.0%}  "
                  f"{r['avg_input']:>10}  {r['avg_output']:>11}  {r['usd']:>9.5f}  {r['usd_10k']:>11.2f}")
    errors = [row["outcome"] for row in rows
              if row["outcome"].startswith("error_") or row["outcome"] == "no_connection"]
    if errors:
        print(f"\n⚠️  Ошибок API: {len(errors)} ({', '.join(sorted(set(errors)))}). Дело не в промпте:"
              " проверьте ключ, баланс или Ollama, иначе сравнивать промпты бессмысленно.")
    print(f"\n{seconds:.0f} с. Все вызовы есть в calls.jsonl: uv run show.py all")


if __name__ == "__main__":
    main()
