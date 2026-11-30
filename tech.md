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
12. [Phase 2 : contexte et RAG (conception)](#12-phase-2--contexte-et-rag-conception)
13. [Recettes de développement](#13-recettes-de-développement)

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
│ modèles, (vecteurs) │   │ prod : conteneur GPU NVIDIA │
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
├── docker-compose.prod.yml    # prod : nginx + backend + BDD + Ollama GPU
├── .env.example               # surcharges dev, facultatives (→ .env)
├── .env.prod.example          # modèle de config prod  (→ .env.prod)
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
│       ├── worker.py          # exécute les tâches de fond (téléchargements de modèles)
│       ├── catalog.yaml       # modèles proposés au 1er démarrage (profils dev / prod)
│       ├── core/              # config (.env), sécurité (JWT, mots de passe)
│       ├── db/                # moteur SQLAlchemy, base déclarative
│       ├── models/            # tables : users, llm_providers, llm_models, conversations, messages, jobs
│       ├── schemas/           # schémas Pydantic (entrées / sorties de l'API)
│       ├── services/          # logique métier (choix du modèle, bascule de serveur, file de tâches…)
│       ├── llm/               # interface LLMProvider + implémentation Ollama
│       └── api/
│           ├── deps.py        # session BDD, utilisateur courant, contrôle des rôles
│           ├── sse.py         # helpers Server-Sent Events
│           └── routes/        # auth, models, conversations, admin_*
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

La table `jobs` est générique (`kind` + `payload` JSON) : elle servira aussi à l'indexation des
dossiers de contexte en phase 2.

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
└─ created_at

jobs                    ← file des tâches de fond (worker)
├─ id, kind ("pull_model"), payload (jsonb : provider_id, tag, model_id)
├─ status (queued|running|done|error|cancelled), progress (jsonb), error
└─ created_at, started_at, finished_at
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

| | Dev (`docker-compose.yml`) | Prod (`docker-compose.prod.yml`) |
|---|---|---|
| Lancement | `docker compose up -d`, sans `.env` obligatoire (valeurs de dev par défaut) | `make prod`, `.env.prod` obligatoire |
| Ollama | « Ollama Docker » ou « Ollama Mac (GPU) », au choix dans l'interface | Conteneur `ollama/ollama` + GPU NVIDIA (un seul serveur) |
| Serveurs déclarés | `OLLAMA_BASE_URL` + `OLLAMA_HOST_URL` | `OLLAMA_BASE_URL` |
| Modèles initiaux | Bouton « Les télécharger » (worker), une fois le serveur choisi | Service `ollama-init` au premier lancement (`OLLAMA_INIT_MODELS`), puis interface |
| Worker | Service `worker` (même image que le backend) | Idem |
| Backend | Cible `dev` : code monté en volume, `--reload` | Cible `prod` : code copié, utilisateur non-root, 2 workers |
| Frontend | Cible `dev` : Vite + rechargement à chaud, code monté, `node_modules` propres au conteneur | Build statique servi par nginx, qui fait proxy de `/api` |
| Ports publiés | `FRONTEND_PORT` (5173), `BACKEND_PORT` (8000), `DB_PORT` (5432) | **Uniquement** `HTTP_PORT` (nginx) |
| Catalogue | Profil `dev` | Profil `prod` |
| Swagger `/api/docs` | Activé | Désactivé |

Le frontend du conteneur a son propre dossier `node_modules` (volume anonyme `/app/node_modules`) :
les binaires natifs de Vite diffèrent entre macOS et Linux, il ne faut donc pas partager ceux du
Mac.

### 8.3 Volumes persistants

| Volume | Contenu |
|---|---|
| `db_data` | Base PostgreSQL |
| `ollama_models` | Modèles téléchargés (plusieurs Go) : ils survivent aux redémarrages et aux mises à jour |

En mode GPU Mac, les modèles sont stockés par l'application Ollama du Mac (`~/.ollama/models`).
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
| `OLLAMA_BASE_URL` | `http://ollama:11434` | Adresse du serveur « Ollama Docker », resynchronisée à chaque démarrage |
| `OLLAMA_HOST_URL` | dev : `http://host.docker.internal:11434` · prod : vide | Adresse du serveur « Ollama Mac (GPU) » ; vide = serveur non proposé |
| `CATALOG_PROFILE` | `dev` | Profil de `catalog.yaml` (fixé par le compose) |
| `CORS_ORIGINS` | dev : déduit de `FRONTEND_PORT` | Origines autorisées, séparées par des virgules |
| `WEB_CONCURRENCY` | `2` | Workers uvicorn en prod |
| `OLLAMA_INIT_MODELS` | — | Prod : modèles téléchargés par `ollama-init` au premier lancement |
| `OLLAMA_MAX_LOADED_MODELS` | `2` | Prod : modèles gardés en mémoire GPU simultanément |
| `HTTP_PORT` | `80` | Prod : port publié par nginx |
| `FRONTEND_PORT` / `BACKEND_PORT` / `DB_PORT` | `5173` / `8000` / `5432` | Dev : ports exposés sur la machine |
| `API_PROXY_TARGET` | `http://localhost:8000` | Dev : cible du proxy `/api` de Vite (`http://backend:8000` dans Docker) |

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
| Swagger | Désactivé en prod |

**À prévoir avant une ouverture sur Internet** : HTTPS (reverse proxy), limitation du nombre de
tentatives de connexion, éventuellement jeton en cookie `httpOnly` plutôt qu'en `localStorage`.

---

## 12. Phase 2 : contexte et RAG (conception)

Objectif : pouvoir donner à Jarvis des **dossiers et fichiers de contexte** et obtenir des réponses
fondées sur ces documents, avec leurs sources.

### Fonctionnement prévu

```
Indexation                                      Question
──────────                                      ────────
Fichier / dossier                               « Que dit le contrat sur… ? »
   │ lecture (PDF, DOCX, MD, code…)                │
   ▼                                               ▼
Découpage en morceaux (~800 tokens,           embed(question)
chevauchement ~100)                                │
   │                                               ▼
   ▼                                         recherche des k morceaux
embed(morceaux) — modèle « Embeddings »      les plus proches (pgvector, cosinus)
   │                                               │
   ▼                                               ▼
document_chunks (pgvector)  ───────────────►  prompt = consignes + extraits + question
                                                   │
                                                   ▼
                                     chat_stream → réponse avec citations [fichier, page]
```

### Tables prévues

- `context_sources` : un dossier ou un ensemble de fichiers (nom, propriétaire, visibilité
  privée / partagée, **modèle d'embeddings utilisé**, état d'indexation).
- `documents` : un fichier (chemin, empreinte SHA-256 pour ne réindexer que ce qui change, type,
  taille).
- `document_chunks` : un morceau de texte, sa position (page, ligne) et son vecteur
  `vector(N)`, avec un index HNSW.
- `conversation_sources` : les sources rattachées à une conversation.

### Points d'attention

- **Un index = un modèle d'embeddings.** Les vecteurs de deux modèles différents ne sont pas
  comparables : changer de modèle d'embeddings impose de réindexer, et l'interface le signalera.
- **Accès aux dossiers depuis Docker.** Le backend, conteneurisé, ne voit pas le disque du Mac.
  Les dossiers de contexte devront être **montés en volume**, par exemple
  `~/JarvisContext:/data/context:ro` en lecture seule. Les chemins saisis dans l'interface seront
  relatifs à ce point de montage. L'envoi de fichiers par le navigateur fonctionnera sans montage.
- **Surveillance** : `watchfiles` (déjà installé avec uvicorn) pour réindexer automatiquement un
  dossier modifié.
- **Lecture des documents** : `pymupdf` (PDF), `python-docx` (Word), lecture directe pour le texte
  et le code ; `docling` pour les PDF complexes (tableaux, scans).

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
