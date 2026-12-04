#!/usr/bin/env python3
"""Agent de mesure du Mac pour le monitoring de Jarvis.

Docker sur Mac tourne dans une machine virtuelle : il ne voit ni le GPU du Mac ni sa vraie
mémoire. Cet agent, lancé sur le Mac lui-même (make host-agent), lit ces mesures avec les outils
du système (sans droits administrateur) et les sert en JSON au worker de Jarvis :

    GET http://127.0.0.1:9101/metrics

Lecture seule, écoute uniquement en local. Python standard : aucune dépendance à installer.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("JARVIS_AGENT_PORT", "9101"))
VERSION = 2


def run(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def sysctl(name: str) -> str:
    return run("/usr/sbin/sysctl", "-n", name).strip()


# ---------------------------------------------------------------- informations fixes
MEM_TOTAL = int(sysctl("hw.memsize") or 0)
CHIP = sysctl("machdep.cpu.brand_string") or "Mac"
CPU_COUNT = int(sysctl("hw.ncpu") or 0) or os.cpu_count() or 0
MODEL_ID = sysctl("hw.model")  # ex : Mac14,3 (Mac mini M2), Mac14,2 (MacBook Air M2)


def model_name() -> str:
    if MODEL_ID.startswith("MacBookPro"):
        return "MacBook Pro"
    if MODEL_ID.startswith("MacBookAir"):
        return "MacBook Air"
    for prefix, name in (("Macmini", "Mac mini"), ("iMac", "iMac"), ("MacPro", "Mac Pro")):
        if MODEL_ID.startswith(prefix):
            return name
    # Puces Apple : identifiant générique « MacXX,Y » ; le nom commercial est dans system_profiler
    out = run("/usr/sbin/system_profiler", "SPHardwareDataType")
    match = re.search(r"Model Name:\s*(.+)", out)
    return match.group(1).strip() if match else "Mac"


LABEL = f"{model_name()} · {CHIP} · {round(MEM_TOTAL / 1024**3)} Go"


# ---------------------------------------------------------------- processeur (en continu)
class CpuSampler(threading.Thread):
    """`top` en continu (une ligne « CPU usage » par seconde) : charge réelle du Mac entier."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.percent: float | None = None

    def run(self) -> None:
        pattern = re.compile(r"CPU usage: ([\d.]+)% user, ([\d.]+)% sys")
        while True:
            try:
                proc = subprocess.Popen(
                    ["/usr/bin/top", "-l", "0", "-s", "1", "-n", "0"],
                    stdout=subprocess.PIPE, text=True,
                )
                first = True
                for line in proc.stdout:  # type: ignore[union-attr]
                    match = pattern.search(line)
                    if match:
                        if first:  # le premier relevé de top porte sur le démarrage : ignoré
                            first = False
                            continue
                        self.percent = float(match.group(1)) + float(match.group(2))
            except OSError:
                pass
            time.sleep(2)


CPU = CpuSampler()


# ---------------------------------------------------------------- lectures ponctuelles
def memory() -> dict[str, float | int | None]:
    """Mémoire utilisée (comme le Moniteur d'activité), pression mémoire et swap."""
    out = run("/usr/bin/vm_stat")
    page = re.search(r"page size of (\d+) bytes", out)
    size = int(page.group(1)) if page else 0
    pages = {k.strip(): int(v) for k, v in re.findall(r"^([^:\n]+):\s+(\d+)\.", out, re.M)}
    app = pages.get("Anonymous pages", 0) - pages.get("Pages purgeable", 0)
    used = app + pages.get("Pages wired down", 0) + pages.get("Pages occupied by compressor", 0)
    swap = re.search(r"total = ([\d.]+)M\s+used = ([\d.]+)M", sysctl("vm.swapusage"))
    level = sysctl("kern.memorystatus_level")  # % de mémoire disponible selon macOS
    return {
        "mem_used_bytes": used * size if size and pages else None,
        "memory_pressure_percent": 100 - int(level) if level.isdigit() else None,
        # Compteur cumulé : le worker en déduit l'écriture du swap en cours (octets/s)
        "swap_out_bytes": pages["Swapouts"] * size if size and "Swapouts" in pages else None,
        "swap_used_bytes": int(float(swap.group(2)) * 1024**2) if swap else None,
        "swap_total_bytes": int(float(swap.group(1)) * 1024**2) if swap else None,
    }


def gpu() -> dict[str, float | int | None]:
    """GPU Apple : taux d'utilisation et mémoire (unifiée) qu'il occupe, via ioreg."""
    out = run("/usr/sbin/ioreg", "-r", "-d", "1", "-c", "IOAccelerator")
    util = re.search(r'"Device Utilization %"=(\d+)', out)
    mem = re.search(r'"In use system memory"=(\d+)', out)
    name = re.search(r'"model"\s*=\s*"([^"]+)"', out)
    return {
        "gpu_util_percent": float(util.group(1)) if util else None,
        "gpu_mem_used_bytes": int(mem.group(1)) if mem else None,
        "gpu_mem_total_bytes": MEM_TOTAL if mem else None,  # mémoire unifiée, partagée avec le processeur
        "gpu_name": name.group(1) if name else CHIP,
    }


def network() -> tuple[int | None, int | None]:
    """Octets reçus / envoyés depuis le démarrage, interfaces physiques (en0, en1…)."""
    rx = tx = 0
    found = False
    for line in run("/usr/sbin/netstat", "-ibn").splitlines():
        fields = line.split()
        if len(fields) >= 10 and fields[0].startswith("en") and "<Link#" in fields[2]:
            try:
                rx += int(fields[-5])
                tx += int(fields[-2])
                found = True
            except ValueError:
                continue
    return (rx, tx) if found else (None, None)


def disk() -> tuple[int | None, int | None]:
    # « / » est le volume système scellé : les données (et les modèles) sont sur le volume Data
    path = "/System/Volumes/Data" if os.path.isdir("/System/Volumes/Data") else "/"
    try:
        usage = shutil.disk_usage(path)
    except OSError:
        return None, None
    return usage.used, usage.total


def metrics() -> dict[str, object]:
    rx, tx = network()
    disk_used, disk_total = disk()
    return {
        "version": VERSION,
        "machine_label": LABEL,
        "cpu_count": CPU_COUNT,
        "cpu_percent": CPU.percent,
        "mem_total_bytes": MEM_TOTAL or None,
        **memory(),
        "disk_used_bytes": disk_used,
        "disk_total_bytes": disk_total,
        "net_rx_bytes": rx,
        "net_tx_bytes": tx,
        "gpu_temp_c": None,  # non lisible sans droits administrateur sur Mac
        **gpu(),
    }


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/") not in ("", "/metrics"):
            self.send_error(404)
            return
        body = json.dumps(metrics()).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:  # pas de journal à chaque relevé
        pass


if __name__ == "__main__":
    CPU.start()
    print(f"Agent de mesure Jarvis : http://127.0.0.1:{PORT}/metrics ({LABEL})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
