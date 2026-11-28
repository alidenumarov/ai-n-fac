"""Задача 3: слепые баттлы, ловушка длины и рейтинг Эло."""

from fastapi import APIRouter, HTTPException, Request

from app.api.deps import RegistryDep, SettingsDep, StoreDep
from app.api.routes.leaderboard import require_suite
from app.schemas import ArenaBoard, Battle, Reveal, Vote
from app.services.arena import Arena, build_pool

router = APIRouter(prefix="/arena", tags=["3. арена"])

SUITES = ("detective", "twist")   # из каких наборов берутся баттлы


def get_pool(store, settings):
    return build_pool(store.all(), [require_suite(settings, name) for name in SUITES])


@router.post("/battles", response_model=Battle)
def create_battle(request: Request, store: StoreDep, settings: SettingsDep):
    arena: Arena = request.app.state.arena
    battle = arena.new_battle(get_pool(store, settings))
    if battle is None:
        raise HTTPException(409, "Все пары с разными ответами сыграны. Сбросьте голоса, чтобы начать заново.")
    return battle


@router.post("/battles/{battle_id}/vote", response_model=Reveal)
def vote(battle_id: str, body: Vote, request: Request, registry: RegistryDep):
    reveal = request.app.state.arena.vote(battle_id, body.winner, registry)
    if reveal is None:
        raise HTTPException(404, "Этот баттл уже сыгран или сервер перезапускался. Откройте новый.")
    return reveal


@router.get("/board", response_model=ArenaBoard)
def get_board(request: Request, store: StoreDep, settings: SettingsDep, registry: RegistryDep):
    return request.app.state.arena.board(get_pool(store, settings), registry)


@router.delete("/votes", status_code=204)
def reset_votes(request: Request):
    request.app.state.arena.reset()
