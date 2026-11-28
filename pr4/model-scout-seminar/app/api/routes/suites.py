from fastapi import APIRouter, HTTPException, Query

from app.api.deps import SettingsDep
from app.schemas import ItemOut, SuiteOut
from app.services.suites import list_suites, load_suite

router = APIRouter(prefix="/suites", tags=["suites"])


@router.get("", response_model=list[SuiteOut])
def get_suites(settings: SettingsDep):
    return [SuiteOut(**s.model_dump(), n=len(s.items), tags=s.tag_counts())
            for s in list_suites(settings.suites_dir)]


# response_model=list[ItemOut] отрезает поле answer, даже если оно есть в данных
@router.get("/{name}/items", response_model=list[ItemOut])
def get_items(name: str, settings: SettingsDep, limit: int = Query(20, ge=1, le=500),
              offset: int = Query(0, ge=0)):
    suite = load_suite(settings.suites_dir, name)
    if suite is None:
        raise HTTPException(404, f"Нет набора {name!r} (musr скачивается: scripts/fetch_musr.py)")
    return suite.items[offset: offset + limit]
