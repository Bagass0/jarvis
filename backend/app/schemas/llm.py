from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.models.job import JobStatus
from app.models.llm import ModelCategory, ProviderConfigKey, ProviderKind

TAG_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._\-/:]*$"


class ModelParams(BaseModel):
    """Réglages d'inférence d'un modèle. `None` = valeur par défaut d'Ollama."""

    temperature: float | None = Field(None, ge=0, le=2)
    top_p: float | None = Field(None, gt=0, le=1)
    num_ctx: int | None = Field(None, ge=512, le=1_048_576)  # taille du contexte en tokens
    keep_alive: str | None = Field(None, max_length=20)  # ex : "10m", "1h", "-1" (toujours)
    think: bool | None = None  # raisonnement (modèles "thinking" uniquement)


# ---------------------------------------------------------------- côté utilisateur
class ChatModelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tag: str
    display_name: str
    description: str
    category: ModelCategory
    capabilities: list[str]
    context_length: int | None
    installed: bool | None = None  # téléchargé sur son serveur ? (None = serveur injoignable)
    web_auto: bool = False  # sait décider seul de chercher sur Internet (mode « Auto »)


class ModelsOut(BaseModel):
    models: list[ChatModelOut]
    default_strong_id: int | None
    default_fast_id: int | None
    web_search: bool = False  # bouton « Internet » proposé dans le chat


# ---------------------------------------------------------------- côté superAdmin
class AdminModelOut(ChatModelOut):
    provider_id: int
    provider_name: str
    params: ModelParams
    is_enabled: bool
    is_default_strong: bool
    is_default_fast: bool
    is_default_embedding: bool
    size_bytes: int | None = None


class ModelCreate(BaseModel):
    provider_id: int
    tag: str = Field(pattern=TAG_PATTERN, max_length=200)
    display_name: str = Field("", max_length=200)
    description: str = ""
    category: ModelCategory = ModelCategory.CHAT
    params: ModelParams = Field(default_factory=ModelParams)
    is_enabled: bool = True


class ModelUpdate(BaseModel):
    display_name: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = None
    category: ModelCategory | None = None
    params: ModelParams | None = None
    is_enabled: bool | None = None


class DefaultKind(StrEnum):
    STRONG = "strong"
    FAST = "fast"
    EMBEDDING = "embedding"


class SetDefaultIn(BaseModel):
    kind: DefaultKind


class MissingModelOut(BaseModel):
    id: int
    tag: str
    display_name: str


class ServerModelOut(BaseModel):
    """Modèle téléchargé sur un serveur (taille sur le disque)."""

    tag: str
    size_bytes: int


class ProviderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    kind: ProviderKind
    base_url: str
    description: str
    is_active: bool
    is_primary: bool
    config_key: ProviderConfigKey | None  # renseigné = géré par la configuration (.env)
    created_at: datetime
    online: bool | None = None
    version: str | None = None
    error: str | None = None
    installed_count: int | None = None
    # Modèles téléchargés sur ce serveur (chaque serveur a les siens) et place occupée
    installed_models: list[ServerModelOut] | None = None
    installed_bytes: int | None = None
    storage: str = ""  # où ce serveur range ses modèles (texte affiché dans l'interface)
    # Modèles activés rattachés à ce serveur mais pas encore téléchargés (None = injoignable)
    missing_models: list[MissingModelOut] | None = None


class ActivationOut(BaseModel):
    provider: ProviderOut
    moved: int  # nombre de modèles rattachés au nouveau serveur


class DownloadOut(BaseModel):
    id: int
    status: JobStatus
    provider_id: int
    provider_name: str
    tag: str
    model_id: int | None
    step: str  # étape en cours, telle qu'annoncée par Ollama
    completed: int | None
    total: int | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class ProviderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    base_url: str = Field(pattern=r"^https?://", max_length=500)
    kind: ProviderKind = ProviderKind.OLLAMA
    is_active: bool = True


class ProviderUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    base_url: str | None = Field(None, pattern=r"^https?://", max_length=500)
    is_active: bool | None = None


class InstalledModelOut(BaseModel):
    tag: str
    size_bytes: int
    registered: bool  # déjà déclaré dans Jarvis ?
