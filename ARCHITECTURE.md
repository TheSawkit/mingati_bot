# Architecture

Comment Mingati Bot est construit, et pourquoi. Pour ajouter une fonctionnalité pas à pas, voir [CONTRIBUTING.md](CONTRIBUTING.md) ; pour l'héberger et l'exploiter, [docs/INSTALLATION.md](docs/INSTALLATION.md).

**Sommaire**

- [Par où commencer](#par-où-commencer)
- [Vue d'ensemble](#vue-densemble)
- [Le vocabulaire de discord.py](#le-vocabulaire-de-discordpy)
- [Arborescence](#arborescence)
- [Les couches](#les-couches)
- [Démarrage et arrêt](#démarrage-et-arrêt)
- [Un clic suivi de bout en bout](#un-clic-suivi-de-bout-en-bout)
- [Base de données](#base-de-données)
- [Erreurs et logs](#erreurs-et-logs)
- [Tâches de fond](#tâches-de-fond)
- [Boutons persistants](#boutons-persistants)
- [Fonctionnalités](#fonctionnalités) : vocaux temporaires, « Qui joue ? », jeux gratuits, Billy, hub, game night, serveurs, présence, emojis

---

## Par où commencer

Pour comprendre le projet en une heure, lis dans cet ordre :

1. Ce fichier jusqu'à [Un clic suivi de bout en bout](#un-clic-suivi-de-bout-en-bout).
2. `src/mingati/__main__.py` puis `src/mingati/bot.py` : tout part de là (environ 170 lignes à eux deux).
3. `src/mingati/config.py` : la liste complète des réglages.
4. Une fonctionnalité entière, dans le sens d'un appel : `cogs/voice.py` → `services/voice_rooms.py` → `views/voice.py`, puis son test `tests/test_voice_rooms.py`.
5. `src/mingati/interactions.py` : comment chaque erreur arrive à l'utilisateur.

Ensuite, chaque autre fonctionnalité suit le même découpage.

## Vue d'ensemble

```text
                         Discord (gateway + API)
                                  │
                ┌─────────────────┴─────────────────┐
                │ bot.py : démarrage, intents, sync │
                └─────────────────┬─────────────────┘
          ┌───────────────────────┼────────────────────────┐
          ▼                       ▼                        ▼
   cogs/ (commandes,       views/ (embeds,          tâches de fond
   événements)             boutons, modals)         (expiration, refresh,
          │                       │                  nettoyage)
          └───────────┬───────────┘                        │
                      ▼                                    │
            services/ (règles métier) ◄────────────────────┘
               │                 │
               ▼                 ▼
        database.py         providers/ ──► Epic, Steam, GOG, Groq/Gemini,
        (SQLite, WAL)        (HTTP 20 s)    blagues-api.fr, Minecraft
```

Un processus unique, une base SQLite locale (`data/mingati.db`), aucun service externe obligatoire : sans clé d'API, les fonctions qui en dépendent se désactivent et le reste fonctionne.

Principes :

- **Petit et fiable** : un seul processus, une base SQLite, environ 60 à 100 Mo de mémoire.
- **Couches séparées** : Discord ne touche jamais SQLite directement ; une règle métier vit dans un service.
- **Aucun ID en dur** : tout ID Discord vient de `Settings`, tout emoji est retrouvé par son nom.
- **Moindre privilège** : intents et permissions ajoutés fonctionnalité par fonctionnalité, jamais `Administrator`.

## Le vocabulaire de discord.py

Le bot utilise [discord.py](https://discordpy.readthedocs.io/en/stable/) 2.7. Les notions à connaître pour lire le code :

| Terme | Ce que c'est | Où le voir |
|---|---|---|
| Guild | Un serveur Discord. Le bot ne sert qu'un serveur : `DISCORD_GUILD_ID` | `config.py` |
| Gateway, intent | Connexion permanente par laquelle Discord envoie les événements. Un *intent* est une catégorie d'événements demandée à l'ouverture | `build_intents`, `bot.py` |
| Cog | Une classe qui regroupe des commandes et des écouteurs d'événements. Chargée par `load_extension` via la fonction `setup` de son module | `cogs/*.py` |
| Slash command (*app command*) | Une commande `/…`. Déclarée avec `@app_commands.command`, groupée avec `app_commands.Group` (`/vocal rename`) | `cogs/voice.py` |
| Synchronisation | Envoi de la liste des commandes à Discord (`tree.sync`). Faite à chaque démarrage, sur le seul serveur : visible tout de suite | `setup_hook`, `bot.py` |
| Interaction | Ce que Discord envoie quand on tape une commande, clique un bouton ou valide une fenêtre. Il faut y répondre en moins de **3 secondes** (`response.send_message` ou `response.defer`), sinon elle expire | partout dans `cogs/` |
| Éphémère | Réponse visible seulement par la personne qui a cliqué (`ephemeral=True`) | `interactions.py` |
| Embed | Message mis en forme (titre, champs, couleur, image) | `views/*.py` |
| View, bouton, modal | Une *View* porte des boutons et menus ; un *modal* est une petite fenêtre de saisie | `views/*.py` |
| `custom_id` | Identifiant fixe d'un bouton. Permet à un bouton de fonctionner encore après un redémarrage | [Boutons persistants](#boutons-persistants) |
| Listener | Une méthode appelée à chaque événement (`on_voice_state_update`, `on_ready`…), déclarée avec `@commands.Cog.listener()` | `cogs/voice.py` |
| `bot.dispatch("x", …)` | Émet un événement interne : discord.py appelle chaque listener nommé `on_x` | `cogs/gaming.py` → `cogs/voice.py` |
| `tasks.loop` | Une tâche répétée à intervalle fixe (`@tasks.loop(minutes=5)`) | [Tâches de fond](#tâches-de-fond) |
| Overwrite | Permission propre à un salon, pour un rôle ou un membre (`discord.PermissionOverwrite`) | `services/voice_rooms.py` |
| Snowflake | Un identifiant Discord (un grand nombre). `discord.Object(id)` en fabrique un sans appel réseau | `services/session_voice.py` |

## Arborescence

```text
src/mingati/
├── __main__.py            entrée `mingati` : config → logs → base → bot, arrêt propre sur SIGTERM
├── __init__.py            __version__, lue dans pyproject.toml
├── bot.py                 MingatiBot : intents, services partagés, emojis, cogs, synchronisation
├── config.py              Settings : tous les réglages lus dans .env
├── database.py            connexion SQLite partagée, transactions, migrations
├── errors.py              UserFacingError
├── interactions.py        réponse d'erreur commune, MingatiView, MingatiModal
├── migrations/            0001_… à 0005_….sql, appliquées dans l'ordre
├── cogs/                  Discord : commandes, boutons, événements
│   ├── core.py            /bot status
│   ├── voice.py           événements vocaux, /vocal, panneau, balayage des vocaux vides
│   ├── gaming.py          /jouer, boutons des cartes, expiration des sessions
│   ├── free_games.py      /freegames, vérification toutes les 2 h
│   ├── billy.py           /billy, /blague, mentions @Billy, bienvenue
│   ├── hub.py             /mingati et ses boutons
│   ├── fun.py             /dé, /coinflip, /8ball, /roulette, /random-game
│   ├── game_night.py      /game-night
│   ├── servers.py         /server status, add, remove
│   └── presence.py        /en-jeu (seulement si PRESENCE_ENABLED)
├── services/              règles métier
│   ├── voice_rooms.py     VoiceRoomService (cycle de vie, contrôles) + VoiceRoomStore (SQLite)
│   ├── gaming_sessions.py GamingSessionService + validation de /jouer (fonctions pures)
│   ├── session_voice.py   règles du bouton « Créer le vocal » d'une session
│   ├── free_games.py      pipeline des jeux gratuits (validation, déduplication, publication)
│   ├── billy.py           personnalité, limites d'usage, phrases de secours
│   ├── guild_config.py    réglages clé/valeur par serveur (position du hub)
│   ├── game_servers.py    serveurs suivis et leur statut en parallèle
│   ├── game_night.py      validation et dates de /game-night (pur)
│   ├── fun.py             tirages aléatoires (pur)
│   └── presence.py        qui joue à quoi (pur)
├── providers/             APIs externes
│   ├── http.py            session aiohttp partagée : timeout 20 s, nouvelles tentatives
│   ├── games/             EpicProvider, SteamProvider, GogProvider → FreeGame
│   ├── ai/                AIProvider + OpenAICompatibleProvider (Groq, Gemini)
│   ├── jokes.py           blagues-api.fr
│   └── servers/           ServerProvider + MinecraftJavaProvider (mcstatus)
├── views/                 messages et composants Discord
│   ├── voice.py           panneau persistant du vocal, fenêtres, sélecteurs
│   ├── gaming.py          carte de session + boutons persistants, emojis de plateforme
│   ├── free_games.py      annonce d'un jeu, logo et couleur par boutique, état des sources
│   ├── hub.py             embed et boutons persistants du hub, fenêtre « Demander à Billy »
│   └── servers.py         embed de /server status
└── utils/
    ├── logging.py         format des logs + mémoire de la dernière erreur
    ├── permissions.py     contrôle staff_only
    └── text.py            clean_text : nettoyage des textes saisis
```

## Les couches

```text
cogs/        traduisent une interaction Discord en appel de service, puis mettent en forme
  ↓
views/       construisent les messages et les boutons ; aucune règle métier
  ↓
services/    règles métier, testées sans réseau
  ↓
providers/   APIs externes, réponses normalisées en dataclasses
database.py  accès SQLite
```

| Couche | Importe | N'importe jamais |
|---|---|---|
| `__main__.py`, `bot.py` | tout : c'est là que les pièces sont assemblées | — |
| `cogs/` | `bot`, `services`, `views`, `providers` (types seulement), `utils`, `errors` | `database` directement |
| `views/` | `services` et `providers` pour leurs dataclasses (`GamingSession`, `FreeGame`, `ServerStatus`), `interactions` | `database`, un autre cog |
| `services/` | `database`, `providers`, `utils`, `errors`, et discord.py pour ses objets | `cogs`, `views` |
| `providers/` | `http.py`, aiohttp, `config` | `services`, `cogs`, `views`, `database` |
| `database.py` | aiosqlite | le reste du projet |

Deux choix assumés :

- **Les services reçoivent des objets discord.py** (`discord.Member`, `discord.VoiceChannel`) : créer un salon ou déplacer un membre *est* la règle métier. Les tests les remplacent par des doublures (`tests/fakes.py`) qui ne parlent pas à Discord.
- **Les vues importent les dataclasses des providers** (`FreeGame`, `ServerStatus`) pour les afficher, sans appeler le provider.

## Démarrage et arrêt

```text
mingati                                   (__main__.py)
 ├─ Settings()                            .env invalide → message clair sans valeur secrète, exit 1
 ├─ setup_logging(LOG_LEVEL)
 ├─ Database.connect()                    crée data/, PRAGMA, migrations en attente
 └─ MingatiBot(...)                       crée les services partagés (voir ci-dessous)
     └─ start() → setup_hook()            (bot.py)
         ├─ create_http_session()         une session HTTP pour tout le bot
         ├─ load_app_emojis()             emojis du bot indexés par nom ; échec → WARNING, emojis standards
         ├─ load_extension(EXTENSIONS)    chaque cog : cog_load enregistre ses vues et démarre ses tâches
         ├─ tree.copy_global_to(guild)
         └─ tree.sync(guild)              log « Synced N slash commands »
     └─ on_ready                          log « Connected as … » ; le cog vocal répare l'état (reconcile)
```

`MingatiBot.__init__` crée les objets partagés par plusieurs cogs : `voice_rooms`, `gaming_sessions`, `free_games`, `billy`, `game_servers`, puis `http_session` et `app_emojis` au démarrage. Un cog n'en crée jamais un second : il prend celui du bot (`self.service = bot.voice_rooms`).

À l'arrêt (`docker stop` envoie SIGTERM, `Ctrl+C` envoie SIGINT), le bot ferme la session HTTP et la connexion Discord, puis la base, et logue `Shutdown complete`.

## Un clic suivi de bout en bout

Ce qui se passe quand un membre rejoint « ➕ Créer un vocal » :

```text
1. Discord envoie VOICE_STATE_UPDATE (intent voice_states)
2. cogs/voice.py  on_voice_state_update
     ignore un autre serveur ou un simple changement de micro (même salon avant/après)
     le salon rejoint est un déclencheur ? → self.service.on_trigger_join(member, salon)
3. services/voice_rooms.py  on_trigger_join, sous le verrou _lifecycle
     le membre a déjà un vocal ? → il y est renvoyé, fin
     _create_room : salon créé dans la catégorie du déclencheur
                    puis store.add (ligne SQLite) ; si l'écriture échoue → salon supprimé, erreur relevée
     _move_or_cleanup : member.move_to(salon) ; s'il est déjà parti → salon vide supprimé
4. retour au cog : post_panel(room)
     views/voice.py  build_panel_embed + VoiceControlView → message dans le chat du vocal
     service.attach_panel : l'ID du message est enregistré
5. Plus tard, le dernier humain part : on_voice_state_update → on_leave → salon et ligne supprimés
```

Le test qui joue ce scénario sans Discord : `test_joining_the_trigger_moves_the_member_into_a_room_with_its_panel` (`tests/test_voice_cog.py`).

## Base de données

- Une seule connexion `aiosqlite`, protégée par un `asyncio.Lock` : deux coroutines n'entrelacent jamais leurs requêtes.
- `Database.transaction()` regroupe plusieurs écritures (`BEGIN IMMEDIATE` … `COMMIT`, `ROLLBACK` si le bloc lève). `execute()` est une transaction d'une seule requête.
- Pragmas : `foreign_keys = ON`, `journal_mode = WAL`, `synchronous = NORMAL` (sûr en WAL, moins d'écritures sur la carte SD, [doc SQLite](https://sqlite.org/pragma.html#pragma_synchronous)), `busy_timeout = 5000`.
- Migrations : `src/mingati/migrations/NNNN_nom.sql`, nom en minuscules, chiffres et `_`, numéros sans trou. Un fichier `.sql` mal nommé ou un trou bloque le démarrage. La version appliquée est dans `PRAGMA user_version` ; chaque migration tourne dans sa transaction, un échec laisse la base à la version précédente. Il n'y a pas de retour arrière : sauvegarde la base avant une mise à jour.

| Table | Migration | Contenu |
|---|---|---|
| `temporary_voice_channels` | 0001 | un vocal temporaire : salon, propriétaire, déclencheur, message du panneau, verrouillé |
| `gaming_sessions`, `gaming_session_members` | 0002 | les sessions `/jouer` et leurs inscrits |
| `free_games`, `game_sources` | 0003 | les offres déjà vues ou annoncées, l'état de chaque boutique |
| `guild_config` | 0004 | réglages clé/valeur par serveur (position du hub) |
| `game_servers` | 0005 | les serveurs suivis par `/server` |

## Erreurs et logs

### Ce que voit l'utilisateur

Commandes, boutons et fenêtres passent tous par `interactions.report_error` :

| Erreur | Réponse (éphémère) |
|---|---|
| `UserFacingError("…")` | le message tel quel : c'est l'erreur prévue d'une règle métier |
| `discord.Forbidden`, permission manquante | « Il me manque des permissions Discord… » + log WARNING |
| rôle staff manquant | « Cette commande est réservée au staff. » |
| cooldown | « Doucement ! Réessaie dans N s. » |
| commande tapée en message privé | « Cette commande ne marche que sur le serveur. » |
| interaction expirée (code 10062, plus de 3 s) | aucune réponse possible ; log WARNING qui pointe la latence ou le DNS |
| tout le reste (un bug) | message générique + log ERROR avec la trace complète |

### Logs

- Format `date niveau logger: message`, sur la sortie standard, récupérée par Docker (`docker compose logs`). Plafond : 3 fichiers de 10 Mo compressés (`compose.yaml`).
- Le logger `discord` ne descend jamais sous `INFO` : en `DEBUG`, il écrirait le contenu des messages reçus.
- La dernière erreur (niveau ERROR) est gardée en mémoire et affichée par `/bot status`. Elle disparaît au redémarrage.
- Les secrets sont des `SecretStr` : jamais affichés, ni dans un log ni dans une erreur de configuration.

## Tâches de fond

| Tâche | Cog | Rythme | Démarre si | En cas d'erreur |
|---|---|---|---|---|
| `sweep_unused_rooms` | `voice.py` | 5 min | toujours | log ERROR, nouvel essai au passage suivant |
| `expire_sessions` | `gaming.py` | 1 min | toujours | idem |
| `refresh_loop` | `free_games.py` | 2 h, et dès que le bot est prêt | `CHANNEL_FREE_GAMES_ID` défini | idem ; une boutique en panne n'arrête pas les autres |

Chaque tâche attend `wait_until_ready()` avant son premier passage. Une exception non attrapée arrêterait définitivement une `tasks.loop` : c'est pourquoi chaque passage est entouré d'un `try/except` qui logue et attend le suivant (test : `test_background_loops_survive_a_failing_run`).

## Boutons persistants

Une View avec `timeout=None` et des `custom_id` fixes, enregistrée par `bot.add_view(...)` dans `cog_load`, fonctionne encore après un redémarrage : Discord renvoie le `custom_id`, discord.py retrouve la méthode.

| Vue | `custom_id` | État retrouvé depuis |
|---|---|---|
| `VoiceControlView` | `mingati:voice:*` | le salon où l'on clique |
| `SessionView` | `mingati:session:*` | l'ID du message de la carte (`gaming_sessions.message_id`) |
| `HubView` | `mingati:hub:*` | aucun : chaque bouton relit les services |

**Ne renomme jamais un `custom_id` existant** : les messages déjà postés gardent l'ancien, et leurs boutons répondraient « Échec de l'interaction ».

Ne survivent pas à un redémarrage, volontairement : les sélecteurs « Inviter » et « Transférer » du vocal (120 s). Les boutons « Récupérer » des jeux gratuits sont de simples liens, sans code derrière.

## Fonctionnalités

### Vocaux temporaires

Table `temporary_voice_channels` : `channel_id` (clé), `guild_id`, `owner_id`, `trigger_channel_id`, `panel_message_id`, `is_locked`, `created_at`. Index unique `(guild_id, owner_id)` : un vocal par membre, garanti par la base.

```text
VOICE_STATE_UPDATE (member, before, after)
 ├─ before est un vocal suivi en base ?
 │   ├─ plus aucun humain     → salon et ligne supprimés
 │   └─ le propriétaire part  → successeur au hasard parmi les présents, panneau mis à jour
 └─ after est un déclencheur ?
     ├─ le membre a déjà un vocal → il y est renvoyé
     └─ sinon → création dans la catégorie du déclencheur
                insertion en base (échec → salon supprimé de Discord)
                déplacement du membre (échec → salon supprimé s'il est vide)
                panneau posté dans le chat du vocal (échec → WARNING, le vocal fonctionne quand même)
```

- **Concurrence** : création, suppression et transferts passent par un seul `asyncio.Lock` (`_lifecycle`). Deux événements simultanés sont traités l'un après l'autre : le second voit le vocal déjà créé. Pour une vingtaine de personnes, un verrou global est le plus simple. Les renommages restent hors verrou : Discord peut les faire patienter plusieurs minutes ; au-delà de 10 s, le bot abandonne et prévient.
- **Permissions** : à la création, le vocal copie les permissions de la catégorie (sans `Manage Roles`, que seul un admin peut poser) et autorise nommément le propriétaire. Si Discord refuse la copie, le vocal est créé avec les valeurs par défaut.
  - *Verrouiller* : `Connect` refusé à `@everyone` et à chaque rôle qui a une permission propre au salon (une autorisation de rôle l'emporterait sinon), autorisé nommément au propriétaire et aux présents.
  - *Déverrouiller* : chaque rôle retrouve sa valeur `Connect` de la catégorie ; les autorisations nominatives restent.
  - *Inviter* : `View Channel` + `Connect` pour la personne.
  - Ces calculs sont des fonctions pures (`locked_overwrites`, `unlocked_overwrites`…), testées sans Discord.
- **Balayage** : toutes les 5 minutes, les vocaux vides créés depuis plus de 10 minutes sont supprimés, et les lignes dont le salon a disparu sont effacées. Un vocal jamais rejoint ne reçoit aucun événement de départ : sans ce balayage, il resterait.
- **Au démarrage** (`reconcile`) : lignes sans salon supprimées, salons vides supprimés, propriétaires absents remplacés, membres qui attendent dans un déclencheur servis. Seuls les salons présents en base sont touchés.

### « Qui joue ? » (`/jouer`)

- `gaming_sessions` : jeu, plateforme, mode, `max_players`, `starts_at` / `expires_at` (secondes UTC), salon et message de la carte, vocal lié.
- `gaming_session_members` : clé `(session_id, user_id)`, donc pas de double inscription ; `ON DELETE CASCADE`.

```text
/jouer → plan_session (validation, lecture de l'heure, fenêtre)   pur, testé
       → service.create (session + hôte, une session ouverte par hôte)
       → carte postée → message_id enregistré (échec d'envoi → session supprimée)

Bouton Rejoindre / Quitter → session retrouvée par message_id → transaction → carte éditée
Tâche 1 min → carte supprimée, puis session supprimée ; si Discord échoue, la session reste pour le passage suivant
Départ d'un membre (intent Members) → retiré de toutes les sessions → cartes mises à jour
Vocal supprimé → détaché des sessions → cartes rafraîchies (plus de lien mort)
```

**Bouton « Créer le vocal »** (`services/session_voice.py`) :

1. Seuls les inscrits peuvent le créer.
2. Si la session a déjà un vocal, il est réutilisé (« Le vocal existe déjà »).
3. Sinon, `open_session_room` réutilise le vocal du membre s'il en a un, ou en crée un nommé « 🎮 <jeu> » dans la catégorie du déclencheur gaming, limité à `max_players` places et ouvert nommément aux inscrits (`discord.Object(id)` suffit, sans l'intent Members).
4. Le membre qui a cliqué devient propriétaire du vocal et y est déplacé s'il est déjà en vocal ; les autres inscrits sont mentionnés en réponse à la carte.
5. Un nouveau vocal est signalé au cog vocal par l'événement interne `bot.dispatch("voice_room_created", room)` : le cog vocal, qui écoute `on_voice_room_created`, poste le panneau. Les deux cogs ne s'importent pas l'un l'autre (test : `tests/test_gaming_cog.py`).

Deux clics simultanés sur « Créer le vocal » passent par le verrou `GamingSessionService.voice_opening` : ils obtiennent le même salon.

### Jeux gratuits

Chaque provider (`GameProvider` : `name`, `label`, `fetch(http)`) appelle une source JSON et renvoie des `FreeGame` normalisés. Le parseur est une fonction pure, testée sur de vraies réponses figées dans `tests/data/`.

| Provider | Source | Règle |
|---|---|---|
| Epic | `freeGamesPromotions` | promotion en cours à `discountPercentage == 0` et prix remisé nul |
| Steam | recherche `json=1&maxprice=free&specials=1&category1=998` puis `api/appdetails` | `type == game` et `discount_percent == 100` |
| GOG | giveaways de la page d'accueil (`sections.gog.com/v1/pages/2f`, sections `GIVEAWAY_SECTION`) + `catalog.gog.com/v1/catalog?price=between:0,0&discounted=eq:true` | jeu du giveaway tant que sa date de fin n'est pas passée ; ou prix final 0 et prix de base > 0 |

`providers/http.fetch_json` : timeout total de 20 s, 3 tentatives sur erreur réseau ou 5xx (pauses de 2 s puis 5 s), échec immédiat sur 4xx. Une réponse de forme inattendue lève `ProviderError`. Seule exception à « tout passe par `http.py` » : le statut Minecraft, interrogé par la bibliothèque `mcstatus` (5 s, un essai).

```text
refresh (toutes les 2 h, ou /freegames refresh)
 ├─ toutes les boutiques en parallèle ; une erreur devient l'état de la source, pas un arrêt
 ├─ validation (titre, lien https, pas déjà terminé)
 ├─ INSERT OR IGNORE sur offer_key = source:id:fin   → chaque offre n'est annoncée qu'une fois
 │    offres sans date de fin disparues de la source : supprimées (ré-annonçables)
 ├─ publication des offres non publiées ; échec d'envoi → nouvel essai au passage suivant
 └─ purge des offres terminées depuis plus de 30 jours
```

### Billy

```text
/billy, @Billy ou le bouton Billy du hub
 ├─ prepare_question : nettoyage, 500 caractères max, IA configurée,
 │    UsageLimiter : une question toutes les 20 s par membre, 300 questions par jour pour le serveur
 │    refus → message éphémère (/billy, hub) ou réponse au message (@Billy), avant tout appel à l'IA
 └─ answer : personnalité + question → AIProvider.complete (200 tokens max)
      erreur réseau ou API → phrase de secours « dans le personnage »
```

- Le compteur du `UsageLimiter` est en mémoire : il repart à zéro au redémarrage et à minuit UTC. Seules les questions sont comptées ; `/blague` (sans `BLAGUES_API_TOKEN`, la blague vient de l'IA) et la bienvenue n'entrent pas dans le quota.
- `AIProvider` est un `Protocol` ; `OpenAICompatibleProvider` parle le format OpenAI *chat completions*. `create_ai_provider` choisit l'URL et la clé selon `LLM_PROVIDER` (`groq` par défaut, ou `gemini`) ; le modèle vient de `LLM_MODEL`. Sans clé ou sans modèle : IA désactivée, log WARNING.
- Pas de mémoire : chaque question est indépendante (coût et vie privée).
- Intents calculés depuis la config (`build_intents`) : `guild_messages` seulement si les mentions sont activées, `members` seulement si la bienvenue ou la présence l'est. Les écouteurs correspondants ne sont enregistrés que dans ce cas.
- Anti-spam des commandes : `/blague` une fois toutes les 10 s par membre, les commandes ludiques (`/dé`, `/8ball`…) toutes les 3 s.

### Hub (`/mingati`)

`/mingati` (staff, dans un salon textuel) publie un embed et la `HubView`. La position du message est stockée dans `guild_config` (`hub_channel_id`, `hub_message_id`) :

- relancée dans le même salon, la commande édite le message existant ;
- relancée ailleurs, elle supprime l'ancien message et en poste un nouveau.

Les boutons lisent les services existants (`gaming_sessions.list_open`, `free_games.active`, `billy`) et répondent en éphémère.

### Game night et petits jeux

- `/game-night` : `plan_game_night` (pur, testé) valide la date et l'heure dans `TIMEZONE` (au moins 10 minutes à l'avance, au plus 60 jours), puis `guild.create_scheduled_event` crée un événement Discord externe de 3 h. Pas de table : l'événement natif est la source de vérité, Discord gère inscriptions et notifications.
- `services/fun.py` : tirages purs qui reçoivent un `random.Random` (tests déterministes, `SystemRandom` en production).

### Serveurs de jeux (`/server`)

- Table `game_servers` : `(guild_id, name)` unique, `name` insensible à la casse (`COLLATE NOCASE`), `kind` = clé du provider ; 10 serveurs au maximum.
- `ServerProvider` (`kind`, `label`, `status(address)`) renvoie un `ServerStatus` ; un serveur injoignable (réseau, DNS, délai) donne `OFFLINE` au lieu d'une erreur.
- `GameServerService.statuses` interroge tous les serveurs en parallèle.

### Présence (`/en-jeu`)

- `services/presence.py` : fonctions pures sur les membres en cache (`activity.type is ActivityType.playing`), regroupés par jeu. Aucune table.
- `PRESENCE_ENABLED` active les intents `presences` **et** `members` : sans `members`, discord.py ne garde en cache que les membres en vocal.
- Le cog n'est chargé que si l'option est active : sinon `/en-jeu` n'existe pas.

### Emojis personnalisés

Au démarrage, `load_app_emojis` lit les emojis de l'application (Developer Portal → ton application → **Emojis**) et les range par nom dans `bot.app_emojis`. Aucun ID d'emoji n'est écrit dans le code.

| Où | Noms utilisés | Si l'emoji manque |
|---|---|---|
| Annonce d'un jeu gratuit | `epic_games`, `steam`, `gog` (emojis du bot, puis ceux du serveur) | 🎮 |
| Carte `/jouer` | `playstation`, `xbox`, `nintendo_switch` (emojis du bot seulement) | l'emoji standard de la plateforme |

Les correspondances sont dans `PLATFORMS` (`views/free_games.py`) et `PLATFORM_EMOJI_NAMES` (`views/gaming.py`). Après l'ajout ou le renommage d'un emoji, redémarre le bot.
