from fastapi import APIRouter, BackgroundTasks, HTTPException

from app.api.deps import LLMDep, RegistryDep, SettingsDep, StoreDep, usable_model
from app.schemas import ItemResult, RunCreate, RunOut
from app.services import runner
from app.services.suites import load_suite

router = APIRouter(prefix="/runs", tags=["runs"])


# 202 Accepted: прогон принят и идёт в фоне, результат забирают через GET /v1/runs/{id}
@router.post("", response_model=RunOut, status_code=202)
def create_run(body: RunCreate, background: BackgroundTasks, registry: RegistryDep,
               settings: SettingsDep, store: StoreDep, llm: LLMDep):
    entry = usable_model(body.model, registry, settings)
    suite = load_suite(settings.suites_dir, body.suite)
    if suite is None:
        raise HTTPException(404, f"Нет набора {body.suite!r}")
    run = runner.new_run(entry.id, suite, body.limit)
    store.save(run)
    background.add_task(runner.execute, run, suite, entry, llm, store)
    return run


@router.get("", response_model=list[RunOut])
def list_runs(store: StoreDep, suite: str | None = None, model: str | None = None):
    return [run for run in store.all()
            if (suite is None or run.suite == suite) and (model is None or run.model == model)]


@router.get("/{run_id}", response_model=RunOut)
def get_run(run_id: str, store: StoreDep):
    run = store.get(run_id)
    if run is None:
        raise HTTPException(404, f"Нет прогона {run_id!r}")
    return run


@router.get("/{run_id}/results", response_model=list[ItemResult])
def get_results(run_id: str, store: StoreDep, only_failed: bool = False):
    run = store.get(run_id)
    if run is None:
        raise HTTPException(404, f"Нет прогона {run_id!r}")
    return [r for r in run.results if not (only_failed and r.correct)]
