"""Задача 2: «классика» против «подвоха» и живая проверка своей задачи."""

from fastapi import APIRouter, HTTPException

from app.api.deps import LLMDep, RegistryDep, SettingsDep, StoreDep, usable_model
from app.api.routes.leaderboard import require_suite
from app.schemas import CaseDefinition, SavedCase, TwistBoard, TwistCase, TwistTry
from app.services.twist_board import build_board, check_case, save_case, try_case

router = APIRouter(prefix="/twist", tags=["2. подвох"])


@router.get("/board", response_model=TwistBoard)
def get_board(store: StoreDep, settings: SettingsDep, registry: RegistryDep):
    classic, twisted = require_suite(settings, "classic"), require_suite(settings, "twist")
    return build_board(store.all(), classic, twisted, registry)


@router.post("/cases", response_model=SavedCase)
def save_my_case(body: CaseDefinition, settings: SettingsDep):
    """Сохранить задачу без сети, ключа и выбора моделей. Работает при LIVE_CALLS=0."""
    try:
        return SavedCase(id=save_case(settings.suites_dir, body))
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


@router.post("/try", response_model=TwistTry)
async def try_my_case(body: TwistCase, settings: SettingsDep, registry: RegistryDep, llm: LLMDep):
    """Живой вызов: ваша задача уходит выбранным моделям, по одному запросу на модель."""
    try:
        check_case(body)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    entries = [usable_model(name, registry, settings) for name in dict.fromkeys(body.models)]
    system = require_suite(settings, "my").system_prompt()
    return await try_case(body, entries, system, llm, settings.suites_dir)
