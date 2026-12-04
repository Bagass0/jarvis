DEV  = docker compose

# ---------------------------------------------------------------- PROD : type de machine
# Détecté automatiquement ; pour forcer : make prod PLATFORM=cpu
#   mac    : Mac (ex. Mac mini)  → modèles dans l'application Ollama du Mac (GPU)
#   nvidia : Linux + GPU NVIDIA  → Ollama dans Docker, avec le GPU
#   cpu    : Linux sans GPU      → Ollama dans Docker, processeur uniquement (lent)
PLATFORM ?= $(shell if [ "$$(uname -s)" = "Darwin" ]; then echo mac; \
	elif command -v nvidia-smi >/dev/null 2>&1; then echo nvidia; else echo cpu; fi)
PROD_FILES_mac    = -f docker-compose.prod.yml -f docker-compose.prod-mac.yml
PROD_FILES_nvidia = -f docker-compose.prod.yml -f docker-compose.prod-nvidia.yml --profile ollama-docker
PROD_FILES_cpu    = -f docker-compose.prod.yml --profile ollama-docker
PROD_LABEL_mac    = Mac : modèles dans l'application Ollama du Mac (GPU)
PROD_LABEL_nvidia = Linux + GPU NVIDIA : Ollama dans Docker avec le GPU
PROD_LABEL_cpu    = Linux sans GPU : Ollama dans Docker, processeur uniquement (lent)
PROD = docker compose $(PROD_FILES_$(PLATFORM)) --env-file .env.prod

.PHONY: help dev down logs worker-logs test migration migrate shell-db \
	prod prod-check prod-down prod-logs prod-ps host-agent host-agent-remove

# Agent de mesure du Mac (monitoring : vrai GPU, mémoire et processeur du Mac)
AGENT_DIR   = $(HOME)/Library/Application Support/Jarvis
AGENT_PLIST = $(HOME)/Library/LaunchAgents/local.jarvis.host-agent.plist
# Sur Mac, make dev et make prod (ré)installent l'agent ; ailleurs, rien à faire
MAC_AGENT   = $(if $(filter Darwin,$(shell uname -s)),host-agent)

help: ## Affiche cette aide
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------- DEV
dev: $(MAC_AGENT) ## Lance tout (BDD, Ollama, backend, worker, frontend) dans Docker
	$(DEV) up -d --build
	@echo "\n  → Jarvis : http://localhost:$${FRONTEND_PORT:-5173}"
	@echo "    Serveur et modèles : Administration › Serveurs\n"

down: ## Arrête tout (les données et les modèles sont conservés)
	$(DEV) down

logs: ## Logs du backend, du worker et du frontend
	$(DEV) logs -f backend worker frontend

worker-logs: ## Logs du worker (téléchargements de modèles)
	$(DEV) logs -f worker

test: ## Lance les tests du backend
	$(DEV) exec backend pytest -q

migration: ## Crée une migration : make migration m="description"
	$(DEV) exec backend alembic revision --autogenerate -m "$(m)"

migrate: ## Applique les migrations
	$(DEV) exec backend alembic upgrade head

shell-db: ## Ouvre un terminal SQL sur la BDD
	$(DEV) exec db sh -c 'psql -U $$POSTGRES_USER -d $$POSTGRES_DB'

# ---------------------------------------------------------------- PROD
prod-check:
	@[ -n "$(PROD_FILES_$(PLATFORM))" ] || { echo "✖ PLATFORM=$(PLATFORM) inconnue : mac, nvidia ou cpu"; exit 1; }
	@[ -f .env.prod ] || { echo "✖ .env.prod manquant : cp .env.prod.example .env.prod, puis remplis-le"; exit 1; }
	@if grep -q CHANGE_ME .env.prod; then echo "✖ Remplace toutes les valeurs CHANGE_ME dans .env.prod"; exit 1; fi
	@echo "→ Machine : $(PROD_LABEL_$(PLATFORM))"
	@if [ "$(PLATFORM)" = mac ] && ! curl -sf -m 3 http://localhost:11434/api/version >/dev/null; then \
		echo "⚠ L'application Ollama ne répond pas : ouvre-la, les modèles tournent dedans."; fi

prod: prod-check $(MAC_AGENT) ## Lance la production (Mac, Linux + GPU NVIDIA ou Linux sans GPU : détecté)
	$(PROD) up -d --build
	@port=$$(grep -E '^HTTP_PORT=' .env.prod | cut -d= -f2); \
	if [ -z "$$port" ] || [ "$$port" = 80 ]; then port=""; else port=":$$port"; fi; \
	echo "\n  → Jarvis : http://<adresse de cette machine>$$port"; \
	echo "    Les modèles se téléchargent au premier lancement : Administration › Serveurs\n"

prod-down: ## Arrête la production (données et modèles conservés)
	$(PROD) down

prod-logs: ## Logs de production
	$(PROD) logs -f backend worker $(if $(filter-out mac,$(PLATFORM)),ollama)

prod-ps: ## État des services de production
	$(PROD) ps

# ---------------------------------------------------------------- MAC : agent de mesure
host-agent: ## Mac : installe/relance l'agent de mesure (GPU, mémoire, processeur du Mac)
	@[ "$$(uname -s)" = Darwin ] || { echo "L'agent de mesure ne sert que sur Mac."; exit 0; }
	@mkdir -p "$(AGENT_DIR)" "$(HOME)/Library/LaunchAgents"
	@cp scripts/host_agent.py "$(AGENT_DIR)/host_agent.py"
	@sed -e 's|__AGENT__|$(AGENT_DIR)/host_agent.py|' -e 's|__LOG__|$(AGENT_DIR)/host-agent.log|' \
		scripts/local.jarvis.host-agent.plist > "$(AGENT_PLIST)"
	@launchctl bootout gui/$$(id -u)/local.jarvis.host-agent 2>/dev/null || true
	@launchctl bootstrap gui/$$(id -u) "$(AGENT_PLIST)"
	@for i in 1 2 3 4 5 6 7 8 9 10; do curl -sf -m 1 http://127.0.0.1:9101/metrics >/dev/null && break; sleep 0.5; done; \
	if curl -sf -m 1 http://127.0.0.1:9101/metrics >/dev/null; then \
		echo "→ Agent de mesure du Mac actif (GPU, mémoire, processeur) : démarre avec le Mac"; \
	else echo "⚠ L'agent de mesure ne répond pas : voir $(AGENT_DIR)/host-agent.log"; fi

host-agent-remove: ## Mac : désinstalle l'agent de mesure
	@launchctl bootout gui/$$(id -u)/local.jarvis.host-agent 2>/dev/null || true
	@rm -f "$(AGENT_PLIST)" "$(AGENT_DIR)/host_agent.py" "$(AGENT_DIR)/host-agent.log"
	@echo "Agent de mesure du Mac désinstallé."
