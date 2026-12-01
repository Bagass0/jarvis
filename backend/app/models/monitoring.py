"""Historique du monitoring (page Administration › Monitoring, superAdmin).

- relevés périodiques de la machine et des serveurs Ollama (écrits par le worker) ;
- une ligne par requête au LLM (vitesse, délai, erreurs) ;
- un journal d'événements (serveur injoignable, démarrages, téléchargements…).
"""

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, str_enum


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class EventLevel(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class RequestStatus(StrEnum):
    OK = "ok"
    ERROR = "error"
    CANCELLED = "cancelled"


class SystemSample(Base):
    """Relevé de la machine (celle qui fait tourner Docker) et de la base."""

    __tablename__ = "monitoring_system_samples"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = _created_at()
    cpu_percent: Mapped[float]
    mem_used_bytes: Mapped[int] = mapped_column(BigInteger)
    mem_total_bytes: Mapped[int] = mapped_column(BigInteger)
    disk_used_bytes: Mapped[int] = mapped_column(BigInteger)
    disk_total_bytes: Mapped[int] = mapped_column(BigInteger)
    swap_used_bytes: Mapped[int | None] = mapped_column(BigInteger)
    swap_total_bytes: Mapped[int | None] = mapped_column(BigInteger)
    net_rx_bytes_per_s: Mapped[float | None]  # débit réseau entrant de la machine
    net_tx_bytes_per_s: Mapped[float | None]
    # GPU NVIDIA (production) : None quand il n'y en a pas (ex : Mac)
    gpu_util_percent: Mapped[float | None]
    gpu_mem_used_bytes: Mapped[int | None] = mapped_column(BigInteger)
    gpu_mem_total_bytes: Mapped[int | None] = mapped_column(BigInteger)
    gpu_temp_c: Mapped[float | None]
    db_latency_ms: Mapped[float | None]
    jobs_queued: Mapped[int] = mapped_column(default=0)
    jobs_running: Mapped[int] = mapped_column(default=0)


class ProviderSample(Base):
    """Relevé d'un serveur Ollama : joignable ? temps de réponse ? modèles chargés ?"""

    __tablename__ = "monitoring_provider_samples"
    __table_args__ = (Index("ix_monitoring_provider_samples_provider_time", "provider_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = _created_at()
    provider_id: Mapped[int] = mapped_column(ForeignKey("llm_providers.id", ondelete="CASCADE"))
    online: Mapped[bool]
    latency_ms: Mapped[float | None]
    # [{"tag", "size_bytes", "vram_bytes"}] : modèles chargés en mémoire à cet instant
    loaded_models: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    ram_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    vram_bytes: Mapped[int] = mapped_column(BigInteger, default=0)


class LLMRequest(Base):
    """Une génération de réponse : qui, quel modèle, quelle vitesse, quel résultat."""

    __tablename__ = "monitoring_llm_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = _created_at()
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    model_id: Mapped[int | None] = mapped_column(ForeignKey("llm_models.id", ondelete="SET NULL"))
    model_tag: Mapped[str] = mapped_column(String(200))
    provider_id: Mapped[int | None] = mapped_column(
        ForeignKey("llm_providers.id", ondelete="SET NULL")
    )
    provider_name: Mapped[str] = mapped_column(String(100))
    status: Mapped[RequestStatus] = mapped_column(str_enum(RequestStatus))
    prompt_tokens: Mapped[int | None]
    completion_tokens: Mapped[int | None]
    ttft_ms: Mapped[float | None]  # délai avant le premier mot (chargement du modèle compris)
    duration_ms: Mapped[float]
    tokens_per_second: Mapped[float | None]  # vitesse de génération mesurée par Ollama
    load_ms: Mapped[float | None]  # temps de chargement du modèle en mémoire
    error: Mapped[str | None] = mapped_column(Text)


class MonitoringThreshold(Base):
    """Seuils « Attention » / « Critique » d'une mesure, réglés par un superAdmin.

    Absent = valeurs par défaut du catalogue (app/services/metrics_catalog.py).
    """

    __tablename__ = "monitoring_thresholds"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    warning: Mapped[float | None]
    critical: Mapped[float | None]
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class MonitoringEvent(Base):
    __tablename__ = "monitoring_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = _created_at()
    level: Mapped[EventLevel] = mapped_column(str_enum(EventLevel))
    source: Mapped[str] = mapped_column(String(100))  # ex : "Ollama Mac (GPU)", "worker", "api"
    message: Mapped[str] = mapped_column(Text)
