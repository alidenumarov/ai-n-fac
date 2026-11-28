"""Скачать 10 настоящих заданий MuSR с Hugging Face Hub в data/suites/musr.jsonl.

uv run python scripts/fetch_musr.py
uv run python scripts/fetch_musr.py --n 20 --seed 7

Датасет TAUR-Lab/MuSR (лицензия CC BY 4.0) публичный, токен не нужен.
Берём поровну из двух сплитов: murder_mysteries (кто виноват) и object_placements (где вещь).
"""

import argparse
import ast
import csv
import json
import random
import sys
from pathlib import Path

from huggingface_hub import hf_hub_download

sys.stdout.reconfigure(encoding="utf-8")
csv.field_size_limit(10_000_000)   # истории длинные, стандартного лимита поля не хватает

REPO = "TAUR-Lab/MuSR"
FILES = {"culprit": "murder_mystery.csv", "object": "object_placements.csv"}
OUT = Path(__file__).resolve().parent.parent / "data" / "suites" / "musr.jsonl"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=10)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.n < 1:
        parser.error("--n должен быть положительным")
    rng = random.Random(args.seed)   # одинаковая выборка у всех, у кого одинаковый seed
    items = []
    for part, (tag, filename) in enumerate(FILES.items()):
        path = hf_hub_download(REPO, filename, repo_type="dataset", token=False)
        with open(path, encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        count = args.n // 2 + (args.n % 2 if part == 0 else 0)
        if count > len(rows):
            parser.error(f"в {filename} только {len(rows)} заданий")
        for index in sorted(rng.sample(range(len(rows)), count)):
            row = rows[index]
            items.append({
                "id": f"musr-{tag}-{index}",
                "tags": [tag, "public"],
                "question": f"{row['narrative'].strip()}\n\n{row['question'].strip()}",
                "choices": ast.literal_eval(row["choices"]),   # в CSV список записан строкой
                "answer": row["answer_choice"],
            })
    with OUT.open("w", encoding="utf-8", newline="\n") as file:
        for item in items:
            file.write(json.dumps(item, ensure_ascii=False) + "\n")
    print(f"{len(items)} заданий из {REPO} → {OUT}")
    print("Дальше: uv run python scripts/bench.py --suite musr --models <модели>")


if __name__ == "__main__":
    main()
