from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.conversation import MessageRole


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    model_id: int | None
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: MessageRole
    content: str
    thinking: str | None
    model_tag: str | None
    sources: list[dict[str, Any]] | None = None  # documents cités ([1], [2]…)
    created_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class ConversationCreate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    model_id: int | None = None


class ConversationUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    model_id: int | None = None


class SendMessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=100_000)
    model_id: int | None = None  # None = modèle de la conversation, sinon modèle "Fort" par défaut
    use_library: bool = True  # consulter la base de connaissances
