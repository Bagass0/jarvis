"""Lecture du monitoring : tableau de bord (cartes, courbes, verdicts), journal, requêtes."""

import asyncio
import platform
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import psutil
from sqlalchemy import Float, case, cast, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.llm.provider import ProviderError
from app.llm.registry import get_llm_provider
from app.models.llm import LLMModel, Provider, ProviderConfigKey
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
    GpuServerOut,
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
from app.services.metrics_catalog import METRICS, METRICS_BY_KEY, Status, Thresholds, load_thresholds
from app.services.monitoring import sample_values

API_STARTED_AT = datetime.now(UTC)

# Période affichée → (fenêtre, largeur d'un point du graphique)
RANGES: dict[str, tuple[timedelta, timedelta]] = {
    "15m": (timedelta(minutes=15), timedelta(seconds=10)),  # temps réel : un point par relevé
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


def _within_expr(expr: Any, thresholds: Thresholds) -> Any | None:
    """1 si la valeur est dans les seuils (en deçà du seuil « Attention »), sinon 0."""
    if thresholds.warning is None or thresholds.direction is None:
        return None
    condition = expr < thresholds.warning if thresholds.direction == "above" else expr > thresholds.warning
    return func.avg(case((condition, 100.0), else_=0.0)).filter(expr.isnot(None))


# Expressions SQL des mesures « machine » (relevés système)
_S = SystemSample


def _pct(used: Any, total: Any) -> Any:
    return case((total > 0, cast(used, Float) * 100 / total), else_=None)


SYSTEM_EXPR: dict[str, Any] = {
    "cpu": _S.cpu_percent,
    "memory": _pct(_S.mem_used_bytes, _S.mem_total_bytes),
    "swap": _pct(_S.swap_used_bytes, _S.swap_total_bytes),
    "disk": _pct(_S.disk_used_bytes, _S.disk_total_bytes),
    "network": _S.net_rx_bytes_per_s + _S.net_tx_bytes_per_s,
    "gpu_util": _S.gpu_util_percent,
    "gpu_memory": _pct(_S.gpu_mem_used_bytes, _S.gpu_mem_total_bytes),
    "gpu_temp": _S.gpu_temp_c,
    "db_latency": _S.db_latency_ms,
}


def _metric_out(key: str, thresholds: Thresholds, **values: Any) -> MetricOut:
    definition = METRICS_BY_KEY[key]
    return MetricOut(
        key=key,
        section=definition.section,
        label=definition.label,
        unit=definition.unit,
        description=definition.description,
        direction=definition.direction,
        warning=thresholds.warning,
        critical=thresholds.critical,
        default_warning=definition.warning,
        default_critical=definition.critical,
        **values,
    )


# ---------------------------------------------------------------- mesures « machine »
async def _system_metrics(
    db: AsyncSession,
    since: datetime,
    bucket: timedelta,
    index: dict[datetime, int],
    thresholds: dict[str, Thresholds],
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
        within = _within_expr(expr, thresholds[key])
        columns += [func.avg(expr), func.max(expr), func.min(expr),
                    within if within is not None else text("NULL")]
    summary = (await db.execute(select(*columns).where(_S.created_at >= since))).one()

    current = sample_values(latest) if latest is not None and fresh else {}
    result = {}
    for i, key in enumerate(SYSTEM_EXPR):
        average, maximum, minimum, within = summary[i * 4 : i * 4 + 4]
        threshold = thresholds[key]
        value = current.get(key)
        extreme = minimum if threshold.direction == "below" else maximum
        result[key] = _metric_out(
            key,
            threshold,
            available=average is not None,
            value=_num(value),
            value_kind="current",
            average=_num(average),
            extreme=_num(extreme),
            status=threshold.status(value),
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
    thresholds: dict[str, Thresholds],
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

    ttft_within = _within_expr(LLMRequest.ttft_ms, thresholds["ttft"])
    speed_within = _within_expr(LLMRequest.tokens_per_second, thresholds["speed"])
    total, total_errors, ttft_avg, ttft_max, speed_avg, speed_min, ttft_in, speed_in = (
        await db.execute(
            select(
                func.count(),
                func.count().filter(is_error),
                func.avg(LLMRequest.ttft_ms).filter(ok),
                func.max(LLMRequest.ttft_ms).filter(ok),
                func.avg(LLMRequest.tokens_per_second).filter(ok),
                func.min(LLMRequest.tokens_per_second).filter(ok),
                ttft_within.filter(ok) if ttft_within is not None else text("NULL"),
                speed_within.filter(ok) if speed_within is not None else text("NULL"),
            ).where(LLMRequest.created_at >= since)
        )
    ).one()

    error_series: list[float | None] = [
        round(e * 100 / n, 1) if n else None for n, e in zip(requests, errors, strict=True)
    ]
    rated = [v for v in error_series if v is not None]
    error_rate = total_errors * 100 / total if total else None
    errors_thr = thresholds["errors"]
    errors_within = (
        sum(1 for v in rated if errors_thr.within(v)) * 100 / len(rated) if rated else None
    )

    def build(key: str, **values: Any) -> MetricOut:
        return _metric_out(key, thresholds[key], **values)

    return {
        "ttft": build(
            "ttft", available=ttft_avg is not None, value=_num(ttft_avg), value_kind="average",
            average=_num(ttft_avg), extreme=_num(ttft_max),
            status=thresholds["ttft"].status(_num(ttft_avg)), within_pct=_num(ttft_in, 1),
            series=ttft_series,
        ),
        "speed": build(
            "speed", available=speed_avg is not None, value=_num(speed_avg), value_kind="average",
            average=_num(speed_avg), extreme=_num(speed_min),
            status=thresholds["speed"].status(_num(speed_avg)), within_pct=_num(speed_in, 1),
            series=speed_series,
        ),
        "errors": build(
            "errors", available=total > 0, value=_num(error_rate), value_kind="average",
            average=_num(error_rate), extreme=max(rated) if rated else None,
            status=errors_thr.status(error_rate), within_pct=_num(errors_within, 1),
            series=error_series,
        ),
        "requests": build(
            "requests", available=total > 0, value=float(total), value_kind="total",
            average=None, extreme=float(max(requests)) if total else None,
            status="ok" if total else "unknown", within_pct=None,
            series=[float(n) for n in requests],
        ),
    }


# ---------------------------------------------------------------- serveurs Ollama
async def _live(provider: Provider) -> tuple[Provider, Any, list[Any]]:
    client = get_llm_provider(provider)
    health = await client.health()
    loaded: list[Any] = []
    if health.online:
        try:
            loaded = await client.running_models()
        except ProviderError:
            pass
    return provider, health, loaded


async def _provider_cards(
    db: AsyncSession,
    since: datetime,
    bucket: timedelta,
    index: dict[datetime, int],
    latency_thr: Thresholds,
) -> tuple[list[ProviderCardOut], dict[int, bool | None]]:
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
    memory_series: dict[int, list[float | None]] = {p.id: [None] * size for p in providers}
    rows = await db.execute(
        select(t, P.provider_id, func.avg(P.latency_ms), func.avg(P.ram_bytes))
        .where(P.created_at >= since)
        .group_by(t, P.provider_id)
    )
    for moment, provider_id, latency, ram in rows.all():
        if (i := index.get(moment)) is not None and provider_id in latency_series:
            latency_series[provider_id][i] = _num(latency)
            memory_series[provider_id][i] = _num(ram, 0)

    within = _within_expr(P.latency_ms, latency_thr)
    summaries = {
        row[0]: row[1:]
        for row in (
            await db.execute(
                select(
                    P.provider_id,
                    func.avg(case((P.online, 100.0), else_=0.0)),
                    func.avg(P.latency_ms),
                    func.max(P.latency_ms),
                    within if within is not None else text("NULL"),
                    func.max(P.vram_bytes),
                    func.max(P.ram_bytes),
                )
                .where(P.created_at >= since)
                .group_by(P.provider_id)
            )
        ).all()
    }

    live = await asyncio.gather(*(_live(p) for p in providers))
    cards, has_gpu = [], {}
    for provider, health, loaded in live:
        availability, avg_latency, max_latency, latency_in, max_vram, max_ram = summaries.get(
            provider.id, (None,) * 6
        )
        gpu = None if not max_ram else bool(max_vram and max_vram > 0)
        has_gpu[provider.id] = gpu
        status: Status = "critical" if not health.online else latency_thr.status(health.latency_ms)
        cards.append(ProviderCardOut(
            id=provider.id,
            name=provider.name,
            is_primary=provider.is_primary,
            online=health.online,
            version=health.version,
            error=health.error,
            latency_ms=_num(health.latency_ms),
            status=status,
            availability_pct=_num(availability, 1),
            average_latency_ms=_num(avg_latency),
            max_latency_ms=_num(max_latency),
            within_pct=_num(latency_in, 1),
            has_gpu=gpu,
            loaded_models=[
                LoadedModelOut(tag=m.tag, size_bytes=m.size_bytes, vram_bytes=m.vram_bytes)
                for m in loaded
            ],
            latency_series=latency_series[provider.id],
            memory_series=memory_series[provider.id],
        ))
    return cards, has_gpu


# ---------------------------------------------------------------- GPU (vu par Ollama)
async def _gpu_servers(
    db: AsyncSession,
    now: datetime,
    since: datetime,
    bucket: timedelta,
    index: dict[datetime, int],
    providers: list[ProviderCardOut],
    thresholds: dict[str, Thresholds],
) -> list[GpuServerOut]:
    """Activité estimée et mémoire GPU des serveurs dont les modèles tournent sur un GPU.

    Fonctionne pour tout GPU, y compris celui d'un Mac : seules des données d'Ollama sont utilisées
    (mémoire GPU des modèles chargés, durée des générations).
    """
    P = ProviderSample
    gpu_ids = set(
        (
            await db.scalars(
                select(P.provider_id)
                .where(P.vram_bytes > 0, P.created_at >= now - timedelta(days=7))
                .distinct()
            )
        ).all()
    )
    servers = [p for p in providers if p.id in gpu_ids or p.has_gpu]
    if not servers:
        return []
    ids = [p.id for p in servers]
    size = len(index)

    # Mémoire GPU occupée (moyenne par intervalle). Un intervalle sans relevé reste vide (trou).
    vram: dict[int, list[float | None]] = {pid: [None] * size for pid in ids}
    t = _bucket_expr(P.created_at, bucket)
    for moment, pid, value in (
        await db.execute(
            select(t, P.provider_id, func.avg(P.vram_bytes))
            .where(P.created_at >= since, P.provider_id.in_(ids))
            .group_by(t, P.provider_id)
        )
    ).all():
        if (i := index.get(moment)) is not None:
            vram[pid][i] = _num(value, 0)
    vram_summary = {
        pid: (average, maximum)
        for pid, average, maximum in (
            await db.execute(
                select(P.provider_id, func.avg(P.vram_bytes), func.max(P.vram_bytes))
                .where(P.created_at >= since, P.provider_id.in_(ids))
                .group_by(P.provider_id)
            )
        ).all()
    }

    # Activité : somme des durées de génération / durée de l'intervalle (plafonnée à 100 %)
    busy: dict[int, list[float]] = {pid: [0.0] * size for pid in ids}
    bucket_ms = bucket.total_seconds() * 1000
    t = _bucket_expr(LLMRequest.created_at, bucket)
    for moment, pid, total in (
        await db.execute(
            select(t, LLMRequest.provider_id, func.sum(LLMRequest.duration_ms))
            .where(LLMRequest.created_at >= since, LLMRequest.provider_id.in_(ids))
            .group_by(t, LLMRequest.provider_id)
        )
    ).all():
        if (i := index.get(moment)) is not None:
            busy[pid][i] = min(100.0, float(total) / bucket_ms * 100)

    activity_thr = thresholds["gpu_activity"]
    result = []
    for p in servers:
        activity = [
            None if vram[p.id][i] is None else round(busy[p.id][i], 1) for i in range(size)
        ]
        values = [v for v in activity if v is not None]
        average = sum(values) / len(values) if values else None
        within = (
            sum(1 for v in values if activity_thr.within(v)) * 100 / len(values) if values else None
        )
        avg_vram, max_vram = vram_summary.get(p.id, (None, None))
        current_vram = float(sum(m.vram_bytes for m in p.loaded_models)) if p.online else None
        result.append(GpuServerOut(
            provider_id=p.id,
            provider_name=p.name,
            is_primary=p.is_primary,
            metrics=[
                _metric_out(
                    "gpu_activity", activity_thr, available=bool(values), value=_num(average, 1),
                    value_kind="average", average=_num(average, 1),
                    extreme=max(values) if values else None, status=activity_thr.status(average),
                    within_pct=_num(within, 1), series=activity,
                ),
                _metric_out(
                    "gpu_vram", thresholds["gpu_vram"], available=avg_vram is not None,
                    value=current_vram, value_kind="current", average=_num(avg_vram, 0),
                    extreme=_num(max_vram, 0), status="ok" if avg_vram is not None else "unknown",
                    within_pct=None, series=vram[p.id],
                ),
            ],
        ))
    return result


# ---------------------------------------------------------------- adéquation des modèles
_LOADED_MODELS_SQL = text("""
    SELECT s.provider_id,
           m->>'tag' AS tag,
           max((m->>'size_bytes')::bigint) AS size_bytes,
           avg(CASE WHEN (m->>'size_bytes')::float > 0
                    THEN (m->>'vram_bytes')::float / (m->>'size_bytes')::float END) AS gpu_share
    FROM monitoring_provider_samples s, jsonb_array_elements(s.loaded_models) m
    WHERE s.created_at >= :since
    GROUP BY s.provider_id, m->>'tag'
""")


async def _model_fits(
    db: AsyncSession,
    since: datetime,
    providers: list[ProviderCardOut],
    has_gpu: dict[int, bool | None],
    speed_thr: Thresholds,
) -> list[ModelFitOut]:
    names = {p.id: p.name for p in providers}
    entries: dict[tuple[int, str], dict[str, Any]] = {}

    for provider_id, tag, size, share in (await db.execute(_LOADED_MODELS_SQL, {"since": since})).all():
        if provider_id in names:
            entries[(provider_id, tag)] = {"size": size, "share": share}

    ok = LLMRequest.status == RequestStatus.OK
    usage = await db.execute(
        select(
            LLMRequest.provider_id,
            LLMRequest.model_tag,
            func.count(),
            func.count().filter(LLMRequest.status == RequestStatus.ERROR),
            func.avg(LLMRequest.tokens_per_second).filter(ok),
            func.avg(LLMRequest.ttft_ms).filter(ok),
            func.avg(LLMRequest.load_ms).filter(ok),
        )
        .where(LLMRequest.created_at >= since, LLMRequest.provider_id.isnot(None))
        .group_by(LLMRequest.provider_id, LLMRequest.model_tag)
    )
    for provider_id, tag, count, errors, tps, ttft, load in usage.all():
        if provider_id in names:
            entries.setdefault((provider_id, tag), {}).update(
                requests=count, errors=errors, tps=tps, ttft=ttft, load=load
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
        share = data.get("share")
        status, verdict, reasons = model_fit(
            None if share is None else float(share),
            has_gpu.get(provider_id),
            _num(data.get("tps")),
            speed_thr,
        )
        fits.append(ModelFitOut(
            provider_id=provider_id,
            provider_name=names[provider_id],
            tag=tag,
            display_name=display.get((provider_id, tag)),
            size_bytes=data.get("size"),
            gpu_share=_num(share, 3),
            requests=data.get("requests", 0),
            errors=data.get("errors", 0),
            avg_tokens_per_second=_num(data.get("tps")),
            avg_ttft_ms=_num(data.get("ttft")),
            avg_load_ms=_num(data.get("load")),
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
    thresholds = await load_thresholds(db)

    latest = await db.scalar(select(SystemSample).order_by(SystemSample.id.desc()).limit(1))
    stale_after = timedelta(seconds=max(settings.monitoring_interval_seconds * 3, 60))
    worker_alive = latest is not None and now - latest.created_at < stale_after
    first_sample = await db.scalar(select(func.min(SystemSample.created_at)))  # ancienneté de l'historique
    data_hours = (now - first_sample).total_seconds() / 3600 if first_sample else 0.0

    metrics = await _system_metrics(db, since, bucket, index, thresholds, latest, worker_alive)
    metrics.update(await _llm_metrics(db, since, bucket, index, thresholds))
    providers, has_gpu = await _provider_cards(db, since, bucket, index, thresholds["ollama_latency"])
    models = await _model_fits(db, since, providers, has_gpu, thresholds["speed"])
    gpu_servers = await _gpu_servers(db, now, since, bucket, index, providers, thresholds)

    release = platform.release().lower()
    is_docker_desktop = "linuxkit" in release
    primary = next((p for p in providers if p.is_primary), None)
    primary_provider = await db.get(Provider, primary.id) if primary else None
    primary_is_cpu_docker = bool(
        is_docker_desktop
        and primary_provider is not None
        and primary_provider.config_key == ProviderConfigKey.DOCKER
    )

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
    gpu_activity = [
        (server.provider_name, server.metrics[0]) for server in gpu_servers if server.metrics[0].available
    ]
    for server_name, metric in gpu_activity:
        checks.append(CheckOut(
            key=f"gpu_activity_{server_name}", label=f"Activité du GPU ({server_name})",
            status=metric.status, detail=metric.description,
        ))
    for metric in metrics.values():
        if metric.direction is not None and metric.available and metric.status != "unknown":
            checks.append(CheckOut(
                key=metric.key, label=metric.label, status=metric.status, detail=metric.description
            ))
    # Le bandeau décrit l'état ACTUEL : une moyenne sur la période (délai, vitesse, erreurs,
    # activité du GPU) remonte au plus en « Attention », jamais en « problème en cours ».
    period_keys = {"ttft", "speed", "errors"}
    live = [c.status for c in checks if c.key not in period_keys and not c.key.startswith("gpu_activity_")]
    period = [c.status for c in checks if c.key in period_keys or c.key.startswith("gpu_activity_")]
    period_worst = worst(period)
    overall = worst([*live, "warning" if period_worst == "critical" else period_worst])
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
        bucket_seconds=int(bucket.total_seconds()),
        timestamps=buckets,
        machine_label="Machine virtuelle de Docker Desktop" if is_docker_desktop else "Serveur",
        is_docker_desktop=is_docker_desktop,
        cpu_count=psutil.cpu_count() or 0,
        health=health,
        metrics=ordered,
        providers=providers,
        provider_latency=ThresholdOut(
            key="ollama_latency",
            warning=thresholds["ollama_latency"].warning,
            critical=thresholds["ollama_latency"].critical,
            default_warning=METRICS_BY_KEY["ollama_latency"].warning,
            default_critical=METRICS_BY_KEY["ollama_latency"].critical,
        ),
        gpu_servers=gpu_servers,
        models=models,
        verdict=compute_verdict(
            metrics, models, primary_is_cpu_docker, is_docker_desktop, data_hours, gpu_activity,
            avg_load_ms=await db.scalar(
                select(func.avg(LLMRequest.load_ms)).where(
                    LLMRequest.created_at >= since, LLMRequest.status == RequestStatus.OK
                )
            ),
        ),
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

