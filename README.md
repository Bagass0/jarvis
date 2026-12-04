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
- [Base de connaissances et pièces jointes](#base-de-connaissances-et-pièces-jointes)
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
| 🌐 **Recherche sur Internet** (bouton « Internet » du chat) : pages lues et citées, via un moteur auto-hébergé (SearXNG), sans compte ni clé | ✅ |
| 📤 **Export d'une réponse en PDF ou Word**, aux couleurs de l'agence (nom, couleur) | ✅ |
| 🗂️ **Historique des conversations** par utilisateur | ✅ |
| 🛠️ **Interface superAdmin** : ajouter, télécharger, régler et activer des modèles sans toucher au code | ✅ |
| 🔀 **Bascule de serveur en un clic** : Ollama dans Docker ou Ollama du Mac (GPU) | ✅ |
| 📈 **Monitoring** (superAdmin) : processeur, mémoire, GPU et réseau **en direct** (toutes les 2 s), santé, ressources de la machine avec seuils fixes (pression mémoire sur Mac, écriture du swap), adéquation de chaque modèle, verdict « faut-il faire évoluer la machine ? », historique 90 jours | ✅ |
| ⬇️ **Téléchargement des modèles en arrière-plan**, qui continue même si la page est fermée | ✅ |
| 🖥️ **Plusieurs serveurs Ollama** (ex. : le Mac + un PC avec une bonne carte graphique) | ✅ |
| 👥 **Comptes et rôles** (utilisateur, admin, superAdmin) | ✅ |
| 🌓 Thème clair / sombre, interface responsive (mobile) | ✅ |
| 📚 **Base de connaissances** (RAG) : glisse tes fichiers et dossiers, Jarvis s'en sert pour répondre et cite ses sources | ✅ |
| 📎 **Pièces jointes dans le chat** : PDF, Word, PowerPoint, Excel, CSV | ✅ |
| 🔄 **Synchronisation d'un NAS** (partage réseau SMB) : nouveaux fichiers et modifications indexés automatiquement, en lecture seule | ✅ |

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

Pour arrêter : `docker compose down` (ou `make down`). Les conversations, les documents et les
modèles sont conservés.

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

> 🐧 Sur un PC Linux avec GPU NVIDIA, Ollama dans Docker utilise bien le GPU : « Ollama Docker »
> est alors le bon choix. En production, `make prod` fait ce choix tout seul selon la machine
> ([Déployer en production](#déployer-en-production)).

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

## Base de connaissances et pièces jointes

Jarvis peut répondre **à partir de vos documents** : devis, listes de fournisseurs, hôtels, bilans
d'événements, propositions… Exemple : *« On cherche un traiteur à Lyon pour 200 personnes, on a
déjà travaillé avec qui ? »* → Jarvis retrouve les traiteurs dans vos fichiers, donne les prix et
**cite ses sources** ([1], [2]…), cliquables pour ouvrir le document.

### Alimenter la base (page « Base de connaissances »)

1. **Glisse des dossiers entiers** (ou des fichiers) sur la page **Base de connaissances**, ou utilise « Ajouter
   un dossier ». Pour un NAS, préfère la [synchronisation](#synchroniser-un-nas) : elle suit les
   nouveaux fichiers toute seule.
2. L'**arborescence est conservée** et sert à la recherche : un fichier rangé dans
   `2025 / Salon X / Devis / traiteur.pdf` est associé à l'année, à l'événement et à la catégorie.
3. L'**indexation se fait en arrière-plan** : la progression s'affiche, tu peux fermer la page.
4. **Teste la qualité** avec « Tester une recherche » : pose une vraie question et vois les passages
   que Jarvis retrouverait.

- Formats lus : **PDF, Word (.docx), PowerPoint (.pptx), Excel (.xlsx), CSV, texte**. Dans un
  tableur, chaque ligne est lue avec ses en-têtes (« Fournisseur : X · Ville : Lyon · Prix : 48 »).
- Non lus : anciens formats (.doc, .xls, .ppt → à réenregistrer), **documents scannés** (pas encore
  d'OCR : ils apparaissent dans « À vérifier »), images.
- Les **doublons** (même contenu) sont ignorés automatiquement. Taille maximale : 100 Mo par fichier.
- Tous les utilisateurs voient la même base. Chacun peut ajouter des documents ; un document se
  supprime par la personne qui l'a ajouté ou par un admin. **Supprimer dans Jarvis ne touche jamais
  les fichiers d'origine** (NAS, Mac).

### Synchroniser un NAS

Sur la page **Base de connaissances**, bloc **Sources synchronisées** › **Ajouter un NAS** (admin) :

1. **Nom dans la base** (ex. : « NAS Agence ») : le dossier sous lequel ses fichiers apparaîtront.
2. **Connexion** : **adresse IP** du NAS (ex. `192.168.1.20`, plutôt que `nas.local` que Docker ne
   résout pas), **nom du partage** (le dossier partagé visible dans le Finder via `smb://adresse`),
   identifiant et mot de passe. **Tester la connexion** vérifie tout et ouvre l'arborescence.
3. **Que synchroniser** : coche les dossiers utiles (recommandé) ou tout le partage.
4. **Fréquence** : de 15 minutes à une fois par jour. La première synchronisation part tout de suite.

Ensuite, à chaque passage : les **nouveaux fichiers** sont ajoutés, les **fichiers modifiés** sont
réindexés, les **fichiers supprimés du NAS** sont retirés de la base. Seuls les fichiers nouveaux ou
modifiés sont lus : un passage sans changement prend quelques secondes.

- **Lecture seule** : Jarvis ne modifie ni ne supprime jamais rien sur le NAS. Crée-lui de préférence
  un **compte dédié en lecture seule** sur le NAS (toutes les marques parlent SMB : Synology, QNAP,
  Asustor, Windows…).
- La machine de Jarvis doit être **sur le même réseau** que le NAS (ou sur le VPN de l'agence).
- Le mot de passe est **chiffré** en base (clé dérivée de `JWT_SECRET` : si tu changes ce secret,
  ressaisis le mot de passe du NAS).
- Les documents synchronisés portent l'icône 🔄 et ne se suppriment pas à la main : retire leur
  dossier de la synchronisation (ou supprime le fichier sur le NAS). Retirer la source retire tous
  ses documents de la base.
- Prudence : si le NAS est momentanément injoignable ou un dossier illisible, **rien n'est retiré**
  de la base ; l'erreur s'affiche sur la source et dans le journal du monitoring.

**Conseils** : commence par un petit lot (une année, un type d'événement) pour vérifier les réponses ;
évite les anciennes versions de devis (« V1 », « V2 ») qui pourraient faire citer un ancien prix ;
n'importe pas les documents sensibles (RH, salaires) puisque toute l'agence y a accès.

### Dans le chat

- **Base de connaissances** : Jarvis la consulte **à chaque question**, sans bouton. Il ne se sert
  des passages trouvés que s'ils sont assez proches de la question ; sinon il répond sans (pas de
  sources affichées).
- **📎 Pièces jointes** (bouton ou glisser-déposer sur la conversation) : un document court est lu
  **en entier** ; un document long est interrogé par passages, comme la base. Les pièces jointes ne
  sont visibles que dans leur conversation.
- **🌐 « Internet »** (Auto par défaut ; « Désactivé » pour les modèles qui ne savent pas décider), trois positions :
  - **Auto** : le modèle décide lui-même de chercher, seulement quand la question le demande
    (actualité, prix, horaires…), deux recherches au plus. Aucun délai quand il ne cherche pas.
    Réservé aux modèles d'au moins 7 milliards de paramètres qui savent utiliser des outils
    (ex. : Qwen 3.5 9B, Gemma 4 12B) ;
  - **Toujours** : recherche avant chaque réponse (quelques secondes de plus à chaque fois) ;
  - **Désactivé**.

  Jarvis lit les 3 ou 4 meilleures pages et cite celles qu'il utilise (cliquables).
- Sous chaque réponse : les **sources citées** (documents 📄 ou pages web 🌐), et les autres passages
  consultés (repliés).
- **📤 Exporter** (sous chaque réponse) : télécharge la réponse en **PDF** (prêt à envoyer) ou en
  **Word** (modifiable). Titre de la conversation, tableaux, listes et sources gardés ; en-tête avec
  le nom de l'agence et la date, numéros de page. Nom et couleur : `EXPORT_BRAND` et `EXPORT_COLOR`
  dans `.env` / `.env.prod`. Tout est fabriqué sur la machine.

> 🔒 Avec « Internet », **seule la recherche sort de la machine** (les mots-clés de la question,
> envoyés aux moteurs de recherche par SearXNG, depuis la connexion du bureau). Tes documents et tes
> conversations restent sur la machine. Pour couper la fonction pour tout le monde : `SEARXNG_URL=`
> (vide) dans `.env` ou `.env.prod`. Wikipédia n'est interrogé que si `SEARXNG_CONTACT_URL` est
> renseigné (adresse de contact exigée par Wikimedia).

> Comment ça marche : chaque document est découpé en passages, transformés en vecteurs par le
> modèle d'**embeddings** (`qwen3-embedding`). À chaque question, Jarvis combine une recherche
> **par le sens** et une recherche **par mots-clés** (noms, villes, prix, accents ignorés), puis
> donne les meilleurs passages au modèle de chat. Détails : [tech.md](tech.md#12-base-de-connaissances-rag).

---

## Les modèles

### Modèles par défaut

Choisis pour leur rapport qualité / mémoire (tags vérifiés sur
[ollama.com/library](https://ollama.com/library), novembre 2026) :

| Rôle | `standard` : 16 à 32 Go (Mac, mini PC) | `large` : GPU NVIDIA 24 Go, Mac 48 Go et plus |
|---|---|---|
| 🧠 Fort | `qwen3.5:9b` | `qwen3.8:27b` |
| ⚡ Rapide | `qwen3.5:4b` | `qwen3.5:9b` |
| 📚 Embeddings | `qwen3-embedding:0.6b` | `qwen3-embedding:4b` |
| Désactivés, prêts à l'emploi | `gemma4:12b` | `qwen3.6:35b`, `gpt-oss:20b` |

Ce catalogue initial se trouve dans [backend/app/catalog.yaml](backend/app/catalog.yaml) ; le
profil se choisit avec `CATALOG_PROFILE` (`standard` en dev et en prod sur Mac, `large` en prod sur
Linux). Il n'est lu **qu'au premier démarrage** : ensuite, tout se gère depuis l'interface.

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

### Où sont stockés les modèles ?

**Chaque serveur a ses propres modèles** : rien n'est partagé entre « Ollama Docker » et
« Ollama Mac (GPU) ». Administration › Serveurs affiche, pour chacun, les modèles téléchargés, la
place qu'ils prennent et l'endroit où ils sont rangés.

| Serveur | Emplacement des modèles | Effacés par |
|---|---|---|
| Ollama Docker | volume Docker `ollama_models` du projet | `docker compose down -v` |
| Ollama Mac (GPU) | dossier `~/.ollama/models` du Mac | suppression de ce dossier (pas par Jarvis ni Docker) |

- **Basculer ne copie pas les modèles** : ceux qui manquent sur le nouveau serveur sont à télécharger
  (« Les télécharger »).
- Les modèles ne sont **ni dans le dépôt Git, ni dans la base de données**. Sur un autre Mac, ils
  repartent de zéro : retélécharge-les, ou copie le dossier `~/.ollama/models` (Ollama fermé) puis
  « Actualiser ». Jarvis, lui, garde dans sa base la liste des modèles, leurs réglages et les choix
  Fort / Rapide.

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

**Une seule commande, sur Mac mini comme sur serveur Linux** : `make prod` détecte la machine et
choisit la bonne configuration.

| Machine | Où tournent les modèles | Prérequis |
|---|---|---|
| **Mac** (ex. Mac mini, puce Apple) | application Ollama du Mac (GPU) | Docker Desktop + [Ollama pour Mac](https://ollama.com/download) |
| **Linux + GPU NVIDIA** (ex. Ubuntu) | Ollama dans Docker, avec le GPU | Docker + pilote NVIDIA + [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) |
| **Linux sans GPU** | Ollama dans Docker, processeur (lent) | Docker |

```bash
git clone <ce dépôt> jarvis && cd jarvis
cp .env.prod.example .env.prod   # remplacer TOUTES les valeurs CHANGE_ME (make prod refuse sinon)
make prod
```

- `make prod` affiche la machine détectée (`→ Machine : …`). Pour forcer :
  `make prod PLATFORM=mac|nvidia|cpu`.
- **Les modèles se téléchargent tout seuls au premier lancement** (suivi : Administration ›
  Serveurs). Le catalogue dépend de `CATALOG_PROFILE` dans `.env.prod` : `standard` (16 à 32 Go,
  défaut sur Mac) ou `large` (GPU de 24 Go, Mac de 48 Go et plus ; défaut sur Linux).
- Jarvis est servi par nginx sur `HTTP_PORT` (80 par défaut) : `http://<adresse de la machine>`.
  **Seul ce port est exposé** : l'API, la base et Ollama restent sur le réseau Docker interne.
- Tout redémarre automatiquement après un redémarrage de la machine (`restart: unless-stopped`).
- La production a ses propres données (projet `jarvis-prod`), séparées de celles du dev.

**Mac mini qui sert toute l'agence** (réglages macOS, une fois) :

1. Docker Desktop › Settings › General : **Start Docker Desktop when you sign in**. Resources ›
   Memory : 4 Go suffisent (les modèles tournent hors de Docker).
2. L'application Ollama s'ouvre à la connexion (réglage par défaut) : vérifier l'icône de lama.
3. Réglages Système › Utilisateurs et groupes : **ouverture de session automatique** (Docker
   Desktop et Ollama tournent dans la session de l'utilisateur).
4. Réglages Système › Énergie : **empêcher la suspension automatique** et **démarrer
   automatiquement après une coupure de courant**.
5. Sur la box ou le routeur : réserver une **adresse IP fixe** au Mac mini.

**Serveur Ubuntu avec GPU** : vérifier l'accès au GPU depuis Docker avant `make prod` :
`docker run --rm --gpus all ubuntu nvidia-smi`. Installer `make` et `git` si besoin :
`sudo apt install make git`.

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
| `make prod` / `make prod-down` / `make prod-logs` / `make prod-ps` | Production (Mac, Linux + GPU NVIDIA ou Linux sans GPU : détecté) |
| `make host-agent` / `make host-agent-remove` | Mac : installe ou retire l'agent de mesure du Mac (GPU, mémoire) pour le monitoring |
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
| Un document est « À vérifier » dans la base de connaissances | « Sans texte » : document scanné (pas encore d'OCR). « Erreur » : fichier corrompu ou protégé ; le survol affiche la raison. |
| Source NAS « NAS injoignable » | Vérifier l'adresse **IP** (pas `.local`), que le NAS est allumé et que la machine de Jarvis est sur son réseau (ou le VPN). Le message exact s'affiche sur la source ; **Tester la connexion** dans « Modifier » aide à trouver le réglage fautif. |
| Source NAS « Identifiant ou mot de passe refusé » / « Partage introuvable » | Ressaisir le mot de passe dans « Modifier » ; le nom du partage est celui visible dans le Finder (`smb://adresse`), sans chemin. |
| Jarvis ne trouve pas une info pourtant présente | « Tester une recherche » sur la page Base de connaissances pour voir les passages trouvés ; reformuler avec les mots du document (nom, ville). |
| Repartir de zéro | `docker compose down -v` puis `make dev`. ⚠️ Efface toutes les données de dev **et les modèles téléchargés** dans Docker. |

---

## Monitoring

L’onglet **Monitoring** (en haut, superAdmin uniquement) a trois vues, chacune répond à une
seule question :

| Vue | Question | Contenu |
|---|---|---|
| **Résumé** | Tout va-t-il bien ? Faut-il faire évoluer la machine ? | bandeau de santé (disponibilité, incidents, temps de réponse), verdict et recommandations, **adéquation de chaque modèle** (part sur le GPU, vitesse, *Adapté / Limite / Trop lourd / Trop lent*) |
| **Mesures** | Que se passe-t-il ? | toutes les mesures au même format. **En direct** (toutes les 2 s) : processeur, mémoire, écriture du swap, disque, réseau, **utilisation du GPU et RAM qu'il occupe**, modèles chargés. **Sur 24 h** : IA (délai avant le 1er mot, vitesse, erreurs, requêtes) et serveurs. Un clic sur une mesure ouvre son **historique**, de 15 min à 90 jours |
| **Journal** | Que s'est-il passé ? | événements (seuils franchis, serveur injoignable puis revenu, démarrages, téléchargements) et dernières requêtes |

Chaque tuile affiche la valeur, son état (couleur de l'icône) et une petite courbe. Un clic ouvre
le détail : période au choix, grande courbe avec les **points de surveillance** (seuils *Attention*
et *Critique* en pointillés) ou vue en tableau, moyenne, maximum et part du temps dans les seuils. Les seuils sont **fixes** (choisis
pour cette machine, voir `tech.md` §14.2) : sur Mac, c'est la **pression mémoire** et l'**écriture du
swap** qui comptent, pas le pourcentage de mémoire utilisée.

- **En direct** : une mesure toutes les **2 s**, poussée à la page (pas de rafraîchissement).
- **Historique** : 15 min, 24 h, 7 jours, 30 jours, 90 jours. Un relevé toutes les **10 s** (moyenne
  des mesures en direct), conservé **90 jours**. Journal et requêtes : 180 jours. Réglages :
  `MONITORING_LIVE_SECONDS`, `MONITORING_INTERVAL_SECONDS` et `MONITORING_RETENTION_DAYS`.
- Une alerte n'est levée qu'après **30 s de dépassement continu** : un pic isolé ne déclenche rien.
  Le GPU, lui, est à ~100 % pendant chaque réponse, ce qui est normal : il est jugé sur **5 minutes**.

### Mesurer le Mac lui-même (agent de mesure)

Sur Mac, Docker tourne dans une machine virtuelle : depuis Docker, on ne voit **ni le GPU du Mac,
ni sa vraie mémoire**. Un petit **agent de mesure** ([scripts/host_agent.py](scripts/host_agent.py),
Python fourni avec macOS, aucune installation) tourne donc sur le Mac et donne au monitoring :
processeur, mémoire, swap, disque et réseau du Mac, **utilisation et mémoire du GPU** (puce Apple).

- Installé et relancé automatiquement par `make dev` et `make prod` sur Mac ; à la main :
  `make host-agent`. Il démarre ensuite avec la session du Mac (LaunchAgent
  `~/Library/LaunchAgents/local.jarvis.host-agent.plist`).
- Lecture seule, sans droits administrateur, n'écoute qu'en local (`127.0.0.1:9101`).
- Pour le retirer : `make host-agent-remove`.
- Sans l'agent, Jarvis affiche les chiffres de la machine virtuelle de Docker, le signale, et le GPU
  n'est suivi que via Ollama (mémoire des modèles, activité estimée).
- Non mesurable sans droits administrateur : la température du GPU d'un Mac.

En production sur Linux, tous les chiffres sont ceux du serveur (GPU NVIDIA via NVML) : pas d'agent.

---

## Feuille de route

- **Phase 1 — Socle** ✅ : chat streaming, Fort / Rapide, gestion des modèles et serveurs, comptes
  et rôles, Docker dev / prod.
- **Phase 2 — Contexte (RAG)** ✅ : base de connaissances (envoi de fichiers et de dossiers),
  pièces jointes, recherche hybride, sources citées, monitoring et téléchargements en arrière-plan.
- **Phase 2 bis** : synchronisation d'un NAS ✅ ; à venir : lecture des documents scannés (OCR),
  dossiers réservés aux admins.
- **Phase 3 — Confort** : renommer / rechercher des conversations, envoi d'images aux modèles
  vision, prompts système personnalisés, génération de diapositives (modèle PowerPoint de l'agence).
- **Phase 4 — Agents** : recherche sur Internet ✅ (bouton « Internet », mode Auto où le modèle
  décide lui-même) ; à venir : d'autres outils (exécution de code, calendrier…) via les
  modèles compatibles « tools ».
