"""Catalogue des mesures du monitoring et de leurs points de surveillance (seuils).

Chaque mesure a un seuil « Attention » et un seuil « Critique », réglables par un superAdmin
(table monitoring_thresholds). `direction` indique le sens du danger :
  - "above" : trop haut = mauvais (mémoire, délai…)
  - "below" : trop bas = mauvais (vitesse de génération)
"""

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.monitoring import MonitoringThreshold

Section = Literal["machine", "gpu", "ia", "serveurs"]
Unit = Literal["percent", "ms", "tps", "bytes", "bytes_per_s", "celsius", "count"]
Direction = Literal["above", "below"]
Status = Literal["ok", "warning", "critical", "unknown"]


@dataclass(frozen=True)
class MetricDef:
    key: str
    section: Section
    label: str
    unit: Unit
    description: str
    direction: Direction | None = None  # None = pas de seuil (simple suivi)
    warning: float | None = None
    critical: float | None = None


METRICS: tuple[MetricDef, ...] = (
    # --- Machine : les ressources du serveur
    MetricDef("cpu", "machine", "Processeur", "percent",
              "Charge moyenne de tous les cœurs entre deux relevés.", "above", 80, 95),
    MetricDef("memory", "machine", "Mémoire", "percent",
              "Mémoire vive réellement utilisée (le cache libérable n'est pas compté).",
              "above", 80, 90),
    MetricDef("swap", "machine", "Swap", "percent",
              "Mémoire débordée sur le disque. S'il est utilisé en continu, la machine manque de RAM.",
              "above", 20, 50),
    MetricDef("disk", "machine", "Espace disque", "percent",
              "Disque des données Docker : modèles téléchargés et base de données.", "above", 80, 90),
    MetricDef("network", "machine", "Réseau", "bytes_per_s",
              "Débit entrant + sortant de la machine (téléchargements de modèles, utilisateurs)."),
    MetricDef("gpu_util", "machine", "GPU", "percent",
              "Utilisation du GPU NVIDIA. Proche de 100 % en continu : le GPU est le goulot.",
              "above", 90, 98),
    MetricDef("gpu_memory", "machine", "Mémoire GPU", "percent",
              "Mémoire vidéo occupée. Pleine : les modèles débordent sur le processeur (lent).",
              "above", 85, 95),
    MetricDef("gpu_temp", "machine", "Température GPU", "celsius",
              "Au-delà de ~85 °C, le GPU ralentit pour se protéger.", "above", 80, 88),
    # --- GPU vu par Ollama (par serveur) : fonctionne aussi pour le GPU d'un Mac
    MetricDef("gpu_activity", "gpu", "Activité du GPU", "percent",
              "Part du temps où le GPU calcule des réponses, estimée à partir de la durée des "
              "générations (chargement compris). Au-delà de 70 % en continu, les demandes "
              "commencent à attendre leur tour.", "above", 70, 90),
    MetricDef("gpu_vram", "gpu", "Mémoire GPU utilisée", "bytes",
              "Mémoire GPU occupée par les modèles chargés, telle que rapportée par Ollama. "
              "Un modèle qui ne tient pas entièrement déborde sur le processeur (voir « Modèles »)."),
    # --- IA : ce que vivent les utilisateurs
    MetricDef("ttft", "ia", "Délai avant le 1er mot", "ms",
              "Temps entre l'envoi d'un message et le premier mot affiché, chargement du modèle compris.",
              "above", 5000, 15000),
    MetricDef("speed", "ia", "Vitesse de génération", "tps",
              "Tokens produits par seconde (~0,75 mot par token). Sous 10 tok/s, la lecture devance l'écriture.",
              "below", 10, 5),
    MetricDef("errors", "ia", "Taux d'erreur", "percent",
              "Part des réponses qui ont échoué (serveur injoignable, modèle absent…).", "above", 5, 20),
    MetricDef("requests", "ia", "Requêtes", "count", "Nombre de réponses générées."),
    MetricDef("db_latency", "ia", "Base de données", "ms",
              "Temps de réponse de PostgreSQL.", "above", 100, 500),
    # --- Serveurs Ollama (seuil commun à tous les serveurs)
    MetricDef("ollama_latency", "serveurs", "Temps de réponse d'Ollama", "ms",
              "Temps de réponse du serveur Ollama à une requête simple.", "above", 200, 1000),
)
METRICS_BY_KEY = {m.key: m for m in METRICS}


@dataclass(frozen=True)
class Thresholds:
    direction: Direction | None
    warning: float | None
    critical: float | None

    def status(self, value: float | None) -> Status:
        if value is None:
            return "unknown"
        if self.direction == "above":
            if self.critical is not None and value >= self.critical:
                return "critical"
            if self.warning is not None and value >= self.warning:
                return "warning"
        elif self.direction == "below":
            if self.critical is not None and value <= self.critical:
                return "critical"
            if self.warning is not None and value <= self.warning:
                return "warning"
        return "ok"

    def within(self, value: float) -> bool:
        """Dans les seuils = en deçà du seuil « Attention »."""
        return self.status(value) == "ok"


async def load_thresholds(db: AsyncSession) -> dict[str, Thresholds]:
    """Seuils effectifs : réglages du superAdmin, sinon valeurs par défaut."""
    overrides = {t.key: t for t in (await db.scalars(select(MonitoringThreshold))).all()}
    result = {}
    for metric in METRICS:
        override = overrides.get(metric.key)
        result[metric.key] = Thresholds(
            direction=metric.direction,
            warning=override.warning if override else metric.warning,
            critical=override.critical if override else metric.critical,
        )
    return result
