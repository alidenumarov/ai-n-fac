"""Журнал вызовов из calls.jsonl: исход, токены, секунды и цена каждого вызова.

uv run show.py        последние 10 вызовов и итог по всему журналу
uv run show.py all    все вызовы
"""

import json
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

JOURNAL = Path("calls.jsonl")
LAST = 10


def reasoning(usage):
    details = usage.get("completion_tokens_details") or {}
    return details.get("reasoning_tokens") or 0


def table(rows):
    print(f"{'время':8}  {'модель':11}  {'исход':13}  {'вход':>5}  {'выход':>5}  "
          f"{'рассуждения':>11}  {'сек':>5}  {'$':>8}")
    for row in rows:
        usage = row.get("usage") or {}
        print(f"{row['time']:8}  {row['model']:11}  {row['outcome']:13}  "
              f"{usage.get('prompt_tokens', 0):>5}  {usage.get('completion_tokens', 0):>5}  "
              f"{reasoning(usage):>11}  {row['seconds']:>5}  {row.get('usd', 0):>8.5f}")


def summary(rows):
    outcomes = Counter(row["outcome"] for row in rows)
    usages = [row.get("usage") or {} for row in rows]
    total_in = sum(u.get("prompt_tokens", 0) for u in usages)
    total_out = sum(u.get("completion_tokens", 0) for u in usages)
    total_reasoning = sum(reasoning(u) for u in usages)
    usd = sum(row.get("usd", 0) for row in rows)
    print()
    print(f"Вызовов: {len(rows)} ("
          + ", ".join(f"{name} {count}" for name, count in outcomes.most_common()) + ")")
    print(f"Токенов: вход {total_in}, выход {total_out}, из них рассуждения {total_reasoning}")
    print(f"Стоимость всего журнала: ${usd:.4f}")
    last = {row["model"]: row["usd"] for row in rows
            if row["outcome"] == "ok" and row.get("usd")}
    for model, usd in last.items():
        print(f"10 000 рецептов по цене последнего на {model}: ${usd * 10_000:.2f}")


def main():
    if not JOURNAL.exists():
        print("Журнал пуст: файла calls.jsonl ещё нет")
        return
    lines = JOURNAL.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines if line.strip()]
    table(rows if "all" in sys.argv[1:] else rows[-LAST:])
    summary(rows)


main()
