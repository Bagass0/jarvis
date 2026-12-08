# Jarvis

**Ton IA personnelle, 100 % locale.** Jarvis est une application web de chat qui s'appuie sur des
modèles de langage (LLM) ouverts, exécutés sur ta propre machine par [vLLM](https://docs.vllm.ai)
(vllm-metal sur Mac, vLLM avec GPU NVIDIA sur Linux). Aucune donnée ne quitte ton ordinateur ou ton
serveur.

> 📐 L'architecture technique détaillée est décrite dans [tech.md](tech.md).

---

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Démarrage rapide](#démarrage-rapide) · [Les modèles sur le Mac de développement](#les-modèles-sur-le-mac-de-développement)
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
| 🧠 **Rapide par défaut, Fort dans la liste** : un modèle réactif pour tout, le plus puissant au choix ; bouton **Réflexion** pour faire raisonner le modèle avant de répondre | ✅ |
| 🎛️ **Choix libre du modèle** pour chaque conversation | ✅ |
| 💡 **Raisonnement visible** des modèles « thinking » (bloc dépliable) | ✅ |
| 🌐 **Recherche sur Internet** (bouton « Internet » du chat) : pages lues et citées, via un moteur auto-hébergé (SearXNG), sans compte ni clé | ✅ |
| ✏️ **Actions sur les messages** (comme dans Claude) : copier, modifier une question, relancer une réponse, nouvelle conversation à partir d'un message | ✅ |
| 📎 **Fichiers fabriqués à la demande** (« fais-moi un Excel du budget, en-tête vert ») : Word, PDF, Excel, PowerPoint, avec les caractéristiques demandées (police, couleurs, paysage, page de garde, pied de page…), présentés sous la réponse comme dans Claude (une carte par fichier, « Tout télécharger ») | ✅ |
| 🗂️ **Historique des conversations** par utilisateur | ✅ |
| 🛠️ **Interface superAdmin** : déclarer, régler et activer des modèles sans toucher au code | ✅ |
| 📈 **Monitoring** (superAdmin) : processeur, mémoire, GPU et réseau **en direct** (toutes les 2 s), santé, ressources de la machine avec seuils fixes (pression mémoire sur Mac, écriture du swap), adéquation de chaque modèle, verdict « faut-il faire évoluer la machine ? », historique 90 jours | ✅ |
| ⚡ **Moteur vLLM** : plusieurs utilisateurs servis en parallèle, sur le GPU (Mac ou NVIDIA) | ✅ |
| 🖥️ **Plusieurs serveurs de modèles** (ex. : le Mac + un serveur GPU), bascule en un clic | ✅ |
| 👥 **Comptes et rôles** (utilisateur, admin, superAdmin) | ✅ |
| 🌓 Thème clair / sombre, interface responsive (mobile) | ✅ |
| 📚 **Base de connaissances** (RAG) : glisse tes fichiers et dossiers, Jarvis s'en sert pour répondre et cite ses sources | ✅ |
| 📎 **Pièces jointes dans le chat** : PDF, Word, PowerPoint, Excel, CSV | ✅ |
| 🔄 **Synchronisation d'un NAS** (partage réseau SMB) : nouveaux fichiers et modifications indexés automatiquement, en lecture seule | ✅ |

---

## Démarrage rapide

**Prérequis : [Docker Desktop](https://www.docker.com/products/docker-desktop/)**, et pour les
modèles un Mac à puce Apple (vllm-metal) ou une machine avec GPU NVIDIA (vLLM).
La base de données, le backend, le worker et le frontend sont fournis par le projet, dans Docker.

```bash
git clone <ce dépôt> jarvis && cd jarvis
make dev                      # ou : docker compose up -d
make vllm                     # Mac : lance les modèles (instances vllm-metal, vllm/mac-16go.conf)
```

1. Ouvre **http://localhost:5173** et connecte-toi :

   | Email | Mot de passe |
   |---|---|
   | `admin@jarvis.local` | `jarvis-admin` |

2. **Administration › Serveurs** montre le serveur « vLLM » et les modèles qu'il sert. Les modèles du
   catalogue apparaissent tout seuls dans **Administration › Modèles** dès que leur instance tourne.
3. Le chat est prêt dès que les instances vLLM répondent (premier lancement : les poids se
   téléchargent depuis Hugging Face, quelques minutes).

Pour arrêter : `docker compose down` (ou `make down`). Les conversations et les documents sont
conservés.

Aucun fichier de configuration n'est nécessaire. Pour changer un port ou un mot de passe :
`cp .env.example .env`, puis décommente les lignes voulues.

> ⚠️ Le superAdmin est créé **au premier démarrage uniquement**. Changer `SUPERADMIN_PASSWORD`
> ensuite n'a pas d'effet : change le mot de passe depuis l'interface.

Documentation interactive de l'API (dev uniquement) : **http://localhost:8000/api/docs**

### Les modèles sur le Mac de développement

Dans Docker, un Mac **n'a pas accès à son GPU** : Docker y tourne dans une machine virtuelle Linux
qui ne voit pas la puce graphique d'Apple ([explication détaillée](tech.md#81-le-problème-du-gpu-sur-mac)).
Les modèles tournent donc **hors de Docker**, dans vllm-metal (vLLM pour Mac, GPU Metal), lancé
par `make vllm` :

- une instance par modèle, décrite dans un fichier de `vllm/` : `vllm/mac-16go.conf` pour le Mac de
  développement (Qwen 3.5 9B + vectorisation), `vllm/mac-96go.conf` pour le Mac Studio de
  production ;
- les instances démarrent avec la session du Mac (LaunchAgent) ; journaux : `make vllm-logs` ;
  arrêt : `make vllm-remove` ;
- Jarvis les joint par `VLLM_URLS` (par défaut `http://host.docker.internal:8101,…:8102`) ;
- **changer de modèle de chat sans toucher aux fichiers** : Administration › Modèles, menu **⋮** d'un
  modèle grisé › **Lancer sur cette machine**. Il remplace le modèle de chat en cours (arrêté, pas
  supprimé : on peut le relancer de la même façon) ; ses fichiers se téléchargent au premier
  lancement ; un bandeau suit l'avancement. Si la machine manque de mémoire, Jarvis prévient mais
  laisse lancer quand même. Même chose sur un serveur NVIDIA.

> Le Mac de développement (16 Go) ne fait tourner que de petits modèles. La configuration cible est
> une grande machine ([Déployer en production](#déployer-en-production)) : Mac Studio 96 Go ou GPU
> NVIDIA 48 Go, avec **Gemma 4 31B** comme modèle « Fort ».

---

## Utiliser Jarvis

1. **Nouvelle conversation** → écris ton message (Entrée pour envoyer, Maj + Entrée pour aller à
   la ligne).
2. Par défaut, Jarvis répond avec le modèle **Rapide** (Qwen 3.5 9B). Pour une question difficile,
   choisis le modèle **Fort** (Gemma 4 31B) dans la liste en haut à droite : le choix est mémorisé
   pour la conversation. Sous la zone de saisie, le bouton **Réflexion** fait raisonner le modèle
   avant de répondre (plus lent, plus juste pour les calculs, comparaisons et plans).
3. Le bouton **■** arrête une génération en cours ; la réponse partielle est conservée.
   Tu peux **quitter la page** ou changer de conversation pendant que Jarvis écrit : la réponse
   continue sur le serveur, et tu la retrouves (en cours ou terminée) en revenant.
4. Pour les modèles qui raisonnent, le bloc **Raisonnement** montre leur réflexion.
5. Dans la liste de gauche, le menu **⋯** d'une conversation permet de l'**épingler** (section
   « Épinglés », en haut), de la **renommer** ou de la supprimer. Les autres sont dans « Récents »,
   la plus récente en haut. La barre **Rechercher** trouve une conversation par son titre ou par
   un mot de ses messages.

> 💡 Avec vLLM, chaque modèle reste chargé en permanence dans son instance : pas d'attente au
> changement de modèle, et plusieurs personnes sont servies en même temps.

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
- **Au survol d'un message** (comme dans Claude) : sous ta question, l'heure, **↳ nouvelle
  conversation à partir d'ici**, **↻ relancer**, **✏️ modifier** (la suite de la conversation est
  remplacée par la nouvelle réponse) et **copier** ; sous une réponse, **copier** et **relancer**.
- **📎 Demander un fichier** : « fais-moi un Word… », « un Excel du budget… », « une présentation de
  5 diapositives… », « un PDF avec un schéma qui explique… », en précisant si besoin police, couleurs, format paysage, page de garde, pied
  de page, fond sombre… Jarvis rédige le contenu, le fichier apparaît sous la réponse (bouton à
  cliquer pour le télécharger) : **Word** modifiable, **PDF** prêt à envoyer, **Excel** (chaque
  tableau devient une feuille, avec de vrais nombres et des totaux calculés), **PowerPoint** (une
  diapositive par partie). Ce qui n'est pas précisé suit le style maison : nom et couleur de
  l'agence (`EXPORT_BRAND`, `EXPORT_COLOR` dans `.env` / `.env.prod`), date, numéros de page. Jarvis ne fabrique
  un fichier **que si on le lui demande** : sinon il répond dans le chat, tableaux compris. Réservé aux modèles
  qui savent utiliser des outils (au moins 7 milliards de paramètres : Qwen 3.5 9B, 27B…).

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

Le catalogue ([backend/app/catalog.yaml](backend/app/catalog.yaml)) donne à chaque modèle servi
par vLLM son nom, ses capacités et ses réglages. Les rôles par défaut vont au premier modèle servi
de chaque type, dans l'ordre du catalogue :

| Rôle | Machine cible (Mac Studio 96 Go / GPU NVIDIA 48 Go) | Mac de développement 16 Go |
|---|---|---|
| ⚡ Rapide (modèle par défaut du chat) | Qwen 3.5 9B (`qwen3.5-9b`) | Qwen 3.5 9B |
| 🧠 Fort (à choisir dans la liste) | **Gemma 4 31B** (`gemma-4-31b`) | Gemma 4 31B, grisé (ne tient pas en 16 Go) |
| 📚 Embeddings | `qwen3-embedding-0.6b` | `qwen3-embedding-0.6b` |
| Autres choix au catalogue | Qwen 3.8 27B, Mistral Small 3.2 24B | — |

Les modèles du catalogue que la machine ne sert pas apparaissent quand même dans
Administration › Modèles, marqués « Pas servi ici », et grisés dans la liste du chat ; le
superAdmin peut les lancer (menu ⋮ › « Lancer sur cette machine »). Le bouton **Réflexion** marche
avec les deux.

### Ajouter un modèle (superAdmin)

1. Lance une instance vLLM pour ce modèle : une ligne de plus dans le fichier `vllm/*.conf` (Mac)
   ou un service de plus dans `docker-compose.prod-nvidia.yml` (NVIDIA), puis ajoute son adresse à
   `VLLM_URLS`.
2. Il apparaît dans **Administration › Modèles** (ou **Ajouter un modèle** : les noms servis sont
   proposés). Pour un nom, des capacités et des réglages par défaut, ajoute-le au catalogue.
3. Règle si besoin :
   - **Température** : 0 = précis et constant, 1 et plus = créatif ;
   - **Contexte** : nombre de tokens que le modèle peut « voir » (plafonné par `--max-model-len`) ;
   - **Raisonnement** : active ou coupe la réflexion des modèles « thinking ».
4. Dans le menu **⋮**, choisis **Utiliser comme « Fort »** ou **« Rapide » (par défaut)**.

### Où sont stockés les modèles ?

Les poids sont téléchargés par vLLM depuis Hugging Face, au premier lancement d'une instance :

| Machine | Emplacement des poids |
|---|---|
| Mac (vllm-metal) | cache Hugging Face du Mac (`~/.cache/huggingface`) |
| Linux + GPU NVIDIA | volume Docker `hf_cache` du projet |

Les modèles ne sont **ni dans le dépôt Git, ni dans la base de données**. Jarvis garde dans sa base
la liste des modèles, leurs réglages et les choix Fort / Rapide.

### Combien de mémoire ?

Règle approximative pour un modèle quantifié en 4 bits : **≈ 0,6 Go par milliard de paramètres**,
plus la mémoire du contexte.

| Machine | Taille de modèle confortable |
|---|---|
| Mac 16 Go (développement) | 4 à 9 B |
| GPU NVIDIA 48 Go | ~30 B (Gemma 4 31B) avec de la place pour les conversations en parallèle |
| Mac Studio 96 Go | ~30 B (« Fort ») + un modèle « Rapide » de 9 B, ou jusqu'à 70 B |

---

## Rôles et comptes

| Rôle | Peut… |
|---|---|
| **Utilisateur** | discuter avec les modèles activés, gérer ses conversations |
| **Admin** | + créer et désactiver des comptes utilisateurs |
| **SuperAdmin** | + gérer les modèles, les serveurs de modèles, les admins, consulter le monitoring |

---

## Déployer en production

**Une seule commande, sur Mac Studio comme sur serveur Linux** : `make prod` détecte la machine et
choisit la bonne configuration.

| Machine | Où tournent les modèles | Prérequis |
|---|---|---|
| **Mac Studio 96 Go** (puce Apple) | vllm-metal sur le Mac (GPU) : « Fort » = Gemma 4 31B, « Rapide » = Qwen 3.5 9B (`vllm/mac-96go.conf`) | Docker Desktop + `make vllm VLLM_CONF=vllm/mac-96go.conf` |
| **Linux + GPU NVIDIA 48 Go** (ex. Ubuntu) | vLLM dans Docker, avec le GPU : « Rapide » = Qwen 3.5 9B, « Fort » = Gemma 4 31B | Docker + pilote NVIDIA + [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) |

vLLM demande un GPU : sans Mac à puce Apple ni GPU NVIDIA, `make prod` s'arrête avec un message.

```bash
git clone <ce dépôt> jarvis && cd jarvis
cp .env.prod.example .env.prod   # remplacer TOUTES les valeurs CHANGE_ME (make prod refuse sinon)
make vllm VLLM_CONF=vllm/mac-96go.conf   # Mac Studio uniquement
make prod
```

- `make prod` affiche la machine détectée (`→ Machine : …`). Pour forcer :
  `make prod PLATFORM=mac|nvidia`.
- **Premier lancement** : les poids des modèles se téléchargent (~25 Go pour Gemma 4 31B). Les
  modèles apparaissent dans Administration › Modèles dès que vLLM les sert.
- Jarvis est servi par nginx sur `HTTP_PORT` (80 par défaut) : `http://<adresse de la machine>`.
  **Seul ce port est exposé** : l'API, la base et vLLM restent sur le réseau Docker interne (ou sur
  le Mac lui-même).
- Tout redémarre automatiquement après un redémarrage de la machine (`restart: unless-stopped`,
  LaunchAgents sur Mac).
- La production a ses propres données (projet `jarvis-prod`), séparées de celles du dev.

**Mac Studio qui sert toute l'agence** (réglages macOS, une fois) :

1. Docker Desktop › Settings › General : **Start Docker Desktop when you sign in**. Resources ›
   Memory : 4 Go suffisent (les modèles tournent hors de Docker).
2. Réglages Système › Utilisateurs et groupes : **ouverture de session automatique** (Docker
   Desktop et les instances vLLM tournent dans la session de l'utilisateur).
3. Réglages Système › Énergie : **empêcher la suspension automatique** et **démarrer
   automatiquement après une coupure de courant**.
4. Sur la box ou le routeur : réserver une **adresse IP fixe** au Mac.

**Serveur Ubuntu avec GPU** : vérifier l'accès au GPU depuis Docker avant `make prod` :
`docker run --rm --gpus all ubuntu nvidia-smi`. Installer `make` et `git` si besoin :
`sudo apt install make git`.

> 🔒 Pour un accès depuis Internet, place un reverse proxy HTTPS devant (Caddy, Traefik…) ou un
> tunnel (Tailscale, Cloudflare Tunnel). Ne publie jamais les ports de vLLM (8000, 8101…).

---

## Commandes utiles

| Commande | Effet |
|---|---|
| `make dev` (= `docker compose up -d --build`) | Lance BDD, backend, worker, frontend (rechargement automatique du code) |
| `make vllm` / `make vllm-logs` / `make vllm-remove` | Mac : lance, suit ou arrête les instances vllm-metal (`VLLM_CONF=vllm/mac-96go.conf` sur le Mac Studio) |
| `make logs` | Logs du backend, du worker et du frontend |
| `make worker-logs` | Logs du worker (tâches de fond) |
| `make down` | Arrête tout (données conservées) |
| `make test` | Tests du backend |
| `make migration m="..."` | Crée une migration de base de données après modification d'un modèle |
| `make shell-db` | Terminal SQL sur la base |
| `make prod` / `make prod-down` / `make prod-logs` / `make prod-ps` | Production (Mac Studio ou Linux + GPU NVIDIA : détecté) |
| `make host-agent` / `make host-agent-remove` | Mac : installe ou retire l'agent de mesure du Mac (GPU, mémoire) pour le monitoring |
| `cd frontend && npm run build` | Vérifie les types et construit le frontend |

---

## Dépannage

| Symptôme | Solution |
|---|---|
| Serveur « vLLM » hors ligne | Mac : `make vllm` (puis `make vllm-logs` si une instance ne démarre pas). NVIDIA : `make prod-logs` (services `vllm-chat`, `vllm-embed`). Puis **Actualiser** dans Administration › Serveurs. |
| Un modèle est « Pas servi ici » | Aucune instance vLLM ne le sert sur cette machine : normal s'il est prévu pour la machine de production ; sinon, ajoute son instance (fichier `vllm/*.conf`). |
| Premier lancement très long | vLLM télécharge les poids depuis Hugging Face (~25 Go pour Gemma 4 31B) : suivre `make vllm-logs` ou `make prod-logs`. |
| Mac qui rame | Les instances réservent trop de mémoire : baisse la colonne « mémoire » du fichier `vllm/*.conf`, et la mémoire de Docker Desktop à **4 Go** (les modèles tournent hors de Docker). |
| « port is already allocated » | Un port est déjà pris par une autre application : choisis-en un autre dans `.env` (`FRONTEND_PORT=5175`, `BACKEND_PORT`, `DB_PORT`). |
| Une modification du code n'apparaît pas dans le navigateur | Recharger la page. Dans Docker, Vite scrute les fichiers (`VITE_USE_POLLING`) car les volumes sur Mac ne signalent pas toujours les modifications. |
| Un document est « À vérifier » dans la base de connaissances | « Sans texte » : document scanné (pas encore d'OCR). « Erreur » : fichier corrompu ou protégé ; le survol affiche la raison. |
| Source NAS « NAS injoignable » | Vérifier l'adresse **IP** (pas `.local`), que le NAS est allumé et que la machine de Jarvis est sur son réseau (ou le VPN). Le message exact s'affiche sur la source ; **Tester la connexion** dans « Modifier » aide à trouver le réglage fautif. |
| Source NAS « Identifiant ou mot de passe refusé » / « Partage introuvable » | Ressaisir le mot de passe dans « Modifier » ; le nom du partage est celui visible dans le Finder (`smb://adresse`), sans chemin. |
| Jarvis ne trouve pas une info pourtant présente | « Tester une recherche » sur la page Base de connaissances pour voir les passages trouvés ; reformuler avec les mots du document (nom, ville). |
| Repartir de zéro | `docker compose down -v` puis `make dev`. ⚠️ Efface toutes les données de dev. |

---

## Monitoring

L’onglet **Monitoring** (en haut, superAdmin uniquement) a trois vues, chacune répond à une
seule question :

| Vue | Question | Contenu |
|---|---|---|
| **Résumé** | Tout va-t-il bien ? Faut-il faire évoluer la machine ? | bandeau de santé (disponibilité, incidents, temps de réponse), verdict et recommandations, **adéquation de chaque modèle** (vitesse, *Adapté / Limite / Trop lent*) |
| **Mesures** | Que se passe-t-il ? | toutes les mesures au même format. **En direct** (toutes les 2 s) : processeur, mémoire, écriture du swap, disque, réseau, **utilisation du GPU et RAM qu'il occupe**, modèles servis. **Sur 24 h** : IA (délai avant le 1er mot, vitesse, erreurs, requêtes) et serveurs. Un clic sur une mesure ouvre son **historique**, de 15 min à 90 jours |
| **Journal** | Que s'est-il passé ? | événements (seuils franchis, serveur injoignable puis revenu, démarrages) et dernières requêtes |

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
  du Mac n'est pas suivi.
- Non mesurable sans droits administrateur : la température du GPU d'un Mac.

En production sur Linux, tous les chiffres sont ceux du serveur (GPU NVIDIA via NVML) : pas d'agent.

---

## Feuille de route

- **Phase 1 — Socle** ✅ : chat streaming, choix du modèle, gestion des modèles et serveurs, comptes
  et rôles, Docker dev / prod.
- **Phase 2 — Contexte (RAG)** ✅ : base de connaissances (envoi de fichiers et de dossiers),
  pièces jointes, recherche hybride, sources citées, monitoring.
- **Phase 2 bis** : synchronisation d'un NAS ✅ ; à venir : lecture des documents scannés (OCR),
  dossiers réservés aux admins.
- **Phase 3 — Confort** : renommer / rechercher des conversations, envoi d'images aux modèles
  vision, prompts système personnalisés, génération de diapositives (modèle PowerPoint de l'agence).
- **Phase 4 — Agents** : recherche sur Internet ✅ (bouton « Internet », mode Auto où le modèle
  décide lui-même) ; à venir : d'autres outils (exécution de code, calendrier…) via les
  modèles compatibles « tools ».
