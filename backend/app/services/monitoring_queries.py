"""Lecture du monitoring : état actuel, résumé et séries temporelles pour les graphiques."""

import asyncio
import platform
import time
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import psutil
from sqlalchemy import Float, case, cast, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.llm.provider import ProviderError
from app.llm.registry import get_llm_provider
from app.models.job import Job, JobStatus
from app.models.llm import Provider
from app.models.monitoring import (
    LLMRequest,
    MonitoringEvent,
    ProviderSample,
    RequestStatus,
    SystemSample,
)
from app.models.user import User
from app.schemas.monitoring import (
    EventOut,
    HistoryOut,
    LoadedModelOut,
    MachineOut,
    ModelUsageOut,
    OverviewOut,
    ProviderLiveOut,
    ProviderSeriesOut,
    RangeKey,
    RequestOut,
    ServiceOut,
    UsageSummaryOut,
)

API_STARTED_AT = datetime.now(UTC)

# Période affichée → (fenêtre, largeur d'un point du graphique)
RANGES: dict[str, tuple[timedelta, timedelta]] = {
    "1h": (timedelta(hours=1), timedelta(minutes=1)),
    "24h": (timedelta(hours=24), timedelta(minutes=15)),
    "7d": (timedelta(days=7), timedelta(hours=2)),
    "30d": (timedelta(days=30), timedelta(hours=6)),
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


def _num(value: Any) -> float | None:
    return None if value is None else round(float(value), 2)


# ---------------------------------------------------------------- état actuel
async def _live_provider(provider: Provider) -> tuple[Provider, Any, list[Any]]:
    client = get_llm_provider(provider)
    health = await client.health()
    loaded: list[Any] = []
    if health.online:
        try:
            loaded = await client.running_models()
        except ProviderError:
            pass
    return provider, health, loaded


async def _usage_summary(db: AsyncSession, since: datetime) -> UsageSummaryOut:
    ok = LLMRequest.status == RequestStatus.OK
    totals = (
        await db.execute(
            select(
                func.count(),
                func.count().filter(LLMRequest.status == RequestStatus.ERROR),
                func.count().filter(LLMRequest.status == RequestStatus.CANCELLED),
                func.avg(LLMRequest.tokens_per_second).filter(ok),
                func.avg(LLMRequest.ttft_ms).filter(ok),
                func.avg(LLMRequest.duration_ms).filter(ok),
            ).where(LLMRequest.created_at >= since)
        )
    ).one()
    by_model = (
        await db.execute(
            select(
                LLMRequest.model_tag,
                LLMRequest.provider_name,
                func.count(),
                func.count().filter(LLMRequest.status == RequestStatus.ERROR),
                func.avg(LLMRequest.tokens_per_second).filter(ok),
                func.avg(LLMRequest.ttft_ms).filter(ok),
            )
            .where(LLMRequest.created_at >= since)
            .group_by(LLMRequest.model_tag, LLMRequest.provider_name)
            .order_by(func.count().desc())
        )
    ).all()
    return UsageSummaryOut(
        requests=totals[0],
        errors=totals[1],
        cancelled=totals[2],
        avg_tokens_per_second=_num(totals[3]),
        avg_ttft_ms=_num(totals[4]),
        avg_duration_ms=_num(totals[5]),
        by_model=[
            ModelUsageOut(
                model_tag=row[0],
                provider_name=row[1],
                requests=row[2],
                errors=row[3],
                avg_tokens_per_second=_num(row[4]),
                avg_ttft_ms=_num(row[5]),
            )
            for row in by_model
        ],
    )


async def overview(db: AsyncSession, range_key: RangeKey) -> OverviewOut:
    settings = get_settings()
    now = datetime.now(UTC)
    window, _ = RANGES[range_key]
    since = now - window

    # Base de données : temps de réponse et taille
    start = time.perf_counter()
    db_size = await db.scalar(text("SELECT pg_database_size(current_database())"))
    db_latency = (time.perf_counter() - start) * 1000

    # Worker : son dernier relevé sert de signe de vie
    last_sample = await db.scalar(select(SystemSample).order_by(SystemSample.id.desc()).limit(1))
    jobs = dict((await db.execute(select(Job.status, func.count()).group_by(Job.status))).all())
    worker_alive = last_sample is not None and now - last_sample.created_at < timedelta(
        seconds=settings.monitoring_interval_seconds * 3
    )
    running, queued = jobs.get(JobStatus.RUNNING, 0), jobs.get(JobStatus.QUEUED, 0)

    services = [
        ServiceOut(key="api", name="API", status="ok", detail="En service", since=API_STARTED_AT),
        ServiceOut(
            key="database",
            name="Base de données",
            status="ok" if db_latency < 200 else "warning",
            detail="PostgreSQL + pgvector",
            latency_ms=round(db_latency, 1),
        ),
        ServiceOut(
            key="worker",
            name="Worker",
            status="ok" if worker_alive else "down",
            detail=(
                f"{running} tâche(s) en cours, {queued} en attente"
                if worker_alive
                else "Aucun relevé récent : le worker est arrêté ?"
            ),
            since=last_sample.created_at if last_sample else None,
        ),
    ]

    # Serveurs Ollama : état en direct + disponibilité sur la période
    providers = (
        await db.scalars(
            select(Provider)
            .where(Provider.is_active.is_(True))
            .order_by(Provider.is_primary.desc(), Provider.id)
        )
    ).all()
    availability = dict(
        (
            await db.execute(
                select(
                    ProviderSample.provider_id,
                    func.avg(case((ProviderSample.online, 100.0), else_=0.0)),
                )
                .where(ProviderSample.created_at >= since)
                .group_by(ProviderSample.provider_id)
            )
        ).all()
    )
    live = await asyncio.gather(*(_live_provider(p) for p in providers))
    provider_out = [
        ProviderLiveOut(
            id=p.id,
            name=p.name,
            is_primary=p.is_primary,
            online=health.online,
            version=health.version,
            error=health.error,
            latency_ms=_num(health.latency_ms),
            loaded_models=[
                LoadedModelOut(tag=m.tag, size_bytes=m.size_bytes, vram_bytes=m.vram_bytes)
                for m in loaded
            ],
            availability_pct=_num(availability.get(p.id)),
        )
        for p, health, loaded in live
    ]

    machine = None
    if last_sample is not None:
        release = platform.release().lower()
        is_docker_desktop = "linuxkit" in release
        machine = MachineOut(
            label="Machine virtuelle de Docker Desktop" if is_docker_desktop else "Serveur",
            is_docker_desktop=is_docker_desktop,
            cpu_count=psutil.cpu_count() or 0,
            cpu_percent=last_sample.cpu_percent,
            mem_used_bytes=last_sample.mem_used_bytes,
            mem_total_bytes=last_sample.mem_total_bytes,
            disk_used_bytes=last_sample.disk_used_bytes,
            disk_total_bytes=last_sample.disk_total_bytes,
            sampled_at=last_sample.created_at,
        )

    events = await db.scalars(
        select(MonitoringEvent).order_by(MonitoringEvent.id.desc()).limit(8)
    )
    return OverviewOut(
        generated_at=now,
        range=range_key,
        services=services,
        providers=provider_out,
        machine=machine,
        database_size_bytes=db_size,
        usage=await _usage_summary(db, since),
        recent_events=[EventOut.model_validate(e) for e in events.all()],
    )


# ---------------------------------------------------------------- séries temporelles
async def history(db: AsyncSession, range_key: RangeKey) -> HistoryOut:
    now = datetime.now(UTC)
    window, bucket = RANGES[range_key]
    buckets = time_buckets(now, window, bucket)
    since = buckets[0]
    index = {b: i for i, b in enumerate(buckets)}

    def empty() -> list[Any]:
        return [None] * len(buckets)

    # Machine
    t = _bucket_expr(SystemSample.created_at, bucket)
    cpu, mem, disk, db_latency = empty(), empty(), empty(), empty()
    rows = await db.execute(
        select(
            t,
            func.avg(SystemSample.cpu_percent),
            func.avg(cast(SystemSample.mem_used_bytes, Float) * 100 / SystemSample.mem_total_bytes),
            func.max(cast(SystemSample.disk_used_bytes, Float) * 100 / SystemSample.disk_total_bytes),
            func.avg(SystemSample.db_latency_ms),
        )
        .where(SystemSample.created_at >= since)
        .group_by(t)
    )
    for moment, c, m, d, latency in rows.all():
        if (i := index.get(moment)) is not None:
            cpu[i], mem[i], disk[i], db_latency[i] = _num(c), _num(m), _num(d), _num(latency)

    # Serveurs Ollama
    t = _bucket_expr(ProviderSample.created_at, bucket)
    rows = await db.execute(
        select(
            t,
            ProviderSample.provider_id,
            func.avg(ProviderSample.latency_ms),
            func.avg(case((ProviderSample.online, 100.0), else_=0.0)),
        )
        .where(ProviderSample.created_at >= since)
        .group_by(t, ProviderSample.provider_id)
    )
    series: dict[int, tuple[list[Any], list[Any]]] = {}
    for moment, provider_id, latency, available in rows.all():
        if (i := index.get(moment)) is None:
            continue
        latencies, availabilities = series.setdefault(provider_id, (empty(), empty()))
        latencies[i], availabilities[i] = _num(latency), _num(available)
    names = dict(
        (await db.execute(select(Provider.id, Provider.name).where(Provider.id.in_(series)))).all()
    )
    providers = [
        ProviderSeriesOut(id=pid, name=names.get(pid, "?"), latency_ms=lat, availability_pct=av)
        for pid, (lat, av) in sorted(series.items())
    ]

    # Utilisation du LLM
    t = _bucket_expr(LLMRequest.created_at, bucket)
    ok = LLMRequest.status == RequestStatus.OK
    requests, errors = [0] * len(buckets), [0] * len(buckets)
    speed, ttft = empty(), empty()
    rows = await db.execute(
        select(
            t,
            func.count(),
            func.count().filter(LLMRequest.status == RequestStatus.ERROR),
            func.avg(LLMRequest.tokens_per_second).filter(ok),
            func.avg(LLMRequest.ttft_ms).filter(ok),
        )
        .where(LLMRequest.created_at >= since)
        .group_by(t)
    )
    for moment, count, error_count, tps, first_token in rows.all():
        if (i := index.get(moment)) is not None:
            requests[i], errors[i], speed[i], ttft[i] = count, error_count, _num(tps), _num(first_token)

    return HistoryOut(
        range=range_key,
        bucket_seconds=int(bucket.total_seconds()),
        timestamps=buckets,
        cpu_percent=cpu,
        mem_percent=mem,
        disk_percent=disk,
        db_latency_ms=db_latency,
        providers=providers,
        requests=requests,
        errors=errors,
        tokens_per_second=speed,
        ttft_ms=ttft,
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
