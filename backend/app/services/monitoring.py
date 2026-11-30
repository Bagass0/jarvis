"""Collecte du monitoring : relevés périodiques, détection d'incidents, journal d'événements.

La boucle `Monitor.run()` tourne dans le service `worker`, en parallèle des tâches de fond.
"""

import asyncio
import logging
import time
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Literal

import psutil
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.llm.provider import LoadedModel, ProviderError, ProviderHealth
from app.llm.registry import get_llm_provider
from app.models.job import Job, JobStatus
from app.models.llm import Provider
from app.models.monitoring import (
    EventLevel,
    LLMRequest,
    MonitoringEvent,
    ProviderSample,
    SystemSample,
)

logger = logging.getLogger("jarvis.monitoring")

EVENTS_RETENTION = timedelta(days=180)  # journal et requêtes : gardés plus longtemps
ALERT_HIGH_PERCENT = 90.0  # mémoire / disque : alerte au-dessus
ALERT_CLEAR_PERCENT = 85.0  # … et fin d'alerte en dessous (évite les alertes en rafale)
CLEANUP_EVERY_SECONDS = 3600


# ---------------------------------------------------------------- journal d'événements
async def add_event(db: AsyncSession, level: EventLevel, source: str, message: str) -> None:
    """Ajoute un événement à la session (l'appelant fait le commit)."""
    db.add(MonitoringEvent(level=level, source=source[:100], message=message))


async def log_event(level: EventLevel, source: str, message: str) -> None:
    """Enregistre un événement dans sa propre transaction. Ne lève jamais d'exception :
    le monitoring ne doit pas faire échouer l'application."""
    try:
        async with SessionLocal() as db:
            await add_event(db, level, source, message)
            await db.commit()
    except Exception:  # noqa: BLE001
        logger.exception("Impossible d'enregistrer l'événement « %s »", message)


async def record_llm_request(request: LLMRequest) -> None:
    try:
        async with SessionLocal() as db:
            db.add(request)
            await db.commit()
    except Exception:  # noqa: BLE001
        logger.exception("Impossible d'enregistrer la requête LLM")


# ---------------------------------------------------------------- logique pure (testée)
def provider_transition(previous: bool | None, online: bool) -> Literal["down", "up"] | None:
    """Changement d'état d'un serveur. Pas d'événement au tout premier relevé (état inconnu)."""
    if previous is None or previous == online:
        return None
    return "up" if online else "down"


def threshold_transition(alert_active: bool, percent: float) -> Literal["raised", "cleared"] | None:
    """Alerte avec hystérésis : déclenchée au-dessus de 90 %, levée en dessous de 85 %."""
    if not alert_active and percent >= ALERT_HIGH_PERCENT:
        return "raised"
    if alert_active and percent < ALERT_CLEAR_PERCENT:
        return "cleared"
    return None


def human_duration(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    if minutes < 60:
        return f"{max(minutes, 1)} min"
    hours = minutes // 60
    if hours < 48:
        return f"{hours} h"
    return f"{hours // 24} j"


def read_system() -> dict[str, float | int]:
    """Processeur, mémoire et disque de la machine qui fait tourner Docker.

    Sur Mac (Docker Desktop), c'est la machine virtuelle de Docker, pas le Mac entier.
    """
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    return {
        "cpu_percent": psutil.cpu_percent(interval=None),
        "mem_used_bytes": memory.total - memory.available,
        "mem_total_bytes": memory.total,
        "disk_used_bytes": disk.used,
        "disk_total_bytes": disk.total,
    }


# ---------------------------------------------------------------- boucle de collecte
class Monitor:
    def __init__(self) -> None:
        settings = get_settings()
        self.interval = settings.monitoring_interval_seconds
        self.retention = timedelta(days=settings.monitoring_retention_days)
        self.online: dict[int, bool] = {}  # dernier état connu de chaque serveur
        self.alerts: set[str] = set()  # alertes en cours ("mem", "disk")
        self.last_cleanup = 0.0

    async def start(self) -> None:
        psutil.cpu_percent(interval=None)  # amorce : la mesure suivante portera sur l'intervalle
        async with SessionLocal() as db:
            last_sample = await db.scalar(select(func.max(SystemSample.created_at)))
            rows = await db.execute(
                select(ProviderSample.provider_id, ProviderSample.online)
                .distinct(ProviderSample.provider_id)
                .order_by(ProviderSample.provider_id, ProviderSample.created_at.desc())
            )
            self.online = {provider_id: online for provider_id, online in rows.all()}

            gap = datetime.now(UTC) - last_sample if last_sample else None
            if gap is not None and gap > timedelta(seconds=self.interval * 3):
                await add_event(
                    db,
                    EventLevel.WARNING,
                    "worker",
                    f"Worker démarré. Aucun relevé pendant {human_duration(gap)} : "
                    "Jarvis (ou le worker) était arrêté.",
                )
            else:
                await add_event(db, EventLevel.INFO, "worker", "Worker démarré.")
            await db.commit()

    async def _probe(self, provider: Provider) -> tuple[ProviderHealth, list[LoadedModel]]:
        client = get_llm_provider(provider)
        health = await client.health()
        loaded: list[LoadedModel] = []
        if health.online:
            try:
                loaded = await client.running_models()
            except ProviderError:
                pass
        return health, loaded

    async def tick(self) -> None:
        system = await asyncio.to_thread(read_system)

        async with SessionLocal() as db:
            start = time.perf_counter()
            await db.execute(text("SELECT 1"))
            db_latency_ms = (time.perf_counter() - start) * 1000
            jobs = dict(
                (await db.execute(select(Job.status, func.count()).group_by(Job.status))).all()
            )
            providers = (
                await db.scalars(select(Provider).where(Provider.is_active.is_(True)))
            ).all()

        probes = await asyncio.gather(*(self._probe(p) for p in providers))

        async with SessionLocal() as db:
            db.add(
                SystemSample(
                    **system,
                    db_latency_ms=db_latency_ms,
                    jobs_queued=jobs.get(JobStatus.QUEUED, 0),
                    jobs_running=jobs.get(JobStatus.RUNNING, 0),
                )
            )
            for provider, (health, loaded) in zip(providers, probes, strict=True):
                db.add(
                    ProviderSample(
                        provider_id=provider.id,
                        online=health.online,
                        latency_ms=health.latency_ms,
                        loaded_models=[asdict(m) for m in loaded],
                        ram_bytes=sum(m.size_bytes for m in loaded),
                        vram_bytes=sum(m.vram_bytes for m in loaded),
                    )
                )
                change = provider_transition(self.online.get(provider.id), health.online)
                if change == "down":
                    await add_event(
                        db,
                        EventLevel.ERROR if provider.is_primary else EventLevel.WARNING,
                        provider.name,
                        "Serveur injoignable"
                        + (" : Jarvis ne peut plus répondre." if provider.is_primary else "."),
                    )
                elif change == "up":
                    await add_event(db, EventLevel.INFO, provider.name, "Serveur de nouveau joignable.")
                self.online[provider.id] = health.online

            usage = {
                "mem": ("Mémoire", system["mem_used_bytes"] / system["mem_total_bytes"] * 100),
                "disk": ("Disque", system["disk_used_bytes"] / system["disk_total_bytes"] * 100),
            }
            for key, (label, percent) in usage.items():
                match threshold_transition(key in self.alerts, percent):
                    case "raised":
                        self.alerts.add(key)
                        await add_event(
                            db, EventLevel.WARNING, "machine", f"{label} presque pleine : {percent:.0f} %."
                        )
                    case "cleared":
                        self.alerts.discard(key)
                        await add_event(
                            db, EventLevel.INFO, "machine", f"{label} revenue à {percent:.0f} %."
                        )
            await db.commit()

        if time.monotonic() - self.last_cleanup > CLEANUP_EVERY_SECONDS:
            await self.cleanup()

    async def cleanup(self) -> None:
        """Supprime l'historique trop ancien (relevés : MONITORING_RETENTION_DAYS)."""
        self.last_cleanup = time.monotonic()
        now = datetime.now(UTC)
        async with SessionLocal() as db:
            await db.execute(delete(SystemSample).where(SystemSample.created_at < now - self.retention))
            await db.execute(
                delete(ProviderSample).where(ProviderSample.created_at < now - self.retention)
            )
            await db.execute(delete(LLMRequest).where(LLMRequest.created_at < now - EVENTS_RETENTION))
            await db.execute(
                delete(MonitoringEvent).where(MonitoringEvent.created_at < now - EVENTS_RETENTION)
            )
            await db.commit()

    async def run(self) -> None:
        logger.info("Monitoring démarré (relevé toutes les %d s)", self.interval)
        while True:
            try:
                await self.start()
                break
            except Exception:  # noqa: BLE001 - base pas encore prête : on réessaie
                logger.exception("Démarrage du monitoring impossible, nouvel essai dans 5 s")
                await asyncio.sleep(5)
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 - un relevé raté ne doit pas arrêter la boucle
                logger.exception("Relevé de monitoring impossible")
            await asyncio.sleep(self.interval)
