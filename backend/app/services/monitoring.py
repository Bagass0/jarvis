"""Collecte du monitoring : relevés périodiques, alertes sur seuils, journal d'événements.

La boucle `Monitor.run()` tourne dans le service `worker`, en parallèle des tâches de fond.
"""

import asyncio
import logging
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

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
from app.services.metrics_catalog import METRICS_BY_KEY, Status, Thresholds, load_thresholds

logger = logging.getLogger("jarvis.monitoring")

EVENTS_RETENTION = timedelta(days=180)  # journal et requêtes : gardés plus longtemps
CLEANUP_EVERY_SECONDS = 3600
SUSTAINED_SAMPLES = 3  # une alerte n'est levée (ou levée) qu'après 3 relevés consécutifs
ALERTED_METRICS = ("cpu", "memory", "swap", "disk", "gpu_util", "gpu_memory", "gpu_temp")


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


def human_duration(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    if minutes < 60:
        return f"{max(minutes, 1)} min"
    hours = minutes // 60
    if hours < 48:
        return f"{hours} h"
    return f"{hours // 24} j"


@dataclass
class AlertTracker:
    """Alerte d'une mesure, avec confirmation : il faut SUSTAINED_SAMPLES relevés de suite au
    même niveau pour changer d'état (évite les alertes sur un pic d'une seconde)."""

    level: Status = "ok"
    candidate: Status = "ok"
    streak: int = 0

    def update(self, status: Status) -> Status | None:
        """Retourne le nouveau niveau quand il change, sinon None."""
        if status == "unknown":
            return None
        if status == self.level:
            self.candidate, self.streak = status, 0
            return None
        if status == self.candidate:
            self.streak += 1
        else:
            self.candidate, self.streak = status, 1
        if self.streak >= SUSTAINED_SAMPLES:
            self.level, self.streak = status, 0
            return status
        return None


# ---------------------------------------------------------------- lecture de la machine
def _percent(used: float | None, total: float | None) -> float | None:
    if used is None or not total:
        return None
    return used / total * 100


def sample_values(sample: SystemSample) -> dict[str, float | None]:
    """Valeurs des mesures « machine » d'un relevé, dans les unités du catalogue."""
    rx, tx = sample.net_rx_bytes_per_s, sample.net_tx_bytes_per_s
    return {
        "cpu": sample.cpu_percent,
        "memory": _percent(sample.mem_used_bytes, sample.mem_total_bytes),
        "swap": _percent(sample.swap_used_bytes, sample.swap_total_bytes),
        "disk": _percent(sample.disk_used_bytes, sample.disk_total_bytes),
        "network": None if rx is None or tx is None else rx + tx,
        "gpu_util": sample.gpu_util_percent,
        "gpu_memory": _percent(sample.gpu_mem_used_bytes, sample.gpu_mem_total_bytes),
        "gpu_temp": sample.gpu_temp_c,
        "db_latency": sample.db_latency_ms,
    }


def read_network_counters(host_proc: str | None) -> tuple[int, int] | None:
    """Octets reçus / envoyés par la machine (toutes interfaces sauf la boucle locale).

    Dans un conteneur, psutil ne voit que le réseau du conteneur : on lit donc celui de la
    machine via son /proc monté (HOST_PROC_PATH), processus 1 = espace réseau de la machine.
    """
    if not host_proc:
        return None
    try:
        lines = Path(host_proc, "1", "net", "dev").read_text().splitlines()[2:]
    except OSError:
        return None
    rx = tx = 0
    for line in lines:
        name, _, data = line.partition(":")
        name = name.strip()
        if name == "lo" or name.startswith(("veth", "docker", "br-")):
            continue  # trafic interne à Docker : déjà compté sur l'interface principale
        fields = data.split()
        rx += int(fields[0])
        tx += int(fields[8])
    return rx, tx


class GpuReader:
    """GPU NVIDIA via NVML (production). Absent (Mac, pas de GPU) : renvoie None sans erreur."""

    def __init__(self) -> None:
        self.handles: list[Any] = []
        try:
            import pynvml

            pynvml.nvmlInit()
            self.nvml = pynvml
            self.handles = [
                pynvml.nvmlDeviceGetHandleByIndex(i) for i in range(pynvml.nvmlDeviceGetCount())
            ]
            logger.info("GPU NVIDIA détecté(s) : %d", len(self.handles))
        except Exception:  # noqa: BLE001 - pas de GPU / pas de pilote : normal sur Mac
            self.handles = []

    def read(self) -> dict[str, float | int | None]:
        empty = {"gpu_util_percent": None, "gpu_mem_used_bytes": None,
                 "gpu_mem_total_bytes": None, "gpu_temp_c": None}
        if not self.handles:
            return empty
        try:
            nvml = self.nvml
            utils = [nvml.nvmlDeviceGetUtilizationRates(h).gpu for h in self.handles]
            memories = [nvml.nvmlDeviceGetMemoryInfo(h) for h in self.handles]
            temps = [
                nvml.nvmlDeviceGetTemperature(h, nvml.NVML_TEMPERATURE_GPU) for h in self.handles
            ]
        except Exception:  # noqa: BLE001
            logger.exception("Lecture du GPU impossible")
            return empty
        return {
            "gpu_util_percent": sum(utils) / len(utils),
            "gpu_mem_used_bytes": sum(m.used for m in memories),
            "gpu_mem_total_bytes": sum(m.total for m in memories),
            "gpu_temp_c": max(temps),
        }


def read_system() -> dict[str, float | int | None]:
    """Processeur, mémoire, swap et disque de la machine qui fait tourner Docker.

    Sur Mac (Docker Desktop), c'est la machine virtuelle de Docker, pas le Mac entier.
    """
    memory = psutil.virtual_memory()
    swap = psutil.swap_memory()
    disk = psutil.disk_usage("/")
    return {
        "cpu_percent": psutil.cpu_percent(interval=None),
        "mem_used_bytes": memory.total - memory.available,
        "mem_total_bytes": memory.total,
        "swap_used_bytes": swap.used,
        "swap_total_bytes": swap.total,
        "disk_used_bytes": disk.used,
        "disk_total_bytes": disk.total,
    }


# ---------------------------------------------------------------- boucle de collecte
class Monitor:
    def __init__(self) -> None:
        settings = get_settings()
        self.interval = settings.monitoring_interval_seconds
        self.retention = timedelta(days=settings.monitoring_retention_days)
        self.host_proc = settings.host_proc_path
        self.online: dict[int, bool] = {}  # dernier état connu de chaque serveur
        self.alerts = {key: AlertTracker() for key in ALERTED_METRICS}
        self.net_previous: tuple[float, int, int] | None = None
        self.gpu = GpuReader()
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
            if gap is not None and gap > timedelta(seconds=max(self.interval * 3, 90)):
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

    def _network_rate(self) -> tuple[float | None, float | None]:
        counters = read_network_counters(self.host_proc)
        if counters is None:
            return None, None
        now = time.monotonic()
        previous, self.net_previous = self.net_previous, (now, *counters)
        if previous is None:
            return None, None
        elapsed = now - previous[0]
        if elapsed <= 0:
            return None, None
        return (
            max(0.0, (counters[0] - previous[1]) / elapsed),
            max(0.0, (counters[1] - previous[2]) / elapsed),
        )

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

    async def _check_thresholds(
        self, db: AsyncSession, sample: SystemSample, thresholds: dict[str, Thresholds]
    ) -> None:
        values = sample_values(sample)
        for key in ALERTED_METRICS:
            value = values[key]
            change = self.alerts[key].update(thresholds[key].status(value))
            if change is None:
                continue
            metric = METRICS_BY_KEY[key]
            shown = f"{value:.0f} °C" if metric.unit == "celsius" else f"{value:.0f} %"
            if change == "ok":
                await add_event(db, EventLevel.INFO, "machine", f"{metric.label} revenu(e) à la normale : {shown}.")
            else:
                limit = thresholds[key].critical if change == "critical" else thresholds[key].warning
                await add_event(
                    db,
                    EventLevel.ERROR if change == "critical" else EventLevel.WARNING,
                    "machine",
                    f"{metric.label} au-dessus du seuil {'critique' if change == 'critical' else 'd’attention'} "
                    f"({shown}, seuil {limit:g}).",
                )

    async def tick(self) -> None:
        system = await asyncio.to_thread(read_system)
        gpu = await asyncio.to_thread(self.gpu.read)
        rx, tx = self._network_rate()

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
            thresholds = await load_thresholds(db)

        probes = await asyncio.gather(*(self._probe(p) for p in providers))

        async with SessionLocal() as db:
            sample = SystemSample(
                **system,
                **gpu,
                net_rx_bytes_per_s=rx,
                net_tx_bytes_per_s=tx,
                db_latency_ms=db_latency_ms,
                jobs_queued=jobs.get(JobStatus.QUEUED, 0),
                jobs_running=jobs.get(JobStatus.RUNNING, 0),
            )
            db.add(sample)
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
            await self._check_thresholds(db, sample, thresholds)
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
            started = time.monotonic()
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 - un relevé raté ne doit pas arrêter la boucle
                logger.exception("Relevé de monitoring impossible")
            # Rythme régulier, même si le relevé a pris un peu de temps
            await asyncio.sleep(max(1.0, self.interval - (time.monotonic() - started)))
