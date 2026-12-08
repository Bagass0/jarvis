"""Installe (ou retire) les instances vllm-metal du Mac comme services de session (LaunchAgents).

Usage : python3 scripts/vllm_mac.py install vllm/mac-16go.conf
        python3 scripts/vllm_mac.py remove
Chaque ligne du fichier devient un service « local.jarvis.vllm.<port> » qui démarre avec la
session et redémarre tout seul s'il s'arrête. Affiche à la fin la valeur de VLLM_URLS.
"""

import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

AGENTS = Path.home() / "Library/LaunchAgents"
LOGS = Path.home() / "Library/Application Support/Jarvis"
PREFIX = "local.jarvis.vllm."
SLOT_DIR = LOGS / "slot"  # partagé avec le backend (docker-compose : monté en /slot)
SLOT_SCRIPT = Path(__file__).resolve().parent / "vllm_slot.py"


def run(*args: str) -> None:
    subprocess.run(args, check=False, capture_output=True)


def domain() -> str:
    return f"gui/{subprocess.check_output(['id', '-u'], text=True).strip()}"


def remove(keep: set[str] = frozenset()) -> None:
    for plist in AGENTS.glob(f"{PREFIX}*.plist"):
        if plist.stem not in keep:
            run("launchctl", "bootout", f"{domain()}/{plist.stem}")
            plist.unlink()


def install(conf: Path) -> None:
    vllm = shutil.which("vllm") or "/opt/homebrew/bin/vllm"
    if not Path(vllm).exists():
        sys.exit("✖ vllm-metal n'est pas installé : brew tap vllm-project/vllm-metal "
                 "https://github.com/vllm-project/vllm-metal && brew install vllm-project/vllm-metal/vllm-metal")
    AGENTS.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    ports, labels = [], set()
    for line in conf.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        port, memory, context, weights, names, *extra = line.split()
        # Fichiers cités (ex. : --chat-template templates/…jinja) : relatifs au fichier de configuration
        extra = [str((conf.parent / arg).resolve()) if arg.endswith(".jinja") else arg for arg in extra]
        label = f"{PREFIX}{port}"
        log = str(LOGS / f"vllm-{port}.log")
        if extra[:1] == ["slot"]:
            # Instance de chat : confiée au gardien, qui change de modèle à la demande de Jarvis
            # (Administration › Modèles › « Lancer sur cette machine ») ; ce modèle est celui par défaut
            args = [sys.executable, str(SLOT_SCRIPT), "--dir", str(SLOT_DIR), "--port", port,
                    "--memory", memory, "--context", context, "--weights", weights, "--names", names,
                    "--vllm", vllm, "--templates", str((conf.parent / "templates").resolve()), "--", *extra[1:]]
        else:
            args = [vllm, "serve", weights, "--host", "0.0.0.0", "--port", port,
                    "--gpu-memory-utilization", memory, "--max-model-len", context,
                    "--served-model-name", *names.split(","), *extra]
        plist = AGENTS / f"{label}.plist"
        content = plistlib.dumps({
            "Label": label,
            "ProgramArguments": args,
            "RunAtLoad": True,
            "KeepAlive": True,
            "StandardOutPath": log,
            "StandardErrorPath": log,
            # Instance arrêtée (ex. : mémoire insuffisante) : relancée au plus toutes les 30 s
            "ThrottleInterval": 30,
        })
        ports.append(port)
        labels.add(label)
        if plist.exists() and plist.read_bytes() == content:
            # Inchangée : on ne la relance pas (charger un modèle prend plusieurs minutes)
            print(f"→ {names.split(',')[0]} : port {port}, déjà en place")
            continue
        run("launchctl", "bootout", f"{domain()}/{label}")
        plist.write_bytes(content)
        run("launchctl", "bootstrap", domain(), str(plist))
        print(f"→ {names.split(',')[0]} : port {port}, (re)lancée — chargement en cours (journal : {log})")
    remove(keep=labels)  # une ligne retirée du fichier = une instance arrêtée
    print("VLLM_URLS=" + ",".join(f"http://host.docker.internal:{p}" for p in ports))


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "remove":
        remove()
        print("Instances vLLM du Mac retirées.")
    elif len(sys.argv) == 3 and sys.argv[1] == "install":
        install(Path(sys.argv[2]))
    else:
        sys.exit(__doc__)
