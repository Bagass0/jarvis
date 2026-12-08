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
│ Frontend — React + Vite + TypeScript + MUI   │  chat, choix du modèle,  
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
           │ SQL (asyncpg)        │ HTTP (API OpenAI de vLLM)
┌──────────▼──────────┐   ┌───────▼─────────────────────┐
│ PostgreSQL 17       │   │ vLLM : 1 instance / modèle  │
│ + pgvector          │   │ LLM de chat + embeddings    │
│ users, conversations│   │ Mac : vllm-metal (GPU)      │
│ modèles, (vecteurs) │   │ Linux : vLLM + GPU NVIDIA   │
└─────────────────────┘   └─────────────────────────────┘
```

**Principes directeurs**

- **Tout est local** : aucun appel à un service d'IA externe.
- **Aucun modèle en dur dans le code** : les serveurs et les modèles vivent en base et se gèrent
  depuis l'interface superAdmin.
- **Le moteur d'inférence est interchangeable** : le code métier ne parle qu'à l'interface
  `LLMProvider`. vLLM en est l'implémentation.
- **Même code en dev et en prod** : seules les variables d'environnement changent.

---

## 2. Stack technique

| Couche | Technologie | Version | Pourquoi |
|---|---|---|---|
| Inférence | **vLLM** (vllm-metal sur Mac) | 0.34 | Plusieurs utilisateurs servis en parallèle (batching continu), GPU Metal (Mac) et CUDA (Linux), API compatible OpenAI, appels d'outils et raisonnement |
| Backend | **FastAPI** | 0.165 | Async natif (streaming), validation Pydantic, doc OpenAPI auto |
| Serveur ASGI | Uvicorn | 0.54 | Standard FastAPI |
| ORM | **SQLAlchemy 2** (async) + asyncpg | 2.1 / 0.32 | Typage moderne, requêtes asynchrones |
| Migrations | Alembic | 1.20 | Évolution du schéma versionnée |
| Base | **PostgreSQL 17 + pgvector** | image `pgvector/pgvector:pg17` | Une seule base pour les données ET les vecteurs du RAG |
| Client LLM | `httpx` (API OpenAI de vLLM) | | Chat en streaming, embeddings, liste des modèles servis |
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
├── docker-compose.yml         # dev : BDD + SearXNG + backend + worker + frontend (modèles : make vllm)
├── docker-compose.prod.yml    # prod : nginx + backend + worker + BDD + SearXNG
├── docker-compose.prod-mac.yml     # complément prod Mac Studio : instances vllm-metal du Mac
├── docker-compose.prod-nvidia.yml  # complément prod Linux + GPU NVIDIA : vLLM dans Docker
├── vllm/                      # Mac : instances vllm-metal (mac-16go.conf dev, mac-96go.conf prod), modèles de conversation
├── .env.example               # surcharges dev, facultatives (→ .env)
├── .env.prod.example          # modèle de config prod  (→ .env.prod)
├── scripts/host_agent.py      # Mac : agent de mesure (GPU, mémoire) pour le monitoring (make host-agent)
├── scripts/vllm_mac.py        # Mac : installe les instances vllm-metal en LaunchAgents (make vllm)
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
│       ├── seed.py            # superAdmin, serveur vLLM de la config et ses modèles
│       ├── worker.py          # tâches de fond (indexation, synchro NAS) + monitoring
│       ├── catalog.yaml       # noms, capacités et réglages des modèles servis par vLLM
│       ├── core/              # config (.env), sécurité (JWT, mots de passe), crypto (secrets en base)
│       ├── db/                # moteur SQLAlchemy, base déclarative
│       ├── models/            # tables : users, llm_*, conversations, messages, jobs, monitoring_*
│       ├── schemas/           # schémas Pydantic (entrées / sorties de l'API)
│       ├── services/          # logique métier (modèles, bascule, tâches, RAG, synchro NAS `sync.py`…)
│       ├── llm/               # interface LLMProvider + implémentation vLLM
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

Une route ne parle jamais directement à vLLM : elle passe par `get_llm_provider(provider)`, qui
renvoie l'implémentation adaptée au serveur enregistré en base.

### 4.2 API

Toutes les routes sont préfixées par `/api`. La documentation interactive est disponible en dev
sur `/api/docs`.

| Méthode | Route | Rôle | Description |
|---|---|---|---|
| GET | `/health` | public | État de l'API et de la base |
| POST | `/auth/login` | public | Connexion (formulaire OAuth2 : `username` = email) → JWT |
| GET | `/auth/me` | connecté | Profil courant |
| GET | `/models` | connecté | Modèles de chat activés + ids « Rapide » (par défaut) et « Fort » |
| GET / POST | `/conversations` | connecté | Lister (`?q=` : titre ou messages contenant ce texte) / créer ses conversations |
| GET / PATCH / DELETE | `/conversations/{id}` | propriétaire | Détail avec messages / renommer, épingler (`pinned`) / supprimer |
| POST | `/conversations/{id}/messages` | propriétaire | **Envoie un message, réponse en streaming SSE** (409 si une réponse est déjà en cours) |
| POST | `/conversations/{id}/stop` | propriétaire | Arrête la réponse en cours (partie écrite conservée) |
| GET | `/conversations/{id}/messages/{message_id}/export` | propriétaire | Réponse en PDF ou Word (`?format=pdf\|docx`) |
| GET / POST | `/admin/models` | superAdmin | Lister (servi ou non par son serveur) / déclarer un modèle |
| PATCH / DELETE | `/admin/models/{id}` | superAdmin | Régler / retirer de Jarvis |
| POST | `/admin/models/{id}/default` | superAdmin | Définir comme `strong`, `fast` ou `embedding` |
| POST | `/admin/models/{id}/refresh` | superAdmin | Relire le contexte max sur le serveur (capacités : catalogue) |
| GET / POST | `/admin/providers` | superAdmin | Serveurs (état, version, modèles servis et manquants) / en ajouter un |
| PATCH / DELETE | `/admin/providers/{id}` | superAdmin | Modifier / supprimer un serveur |
| POST | `/admin/providers/{id}/activate` | superAdmin | **Bascule** : Jarvis utilise ce serveur, les modèles y sont rattachés |
| GET | `/admin/providers/{id}/installed` | superAdmin | Modèles servis par le serveur |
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

Le chat et les mesures en direct du monitoring renvoient un flux `text/event-stream`. Chaque événement
est une ligne `data: {json}` suivie d'une ligne vide.

**Chat** — `POST /api/conversations/{id}/messages`

```
data: {"type": "start", "model": {"id": 1, "tag": "gemma-4-31b", "display_name": "Gemma 4 31B"}, "title": "…"}
data: {"type": "thinking", "content": "…"}     ← 0..n fois (modèles « thinking »)
data: {"type": "token", "content": "Bonjour"}   ← 0..n fois
data: {"type": "done", "message_id": 42}        ← ou {"type": "error", "message": "…"}
```

Déroulement côté serveur :

1. Vérifie que la conversation appartient à l'utilisateur.
2. Choisit le modèle : celui demandé → celui de la conversation → « Rapide » (par défaut)
   → « Fort » → le premier disponible.
3. **Enregistre le message de l'utilisateur et la réponse, vide et « en cours »**
   (`messages.generating_at`), et met à jour le titre et la date de la conversation.
4. Lance la génération en **tâche de fond** (`asyncio.create_task`) : historique, documents,
   `chat_stream`. Les événements passent par une file que le flux SSE relaie au navigateur.
5. **Quitter la page ne coupe rien** : la tâche ne dépend pas de la connexion. Une tâche
   `heartbeat` réenregistre la réponse en cours **chaque seconde** (contenu, raisonnement,
   sources, `generating_at`).
6. À la fin, la réponse est enregistrée et `generating_at` remis à NULL. Si elle est interrompue
   (Stop, erreur), **la partie écrite est gardée** ; une réponse restée vide est supprimée.

Revenir sur la conversation : `GET /conversations/{id}` renvoie la réponse partielle avec
`generating: true`, et la page la relit chaque seconde jusqu'à la fin. Une seule réponse à la fois
par conversation (409 sinon).

**Stop** (`POST /conversations/{id}/stop`) : marque `stop_requested` en base et annule la tâche si
elle tourne dans ce processus ; sinon (prod : 2 processus uvicorn), elle s'arrête à sa prochaine
sauvegarde, au plus 1 s plus tard. Une réponse sans sauvegarde depuis 30 s (`GENERATION_STALE` :
serveur redémarré pendant la génération) est considérée comme terminée.

La génération ouvre ses propres sessions de base (`SessionLocal`) : la session de la requête
n'existe plus une fois la réponse HTTP commencée.

Côté client, `fetch` + `ReadableStream` sont utilisés plutôt que `EventSource`, car ce dernier ne
permet ni le `POST` ni l'en-tête `Authorization`.

### 4.4 Tâches de fond : le worker

Indexer des milliers de documents ou synchroniser un NAS prend du temps. Ce travail n'est donc pas
fait pendant une requête HTTP, mais par un service à part, le **worker**
([app/worker.py](backend/app/worker.py)), avec la table `jobs` comme file d'attente :

```
Interface ──POST──► API ──INSERT job (queued)──► table jobs ◄──prend le job── worker
    ▲                                               │  progression          │
    └─────────────── GET (état, progression) ───────┘◄──────────────────────┘
```

- Le worker prend les tâches une par une (`SELECT … FOR UPDATE SKIP LOCKED` : sûr même avec
  plusieurs workers) et écrit la progression en base.
- **Le travail continue même si la page est fermée**, et tous les onglets voient la même
  progression.
- **Reprise** : au démarrage, le worker remet en file les tâches restées « en cours » (arrêt,
  redémarrage).

La table `jobs` est générique (`kind` + `payload` JSON) : elle sert à **l'indexation des
documents** (`index_document`, voir §12) et à la **synchronisation des NAS** (`sync_source`,
§12.6). Chaque tâche a une **priorité** : une pièce jointe du chat passe avant un import de milliers
de fichiers, et l'indexation des envois manuels avant celle des fichiers du NAS.

Le worker fait tourner quatre boucles en parallèle (`asyncio.gather`) : la file principale
(indexation), la file des **synchronisations** (une lecture de NAS qui dure ne bloque pas
l'indexation, qui démarre au fil des fichiers reçus), le **planificateur** (chaque minute,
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
   - crée **si absent** le superAdmin ;
   - crée ou **met à jour** le serveur « vLLM » de la configuration (`VLLM_URLS` : une adresse par
     instance) ; au tout premier démarrage, il devient le serveur principal. Ensuite, c'est le
     choix fait dans l'interface qui compte ;
   - déclare les modèles servis par les instances, avec le nom, les capacités et les réglages du
     catalogue, et leur donne les rôles par défaut encore libres (§5.5) ;
3. `uvicorn` : `--reload` en dev, plusieurs workers en prod.

Le seed tourne **avant** uvicorn pour éviter que plusieurs workers ne le lancent en parallèle.

---

## 5. Couche LLM

### 5.1 L'interface `LLMProvider`

Définie dans [backend/app/llm/provider.py](backend/app/llm/provider.py) :

| Méthode | Rôle |
|---|---|
| `health()` | En ligne ? version ? |
| `list_installed()` | Modèles servis par le serveur |
| `running_models()` | Modèles chargés (avec vLLM : les mêmes, chaque instance garde le sien en mémoire) |
| `show(tag)` | Contexte max du modèle servi (`max_model_len`) |
| `chat_stream(tag, messages, options, think, tools)` | Génération en streaming (contenu, raisonnement, appels d'outils) |
| `embed(tag, texts)` | Vectorisation (pour le RAG) |

[VllmProvider](backend/app/llm/vllm_provider.py) l'implémente sur l'API compatible OpenAI de vLLM
(`/v1/models`, `/v1/chat/completions`, `/v1/embeddings`) avec `httpx`, et traduit les erreurs en
`ProviderError`. Un serveur peut regrouper **plusieurs instances** (une par modèle : vLLM ne sert
qu'un modèle par instance) : `base_url` contient leurs adresses séparées par des virgules, et chaque
appel part vers l'instance qui sert le modèle demandé. [registry.py](backend/app/llm/registry.py)
associe chaque serveur enregistré en base à un client, gardé en cache.

**Ajouter un autre moteur** :

1. ajouter une valeur à `ProviderKind` ;
2. écrire une classe qui implémente `LLMProvider` ;
3. l'enregistrer dans `get_llm_provider`.

Le reste de l'application n'a pas à changer.

### 5.2 Registre des modèles

Chaque modèle déclaré (table `llm_models`) porte :

- **son serveur** (`provider_id`) : on peut avoir le même tag sur plusieurs serveurs ;
- **sa catégorie** : `chat`, `code`, `vision` ou `embedding` (les modèles d'embeddings ne sont
  jamais proposés dans le chat) ;
- **ses capacités** (catalogue) **et son contexte max** (lu sur le serveur via `show()`) ;
- **ses réglages** (`params`, en JSON) : `temperature`, `top_p`, `num_ctx`, `think` ;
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

Les modèles que la cible ne sert pas restent déclarés, marqués « Pas servi ici », jusqu'à ce que
leur instance y soit lancée. Revenir en arrière est instantané.

Le serveur **géré par la configuration** (`config_key` = `vllm`) a ses adresses
définies par `VLLM_URLS`, resynchronisées à chaque démarrage : elles ne sont pas modifiables dans
l'interface, et ce serveur ne peut pas être supprimé (seulement désactivé). Les serveurs
ajoutés depuis l'interface (`config_key` vide) se modifient librement.

### 5.4 Des réglages aux paramètres d'appel

`chat_options()` ([services/llm_service.py](backend/app/services/llm_service.py)) convertit les
réglages stockés en paramètres d'appel :

```python
{"options": {"temperature": 1.0, "top_p": 0.95, "num_ctx": 32768}, "think": True}
```

- Une valeur vide (`None`) n'est pas envoyée : le modèle garde sa valeur par défaut.
- `think` n'est transmis **qu'aux modèles qui ont la capacité `thinking`** (dans
  `chat_template_kwargs.enable_thinking` pour vLLM), sinon leur modèle de conversation l'ignorerait
  ou échouerait.
- `num_ctx` limite l'historique envoyé ; le plafond réel est le `--max-model-len` de l'instance.

### 5.5 Catalogue

[backend/app/catalog.yaml](backend/app/catalog.yaml) décrit les modèles que Jarvis sait servir :
nom affiché, catégorie, capacités, réglages (ex. Gemma 4 31B : température 1.0, top_p 0.95). Les
modèles réellement servis sont découverts sur les instances vLLM (`sync_vllm_models`, à chaque
démarrage du backend) :

- un modèle servi et inconnu est déclaré avec les informations du catalogue ;
- les rôles par défaut (Rapide, Fort, embeddings) encore libres vont au premier modèle servi de
  chaque type, **dans l'ordre du catalogue** : Qwen 3.5 9B passe avant Qwen 3.5 4B, etc. ;
- les modèles de chat du catalogue non servis ici sont déclarés quand même (prévus pour une autre
  machine) ; seul rôle possible pour eux : « Fort » (Gemma 4 31B l'est donc partout, grisé sur le
  Mac de développement) ;
- un modèle déjà déclaré n'est plus touché : les réglages faits dans l'interface priment.

---

## 6. Base de données

```
users                         llm_providers
├─ id                         ├─ id
├─ email (unique)             ├─ name (unique), description
├─ full_name                  ├─ kind ("vllm"), base_url (adresses des instances)
├─ hashed_password (argon2)   ├─ config_key (vllm|NULL, unique)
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
├─ id, kind (index_document|sync_source), payload (jsonb), priority
├─ status (queued|running|done|error|cancelled), progress (jsonb), error
└─ created_at, started_at, finished_at

monitoring_system_samples    ← relevé machine + base toutes les 10 s (moyenne des mesures en direct)
├─ cpu_percent, mem_*, swap_*, disk_*, net_rx/tx_bytes_per_s, gpu_* (NVIDIA ou Mac), db_latency_ms
├─ machine_label, cpu_count : renseignés quand la mesure vient de l'agent du Mac
├─ swap_out_bytes_per_s (écriture du swap), memory_pressure_percent (Mac)
└─ created_at
monitoring_provider_samples  ← relevé de chaque serveur de modèles actif (provider_id, cascade)
└─ online, latency_ms, loaded_models (jsonb : [{"tag"}]), created_at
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
conversation** → **« Rapide » (par défaut)** → **« Fort »** → **premier modèle activé**, en
ignorant pour les trois derniers les modèles que la machine ne sert pas. Le sélecteur est une
seule liste : Rapide, Fort, les autres modèles servis, puis ceux qui ne le sont pas (grisés). Il est envoyé avec chaque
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
vLLM l'utilise à vitesse native.

```
┌──────────────── Serveur Linux ────────────────┐
│   [vllm]   [backend]   [db]   [nginx]         │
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
GPU d'Apple. Un modèle dans Docker sur Mac tournerait donc **uniquement sur le CPU**, environ 5 à
10 fois plus lentement.

```
┌──────────────────────── macOS ─────────────────────────┐
│  ┌──────── VM Linux (Docker Desktop) ───────────────┐  │
│  │  [backend]  [db]                                 │  │
│  │  matériel virtuel : CPU ✅ RAM ✅ GPU ❌           │  │
│  └───────────────┬──────────────────────────────────┘  │
│                  │ host.docker.internal:8101, 8102…     │
│  vllm-metal ◄────┘ → Metal → GPU de la puce Apple       │
└────────────────────────────────────────────────────────┘
```

**Conséquence mesurée** sur un Mac M2 (8 cœurs, tous alloués à Docker) : ~5 tokens/s pour un
modèle de 0,8 B sur le CPU, contre 12 à 18 tokens/s pour un 9 B sur le GPU via Metal.

**D'où vLLM hors de Docker sur Mac** : `make vllm` ([scripts/vllm_mac.py](scripts/vllm_mac.py))
installe une instance **vllm-metal** par modèle, décrite dans un fichier de `vllm/` (une ligne par
instance : port, part de mémoire, contexte, poids Hugging Face au format MLX, noms servis, options
vLLM), sous forme de LaunchAgents qui démarrent avec la session :

| Fichier | Machine | Instances |
|---|---|---|
| `vllm/mac-16go.conf` | Mac de développement 16 Go | 8101 : Qwen 3.5 9B (« Rapide » ; « Fort » = Gemma, grisé), 8102 : Qwen3 Embedding 0.6B |
| `vllm/mac-96go.conf` | Mac Studio 96 Go (prod) | 8101 : Gemma 4 31B, 8102 : Qwen 3.5 9B (« Rapide »), 8103 : Qwen3 Embedding 0.6B |

`host.docker.internal` est une adresse spéciale qui désigne la machine hôte : le backend et le
worker joignent les instances par `VLLM_URLS`. Les modèles Gemma 4 utilisent le modèle de
conversation `vllm/templates/tool_chat_template_gemma4.jinja` (appels d'outils et raisonnement).

### 8.2 Comparatif

| | Dev (`docker-compose.yml`) | Prod (`make prod`) |
|---|---|---|
| Lancement | `docker compose up -d`, sans `.env` obligatoire (valeurs de dev par défaut) | `make prod`, `.env.prod` obligatoire (refus si `CHANGE_ME`) |
| Modèles | Instances vllm-metal du Mac (`make vllm`, `vllm/mac-16go.conf`) | Selon la machine (ci-dessous) |
| Poids des modèles | Téléchargés par vLLM (Hugging Face) au premier lancement d'une instance | Idem |
| Worker | Service `worker` (même image que le backend) | Idem |
| Backend | Cible `dev` : code monté en volume, `--reload` | Cible `prod` : code copié, utilisateur non-root, 2 workers |
| Frontend | Cible `dev` : Vite + rechargement à chaud, code monté, `node_modules` propres au conteneur | Build statique servi par nginx, qui fait proxy de `/api` |
| Ports publiés | `FRONTEND_PORT` (5173), `BACKEND_PORT` (8000), `DB_PORT` (5432) | **Uniquement** `HTTP_PORT` (nginx) |
| Redémarrage de la machine | Seul le worker repart | Tout repart (`restart: unless-stopped`) |
| Swagger `/api/docs` | Activé | Désactivé |

**Variantes de prod** : `make prod` détecte la machine (`uname`, présence de `nvidia-smi`) et
assemble les fichiers ; `make prod PLATFORM=…` force le choix.

| `PLATFORM` | Fichiers | Modèles |
|---|---|---|
| `mac` | `docker-compose.prod.yml` + `docker-compose.prod-mac.yml` | Instances vllm-metal du Mac Studio (`make vllm VLLM_CONF=vllm/mac-96go.conf`), `VLLM_URLS` = `host.docker.internal:8101,8102,8103` |
| `nvidia` | `docker-compose.prod.yml` + `docker-compose.prod-nvidia.yml` | vLLM dans Docker (`vllm-fast` : Qwen 3.5 9B FP8, « Rapide » ; `vllm-chat` : Gemma 4 31B, « Fort » ; `vllm-embed` : Qwen3 Embedding 0.6B), GPU partagé entre eux (et le worker : relevés NVML) |

Sans Mac ni GPU NVIDIA détecté (`PLATFORM=none`), `make prod` s'arrête avec un message : vLLM
demande un GPU, il n'y a pas de mode processeur seul.

Le frontend du conteneur a son propre dossier `node_modules` (volume anonyme `/app/node_modules`) :
les binaires natifs de Vite diffèrent entre macOS et Linux, il ne faut donc pas partager ceux du
Mac.

### 8.3 Volumes persistants

| Volume | Contenu |
|---|---|
| `db_data` | Base PostgreSQL |
| `hf_cache` | Prod NVIDIA : poids des modèles téléchargés par vLLM (plusieurs dizaines de Go), conservés entre les redémarrages |
| `documents_data` | Documents envoyés dans Jarvis (base de connaissances, pièces jointes) : **à sauvegarder** avec la base |

Sur Mac, les poids sont dans le cache Hugging Face du Mac (`~/.cache/huggingface`), hors de
Docker. L'API `/admin/providers` renvoie pour chaque serveur `installed_models` (modèles servis) et
`missing_models` (modèles activés qu'il ne sert pas), affichés dans Administration › Serveurs.
⚠️ `docker compose down -v` supprime les volumes, donc la base.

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
| `VLLM_URLS` | dev : `host.docker.internal:8101,8102` · prod Mac : `…:8101,8102,8103` · prod NVIDIA : `vllm-chat`, `vllm-embed` | Adresses des instances vLLM (une par modèle), séparées par des virgules : serveur « vLLM », resynchronisé à chaque démarrage |
| `HF_TOKEN` | vide | Prod NVIDIA : jeton Hugging Face, facultatif (modèles publics) |
| `CORS_ORIGINS` | dev : déduit de `FRONTEND_PORT` | Origines autorisées, séparées par des virgules |
| `WEB_CONCURRENCY` | `2` | Workers uvicorn en prod |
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
> du serveur « vLLM » suivent toujours la configuration (`VLLM_URLS`). Le
> choix du serveur utilisé, lui, est enregistré en base et se fait dans l'interface. Les serveurs
> ajoutés depuis l'interface ne sont jamais modifiés par la configuration.

---

## 10. Scalabilité

- **Backend sans état** : la session est dans le JWT, les données sont en base. On peut lancer
  plusieurs workers ou instances derrière nginx (`WEB_CONCURRENCY`, ou `deploy.replicas`).
- **Plusieurs serveurs d'inférence** : chaque modèle est rattaché à un serveur. Exemple : petits
  modèles sur un serveur, gros modèle sur un autre GPU. Ajouter un serveur se fait depuis
  l'interface, sans redémarrage.
- **Tâches longues hors de l'API** : l'indexation RAG et la synchronisation des NAS passent
  par la table `jobs` et le worker. L'API reste réactive, et l'état est partagé par toutes ses
  instances.
- **vLLM** sert plusieurs conversations à la fois sur un même modèle (batching continu, cache
  paginé) : la part de mémoire GPU de chaque instance (`--gpu-memory-utilization`) fixe combien de
  conversations tiennent en même temps.
- **Évolutions possibles** :
  - répartition de charge d'un même modèle sur plusieurs serveurs (stratégie dans `registry.py`) ;
  - plusieurs workers (`deploy.replicas`) : la prise de tâche est déjà verrouillée
    (`SKIP LOCKED`). Seule la remise en file au démarrage serait à affiner.

---

## 11. Sécurité

| Sujet | Mise en œuvre |
|---|---|
| Mots de passe | Argon2 (pwdlib), jamais stockés en clair |
| Sessions | JWT HS256 signé avec `JWT_SECRET`, expiration configurable |
| Autorisations | Vérifiées **côté backend** à chaque route (`CurrentUser`, `AdminUser`, `SuperAdminUser`) |
| Isolation des données | Un utilisateur n'accède qu'à ses conversations (404 sinon) |
| Hiérarchie des rôles | Un admin ne gère que les comptes « user » ; personne ne peut changer son propre rôle ni se désactiver |
| Réseau (prod) | Seul nginx est exposé. vLLM (lancé **sans authentification**) reste interne : réseau Docker, ou la machine elle-même sur Mac |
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

**Délai avant le premier mot** : avec vLLM, chaque modèle reste chargé dans son instance ; le délai
vient surtout de la **lecture du prompt** (≈ 150–250 tokens/s sur un M2, bien plus sur un GPU de
production). vLLM garde en cache le début des prompts déjà lus (*prefix caching*) : l'historique
d'une conversation n'est pas relu à chaque question. Pendant l'attente, des événements `status`
disent ce qui se passe vraiment (« Recherche dans les documents… », « Lecture des sources… »).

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

**Auto** : le modèle reçoit un outil `web_search` (appel d'outils au format OpenAI, analysé par
le `--tool-call-parser` de vLLM) et décide lui-même :

```
1er appel (outil proposé) ──► pas d'appel d'outil : c'est la réponse (aucun surcoût)
            │
            └─► web_search(query) ──► recherche + lecture (ci-dessous) ──► message « tool »
                                       2e appel : le modèle reprend avec les pages (cache de vLLM :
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
    après une redirection (`_public_only`) : jamais la base, vLLM, le NAS ou le réseau local ;
  - les pages sont présentées au modèle comme des **informations, pas des consignes** (protection
    contre les instructions cachées dans une page) ;
  - SearXNG n'a **aucun port ouvert** : seul le backend l'interroge.
- **Confidentialité** : seule la recherche sort (mots-clés de la question). Les documents et les
  conversations ne quittent pas la machine.

### 12.8 Fichiers fabriqués (PDF / Word / Excel / PowerPoint)

Fabriqués **seulement à la demande** (outil `create_file`, ci-dessous ; pas de bouton d'export sous
les réponses). Mise en page : service `app/services/export.py` :

- le Markdown du fichier (+ la liste des sources éventuelles) est analysé une fois
  par **markdown-it** (HTML brut désactivé : le texte du modèle ne peut pas injecter de balises) ;
- **PDF** : HTML + CSS mis en page par **WeasyPrint** (A4, en-tête nom + date, « page / total »).
  Aucun protocole autorisé pour les ressources : une image du Markdown n'est jamais téléchargée.
  L'image Docker ajoute Pango et les polices Liberation, DejaVu et Noto Color Emoji (emojis du modèle) ;
- **Word** : python-docx construit le document à partir des mêmes éléments (titres, listes,
  tableaux avec en-tête coloré, code, citations, liens cliquables). Les listes numérotées sont
  écrites en clair pour ne pas continuer d'une liste à l'autre ;
- **Excel** (`export_xlsx.py`, openpyxl) : un tableau = une feuille nommée d'après le titre qui le
  précède ; « 12 000 € », « 8 500,50 », « 15 % », « 3 k€ » deviennent des nombres avec leur format ;
  une ligne « Total… » reçoit des formules `SUM()` ; en-tête coloré, filtres, 1re ligne figée. Le
  texte hors tableaux va dans une feuille « Notes » ;
- **PowerPoint** (`export_pptx.py`, python-pptx, 16:9) : diapo de titre à la couleur de l'agence,
  puis une diapo par titre `#`/`##`, une diapo « (suite) » quand le contenu déborde (9 lignes ou
  9 lignes de tableau) ; pied de page et numéro ;
- la mise en page tourne dans un thread (`asyncio.to_thread`) : elle ne bloque pas les autres requêtes.

**Fiche de style** (`FileStyle`, tout facultatif, sinon style maison) : `font`, `font_size`, `color`,
`text_color` (hexa ou nom : « bordeaux », « bleu marine »…), `landscape`, `cover_page`, `header`,
`footer`, `page_numbers`, `line_spacing`, `dark` (diapos sur fond sombre). Les valeurs illisibles
sont ignorées (une police n'accepte que lettres, chiffres, espaces et tirets : rien ne peut sortir
du CSS). Côté PDF, une police absente de l'image Docker est remplacée par Liberation/DejaVu.

**Schémas** (`app/services/diagram.py`) : un bloc ```dot (Graphviz, installé dans l'image Docker) ou
```mermaid (organigrammes `graph`/`flowchart`, convertis en Graphviz) est dessiné : SVG dans le PDF,
PNG 200 ppp dans Word et PowerPoint (une diapo par schéma), ignoré dans Excel ; style aux couleurs
du document. Le modèle décrit le schéma en quelques lignes au lieu de le dessiner en caractères
(bien moins de tokens). Les attributs Graphviz qui lisent des fichiers (image, shapefile,
imagepath, fontpath…) sont refusés ; 20 000 caractères et 15 s au plus. Un schéma illisible reste
un bloc de code.

**Fichiers fabriqués par le chat** (`app/services/file_tool.py`) : l'outil `create_file` (format,
titre, contenu Markdown, style) est proposé aux modèles qui savent décider (`web_search.can_decide` :
outils + au moins 7 milliards), en plus de `web_search` en mode Auto, **et seulement si la question
parle d'un fichier** (`file_tool.asked` : fichier, Word, PDF, Excel, PowerPoint, diapo, document,
télécharger, exporter…) ou si la réponse précédente en a fabriqué un (retouche). Sans ces mots,
l'outil n'est pas proposé : pas de fichier sans raison, et un prompt plus court. La consigne du
prompt système (et la description de l'outil) précise : seulement sur demande explicite. La boucle d'outils de `send_message` exécute
chaque appel (4 tours au plus, 3 fichiers par réponse, aucun outil au dernier tour) ; un appel
invalide renvoie l'erreur au modèle pour qu'il corrige ; un fichier coupé parce que le contexte est
plein (`ChatChunk.truncated`, `finish_reason` « length ») lui demande de refaire plus court. Quand
l'outil est proposé, la moitié du contexte est gardée pour la réponse (`FILE_OUTPUT_SHARE`). Le fichier n'est **pas stocké** : sa
description est enregistrée dans `messages.files` (JSONB) et il est mis en page au téléchargement,
`GET /api/conversations/{id}/messages/{message_id}/files/{n}` (tous les fichiers de la réponse en
ZIP : `…/files`). Événement SSE `files` (liste complète) ; statut « Rédaction du fichier… » dès que
vLLM annonce l'appel (`ChatChunk.tool_started`). Comme dans Claude, la réponse présente chaque fichier
(son rôle, quelques puces sur son contenu) et l'interface affiche une carte par fichier (icône,
titre, « Document · PDF », clic = téléchargement) puis « Tout télécharger » s'il y en a plusieurs.

**Taille du prompt** (`app/services/prompt_budget.py`) : avant chaque appel au modèle, `fit` vérifie
que consignes + outils + historique + documents + pages web tiennent dans le contexte du modèle en
gardant 30 % pour la réponse (estimation prudente : 3 caractères par token). Sinon il retire les plus
anciens échanges, puis raccourcit les plus longs documents ou résultats d'outils, et en dernier
recours la question (début et fin gardés). Si le serveur refuse quand même (« maximum context
length »), la génération réessaie avec 30 % de marge en plus (2 fois au plus).

**Actions sur les messages** : `SendMessageIn.edit_from` (id d'une question) supprime cette question
et la suite avant le nouvel échange (modifier une question, relancer une réponse) ;
`POST /api/conversations/{id}/fork {"message_id"}` crée une conversation « (suite) » avec les messages
jusqu'à celui-ci et sa réponse (les pièces jointes ne sont pas copiées).

### 12.8 bis Bouton « Réflexion »

Les Qwen 3.x répondent avec ou sans phase de réflexion (`chat_template_kwargs.enable_thinking`),
mais ne choisissent pas seuls (contrairement à Claude). C'est donc l'utilisateur qui décide :
bouton **Réflexion** sous la zone de saisie (mémorisé dans le navigateur, désactivé par défaut),
envoyé dans `SendMessageIn.think`. Il s'applique aux modèles qui savent raisonner, sauf ceux dont
le réglage `think` est `false` (réflexion coupée par l'admin) ; sans le champ, le réglage
du modèle s'applique. `GET /models` retire la capacité `thinking` des modèles dont la réflexion est
coupée : le bouton et l'ampoule du sélecteur n'apparaissent pas pour eux.

### 12.8 ter Modèle « Fort » des grosses machines : Gemma 4 31B

Choisi pour un GPU NVIDIA de 48 Go ou un Mac Studio de 96 Go (meilleur généraliste à cette taille,
langues européennes). Il se pilote comme Qwen : outils (`--tool-call-parser gemma4`), réflexion
(`--reasoning-parser gemma4`, `chat_template_kwargs.enable_thinking`, désactivée par défaut), avec
le modèle de conversation de vLLM 0.34.0 copié dans `vllm/templates/tool_chat_template_gemma4.jinja`
(non fourni dans les paquets vLLM). Réglages recommandés par Google : température 1.0, top_p 0.95.

| Machine | Fichier | Fort | Rapide | Vectorisation |
|---|---|---|---|---|
| Linux + GPU NVIDIA 48 Go | `docker-compose.prod-nvidia.yml` | `google/gemma-4-31B-it-qat-w4a16-ct` (4 bits officiel, 23 Go) | `RedHatAI/Qwen3.5-9B-FP8-dynamic` (instance `vllm-fast`) | `Qwen/Qwen3-Embedding-0.6B` |
| Mac Studio 96 Go | `vllm/mac-96go.conf` | `mlx-community/gemma-4-31B-it-qat-4bit` | `mlx-community/Qwen3.5-9B-4bit` (instance 8102) | `Qwen3-Embedding-0.6B-8bit` |

Le modèle de vectorisation reste celui du Mac de développement : en changer imposerait de
réindexer la base. Alternatives au catalogue, à comparer sur des questions réelles :
`qwen3.8-27b`, `mistral-small-3.2-24b` (sans réflexion). Dans `vllm/*.conf`, les fichiers `.jinja`
sont relatifs au fichier de configuration (`scripts/vllm_mac.py` les résout).

### 12.8 quater Lancer un autre modèle de chat (Administration › Modèles)

Le superAdmin lance un modèle du catalogue « pas servi ici » (menu ⋮ › « Lancer sur cette
machine »). Jarvis ne pilote ni Docker ni le Mac : l'instance de chat est confiée à un **gardien**,
`scripts/vllm_slot.py` (Python standard), qui lance `vllm serve` et change de modèle à la demande.

```
Admin ─POST /admin/models/{id}/launch─▶ backend ──écrit──▶ /slot/chat.json ◀──lit (2 s)── gardien
                                                                                  │ arrête l'ancien
Admin ◀─GET /admin/models/launch (3 s)─ backend ◀──lit─── /slot/chat.status.json ◀┘ lance le nouveau
```

- **Catalogue** (`serve` d'une fiche) : noms servis, poids Mac
  (MLX) et NVIDIA, options vLLM (`{templates}` = `vllm/templates`), options en plus sur NVIDIA,
  mémoire nécessaire par machine. `spec_for(tag)` choisit selon `VLLM_PLATFORM`.
- **Dossier partagé** (`VLLM_SLOT_DIR=/slot`) : Mac = `~/Library/Application Support/Jarvis/slot`
  monté dans le backend (gardien installé par `make vllm`, ligne marquée `slot` de `vllm/*.conf`) ;
  NVIDIA = volume `vllm_slot` partagé avec `vllm-chat`, dont le gardien est la commande.
- **Un seul modèle de chat** : le nouveau remplace l'ancien, seulement arrêté (poids conservés dans
  le cache Hugging Face : relance sans téléchargement). Les rôles « Rapide » / « Fort » ne bougent
  pas ; le chat prend le premier modèle servi parmi Rapide, Fort, puis les autres. Dès que le modèle est prêt,
  sa taille de contexte est lue sur le serveur.
- **Avancement** : `chat.status.json` (`starting` / `ready` / `error`, dernière ligne utile du
  journal `chat.log`). En erreur, le gardien réessaie toutes les 30 s ; le bandeau l'affiche.
- **Mémoire** : la fenêtre de confirmation compare la mémoire demandée (`memory_gb`) à celle de la
  machine (dernier relevé du monitoring : GPU NVIDIA, ou mémoire du Mac) et prévient, sans bloquer.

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
| Chaque serveur de modèles actif : joignable, temps de réponse, modèles servis (`/v1/models` de chaque instance vLLM) | worker | toutes les 10 s | `monitoring_provider_samples` |
| Chaque réponse générée : statut, tokens, délai avant le 1er mot, durée, vitesse | API (route du chat) | fin de génération | `monitoring_llm_requests` |
| Événements | worker, API, seed | au fil de l'eau | `monitoring_events` |

- **Processeur, mémoire, swap, disque** : `psutil` dans le worker. Sous Linux, `/proc/stat` et
  `/proc/meminfo` ne sont pas isolés par conteneur : ce sont les chiffres de la machine. Le disque
  mesuré est celui des données Docker (base, documents, poids des modèles en prod NVIDIA).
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
- **Sur Mac sans agent** : la machine mesurée est la VM Docker (`platform.release()` contient
  `linuxkit`, et l'interface le signale) et le GPU du Mac n'est pas suivi. L'adéquation des
  modèles, jugée sur leur vitesse, reste fiable.
- Mémoire du GPU : vLLM réserve d'avance la part fixée par instance (poids + cache des
  conversations) ; une mémoire GPU « pleine » est donc normale.
- Deux boucles dans le worker, **en parallèle** des tâches de fond (`asyncio.gather`), à rythme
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
| Délai avant le 1er mot | 10 s | 30 s |
| Vitesse de génération (trop bas) | 10 tok/s | 5 tok/s |
| Taux d'erreur | 5 % | 20 % |
| Base de données / serveur de modèles (vLLM) | 100 ms / 200 ms | 500 ms / 1 s |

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

- **`model_fit`**, pour chaque modèle × serveur utilisé sur la période : vitesse moyenne comparée
  aux seuils de « Vitesse de génération » (*Adapté*, *Limite*, *Trop lent*). Avec vLLM, un modèle
  est toujours entièrement sur le GPU : s'il ne tient pas, son instance ne démarre pas.
- **`compute_verdict`** : « Faut-il faire évoluer la machine ? ». Il synthétise :
  - mémoire au-dessus du seuil plus de 10 % du temps ;
  - swap utilisé ;
  - processeur saturé plus de 20 % du temps ;
  - disque presque plein ;
  - GPU chaud ;
  - modèles *Limite* ou *Trop lent* ;
  - réponses lentes à démarrer.

  Chaque constat vient avec une recommandation, plus des notes : limite propre au Mac, et moins
  d'une heure de relevés.

Le **bandeau de santé** décrit l'état *actuel* : services, serveur utilisé, valeurs actuelles des
ressources. Les mesures calculées sur la période (délai, vitesse, erreurs)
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
