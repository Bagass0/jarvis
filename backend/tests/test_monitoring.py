from datetime import UTC, datetime, timedelta

from app.services.monitoring import human_duration, provider_transition, threshold_transition
from app.services.monitoring_queries import RANGES, bucket_start, time_buckets


def test_provider_transition() -> None:
    assert provider_transition(None, False) is None  # premier relevé : pas d'alerte
    assert provider_transition(True, True) is None
    assert provider_transition(True, False) == "down"
    assert provider_transition(False, True) == "up"


def test_threshold_transition_has_hysteresis() -> None:
    assert threshold_transition(False, 89.9) is None
    assert threshold_transition(False, 90) == "raised"
    assert threshold_transition(True, 87) is None  # entre 85 et 90 : l'alerte reste active
    assert threshold_transition(True, 84.9) == "cleared"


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


def test_bucket_start_aligns_like_date_bin() -> None:
    moment = datetime(2026, 11, 30, 15, 7, 42, tzinfo=UTC)
    assert bucket_start(moment, timedelta(minutes=15)) == datetime(2026, 11, 30, 15, 0, tzinfo=UTC)
    assert bucket_start(moment, timedelta(hours=6)) == datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
