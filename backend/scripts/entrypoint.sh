#!/bin/sh
# Démarrage du backend : migrations → initialisation → serveur web.
set -e

echo "→ Migrations de la base de données"
alembic upgrade head

echo "→ Initialisation (superAdmin, serveur Ollama, catalogue de modèles)"
python -m app.seed

# Arrêt / rechargement : les flux ouverts (monitoring en direct, réponse en cours) sont coupés
# après 5 s au lieu d'être attendus indéfiniment. La page se reconnecte d'elle-même.
STOP="--timeout-graceful-shutdown 5"

if [ "$1" = "dev" ]; then
  echo "→ Démarrage en mode DEV (rechargement automatique)"
  exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload $STOP
else
  echo "→ Démarrage en mode PROD (${WEB_CONCURRENCY:-2} workers)"
  exec uvicorn app.main:app --host 0.0.0.0 --port 8000 $STOP \
    --workers "${WEB_CONCURRENCY:-2}" --proxy-headers --forwarded-allow-ips="*"
fi
