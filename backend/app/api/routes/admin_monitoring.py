"""Monitoring (superAdmin) : mesures en direct, tableau de bord, journal d'événements, requêtes LLM."""

from collections.abc import AsyncIterator
from typing import Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse

from app.api.deps import DbSession, SuperAdminUser
from app.api.sse import sse_event, sse_response
from app.schemas.monitoring import DashboardOut, EventOut, RangeKey, RequestOut
from app.services import monitoring_queries as queries
from app.services.live_monitoring import hub

router = APIRouter(prefix="/admin/monitoring", tags=["admin: monitoring"])


@router.get("/dashboard", response_model=DashboardOut)
async def dashboard(db: DbSession, _: SuperAdminUser, range: RangeKey = "24h") -> DashboardOut:
    """Santé globale, cartes de mesures avec leurs courbes, serveurs, modèles et verdict."""
    return await queries.dashboard(db, range)


@router.get("/live")
async def live(request: Request, _: SuperAdminUser) -> StreamingResponse:
    """Mesures en direct (toutes les 2 s) : processeur, mémoire, GPU, réseau, modèles chargés.

    Flux SSE : d'abord `history` (les 3 dernières minutes), puis un `reading` par mesure.
    """

    async def events() -> AsyncIterator[str]:
        async for item in hub.stream():
            if await request.is_disconnected():
                break
            yield ": maintien\n\n" if item is None else sse_event(item)

    return sse_response(events())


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
