"""Monitoring (superAdmin) : état actuel, historique, journal d'événements, requêtes LLM."""

from typing import Literal

from fastapi import APIRouter, Query

from app.api.deps import DbSession, SuperAdminUser
from app.schemas.monitoring import EventOut, HistoryOut, OverviewOut, RangeKey, RequestOut
from app.services import monitoring_queries as queries

router = APIRouter(prefix="/admin/monitoring", tags=["admin: monitoring"])


@router.get("/overview", response_model=OverviewOut)
async def overview(db: DbSession, _: SuperAdminUser, range: RangeKey = "24h") -> OverviewOut:
    """État des services en direct + résumé d'utilisation sur la période."""
    return await queries.overview(db, range)


@router.get("/history", response_model=HistoryOut)
async def history(db: DbSession, _: SuperAdminUser, range: RangeKey = "24h") -> HistoryOut:
    """Séries temporelles (un point par intervalle, None quand il n'y a pas de relevé)."""
    return await queries.history(db, range)


@router.get("/events", response_model=list[EventOut])
async def events(
    db: DbSession,
    _: SuperAdminUser,
    level: Literal["info", "warning", "error"] | None = None,
    limit: int = Query(50, ge=1, le=500),
    before_id: int | None = None,
) -> list[EventOut]:
    """Journal d'événements, du plus récent au plus ancien (`before_id` pour la page suivante)."""
    rows = await queries.list_events(db, level, limit, before_id)
    return [EventOut.model_validate(e) for e in rows]


@router.get("/requests", response_model=list[RequestOut])
async def requests(
    db: DbSession, _: SuperAdminUser, limit: int = Query(50, ge=1, le=500)
) -> list[RequestOut]:
    """Dernières requêtes au LLM, avec leurs mesures de performance."""
    return await queries.list_requests(db, limit)
