"""Importe tous les modèles pour qu'Alembic les détecte."""

from app.models.conversation import Conversation, Message, MessageRole
from app.models.knowledge import Document, DocumentChunk, DocumentScope, DocumentStatus, SyncSource
from app.models.job import ACTIVE_STATUSES, Job, JobKind, JobStatus
from app.models.monitoring import (
    EventLevel,
    LLMRequest,
    MonitoringEvent,
    MonitoringThreshold,
    ProviderSample,
    RequestStatus,
    SystemSample,
)
from app.models.llm import LLMModel, ModelCategory, Provider, ProviderConfigKey, ProviderKind
from app.models.user import ROLE_LEVEL, User, UserRole

__all__ = [
    "Document",
    "DocumentChunk",
    "DocumentScope",
    "DocumentStatus",
    "SyncSource",
    "ACTIVE_STATUSES",
    "ROLE_LEVEL",
    "Job",
    "JobKind",
    "JobStatus",
    "ProviderConfigKey",
    "EventLevel",
    "LLMRequest",
    "MonitoringEvent",
    "MonitoringThreshold",
    "ProviderSample",
    "RequestStatus",
    "SystemSample",
    "Conversation",
    "LLMModel",
    "Message",
    "MessageRole",
    "ModelCategory",
    "Provider",
    "ProviderKind",
    "User",
    "UserRole",
]
