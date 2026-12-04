from datetime import UTC, datetime, timedelta

from app.schemas.monitoring import MetricOut, ModelFitOut
from app.services.capacity import compute_verdict, model_fit, worst
from app.services.metrics_catalog import METRICS_BY_KEY, MetricDef, thresholds_for
from app.services.monitoring import (
    AlertTracker,
    RateMeter,
    Reading,
    average_readings,
    human_duration,
    provider_transition,
    sustained_samples,
)
from app.services.monitoring_queries import RANGES, bucket_start, time_buckets

SPEED = MetricDef("speed", "llm", "Vitesse", "tok/s", "", "below", 10, 5)


def test_provider_transition() -> None:
    assert provider_transition(None, False) is None  # premier relevé : pas d'alerte
    assert provider_transition(True, True) is None
    assert provider_transition(True, False) == "down"
    assert provider_transition(False, True) == "up"


def test_thresholds_both_directions() -> None:
    memory = MetricDef("memory", "machine", "Mémoire", "%", "", "above", 80, 90)
    assert [memory.status(v) for v in (50, 80, 95, None)] == ["ok", "warning", "critical", "unknown"]
    assert [SPEED.status(v) for v in (20, 8, 3)] == ["ok", "warning", "critical"]
    assert memory.within(79) and not memory.within(85)


def test_alert_needs_three_consecutive_samples() -> None:
    tracker = AlertTracker()
    assert tracker.update("warning") is None  # un pic isolé…
    assert tracker.update("ok") is None  # … ne déclenche rien
    assert [tracker.update("warning") for _ in range(3)] == [None, None, "warning"]
    assert [tracker.update("ok") for _ in range(3)] == [None, None, "ok"]


def test_gpu_alert_ignores_a_single_answer() -> None:
    # Le GPU est à ~100 % pendant chaque réponse : une réponse d'une minute n'alerte pas
    tracker = AlertTracker(required=sustained_samples(METRICS_BY_KEY["gpu_util"], 10))
    assert tracker.required == 30  # 5 min à un relevé toutes les 10 s
    assert all(tracker.update("critical") is None for _ in range(6))
    assert tracker.update("ok") is None and tracker.level == "ok"


def _reading(cpu: float | None, mem: int, *, host: bool = True) -> Reading:
    return Reading(
        at=datetime.now(UTC), host=host, machine_label="Mac", cpu_count=8, cpu_percent=cpu,
        mem_used_bytes=mem, mem_total_bytes=100, swap_used_bytes=None, swap_total_bytes=None,
        swap_out_bytes_per_s=None, memory_pressure_percent=None,
        disk_used_bytes=1, disk_total_bytes=2, net_rx_bytes_per_s=None, net_tx_bytes_per_s=None,
        gpu_util_percent=cpu, gpu_mem_used_bytes=None, gpu_mem_total_bytes=None, gpu_temp_c=None,
        gpu_name=None,
    )


def test_history_sample_averages_live_readings() -> None:
    summary = average_readings([_reading(10, 40), _reading(None, 45), _reading(50, 50)])
    assert summary.cpu_percent == 30 and summary.gpu_util_percent == 30  # charge : moyenne
    assert summary.mem_used_bytes == 50  # mémoire : dernière valeur
    # Mesures d'une autre machine (agent du Mac arrêté puis relancé) : pas mélangées
    assert average_readings([_reading(90, 1, host=False), _reading(20, 1)]).cpu_percent == 20


def test_rate_meter() -> None:
    meter = RateMeter()
    assert meter.rate("rx", 1000) is None  # premier compteur : pas encore de débit
    meter.previous["rx"] = (meter.previous["rx"][0] - 2, 1000)  # 2 s plus tôt
    assert 900 < (meter.rate("rx", 3000) or 0) <= 1000
    assert meter.rate("rx", None) is None and "rx" not in meter.previous


def test_swap_and_memory_thresholds() -> None:
    linux, mac = thresholds_for(False), thresholds_for(True)
    assert linux["memory"].status(97) == "critical"
    assert mac["memory"].status(97) == "ok"  # sur Mac, c'est la pression mémoire qui compte
    assert mac["memory_pressure"].status(85) == "warning"
    assert linux["swap"].status(10**10) == "ok"  # swap occupé : simple information
    assert linux["swap_activity"].status(0) == "ok" and linux["swap_activity"].status(20 * 1024**2) == "critical"


def test_model_fit_verdicts() -> None:
    assert model_fit(None, None, None, SPEED)[1] == "Pas encore utilisé"
    assert model_fit(1.0, True, 22.0, SPEED)[:2] == ("ok", "Adapté")
    assert model_fit(0.7, True, 12.0, SPEED)[:2] == ("warning", "Limite")  # déborde un peu
    assert model_fit(0.3, True, 4.0, SPEED)[:2] == ("critical", "Trop lourd")
    status, label, reasons = model_fit(0.0, False, 3.0, SPEED)  # serveur sans GPU
    assert (status, label) == ("critical", "Trop lent")
    assert "pas de GPU" in reasons[0]


def _metric(key: str, **values: object) -> MetricOut:
    definition = METRICS_BY_KEY[key]
    base = dict(
        key=key, section=definition.section, label=definition.label, unit=definition.unit,
        description="", direction=definition.direction, warning=definition.warning,
        critical=definition.critical, available=True, value=None, value_kind="current",
        average=None, extreme=None, status="ok", within_pct=100.0, series=[],
    )
    base.update(values)
    return MetricOut(**base)  # type: ignore[arg-type]


def test_verdict_ok_then_memory_pressure() -> None:
    healthy = {"memory": _metric("memory", within_pct=99.0, extreme=70.0)}
    verdict = compute_verdict(healthy, [], False, False, 24)
    assert verdict.status == "ok" and not verdict.findings

    saturated = {"memory": _metric("memory", within_pct=60.0, extreme=97.0)}
    verdict = compute_verdict(saturated, [], False, True, 0.5)
    assert verdict.status == "critical"
    assert verdict.findings[0].title == "Mémoire souvent saturée"
    assert len(verdict.notes) == 2  # Mac + peu de données


def test_verdict_flags_heavy_model_and_cpu_docker() -> None:
    heavy = ModelFitOut(
        provider_id=1, provider_name="Ollama Mac (GPU)", tag="gemma4:12b", display_name="Gemma 4 12B",
        size_bytes=8_000_000_000, gpu_share=0.6, requests=3, errors=0, avg_tokens_per_second=6.0,
        avg_ttft_ms=2000, status="warning", verdict="Limite",
        reasons=["40 % du modèle déborde sur le processeur, ce qui le ralentit."],
    )
    verdict = compute_verdict({}, [heavy], True, True, 5)
    assert verdict.status == "warning"
    titles = [f.title for f in verdict.findings]
    assert any("Gemma 4 12B" in t for t in titles)
    assert any("sans GPU" in t for t in titles)


def test_worst() -> None:
    assert worst([]) == "unknown"
    assert worst(["ok", "warning", "ok"]) == "warning"


def test_human_duration() -> None:
    assert human_duration(timedelta(seconds=20)) == "1 min"
    assert human_duration(timedelta(minutes=95)) == "1 h"
    assert human_duration(timedelta(days=3)) == "3 j"


def test_time_buckets_cover_the_whole_range() -> None:
    now = datetime(2026, 11, 30, 15, 7, 42, tzinfo=UTC)
    for window, bucket in RANGES.values():
        buckets = time_buckets(now, window, bucket)
        assert buckets[0] <= now - window < buckets[0] + bucket
        assert buckets[-1] <= now < buckets[-1] + bucket
        assert all(b2 - b1 == bucket for b1, b2 in zip(buckets, buckets[1:], strict=False))
        assert len(buckets) <= 200  # assez fin pour un graphique, sans le surcharger


def test_bucket_start_aligns_like_date_bin() -> None:
    moment = datetime(2026, 11, 30, 15, 7, 42, tzinfo=UTC)
    assert bucket_start(moment, timedelta(minutes=10)) == datetime(2026, 11, 30, 15, 0, tzinfo=UTC)
    assert bucket_start(moment, timedelta(hours=12)) == datetime(2026, 11, 30, 12, 0, tzinfo=UTC)


def test_verdict_explains_slow_start_and_busy_gpu() -> None:
    slow = {"ttft": _metric("ttft", value=17000.0, status="critical")}
    busy_gpu = _metric("gpu_activity", within_pct=60.0, extreme=100.0, status="warning")
    verdict = compute_verdict(slow, [], False, True, 24, [("Ollama Mac (GPU)", busy_gpu)], avg_load_ms=8000)
    titles = [f.title for f in verdict.findings]
    assert "Les réponses mettent du temps à démarrer" in titles
    assert any("GPU très sollicité" in t for t in titles)
    slow_finding = next(f for f in verdict.findings if f.title.startswith("Les réponses"))
    assert "8 s de chargement" in slow_finding.detail
