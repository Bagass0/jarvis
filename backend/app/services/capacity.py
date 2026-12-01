"""Analyse de capacité : chaque modèle est-il adapté à sa machine, faut-il faire évoluer la machine ?

Fonctions pures (sans base de données) : faciles à tester et à faire évoluer.
"""

from collections.abc import Iterable, Mapping

from app.schemas.monitoring import FindingOut, MetricOut, ModelFitOut, VerdictOut
from app.services.metrics_catalog import Status, Thresholds

_ORDER: dict[Status, int] = {"unknown": 0, "ok": 1, "warning": 2, "critical": 3}


def worst(statuses: Iterable[Status]) -> Status:
    result: Status = "unknown"
    for status in statuses:
        if _ORDER[status] > _ORDER[result]:
            result = status
    return result


def model_fit(
    gpu_share: float | None,
    provider_has_gpu: bool | None,
    tokens_per_second: float | None,
    speed: Thresholds,
) -> tuple[Status, str, list[str]]:
    """Verdict pour un modèle : (statut, libellé, raisons)."""
    levels: list[Status] = []
    reasons: list[str] = []
    spilled = False

    if gpu_share is not None:
        if provider_has_gpu is False:
            reasons.append("Tourne entièrement sur le processeur : ce serveur n'a pas de GPU.")
        elif gpu_share < 0.5:
            spilled = True
            levels.append("critical")
            reasons.append(
                f"{(1 - gpu_share) * 100:.0f} % du modèle déborde sur le processeur : "
                "la mémoire GPU ne suffit pas."
            )
        elif gpu_share < 0.95:
            spilled = True
            levels.append("warning")
            reasons.append(
                f"{(1 - gpu_share) * 100:.0f} % du modèle déborde sur le processeur, ce qui le ralentit."
            )
        else:
            reasons.append("Entièrement chargé sur le GPU.")

    if tokens_per_second is not None:
        status = speed.status(tokens_per_second)
        levels.append(status)
        suffix = {"critical": " : trop lent pour un usage confortable.", "warning": " : un peu lent."}
        speed = f"{tokens_per_second:.1f}".replace(".", ",")  # notation française
        reasons.append(f"{speed} tok/s en moyenne{suffix.get(status, '.')}")

    if not levels and gpu_share is None:
        return "unknown", "Pas encore utilisé", ["Aucune donnée sur la période."]
    status = worst(levels) if levels else "ok"
    label = {
        "ok": "Adapté",
        "warning": "Limite",
        "critical": "Trop lourd" if spilled else "Trop lent",
        "unknown": "Pas encore utilisé",
    }[status]
    return status, label, reasons


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.0f} %"


def compute_verdict(
    metrics: Mapping[str, MetricOut],
    models: list[ModelFitOut],
    primary_is_cpu_docker: bool,
    is_docker_desktop: bool,
    data_hours: float,
    gpu_activity: list[tuple[str, MetricOut]] | None = None,
    avg_load_ms: float | None = None,
) -> VerdictOut:
    """Faut-il faire évoluer la machine ? Synthèse des signaux de saturation sur la période."""
    findings: list[FindingOut] = []

    def metric(key: str) -> MetricOut | None:
        m = metrics.get(key)
        return m if m is not None and m.available else None

    if (m := metric("memory")) and m.within_pct is not None and m.within_pct < 90:
        findings.append(FindingOut(
            level="critical" if (m.extreme or 0) >= (m.critical or 101) else "warning",
            title="Mémoire souvent saturée",
            detail=f"Au-dessus de {m.warning:g} % pendant {100 - m.within_pct:.0f} % du temps "
            f"(maximum {_pct(m.extreme)}).",
            advice="Ajouter de la RAM, ou utiliser des modèles plus petits / un contexte plus court.",
        ))
    if (m := metric("swap")) and m.average is not None and m.warning is not None and m.average >= m.warning:
        findings.append(FindingOut(
            level=m.status if m.status in ("warning", "critical") else "warning",
            title="La machine utilise le swap",
            detail=f"En moyenne {_pct(m.average)} du swap est occupé : la mémoire vive ne suffit pas.",
            advice="Ajouter de la RAM.",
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
            detail=f"{_pct(m.value)} utilisés : les prochains téléchargements de modèles pourraient échouer.",
            advice="Supprimer les modèles inutilisés (Administration › Modèles) ou agrandir le disque.",
        ))
    if (m := metric("gpu_memory")) and (
        (m.within_pct is not None and m.within_pct < 90) or m.status in ("warning", "critical")
    ):
        findings.append(FindingOut(
            level=m.status if m.status in ("warning", "critical") else "warning",
            title="Mémoire GPU saturée",
            detail=f"Maximum {_pct(m.extreme)} sur la période.",
            advice="Un GPU avec plus de mémoire, ou des modèles plus petits.",
        ))
    if (m := metric("gpu_temp")) and m.extreme is not None and m.warning is not None and m.extreme >= m.warning:
        findings.append(FindingOut(
            level="warning",
            title="GPU chaud",
            detail=f"Jusqu'à {m.extreme:.0f} °C : au-delà de ~85 °C, le GPU ralentit.",
            advice="Vérifier la ventilation de la machine.",
        ))

    if (m := metric("ttft")) and m.status in ("warning", "critical") and m.value is not None:
        loading = (
            f", dont {avg_load_ms / 1000:.0f} s de chargement du modèle en mémoire"
            if avg_load_ms and avg_load_ms >= 1000
            else ""
        )
        findings.append(FindingOut(
            level="warning",
            title="Les réponses mettent du temps à démarrer",
            detail=f"{m.value / 1000:.0f} s en moyenne avant le premier mot{loading}.",
            advice="Garder les modèles plus longtemps en mémoire (réglage « Garder en mémoire » dans "
            "Administration › Modèles, au prix de mémoire occupée), utiliser « Rapide » pour les "
            "questions simples, ou un modèle plus petit.",
        ))

    for server_name, m in gpu_activity or []:
        if m.within_pct is not None and m.within_pct < 80:
            findings.append(FindingOut(
                level="critical" if m.status == "critical" else "warning",
                title=f"GPU très sollicité sur « {server_name} »",
                detail=f"Activité au-dessus de {m.warning:g} % pendant {100 - m.within_pct:.0f} % du "
                f"temps (maximum {_pct(m.extreme)}) : les demandes attendent leur tour.",
                advice="Un GPU plus puissant, des modèles plus petits pour les tâches simples "
                "(bouton « Rapide »), ou un deuxième serveur Ollama pour répartir la charge.",
            ))

    for model in models:
        if model.status in ("warning", "critical"):
            findings.append(FindingOut(
                level=model.status,
                title=f"{model.display_name or model.tag} : {model.verdict.lower()} pour « {model.provider_name} »",
                detail=" ".join(model.reasons),
                advice="Un GPU avec plus de mémoire, ou un modèle plus petit (ex. une version 4B ou 9B)."
                if "déborde" in " ".join(model.reasons)
                else "Préférer un modèle plus petit, ou une machine avec un GPU plus puissant.",
            ))

    if primary_is_cpu_docker:
        findings.append(FindingOut(
            level="warning",
            title="Jarvis utilise « Ollama Docker » sur Mac, sans GPU",
            detail="Dans Docker, les modèles tournent sur le processeur du Mac : jusqu'à 20 fois plus lent.",
            advice="Basculer sur « Ollama Mac (GPU) » dans Administration › Serveurs.",
        ))

    notes: list[str] = []
    if is_docker_desktop:
        notes.append(
            "Sur Mac, la « machine » mesurée est la machine virtuelle de Docker : la RAM et le GPU du "
            "Mac lui-même ne sont pas visibles. Les verdicts par modèle s'appuient sur Ollama et "
            "restent fiables."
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
