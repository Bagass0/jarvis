"""Monitoring (superAdmin) : tableau de bord, seuils, journal d'événements, requêtes LLM."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Response, status

from app.api.deps import DbSession, SuperAdminUser
from app.models.monitoring import MonitoringThreshold
from app.schemas.monitoring import DashboardOut, EventOut, RangeKey, RequestOut, ThresholdIn
from app.services import monitoring_queries as queries
from app.services.metrics_catalog import METRICS_BY_KEY

router = APIRouter(prefix="/admin/monitoring", tags=["admin: monitoring"])


@router.get("/dashboard", response_model=DashboardOut)
async def dashboard(db: DbSession, _: SuperAdminUser, range: RangeKey = "24h") -> DashboardOut:
    """Santé globale, cartes de mesures avec leurs courbes, serveurs, modèles et verdict."""
    return await queries.dashboard(db, range)


@router.put("/thresholds/{key}", status_code=status.HTTP_204_NO_CONTENT)
async def set_threshold(key: str, payload: ThresholdIn, db: DbSession, _: SuperAdminUser) -> Response:
    """Règle les seuils « Attention » / « Critique » d'une mesure (points de surveillance)."""
    metric = METRICS_BY_KEY.get(key)
    if metric is None or metric.direction is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cette mesure n'a pas de seuils.")
    w, c = payload.warning, payload.critical
    if w is not None and c is not None:
        if metric.direction == "above" and w >= c:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Le seuil critique doit être au-dessus du seuil d'attention.")
        if metric.direction == "below" and w <= c:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Le seuil critique doit être en dessous du seuil d'attention.")
    if metric.unit == "percent" and any(v is not None and not 0 <= v <= 100 for v in (w, c)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Un pourcentage doit être entre 0 et 100.")
    threshold = await db.get(MonitoringThreshold, key)
    if threshold is None:
        db.add(MonitoringThreshold(key=key, warning=w, critical=c))
    else:
        threshold.warning, threshold.critical = w, c
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/thresholds/{key}", status_code=status.HTTP_204_NO_CONTENT)
async def reset_threshold(key: str, db: DbSession, _: SuperAdminUser) -> Response:
    """Revient aux seuils par défaut."""
    threshold = await db.get(MonitoringThreshold, key)
    if threshold is not None:
        await db.delete(threshold)
        await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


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
