"""Lecture du monitoring : tableau de bord (cartes, courbes, verdicts), journal, requêtes."""

import asyncio
import platform
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import psutil
from sqlalchemy import Float, and_, case, cast, func, null, select, text, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.llm import LLMModel, Provider
from app.models.monitoring import (
    EventLevel,
    LLMRequest,
    MonitoringEvent,
    ProviderSample,
    RequestStatus,
    SystemSample,
)
from app.models.user import User
from app.schemas.monitoring import (
    CheckOut,
    DashboardOut,
    HealthOut,
    LoadedModelOut,
    MetricOut,
    ModelFitOut,
    ProviderCardOut,
    RangeKey,
    RequestOut,
    ThresholdOut,
)
from app.services.capacity import compute_verdict, model_fit, worst
from app.services.metrics_catalog import METRICS, METRICS_BY_KEY, MetricDef, Status, thresholds_for
from app.services.monitoring import sample_values
from app.services.providers import probe

M = METRICS_BY_KEY

# Période affichée → (fenêtre, largeur d'un point du graphique)
RANGES: dict[str, tuple[timedelta, timedelta]] = {
    "15m": (timedelta(minutes=15), timedelta(seconds=10)),  # un point par relevé
    "24h": (timedelta(hours=24), timedelta(minutes=10)),
    "7d": (timedelta(days=7), timedelta(hours=1)),
    "30d": (timedelta(days=30), timedelta(hours=4)),
    "90d": (timedelta(days=90), timedelta(hours=12)),
}
ORIGIN = datetime(2000, 1, 1, tzinfo=UTC)  # même origine que date_bin() côté SQL


def bucket_start(moment: datetime, bucket: timedelta) -> datetime:
    return ORIGIN + ((moment - ORIGIN) // bucket) * bucket


def time_buckets(now: datetime, window: timedelta, bucket: timedelta) -> list[datetime]:
    """Tous les intervalles de la période, y compris ceux sans donnée (trous dans les courbes)."""
    current = bucket_start(now - window, bucket)
    buckets = []
    while current <= now:
        buckets.append(current)
        current += bucket
    return buckets


def _bucket_expr(column: Any, bucket: timedelta) -> Any:
    # SQL littéral (valeur entière issue de nos constantes) : le GROUP BY reste identique au SELECT.
    seconds = int(bucket.total_seconds())
    return func.date_bin(
        text(f"interval '{seconds} seconds'"), column, text("timestamptz '2000-01-01 00:00:00+00'")
    )


def _num(value: Any, digits: int = 2) -> float | None:
    return None if value is None else round(float(value), digits)


def _within_expr(expr: Any, metric: MetricDef, where: Any = None) -> Any:
    """% des valeurs dans les seuils (en deçà du seuil « Attention ») ; NULL sans seuil."""
    if metric.warning is None or metric.direction is None:
        return null()
    condition = expr < metric.warning if metric.direction == "above" else expr > metric.warning
    keep = and_(expr.isnot(None), true() if where is None else where)
    return func.avg(case((condition, 100.0), else_=0.0)).filter(keep)


def share_within(values: list[float], metric: MetricDef) -> float | None:
    """% des valeurs dans les seuils."""
    return sum(1 for v in values if metric.within(v)) * 100 / len(values) if values else None


# Expressions SQL des mesures « machine » (relevés système)
_S = SystemSample


def _pct(used: Any, total: Any) -> Any:
    return case((total > 0, cast(used, Float) * 100 / total), else_=None)


SYSTEM_EXPR: dict[str, Any] = {
    "cpu": _S.cpu_percent,
    "memory": _pct(_S.mem_used_bytes, _S.mem_total_bytes),
    "memory_pressure": _S.memory_pressure_percent,
    "swap_activity": _S.swap_out_bytes_per_s,
    "swap": _S.swap_used_bytes,
    "disk": _pct(_S.disk_used_bytes, _S.disk_total_bytes),
    "network": _S.net_rx_bytes_per_s + _S.net_tx_bytes_per_s,
    "gpu_util": _S.gpu_util_percent,
    "gpu_memory": _pct(_S.gpu_mem_used_bytes, _S.gpu_mem_total_bytes),
    "gpu_temp": _S.gpu_temp_c,
    "db_latency": _S.db_latency_ms,
}


def _metric_out(definition: MetricDef, **values: Any) -> MetricOut:
    return MetricOut(
        key=definition.key,
        section=definition.section,
        label=definition.label,
        unit=definition.unit,
        description=definition.description,
        direction=definition.direction,
        warning=definition.warning,
        critical=definition.critical,
        **values,
    )


# ---------------------------------------------------------------- mesures « machine »
async def _system_metrics(
    db: AsyncSession,
    since: datetime,
    bucket: timedelta,
    index: dict[datetime, int],
    catalog: dict[str, MetricDef],
    latest: SystemSample | None,
    fresh: bool,
) -> dict[str, MetricOut]:
    size = len(index)
    t = _bucket_expr(_S.created_at, bucket)

    # Une seule requête pour toutes les courbes…
    series: dict[str, list[float | None]] = {key: [None] * size for key in SYSTEM_EXPR}
    rows = await db.execute(
        select(t, *(func.avg(expr) for expr in SYSTEM_EXPR.values()))
        .where(_S.created_at >= since)
        .group_by(t)
    )
    for row in rows.all():
        if (i := index.get(row[0])) is not None:
            for key, value in zip(SYSTEM_EXPR, row[1:], strict=True):
                series[key][i] = _num(value)

    # … et une seule pour tous les résumés (moyenne, min, max, part du temps dans les seuils)
    columns: list[Any] = []
    for key, expr in SYSTEM_EXPR.items():
        columns += [func.avg(expr), func.max(expr), func.min(expr), _within_expr(expr, catalog[key])]
    summary = (await db.execute(select(*columns).where(_S.created_at >= since))).one()

    current = sample_values(latest) if latest is not None and fresh else {}
    # Mesures jugées sur la durée (ex : GPU, à 100 % pendant chaque réponse) : moyenne récente
    sustained: dict[str, float | None] = {}
    if latest is not None and fresh:
        for key in SYSTEM_EXPR:
            if window := catalog[key].sustain:
                sustained[key] = await db.scalar(
                    select(func.avg(SYSTEM_EXPR[key])).where(_S.created_at >= latest.created_at - window)
                )
    result = {}
    for i, key in enumerate(SYSTEM_EXPR):
        average, maximum, minimum, within = summary[i * 4 : i * 4 + 4]
        threshold = catalog[key]
        value = current.get(key)
        extreme = minimum if threshold.direction == "below" else maximum
        result[key] = _metric_out(
            threshold,
            available=average is not None,
            value=_num(value),
            value_kind="current",
            average=_num(average),
            extreme=_num(extreme),
            status=threshold.status(sustained[key] if key in sustained else value),
            within_pct=_num(within, 1),
            series=series[key],
        )
    return result


# ---------------------------------------------------------------- mesures « IA »
async def _llm_metrics(
    db: AsyncSession,
    since: datetime,
    bucket: timedelta,
    index: dict[datetime, int],
) -> dict[str, MetricOut]:
    size = len(index)
    t = _bucket_expr(LLMRequest.created_at, bucket)
    ok = LLMRequest.status == RequestStatus.OK
    is_error = LLMRequest.status == RequestStatus.ERROR

    requests, errors = [0] * size, [0] * size
    ttft_series: list[float | None] = [None] * size
    speed_series: list[float | None] = [None] * size
    rows = await db.execute(
        select(
            t,
            func.count(),
            func.count().filter(is_error),
            func.avg(LLMRequest.ttft_ms).filter(ok),
            func.avg(LLMRequest.tokens_per_second).filter(ok),
        )
        .where(LLMRequest.created_at >= since)
        .group_by(t)
    )
    for moment, count, error_count, ttft, speed in rows.all():
        if (i := index.get(moment)) is not None:
            requests[i], errors[i] = count, error_count
            ttft_series[i], speed_series[i] = _num(ttft), _num(speed)

    total, total_errors, ttft_avg, ttft_max, speed_avg, speed_min, ttft_in, speed_in = (
        await db.execute(
            select(
                func.count(),
                func.count().filter(is_error),
                func.avg(LLMRequest.ttft_ms).filter(ok),
                func.max(LLMRequest.ttft_ms).filter(ok),
                func.avg(LLMRequest.tokens_per_second).filter(ok),
                func.min(LLMRequest.tokens_per_second).filter(ok),
                _within_expr(LLMRequest.ttft_ms, M["ttft"], ok),
                _within_expr(LLMRequest.tokens_per_second, M["speed"], ok),
            ).where(LLMRequest.created_at >= since)
        )
    ).one()

    error_series: list[float | None] = [
        round(e * 100 / n, 1) if n else None for n, e in zip(requests, errors, strict=True)
    ]
    rated = [v for v in error_series if v is not None]
    error_rate = total_errors * 100 / total if total else None
    return {
        "ttft": _metric_out(
            M["ttft"], available=ttft_avg is not None, value=_num(ttft_avg), value_kind="average",
            average=_num(ttft_avg), extreme=_num(ttft_max),
            status=M["ttft"].status(_num(ttft_avg)), within_pct=_num(ttft_in, 1),
            series=ttft_series,
        ),
        "speed": _metric_out(
            M["speed"], available=speed_avg is not None, value=_num(speed_avg), value_kind="average",
            average=_num(speed_avg), extreme=_num(speed_min),
            status=M["speed"].status(_num(speed_avg)), within_pct=_num(speed_in, 1),
            series=speed_series,
        ),
        "errors": _metric_out(
            M["errors"], available=total > 0, value=_num(error_rate), value_kind="average",
            average=_num(error_rate), extreme=max(rated) if rated else None,
            status=M["errors"].status(error_rate), within_pct=_num(share_within(rated, M["errors"]), 1),
            series=error_series,
        ),
        "requests": _metric_out(
            M["requests"], available=total > 0, value=float(total), value_kind="total",
            average=None, extreme=float(max(requests)) if total else None,
            status="ok" if total else "unknown", within_pct=None,
            series=[float(n) for n in requests],
        ),
    }


# ---------------------------------------------------------------- serveurs de modèles
async def _provider_cards(
    db: AsyncSession,
    since: datetime,
    bucket: timedelta,
    index: dict[datetime, int],
) -> list[ProviderCardOut]:
    size = len(index)
    providers = (
        await db.scalars(
            select(Provider)
            .where(Provider.is_active.is_(True))
            .order_by(Provider.is_primary.desc(), Provider.id)
        )
    ).all()
    P = ProviderSample
    t = _bucket_expr(P.created_at, bucket)
    latency_series: dict[int, list[float | None]] = {p.id: [None] * size for p in providers}
    rows = await db.execute(
        select(t, P.provider_id, func.avg(P.latency_ms))
        .where(P.created_at >= since)
        .group_by(t, P.provider_id)
    )
    for moment, provider_id, latency in rows.all():
        if (i := index.get(moment)) is not None and provider_id in latency_series:
            latency_series[provider_id][i] = _num(latency)

    summaries = {
        row[0]: row[1:]
        for row in (
            await db.execute(
                select(
                    P.provider_id,
                    func.avg(case((P.online, 100.0), else_=0.0)),
                    func.avg(P.latency_ms),
                    func.max(P.latency_ms),
                )
                .where(P.created_at >= since)
                .group_by(P.provider_id)
            )
        ).all()
    }

    live = await asyncio.gather(*(probe(p) for p in providers))
    cards = []
    for provider, (health, loaded) in zip(providers, live, strict=True):
        availability, avg_latency, max_latency = summaries.get(provider.id, (None,) * 3)
        status: Status = "critical" if not health.online else M["provider_latency"].status(health.latency_ms)
        cards.append(ProviderCardOut(
            id=provider.id,
            name=provider.name,
            is_primary=provider.is_primary,
            online=health.online,
            error=health.error,
            latency_ms=_num(health.latency_ms),
            status=status,
            availability_pct=_num(availability, 1),
            average_latency_ms=_num(avg_latency),
            max_latency_ms=_num(max_latency),
            loaded_models=[LoadedModelOut(tag=m.tag) for m in loaded],
            latency_series=latency_series[provider.id],
        ))
    return cards


# ---------------------------------------------------------------- adéquation des modèles
async def _model_fits(
    db: AsyncSession,
    since: datetime,
    providers: list[ProviderCardOut],
) -> list[ModelFitOut]:
    names = {p.id: p.name for p in providers}
    entries: dict[tuple[int, str], dict[str, Any]] = {}

    ok = LLMRequest.status == RequestStatus.OK
    usage = await db.execute(
        select(
            LLMRequest.provider_id,
            LLMRequest.model_tag,
            func.count(),
            func.count().filter(LLMRequest.status == RequestStatus.ERROR),
            func.avg(LLMRequest.tokens_per_second).filter(ok),
            func.avg(LLMRequest.ttft_ms).filter(ok),
        )
        .where(LLMRequest.created_at >= since, LLMRequest.provider_id.isnot(None))
        .group_by(LLMRequest.provider_id, LLMRequest.model_tag)
    )
    for provider_id, tag, count, errors, tps, ttft in usage.all():
        if provider_id in names:
            entries.setdefault((provider_id, tag), {}).update(
                requests=count, errors=errors, tps=tps, ttft=ttft
            )

    # Modèles de chat activés sur le serveur principal, même s'ils n'ont pas encore servi
    primary = next((p for p in providers if p.is_primary), None)
    declared = (await db.scalars(select(LLMModel).where(LLMModel.is_enabled.is_(True)))).all()
    display = {(m.provider_id, m.tag): m.display_name for m in declared}
    if primary:
        for m in declared:
            if m.provider_id == primary.id and m.category != "embedding":
                entries.setdefault((m.provider_id, m.tag), {})

    fits = []
    for (provider_id, tag), data in entries.items():
        status, verdict, reasons = model_fit(_num(data.get("tps")))
        fits.append(ModelFitOut(
            provider_id=provider_id,
            provider_name=names[provider_id],
            tag=tag,
            display_name=display.get((provider_id, tag)),
            requests=data.get("requests", 0),
            errors=data.get("errors", 0),
            avg_tokens_per_second=_num(data.get("tps")),
            avg_ttft_ms=_num(data.get("ttft")),
            status=status,
            verdict=verdict,
            reasons=reasons,
        ))
    order = {"critical": 0, "warning": 1, "ok": 2, "unknown": 3}
    fits.sort(key=lambda f: (order[f.status], -f.requests, f.tag))
    return fits


# ---------------------------------------------------------------- tableau de bord
async def dashboard(db: AsyncSession, range_key: RangeKey) -> DashboardOut:
    settings = get_settings()
    now = datetime.now(UTC)
    window, bucket = RANGES[range_key]
    buckets = time_buckets(now, window, bucket)
    since = buckets[0]
    index = {b: i for i, b in enumerate(buckets)}

    latest = await db.scalar(select(SystemSample).order_by(SystemSample.id.desc()).limit(1))
    stale_after = timedelta(seconds=max(settings.monitoring_interval_seconds * 3, 60))
    worker_alive = latest is not None and now - latest.created_at < stale_after
    # Le dernier relevé vient-il du Mac lui-même (agent de mesure) ?
    host_measured = bool(worker_alive and latest is not None and latest.machine_label)
    first_sample = await db.scalar(select(func.min(SystemSample.created_at)))  # ancienneté de l'historique
    data_hours = (now - first_sample).total_seconds() / 3600 if first_sample else 0.0

    metrics = await _system_metrics(
        db, since, bucket, index, thresholds_for(host_measured), latest, worker_alive
    )
    metrics.update(await _llm_metrics(db, since, bucket, index))
    providers = await _provider_cards(db, since, bucket, index)
    models = await _model_fits(db, since, providers)

    release = platform.release().lower()
    is_docker_desktop = "linuxkit" in release
    primary = next((p for p in providers if p.is_primary), None)

    # --- Santé globale : chaque vérification compte pour une « mesure au vert »
    checks: list[CheckOut] = [
        CheckOut(key="api", label="API", status="ok", detail="En service"),
        CheckOut(
            key="worker",
            label="Worker",
            status="ok" if worker_alive else "critical",
            detail="Relevés à jour" if worker_alive else "Aucun relevé récent : le worker est arrêté ?",
        ),
    ]
    if primary:
        checks.append(CheckOut(
            key="primary",
            label=primary.name,
            status=primary.status,
            detail="En ligne" if primary.online else "Injoignable : Jarvis ne peut pas répondre",
        ))
    judged = [(m.key, m.label, m) for m in metrics.values()]
    # Le bandeau décrit l'état ACTUEL : une moyenne sur la période (délai, vitesse, erreurs)
    # remonte au plus en « Attention », jamais en « problème en cours ».
    current: list[Status] = [c.status for c in checks]
    period: list[Status] = []
    for key, label, m in judged:
        if m.direction is not None and m.available and m.status != "unknown":
            checks.append(CheckOut(key=key, label=label, status=m.status, detail=m.description))
            (period if m.value_kind == "average" else current).append(m.status)
    period_worst = worst(period)
    overall = worst([*current, "warning" if period_worst == "critical" else period_worst])
    incidents = await db.scalar(
        select(func.count())
        .select_from(MonitoringEvent)
        .where(
            MonitoringEvent.created_at >= since,
            MonitoringEvent.level.in_((EventLevel.WARNING, EventLevel.ERROR)),
        )
    )
    health = HealthOut(
        status=overall,
        headline={
            "ok": "Tout fonctionne normalement",
            "warning": "Certains points demandent de l'attention",
            "critical": "Un problème est en cours",
            "unknown": "État inconnu",
        }[overall],
        checks_ok=sum(1 for c in checks if c.status == "ok"),
        checks_total=len(checks),
        availability_pct=primary.availability_pct if primary else None,
        incidents=incidents or 0,
        checks=checks,
    )

    ordered = [metrics[m.key] for m in METRICS if m.key in metrics]
    return DashboardOut(
        generated_at=now,
        range=range_key,
        interval_seconds=settings.monitoring_interval_seconds,
        timestamps=buckets,
        machine_label=(latest.machine_label if host_measured and latest else None)
        or ("Machine virtuelle de Docker Desktop" if is_docker_desktop else "Serveur"),
        is_docker_desktop=is_docker_desktop,
        host_measured=host_measured,
        cpu_count=(latest.cpu_count if host_measured and latest else None) or psutil.cpu_count() or 0,
        health=health,
        metrics=ordered,
        providers=providers,
        provider_latency=ThresholdOut(
            warning=M["provider_latency"].warning,
            critical=M["provider_latency"].critical,
        ),
        models=models,
        verdict=compute_verdict(metrics, models, is_docker_desktop and not host_measured, data_hours),
    )


# ---------------------------------------------------------------- listes détaillées
async def list_events(
    db: AsyncSession, level: str | None, limit: int, before_id: int | None
) -> Sequence[MonitoringEvent]:
    query = select(MonitoringEvent).order_by(MonitoringEvent.id.desc()).limit(limit)
    if level:
        query = query.where(MonitoringEvent.level == level)
    if before_id:
        query = query.where(MonitoringEvent.id < before_id)
    return (await db.scalars(query)).all()


async def list_requests(db: AsyncSession, limit: int) -> list[RequestOut]:
    rows = await db.execute(
        select(LLMRequest, User.email)
        .outerjoin(User, LLMRequest.user_id == User.id)
        .order_by(LLMRequest.id.desc())
        .limit(limit)
    )
    return [
        RequestOut(
            id=r.id,
            created_at=r.created_at,
            user_email=email,
            model_tag=r.model_tag,
            provider_name=r.provider_name,
            status=r.status,
            prompt_tokens=r.prompt_tokens,
            completion_tokens=r.completion_tokens,
            ttft_ms=_num(r.ttft_ms),
            duration_ms=round(r.duration_ms, 1),
            tokens_per_second=_num(r.tokens_per_second),
            error=r.error,
        )
        for r, email in rows.all()
    ]

