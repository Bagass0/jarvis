"""Lancer un autre modèle de chat sur la machine (Administration › Modèles › « Lancer sur cette machine »).

Jarvis ne pilote ni Docker ni le Mac : il écrit le modèle voulu dans un dossier partagé avec le
gardien de l'instance de chat (scripts/vllm_slot.py), qui arrête le modèle en cours (ses fichiers
restent sur le disque) et lance le nouveau ; vLLM télécharge les poids au premier lancement. Le
gardien écrit l'avancement à côté (chat.status.json), lu ici.

Un seul modèle par instance : le nouveau remplace l'ancien. Les rôles « Rapide » (modèle par
défaut) et « Fort » ne bougent pas : ils se règlent dans Administration › Modèles.
"""

import json
import time
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.llm import LLMModel
from app.models.monitoring import SystemSample
from app.services.catalog import CatalogEntry, Platform, ServeSpec, load_catalog

REQUEST = "chat.json"
STATUS = "chat.status.json"


class LaunchError(Exception):
    pass


def _slot() -> tuple[Path, Platform] | None:
    settings = get_settings()
    if not settings.vllm_slot_dir or not settings.vllm_platform:
        return None
    return Path(settings.vllm_slot_dir), settings.vllm_platform


def available() -> bool:
    """Lancement possible sur cette machine (dossier du gardien et type de machine configurés)."""
    return _slot() is not None


def spec_for(tag: str, catalog: list[CatalogEntry] | None = None) -> ServeSpec | None:
    """Comment lancer ce modèle sur cette machine (lui ou le modèle dont il est un alias)."""
    slot = _slot()
    if slot is None:
        return None
    for entry in catalog if catalog is not None else load_catalog():
        if entry.serve and tag in entry.serve.names and entry.serve.weights(slot[1]):
            return entry.serve
    return None


def _read(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def status() -> dict[str, Any] | None:
    """Avancement du lancement en cours ou du dernier : state, names, weights, message, since."""
    slot = _slot()
    if slot is None:
        return None
    current = _read(slot[0] / STATUS)
    wanted = _read(slot[0] / REQUEST)
    if wanted and (not current or current.get("weights") != wanted.get("weights")):
        # Demande écrite, pas encore vue par le gardien (il regarde toutes les 2 s)
        return {**wanted, "state": "starting", "message": "Demande envoyée…", "since": time.time()}
    return current


async def machine_memory_gb(db: AsyncSession) -> float | None:
    """Mémoire utilisable par les modèles : celle du GPU NVIDIA, ou toute la mémoire du Mac."""
    slot = _slot()
    sample = await db.scalar(select(SystemSample).order_by(SystemSample.id.desc()).limit(1))
    if slot is None or sample is None:
        return None
    total = sample.gpu_mem_total_bytes if slot[1] == "nvidia" else sample.mem_total_bytes
    return round(total / 1e9, 1) if total else None


def launch(model: LLMModel) -> dict[str, Any]:
    """Demande au gardien de lancer ce modèle (à la place du modèle de chat en cours)."""
    slot = _slot()
    spec = spec_for(model.tag)
    if slot is None or spec is None:
        raise LaunchError("Ce modèle ne peut pas être lancé sur cette machine.")
    folder, platform = slot
    request = {"weights": spec.weights(platform), "names": spec.names, "args": spec.vllm_args(platform)}
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / (REQUEST + ".tmp")
    tmp.write_text(json.dumps(request, ensure_ascii=False))
    tmp.replace(folder / REQUEST)  # atomique : le gardien ne lit jamais un fichier à moitié écrit
    return status() or request
