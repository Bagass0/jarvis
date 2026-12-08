"""Analyse de capacité : chaque modèle est-il adapté à sa machine, faut-il faire évoluer la machine ?

Fonctions pures (sans base de données) : faciles à tester et à faire évoluer.
"""

from collections.abc import Iterable, Mapping

from app.schemas.monitoring import FindingOut, MetricOut, ModelFitOut, VerdictOut
from app.services.metrics_catalog import METRICS_BY_KEY, MetricDef, Status

_ORDER: dict[Status, int] = {"unknown": 0, "ok": 1, "warning": 2, "critical": 3}


def worst(statuses: Iterable[Status]) -> Status:
    result: Status = "unknown"
    for status in statuses:
        if _ORDER[status] > _ORDER[result]:
            result = status
    return result


def model_fit(
    tokens_per_second: float | None, speed: MetricDef = METRICS_BY_KEY["speed"]
) -> tuple[Status, str, list[str]]:
    """Verdict pour un modèle, d'après sa vitesse de génération : (statut, libellé, raisons)."""
    if tokens_per_second is None:
        return "unknown", "Pas encore utilisé", ["Aucune donnée sur la période."]
    status = speed.status(tokens_per_second)
    suffix = {"critical": " : trop lent pour un usage confortable.", "warning": " : un peu lent."}
    value = f"{tokens_per_second:.1f}".replace(".", ",")  # notation française
    label = {"ok": "Adapté", "warning": "Limite", "critical": "Trop lent", "unknown": "Pas encore utilisé"}[status]
    return status, label, [f"{value} tok/s en moyenne{suffix.get(status, '.')}"]


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.0f} %"


def compute_verdict(
    metrics: Mapping[str, MetricOut],
    models: list[ModelFitOut],
    is_docker_desktop: bool,
    data_hours: float,
) -> VerdictOut:
    """Faut-il faire évoluer la machine ? Synthèse des signaux de saturation sur la période."""
    findings: list[FindingOut] = []

    def metric(key: str) -> MetricOut | None:
        m = metrics.get(key)
        return m if m is not None and m.available else None

    # Mémoire : la pression mémoire de macOS quand elle est mesurée, sinon la mémoire utilisée
    if (m := metric("memory_pressure") or metric("memory")) and m.warning is not None and (
        m.within_pct is not None and m.within_pct < 90
    ):
        findings.append(FindingOut(
            level="critical" if (m.extreme or 0) >= (m.critical or 101) else "warning",
            title="Mémoire souvent saturée",
            detail=f"{m.label} au-dessus de {m.warning:g} % pendant {100 - m.within_pct:.0f} % du "
            f"temps (maximum {_pct(m.extreme)}).",
            advice="Ajouter de la RAM, ou utiliser des modèles plus petits / un contexte plus court.",
        ))
    if (m := metric("swap_activity")) and m.within_pct is not None and m.within_pct < 95:
        findings.append(FindingOut(
            level="critical" if m.within_pct < 80 else "warning",
            title="La machine écrit sur le swap",
            detail=f"De la mémoire part sur le disque pendant {100 - m.within_pct:.0f} % du temps : "
            "la mémoire vive ne suffit pas, tout ralentit.",
            advice="Ajouter de la RAM, réduire la mémoire réservée à Docker ou à vLLM, ou un modèle plus petit.",
        ))
    if (m := metric("cpu")) and m.within_pct is not None and m.within_pct < 80:
        findings.append(FindingOut(
            level="warning",
            title="Processeur souvent saturé",
            detail=f"Au-dessus de {m.warning:g} % pendant {100 - m.within_pct:.0f} % du temps.",
            advice="Vérifier que les modèles tournent sur le GPU ; sinon, plus de cœurs.",
        ))
    if (m := metric("disk")) and m.status in ("warning", "critical"):
        findings.append(FindingOut(
            level=m.status,
            title="Disque presque plein",
            detail=f"{_pct(m.value)} utilisés : les documents et les poids de nouveaux modèles pourraient ne plus tenir.",
            advice="Supprimer des poids de modèles inutilisés (cache Hugging Face) ou agrandir le disque.",
        ))
    if (m := metric("gpu_temp")) and m.extreme is not None and m.warning is not None and m.extreme >= m.warning:
        findings.append(FindingOut(
            level="warning",
            title="GPU chaud",
            detail=f"Jusqu'à {m.extreme:.0f} °C : au-delà de ~85 °C, le GPU ralentit.",
            advice="Vérifier la ventilation de la machine.",
        ))

    if (m := metric("ttft")) and m.status in ("warning", "critical") and m.value is not None:
        findings.append(FindingOut(
            level="warning",
            title="Les réponses mettent du temps à démarrer",
            detail=f"{m.value / 1000:.0f} s en moyenne avant le premier mot (lecture de la question, "
            "de l'historique et des documents).",
            advice="Garder le modèle par défaut (sans « Réflexion ») pour les questions simples, ou une "
            "machine avec un GPU plus puissant.",
        ))

    for model in models:
        if model.status in ("warning", "critical"):
            findings.append(FindingOut(
                level=model.status,
                title=f"{model.display_name or model.tag} : {model.verdict.lower()} pour « {model.provider_name} »",
                detail=" ".join(model.reasons),
                advice="Préférer un modèle plus petit, ou une machine avec un GPU plus puissant.",
            ))

    notes: list[str] = []
    if is_docker_desktop:
        notes.append(
            "Sur Mac, la « machine » mesurée est la machine virtuelle de Docker : la RAM et le GPU du "
            "Mac lui-même ne sont pas visibles sans l'agent de mesure du Mac (make host-agent). Les "
            "verdicts par modèle s'appuient sur la vitesse des réponses et restent fiables."
        )
    if data_hours < 1:
        notes.append("Moins d'une heure de relevés : verdict provisoire, à confirmer avec l'usage.")

    status = worst(f.level for f in findings) if findings else "ok"
    headline = {
        "ok": "La machine est bien dimensionnée pour l'usage actuel.",
        "warning": "La machine arrive à ses limites sur certains points.",
        "critical": "La machine est sous-dimensionnée pour l'usage actuel.",
        "unknown": "Pas assez de données pour conclure.",
    }[status]
    order = {"critical": 0, "warning": 1, "ok": 2, "unknown": 3}
    findings.sort(key=lambda f: order[f.level])
    return VerdictOut(status=status, headline=headline, findings=findings, notes=notes)
