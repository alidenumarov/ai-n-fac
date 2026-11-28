"""Регрессии готового кода: офлайн-задание, целостность записей, сохранение без потерь."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.schemas import CaseDefinition, Run
from app.services.leaderboard import comparable
from app.services.suites import load_suite
from app.services.twist_board import save_case
from tests.test_ready_api import CASE


def test_save_case_offline_with_live_disabled(client, settings, fake_llm):
    settings.live_calls = False
    body = {key: value for key, value in CASE.items() if key != "models"}
    body["explanation"] = "1000 г > 900 г; равенство масс больше не выполняется."
    response = client.post("/v1/twist/cases", json=body)
    assert response.status_code == 200
    assert response.json() == {"id": "my-01"}
    saved = json.loads((settings.suites_dir / "my.jsonl").read_text())
    assert saved["explanation"] == body["explanation"]
    assert fake_llm.calls == 0
    assert client.get("/v1/suites/my/items").json()[0]["id"] == "my-01"
    body["explanation"] = "Уточнённое решение"
    assert client.post("/v1/twist/cases", json=body).json()["id"] == "my-01"
    assert len((settings.suites_dir / "my.jsonl").read_text().splitlines()) == 1
    assert client.post("/v1/twist/try", json=CASE).status_code == 403
    assert fake_llm.calls == 0


@pytest.mark.parametrize("patch", [
    {"question": " " * 20}, {"choices": ["вата", "Вата."]},
    {"answer": "камень"}, {"trap": "вата"}, {"trap": "камень"},
    {"choices": ["вата"]},
])
def test_invalid_offline_case_does_not_write(client, settings, fake_llm, patch):
    path = settings.suites_dir / "my.jsonl"
    before = path.read_bytes()
    assert client.post("/v1/twist/cases", json={**CASE, **patch}).status_code == 422
    assert path.read_bytes() == before
    assert fake_llm.calls == 0


def test_parallel_saves_do_not_lose_cases(tmp_path):
    folder = tmp_path / "new-folder"
    cases = [CaseDefinition(**{**CASE, "question": f"Задача номер {i}: что тяжелее?"})
             for i in range(12)]
    with ThreadPoolExecutor(max_workers=4) as executor:
        ids = list(executor.map(lambda case: save_case(folder, case), cases))
    rows = [json.loads(line) for line in (folder / "my.jsonl").read_text().splitlines()]
    assert len(set(ids)) == len(rows) == 12
    assert {row["question"] for row in rows} == {case.question for case in cases}


@pytest.mark.parametrize("bad_id", ["toy-1", "unknown"])
def test_full_counts_do_not_hide_missing_item(client, settings, run_model, bad_id):
    summary = run_model("luna")
    run = Run(**{**summary, "results": client.get(f"/v1/runs/{summary['id']}/results").json()})
    suite = load_suite(settings.suites_dir, "toy")
    assert comparable(run, suite)
    run.results[-1].id = bad_id
    assert not comparable(run, suite)
