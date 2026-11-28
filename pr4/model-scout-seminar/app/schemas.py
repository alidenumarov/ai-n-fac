"""Pydantic-схемы: что API принимает и что отдаёт. Отсюда же строится /docs."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.services.registry import ModelEntry

# ---- модели и наборы ---------------------------------------------------------


class ModelOut(ModelEntry):
    """Запись реестра плюс то, что знает только сервис: есть ли ключ провайдера."""

    prices_date: str
    available: bool
    key_configured: bool = False
    unavailable_reason: str = ""
    key_env: str = ""
    key_url: str = ""


class ModelCard(BaseModel):
    id: str
    hf_repo: str
    license: str | None
    parameters: int | None
    downloads: int | None
    likes: int | None
    last_modified: datetime | None
    url: str


class SuiteOut(BaseModel):
    name: str
    title: str
    description: str
    source: Literal["private", "public"]
    n: int
    tags: dict[str, int]


class ItemOut(BaseModel):
    """Задание без эталонного ответа: полей answer и trap здесь нет специально."""

    id: str
    tags: list[str]
    question: str
    choices: list[str]


# ---- прогоны -----------------------------------------------------------------


class RunCreate(BaseModel):
    model: str = Field(examples=["oss-20b"])
    suite: str = Field(examples=["detective"])
    limit: int | None = Field(default=None, ge=1, description="только первые N заданий")


class ItemResult(BaseModel):
    """Ответ модели на одно задание. Денег здесь нет: цена считается из токенов по прайсу."""

    id: str
    tags: list[str]
    outcome: str            # ok, invalid, error_429, no_connection, timeout, length, bad_json…
    correct: bool
    choice: str | None
    answer: str             # эталон: виден только после прогона, для разбора ошибок
    reason: str
    input_tokens: int
    output_tokens: int      # вместе с токенами рассуждения: за них тоже платят
    reasoning_tokens: int
    seconds: float
    error: str = ""             # безопасная диагностика провайдера, без ключей
    request_id: str = ""
    response_id: str = ""
    response_model: str = ""
    retry_after_seconds: float | None = None
    attempts: int = 1


class RunOut(BaseModel):
    id: str
    model: str
    suite: str
    status: Literal["queued", "running", "finished", "failed"]
    total: int
    done: int = 0
    correct: int = 0
    error: str = ""
    created_at: datetime
    finished_at: datetime | None = None
    recorded: str = ""            # кем записан прогон; пусто — ваш собственный живой прогон
    suite_fingerprint: str = ""   # снимок заданий и инструкции: чужие версии не смешиваем
    attempts_file: str = ""       # журнал всех попыток записи, относительно runs/


class Run(RunOut):
    """Полная запись прогона в хранилище: вместе с ответами по заданиям."""

    results: list[ItemResult] = []


# ---- задача 1: лидерборд замеров ---------------------------------------------


class LeaderboardRow(BaseModel):
    model: str
    title: str
    provider: str
    license: str
    run_id: str
    recorded: str
    n: int
    correct: int
    accuracy: float
    ci_low: float
    ci_high: float
    not_ok: int                     # заданий, где вызов упал (429, таймаут): это не ошибка модели
    price_in: float                 # $ за 1M входных токенов
    price_out: float                # $ за 1M выходных токенов
    tokens_per_task: float          # выходные токены на одну задачу, включая рассуждение
    reasoning_share: float          # какая доля выходных токенов ушла на рассуждение
    p50_seconds: float
    p95_seconds: float
    tokens_per_second: float
    usd_per_1k: float | None = None   # None, пока не написана cost_usd
    pareto: bool | None = None        # None, пока не написана pareto_front


class Leaderboard(BaseModel):
    suite: str
    sort_by: str
    rows: list[LeaderboardRow]
    todo: list[str] = []              # функции задачи, которые ещё не написаны


class RecommendationRequest(BaseModel):
    suite: str = Field(default="detective", examples=["detective"])
    min_accuracy: float = Field(default=0.8, ge=0, le=1)
    max_p95_seconds: float | None = Field(default=None, gt=0, examples=[5.0])
    max_usd_per_1k: float | None = Field(default=None, ge=0, examples=[0.2])


class Rejected(BaseModel):
    model: str
    reasons: list[str]


class Recommendation(BaseModel):
    suite: str
    model: str | None
    row: LeaderboardRow | None
    rejected: list[Rejected]


# ---- задача 2: подвох ---------------------------------------------------------


class Caught(BaseModel):
    """Один случай «зубрёжки»: модель ответила на подвох ответом от известной версии."""

    id: str
    question: str
    answer: str
    trap: str
    choice: str | None
    reason: str


class TwistRow(BaseModel):
    model: str
    title: str
    n: int
    classic_accuracy: float
    twist_accuracy: float
    drop: float                         # на сколько упала точность: classic − twist
    recital_rate: float | None = None   # None, пока не написана recital_rate
    caught: list[Caught] = []


class TwistBoard(BaseModel):
    rows: list[TwistRow]
    classic_saturated: bool | None = None   # None, пока не написана is_saturated
    twist_saturated: bool | None = None
    todo: list[str] = []


class CaseDefinition(BaseModel):
    """Своя задача: сохраняется локально без ключа и вызовов моделей."""

    question: str = Field(min_length=10)
    choices: list[str] = Field(min_length=2, max_length=5)
    answer: str
    trap: str
    explanation: str = ""   # самостоятельное решение и проверка однозначности


class SavedCase(BaseModel):
    id: str


class TwistCase(CaseDefinition):
    models: list[str] = Field(min_length=1, max_length=6)


class TwistVerdict(BaseModel):
    model: str
    title: str
    verdict: Literal["solved", "recited", "wrong", "failed"]
    choice: str | None
    reason: str
    seconds: float


class TwistTry(BaseModel):
    id: str                 # под этим id задача сохранена в data/suites/my.jsonl
    caught: int             # сколько моделей выдали заученный ответ
    verdicts: list[TwistVerdict]


# ---- задача 3: арена ----------------------------------------------------------


class BattleAnswer(BaseModel):
    choice: str | None
    reason: str


class Battle(BaseModel):
    """Слепой баттл: два ответа без имён моделей. Кто есть кто — только после голоса."""

    id: str
    suite: str
    question: str
    choices: list[str]
    left: BattleAnswer
    right: BattleAnswer
    remaining: int          # сколько ещё непоказанных пар


class Vote(BaseModel):
    winner: Literal["left", "right", "tie"]


class Revealed(BaseModel):
    model: str
    title: str
    correct: bool
    seconds: float
    words: int              # длина объяснения в словах


class Reveal(BaseModel):
    answer: str
    left: Revealed
    right: Revealed
    fooled: bool            # вы выбрали неверный ответ, хотя соперник был прав


class EloRow(BaseModel):
    model: str
    title: str
    games: int
    rating: float


class ArenaBoard(BaseModel):
    votes: int
    fooled: int                             # голосов за неверный ответ при верном сопернике
    decisive: int                           # голосов, где один ответ был верным, а другой нет
    longer_picked: int = 0                  # голосов за более длинное объяснение
    length_votes: int = 0                   # голосов «A или B», где длины объяснений различались
    longer_right_share: float | None = None # в записях: как часто длинный ответ прав, если прав только один
    by_votes: list[EloRow] | None = None    # None, пока не написан elo.py
    by_truth: list[EloRow] | None = None
    truth_games: int = 0
    todo: list[str] = []


# ---- бонус: скорость -----------------------------------------------------------


class SpeedTestRequest(BaseModel):
    model: str = Field(examples=["oss-20b"])


class SpeedTestOut(BaseModel):
    model: str
    ttft_seconds: float | None   # null: видимого текста не было
    finish_reason: str | None = None
    tokens_per_second: float | None  # видимые токены/с; null, если usage недостаточно
    total_seconds: float
    output_tokens: int | None
    reasoning_tokens: int | None = None
    text_chunks: int = 0
