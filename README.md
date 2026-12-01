# Jarvis

**Ton IA personnelle, 100 % locale.** Jarvis est une application web de chat qui s'appuie sur des
modèles de langage (LLM) gratuits et téléchargeables, exécutés sur ta propre machine grâce à
[Ollama](https://ollama.com). Aucune donnée ne quitte ton ordinateur ou ton serveur.

> 📐 L'architecture technique détaillée est décrite dans [tech.md](tech.md).

---

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Démarrage rapide](#démarrage-rapide) · [Mode GPU sur Mac](#sur-mac--le-mode-gpu-fortement-recommandé)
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
| 🔀 **Bascule de serveur en un clic** : Ollama dans Docker ou Ollama du Mac (GPU) | ✅ |
| 📈 **Monitoring** (superAdmin) : santé en temps réel, ressources de la machine avec seuils réglables, adéquation de chaque modèle, verdict « faut-il faire évoluer la machine ? », historique 90 jours | ✅ |
| ⬇️ **Téléchargement des modèles en arrière-plan**, qui continue même si la page est fermée | ✅ |
| 🖥️ **Plusieurs serveurs Ollama** (ex. : le Mac + un PC avec une bonne carte graphique) | ✅ |
| 👥 **Comptes et rôles** (utilisateur, admin, superAdmin) | ✅ |
| 🌓 Thème clair / sombre, interface responsive (mobile) | ✅ |
| 📁 **Dossiers et fichiers de contexte** (RAG : Jarvis répond à partir de tes documents) | 🔜 Phase 2 |

---

## Démarrage rapide

**Seul prérequis : [Docker Desktop](https://www.docker.com/products/docker-desktop/).**
Tout le reste (base de données, Ollama, backend, worker, frontend) est fourni par le projet.

```bash
git clone <ce dépôt> jarvis && cd jarvis
docker compose up -d          # ou : make dev
```

1. Ouvre **http://localhost:5173** et connecte-toi :

   | Email | Mot de passe |
   |---|---|
   | `admin@jarvis.local` | `jarvis-admin` |

2. Va dans **Administration › Serveurs** :
   - choisis le **serveur utilisé par Jarvis** (sur Mac, voir [le mode GPU](#sur-mac--le-mode-gpu-fortement-recommandé)) ;
   - clique sur **Les télécharger** pour récupérer les modèles par défaut (~11 Go la première
     fois). Le téléchargement se fait en arrière-plan : tu peux fermer la page.
3. Le chat est prêt dès que les modèles sont téléchargés.

Pour arrêter : `docker compose down` (ou `make down`). Les conversations et les modèles sont
conservés.

Aucun fichier de configuration n'est nécessaire. Pour changer un port ou un mot de passe :
`cp .env.example .env`, puis décommente les lignes voulues.

> ⚠️ Le superAdmin est créé **au premier démarrage uniquement**. Changer `SUPERADMIN_PASSWORD`
> ensuite n'a pas d'effet : change le mot de passe depuis l'interface.

Documentation interactive de l'API (dev uniquement) : **http://localhost:8000/api/docs**

### Sur Mac : le mode GPU (fortement recommandé)

Dans Docker, **Ollama n'a pas accès au GPU d'un Mac** : Docker y tourne dans une machine virtuelle
Linux qui ne voit pas la puce graphique d'Apple
([explication détaillée](tech.md#81-le-problème-du-gpu-sur-mac)). Les modèles tournent alors sur le
processeur, ce qui est **très lent**. Mesures sur un Mac M2 :

| | Ollama dans Docker (CPU) | Ollama installé sur le Mac (GPU) |
|---|---|---|
| Petit modèle 0,8 B | ~5 tokens/s (mesuré) | très rapide |
| « Rapide » 4 B | ~1 à 1,5 tokens/s (estimé) | ~25 tokens/s |
| « Fort » 9 B | < 1 token/s (estimé) : inutilisable | ~12 à 18 tokens/s |

Jarvis propose donc deux serveurs, et **le choix se fait dans l'interface**
(Administration › Serveurs) :

| Serveur | Où tourne Ollama | Sur Mac |
|---|---|---|
| **Ollama Docker** | dans un conteneur, fourni par le projet | marche tout de suite, mais lent |
| **Ollama Mac (GPU)** | l'application Ollama installée sur le Mac | rapide, à installer une fois |

Pour passer en mode GPU :

1. Installe [Ollama pour Mac](https://ollama.com/download) et ouvre-le (icône de lama dans la barre
   de menu). C'est la seule installation en plus de Docker Desktop.
2. Dans **Administration › Serveurs**, clique sur **Actualiser** : « Ollama Mac (GPU) » passe
   « En ligne ».
3. Clique dessus pour basculer, puis sur **Les télécharger**.

Tu peux revenir sur « Ollama Docker » à tout moment, de la même façon. Les modèles déjà téléchargés
sur un serveur y restent.

> 🐧 Sur un PC Linux avec GPU NVIDIA, et en production, Ollama dans Docker utilise bien le GPU :
> « Ollama Docker » est alors le bon choix.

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
| **SuperAdmin** | + gérer les modèles, les serveurs Ollama, les admins, consulter le monitoring |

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
| `make dev` (= `docker compose up -d --build`) | Lance tout : BDD, Ollama, backend, worker, frontend (rechargement automatique du code) |
| `make logs` | Logs du backend, du worker et du frontend |
| `make worker-logs` | Logs des téléchargements de modèles |
| `make down` | Arrête tout (données et modèles conservés) |
| `make test` | Tests du backend |
| `make migration m="..."` | Crée une migration de base de données après modification d'un modèle |
| `make shell-db` | Terminal SQL sur la base |
| `make prod` / `make prod-down` / `make prod-logs` | Production |
| `cd frontend && npm run build` | Vérifie les types et construit le frontend |

---

## Dépannage

| Symptôme | Solution |
|---|---|
| « Serveur Ollama injoignable » | « Ollama Docker » : `docker compose ps` doit montrer `ollama` en marche. « Ollama Mac (GPU) » : l'application Ollama doit être ouverte. Puis **Actualiser** dans Administration › Serveurs. |
| « … n'est pas encore téléchargé » dans le chat | Administration › Serveurs › **Les télécharger** (la progression s'affiche sur la même page). |
| « Ollama Mac (GPU) » reste « Hors ligne » | L'application Ollama n'est pas ouverte sur le Mac (icône de lama absente de la barre de menu). |
| Réponses extrêmement lentes sur Mac | C'est le processeur dans Docker : bascule sur « Ollama Mac (GPU) » ([mode GPU](#sur-mac--le-mode-gpu-fortement-recommandé)). |
| Un téléchargement semble bloqué | `make worker-logs` affiche sa progression. S'il a été interrompu, relance-le : il reprend là où il s'était arrêté. |
| Conteneur `ollama` qui redémarre ou s'arrête pendant une réponse | Mémoire insuffisante pour le modèle (mode Docker). Augmente la mémoire de Docker Desktop (Settings › Resources › Memory : 12 Go pour le modèle « Fort »), ou utilise le mode GPU. |
| Mac qui rame en mode GPU | Le modèle prend trop de RAM : utilise **Rapide**, ferme les applis lourdes, et baisse la mémoire de Docker Desktop à **4 Go** (les modèles tournent alors hors de Docker). |
| « port is already allocated » | Un port est déjà pris par une autre application : choisis-en un autre dans `.env` (`FRONTEND_PORT=5175`, `BACKEND_PORT`, `DB_PORT`). |
| Une modification du code n'apparaît pas dans le navigateur | Recharger la page. Dans Docker, Vite scrute les fichiers (`VITE_USE_POLLING`) car les volumes sur Mac ne signalent pas toujours les modifications. |
| Repartir de zéro | `docker compose down -v` puis `make dev`. ⚠️ Efface toutes les données de dev **et les modèles téléchargés** dans Docker. |

---

## Monitoring

**Administration › Monitoring** (superAdmin uniquement) répond à trois questions : *tout va-t-il
bien ?*, *la machine suffit-elle ?*, *chaque modèle est-il adapté à la machine ?*

| Bloc | Contenu |
|---|---|
| **Santé** | bandeau « Tout fonctionne normalement / Attention / Problème », nombre de mesures au vert, disponibilité, incidents, temps de réponse depuis ton appareil |
| **Faut-il faire évoluer la machine ?** | verdict et recommandations (mémoire saturée, swap, processeur, disque, GPU, modèles trop lourds…) |
| **Machine** | processeur, mémoire, swap, disque, réseau, et en production GPU NVIDIA (utilisation, mémoire, température) |
| **Modèles** | pour chaque modèle : mémoire occupée, **part sur le GPU** (le reste déborde sur le processeur), vitesse, délai avant le 1er mot, verdict *Adapté / Limite / Trop lourd / Trop lent* |
| **IA** | délai avant le 1er mot, vitesse de génération, taux d'erreur, requêtes, base de données |
| **Serveurs Ollama** | temps de réponse, disponibilité, modèles en mémoire |
| **Journal** (onglet) | événements (seuils franchis, serveur injoignable puis revenu, démarrages, téléchargements) et dernières requêtes |

Chaque carte affiche la valeur actuelle, la moyenne et le maximum, une courbe avec les **points de
surveillance** (seuils *Attention* et *Critique* en pointillés), et la part du temps passé dans les
seuils. **Détails** ouvre la grande courbe, sa vue en tableau, et permet de **régler les seuils**.

- Périodes : **Temps réel** (15 min, rafraîchi toutes les 10 s), 24 h, 7 jours, 30 jours, 90 jours.
- Un relevé toutes les **10 s**, conservé **90 jours**. Journal et requêtes : 180 jours. Réglages :
  `MONITORING_INTERVAL_SECONDS` et `MONITORING_RETENTION_DAYS`.
- Une alerte n'est levée qu'après **30 s de dépassement continu** : un pic isolé ne déclenche rien.

> Sur Mac, les chiffres « Machine » sont ceux de la machine virtuelle de Docker, pas du Mac entier
> (choix « 100 % Docker »). Les verdicts par modèle restent fiables : ils s'appuient sur ce
> qu'Ollama rapporte (mémoire, part sur le GPU, vitesse). En production sur Linux, tous les chiffres
> sont ceux du serveur.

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
