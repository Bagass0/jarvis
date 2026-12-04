"""Catalogue des mesures du monitoring et de leurs points de surveillance (seuils).

Chaque mesure a un seuil « Attention » et un seuil « Critique », fixés ici d'après ce qui gêne
réellement Jarvis (non réglables). `direction` indique le sens du danger :
  - "above" : trop haut = mauvais (mémoire, délai…)
  - "below" : trop bas = mauvais (vitesse de génération)
"""

from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Literal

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
    # Mesure jugée sur la durée : statut = moyenne sur cette fenêtre, alerte après autant de
    # dépassement continu (ex : le GPU, à ~100 % pendant chaque réponse, ce qui est normal)
    sustain: timedelta | None = None

    def status(self, value: float | None) -> Status:
        if value is None:
            return "unknown"
        sign = {"above": 1, "below": -1}.get(self.direction or "", 0)
        if sign and self.critical is not None and sign * value >= sign * self.critical:
            return "critical"
        if sign and self.warning is not None and sign * value >= sign * self.warning:
            return "warning"
        return "ok"

    def within(self, value: float) -> bool:
        """Dans les seuils = en deçà du seuil « Attention »."""
        return self.status(value) == "ok"


METRICS: tuple[MetricDef, ...] = (
    # --- Machine : les ressources du serveur
    MetricDef("cpu", "machine", "Processeur", "percent",
              "Charge moyenne de tous les cœurs entre deux relevés.", "above", 85, 95),
    MetricDef("memory", "machine", "Mémoire", "percent",
              "Mémoire vive utilisée (le cache libérable n'est pas compté). Sur Mac, une mémoire "
              "très remplie est normale : c'est la « pression mémoire » qui compte.",
              "above", 85, 95),
    MetricDef("memory_pressure", "machine", "Pression mémoire", "percent",
              "Indicateur de macOS (Moniteur d'activité) : à quel point le Mac manque de mémoire. "
              "Au-dessus de 80 %, il compresse et écrit sur le disque, et tout ralentit.",
              "above", 80, 90),
    MetricDef("swap_activity", "machine", "Écriture du swap", "bytes_per_s",
              "Mémoire poussée sur le disque, en ce moment. Le vrai signal d'un manque de RAM : "
              "à zéro, la RAM suffit, même si du swap est occupé.",
              "above", 1024**2, 10 * 1024**2),
    MetricDef("swap", "machine", "Swap occupé", "bytes",
              "Mémoire mise sur le disque lors de pics passés. Le système ne la libère que peu à "
              "peu : un swap occupé n'est pas grave tant que « Écriture du swap » reste à zéro."),
    MetricDef("disk", "machine", "Espace disque", "percent",
              "Disque des modèles téléchargés et des données.", "above", 85, 95),
    MetricDef("network", "machine", "Réseau", "bytes_per_s",
              "Débit entrant + sortant de la machine (téléchargements de modèles, utilisateurs)."),
    # --- GPU mesuré directement : NVIDIA (Linux), ou puce Apple via l'agent du Mac
    MetricDef("gpu_util", "gpu", "Utilisation du GPU", "percent",
              "Part du temps où le GPU calcule, mesurée sur le GPU lui-même. ~100 % pendant "
              "qu'une réponse s'écrit : c'est normal. Les seuils portent sur la moyenne des 5 "
              "dernières minutes : au-dessus, le GPU ne suffit plus et les demandes attendent.",
              "above", 90, 98, sustain=timedelta(minutes=5)),
    MetricDef("gpu_memory", "gpu", "Mémoire utilisée par le GPU", "percent",
              "Part de la mémoire du GPU occupée, surtout par le modèle d'IA chargé. Pleine n'est "
              "pas un problème ; un modèle qui ne tient pas déborde sur le processeur (voir "
              "« Modèles »). Sur Mac, pas de mémoire vidéo séparée : le GPU prend sa mémoire dans "
              "la RAM, et le pourcentage porte sur toute la RAM du Mac."),
    MetricDef("gpu_temp", "gpu", "Température GPU", "celsius",
              "Au-delà de ~85 °C, le GPU ralentit pour se protéger. Non mesurée sur Mac.",
              "above", 83, 90),
    # --- GPU vu par Ollama (par serveur) : quand le GPU n'est pas mesuré directement
    MetricDef("gpu_activity", "gpu", "Activité estimée du GPU", "percent",
              "Estimation, faute de mesure directe du GPU : part du temps passé à générer des "
              "réponses (chargement compris). Au-delà de 70 % en continu, les demandes "
              "commencent à attendre leur tour.", "above", 70, 90),
    MetricDef("gpu_vram", "gpu", "Modèles en mémoire GPU", "bytes",
              "Mémoire GPU occupée par les modèles chargés, telle que rapportée par Ollama. "
              "Un modèle qui ne tient pas entièrement déborde sur le processeur (voir « Modèles »)."),
    # --- IA : ce que vivent les utilisateurs
    MetricDef("ttft", "ia", "Délai avant le 1er mot", "ms",
              "Temps entre l'envoi d'un message et le premier mot affiché : chargement du modèle "
              "et lecture de la question, de l'historique et des documents.",
              "above", 10000, 30000),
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


# Sur Mac, une mémoire très remplie est normale (cache, compression) : on juge la pression mémoire
MAC_INFO_ONLY = ("memory",)


def thresholds_for(host_measured: bool) -> dict[str, MetricDef]:
    """Mesures avec leurs seuils, sans ceux qui ne veulent rien dire sur un Mac."""
    if not host_measured:
        return METRICS_BY_KEY
    return {
        **METRICS_BY_KEY,
        **{k: replace(METRICS_BY_KEY[k], warning=None, critical=None) for k in MAC_INFO_ONLY},
    }
