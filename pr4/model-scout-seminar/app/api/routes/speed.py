import math

import openai
from fastapi import APIRouter, HTTPException

from app.api.deps import LLMDep, RegistryDep, SettingsDep, usable_model
from app.clients.llm import provider_error_message, retry_after
from app.schemas import SpeedTestOut, SpeedTestRequest
from app.services.speed import speed_test

router = APIRouter(tags=["speed"])


@router.post("/speed-tests", response_model=SpeedTestOut)
async def create_speed_test(body: SpeedTestRequest, registry: RegistryDep,
                            settings: SettingsDep, llm: LLMDep):
    entry = usable_model(body.model, registry, settings)
    try:
        return await speed_test(llm, entry)
    except openai.APITimeoutError:
        raise HTTPException(504, f"Таймаут провайдера {entry.provider}") from None
    except openai.APIConnectionError:
        raise HTTPException(502, f"Нет связи с провайдером {entry.provider}") from None
    except openai.APIStatusError as error:
        wait = retry_after(error)
        headers = {"Retry-After": str(math.ceil(wait))} if wait is not None else None
        raise HTTPException(502, f"Провайдер ответил {error.status_code}: "
                            f"{provider_error_message(error, settings)}", headers=headers) from None
