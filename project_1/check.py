"""Прогон набора queries.json через pick.

    uv run check.py                локальная qwen3.5:4b через Ollama
    uv run check.py --cloud        облачная модель, ключ в .env
    uv run check.py --only 3       только первые три запроса

Печатает исходы ok / no_match / invalid, сколько чужих id поймала проверка
кода и сколько запросов с ожиданием пройдено. Запрос пройден, если исход
совпал с ожиданием, в выдаче есть хотя бы один id из must и нет ни одного
из forbid.
"""

import argparse
import contextlib
import io
import json
import time
from collections import Counter
from pathlib import Path

import kino

HERE = Path(__file__).resolve().parent


def journal_size():
    if not kino.LOG.exists():
        return 0
    return len(kino.LOG.read_text(encoding="utf-8").splitlines())


def new_rows(before):
    lines = kino.LOG.read_text(encoding="utf-8").splitlines()[before:]
    return [json.loads(x) for x in lines if x.strip()]


def verdict(expect, outcome, ids):
    """None, если ожидания нет; иначе (пройден, почему нет)."""
    if not expect:
        return None
    shown = {str(i) for i in ids}
    if expect.get("no_match"):
        return outcome == "no_match", f"исход {outcome}, ожидался no_match"
    if outcome != "ok":
        return False, f"исход {outcome}, ожидался ok"
    must = {str(i) for i in expect.get("must", [])}
    if must and not shown & must:
        return False, "нет ни одного фильма из must"
    bad = shown & {str(i) for i in expect.get("forbid", [])}
    if bad:
        return False, f"показан фильм из forbid: {sorted(bad)}"
    return True, ""


def main():
    parser = argparse.ArgumentParser(description="Прогон queries.json")
    parser.add_argument("--cloud", action="store_true")
    parser.add_argument("--model")
    parser.add_argument("--only", type=int, help="первые N запросов")
    args = parser.parse_args()
    client, model = kino.make_client(args.cloud, args.model)
    films = kino.load_films()
    titles = {str(f["id"]): f["title"] for f in films}
    items = json.loads((HERE / "queries.json").read_text(encoding="utf-8"))
    items = items[:args.only] if args.only else items
    run = time.strftime("%Y%m%d-%H%M%S")
    print(f"Модель: {model}, запросов: {len(items)}, прогон {run}\n")

    outcomes, caught, failures = Counter(), 0, []
    expected = passed = 0
    started = time.time()
    for n, item in enumerate(items, 1):
        before = journal_size()
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            outcome, ids = kino.pick(client, model, item["query"], films,
                                     run=run)
        rows = new_rows(before)
        rejected = [i for r in rows for i in r.get("rejected", [])]
        caught += len(rejected)
        outcomes[outcome] += 1
        result = verdict(item.get("expect"), outcome, ids)
        mark = "      " if result is None else (
            "ПРОЙДЕН" if result[0] else "МИМО   ")
        if result is not None:
            expected += 1
            passed += result[0]
            if not result[0]:
                failures.append((item["query"], result[1]))
        shown = ", ".join(f"{i} {titles[str(i)]}" for i in ids) or "-"
        seconds = rows[-1].get("seconds") if rows else "?"
        print(f"{n:2}. {mark} [{outcome}] {item['query']}")
        print(f"            → {shown}  ({seconds} с)")
        if rejected:
            print(f"            чужие id отклонены: {rejected}")
        if outcome not in ("ok", "no_match"):
            print("            " + printed.getvalue().strip())

    print(f"\nМодель: {model}")
    print(f"Исходы: {dict(outcomes)}")
    print(f"Чужих id поймано: {caught}")
    print(f"Пройдено: {passed} из {expected} запросов с ожиданием")
    for query, why in failures:
        print(f"  мимо: {query!r}: {why}")
    print(f"Время прогона: {time.time() - started:.0f} с")


if __name__ == "__main__":
    main()
