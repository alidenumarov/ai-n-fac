"""Структурная согласованность данных. Семантику условий эти проверки не доказывают."""

import pytest

from app.services.leaderboard import latest_runs
from app.services.registry import load_registry
from app.services.suites import load_suite, normalize
from app.storage import RunStore
from tests.conftest import ROOT

SUITES = ROOT / "data" / "suites"


@pytest.mark.parametrize("name", ["detective", "classic", "twist", "my"])
def test_answers_are_among_choices(name):
    suite = load_suite(SUITES, name)
    assert len({item.id for item in suite.items}) == len(suite.items), "id не должны повторяться"
    for item in suite.items:
        choices = [normalize(choice) for choice in item.choices]
        assert len(set(choices)) == len(choices) >= 2, item.id
        assert normalize(item.answer) in choices, item.id


def test_twist_pairs_with_classic():
    classic = {item.id: item for item in load_suite(SUITES, "classic").items}
    twisted = load_suite(SUITES, "twist").items
    assert len(twisted) == len(classic) >= 10
    for item in twisted:
        pair = classic[item.id]
        assert item.trap and normalize(item.trap) == normalize(pair.answer), \
            f"{item.id}: ловушка — это ответ известной версии"
        assert normalize(item.trap) != normalize(item.answer), f"{item.id}: подвох должен менять ответ"
        assert item.question != pair.question and item.choices == pair.choices


def test_recorded_runs_match_current_suites():
    registry = load_registry(ROOT / "models.toml")
    # Студент может выполнить LIVE-бонус: его записи не заменяют проверяемый снимок.
    runs = [run for run in RunStore(ROOT / "runs").all() if run.recorded]
    boards = {name: latest_runs(runs, load_suite(SUITES, name)) for name in ("detective", "classic", "twist")}
    for name, board in boards.items():
        assert len(board) >= 5, f"{name}: нужны записанные полные прогоны хотя бы пяти моделей"
        assert set(board) <= set(registry.models), "у каждой записанной модели есть прайс в models.toml"
        for run in board.values():
            assert run.recorded, f"{run.id}: у записи ментора должна быть пометка recorded"
            assert all(r.outcome in ("ok", "invalid") for r in run.results), f"{run.id}: в записи сбой API"
    assert set(boards["classic"]) == set(boards["twist"]) == set(boards["detective"])
    for run in runs:
        suite = load_suite(SUITES, run.suite)
        assert run.suite_fingerprint == suite.fingerprint(), run.id
        items = {item.id: item for item in suite.items}
        assert {r.id for r in run.results} == set(items), run.id
        assert run.total == run.done == len(run.results) == len(items), run.id
        assert run.correct == sum(r.correct for r in run.results), run.id
        for result in run.results:
            item = items[result.id]
            assert result.answer == item.answer, (run.id, result.id)
            expected = (result.outcome == "ok" and result.choice is not None
                        and normalize(result.choice) == normalize(item.answer))
            assert result.correct == expected, (run.id, result.id)
            assert 0 <= result.reasoning_tokens <= result.output_tokens
            assert result.input_tokens >= 0 and result.seconds >= 0
