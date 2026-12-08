#!/usr/bin/env python3
"""Gardien de l'instance vLLM de chat : la fait tourner et change de modèle à la demande de Jarvis.

Jarvis (Administration › Modèles › « Lancer sur cette machine ») écrit le modèle voulu dans un
fichier JSON partagé ; ce gardien le voit, arrête le modèle en cours et lance le nouveau (vLLM
télécharge ses poids au premier lancement). Il écrit l'avancement à côté, que Jarvis affiche.
Un seul modèle de chat à la fois : le nouveau remplace l'ancien (mémoire).

    python3 scripts/vllm_slot.py --dir DOSSIER --port 8101 --memory 0.68 --context 8192 \
        --weights mlx-community/Qwen3.5-9B-4bit --names qwen3.5-9b -- [options vLLM]

- Mac : lancé comme service de session par « make vllm » (ligne marquée « slot » du fichier
  vllm/*.conf), dossier partagé ~/Library/Application Support/Jarvis/slot ;
- Linux + NVIDIA : commande du conteneur vllm-chat, dossier partagé = volume Docker « vllm_slot ».

Fichiers du dossier :
- chat.json        demandé par Jarvis : {"weights", "names": [...], "args": [...]} (absent = modèle par défaut)
- chat.status.json écrit ici : {"state": starting|ready|error, "weights", "names", "message", "since"}
- chat.log         journal de vLLM (le message d'avancement en est la dernière ligne utile)

Python standard uniquement : tourne avec le Python du Mac comme dans l'image vLLM.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

POLL = 2  # secondes
RETRY = 30  # après un arrêt inattendu de vLLM
# Lignes du journal sans intérêt pour suivre l'avancement
NOISE = ("GET /", "POST /", "Redirects are currently not supported", "FutureWarning", "warnings.warn")


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def write_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False))
    tmp.replace(path)  # atomique : Jarvis ne lit jamais un fichier à moitié écrit


def last_line(log: Path) -> str:
    """Dernière ligne utile du journal (téléchargement, chargement, erreur…)."""
    try:
        with log.open("rb") as f:
            f.seek(max(0, log.stat().st_size - 8192))
            lines = f.read().decode("utf-8", "replace").replace("\r", "\n").splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        line = line.strip()
        if line and not any(noise in line for noise in NOISE):
            return line[-300:]
    return ""


def healthy(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as response:
            return response.status == 200
    except OSError:
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dir", required=True, type=Path)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--memory", required=True)
    parser.add_argument("--context", required=True)
    parser.add_argument("--weights", required=True, help="modèle par défaut (sans chat.json)")
    parser.add_argument("--names", required=True, help="noms servis par défaut, séparés par des virgules")
    parser.add_argument("--vllm", default=shutil.which("vllm") or "/opt/homebrew/bin/vllm")
    parser.add_argument("--templates", default="", help="dossier des modèles de conversation ({templates})")
    parser.add_argument("default_args", nargs=argparse.REMAINDER, help="options vLLM par défaut, après --")
    opts = parser.parse_args()
    default = {
        "weights": opts.weights,
        "names": opts.names.split(","),
        "args": [a for a in opts.default_args if a != "--"],
    }
    opts.dir.mkdir(parents=True, exist_ok=True)
    request_file, status_file, log = opts.dir / "chat.json", opts.dir / "chat.status.json", opts.dir / "chat.log"

    process: subprocess.Popen | None = None
    current: dict | None = None
    retry_at = 0.0

    def status(state: str, message: str = "") -> None:
        write_json(status_file, {**(current or {}), "state": state, "message": message, "since": time.time()})

    def stop() -> None:
        nonlocal process
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=60)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        process = None

    def stop_and_exit(*_: object) -> None:
        stop()
        sys.exit(0)

    signal.signal(signal.SIGTERM, stop_and_exit)
    signal.signal(signal.SIGINT, stop_and_exit)

    while True:
        wanted = read_json(request_file) or default
        if wanted != current:  # nouveau modèle demandé (ou premier lancement)
            stop()
            current, retry_at = wanted, 0.0
        if process is None and time.time() >= retry_at:
            with log.open("ab") as out:
                out.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} lancement de {current['weights']}\n".encode())
            process = subprocess.Popen(
                [opts.vllm, "serve", current["weights"], "--host", "0.0.0.0", "--port", str(opts.port),
                 "--gpu-memory-utilization", opts.memory, "--max-model-len", opts.context,
                 "--served-model-name", *current["names"],
                 *(a.replace("{templates}", opts.templates) for a in current.get("args", []))],
                stdout=log.open("ab"), stderr=subprocess.STDOUT,
            )
            status("starting", "Lancement…")
        elif process is not None:
            code = process.poll()
            if code is not None:  # vLLM s'est arrêté : on garde l'erreur affichée, on réessaie plus tard
                status("error", last_line(log) or f"vLLM s'est arrêté (code {code}).")
                process, retry_at = None, time.time() + RETRY
            elif healthy(opts.port):
                if (read_json(status_file) or {}).get("state") != "ready":
                    status("ready", "Prêt.")
            else:
                status("starting", last_line(log) or "Chargement…")
        time.sleep(POLL)


if __name__ == "__main__":
    main()
