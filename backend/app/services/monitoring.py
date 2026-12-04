"""Collecte du monitoring : relevés périodiques, alertes sur seuils, journal d'événements.

La boucle `Monitor.run()` tourne dans le service `worker`, en parallèle des tâches de fond :
- toutes les MONITORING_LIVE_SECONDS (2 s), une mesure « en direct » de la machine, diffusée aux
  pages ouvertes par Postgres (NOTIFY monitoring_live → flux SSE de l'API) ;
- toutes les MONITORING_INTERVAL_SECONDS (10 s), un relevé enregistré pour l'historique : moyenne
  des mesures en direct de l'intervalle, serveurs Ollama, seuils et alertes.
"""

import asyncio
import dataclasses
import json
import logging
import math
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import httpx
import psutil
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import SessionLocal, engine
from app.llm.provider import LoadedModel, ProviderError
from app.llm.registry import get_llm_provider
from app.models.llm import Provider
from app.models.monitoring import (
    EventLevel,
    LLMRequest,
    MonitoringEvent,
    ProviderSample,
    SystemSample,
)
from app.services.providers import probe
from app.services.metrics_catalog import METRICS_BY_KEY, MetricDef, Status, thresholds_for

logger = logging.getLogger("jarvis.monitoring")

EVENTS_RETENTION = timedelta(days=180)  # journal et requêtes : gardés plus longtemps
CLEANUP_EVERY_SECONDS = 3600
SUSTAINED_SAMPLES = 3  # une alerte n'est levée (ou levée) qu'après 3 relevés consécutifs
ALERTED_METRICS = (
    "cpu", "memory", "memory_pressure", "swap_activity", "disk", "gpu_util", "gpu_temp",
)


def sustained_samples(metric: MetricDef, interval: float) -> int:
    """Relevés de suite avant d'alerter : la durée du catalogue (GPU : 5 min), sinon 3."""
    return math.ceil(metric.sustain.total_seconds() / interval) if metric.sustain else SUSTAINED_SAMPLES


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
    required: int = SUSTAINED_SAMPLES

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
        if self.streak >= self.required:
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
        "memory_pressure": sample.memory_pressure_percent,
        "swap_activity": sample.swap_out_bytes_per_s,
        "swap": sample.swap_used_bytes,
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
                 "gpu_mem_total_bytes": None, "gpu_temp_c": None, "gpu_name": None}
        if not self.handles:
            return empty
        try:
            nvml = self.nvml
            utils = [nvml.nvmlDeviceGetUtilizationRates(h).gpu for h in self.handles]
            memories = [nvml.nvmlDeviceGetMemoryInfo(h) for h in self.handles]
            temps = [
                nvml.nvmlDeviceGetTemperature(h, nvml.NVML_TEMPERATURE_GPU) for h in self.handles
            ]
            names = [nvml.nvmlDeviceGetName(h) for h in self.handles]
        except Exception:  # noqa: BLE001
            logger.exception("Lecture du GPU impossible")
            return empty
        return {
            "gpu_util_percent": sum(utils) / len(utils),
            "gpu_mem_used_bytes": sum(m.used for m in memories),
            "gpu_mem_total_bytes": sum(m.total for m in memories),
            "gpu_temp_c": max(temps),
            "gpu_name": " + ".join(n.decode() if isinstance(n, bytes) else str(n) for n in names),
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
        "swap_out": swap.sout,
        "disk_used_bytes": disk.used,
        "disk_total_bytes": disk.total,
    }


LIVE_CHANNEL = "monitoring_live"  # canal Postgres (NOTIFY) des mesures en direct
AVERAGED = (
    "cpu_percent", "gpu_util_percent", "net_rx_bytes_per_s", "net_tx_bytes_per_s",
    "swap_out_bytes_per_s",
)


@dataclass
class Reading:
    """Une mesure de la machine, prise toutes les MONITORING_LIVE_SECONDS."""

    at: datetime
    host: bool  # True : le Mac lui-même (agent) ; False : la machine qui fait tourner Docker
    machine_label: str | None
    cpu_count: int | None
    cpu_percent: float | None
    mem_used_bytes: int | None
    mem_total_bytes: int | None
    swap_used_bytes: int | None
    swap_total_bytes: int | None
    swap_out_bytes_per_s: float | None
    memory_pressure_percent: float | None
    disk_used_bytes: int | None
    disk_total_bytes: int | None
    net_rx_bytes_per_s: float | None
    net_tx_bytes_per_s: float | None
    gpu_util_percent: float | None
    gpu_mem_used_bytes: int | None
    gpu_mem_total_bytes: int | None
    gpu_temp_c: float | None
    gpu_name: str | None


def average_readings(readings: list[Reading]) -> Reading:
    """Résumé d'un intervalle pour l'historique : moyenne de la charge (processeur, GPU, réseau),
    dernière valeur pour le reste (mémoire, disque…)."""
    last = readings[-1]
    values: dict[str, Any] = {}
    for key in AVERAGED:
        numbers = [v for r in readings if r.host == last.host and (v := getattr(r, key)) is not None]
        values[key] = sum(numbers) / len(numbers) if numbers else None
    return Reading(**{**asdict(last), **values})


class HostAgent:
    """Agent de mesure lancé sur le Mac (scripts/host_agent.py) : le seul moyen, depuis Docker,
    de connaître le GPU, la mémoire et le processeur réels du Mac."""

    def __init__(self, url: str | None) -> None:
        self.url = url.rstrip("/") + "/metrics" if url else None
        self.client = httpx.AsyncClient(timeout=1.5) if url else None

    async def read(self) -> dict[str, Any] | None:
        if self.client is None or self.url is None:
            return None
        try:
            response = await self.client.get(self.url)
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError):
            return None
        return data if isinstance(data, dict) else None


class RateMeter:
    """Débits (octets/s) à partir de compteurs cumulés (réseau, écriture du swap)."""

    def __init__(self) -> None:
        self.previous: dict[str, tuple[float, int]] = {}

    def rate(self, key: str, counter: int | None) -> float | None:
        now = time.monotonic()
        previous = self.previous.pop(key, None)
        if counter is None:
            return None
        self.previous[key] = (now, counter)
        if previous is None or now <= previous[0]:
            return None
        return max(0.0, (counter - previous[1]) / (now - previous[0]))

    def reset(self) -> None:
        self.previous.clear()


def format_metric(value: float, unit: str) -> str:
    if unit == "celsius":
        return f"{value:.0f} °C"
    if unit == "bytes_per_s":
        return f"{value / 1024**2:.1f} Mo/s"
    return f"{value:.0f} %"


# ---------------------------------------------------------------- boucle de collecte
class Monitor:
    def __init__(self) -> None:
        settings = get_settings()
        self.interval = settings.monitoring_interval_seconds
        self.retention = timedelta(days=settings.monitoring_retention_days)
        self.online: dict[int, bool] = {}  # dernier état connu de chaque serveur
        self.alerts = {
            key: AlertTracker(required=sustained_samples(METRICS_BY_KEY[key], self.interval))
            for key in ALERTED_METRICS
        }
        self.live_interval = max(1.0, settings.monitoring_live_seconds)
        self.host_proc = settings.host_proc_path
        self.agent = HostAgent(settings.host_agent_url)
        self.agent_ok: bool | None = None  # dernier état connu de l'agent du Mac
        self.rates_local = RateMeter()  # compteurs de la machine vue depuis Docker
        self.rates_agent = RateMeter()  # compteurs du Mac (agent)
        self.gpu = GpuReader()
        self.buffer: list[Reading] = []  # mesures en direct depuis le dernier relevé
        self.primary: Provider | None = None  # serveur utilisé : ses modèles chargés, en direct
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

    async def _read_agent(self) -> Reading | None:
        data = await self.agent.read()
        ok = data is not None
        if self.agent.url and ok != self.agent_ok:
            if not ok:
                await log_event(
                    EventLevel.WARNING, "worker",
                    "Agent de mesure du Mac injoignable : GPU et mémoire du Mac non mesurés "
                    "(chiffres de la machine virtuelle de Docker à la place). Pour le lancer : make host-agent.",
                )
            elif self.agent_ok is False:
                await log_event(EventLevel.INFO, "worker", "Agent de mesure du Mac de nouveau joignable.")
            self.agent_ok = ok
        if data is None:
            return None
        rate = self.rates_agent.rate
        fields = {f.name for f in dataclasses.fields(Reading)}
        return Reading(**{
            **dict.fromkeys(fields),
            **{k: v for k, v in data.items() if k in fields},
            "at": datetime.now(UTC),
            "host": True,
            "net_rx_bytes_per_s": rate("rx", data.get("net_rx_bytes")),
            "net_tx_bytes_per_s": rate("tx", data.get("net_tx_bytes")),
            "swap_out_bytes_per_s": rate("swap_out", data.get("swap_out_bytes")),
        })

    async def read_machine(self) -> Reading:
        """Le Mac via son agent s'il répond, sinon la machine vue depuis Docker."""
        reading = await self._read_agent()
        if reading is not None:
            self.rates_local.reset()
            return reading
        self.rates_agent.reset()
        system = await asyncio.to_thread(read_system)
        gpu = await asyncio.to_thread(self.gpu.read)
        rx, tx = read_network_counters(self.host_proc) or (None, None)
        rate = self.rates_local.rate
        swap_out = rate("swap_out", system.pop("swap_out"))
        return Reading(
            at=datetime.now(UTC), host=False, machine_label=None, cpu_count=psutil.cpu_count(),
            **system, **gpu, memory_pressure_percent=None, swap_out_bytes_per_s=swap_out,
            net_rx_bytes_per_s=rate("rx", rx), net_tx_bytes_per_s=rate("tx", tx),
        )

    async def _loaded_on_primary(self) -> list[LoadedModel] | None:
        if self.primary is None:
            return None
        try:
            return await get_llm_provider(self.primary).running_models()
        except ProviderError:
            return None

    async def live_tick(self) -> None:
        """Mesure en direct : gardée pour le prochain relevé et diffusée aux pages ouvertes."""
        reading, loaded = await asyncio.gather(self.read_machine(), self._loaded_on_primary())
        self.buffer.append(reading)
        payload = {
            **asdict(reading),
            "at": reading.at.isoformat(),
            "interval_seconds": self.live_interval,
            "server": self.primary.name if self.primary else None,
            "server_online": loaded is not None,
            "loaded_models": [asdict(m) for m in loaded or []],
        }
        async with engine.connect() as conn:
            await conn.execute(
                text("SELECT pg_notify(:channel, :payload)"),
                {"channel": LIVE_CHANNEL, "payload": json.dumps(payload)},
            )
            await conn.commit()

    async def _check_thresholds(self, db: AsyncSession, sample: SystemSample, host: bool) -> None:
        thresholds = thresholds_for(host)
        values = sample_values(sample)
        for key in ALERTED_METRICS:
            value = values[key]
            change = self.alerts[key].update(thresholds[key].status(value))
            if change is None:
                continue
            metric = METRICS_BY_KEY[key]
            shown = format_metric(value, metric.unit)
            if change == "ok":
                await add_event(db, EventLevel.INFO, "machine", f"{metric.label} revenu(e) à la normale : {shown}.")
            else:
                limit = thresholds[key].critical if change == "critical" else thresholds[key].warning
                await add_event(
                    db,
                    EventLevel.ERROR if change == "critical" else EventLevel.WARNING,
                    "machine",
                    f"{metric.label} au-dessus du seuil {'critique' if change == 'critical' else 'd’attention'} "
                    f"({shown}, seuil {format_metric(limit, metric.unit)}).",
                )

    async def tick(self) -> None:
        readings, self.buffer = self.buffer, []
        machine = average_readings(readings) if readings else await self.read_machine()

        async with SessionLocal() as db:
            start = time.perf_counter()
            await db.execute(text("SELECT 1"))
            db_latency_ms = (time.perf_counter() - start) * 1000
            providers = (
                await db.scalars(select(Provider).where(Provider.is_active.is_(True)))
            ).all()
            self.primary = await db.scalar(select(Provider).where(Provider.is_primary.is_(True)))

        probes = await asyncio.gather(*(probe(p) for p in providers))

        async with SessionLocal() as db:
            values = asdict(machine)
            for key in ("at", "host", "gpu_name"):
                values.pop(key)
            for key in ("cpu_percent", "mem_used_bytes", "mem_total_bytes", "disk_used_bytes", "disk_total_bytes"):
                values[key] = values[key] or 0  # colonnes obligatoires
            sample = SystemSample(**values, db_latency_ms=db_latency_ms)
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
            await self._check_thresholds(db, sample, machine.host)
            await db.commit()

        if time.monotonic() - self.last_cleanup > CLEANUP_EVERY_SECONDS:
            await self.cleanup()

    async def cleanup(self) -> None:
        """Supprime l'historique trop ancien (relevés : MONITORING_RETENTION_DAYS)."""
        self.last_cleanup = time.monotonic()
        now = datetime.now(UTC)
        async with SessionLocal() as db:
            for table, keep in (
                (SystemSample, self.retention), (ProviderSample, self.retention),
                (LLMRequest, EVENTS_RETENTION), (MonitoringEvent, EVENTS_RETENTION),
            ):
                await db.execute(delete(table).where(table.created_at < now - keep))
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
        await asyncio.gather(
            self._every(self.live_interval, self.live_tick, "Mesure en direct impossible"),
            self._every(self.interval, self.tick, "Relevé de monitoring impossible"),
        )

    @staticmethod
    async def _every(seconds: float, step: Any, error: str) -> None:
        while True:
            started = time.monotonic()
            try:
                await step()
            except Exception:  # noqa: BLE001 - une mesure ratée ne doit pas arrêter la boucle
                logger.exception(error)
            # Rythme régulier, même si la mesure a pris un peu de temps
            await asyncio.sleep(max(0.5, seconds - (time.monotonic() - started)))
