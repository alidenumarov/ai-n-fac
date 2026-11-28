"""Общие заготовки для тестов: приложение на временных папках и фейковый LLM без сети."""

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_hub, get_llm
from app.clients.hf import HubUnavailable
from app.clients.llm import Reply, StreamReply
from app.config import Settings
from app.main import create_app

ROOT = Path(__file__).resolve().parent.parent

# игрушечный набор: ответ подсказан в тексте, чтобы фейковая «oss-120b» могла отвечать верно
TOY = [("toy-1", ["a"], "да"), ("toy-2", ["a"], "да"), ("toy-3", ["b"], "да"), ("toy-4", ["b"], "нет")]
TOY_TOML = '\n[suites.toy]\ntitle = "Игрушка"\ndescription = "для тестов"\nsource = "private"\n' \
           'instruction = "Ответь да или нет."\n'


def marked(text: str, mark: str) -> str | None:
    """Достаёт подсказку вида «(верно: да)» из текста задания."""
    return text.split(f"{mark}: ")[1].split(")")[0] if f"{mark}: " in text else None


class FakeLLM:
    """Вместо настоящего клиента. luna берёт первый вариант, oss-20b — последний (или ловушку),
    oss-120b всегда права, luna-think выдумывает вариант, qwen упирается в лимит запросов."""

    def __init__(self):
        self.calls = 0

    async def ask(self, entry, system, user):
        self.calls += 1
        choices = [line[2:] for line in user.splitlines() if line.startswith("- ")]
        if entry.id == "qwen":
            return Reply("error_429", seconds=0.1)
        if entry.id == "luna-think":
            return Reply("ok", "может быть", "думал", input_tokens=100, output_tokens=50,
                         reasoning_tokens=40, seconds=2.0)
        if entry.id == "oss-120b":
            return Reply("ok", marked(user, "верно") or choices[0], "знаю", input_tokens=100,
                         output_tokens=10, seconds=1.0)
        if entry.id == "oss-20b":
            return Reply("ok", marked(user, "ловушка") or choices[-1], "помню эту загадку",
                         input_tokens=100, output_tokens=200, reasoning_tokens=150, seconds=0.2)
        return Reply("ok", choices[0], "наугад", input_tokens=100, output_tokens=10, seconds=0.5)

    async def stream(self, entry, prompt):
        return StreamReply(0.25, 1.25, 50, reasoning_tokens=0, text_chunks=10)


class FakeHub:
    def __init__(self, down=False):
        self.down = down

    def model_card(self, repo):
        if self.down:
            raise HubUnavailable("нет сети")
        return {"hf_repo": repo, "license": "apache-2.0", "parameters": 4_659_865_088,
                "downloads": 100, "likes": 5, "last_modified": None,
                "url": f"https://huggingface.co/{repo}"}


@pytest.fixture
def settings(tmp_path):
    suites = tmp_path / "suites"
    shutil.copytree(ROOT / "data" / "suites", suites)
    (suites / "musr.jsonl").unlink(missing_ok=True)   # тесты не зависят от скачанного MuSR
    with (suites / "suites.toml").open("a", encoding="utf-8") as file:
        file.write(TOY_TOML)
    with (suites / "toy.jsonl").open("w", encoding="utf-8") as file:
        for item_id, tags, answer in TOY:
            row = {"id": item_id, "tags": tags, "question": f"Вопрос {item_id} (верно: {answer})",
                   "choices": ["да", "нет"], "answer": answer}
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
    return Settings(_env_file=None, live_calls=True, max_concurrency=4, max_retries=0,
                    request_timeout=180, max_output_tokens=8000,
                    openai_api_key="sk-test", groq_api_key="gsk-test",
                    gemini_api_key="", nvidia_api_key="", hf_token="", models_file=ROOT / "models.toml",
                    suites_dir=suites, runs_dir=tmp_path / "runs")


@pytest.fixture
def fake_llm():
    return FakeLLM()


@pytest.fixture
def client(settings, fake_llm):
    app = create_app(settings)
    app.dependency_overrides[get_llm] = lambda: fake_llm
    app.dependency_overrides[get_hub] = lambda: FakeHub()
    with TestClient(app) as test_client:   # with: запускает lifespan
        yield test_client


@pytest.fixture
def run_model(client):
    """Запустить прогон и вернуть его итог. TestClient ждёт фоновую задачу до ответа."""

    def run(model, suite="toy", **extra):
        response = client.post("/v1/runs", json={"model": model, "suite": suite, **extra})
        assert response.status_code == 202, response.text
        return client.get(f"/v1/runs/{response.json()['id']}").json()

    return run
