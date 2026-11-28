"""Опыт с памятью модели: год и длительность 10 фильмов без каталога.

    uv run memory.py               локальная qwen3.5:4b
    uv run memory.py --cloud       облачная модель

Модель отвечает по памяти (каталог ей не показывается), код сравнивает ответ
с films.json. Расхождение: год не совпал или длительность отличается больше
чем на 5 минут (у фильмов бывают версии разной длины). Итог пишется в
memory.json, каждый вызов в calls.jsonl со "step": "memory".
"""

import argparse
import json
import time
from pathlib import Path

import openai
import pydantic
from pydantic import BaseModel

import kino

HERE = Path(__file__).resolve().parent
IDS = ["f-001", "f-010", "f-020", "f-024", "f-027",
       "kz-01", "kz-02", "kz-04", "kz-07", "kz-09"]
TOLERANCE = 5
INSTRUCTIONS = ("Ответь по памяти: год выхода фильма и его длительность в "
                "минутах. Только числа в JSON.")


class Facts(BaseModel):
    year: int
    minutes: int


def ask(client, model, film):
    started = time.time()
    question = f"Фильм «{film['title']}» ({', '.join(film['countries'])})."
    row = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "step": "memory",
           "model": model, "request": {"film_id": film["id"],
                                       "question": question}}
    completion, facts = None, None
    try:
        completion = client.chat.completions.parse(
            model=model, response_format=Facts, reasoning_effort="none",
            max_completion_tokens=200,
            messages=[{"role": "system", "content": INSTRUCTIONS},
                      {"role": "user", "content": question}])
        facts = completion.choices[0].message.parsed
        outcome = "ok" if facts else "invalid"
    except openai.APIConnectionError:
        outcome = "no_connection"
    except openai.APIStatusError as error:
        outcome = f"error_{error.status_code}"
    except (openai.LengthFinishReasonError, pydantic.ValidationError):
        outcome = "invalid"
    if facts:
        row["answer"] = facts.model_dump()
    kino.log(row, outcome, started, completion)
    return facts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cloud", action="store_true")
    parser.add_argument("--model")
    args = parser.parse_args()
    client, model = kino.make_client(args.cloud, args.model)
    by_id = {f["id"]: f for f in kino.load_films()}
    results = []
    print(f"Модель: {model}, без каталога\n")
    print(f"{'фильм':32} {'год кат.':>8} {'модель':>7} {'мин кат.':>9} "
          f"{'модель':>7}")
    for fid in IDS:
        film = by_id[fid]
        facts = ask(client, model, film)
        year = facts.year if facts else None
        minutes = facts.minutes if facts else None
        year_bad = year != film["year"]
        minutes_bad = minutes is None or abs(minutes - film["minutes"]) > TOLERANCE
        results.append({"id": fid, "title": film["title"],
                        "catalog": {"year": film["year"],
                                    "minutes": film["minutes"]},
                        "model": {"year": year, "minutes": minutes},
                        "year_wrong": year_bad, "minutes_wrong": minutes_bad})
        print(f"{film['title'][:32]:32} {film['year']:>8} "
              f"{str(year) + (' ✗' if year_bad else ''):>7} "
              f"{film['minutes']:>9} "
              f"{str(minutes) + (' ✗' if minutes_bad else ''):>7}")
    wrong = sum(r["year_wrong"] or r["minutes_wrong"] for r in results)
    years = sum(r["year_wrong"] for r in results)
    mins = sum(r["minutes_wrong"] for r in results)
    print(f"\nФильмов с расхождением: {wrong} из {len(results)} "
          f"(год неверен в {years}, длительность мимо больше чем на "
          f"{TOLERANCE} мин в {mins})")
    (HERE / "memory.json").write_text(json.dumps(
        {"model": model, "tolerance_minutes": TOLERANCE,
         "films_wrong": wrong, "years_wrong": years, "minutes_wrong": mins,
         "results": results}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")


if __name__ == "__main__":
    main()
