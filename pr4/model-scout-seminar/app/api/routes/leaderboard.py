"""Задача 1: лидерборд замеров и выбор модели под ограничения продукта."""

from typing import Literal

from fastapi import APIRouter, HTTPException

from app.api.deps import RegistryDep, SettingsDep, StoreDep
from app.schemas import Leaderboard, Recommendation, RecommendationRequest
from app.services.leaderboard import build_leaderboard, recommend
from app.services.suites import Suite, load_suite

router = APIRouter(tags=["1. замер"])

SortBy = Literal["accuracy", "usd_per_1k", "p95_seconds", "tokens_per_second"]


def require_suite(settings, name: str) -> Suite:
    suite = load_suite(settings.suites_dir, name)
    if suite is None:
        raise HTTPException(404, f"Нет набора {name!r}")
    return suite


@router.get("/leaderboard", response_model=Leaderboard)
def get_leaderboard(store: StoreDep, settings: SettingsDep, registry: RegistryDep,
                    suite: str = "detective", sort_by: SortBy = "accuracy"):
    rows, todo = build_leaderboard(store.all(), require_suite(settings, suite), registry, sort_by)
    return Leaderboard(suite=suite, sort_by=sort_by, rows=rows, todo=todo)


@router.post("/recommendations", response_model=Recommendation)
def create_recommendation(body: RecommendationRequest, store: StoreDep, settings: SettingsDep,
                          registry: RegistryDep):
    rows, todo = build_leaderboard(store.all(), require_suite(settings, body.suite), registry)
    if "cost_usd" in todo:
        raise HTTPException(501, "Сначала задача 1: напишите cost_usd в app/services/metrics.py")
    return recommend(rows, body)
