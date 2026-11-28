"""Готовое. Арена: слепые баттлы на записанных ответах, голоса и два рейтинга Эло.

Рейтинг считает elo.rate с вашей функцией update: один раз по вашим голосам,
второй — по правильному ответу, где судья не человек, а проверка «верно/неверно».
"""

import json
import random
import uuid
from collections import Counter
from itertools import combinations
from pathlib import Path
from threading import RLock

from app.schemas import (
    ArenaBoard,
    Battle,
    BattleAnswer,
    EloRow,
    ItemResult,
    Reveal,
    Revealed,
    Run,
)
from app.services import elo
from app.services.leaderboard import latest_runs
from app.services.registry import Registry
from app.services.suites import Suite, normalize


class Arena:
    """Состояние арены. Голоса лежат в файле, чтобы пережить перезапуск сервера после правки кода."""

    def __init__(self, votes_file: Path):
        self.votes_file = votes_file
        self.lock = RLock()
        self.open: dict[str, dict] = {}   # battle_id → кто слева, кто справа

    # ---- голоса -----------------------------------------------------------------

    def votes(self) -> list[dict]:
        if not self.votes_file.exists():
            return []
        lines = self.votes_file.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]

    def reset(self) -> None:
        with self.lock:
            self.votes_file.unlink(missing_ok=True)
            self.open.clear()

    # ---- баттл ------------------------------------------------------------------

    def new_battle(self, pool: list[tuple[Suite, dict[str, Run]]]) -> Battle | None:
        """Reserve a different pair atomically, including battles awaiting a vote."""
        with self.lock:
            return self._new_battle(pool)

    def _new_battle(self, pool: list[tuple[Suite, dict[str, Run]]]) -> Battle | None:
        seen = {(v["suite"], v["item"], *sorted((v["left"], v["right"]))) for v in self.votes()}
        seen.update((b["suite"], b["item"], *sorted((b["left"], b["right"])))
                    for b in self.open.values())
        pairs = []
        for suite, runs in pool:
            answers = {model: {r.id: r for r in run.results} for model, run in runs.items()}
            for item in suite.items:
                for a, b in combinations(sorted(answers), 2):
                    ra, rb = answers[a][item.id], answers[b][item.id]
                    if (usable(ra) and usable(rb) and normalize(ra.choice) != normalize(rb.choice)
                            and (suite.name, item.id, a, b) not in seen):
                        pairs.append((suite, item, {a: ra, b: rb}))
        if not pairs:
            return None
        suite, item, answers = random.choice(pairs)
        left, right = random.sample(sorted(answers), 2)   # сторона случайна: по ней модель не угадать
        battle_id = uuid.uuid4().hex
        with self.lock:
            if len(self.open) >= 256:
                self.open.pop(next(iter(self.open)))
            self.open[battle_id] = {"suite": suite.name, "item": item.id, "left": left, "right": right,
                                    "answer": item.answer,
                                    "results": {side: answers[m].model_dump()
                                                for side, m in (("left", left), ("right", right))}}
        return Battle(id=battle_id, suite=suite.name, question=item.question, choices=item.choices,
                      left=BattleAnswer(choice=answers[left].choice, reason=answers[left].reason),
                      right=BattleAnswer(choice=answers[right].choice, reason=answers[right].reason),
                      remaining=len(pairs) - 1)

    def vote(self, battle_id: str, winner: str, registry: Registry) -> Reveal | None:
        """Записать голос и раскрыть карты. None — баттл уже сыгран или сервер перезапускался."""
        with self.lock:
            battle = self.open.pop(battle_id, None)
            if battle is None:
                return None
            results = {side: ItemResult(**battle["results"][side]) for side in ("left", "right")}
            other = {"left": "right", "right": "left"}
            fooled = (winner in other and not results[winner].correct and results[other[winner]].correct)
            record = {"suite": battle["suite"], "item": battle["item"], "left": battle["left"],
                      "right": battle["right"], "winner": winner,
                      "left_correct": results["left"].correct, "right_correct": results["right"].correct,
                      "left_words": words(results["left"].reason),
                      "right_words": words(results["right"].reason)}
            self.votes_file.parent.mkdir(parents=True, exist_ok=True)
            with self.votes_file.open("a", encoding="utf-8") as file:
                file.write(json.dumps(record, ensure_ascii=False) + "\n")

        def revealed(side: str) -> Revealed:
            model = battle[side]
            return Revealed(model=model, title=title_of(registry, model),
                            correct=results[side].correct, seconds=results[side].seconds,
                            words=words(results[side].reason))

        return Reveal(answer=battle["answer"], left=revealed("left"), right=revealed("right"),
                      fooled=fooled)

    # ---- рейтинги ---------------------------------------------------------------

    def board(self, pool: list[tuple[Suite, dict[str, Run]]], registry: Registry) -> ArenaBoard:
        votes = self.votes()
        decisive = [v for v in votes if v["left_correct"] != v["right_correct"]]
        fooled = sum(v["winner"] in ("left", "right") and not v[f"{v['winner']}_correct"]
                     for v in decisive)
        board = ArenaBoard(votes=len(votes), fooled=fooled, decisive=len(decisive))
        # Ловушка длины: выбирали ли вы более длинное объяснение? Старые голоса без длин пропускаем.
        other = {"left": "right", "right": "left"}
        sized = [v for v in votes if v["winner"] in other and "left_words" in v
                 and v["left_words"] != v["right_words"]]
        board.length_votes = len(sized)
        board.longer_picked = sum(v[f"{v['winner']}_words"] > v[f"{other[v['winner']]}_words"] for v in sized)
        board.longer_right_share = longer_right_share(pool)
        sides = {"left": "a", "right": "b", "tie": "tie"}
        vote_matches = [elo.Match(v["left"], v["right"], sides[v["winner"]]) for v in votes]
        truth = truth_matches(pool)
        board.truth_games = len(truth)
        board.todo = missing_functions()
        if not board.todo:
            board.by_votes = elo_rows(vote_matches, registry)
            board.by_truth = elo_rows(truth, registry)
        return board


def missing_functions() -> list[str]:
    """Какие функции elo.py ещё не написаны: UI показывает их по отдельности."""
    checks = {"expected_score": lambda: elo.expected_score(1000, 1000),
              "update": lambda: elo.update(1000, 1000, 1)}
    missing = []
    for name, check in checks.items():
        try:
            if check() is None:
                missing.append(name)
        except NotImplementedError:
            missing.append(name)
    return missing


def words(text: str) -> int:
    return len(text.split())


def longer_right_share(pool: list[tuple[Suite, dict[str, Run]]]) -> float | None:
    """Среди возможных баттлов, где прав ровно один и длины разные: доля, где прав более длинный."""
    total = longer_right = 0
    for suite, runs in pool:
        answers = {model: {r.id: r for r in run.results} for model, run in runs.items()}
        for item in suite.items:
            for a, b in combinations(sorted(answers), 2):
                ra, rb = answers[a][item.id], answers[b][item.id]
                if not (usable(ra) and usable(rb)) or ra.correct == rb.correct:
                    continue
                wa, wb = words(ra.reason), words(rb.reason)
                if wa != wb:
                    total += 1
                    longer_right += (ra if wa > wb else rb).correct
    return round(longer_right / total, 2) if total else None


def usable(result: ItemResult) -> bool:
    return result.outcome == "ok" and bool(result.choice) and bool(result.reason.strip())


def title_of(registry: Registry, model: str) -> str:
    entry = registry.models.get(model)
    return entry.title if entry and entry.title else model


def truth_matches(pool: list[tuple[Suite, dict[str, Run]]]) -> list[elo.Match]:
    """Матчи, где судья — эталон: на каждом задании каждая пара моделей играет один раз.

    Верный ответ побеждает неверный, иначе ничья. Порядок перемешан с фиксированным зерном:
    Эло зависит от порядка матчей, а таблица должна быть одинаковой у всех.
    """
    matches = []
    for suite, runs in pool:
        answers = {model: {r.id: r.correct for r in run.results} for model, run in runs.items()}
        for item in suite.items:
            for a, b in combinations(sorted(answers), 2):
                ca, cb = answers[a][item.id], answers[b][item.id]
                matches.append(elo.Match(a, b, "tie" if ca == cb else ("a" if ca else "b")))
    random.Random(4).shuffle(matches)
    return matches


def elo_rows(matches: list[elo.Match], registry: Registry) -> list[EloRow]:
    ratings = elo.rate(matches)
    games = Counter(name for match in matches for name in (match.a, match.b))
    rows = [EloRow(model=model, title=title_of(registry, model), games=games[model], rating=round(rating, 1))
            for model, rating in ratings.items()]
    return sorted(rows, key=lambda row: -row.rating)


def build_pool(runs: list[Run], suites: list[Suite]) -> list[tuple[Suite, dict[str, Run]]]:
    """Наборы арены и записанные полные прогоны по каждому из них."""
    return [(suite, latest_runs(runs, suite)) for suite in suites]
