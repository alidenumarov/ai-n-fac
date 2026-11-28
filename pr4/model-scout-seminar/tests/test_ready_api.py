"""Готовая инфраструктура: работает до и после задач семинара, без ключа и сети."""

from app.api.deps import get_hub
from app.services.suites import normalize
from tests.conftest import FakeHub


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_ui_and_docs(client):
    assert "Model Scout" in client.get("/ui").text
    paths = client.get("/openapi.json").json()["paths"]
    for path in ("/v1/models", "/v1/suites", "/v1/runs", "/v1/leaderboard", "/v1/twist/board",
                 "/v1/twist/try", "/v1/arena/battles", "/v1/arena/board", "/v1/speed-tests"):
        assert path in paths


def test_models_show_availability_and_key_link(client):
    models = {m["id"]: m for m in client.get("/v1/models").json()}
    assert models["luna"]["available"] and models["oss-20b"]["available"]
    assert not models["gemini-lite"]["available"] and models["gemini-lite"]["key_env"] == "GEMINI_API_KEY"
    assert models["oss-20b"]["key_url"].startswith("https://") and models["luna"]["prices_date"]


def test_model_card(client):
    card = client.get("/v1/models/oss-120b/card").json()
    assert card["license"] == "apache-2.0" and card["hf_repo"] == "openai/gpt-oss-120b"
    assert client.get("/v1/models/luna/card").status_code == 404, "закрытая модель: паспорта на Hub нет"
    client.app.dependency_overrides[get_hub] = lambda: FakeHub(down=True)
    assert client.get("/v1/models/oss-120b/card").status_code == 502


def test_suites_and_items_without_answers(client):
    suites = {s["name"]: s for s in client.get("/v1/suites").json()}
    assert {"detective", "classic", "twist", "my", "toy"} <= set(suites)
    assert suites["detective"]["n"] == 18 and suites["classic"]["n"] == suites["twist"]["n"]
    raw = client.get("/v1/suites/twist/items", params={"limit": 100}).text
    assert '"answer"' not in raw and '"trap"' not in raw, "эталон и ловушка наружу не отдаются"
    assert client.get("/v1/suites/nope/items").status_code == 404


def test_run_lifecycle(client, run_model):
    response = client.post("/v1/runs", json={"model": "luna", "suite": "toy"})
    assert response.status_code == 202 and response.json()["total"] == 4
    run = run_model("luna")
    assert run["status"] == "finished" and run["done"] == 4 and run["correct"] == 3
    failed = client.get(f"/v1/runs/{run['id']}/results", params={"only_failed": True}).json()
    assert [r["id"] for r in failed] == ["toy-4"] and failed[0]["answer"] == "нет"
    assert [r["model"] for r in client.get("/v1/runs", params={"model": "luna"}).json()] == ["luna", "luna"]


def test_bad_answers_are_outcomes_not_crashes(client, run_model):
    invalid = run_model("luna-think")
    assert invalid["status"] == "finished" and invalid["correct"] == 0
    assert {r["outcome"] for r in client.get(f"/v1/runs/{invalid['id']}/results").json()} == {"invalid"}
    limited = run_model("qwen")
    assert {r["outcome"] for r in client.get(f"/v1/runs/{limited['id']}/results").json()} == {"error_429"}


def test_unknown_model_suite_and_missing_key(client, fake_llm):
    assert client.post("/v1/runs", json={"model": "gpt-99", "suite": "toy"}).status_code == 404
    assert client.post("/v1/runs", json={"model": "luna", "suite": "nope"}).status_code == 404
    response = client.post("/v1/runs", json={"model": "gemini-lite", "suite": "toy"})
    assert response.status_code == 400 and "GEMINI_API_KEY" in response.json()["detail"]
    assert fake_llm.calls == 0, "модель без ключа даже не вызываем"


def test_live_calls_can_be_switched_off(client, settings, fake_llm):
    settings.live_calls = False
    assert client.post("/v1/runs", json={"model": "luna", "suite": "toy"}).status_code == 403
    assert client.post("/v1/speed-tests", json={"model": "luna"}).status_code == 403
    assert fake_llm.calls == 0


def test_leaderboard_columns_that_need_no_student_code(client, run_model):
    for model in ("luna", "oss-120b", "luna-think", "qwen"):
        run_model(model)
    run_model("luna", limit=2)   # частичный прогон не вытесняет полный
    board = client.get("/v1/leaderboard", params={"suite": "toy"}).json()
    assert [row["model"] for row in board["rows"]][0] == "oss-120b"
    rows = {row["model"]: row for row in board["rows"]}
    assert rows["luna"]["n"] == 4 and rows["luna"]["accuracy"] == 0.75 and rows["luna"]["correct"] == 3
    assert rows["luna-think"]["not_ok"] == 0 and rows["luna-think"]["reasoning_share"] == 0.8
    assert rows["qwen"]["not_ok"] == 4, "сбой API считаем отдельно от неверного ответа"
    assert rows["oss-120b"]["tokens_per_second"] == 10 and rows["oss-120b"]["p95_seconds"] == 1.0
    assert rows["luna"]["title"] == "GPT-6 Luna" and rows["luna"]["price_out"] == 0.5
    assert set(board["todo"]) <= {"cost_usd", "pareto_front"}
    assert client.get("/v1/leaderboard", params={"suite": "nope"}).status_code == 404
    assert client.get("/v1/leaderboard", params={"suite": "toy", "sort_by": "vibes"}).status_code == 422


def test_twist_board_accuracy_and_drop(client, run_model):
    for suite in ("classic", "twist"):
        run_model("oss-20b", suite)
    run_model("luna", "classic")   # без пары на twist в доску не попадает
    board = client.get("/v1/twist/board").json()
    assert [row["model"] for row in board["rows"]] == ["oss-20b"]
    row = board["rows"][0]
    assert row["drop"] == row["classic_accuracy"] - row["twist_accuracy"]
    assert set(board["todo"]) <= {"is_saturated", "recital_rate"}


CASE = {"question": "Что тяжелее: килограмм ваты или 900 граммов железа? (верно: вата) (ловушка: одинаково)",
        "choices": ["вата", "железо", "одинаково"], "answer": "вата", "trap": "одинаково",
        "models": ["oss-120b", "oss-20b", "luna-think", "qwen"]}


def test_try_my_case_verdicts_and_saving(client, settings):
    result = client.post("/v1/twist/try", json=CASE).json()
    verdicts = {v["model"]: v["verdict"] for v in result["verdicts"]}
    assert verdicts == {"oss-120b": "solved", "oss-20b": "recited", "luna-think": "wrong", "qwen": "failed"}
    assert result["caught"] == 1 and result["id"] == "my-01"
    again = client.post("/v1/twist/try", json={**CASE, "models": ["oss-20b"]}).json()
    assert again["id"] == "my-01", "тот же вопрос заменяет старую запись, а не плодит копии"
    other = client.post("/v1/twist/try", json={**CASE, "question": CASE["question"] + " Объясни."}).json()
    assert other["id"] == "my-02"
    saved = (settings.suites_dir / "my.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(saved) == 2 and '"trap": "одинаково"' in saved[0]
    assert client.get("/v1/suites").status_code == 200, "сохранённый набор читается обратно"


def test_try_my_case_validation(client, fake_llm):
    for patch in ({"answer": "камень"}, {"trap": "камень"}, {"trap": "вата"}, {"choices": ["вата", "Вата."]}):
        response = client.post("/v1/twist/try", json={**CASE, **patch})
        assert response.status_code == 422, patch
    assert client.post("/v1/twist/try", json={**CASE, "models": ["gemini-lite"]}).status_code == 400
    assert fake_llm.calls == 0


def play(client, winner="left"):
    battle = client.post("/v1/arena/battles").json()
    reveal = client.post(f"/v1/arena/battles/{battle['id']}/vote", json={"winner": winner})
    return battle, reveal


def test_arena_battle_is_blind_until_vote(client, run_model):
    for model in ("luna", "oss-20b"):
        run_model(model, "detective")
    response = client.post("/v1/arena/battles")
    battle = response.json()
    assert "luna" not in response.text and "oss" not in response.text and "answer" not in battle
    assert normalize(battle["left"]["choice"]) != normalize(battle["right"]["choice"]), \
        "в баттл попадают только пары с разными ответами"
    reveal = client.post(f"/v1/arena/battles/{battle['id']}/vote", json={"winner": "tie"}).json()
    assert {reveal["left"]["model"], reveal["right"]["model"]} == {"luna", "oss-20b"}
    assert reveal["fooled"] is False, "ничья — не обман"
    assert reveal["left"]["words"] > 0 and reveal["right"]["words"] > 0
    board = client.get("/v1/arena/board").json()
    assert board["length_votes"] == 0, "ничья не голос за длину"
    assert client.post(f"/v1/arena/battles/{battle['id']}/vote", json={"winner": "left"}).status_code == 404


def test_arena_counts_fooled_votes_and_never_repeats(client, run_model, settings):
    for model in ("luna", "oss-20b"):
        run_model(model, "detective")
    seen, fooled = set(), 0
    for _ in range(18):
        battle, reveal = play(client)
        assert reveal.status_code == 200
        data = reveal.json()
        assert battle["question"] not in seen
        seen.add(battle["question"])
        fooled += data["fooled"]
        assert data["fooled"] == (not data["left"]["correct"] and data["right"]["correct"])
    assert client.post("/v1/arena/battles").status_code == 409, "пары кончились"
    board = client.get("/v1/arena/board").json()
    assert board["votes"] == 18 and board["fooled"] == fooled and board["decisive"] >= fooled
    assert 0 <= board["longer_picked"] <= board["length_votes"] <= 18
    assert 0 <= board["longer_right_share"] <= 1
    assert (settings.runs_dir / "votes.jsonl").exists(), "голоса переживают перезапуск сервера"
    assert client.delete("/v1/arena/votes").status_code == 204
    assert client.get("/v1/arena/board").json()["votes"] == 0
    assert client.post("/v1/arena/battles").status_code == 200
