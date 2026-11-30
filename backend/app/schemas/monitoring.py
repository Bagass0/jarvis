from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.models.monitoring import EventLevel, RequestStatus

RangeKey = Literal["1h", "24h", "7d", "30d"]
ServiceStatus = Literal["ok", "warning", "down"]


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    level: EventLevel
    source: str
    message: str


class ServiceOut(BaseModel):
    key: str
    name: str
    status: ServiceStatus
    detail: str
    since: datetime | None = None  # démarré le / dernier signe de vie
    latency_ms: float | None = None


class LoadedModelOut(BaseModel):
    tag: str
    size_bytes: int
    vram_bytes: int


class ProviderLiveOut(BaseModel):
    id: int
    name: str
    is_primary: bool
    online: bool
    version: str | None
    error: str | None
    latency_ms: float | None
    loaded_models: list[LoadedModelOut]
    availability_pct: float | None  # sur la période choisie (None = aucun relevé)


class MachineOut(BaseModel):
    label: str
    is_docker_desktop: bool  # Mac/Windows : chiffres de la machine virtuelle de Docker
    cpu_count: int
    cpu_percent: float
    mem_used_bytes: int
    mem_total_bytes: int
    disk_used_bytes: int
    disk_total_bytes: int
    sampled_at: datetime


class ModelUsageOut(BaseModel):
    model_tag: str
    provider_name: str
    requests: int
    errors: int
    avg_tokens_per_second: float | None
    avg_ttft_ms: float | None


class UsageSummaryOut(BaseModel):
    requests: int
    errors: int
    cancelled: int
    avg_tokens_per_second: float | None
    avg_ttft_ms: float | None
    avg_duration_ms: float | None
    by_model: list[ModelUsageOut]


class OverviewOut(BaseModel):
    generated_at: datetime
    range: RangeKey
    services: list[ServiceOut]
    providers: list[ProviderLiveOut]
    machine: MachineOut | None
    database_size_bytes: int | None
    usage: UsageSummaryOut
    recent_events: list[EventOut]


class ProviderSeriesOut(BaseModel):
    id: int
    name: str
    latency_ms: list[float | None]
    availability_pct: list[float | None]


class HistoryOut(BaseModel):
    range: RangeKey
    bucket_seconds: int
    timestamps: list[datetime]  # début de chaque intervalle
    cpu_percent: list[float | None]
    mem_percent: list[float | None]
    disk_percent: list[float | None]
    db_latency_ms: list[float | None]
    providers: list[ProviderSeriesOut]
    requests: list[int]
    errors: list[int]
    tokens_per_second: list[float | None]
    ttft_ms: list[float | None]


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
