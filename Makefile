DEV  = docker compose

# ---------------------------------------------------------------- PROD : type de machine
# Détecté automatiquement ; pour forcer : make prod PLATFORM=nvidia
#   mac    : Mac Studio (96 Go visés) → vllm-metal sur le Mac (GPU), make vllm VLLM_CONF=vllm/mac-96go.conf
#   nvidia : Linux + GPU NVIDIA       → vLLM dans Docker, avec le GPU (Gemma 4 31B, GPU de 48 Go)
# Les modèles tournent dans vLLM, qui demande un GPU : pas de mode « processeur seul ».
PLATFORM ?= $(shell if [ "$$(uname -s)" = "Darwin" ]; then echo mac; \
	elif command -v nvidia-smi >/dev/null 2>&1; then echo nvidia; else echo none; fi)
PROD_FILES_mac    = -f docker-compose.prod.yml -f docker-compose.prod-mac.yml
PROD_FILES_nvidia = -f docker-compose.prod.yml -f docker-compose.prod-nvidia.yml
PROD_LABEL_mac    = Mac : vllm-metal sur le Mac (GPU)
PROD_LABEL_nvidia = Linux + GPU NVIDIA : vLLM dans Docker avec le GPU (Gemma 4 31B)
PROD = docker compose $(PROD_FILES_$(PLATFORM)) --env-file .env.prod

.PHONY: help dev down logs worker-logs test migration migrate shell-db \
	prod prod-check prod-down prod-logs prod-ps host-agent host-agent-remove vllm vllm-remove vllm-logs

# Agent de mesure du Mac (monitoring : vrai GPU, mémoire et processeur du Mac)
AGENT_DIR   = $(HOME)/Library/Application Support/Jarvis
AGENT_PLIST = $(HOME)/Library/LaunchAgents/local.jarvis.host-agent.plist
# Sur Mac, make dev et make prod (ré)installent l'agent ; ailleurs, rien à faire
MAC_AGENT   = $(if $(filter Darwin,$(shell uname -s)),host-agent)

help: ## Affiche cette aide
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------- DEV
dev: $(MAC_AGENT) ## Lance tout (BDD, backend, worker, frontend) dans Docker ; modèles : make vllm
	$(DEV) up -d --build
	@echo "\n  → Jarvis : http://localhost:$${FRONTEND_PORT:-5173}"
	@echo "    Modèles : make vllm (instances vllm-metal), état dans Administration › Serveurs\n"

down: ## Arrête tout (les données et les modèles sont conservés)
	$(DEV) down

logs: ## Logs du backend, du worker et du frontend
	$(DEV) logs -f backend worker frontend

worker-logs: ## Logs du worker (tâches de fond)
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
	@[ "$(PLATFORM)" != none ] || { echo "✖ Aucun GPU détecté : Jarvis fait tourner ses modèles dans vLLM, qui demande un Mac (Apple Silicon) ou un GPU NVIDIA (pilote + nvidia-smi). Le mode processeur seul n'existe plus."; exit 1; }
	@[ -n "$(PROD_FILES_$(PLATFORM))" ] || { echo "✖ PLATFORM=$(PLATFORM) inconnue : mac ou nvidia"; exit 1; }
	@[ -f .env.prod ] || { echo "✖ .env.prod manquant : cp .env.prod.example .env.prod, puis remplis-le"; exit 1; }
	@if grep -qE "^[^#]*CHANGE_ME" .env.prod; then echo "✖ Remplace toutes les valeurs CHANGE_ME dans .env.prod"; exit 1; fi
	@echo "→ Machine : $(PROD_LABEL_$(PLATFORM))"
	@if [ "$(PLATFORM)" = mac ] && ! curl -sf -m 3 http://localhost:8101/v1/models >/dev/null; then \
		echo "⚠ Les instances vLLM ne répondent pas : make vllm VLLM_CONF=vllm/mac-96go.conf"; fi

prod: prod-check $(MAC_AGENT) ## Lance la production (Mac ou Linux + GPU NVIDIA : détecté)
	$(PROD) up -d --build
	@port=$$(grep -E '^HTTP_PORT=' .env.prod | cut -d= -f2); \
	if [ -z "$$port" ] || [ "$$port" = 80 ]; then port=""; else port=":$$port"; fi; \
	echo "\n  → Jarvis : http://<adresse de cette machine>$$port"; \
	echo "    Premier lancement : les poids des modèles se téléchargent (vLLM), état dans Administration › Serveurs\n"

prod-down: ## Arrête la production (données et modèles conservés)
	$(PROD) down

prod-logs: ## Logs de production
	$(PROD) logs -f backend worker $(if $(filter nvidia,$(PLATFORM)),vllm-chat vllm-embed)

prod-ps: ## État des services de production
	$(PROD) ps

# ---------------------------------------------------------------- MAC : modèles (vllm-metal)
# Instances vLLM du Mac (une par modèle), décrites dans ce fichier ; ex. : make vllm VLLM_CONF=vllm/mac-64go.conf
VLLM_CONF ?= vllm/mac-16go.conf

vllm: ## Mac : installe/relance les modèles (instances vllm-metal décrites dans VLLM_CONF)
	@[ "$$(uname -s)" = Darwin ] || { echo "Sur Linux, vLLM tourne dans Docker (make prod)."; exit 0; }
	@python3 scripts/vllm_mac.py install $(VLLM_CONF)

vllm-remove: ## Mac : arrête et retire les instances vllm-metal
	@python3 scripts/vllm_mac.py remove

vllm-logs: ## Mac : journaux des instances vllm-metal
	@tail -f "$(AGENT_DIR)"/vllm-*.log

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
