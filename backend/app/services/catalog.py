"""Lecture du catalogue de modèles (app/catalog.yaml) : nom affiché, capacités et réglages de chaque
modèle servi par vLLM (le serveur ne les donne pas)."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from app.models.llm import ModelCategory
from app.schemas.llm import ModelParams

CATALOG_PATH = Path(__file__).resolve().parent.parent / "catalog.yaml"


DefaultRole = Literal["strong", "fast", "embedding"]
Platform = Literal["mac", "nvidia"]


class ServeSpec(BaseModel):
    """De quoi lancer le modèle sur une machine (Administration › Modèles › « Lancer »)."""

    names: list[str]  # noms servis (--served-model-name)
    mac: str | None = None  # poids au format MLX (vllm-metal)
    nvidia: str | None = None  # poids pour GPU NVIDIA
    args: list[str] = Field(default_factory=list)  # options vLLM ({templates} : dossier vllm/templates)
    nvidia_args: list[str] = Field(default_factory=list)  # options en plus sur NVIDIA
    memory_gb: dict[Platform, float] = Field(default_factory=dict)  # poids + marge, par machine

    def weights(self, platform: Platform) -> str | None:
        return self.mac if platform == "mac" else self.nvidia

    def vllm_args(self, platform: Platform) -> list[str]:
        return self.args + (self.nvidia_args if platform == "nvidia" else [])


class CatalogEntry(BaseModel):
    tag: str
    display_name: str
    description: str = ""
    category: ModelCategory = ModelCategory.CHAT
    # Rôle par défaut : liste par ordre de préférence (le 1er rôle encore libre est pris)
    default: DefaultRole | list[DefaultRole] | None = None
    enabled: bool = True
    params: ModelParams = Field(default_factory=ModelParams)
    # Ce que sait faire le modèle (le serveur ne le dit pas) : tools, thinking, vision, embedding
    capabilities: list[str] = Field(default_factory=list)
    serve: ServeSpec | None = None

    @property
    def defaults(self) -> list[DefaultRole]:
        if self.default is None:
            return []
        return self.default if isinstance(self.default, list) else [self.default]


def load_catalog(path: Path = CATALOG_PATH) -> list[CatalogEntry]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [CatalogEntry.model_validate(entry) for entry in data.get("models") or []]
