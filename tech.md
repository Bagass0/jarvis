# Jarvis — Architecture technique

Ce document décrit **comment Jarvis est construit** : les briques, leur rôle, la circulation des
données et les choix techniques. Pour installer et utiliser l'application, voir
[README.md](README.md).

## Sommaire

1. [Vue d'ensemble](#1-vue-densemble)
2. [Stack technique](#2-stack-technique)
3. [Arborescence](#3-arborescence)
4. [Backend](#4-backend)
5. [Couche LLM](#5-couche-llm)
6. [Base de données](#6-base-de-données)
7. [Frontend](#7-frontend)
8. [Docker : dev vs prod](#8-docker--dev-vs-prod)
9. [Configuration](#9-configuration)
10. [Scalabilité](#10-scalabilité)
11. [Sécurité](#11-sécurité)
12. [Base de connaissances (RAG)](#12-base-de-connaissances-rag)
13. [Recettes de développement](#13-recettes-de-développement)
14. [Monitoring](#14-monitoring)

---

## 1. Vue d'ensemble

```
                    Navigateur
                        │  HTTPS / HTTP
                        ▼
┌──────────────────────────────────────────────┐
│ Frontend — React + Vite + TypeScript + MUI   │  chat, sélecteur Fort/Rapide,
│ (dev : serveur Vite · prod : nginx)          │  administration
└──────────────────────┬───────────────────────┘
                       │  /api/*  (JSON + streaming SSE)
┌──────────────────────▼───────────────────────┐
│ Backend — Python 3.13 + FastAPI              │
│   api/routes  → HTTP, auth, validation       │
│   services    → logique métier               │
│   llm         → interface LLMProvider        │
│   models      → tables (SQLAlchemy)          │
│ + worker      → tâches de fond (table jobs)  │
└──────────┬──────────────────────┬────────────┘
           │ SQL (asyncpg)        │ HTTP (API Ollama)
┌──────────▼──────────┐   ┌───────▼─────────────────────┐
│ PostgreSQL 17       │   │ Ollama (1 ou plusieurs)     │
│ + pgvector          │   │ LLM de chat + embeddings    │
│ users, conversations│   │ dev : conteneur, ou Mac (GPU)│
│ modèles, (vecteurs) │   │ prod : Mac (GPU) ou NVIDIA  │
└─────────────────────┘   └─────────────────────────────┘
```

**Principes directeurs**

- **Tout est local** : aucun appel à un service d'IA externe.
- **Aucun modèle en dur dans le code** : les serveurs et les modèles vivent en base et se gèrent
  depuis l'interface superAdmin.
- **Le moteur d'inférence est interchangeable** : le code métier ne parle qu'à l'interface
  `LLMProvider`. Ollama n'est qu'une implémentation.
- **Même code en dev et en prod** : seules les variables d'environnement changent.

---

## 2. Stack technique

| Couche | Technologie | Version | Pourquoi |
|---|---|---|---|
| Inférence | **Ollama** | dernière | Gestion des modèles type « Docker », GPU Metal (Mac) et CUDA (Linux), API simple |
| Backend | **FastAPI** | 0.165 | Async natif (streaming), validation Pydantic, doc OpenAPI auto |
| Serveur ASGI | Uvicorn | 0.54 | Standard FastAPI |
| ORM | **SQLAlchemy 2** (async) + asyncpg | 2.1 / 0.32 | Typage moderne, requêtes asynchrones |
| Migrations | Alembic | 1.20 | Évolution du schéma versionnée |
| Base | **PostgreSQL 17 + pgvector** | image `pgvector/pgvector:pg17` | Une seule base pour les données ET les vecteurs du RAG |
| Client LLM | `ollama` (Python officiel) | 0.6 | Chat, embeddings, pull, show, delete |
| Auth | PyJWT + pwdlib (Argon2) | 2.15 / 0.4 | JWT standard, hachage recommandé par l'OWASP |
| Accès NAS | `smbprotocol` (`smbclient`) + `cryptography` | 1.17 / 50 | Client SMB 2/3 en Python pur : lit un partage sans le monter (pas de privilèges Docker) ; mot de passe chiffré (Fernet) |
| Frontend | **React 19 + TypeScript 7 + Vite 8** | | Écosystème, typage, build rapide |
| UI | **Material UI (MUI) 9** | | Composants complets, thème clair/sombre |
| Données serveur | TanStack Query 5 | | Cache, rechargement, état de chargement |
| État global | Zustand 5 | | Session, notifications (simple, sans boilerplate) |
| Routage | React Router 8 | | |
| Markdown | react-markdown + remark-gfm | | Rendu des réponses (tableaux, code…) |
| Conteneurs | Docker + Docker Compose | | Environnements reproductibles |

Les versions exactes sont figées dans
[backend/requirements.txt](backend/requirements.txt) et
[frontend/package.json](frontend/package.json).

---

## 3. Arborescence

```
jarvis/
├── README.md                  # présentation et utilisation
├── tech.md                    # ce document
├── Makefile                   # raccourcis (make dev, make logs, make prod…)
├── docker-compose.yml         # dev tout-en-un : BDD + Ollama + backend + worker + frontend
├── docker-compose.prod.yml    # prod : nginx + backend + worker + BDD (+ Ollama Docker sous Linux)
├── docker-compose.prod-mac.yml     # complément prod Mac : modèles dans l'appli Ollama du Mac
├── docker-compose.prod-nvidia.yml  # complément prod Linux + GPU NVIDIA
├── .env.example               # surcharges dev, facultatives (→ .env)
├── .env.prod.example          # modèle de config prod  (→ .env.prod)
├── scripts/host_agent.py      # Mac : agent de mesure (GPU, mémoire) pour le monitoring (make host-agent)
├── searxng/settings.yml       # moteur de recherche du bouton « Internet » (SearXNG)
│
├── backend/
│   ├── Dockerfile             # cibles "dev" et "prod" (multi-stage)
│   ├── requirements*.txt
│   ├── alembic/               # migrations du schéma
│   ├── scripts/entrypoint.sh  # migrations → seed → uvicorn
│   ├── tests/
│   └── app/
│       ├── main.py            # création de l'app FastAPI
│       ├── seed.py            # superAdmin, serveurs Ollama de la config, catalogue
│       ├── worker.py          # tâches de fond (téléchargements, indexation, synchro NAS) + monitoring
│       ├── catalog.yaml       # modèles proposés au 1er démarrage (profils dev / prod)
│       ├── core/              # config (.env), sécurité (JWT, mots de passe), crypto (secrets en base)
│       ├── db/                # moteur SQLAlchemy, base déclarative
│       ├── models/            # tables : users, llm_*, conversations, messages, jobs, monitoring_*
│       ├── schemas/           # schémas Pydantic (entrées / sorties de l'API)
│       ├── services/          # logique métier (modèles, bascule, tâches, RAG, synchro NAS `sync.py`…)
│       ├── llm/               # interface LLMProvider + implémentation Ollama
│       └── api/
│           ├── deps.py        # session BDD, utilisateur courant, contrôle des rôles
│           ├── sse.py         # helpers Server-Sent Events
│           └── routes/        # auth, models, conversations, library, sources (NAS), admin_*
│
└── frontend/
    ├── Dockerfile             # cible « dev » (Vite) · cible finale : build → nginx (prod)
    ├── nginx.conf             # fichiers statiques + proxy /api (prod)
    ├── vite.config.ts         # proxy /api → backend (API_PROXY_TARGET)
    └── src/
        ├── main.tsx           # providers : thème MUI, TanStack Query, routeur
        ├── App.tsx            # routes + protections par rôle
        ├── theme.ts           # thème clair / sombre
        ├── api/               # client HTTP + SSE, endpoints, types
        ├── stores/            # Zustand : session, notifications
        ├── components/        # layout, chat, admin, communs
        └── pages/             # Login, Chat, admin/*
```

---

## 4. Backend

### 4.1 Couches

```
Requête HTTP
   │
   ▼
api/routes/*      Valide l'entrée (Pydantic), vérifie l'auth et le rôle (api/deps.py)
   │
   ▼
services/*        Logique métier : quel modèle utiliser, quels réglages, modèles par défaut…
   │
   ├──► models/*  Accès base de données (SQLAlchemy async)
   └──► llm/*     Appels au serveur d'inférence via LLMProvider
```

Une route ne parle jamais directement à Ollama : elle passe par `get_llm_provider(provider)`, qui
renvoie l'implémentation adaptée au serveur enregistré en base.

### 4.2 API

Toutes les routes sont préfixées par `/api`. La documentation interactive est disponible en dev
sur `/api/docs`.

| Méthode | Route | Rôle | Description |
|---|---|---|---|
| GET | `/health` | public | État de l'API et de la base |
| POST | `/auth/login` | public | Connexion (formulaire OAuth2 : `username` = email) → JWT |
| GET | `/auth/me` | connecté | Profil courant |
| GET | `/models` | connecté | Modèles de chat activés + ids « Fort » et « Rapide » |
| POST | `/models/{id}/load` | connecté | Précharge le modèle choisi (et celui d'embeddings) avec les options du chat : 202, sans attendre |
| GET / POST | `/conversations` | connecté | Lister / créer ses conversations |
| GET / PATCH / DELETE | `/conversations/{id}` | propriétaire | Détail avec messages / renommer / supprimer |
| POST | `/conversations/{id}/messages` | propriétaire | **Envoie un message, réponse en streaming SSE** |
| GET / POST | `/admin/models` | superAdmin | Lister (avec état d'installation) / déclarer un modèle |
| PATCH / DELETE | `/admin/models/{id}` | superAdmin | Régler / supprimer (`?delete_from_server=true` libère le disque) |
| POST | `/admin/models/{id}/pull` | superAdmin | Ajoute le téléchargement du modèle à la file du worker |
| POST | `/admin/models/{id}/default` | superAdmin | Définir comme `strong`, `fast` ou `embedding` |
| POST | `/admin/models/{id}/refresh` | superAdmin | Relire capacités et contexte depuis Ollama |
| GET / POST | `/admin/providers` | superAdmin | Serveurs (état, version, modèles manquants) / en ajouter un |
| PATCH / DELETE | `/admin/providers/{id}` | superAdmin | Modifier / supprimer un serveur |
| POST | `/admin/providers/{id}/activate` | superAdmin | **Bascule** : Jarvis utilise ce serveur, les modèles y sont rattachés |
| POST | `/admin/providers/{id}/pull-missing` | superAdmin | Télécharge (en arrière-plan) les modèles activés absents du serveur |
| GET | `/admin/providers/{id}/installed` | superAdmin | Modèles présents sur le serveur |
| GET | `/admin/downloads` | superAdmin | Téléchargements en cours / récents, avec progression |
| POST | `/admin/downloads/{id}/cancel` | superAdmin | Annule un téléchargement |
| GET | `/admin/monitoring/live` | superAdmin | Flux SSE des mesures en direct (toutes les 2 s) : `history` (3 dernières minutes) puis un `reading` par mesure |
| GET | `/admin/monitoring/dashboard?range=` | superAdmin | Tableau de bord complet : santé, mesures et courbes, serveurs, modèles, verdict (`15m`, `24h`, `7d`, `30d`, `90d`) |
| GET | `/admin/monitoring/events` | superAdmin | Journal d'événements (`level`, `limit`, `before_id`) |
| GET | `/admin/monitoring/requests` | superAdmin | Dernières requêtes au LLM et leurs mesures |
| GET / POST | `/library/documents` | connecté | Documents de la base / ajout de fichiers et dossiers (multipart : `files`, `paths`, `modified`, `folder`) |
| GET | `/library/stats` | connecté | Documents prêts, en cours, à vérifier, modèle d'embeddings |
| DELETE | `/library/documents/{id}` | auteur ou admin | Retirer un document de la base (sauf document synchronisé : 409) |
| POST | `/library/documents/{id}/reindex` | auteur ou admin | Relire et réindexer un document |
| POST | `/library/folders/delete` | admin | Retirer un dossier entier (les documents synchronisés sont conservés) |
| POST | `/library/reindex` | admin | Réindexer (après un changement de modèle d'embeddings, ou les erreurs) |
| POST | `/library/search` | connecté | « Tester une recherche » : passages trouvés et leurs scores |
| GET | `/library/sources` | connecté | Sources synchronisées (NAS), état, progression (détails de connexion : admins seulement) |
| POST | `/library/sources` | admin | Ajouter un NAS (mot de passe chiffré) et lancer la première synchronisation |
| PATCH / DELETE | `/library/sources/{id}` | admin | Modifier (mot de passe vide = inchangé ; renommage répercuté) / retirer la source et ses documents |
| POST | `/library/sources/{id}/sync` | admin | Synchroniser maintenant |
| POST | `/library/sources/browse` | admin | Tester la connexion et lister les sous-dossiers d'un chemin du partage |
| GET | `/documents/{id}/file` | connecté (pièce jointe : propriétaire) | Ouvrir le fichier d'origine |
| GET / POST | `/conversations/{id}/attachments` | propriétaire | Pièces jointes de la conversation |
| DELETE | `/conversations/{id}/attachments/{doc}` | propriétaire | Retirer une pièce jointe |
| GET / POST | `/admin/users` | admin | Lister / créer des comptes |
| PATCH | `/admin/users/{id}` | admin | Rôle, activation, mot de passe |

### 4.3 Streaming (Server-Sent Events)

Le chat et les téléchargements de modèles renvoient un flux `text/event-stream`. Chaque événement
est une ligne `data: {json}` suivie d'une ligne vide.

**Chat** — `POST /api/conversations/{id}/messages`

```
data: {"type": "start", "model": {"id": 1, "tag": "qwen3.5:9b", "display_name": "Qwen 3.5 9B"}, "title": "…"}
data: {"type": "thinking", "content": "…"}     ← 0..n fois (modèles « thinking »)
data: {"type": "token", "content": "Bonjour"}   ← 0..n fois
data: {"type": "done", "message_id": 42}        ← ou {"type": "error", "message": "…"}
```

Déroulement côté serveur :

1. Vérifie que la conversation appartient à l'utilisateur.
2. Choisit le modèle : celui demandé → celui de la conversation → « Fort » par défaut → « Rapide »
   → le premier disponible.
3. **Enregistre le message de l'utilisateur** et met à jour le titre et la date de la conversation.
4. Construit l'historique (prompt système + messages précédents) et appelle `chat_stream`.
5. Relaie chaque morceau au navigateur.
6. Enregistre la réponse complète. Si le flux est interrompu (bouton Stop, erreur), **la réponse
   partielle est enregistrée quand même**.

Le générateur ouvre sa propre session de base (`SessionLocal`) : la session de la requête n'est
pas garantie d'être encore ouverte pendant toute la durée du streaming.

Côté client, `fetch` + `ReadableStream` sont utilisés plutôt que `EventSource`, car ce dernier ne
permet ni le `POST` ni l'en-tête `Authorization`.

### 4.4 Tâches de fond : le worker

Télécharger un modèle prend de quelques minutes à une heure. Ce travail n'est donc pas fait
pendant une requête HTTP, mais par un service à part, le **worker**
([app/worker.py](backend/app/worker.py)), avec la table `jobs` comme file d'attente :

```
Interface ──POST /pull──► API ──INSERT job (queued)──► table jobs ◄──prend le job── worker
    ▲                                                     │  progression         │
    └──────GET /admin/downloads (toutes les 1,5 s)────────┘◄─────────────────────┘
                                                                     ollama pull ──► serveur
```

- Le worker prend les tâches une par une (`SELECT … FOR UPDATE SKIP LOCKED` : sûr même avec
  plusieurs workers) et écrit la progression en base toutes les 0,5 s.
- **Le téléchargement continue même si la page est fermée**, et tous les onglets voient la même
  progression.
- **Annulation** : l'API passe la tâche à `cancelled`, le worker s'en aperçoit à la mise à jour
  suivante et ferme la connexion à Ollama.
- **Reprise** : au démarrage, le worker remet en file les tâches restées « en cours » (arrêt,
  redémarrage). Ollama garde les morceaux déjà reçus, donc le téléchargement reprend où il en était.
- En fin de téléchargement, les capacités et la taille de contexte du modèle sont lues et
  enregistrées.
- Pas de doublon : demander deux fois le même modèle sur le même serveur renvoie la même tâche.

La table `jobs` est générique (`kind` + `payload` JSON) : elle sert aussi à **l'indexation des
documents** (`index_document`, voir §12) et à la **synchronisation des NAS** (`sync_source`,
§12.6). Chaque tâche a une **priorité** : une pièce jointe du chat passe avant un import de milliers
de fichiers, et l'indexation des envois manuels avant celle des fichiers du NAS.

Le worker fait tourner quatre boucles en parallèle (`asyncio.gather`) : la file principale
(téléchargements, indexation), la file des **synchronisations** (une lecture de NAS qui dure ne
bloque pas l'indexation, qui démarre au fil des fichiers reçus), le **planificateur** (chaque minute,
programme les synchronisations arrivées à échéance, sans doublon) et les **relevés de monitoring**.

### 4.5 Gestion des erreurs

- `ProviderError` (serveur injoignable, modèle introuvable…) est convertie en **HTTP 502** avec un
  message lisible en français, grâce au gestionnaire global de [main.py](backend/app/main.py).
- Pendant un streaming, l'erreur est envoyée comme événement `error` (les en-têtes HTTP sont déjà
  partis).

### 4.6 Démarrage

[scripts/entrypoint.sh](backend/scripts/entrypoint.sh) exécute dans l'ordre :

1. `alembic upgrade head` : applique les migrations ;
2. `python -m app.seed` :
   - crée **si absents** le superAdmin et les modèles du catalogue (`CATALOG_PROFILE`) ;
   - crée ou **met à jour** les serveurs de la configuration : « Ollama Docker »
     (`OLLAMA_BASE_URL`) et, en dev, « Ollama Mac (GPU) » (`OLLAMA_HOST_URL`) ;
   - au tout premier démarrage, choisit le serveur principal : celui du Mac s'il répond déjà,
     sinon Docker. Ensuite, c'est le choix fait dans l'interface qui compte ;
3. `uvicorn` : `--reload` en dev, plusieurs workers en prod.

Le seed tourne **avant** uvicorn pour éviter que plusieurs workers ne le lancent en parallèle.

---

## 5. Couche LLM

### 5.1 L'interface `LLMProvider`

Définie dans [backend/app/llm/provider.py](backend/app/llm/provider.py) :

| Méthode | Rôle |
|---|---|
| `health()` | En ligne ? version ? |
| `list_installed()` | Modèles présents sur le serveur, avec leur taille |
| `show(tag)` | Capacités (`vision`, `tools`, `thinking`, `embedding`…), contexte max, famille, quantification |
| `pull(tag)` | Téléchargement, avec un flux de progression |
| `delete(tag)` | Suppression du disque |
| `chat_stream(tag, messages, options, keep_alive, think)` | Génération en streaming (contenu et raisonnement) |
| `embed(tag, texts)` | Vectorisation (pour le RAG) |

[OllamaProvider](backend/app/llm/ollama_provider.py) l'implémente avec la bibliothèque officielle
`ollama` et traduit les erreurs en `ProviderError`. [registry.py](backend/app/llm/registry.py)
associe chaque serveur enregistré en base à un client, gardé en cache.

**Ajouter un autre moteur** (MLX, LM Studio, vLLM…) :

1. ajouter une valeur à `ProviderKind` ;
2. écrire une classe qui implémente `LLMProvider` ;
3. l'enregistrer dans `get_llm_provider`.

Le reste de l'application n'a pas à changer.

### 5.2 Registre des modèles

Chaque modèle déclaré (table `llm_models`) porte :

- **son serveur** (`provider_id`) : on peut avoir le même tag sur plusieurs serveurs ;
- **sa catégorie** : `chat`, `code`, `vision` ou `embedding` (les modèles d'embeddings ne sont
  jamais proposés dans le chat) ;
- **ses capacités et son contexte max**, lus automatiquement via `show()` ;
- **ses réglages** (`params`, en JSON) : `temperature`, `top_p`, `num_ctx`, `keep_alive`, `think` ;
- **ses drapeaux** `is_enabled`, `is_default_strong`, `is_default_fast`, `is_default_embedding`.

Il y a au plus **un** modèle par défaut par type : `set_default()` retire le drapeau aux autres.
Désactiver un modèle lui retire aussi ses drapeaux par défaut.

### 5.3 Serveur principal et bascule

Un seul serveur est **principal** (`llm_providers.is_primary`) : c'est celui que Jarvis utilise
pour ses modèles. Dans Administration › Serveurs, cliquer sur un autre serveur en ligne appelle
`POST /admin/providers/{id}/activate`, qui ([services/providers.py](backend/app/services/providers.py)) :

1. vérifie que le serveur cible répond (sinon : refus, l'interface explique comment le démarrer) ;
2. rattache au serveur cible **tous les modèles** de l'ancien serveur principal. Si la cible
   déclare déjà le même tag, les deux sont fusionnés : on garde celui de la cible, avec les
   drapeaux « par défaut », et les conversations sont redirigées vers lui ;
3. marque la cible comme principale.

Les modèles déjà téléchargés restent sur l'ancien serveur. Revenir en arrière est donc
instantané, sans nouveau téléchargement.

Les serveurs **gérés par la configuration** (`config_key` = `docker` ou `host`) ont une adresse
définie par le `.env`, resynchronisée à chaque démarrage : elle n'est pas modifiable dans
l'interface, et ces serveurs ne peuvent pas être supprimés (seulement désactivés). Les serveurs
ajoutés depuis l'interface (`config_key` vide) se modifient librement.

### 5.4 Des réglages aux paramètres d'appel

`chat_options()` ([services/llm_service.py](backend/app/services/llm_service.py)) convertit les
réglages stockés en paramètres Ollama :

```python
{"options": {"temperature": 0.7, "num_ctx": 16384}, "keep_alive": "10m", "think": True}
```

- Une valeur vide (`None`) n'est pas envoyée : Ollama applique alors sa valeur par défaut.
- `think` n'est transmis **qu'aux modèles qui ont la capacité `thinking`**, sinon Ollama renverrait
  une erreur.
- `num_ctx` est **fixé explicitement** : la valeur par défaut d'Ollama est trop petite pour de
  longues conversations ou du RAG.

### 5.5 Catalogue initial

[backend/app/catalog.yaml](backend/app/catalog.yaml) contient deux profils, `dev` et `prod`, et
n'est lu qu'au premier démarrage (quand la table des modèles est vide). Ensuite, la base est la
seule source de vérité.

---

## 6. Base de données

```
users                         llm_providers
├─ id                         ├─ id
├─ email (unique)             ├─ name (unique), description
├─ full_name                  ├─ kind ("ollama"), base_url
├─ hashed_password (argon2)   ├─ config_key (docker|host|NULL, unique)
├─ role (user|admin|superadmin)├─ is_active, is_primary
├─ is_active                  └─ created_at
└─ created_at                        │ 1
        │ 1                          │
        │                            │ n
        │ n                   llm_models
conversations                 ├─ id, provider_id ─┘   (unique : provider_id + tag)
├─ id                         ├─ tag, display_name, description
├─ user_id ──────────────┘    ├─ category (chat|code|vision|embedding)
├─ title                      ├─ capabilities (jsonb), context_length
├─ model_id ─────────────────►├─ params (jsonb)
├─ created_at, updated_at     ├─ is_enabled
        │ 1                   ├─ is_default_strong / _fast / _embedding
        │ n                   └─ created_at
messages
├─ id, conversation_id (cascade)
├─ role (system|user|assistant)
├─ content, thinking
├─ model_tag            ← conservé même si le modèle est supprimé
├─ sources (jsonb)      ← documents cités [1], [2]… (RAG)
└─ created_at

jobs                    ← file des tâches de fond (worker)
├─ id, kind (pull_model|index_document|sync_source), payload (jsonb), priority
├─ status (queued|running|done|error|cancelled), progress (jsonb), error
└─ created_at, started_at, finished_at

monitoring_system_samples    ← relevé machine + base toutes les 10 s (moyenne des mesures en direct)
├─ cpu_percent, mem_*, swap_*, disk_*, net_rx/tx_bytes_per_s, gpu_* (NVIDIA ou Mac), db_latency_ms
├─ machine_label, cpu_count : renseignés quand la mesure vient de l'agent du Mac
├─ swap_out_bytes_per_s (écriture du swap), memory_pressure_percent (Mac)
└─ created_at
monitoring_provider_samples  ← relevé de chaque serveur Ollama actif (provider_id, cascade)
└─ online, latency_ms, loaded_models (jsonb), ram_bytes, vram_bytes, created_at
monitoring_llm_requests      ← une ligne par réponse générée
├─ user_id, model_id, provider_id (SET NULL) + model_tag, provider_name (conservés)
└─ status (ok|error|cancelled), prompt/completion_tokens, ttft_ms, duration_ms,
   tokens_per_second, load_ms, error, created_at
monitoring_events            ← journal (level info|warning|error, source, message)

sync_sources                 ← NAS synchronisés (partages SMB)
├─ name (unique, dossier racine dans la base), host, port, share, username, domain
├─ password_encrypted (Fernet, clé dérivée de JWT_SECRET), folders (jsonb, vide = tout)
├─ interval_minutes, enabled, created_by
└─ last_sync_at, last_status (ok|warning|error|running), last_error, last_stats (jsonb)
documents                    ← base de connaissances (scope library) et pièces jointes (scope conversation)
├─ scope, conversation_id (cascade), uploaded_by, path (arborescence), filename, extension
├─ size_bytes, sha256, storage_key (fichier dans DOCUMENTS_DIR), file_modified_at
├─ status (queued|processing|ready|empty|error), error, text, char_count, chunk_count, embedding_model
└─ source_id (sync_sources, cascade), source_path, source_size, source_mtime  ← documents venant d'un NAS
document_chunks              ← passages indexés (document_id, cascade)
├─ position, location (« page 3 »…), context (dossier · fichier · emplacement), content
├─ embedding (vector, sans dimension fixe), embedding_model
└─ search (tsvector généré : français, sans accents, index GIN)
```

- Supprimer un utilisateur supprime ses conversations (`CASCADE`). Supprimer une conversation
  supprime ses messages.
- Supprimer un modèle met `conversations.model_id` à `NULL` : l'historique est conservé.
- Un serveur ne peut pas être supprimé tant que des modèles y sont rattachés (`RESTRICT`).
- Les énumérations sont stockées en `VARCHAR` (et non en type `ENUM` PostgreSQL) : ajouter une
  valeur ne nécessite pas de migration complexe.
- L'extension **pgvector** est activée dès la première migration, en vue de la phase 2.

---

## 7. Frontend

### 7.1 Organisation

| Dossier | Contenu |
|---|---|
| `api/client.ts` | `api<T>()` : fetch + jeton + erreurs lisibles. `streamSSE<T>()` : lecture d'un flux SSE en `POST` |
| `api/endpoints.ts` | Une fonction par route du backend |
| `api/types.ts` | Types TypeScript, miroir des schémas Pydantic |
| `stores/auth.ts` | Session (jeton + utilisateur), persistée dans `localStorage` |
| `stores/notify.ts` | Notifications globales (Snackbar) |
| `components/chat/` | Liste des conversations, bulles, rendu Markdown, saisie, sélecteur de modèle |
| `components/admin/` | Formulaire de modèle, en-têtes de page |
| `pages/` | `LoginPage`, `ChatPage`, `admin/*` (chargées à la demande) |

### 7.2 Gestion de l'état

- **Données serveur → TanStack Query.** Clés : `['models']`, `['conversations']`,
  `['conversation', id]`, `['admin', 'models']`, etc. Après une modification, on invalide les clés
  concernées. Le rechargement au retour sur l'onglet est désactivé, pour ne pas perturber un
  streaming en cours.
- **État global client → Zustand** (session, notifications).
- **État local → `useState`** : la réponse en cours de génération (`LiveExchange`) est affichée
  par-dessus les messages du serveur, puis remplacée par la version enregistrée dès la fin du flux.

### 7.3 Choix du modèle dans le chat

Modèle effectif = le premier disponible parmi : **sélection de l'utilisateur** → **modèle de la
conversation** → **« Fort » par défaut** → **premier modèle activé**. Il est envoyé avec chaque
message, et le backend le mémorise sur la conversation.

### 7.4 Rôles et routes

`RequireAuth` redirige vers `/login` si personne n'est connecté, et resynchronise le profil (un
rôle peut avoir changé). `RequireRole` protège `/admin` (admin) ainsi que `/admin/models` et
`/admin/providers` (superAdmin). **Le backend revérifie systématiquement les droits** : le frontend
ne fait que masquer.

### 7.5 Thème

[theme.ts](frontend/src/theme.ts) définit deux palettes (clair / sombre) avec des variables CSS
MUI. Le bouton de l'en-tête bascule entre système, clair et sombre, et MUI mémorise le choix.

---

## 8. Docker : dev vs prod

### 8.1 Le problème du GPU sur Mac

Un conteneur Docker **n'est pas une machine virtuelle** : c'est un processus isolé qui utilise
**le noyau Linux de la machine hôte**.

**Sur un serveur Linux (prod)**, le noyau contient le pilote NVIDIA. Le *NVIDIA Container Toolkit*
« prête » le GPU au conteneur (`deploy.resources.reservations.devices` dans le compose) :
Ollama l'utilise à vitesse quasi native.

```
┌──────────────── Serveur Linux ────────────────┐
│   [ollama]   [backend]   [db]   [nginx]       │
│        │  partagent le même noyau              │
│  ┌─────▼──────────── Noyau Linux ─────────┐    │
│  │  pilote NVIDIA → /dev/nvidia0          │    │
│  └─────┬──────────────────────────────────┘    │
│     GPU NVIDIA                                  │
└─────────────────────────────────────────────────┘
```

**Sur Mac (dev)**, il n'y a pas de noyau Linux. Docker Desktop lance donc une **VM Linux cachée**
dans laquelle tournent les conteneurs. Cette VM ne voit que du matériel virtuel : Apple ne permet
pas d'y faire passer le GPU, et Linux n'a de toute façon aucun pilote pour **Metal**, la technologie
GPU d'Apple. Ollama dans Docker sur Mac tournerait donc **uniquement sur le CPU**, environ 5 à 10
fois plus lentement.

```
┌──────────────────────── macOS ─────────────────────────┐
│  ┌──────── VM Linux (Docker Desktop) ───────────────┐  │
│  │  [backend]  [db]                                 │  │
│  │  matériel virtuel : CPU ✅ RAM ✅ GPU ❌           │  │
│  └───────────────┬──────────────────────────────────┘  │
│                  │ host.docker.internal:11434           │
│  Ollama (natif) ◄┘ → Metal → GPU du M2                  │
└────────────────────────────────────────────────────────┘
```

**Conséquence mesurée** sur un Mac M2 (8 cœurs, tous alloués à Docker) : ~5 tokens/s pour un
modèle de 0,8 B, et moins de 1 token/s estimé pour le 9 B « Fort ». Sur le GPU via Metal, le même
9 B produit 12 à 18 tokens/s.

**D'où deux serveurs en dev**, tous deux déclarés automatiquement, avec la **bascule dans
l'interface** (Administration › Serveurs, voir §5.3) :

| Serveur | Adresse vue du backend | Ollama | Pour qui |
|---|---|---|---|
| « Ollama Docker » | `http://ollama:11434` (`OLLAMA_BASE_URL`) | conteneur `ollama` : CPU sur Mac, GPU sur Linux + NVIDIA | démarrage immédiat, PC Linux avec GPU |
| « Ollama Mac (GPU) » | `http://host.docker.internal:11434` (`OLLAMA_HOST_URL`) | application Ollama installée sur macOS (Metal) | usage réel sur Mac |

`host.docker.internal` est une adresse spéciale qui désigne la machine hôte. Le backend et le
worker peuvent donc joindre les deux serveurs en même temps, et la bascule ne demande aucun
redémarrage. Le conteneur `ollama` reste démarré même s'il n'est pas utilisé : sans modèle
chargé, il ne consomme presque pas de mémoire.

### 8.2 Comparatif

| | Dev (`docker-compose.yml`) | Prod (`make prod`) |
|---|---|---|
| Lancement | `docker compose up -d`, sans `.env` obligatoire (valeurs de dev par défaut) | `make prod`, `.env.prod` obligatoire (refus si `CHANGE_ME`) |
| Ollama | « Ollama Docker » et « Ollama Mac (GPU) », au choix dans l'interface | Selon la machine (ci-dessous) |
| Modèles initiaux | Bouton « Les télécharger » (worker), une fois le serveur choisi | Téléchargés par le worker au démarrage (`PULL_MODELS_ON_START`) |
| Worker | Service `worker` (même image que le backend) | Idem |
| Backend | Cible `dev` : code monté en volume, `--reload` | Cible `prod` : code copié, utilisateur non-root, 2 workers |
| Frontend | Cible `dev` : Vite + rechargement à chaud, code monté, `node_modules` propres au conteneur | Build statique servi par nginx, qui fait proxy de `/api` |
| Ports publiés | `FRONTEND_PORT` (5173), `BACKEND_PORT` (8000), `DB_PORT` (5432) | **Uniquement** `HTTP_PORT` (nginx) |
| Redémarrage de la machine | Seul le worker repart | Tout repart (`restart: unless-stopped`) |
| Catalogue | `standard` | `CATALOG_PROFILE` : `standard` (défaut Mac) ou `large` (défaut Linux) |
| Swagger `/api/docs` | Activé | Désactivé |

**Variantes de prod** : `make prod` détecte la machine (`uname`, présence de `nvidia-smi`) et
assemble les fichiers ; `make prod PLATFORM=…` force le choix.

| `PLATFORM` | Fichiers | Serveurs Ollama déclarés |
|---|---|---|
| `mac` | `docker-compose.prod.yml` + `docker-compose.prod-mac.yml` | « Ollama Mac (GPU) » seulement (`OLLAMA_BASE_URL` vide, `OLLAMA_HOST_URL` = `host.docker.internal`) : un Ollama dans Docker n'aurait pas le GPU |
| `nvidia` | `docker-compose.prod.yml` + `docker-compose.prod-nvidia.yml` + profil `ollama-docker` | « Ollama Docker », avec le GPU réservé pour lui (et pour le worker : relevés NVML) |
| `cpu` | `docker-compose.prod.yml` + profil `ollama-docker` | « Ollama Docker », processeur uniquement |

Le frontend du conteneur a son propre dossier `node_modules` (volume anonyme `/app/node_modules`) :
les binaires natifs de Vite diffèrent entre macOS et Linux, il ne faut donc pas partager ceux du
Mac.

### 8.3 Volumes persistants

| Volume | Contenu |
|---|---|
| `db_data` | Base PostgreSQL |
| `ollama_models` | Modèles téléchargés (plusieurs Go) : ils survivent aux redémarrages et aux mises à jour |
| `documents_data` | Documents envoyés dans Jarvis (base de connaissances, pièces jointes) : **à sauvegarder** avec la base |

En mode GPU Mac, les modèles sont stockés par l'application Ollama du Mac (`~/.ollama/models`).
Les deux stockages sont **indépendants** : chaque serveur Ollama a ses propres modèles, et une
bascule ne copie rien. L'API `/admin/providers` renvoie pour chaque serveur `installed_models`
(tag, taille), `installed_bytes` et `storage` (emplacement), affichés dans Administration › Serveurs.
⚠️ `docker compose down -v` supprime les volumes, donc la base **et** les modèles du conteneur.

---

## 9. Configuration

Toutes les variables sont lues par [core/config.py](backend/app/core/config.py).

| Variable | Défaut | Rôle |
|---|---|---|
| `JARVIS_ENV` | `dev` | `dev` ou `prod` (fixée par le compose) |
| `POSTGRES_USER` / `_PASSWORD` / `_DB` | `jarvis` | Identifiants de la base |
| `POSTGRES_HOST` / `_PORT` | `db` / `5432` | Adresse de la base (fixée par le compose) |
| `JWT_SECRET` | dev : valeur fournie · prod : obligatoire | Clé de signature des jetons, 32 caractères minimum |
| `JWT_EXPIRE_MINUTES` | `10080` (7 j) | Durée de validité d'une session |
| `SUPERADMIN_EMAIL` / `_PASSWORD` | dev : `admin@jarvis.local` / `jarvis-admin` | Premier superAdmin (1er démarrage uniquement) |
| `OLLAMA_BASE_URL` | `http://ollama:11434` | Adresse du serveur « Ollama Docker », resynchronisée à chaque démarrage ; vide = pas de serveur Docker (prod Mac) |
| `OLLAMA_HOST_URL` | dev et prod Mac : `http://host.docker.internal:11434` · prod Linux : vide | Adresse du serveur « Ollama Mac (GPU) » ; vide = serveur non proposé |
| `OLLAMA_DOCKER_GPU` | `false` (`true` avec `docker-compose.prod-nvidia.yml`) | Le conteneur Ollama a un GPU NVIDIA (description du serveur) |
| `PULL_MODELS_ON_START` | `false` (prod : `true`) | Au démarrage du worker : télécharger les modèles activés absents du serveur utilisé, et lire les capacités des modèles déjà présents |
| `CATALOG_PROFILE` | `standard` | Catalogue du 1er démarrage : `standard` (16 à 32 Go) ou `large` (GPU 24 Go, Mac 48 Go et plus) ; anciens noms `dev` / `prod` acceptés |
| `CORS_ORIGINS` | dev : déduit de `FRONTEND_PORT` | Origines autorisées, séparées par des virgules |
| `WEB_CONCURRENCY` | `2` | Workers uvicorn en prod |
| `OLLAMA_MAX_LOADED_MODELS` | `2` | Prod Linux : modèles gardés en mémoire GPU simultanément |
| `HTTP_PORT` | `80` | Prod : port publié par nginx |
| `FRONTEND_PORT` / `BACKEND_PORT` / `DB_PORT` | `5173` / `8000` / `5432` | Dev : ports exposés sur la machine |
| `API_PROXY_TARGET` | `http://localhost:8000` | Dev : cible du proxy `/api` de Vite (`http://backend:8000` dans Docker) |
| `MONITORING_INTERVAL_SECONDS` | `10` | Fréquence des relevés de monitoring |
| `MONITORING_RETENTION_DAYS` | `90` | Conservation des relevés (le journal et les requêtes : 180 jours) |
| `DOCUMENTS_DIR` | `/data/documents` | Fichiers de la base de connaissances et des pièces jointes (volume `documents_data`) |
| `MAX_UPLOAD_MB` | `100` | Taille maximale d'un fichier envoyé |
| `HOST_PROC_PATH` | `/host/proc` (worker) | `/proc` de la machine monté en lecture seule : débit réseau de la machine |
| `HOST_AGENT_URL` | dev et prod Mac : `http://host.docker.internal:9101` · Linux : vide | Agent de mesure du Mac (`make host-agent`) : GPU, mémoire et processeur du Mac lui-même |
| `MONITORING_LIVE_SECONDS` | `2` | Fréquence des mesures en direct (diffusées à la page, moyennées pour l'historique) |
| `SEARXNG_URL` | `http://searxng:8080` | Moteur de recherche du bouton « Internet ». Vide = fonction désactivée (bouton masqué) |
| `SEARXNG_CONTACT_URL` | vide | Contact exigé par Wikimedia : active Wikipédia/Wikidata dans SearXNG |
| `EXPORT_BRAND` | `Jarvis` | Nom en en-tête des exports PDF / Word (ex. : l'agence) |
| `EXPORT_COLOR` | `#2563eb` | Couleur des titres, tableaux et liens des exports (`#RRGGBB`) |
| `VITE_USE_POLLING` | `true` (Docker) | Vite scrute les fichiers : rechargement fiable du code dans Docker sur Mac |

> Le superAdmin n'est créé qu'**une fois** : ensuite, il se gère depuis l'interface. Les adresses
> des serveurs « Ollama Docker » et « Ollama Mac (GPU) » suivent toujours la configuration. Le
> choix du serveur utilisé, lui, est enregistré en base et se fait dans l'interface. Les serveurs
> ajoutés depuis l'interface ne sont jamais modifiés par la configuration.

---

## 10. Scalabilité

- **Backend sans état** : la session est dans le JWT, les données sont en base. On peut lancer
  plusieurs workers ou instances derrière nginx (`WEB_CONCURRENCY`, ou `deploy.replicas`).
- **Plusieurs serveurs d'inférence** : chaque modèle est rattaché à un serveur. Exemple : petits
  modèles sur un serveur, gros modèle sur un autre GPU. Ajouter un serveur se fait depuis
  l'interface, sans redémarrage.
- **Tâches longues hors de l'API** : les téléchargements (et demain l'indexation RAG) passent
  par la table `jobs` et le worker. L'API reste réactive, et l'état est partagé par toutes ses
  instances.
- **Ollama** gère une file d'attente par modèle. Les variables `OLLAMA_NUM_PARALLEL` et
  `OLLAMA_MAX_LOADED_MODELS` règlent le parallélisme selon la mémoire GPU.
- **Évolutions possibles** :
  - répartition de charge d'un même modèle sur plusieurs serveurs (stratégie dans `registry.py`) ;
  - plusieurs workers (`deploy.replicas`) : la prise de tâche est déjà verrouillée
    (`SKIP LOCKED`). Seule la remise en file au démarrage serait à affiner ;
  - moteur haute performance (vLLM) pour de nombreux utilisateurs simultanés, via un nouveau
    `LLMProvider`.

---

## 11. Sécurité

| Sujet | Mise en œuvre |
|---|---|
| Mots de passe | Argon2 (pwdlib), jamais stockés en clair |
| Sessions | JWT HS256 signé avec `JWT_SECRET`, expiration configurable |
| Autorisations | Vérifiées **côté backend** à chaque route (`CurrentUser`, `AdminUser`, `SuperAdminUser`) |
| Isolation des données | Un utilisateur n'accède qu'à ses conversations (404 sinon) |
| Hiérarchie des rôles | Un admin ne gère que les comptes « user » ; personne ne peut changer son propre rôle ni se désactiver |
| Réseau (prod) | Seul nginx est exposé. Ollama (qui n'a **aucune authentification**) reste interne |
| Conteneur backend (prod) | Utilisateur non-root `jarvis` |
| Secrets | `.env` et `.env.prod` ignorés par git ; modèles `*.example` fournis |
| Mot de passe des NAS | Chiffré en base (Fernet, clé dérivée de `JWT_SECRET`), jamais renvoyé par l'API ; détails de connexion visibles des seuls admins. Changer `JWT_SECRET` oblige à le ressaisir |
| Accès aux NAS | Lecture seule (aucune écriture SMB dans le code) ; un compte NAS dédié en lecture seule est recommandé |
| Swagger | Désactivé en prod |

**À prévoir avant une ouverture sur Internet** : HTTPS (reverse proxy), limitation du nombre de
tentatives de connexion, éventuellement jeton en cookie `httpOnly` plutôt qu'en `localStorage`.

---

## 12. Base de connaissances (RAG)

Jarvis répond à partir des documents de la base de connaissances (devis, contrats, fiches
fournisseurs, comptes rendus…) et des pièces jointes du chat, en citant ses sources.

### 12.1 Vue d'ensemble

```
ENVOI (page Base de connaissances / 📎 du chat)            INDEXATION (worker, en arrière-plan)
navigateur ──multipart──► API                  table jobs (priorité : pièces jointes d'abord)
  · fichiers + chemins relatifs                     │
  · dossiers entiers (arborescence conservée)       ▼
                    │                          lecture (PDF, Word, PowerPoint, Excel, CSV, texte)
                    ▼                               ▼
         fichier copié sous son SHA-256       découpage en passages (~1 400 car., chevauchement)
         (volume documents_data, dédoublonné)       ▼
         + ligne `documents` (queued)         vectorisation (modèle d'embeddings, par lots de 16)
                                                    ▼
                                              `document_chunks` : texte + vecteur + index plein texte

QUESTION (chat)
question ──► embeddings ──┐
                          ├──► recherche hybride (sens + mots-clés, fusion RRF) ──► 8 passages max
question ──► plein texte ─┘                                                          │
pièces jointes courtes (entières) ───────────────────────────────────────────────────┤
                                                                                     ▼
                       message système « Voici des documents… [1] … [2] … » + question ──► LLM
                       événements SSE `sources` / `notice` ; sources enregistrées sur la réponse
```

### 12.2 Lecture et découpage

- [services/extraction.py](backend/app/services/extraction.py) : un document devient des
  **sections** avec un emplacement citable (« page 3 », « diapositive 4 », « feuille Traiteurs,
  lignes 2 à 26 », « section Budget »). PDF : `pypdf` ; Word : `python-docx` (paragraphes et
  tableaux dans l'ordre, titres) ; PowerPoint : `python-pptx` (textes, tableaux, notes) ; Excel :
  `openpyxl` ; CSV : séparateur détecté (`;` courant en France), encodage UTF-8 ou Windows.
- **Tableurs** : chaque ligne reprend les en-têtes (« Fournisseur : X · Ville : Lyon · Prix : 48 »),
  par paquets de 25 lignes. Sans cela, une ligne isolée « Saveurs & Co | Lyon | 48 » perd son sens.
- **Sans texte** (scan) : statut `empty`, signalé dans « À vérifier » (pas d'OCR pour l'instant).
- [services/chunking.py](backend/app/services/chunking.py) : passages d'environ 1 400 caractères
  (≈ 350 tokens), coupés entre paragraphes ou lignes, avec ~200 caractères de chevauchement ; jamais
  plus de 2 000 caractères.
- **Contexte du passage** : « Dossier : 2025 › Salon X › Devis · Fichier : traiteur.pdf · page 3 ».
  Il est vectorisé avec le passage et indexé en plein texte : l'arborescence (année, événement,
  catégorie) aide la recherche et est montrée au modèle.

### 12.3 Recherche hybride

[services/knowledge.py](backend/app/services/knowledge.py) (`search`), une seule requête SQL :

- **Par le sens** : distance cosinus pgvector (`<=>`) entre le vecteur de la question et celui des
  passages. Avec `qwen3-embedding`, la question est précédée d'une consigne (recommandation du
  modèle).
- **Par mots-clés** : index plein texte PostgreSQL en **français, sans accents** (`unaccent` :
  « hotel » trouve « Hôtel »), en mode « OU » (un passage qui contient plus de mots de la question
  est mieux classé). Indispensable pour les noms propres, villes et chiffres.
- **Fusion** des deux classements (Reciprocal Rank Fusion), puis : passages trouvés *uniquement* par
  le sens et trop éloignés (similarité < 0,25) écartés, **2 passages max par document**
  (diversité), budget de caractères selon le contexte du modèle.
- Question courte de suite (« et à Bordeaux ? ») : la question précédente est ajoutée à la
  recherche.
- La recherche par le sens est exacte (pas d'index HNSW) : la colonne `vector` n'a pas de dimension
  fixe, pour pouvoir changer de modèle d'embeddings. Rapide jusqu'à ~100 000 passages ; au-delà,
  ajouter un index HNSW sur la dimension du modèle choisi.

### 12.4 Construction du contexte du chat

`build_chat_context` : ~40 % du contexte du modèle (`num_ctx`) pour les **pièces jointes entières**,
~35 % pour les **passages trouvés**. Une pièce jointe trop longue est interrogée par passages,
comme la base. Le tout est inséré comme message système juste avant la question, avec des consignes
(citer [n], ne rien inventer, signaler les documents anciens). Les avis éventuels (pièce jointe
illisible, modèle d'embeddings absent…) sont envoyés au navigateur (`notice`) sans bloquer la réponse.

Coût : ces passages allongent le prompt (2 000 à 4 000 tokens), donc le délai avant le premier mot,
visible dans le monitoring.

**Filtre de pertinence** (pas de bouton côté chat, la base est toujours interrogée) : les passages de
la base ne sont gardés que si le meilleur d'entre eux atteint une similarité de **0,5**
(`LIBRARY_RELEVANCE`, `relevant_hits()`) ; les pièces jointes, elles, sont toujours gardées. Mesures
sur la base actuelle : questions liées aux documents 0,56 à 0,69 ; questions sans rapport 0,37 à 0,49
(écartées). Limite : une question sans rapport qui partage des mots avec les documents (« reformule ce
devis », « traduis : merci pour votre accueil ») atteint 0,55 à 0,66 et reçoit quand même des passages.

**Historique de la conversation** (`recent_history`) : seuls les derniers messages tenant dans ~25 %
de `num_ctx` sont renvoyés au modèle (le dernier échange est toujours gardé). Sans cette limite, une
longue conversation faisait relire 8 000 tokens à chaque question (~1 min sur un M2).

**Délai avant le premier mot** : le modèle reste chargé (`keep_alive`) ; le délai vient surtout de la
**lecture du prompt** (≈ 150–250 tokens/s sur un M2). Pour l'éviter au maximum :

- le chat appelle `POST /models/{id}/load` dès qu'un modèle est choisi : il est chargé avec les
  **mêmes options** que le chat (`num_ctx`…), sinon Ollama le rechargerait au premier message ;
  le modèle d'embeddings est préchargé en même temps (recherche dans la base) ;
- pendant l'attente, des événements `status` disent ce qui se passe vraiment (« Recherche dans les
  documents… », « Lecture des documents… », ou « Chargement du modèle en mémoire… » s'il n'est pas
  chargé).

### 12.5 Stockage et droits

- Fichiers dans le volume `documents_data` (`DOCUMENTS_DIR`), nommés par leur SHA-256 : un même
  fichier n'est stocké qu'une fois. Supprimer un document efface le fichier s'il n'est plus utilisé.
  **À sauvegarder avec la base de données.**
- Base de connaissances (`scope = library`) : lecture et ajout pour tous ; suppression et réindexation
  par l'auteur de l'ajout ou un admin ; suppression d'un dossier entier par un admin.
- Documents synchronisés (`source_id` renseigné) : gérés par leur source, ni supprimables à la
  main ni concernés par la suppression d'un dossier.
- Pièces jointes (`scope = conversation`) : visibles uniquement dans leur conversation, supprimées
  avec elle.
- Le lien « ouvrir » d'une source passe par l'API (contrôle des droits), jamais par une URL publique.
- **Changer de modèle d'embeddings** rend les anciens vecteurs incompatibles : la page Base de connaissances
  propose alors « Réindexer » (les passages restent trouvables par mots-clés en attendant).

### 12.6 Synchronisation des NAS

[services/sync.py](backend/app/services/sync.py), routes dans
[api/routes/sources.py](backend/app/api/routes/sources.py), interface « Sources synchronisées ».

```
planificateur (worker, chaque minute) ── source à échéance ? ──► job sync_source (file dédiée)
                                                                    │
     connexion SMB (smbclient, NTLM) ◄──────────────────────────────┘
     inventaire récursif des dossiers choisis : chemin → (taille, date)   ← aucun fichier lu
     comparaison avec les documents de la source (source_path, source_size, source_mtime)
        ├─ nouveau ............ téléchargé (même stockage SHA-256 que les envois) → index_document
        ├─ taille/date changée  téléchargé ; contenu différent (SHA-256) → réindexé, sinon date mise à jour
        └─ disparu ............ retiré de la base (+ fichier local s'il n'est plus utilisé)
     bilan (last_stats), état, événement dans le journal du monitoring
```

- **Lecture seule** : le code n'ouvre les fichiers distants qu'en lecture (`mode="rb"`).
- **Pas de montage** : `smbclient` parle SMB directement, sans `mount` ni privilèges Docker
  supplémentaires ; le worker doit seulement joindre le NAS (même réseau ou VPN). Les noms
  `.local` (mDNS) ne se résolvent pas depuis Docker : utiliser l'adresse IP.
- Ignorés : fichiers cachés et temporaires (`~$…`), corbeilles et dossiers techniques des NAS
  (`#recycle`, `@eaDir`, `#snapshot`, `$RECYCLE.BIN`…), formats non lus (comptés à part).
- **Prudence sur les suppressions** : si l'inventaire a rencontré une erreur (dossier illisible) ou
  si le partage paraît soudain vide, rien n'est retiré. Un NAS éteint ne vide pas la base.
- Chemin dans la base : `<nom de la source>/<chemin dans le partage>`. Renommer la source met à jour
  les chemins et le contexte des passages (recherche plein texte à jour immédiatement).
- Copies d'un même fichier dans plusieurs dossiers (fréquent sur un NAS) : indexées séparément,
  mais un passage identique n'est retourné qu'une fois par la recherche.
- Journal du monitoring : un événement par synchronisation qui change quelque chose, et seulement
  aux changements d'état pour les erreurs (« Synchronisation impossible » puis « rétablie »).
- Annulation / arrêt du worker : la tâche est reprise au redémarrage ; un passage interrompu ne
  laisse que des documents complets (chaque fichier est enregistré dans sa propre transaction).

### 12.7 Recherche sur Internet

[services/web_search.py](backend/app/services/web_search.py), bouton « Internet » du chat :
`web: off | auto | always` dans `POST /conversations/{id}/messages`. `GET /models` donne
`web_search` (fonction configurée) et, pour chaque modèle, `web_auto` (mode Auto possible).

**Toujours** : la recherche part avant la réponse, en parallèle de celle dans les documents.

**Auto** : le modèle reçoit un outil `web_search` (« tools » d'Ollama) et décide lui-même :

```
1er appel (outil proposé) ──► pas d'appel d'outil : c'est la réponse (aucun surcoût)
            │
            └─► web_search(query) ──► recherche + lecture (ci-dessous) ──► message « tool »
                                       2e appel : le modèle reprend avec les pages (cache d'Ollama :
                                       seul le nouveau texte est lu)   … au plus 2 recherches
```

- Réservé aux modèles « tools » d'au moins 7 milliards de paramètres (`can_decide`, taille lue
  dans le tag) : les plus petits cherchent pour rien ou oublient de chercher.
- La date du jour est donnée au modèle (message système) : « actuel », « cette année »…
- Mesuré sur un Mac mini M2 avec Qwen 3.5 9B : « reformule ce message » → pas de recherche ;
  « prochains salons de l'événementiel à Paris en 2027 » → recherche décidée en 6 s de réflexion,
  pages lues en 4 s.

La recherche et la lecture des pages :

```
question ──► SearXNG (conteneur, JSON) ──► 8 résultats
              lancé en parallèle de la recherche dans les documents
                 │
                 ▼
          4 premières pages téléchargées en parallèle (6 s max chacune, 2 Mo max)
          texte utile extrait par trafilatura (sans menus ni publicités)
                 │
                 ▼
          passages de ~1 200 caractères, classés par le sens (modèle d'embeddings de la base)
          → au plus 3 pages, 2 passages par page, ~25 % de num_ctx
                 │
                 ▼
          [n] Internet · titre · site  (sources « kind: web », cliquables dans le chat)
```

- **Sans modèle d'embeddings** ou si une page est illisible : ordre des pages, ou résumé du moteur.
- **Question de suite courte** (« et à Bordeaux ? ») : la question précédente est ajoutée à la
  recherche, comme pour la base de connaissances.
- **Budget** : avec Internet, les passages de la base passent de 35 % à 20 % de `num_ctx`.
- **Sécurité** :
  - les pages ne sont lues que sur des adresses **publiques**, vérifiées à chaque requête, y compris
    après une redirection (`_public_only`) : jamais la base, Ollama, le NAS ou le réseau local ;
  - les pages sont présentées au modèle comme des **informations, pas des consignes** (protection
    contre les instructions cachées dans une page) ;
  - SearXNG n'a **aucun port ouvert** : seul le backend l'interroge.
- **Confidentialité** : seule la recherche sort (mots-clés de la question). Les documents et les
  conversations ne quittent pas la machine.

### 12.8 Export des réponses (PDF / Word)

`GET /api/conversations/{id}/messages/{message_id}/export?format=pdf|docx` (réponses de Jarvis
seulement, conversation de l'utilisateur), service `app/services/export.py` :

- le Markdown de la réponse (+ la liste des sources, avec feuille et lignes) est analysé une fois
  par **markdown-it** (HTML brut désactivé : le texte du modèle ne peut pas injecter de balises) ;
- **PDF** : HTML + CSS mis en page par **WeasyPrint** (A4, en-tête nom + date, « page / total »).
  Aucun protocole autorisé pour les ressources : une image du Markdown n'est jamais téléchargée.
  L'image Docker ajoute Pango et les polices Liberation, DejaVu et Noto Color Emoji (emojis du modèle) ;
- **Word** : python-docx construit le document à partir des mêmes éléments (titres, listes,
  tableaux avec en-tête coloré, code, citations, liens cliquables). Les listes numérotées sont
  écrites en clair pour ne pas continuer d'une liste à l'autre ;
- la mise en page tourne dans un thread (`asyncio.to_thread`) : elle ne bloque pas les autres requêtes.

### 12.9 Évolutions prévues

- **OCR** des documents scannés.
- **Dossiers réservés** (finances, RH) visibles des seuls admins.
- Reclassement des passages par un modèle dédié (« reranker ») si la base devient très grande.

---

## 13. Recettes de développement

**Ajouter un champ à une table**

1. Modifier la classe dans `backend/app/models/`.
2. `make migration m="ajout du champ X"`, puis relire le fichier généré dans `alembic/versions/`.
3. `make migrate`. Le prochain démarrage du conteneur l'applique aussi automatiquement.

**Ajouter une route**

1. Créer ou compléter un fichier dans `backend/app/api/routes/` et déclarer ses schémas dans
   `schemas/`.
2. Protéger la route avec `CurrentUser`, `AdminUser` ou `SuperAdminUser`.
3. L'enregistrer dans [api/router.py](backend/app/api/router.py).
4. Côté frontend : ajouter le type dans `api/types.ts` et la fonction dans `api/endpoints.ts`.

**Vérifier avant de livrer**

```bash
make test                             # tests backend
cd frontend && npm run build          # types TypeScript + build de production
```

---

## 14. Monitoring

Onglet **Monitoring** (en haut, à côté d’Administration), réservée aux superAdmins (route protégée côté interface
**et** côté API). Elle répond à trois questions : *tout va-t-il bien ?*, *la machine suffit-elle ?*,
*chaque modèle est-il adapté à sa machine ?*

### 14.1 Collecte

| Donnée | Collectée par | Quand | Table |
|---|---|---|---|
| Processeur, mémoire, swap, disque, réseau, GPU (NVIDIA ou Mac) : mesure en direct | worker (`Monitor.live_tick`) | toutes les 2 s | aucune : `NOTIFY monitoring_live` |
| Les mêmes (moyenne des mesures en direct), temps de réponse de la base, file de tâches | worker (`Monitor.tick`) | toutes les 10 s | `monitoring_system_samples` |
| Chaque serveur Ollama actif : joignable, temps de réponse, modèles chargés (taille, part en VRAM via `/api/ps`) | worker | toutes les 10 s | `monitoring_provider_samples` |
| Chaque réponse générée : statut, tokens, délai avant le 1er mot, durée, vitesse, chargement | API (route du chat) | fin de génération | `monitoring_llm_requests` |
| Événements | worker, API, seed | au fil de l'eau | `monitoring_events` |

- **Processeur, mémoire, swap, disque** : `psutil` dans le worker. Sous Linux, `/proc/stat` et
  `/proc/meminfo` ne sont pas isolés par conteneur : ce sont les chiffres de la machine. Le disque
  mesuré est celui des données Docker (modèles, base).
- **Réseau** : le réseau d'un conteneur est isolé. Le worker lit donc `/proc/1/net/dev` de la
  machine, via son `/proc` monté en lecture seule (`HOST_PROC_PATH`), en ignorant les interfaces
  internes de Docker.
- **GPU NVIDIA** (production Linux) : NVML (`nvidia-ml-py`), avec le GPU réservé au worker dans
  `docker-compose.prod-nvidia.yml`.
- **Mac : agent de mesure** ([scripts/host_agent.py](scripts/host_agent.py)). Depuis Docker, le Mac
  est invisible (VM). L'agent tourne sur le Mac (LaunchAgent installé par `make host-agent`, appelé
  par `make dev` / `make prod`), en Python standard (`/usr/bin/python3`, 3.9+), sans droits
  administrateur, sur `127.0.0.1:9101`. Il lit :
  - GPU : `ioreg -c IOAccelerator` (`Device Utilization %`, `In use system memory`) ;
  - mémoire : `vm_stat` (anonyme − purgeable + câblée + compressée, comme le Moniteur d'activité) ;
  - swap : `sysctl vm.swapusage` ; disque : volume `/System/Volumes/Data` ;
  - processeur : `top -l 0 -s 1` en continu ; réseau : `netstat -ibn` (interfaces `en*`).

  Le script est copié dans `~/Library/Application Support/Jarvis/` : lancé depuis `~/Documents`,
  macOS demanderait une autorisation d'accès au dossier. Le worker l'interroge (`HOST_AGENT_URL`) ;
  s'il ne répond pas, il revient aux chiffres de la VM et l'écrit au journal (une fois, puis au
  retour). La température du GPU d'un Mac n'est pas lisible sans droits administrateur.
- **GPU vu par Ollama** (tout GPU, y compris celui d'un Mac) : section « GPU » du tableau de bord,
  par serveur ayant fait tourner un modèle sur GPU dans les 7 derniers jours :
  - *Mémoire GPU utilisée* = somme des `size_vram` des modèles chargés (`/api/ps`), à chaque relevé ;
  - *Activité du GPU* (estimée) = somme des durées de génération d'un intervalle ÷ durée de
    l'intervalle (plafonnée à 100 %). Au-delà de 70 % en continu, les demandes attendent leur tour.
    Ce n'est pas le taux matériel (non exposé par Ollama), mais un bon indicateur de saturation.
- **Sur Mac sans agent** : la machine mesurée est la VM Docker (`platform.release()` contient
  `linuxkit`, et l'interface le signale). L'adéquation des modèles s'appuie sur Ollama
  (`size_vram` / `size`) et reste fiable.
- Quand le GPU est mesuré directement, l'*activité estimée* n'est plus affichée ni utilisée dans la
  santé et le verdict.
- Deux boucles dans le worker, **en parallèle** des téléchargements (`asyncio.gather`), à rythme
  constant : `live_tick` (2 s) et `tick` (10 s, qui moyenne la charge mesurée en direct :
  processeur, GPU, réseau ; dernière valeur pour la mémoire et le disque).

#### Temps réel

```
worker (2 s) ──NOTIFY monitoring_live──► Postgres ──LISTEN──► API (LiveHub) ──SSE──► page Monitoring
```

- [services/live_monitoring.py](backend/app/services/live_monitoring.py) : chaque processus de
  l'API ouvre **une** connexion `asyncpg` en écoute (à la première page ouverte) et redistribue
  à toutes les pages. Il garde les 90 dernières mesures (3 min) : une page qui s'ouvre a tout de
  suite une courbe. Un commentaire SSE toutes les 15 s garde la connexion ouverte (nginx).
- Pas de nouveau service (Redis…) : Postgres sert de bus, la charge est négligeable.
- Côté interface, `LivePanel` se reconnecte seul (3 s) et signale « En attente des mesures »
  si plus rien n'arrive (worker arrêté).

### 14.2 Catalogue des mesures et points de surveillance

[services/metrics_catalog.py](backend/app/services/metrics_catalog.py) décrit chaque mesure :
section, libellé, unité, description, **sens du danger** (`above` : trop haut = mauvais ; `below` :
trop bas = mauvais, ex. la vitesse) et seuils **fixes** *Attention* / *Critique* (non modifiables :
ils suivent les recommandations courantes et évitent les réglages hasardeux).

| Mesure | Attention | Critique |
|---|---|---|
| Processeur, mémoire (hors Mac), disque | 85 % | 95 % |
| Pression mémoire (Mac) | 80 % | 90 % |
| Écriture du swap | 1 Mo/s | 10 Mo/s |
| Swap occupé, mémoire du GPU | information | — |
| GPU : utilisation (moyenne 5 min) / température | 90 % / 83 °C | 98 % / 90 °C |
| Activité du GPU (estimée, vue par Ollama) | 70 % | 90 % |
| Délai avant le 1er mot | 10 s | 30 s |
| Vitesse de génération (trop bas) | 10 tok/s | 5 tok/s |
| Taux d'erreur | 5 % | 20 % |
| Base de données / Ollama | 100 ms / 200 ms | 500 ms / 1 s |

Pourquoi ces choix :

- **Mac (mémoire unifiée)** : macOS remplit volontairement la mémoire (cache, compression). Le
  pourcentage utilisé n'est donc qu'une information ; c'est la **pression mémoire** (`100 −
  kern.memorystatus_level`) qui est jugée (`thresholds_for(host_measured)`).
- **Swap** : du swap occupé est souvent un reste d'anciens pics, sans gravité. Ce qui ralentit,
  c'est d'**écrire** dans le swap en ce moment : c'est ce débit qui est jugé.
- **Mémoire utilisée par le GPU** sur Mac : c'est de la RAM partagée, déjà jugée par la pression mémoire.

Les seuils servent :

- au **statut** de chaque carte (Opérationnel / Attention / Critique) ;
- à la **part du temps dans les seuils**, calculée sur les relevés bruts (ou sur les requêtes pour
  les mesures d'IA) ;
- aux **alertes du journal** pour les ressources de la machine, avec confirmation : il faut 3
  relevés de suite au même niveau (30 s) pour déclencher ou lever une alerte (`AlertTracker`).
- **Utilisation du GPU** : ~100 % pendant chaque réponse, ce qui est normal. `MetricDef.sustain`
  (5 min) : son statut porte sur la moyenne des 5 dernières minutes, et son alerte demande 5 min de
  dépassement continu. Dans le bloc « En direct », elle n'est pas colorée.

### 14.3 Adéquation des modèles et verdict

[services/capacity.py](backend/app/services/capacity.py) contient des fonctions pures, testées :

- **`model_fit`**, pour chaque modèle × serveur utilisé sur la période :
  - part du modèle en mémoire GPU (moyenne de `vram/size` sur les relevés où il est chargé) :
    < 95 % = *Limite* (une partie déborde sur le processeur), < 50 % = *Trop lourd* ;
  - vitesse moyenne comparée aux seuils de « Vitesse de génération » ;
  - serveur sans GPU (aucune VRAM utilisée) : information, jugée sur la vitesse seule.
- **`compute_verdict`** : « Faut-il faire évoluer la machine ? ». Il synthétise :
  - mémoire au-dessus du seuil plus de 10 % du temps ;
  - swap utilisé ;
  - processeur saturé plus de 20 % du temps ;
  - disque presque plein ;
  - mémoire GPU saturée, GPU chaud ;
  - modèles *Limite* ou *Trop lourd* ;
  - GPU très sollicité (activité au-dessus du seuil plus de 20 % du temps) ;
  - réponses lentes à démarrer (avec la part due au chargement du modèle) ;
  - Ollama Docker utilisé sur Mac (sans GPU).

  Chaque constat vient avec une recommandation, plus des notes : limite propre au Mac, et moins
  d'une heure de relevés.

Le **bandeau de santé** décrit l'état *actuel* : services, serveur utilisé, valeurs actuelles des
ressources. Les mesures calculées sur la période (délai, vitesse, erreurs, activité du GPU)
apparaissent dans ses pastilles, mais ne le font passer au plus qu'en « Attention ».

### 14.4 Tableau de bord et graphiques

- `GET /admin/monitoring/dashboard?range=` calcule tout en quelques requêtes : **une** pour toutes
  les courbes « machine », **une** pour tous leurs résumés (moyenne, min, max, part dans les
  seuils), et de même pour l'IA et les serveurs. Les intervalles viennent de `date_bin()` :
  10 s (15 min), 10 min (24 h), 1 h (7 j), 4 h (30 j), 12 h (90 j). L'API renvoie
  **tous** les intervalles, `null` sans relevé : un arrêt de Jarvis apparaît comme un **trou**.
- Graphiques (`@mui/x-charts`, composant `ThresholdChart`) conformes aux règles de visualisation
  du projet :
  - palette catégorielle validée pour les daltonismes ;
  - seuils en pointillés aux couleurs de statut ;
  - trait de 2 px et voile léger sous la courbe ;
  - un seul axe vertical ;
  - infobulle au survol, et vue tableau dans « Détails ».
- Rafraîchissement de l'historique : 10 s sur 15 min, 30 s sinon (le direct est poussé, voir plus haut). Changer de période garde l'affichage
  précédent, estompé, jusqu'à l'arrivée des nouvelles données.

### 14.5 Conservation

Le worker purge toutes les heures : relevés au-delà de `MONITORING_RETENTION_DAYS` (90 j), journal
et requêtes au-delà de 180 jours. À 10 s par relevé, 90 jours représentent environ 780 000 lignes
machine, plus une ligne par serveur et par relevé : quelques centaines de Mo au plus. Si la base
grossit trop, il suffit d'espacer les relevés ou de raccourcir la conservation.
