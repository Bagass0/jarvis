"""Lancer un autre modèle de chat : choix des poids selon la machine, demande au gardien, avancement."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import model_launcher
from app.services.catalog import load_catalog


def configure(monkeypatch: pytest.MonkeyPatch, folder: Path | None, platform: str | None) -> None:
    settings = SimpleNamespace(vllm_slot_dir=str(folder) if folder else None, vllm_platform=platform)
    monkeypatch.setattr(model_launcher, "get_settings", lambda: settings)


def test_unavailable_without_slot(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch, None, None)
    assert not model_launcher.available()
    assert model_launcher.spec_for("gemma-4-31b") is None
    assert model_launcher.status() is None


@pytest.mark.parametrize(
    ("platform", "weights"),
    [("mac", "mlx-community/gemma-4-31B-it-qat-4bit"), ("nvidia", "google/gemma-4-31B-it-qat-w4a16-ct")],
)
def test_weights_depend_on_machine(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, platform: str, weights: str) -> None:
    configure(monkeypatch, tmp_path, platform)
    spec = model_launcher.spec_for("gemma-4-31b")
    assert spec is not None and spec.weights(platform) == weights
    assert spec.names == ["gemma-4-31b"]


def test_nvidia_only_options(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    configure(monkeypatch, tmp_path, "nvidia")
    spec = model_launcher.spec_for("mistral-small-3.2-24b")
    assert "--tokenizer-mode" in spec.vllm_args("nvidia")
    assert "--tokenizer-mode" not in spec.vllm_args("mac")


def test_every_launchable_model_is_in_the_catalog() -> None:
    """Chaque nom servi par un modèle lançable a sa fiche (nom affiché, capacités, réglages)."""
    catalog = load_catalog()
    tags = {entry.tag for entry in catalog}
    for entry in catalog:
        if entry.serve:
            assert entry.serve.names[0] == entry.tag
            assert set(entry.serve.names) <= tags
            assert entry.serve.mac and entry.serve.nvidia
            assert {"mac", "nvidia"} <= set(entry.serve.memory_gb)


def test_status_before_the_keeper_sees_the_request(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    configure(monkeypatch, tmp_path, "mac")
    (tmp_path / "chat.status.json").write_text(
        json.dumps({"weights": "old", "names": ["qwen3.5-9b"], "state": "ready", "message": "Prêt.", "since": 1})
    )
    assert model_launcher.status()["state"] == "ready"
    (tmp_path / "chat.json").write_text(json.dumps({"weights": "new", "names": ["qwen3.5-4b"], "args": []}))
    current = model_launcher.status()
    assert current["state"] == "starting" and current["names"] == ["qwen3.5-4b"]
