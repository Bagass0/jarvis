"""Tâches de fond exécutées par le service `worker` (téléchargements de modèles, puis indexation RAG).

La table sert de file d'attente : l'API ajoute une tâche, le worker la prend, l'exécute et
écrit sa progression. Tout le monde (plusieurs onglets, plusieurs instances de l'API) lit
la même progression, et un téléchargement continue même si la page est fermée.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import DateTime, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, str_enum


class JobKind(StrEnum):
    PULL_MODEL = "pull_model"  # payload : provider_id, tag, model_id
    INDEX_DOCUMENT = "index_document"  # payload : document_id
    SYNC_SOURCE = "sync_source"  # payload : source_id


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    ERROR = "error"
    CANCELLED = "cancelled"


ACTIVE_STATUSES = (JobStatus.QUEUED, JobStatus.RUNNING)


class Job(TimestampMixin, Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[JobKind] = mapped_column(str_enum(JobKind))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[JobStatus] = mapped_column(
        str_enum(JobStatus), default=JobStatus.QUEUED, index=True
    )
    # Plus grand = traité d'abord (ex. : pièce jointe du chat avant un import de milliers de fichiers)
    priority: Mapped[int] = mapped_column(default=0, server_default="0")
    # Progression libre selon le type de tâche (ex : {"status", "completed", "total"})
    progress: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
