"""Зависимости для маршрутов. Тесты подменяют их через app.dependency_overrides."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.clients.hf import HubClient
from app.clients.llm import LLMClient
from app.config import Settings
from app.services.registry import ModelEntry, Registry
from app.storage import RunStore


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_registry(request: Request) -> Registry:
    return request.app.state.registry


def get_store(request: Request) -> RunStore:
    return request.app.state.store


def get_llm(request: Request) -> LLMClient:
    return request.app.state.llm


def get_hub(request: Request) -> HubClient:
    return request.app.state.hub


SettingsDep = Annotated[Settings, Depends(get_settings)]
RegistryDep = Annotated[Registry, Depends(get_registry)]
StoreDep = Annotated[RunStore, Depends(get_store)]
LLMDep = Annotated[LLMClient, Depends(get_llm)]
HubDep = Annotated[HubClient, Depends(get_hub)]


def usable_model(name: str, registry: Registry, settings: Settings) -> ModelEntry:
    """Модель из реестра, у провайдера которой есть ключ. Иначе понятная ошибка."""
    if not settings.live_calls:
        raise HTTPException(403, "Живые вызовы на этом сервере выключены (LIVE_CALLS=0)")
    entry = registry.models.get(name)
    if entry is None:
        raise HTTPException(404, f"Нет модели {name!r} в models.toml")
    if not entry.live_enabled:
        raise HTTPException(410, entry.disabled_reason or "LIVE для этой модели отключён в models.toml")
    missing = registry.missing_key(entry, settings)
    if missing:
        url = registry.provider_of(entry).key_url
        raise HTTPException(400, f"Модель {name!r} недоступна: впишите {missing} в .env ({url})")
    return entry
