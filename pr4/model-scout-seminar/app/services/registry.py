"""Реестр моделей и провайдеров из models.toml. Цены и id живут в файле, а не в коде."""

import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.config import Settings


class Provider(BaseModel):
    base_url: str
    key_env: str = ""                 # имя настройки с ключом провайдера
    key_url: str = ""                 # где взять ключ
    concurrency: int = Field(default=2, ge=1)  # одновременные вызовы, не лимит токенов/мин
    structured: Literal["schema", "json"] = "schema"   # json: JSON mode + проверка pydantic
    limit_param: str = "max_completion_tokens"         # имя параметра лимита у провайдера
    free_tier: str = ""


class ModelEntry(BaseModel):
    id: str
    title: str = ""                       # имя для таблицы; пусто — показываем id
    provider: str
    model: str
    reasoning_effort: str | None = None   # не задано: параметр не отправляем
    extra_body: dict = {}                 # редкие параметры провайдера
    price_in: float = Field(ge=0)         # $ за 1M входных токенов (прайс для платного доступа)
    price_out: float = Field(ge=0)        # $ за 1M выходных токенов
    context: int | None = None
    license: str = ""
    hf_repo: str | None = None
    note: str = ""
    live_enabled: bool = True
    disabled_reason: str = ""
    max_output_tokens: int | None = Field(default=None, ge=1)


class Registry(BaseModel):
    prices_date: str
    providers: dict[str, Provider]
    models: dict[str, ModelEntry]

    def provider_of(self, entry: ModelEntry) -> Provider:
        return self.providers[entry.provider]

    def unavailable_reason(self, entry: ModelEntry, settings: Settings) -> str:
        """Configuration readiness, not a claim about provider uptime or remaining quota."""
        if not settings.live_calls:
            return "Живые вызовы выключены (LIVE_CALLS=0)"
        if not entry.live_enabled:
            return entry.disabled_reason or "LIVE для этой модели отключён в models.toml"
        missing = self.missing_key(entry, settings)
        return f"Нет {missing}" if missing else ""

    def missing_key(self, entry: ModelEntry, settings: Settings) -> str | None:
        """Имя переменной с ключом, если ключа нет, иначе None."""
        key_env = self.provider_of(entry).key_env
        if key_env and not settings.key_for(key_env):
            return key_env
        return None


def load_registry(path: Path) -> Registry:
    with path.open("rb") as file:   # tomllib читает байты, кодировка всегда UTF-8
        data = tomllib.load(file)
    models = {alias: ModelEntry(id=alias, **row) for alias, row in data["models"].items()}
    return Registry(prices_date=data["prices_date"], providers=data["providers"], models=models)
