from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.models.monitoring import EventLevel, RequestStatus
from app.services.metrics_catalog import Direction, Section, Status, Unit

RangeKey = Literal["15m", "24h", "7d", "30d", "90d"]


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    level: EventLevel
    source: str
    message: str


class MetricOut(BaseModel):
    """Une carte du tableau de bord : valeur, seuils, résumé et courbe sur la période."""

    key: str
    section: Section
    label: str
    unit: Unit
    description: str
    direction: Direction | None
    warning: float | None
    critical: float | None
    default_warning: float | None
    default_critical: float | None
    available: bool  # des relevés existent pour cette mesure
    value: float | None  # valeur mise en avant
    value_kind: Literal["current", "average", "total"]
    average: float | None
    extreme: float | None  # max (ou min si « trop bas = mauvais ») sur la période
    status: Status
    within_pct: float | None  # part du temps (ou des requêtes) dans les seuils
    series: list[float | None]


class LoadedModelOut(BaseModel):
    tag: str
    size_bytes: int
    vram_bytes: int


class ProviderCardOut(BaseModel):
    id: int
    name: str
    is_primary: bool
    online: bool
    version: str | None
    error: str | None
    latency_ms: float | None
    status: Status
    availability_pct: float | None
    average_latency_ms: float | None
    max_latency_ms: float | None
    within_pct: float | None
    has_gpu: bool | None  # None = aucun modèle chargé sur la période, on ne sait pas
    loaded_models: list[LoadedModelOut]
    latency_series: list[float | None]
    memory_series: list[float | None]  # mémoire occupée par les modèles chargés (octets)


class GpuServerOut(BaseModel):
    """GPU d'un serveur Ollama, vu par Ollama : activité estimée et mémoire occupée."""

    provider_id: int
    provider_name: str
    is_primary: bool
    metrics: list[MetricOut]  # gpu_activity, gpu_vram


class ModelFitOut(BaseModel):
    """« Ce modèle est-il adapté à la machine ? »"""

    provider_id: int
    provider_name: str
    tag: str
    display_name: str | None
    size_bytes: int | None  # mémoire occupée une fois chargé
    gpu_share: float | None  # part du modèle en mémoire GPU (0 à 1)
    requests: int
    errors: int
    avg_tokens_per_second: float | None
    avg_ttft_ms: float | None
    avg_load_ms: float | None
    status: Status
    verdict: str
    reasons: list[str]


class FindingOut(BaseModel):
    level: Status
    title: str
    detail: str
    advice: str


class VerdictOut(BaseModel):
    """« Faut-il faire évoluer la machine ? »"""

    status: Status
    headline: str
    findings: list[FindingOut]
    notes: list[str]


class CheckOut(BaseModel):
    key: str
    label: str
    status: Status
    detail: str


class HealthOut(BaseModel):
    status: Status
    headline: str
    checks_ok: int
    checks_total: int
    availability_pct: float | None  # du serveur utilisé par Jarvis, sur la période
    incidents: int  # événements « attention » ou « erreur » sur la période
    checks: list[CheckOut]


class ThresholdOut(BaseModel):
    key: str
    warning: float | None
    critical: float | None
    default_warning: float | None
    default_critical: float | None


class DashboardOut(BaseModel):
    generated_at: datetime
    range: RangeKey
    interval_seconds: int
    bucket_seconds: int
    timestamps: list[datetime]
    machine_label: str
    is_docker_desktop: bool
    cpu_count: int
    health: HealthOut
    metrics: list[MetricOut]
    providers: list[ProviderCardOut]
    provider_latency: ThresholdOut  # seuils du temps de réponse des serveurs Ollama
    gpu_servers: list[GpuServerOut]  # serveurs Ollama dont les modèles tournent sur un GPU
    models: list[ModelFitOut]
    verdict: VerdictOut


class ThresholdIn(BaseModel):
    warning: float | None
    critical: float | None


class RequestOut(BaseModel):
    id: int
    created_at: datetime
    user_email: str | None
    model_tag: str
    provider_name: str
    status: RequestStatus
    prompt_tokens: int | None
    completion_tokens: int | None
    ttft_ms: float | None
    duration_ms: float
    tokens_per_second: float | None
    error: str | None
