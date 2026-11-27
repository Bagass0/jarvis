"""Lecture du catalogue de modèles (app/catalog.yaml)."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from app.models.llm import ModelCategory
from app.schemas.llm import ModelParams

CATALOG_PATH = Path(__file__).resolve().parent.parent / "catalog.yaml"


class CatalogEntry(BaseModel):
    tag: str
    display_name: str
    description: str = ""
    category: ModelCategory = ModelCategory.CHAT
    default: Literal["strong", "fast", "embedding"] | None = None
    enabled: bool = True
    params: ModelParams = Field(default_factory=ModelParams)


def load_catalog(profile: str, path: Path = CATALOG_PATH) -> list[CatalogEntry]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    entries = (data.get("profiles") or {}).get(profile)
    if entries is None:
        raise ValueError(f"Profil de catalogue inconnu : {profile}")
    return [CatalogEntry.model_validate(entry) for entry in entries]
