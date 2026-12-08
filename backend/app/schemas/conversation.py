from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.conversation import MessageRole


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    model_id: int | None
    created_at: datetime
    updated_at: datetime
    pinned_at: datetime | None = None


class FileOut(BaseModel):
    """Fichier fabriqué par Jarvis, téléchargeable sous la réponse (n = position dans la réponse)."""

    format: str
    title: str


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: MessageRole
    content: str
    thinking: str | None
    model_tag: str | None
    sources: list[dict[str, Any]] | None = None  # documents cités ([1], [2]…)
    files: list[FileOut] | None = None  # fichiers fabriqués (Word, PDF, Excel, PowerPoint)
    generating: bool = False  # réponse encore en cours d'écriture (contenu partiel)
    created_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class ConversationCreate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    model_id: int | None = None


class ConversationUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    model_id: int | None = None
    pinned: bool | None = None  # épingler en haut de la liste / désépingler


class SendMessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=100_000)
    model_id: int | None = None  # None = modèle de la conversation, sinon le modèle par défaut (« Rapide »)
    use_library: bool = True  # base consultée ; ses passages ne servent que s'ils sont pertinents
    # Internet (si SEARXNG_URL est configuré) : off ; always = cherche avant chaque réponse ;
    # auto = le modèle décide lui-même (modèles compatibles « tools » d'au moins 7 milliards)
    web: Literal["off", "auto", "always"] = "off"
    # Modifier un message ou régénérer sa réponse : ce message (de l'utilisateur) et la suite sont
    # remplacés par le nouvel échange
    edit_from: int | None = None
    # Bouton « Réflexion » du chat : raisonner avant de répondre (None = réglage du modèle). Sans effet
    # sur un modèle qui ne sait pas raisonner ou dont la réflexion est coupée (think: false)
    think: bool | None = None


class ForkIn(BaseModel):
    message_id: int  # la nouvelle conversation reprend jusqu'à ce message (et sa réponse)
