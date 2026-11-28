from fastapi import APIRouter, HTTPException

from app.api.deps import HubDep, RegistryDep, SettingsDep
from app.clients.hf import HubUnavailable, RepoNotFound
from app.schemas import ModelCard, ModelOut

router = APIRouter(prefix="/models", tags=["models"])


@router.get("", response_model=list[ModelOut])
def list_models(registry: RegistryDep, settings: SettingsDep):
    return [
        ModelOut(**entry.model_dump(), prices_date=registry.prices_date,
                 available=not registry.unavailable_reason(entry, settings),
                 key_configured=registry.missing_key(entry, settings) is None,
                 unavailable_reason=registry.unavailable_reason(entry, settings),
                 key_env=registry.provider_of(entry).key_env, key_url=registry.provider_of(entry).key_url)
        for entry in registry.models.values()
    ]


# обычный def: клиент Hub синхронный, FastAPI сам запустит его в пуле потоков
@router.get("/{model_id}/card", response_model=ModelCard)
def model_card(model_id: str, registry: RegistryDep, hub: HubDep):
    entry = registry.models.get(model_id)
    if entry is None:
        raise HTTPException(404, f"Нет модели {model_id!r} в models.toml")
    if not entry.hf_repo:
        raise HTTPException(404, f"У {model_id!r} нет hf_repo: закрытая модель, паспорта на Hub нет")
    try:
        return ModelCard(id=model_id, **hub.model_card(entry.hf_repo))
    except RepoNotFound:
        raise HTTPException(404, f"Репозиторий {entry.hf_repo} не найден на Hugging Face") from None
    except HubUnavailable as error:
        raise HTTPException(502, f"Hugging Face Hub недоступен: {error}") from None
