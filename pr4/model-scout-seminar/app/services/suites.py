"""Наборы заданий: описание в suites.toml, задания в <имя>.jsonl."""

import hashlib
import json
import tomllib
from collections import Counter
from pathlib import Path

from pydantic import BaseModel


class Item(BaseModel):
    id: str
    tags: list[str]
    question: str
    choices: list[str]
    answer: str
    trap: str | None = None   # «заученный» ответ: верен для известной версии задачи, но не для этой


class Suite(BaseModel):
    name: str
    title: str
    description: str
    source: str
    instruction: str      # что делать модели
    rules: str = ""       # правила разметки: их видят и модель, и тот, кто пишет эталоны
    items: list[Item]

    def fingerprint(self) -> str:
        """Версия заданий и инструкции; название и описание не влияют на запросы."""
        payload = {"system": self.system_prompt(), "items": [i.model_dump() for i in self.items]}
        return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()

    def system_prompt(self) -> str:
        return f"{self.instruction}\n\nПравила:\n{self.rules}" if self.rules else self.instruction

    def tag_counts(self) -> dict[str, int]:
        return dict(Counter(tag for item in self.items for tag in item.tags))


def read_config(folder: Path) -> dict:
    with (folder / "suites.toml").open("rb") as file:
        return tomllib.load(file)["suites"]


def list_suites(folder: Path) -> list[Suite]:
    """Наборы, у которых есть файл с заданиями. musr появится после scripts/fetch_musr.py."""
    names = [name for name in read_config(folder) if (folder / f"{name}.jsonl").exists()]
    return [load_suite(folder, name) for name in names]


def load_suite(folder: Path, name: str) -> Suite | None:
    config = read_config(folder).get(name)
    path = folder / f"{name}.jsonl"
    if config is None or not path.exists():
        return None
    lines = path.read_text(encoding="utf-8").splitlines()
    items = [Item(**json.loads(line)) for line in lines if line.strip()]
    return Suite(name=name, items=items, **config)


def render(item: Item) -> str:
    """Текст задания для модели. Ответ сюда, конечно, не попадает."""
    options = "\n".join(f"- {choice}" for choice in item.choices)
    return f"{item.question}\n\nВарианты ответа (choice — ровно один из них):\n{options}"


def normalize(text: str) -> str:
    """Для точного совпадения: регистр, пробелы, кавычки, точка и маркер списка по краям не важны.

    Маркер «- » модели копируют из списка вариантов в render(): это обвязка, а не ошибка ответа.
    """
    return " ".join(text.strip().lstrip("-•* ").strip(".\"'«»").lower().replace("ё", "е").split())
