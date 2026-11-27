# Jarvis

**Ton IA personnelle, 100 % locale.** Jarvis est une application web de chat qui s'appuie sur des
modèles de langage (LLM) gratuits et téléchargeables, exécutés sur ta propre machine grâce à
[Ollama](https://ollama.com). Aucune donnée ne quitte ton ordinateur ou ton serveur.

> 📐 L'architecture technique détaillée est décrite dans [tech.md](tech.md).

---

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Démarrage rapide (dev, sur Mac)](#démarrage-rapide-dev-sur-mac)
- [Utiliser Jarvis](#utiliser-jarvis)
- [Les modèles](#les-modèles)
- [Rôles et comptes](#rôles-et-comptes)
- [Déployer en production](#déployer-en-production)
- [Commandes utiles](#commandes-utiles)
- [Dépannage](#dépannage)
- [Feuille de route](#feuille-de-route)

---

## Fonctionnalités

| | Disponible |
|---|---|
| 💬 **Chat en streaming** : la réponse s'affiche mot par mot, avec rendu Markdown (code, tableaux…) | ✅ |
| 🧠 **Boutons Fort / Rapide** : le modèle le plus puissant ou le plus réactif, en un clic | ✅ |
| 🎛️ **Choix libre du modèle** pour chaque conversation | ✅ |
| 💡 **Raisonnement visible** des modèles « thinking » (bloc dépliable) | ✅ |
| 🗂️ **Historique des conversations** par utilisateur | ✅ |
| 🛠️ **Interface superAdmin** : ajouter, télécharger, régler et activer des modèles sans toucher au code | ✅ |
| 🖥️ **Plusieurs serveurs Ollama** (ex. : le Mac + un serveur GPU) | ✅ |
| 👥 **Comptes et rôles** (utilisateur, admin, superAdmin) | ✅ |
| 🌓 Thème clair / sombre, interface responsive (mobile) | ✅ |
| 📁 **Dossiers et fichiers de contexte** (RAG : Jarvis répond à partir de tes documents) | 🔜 Phase 2 |

---

## Démarrage rapide (dev, sur Mac)

En développement, **Ollama tourne directement sur le Mac** (pour profiter du GPU Apple), alors que
le **backend et la base de données tournent dans Docker**. Le frontend est lancé avec Vite.
Pourquoi ce découpage ? → voir [tech.md › Docker : dev vs prod](tech.md#8-docker--dev-vs-prod).

### 1. Prérequis

- [Docker Desktop](https://www.docker.com/products/docker-desktop/)
- [Node.js 24](https://nodejs.org/) (pour le frontend)
- **Ollama**, installé sur le Mac :
  ```bash
  brew install ollama        # ou télécharger l'application sur https://ollama.com/download
  ollama serve               # inutile si tu utilises l'application (elle le lance toute seule)
  ```

### 2. Télécharger les modèles par défaut (~11 Go)

```bash
ollama pull qwen3.5:9b            # « Fort »     — 6,6 Go
ollama pull qwen3.5:4b            # « Rapide »   — 3,3 Go
ollama pull qwen3-embedding:0.6b  # Embeddings   — 0,6 Go (servira au RAG)
```

> Tu peux aussi les télécharger plus tard depuis l'interface : **Administration › Modèles ›
> Télécharger**.

### 3. Configurer et lancer

```bash
cp .env.example .env                    # puis remplacer JWT_SECRET par : openssl rand -hex 32
make dev                                # backend + base de données (Docker)
cd frontend && npm install && cd ..     # première fois uniquement
make front                              # interface web (Vite)
```

Ouvre l'adresse affichée par Vite (par défaut **http://localhost:5173**) et connecte-toi avec le
superAdmin défini dans `.env` :

| Email | Mot de passe |
|---|---|
| `admin@jarvis.local` | `jarvis-admin` |

> ⚠️ Le superAdmin est créé **au premier démarrage uniquement**. Changer `SUPERADMIN_PASSWORD`
> ensuite n'a pas d'effet : change le mot de passe depuis l'interface.

Documentation interactive de l'API (dev uniquement) : **http://localhost:8000/api/docs**

---

## Utiliser Jarvis

1. **Nouvelle conversation** → écris ton message (Entrée pour envoyer, Maj + Entrée pour aller à
   la ligne).
2. En haut à droite, choisis **Fort** (meilleure qualité) ou **Rapide** (réponse immédiate), ou un
   modèle précis dans la liste. Le choix est mémorisé pour la conversation.
3. Le bouton **■** arrête une génération en cours ; la réponse partielle est conservée.
4. Pour les modèles qui raisonnent, le bloc **Raisonnement** montre leur réflexion.

> 💡 Le premier message après un changement de modèle prend quelques secondes : Ollama charge le
> modèle en mémoire. Il y reste ensuite le temps défini par « Garder en mémoire » (10 min par
> défaut).

---

## Les modèles

### Modèles par défaut

Choisis pour leur rapport qualité / mémoire (tags vérifiés sur
[ollama.com/library](https://ollama.com/library), novembre 2026) :

| Rôle | Dev (Mac M2 16 Go) | Prod (GPU NVIDIA 24 Go) |
|---|---|---|
| 🧠 Fort | `qwen3.5:9b` | `qwen3.8:27b` |
| ⚡ Rapide | `qwen3.5:4b` | `qwen3.5:9b` |
| 📚 Embeddings | `qwen3-embedding:0.6b` | `qwen3-embedding:4b` |
| Désactivés, prêts à l'emploi | `gemma4:12b` | `qwen3.6:35b`, `gpt-oss:20b` |

Ce catalogue initial se trouve dans [backend/app/catalog.yaml](backend/app/catalog.yaml). Il n'est
lu **qu'au premier démarrage** : ensuite, tout se gère depuis l'interface.

### Ajouter un modèle (superAdmin)

**Administration › Modèles › Ajouter un modèle** :

1. Saisis le **tag Ollama** (ex. : `mistral-small3.2`, `gemma4:12b`). Les modèles déjà présents
   sur le serveur sont proposés automatiquement.
2. Donne-lui un nom, une catégorie, et règle si besoin :
   - **Température** : 0 = précis et constant, 1 et plus = créatif ;
   - **Contexte** : nombre de tokens que le modèle peut « voir » (plus grand = plus de RAM) ;
   - **Garder en mémoire** : durée pendant laquelle le modèle reste chargé (`10m`, `1h`, `-1`) ;
   - **Raisonnement** : active ou coupe la réflexion des modèles « thinking ».
3. Coche **Télécharger maintenant** : la progression s'affiche en direct.
4. Dans le menu **⋮**, choisis **Utiliser comme « Fort »** ou **« Rapide »**.

Les **capacités** (vision, outils, raisonnement) et la **taille de contexte** sont détectées
automatiquement auprès d'Ollama.

### Combien de mémoire ?

Règle approximative pour un modèle quantifié en 4 bits : **≈ 0,6 Go par milliard de paramètres**,
plus la mémoire du contexte.

| Machine | Taille de modèle confortable |
|---|---|
| Mac 16 Go | 4 à 9 B (12 B en fermant les autres applis) |
| Mac 32 Go / GPU 24 Go | jusqu'à ~30 B |
| GPU 48 Go et plus | 35 à 70 B |

---

## Rôles et comptes

| Rôle | Peut… |
|---|---|
| **Utilisateur** | discuter avec les modèles activés, gérer ses conversations |
| **Admin** | + créer et désactiver des comptes utilisateurs |
| **SuperAdmin** | + gérer les modèles, les serveurs Ollama, les admins |

---

## Déployer en production

Cible : un **serveur Linux avec GPU NVIDIA**. Tout tourne dans Docker, Ollama compris.

```bash
# Sur le serveur (une seule fois)
#  1. Installer Docker + NVIDIA Container Toolkit :
#     https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html
#  2. Vérifier l'accès au GPU depuis Docker :
docker run --rm --gpus all nvidia/cuda:12.6.0-base-ubuntu24.04 nvidia-smi

# Puis
git clone <ce dépôt> jarvis && cd jarvis
cp .env.prod.example .env.prod   # remplacer TOUTES les valeurs CHANGE_ME
make prod
```

Au premier lancement, le service `ollama-init` télécharge les modèles listés dans
`OLLAMA_INIT_MODELS` (~25 Go pour le profil prod). Suivre la progression :
`docker compose -f docker-compose.prod.yml logs -f ollama-init`.

L'application est servie par nginx sur le port `HTTP_PORT` (80 par défaut). **Seul ce port est
exposé** : Ollama, l'API et la base de données restent sur le réseau Docker interne.

> 🔒 Pour un accès depuis Internet, place un reverse proxy HTTPS devant (Caddy, Traefik…) ou un
> tunnel (Tailscale, Cloudflare Tunnel). Ne publie jamais le port d'Ollama (11434).

---

## Commandes utiles

| Commande | Effet |
|---|---|
| `make dev` | Lance backend + BDD (Docker, rechargement automatique du code) |
| `make front` | Lance le frontend (Vite) |
| `make logs` | Logs du backend |
| `make down` | Arrête l'environnement de dev |
| `make test` | Tests du backend |
| `make migration m="..."` | Crée une migration de base de données après modification d'un modèle |
| `make shell-db` | Terminal SQL sur la base |
| `make prod` / `make prod-down` / `make prod-logs` | Production |
| `cd frontend && npm run build` | Vérifie les types et construit le frontend |

---

## Dépannage

| Symptôme | Solution |
|---|---|
| « Serveur Ollama injoignable » | Vérifie qu'Ollama tourne sur le Mac : `curl http://localhost:11434/api/version`. Lance l'appli Ollama ou `ollama serve`. |
| « Modèle introuvable sur le serveur Ollama » | Le modèle n'est pas téléchargé : bouton **Télécharger** dans Administration › Modèles, ou `ollama pull <tag>`. |
| Réponses très lentes, Mac qui rame | Modèle trop gros pour la RAM disponible. Utilise **Rapide**, ferme les applis lourdes, et limite la mémoire de Docker Desktop (Settings › Resources › Memory → **4 Go** suffisent pour Jarvis). |
| Le port 5173 est déjà pris | Vite choisit automatiquement le port libre suivant : utilise l'adresse affichée dans le terminal. |
| Port 5432 déjà utilisé (Postgres local) | Change `DB_PORT` dans `.env` (ex. : `5433`). |
| Repartir d'une base vide | `docker compose -f docker-compose.dev.yml down -v` puis `make dev` (⚠️ efface toutes les données de dev). |

---

## Feuille de route

- **Phase 1 — Socle** ✅ : chat streaming, Fort / Rapide, gestion des modèles et serveurs, comptes
  et rôles, Docker dev / prod.
- **Phase 2 — Contexte (RAG)** : dossiers et fichiers de contexte (PDF, Word, Markdown, code),
  indexation avec pgvector, réponses avec citation des sources, réindexation automatique d'un
  dossier surveillé.
- **Phase 3 — Confort** : renommer / rechercher des conversations, envoi d'images aux modèles
  vision, prompts système personnalisés, export des conversations.
- **Phase 4 — Agents** : outils (recherche web locale, exécution de code, calendrier…) via les
  modèles compatibles « tools ».
