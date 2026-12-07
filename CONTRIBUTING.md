# Contribuer à Mingati Bot

Ce guide explique comment travailler sur le code : installer l'environnement, respecter les règles du projet, ajouter une fonctionnalité sans casser le reste, puis la livrer jusqu'au Raspberry Pi. Pour comprendre *comment* le bot est construit, lis d'abord [ARCHITECTURE.md](ARCHITECTURE.md) (la section « Par où commencer » donne un ordre de lecture). Pour l'héberger, [docs/INSTALLATION.md](docs/INSTALLATION.md).

**Sommaire**

- [Installer l'environnement](#installer-lenvironnement)
- [Tester sur un vrai Discord](#tester-sur-un-vrai-discord)
- [Les règles du projet](#les-règles-du-projet)
- [Recettes](#recettes)
- [Tests](#tests)
- [Mesurer la qualité](#mesurer-la-qualité)
- [Du code à la production](#du-code-à-la-production)

---

## Installer l'environnement

Prérequis : [uv](https://docs.astral.sh/uv/getting-started/installation/). uv installe lui-même Python 3.15 et les versions exactes des dépendances figées dans `uv.lock`.

```bash
git clone https://github.com/TheSawkit/mingati_bot.git
cd mingati_bot
uv sync
uv run pytest
```

Si les tests passent, tout est prêt. Les commandes du quotidien :

| Commande | Rôle |
|---|---|
| `uv run pytest` | Tous les tests (environ 1 s) |
| `uv run pytest tests/test_voice_rooms.py -k lock` | Un fichier, ou les tests dont le nom contient `lock` |
| `uv run ruff check .` | Linter |
| `uv run ruff format .` | Formatage automatique (modifie les fichiers) |
| `uv run mingati` | Lancer le bot en local (lit `.env`) |
| `uv add nom` / `uv remove nom` | Ajouter ou retirer une dépendance (met à jour `pyproject.toml` et `uv.lock`) |

La CI (`.github/workflows/ci.yml`) exécute, à chaque push sur `dev` ou `main` et sur chaque pull request :

1. `uv sync --locked` : échoue si `uv.lock` ne correspond plus à `pyproject.toml` (lance `uv lock` puis commite le fichier) ;
2. `uv run ruff check .` ;
3. `uv run ruff format --check .` : échoue si un fichier n'est pas formaté (lance `uv run ruff format .`) ;
4. `uv run pytest` ;
5. la construction de l'image Docker pour amd64 et arm64 (Raspberry Pi), sans la publier.

La CI ne déploie rien : la mise à jour du Pi reste manuelle (voir [Du code à la production](#du-code-à-la-production)).

## Tester sur un vrai Discord

Ne développe jamais avec le bot de production. Crée **un serveur Discord de test** et **une seconde application** dans le [Developer Portal](https://discord.com/developers/applications), puis un `.env` local qui pointe vers eux (voir [docs/INSTALLATION.md](docs/INSTALLATION.md#5-remplir-la-configuration)). Donne-toi le rôle choisi pour `ROLE_STAFF_ID`, sinon les commandes staff te seront refusées.

Les slash commands sont synchronisées sur le serveur `DISCORD_GUILD_ID` à chaque démarrage : une nouvelle commande apparaît tout de suite.

## Les règles du projet

### Les couches

```text
cogs/      Discord : commandes, boutons, événements. Fins : ils traduisent et délèguent.
  ↓
views/     Messages et composants Discord (embeds, boutons, modals). Aucune règle métier.
  ↓
services/  Règles métier. Testées sans réseau.
  ↓
providers/ APIs externes (HTTP avec timeout). Normalisent les réponses.
database.py  Accès SQLite.
```

`bot.py` ne fait que brancher les pièces. Si tu écris un `if` qui décide d'une règle (« un membre ne peut avoir qu'un vocal »), il va dans un service, pas dans un cog. Le détail de qui importe quoi est dans [ARCHITECTURE.md](ARCHITECTURE.md#les-couches).

### Le code

| Règle | Pourquoi |
|---|---|
| **Zéro commentaire en ligne** | Le nom des fonctions et des variables doit suffire. Si un commentaire semble nécessaire, renomme |
| **Docstring d'une ligne sur le public uniquement** | Ce que fait la fonction et pourquoi, jamais comment. Pas de docstring sur les fonctions `_privées` |
| **Type hints partout** | Le code se lit sans deviner les types |
| **Aucune valeur magique** | Toute limite (`MAX_USER_LIMIT`, `USER_COOLDOWN`…) est une constante nommée en haut du module |
| **Aucun ID Discord en dur** | Tout vient de `Settings` (`src/mingati/config.py`) ; les emojis sont retrouvés par leur nom |
| **Erreurs pour l'utilisateur : `UserFacingError`** | Son message est affiché tel quel, en éphémère. Toute autre exception est loguée et l'utilisateur reçoit un message générique (`src/mingati/interactions.py`) |
| **Jamais de code bloquant** | Tout est `async` ; tout appel HTTP passe par `providers/http.py` (timeout 20 s, nouvelles tentatives sur 5xx). Seule exception : `mcstatus` pour Minecraft, qui a son propre timeout |
| **Répondre en moins de 3 s** | Une commande qui attend le réseau appelle d'abord `interaction.response.defer(...)`, sinon Discord l'annule |
| **Moindre privilège** | Une nouvelle permission ou un nouvel intent se justifie dans la doc, et une option qui demande un intent privilégié est désactivée par défaut |
| **Pas d'exception avalée en silence** | Un `except` logue ou relève, toujours |

Ruff (lint et format, lignes de 100 caractères) doit passer sans avertissement.

## Recettes

Chaque recette liste les fichiers à toucher et le test qui prouve que ça marche.

### Ajouter une slash command

1. Crée `src/mingati/cogs/ma_feature.py` avec un cog et une fonction `setup` :

   ```python
   from __future__ import annotations

   import discord
   from discord import app_commands
   from discord.ext import commands

   from mingati.bot import MingatiBot


   class MaFeature(commands.Cog):
       def __init__(self, bot: MingatiBot) -> None:
           self.bot = bot

       @app_commands.command(name="salut", description="Dit bonjour")
       @app_commands.guild_only()
       async def salut(self, interaction: discord.Interaction) -> None:
           await interaction.response.send_message(f"Salut {interaction.user.mention} !")


   async def setup(bot: MingatiBot) -> None:
       await bot.add_cog(MaFeature(bot))
   ```

2. Ajoute `"mingati.cogs.ma_feature"` au tuple `EXTENSIONS` de `src/mingati/bot.py`.
3. Ajoute la commande au dictionnaire attendu dans `test_cogs_register_expected_commands_and_persistent_views` (`tests/test_bot.py`). Ce test échoue tant que la commande n'est pas enregistrée.
4. Si la commande est réservée au staff, ajoute `@staff_only()` (`src/mingati/utils/permissions.py`).
5. Si elle contient une règle métier, mets-la dans un service et teste-la dans `tests/`.
6. Ajoute-la au tableau des commandes de [docs/INSTALLATION.md](docs/INSTALLATION.md#8-les-commandes).

### Ajouter des boutons qui survivent à un redémarrage

1. Crée une vue dans `views/` qui hérite de `MingatiView`, avec `super().__init__(timeout=None)` et un `custom_id` fixe par bouton : `mingati:ma_feature:action`.
2. Enregistre-la dans le `cog_load` du cog : `self.bot.add_view(self.view)`.
3. Retrouve l'état depuis l'interaction (le salon, ou l'ID du message enregistré en base), jamais depuis un attribut de la vue : après un redémarrage, la vue est neuve.
4. Mets à jour le nombre de vues persistantes attendu dans `test_cogs_register_expected_commands_and_persistent_views`.

Ne renomme jamais un `custom_id` déjà publié : les boutons des messages existants cesseraient de répondre.

### Faire réagir un cog à ce que fait un autre

Les cogs ne s'importent pas entre eux. Pour prévenir un autre cog, émets un événement interne :

```python
self.bot.dispatch("voice_room_created", room)
```

discord.py appelle alors chaque listener nommé `on_voice_room_created`, dans n'importe quel cog :

```python
@commands.Cog.listener()
async def on_voice_room_created(self, room: VoiceRoom) -> None:
    await self.post_panel(room)
```

Teste les deux bouts : l'émission et l'existence du listener (modèle : `tests/test_gaming_cog.py`).

### Ajouter une tâche de fond

```python
@tasks.loop(minutes=10)
async def ma_tache(self) -> None:
    try:
        await self.service.faire_le_travail()
    except Exception:
        log.exception("Ma tâche a échoué, nouvel essai au prochain passage")


@ma_tache.before_loop
async def before_ma_tache(self) -> None:
    await self.bot.wait_until_ready()
```

Démarre-la dans `cog_load` (`self.ma_tache.start()`) et arrête-la dans `cog_unload` (`self.ma_tache.cancel()`). Le `try/except` est obligatoire : une exception non attrapée arrête la boucle pour de bon, jusqu'au prochain redémarrage. Ajoute la tâche à `test_background_loops_survive_a_failing_run` (`tests/test_bot.py`).

### Ajouter une table (migration)

1. Crée `src/mingati/migrations/NNNN_description.sql` avec le numéro suivant, sans trou (`0006_…` après `0005_…`). La description ne contient que des minuscules, des chiffres et `_` : un autre nom bloque le démarrage avec un message clair.
2. Écris uniquement du SQL ; la migration s'exécute dans une transaction au démarrage, et la version est suivie par `PRAGMA user_version`.
3. Ne modifie **jamais** une migration déjà publiée : ajoute-en une nouvelle. Il n'y a pas de retour arrière.
4. `test_every_packaged_migration_is_applied` (`tests/test_database.py`) vérifie que toutes les migrations s'appliquent.
5. Lis et écris la table depuis un service (modèle : `VoiceRoomStore` dans `services/voice_rooms.py`), et ajoute la table au tableau de [ARCHITECTURE.md](ARCHITECTURE.md#base-de-données).

### Ajouter un réglage

1. Un champ dans `Settings` (`src/mingati/config.py`), avec une valeur par défaut si le réglage est facultatif. Un secret est un `SecretStr`.
2. La ligne dans `.env.example` et dans le tableau de [docs/INSTALLATION.md](docs/INSTALLATION.md#5-remplir-la-configuration).
3. Attention : une variable mal orthographiée dans `.env` est ignorée sans erreur (`extra="ignore"`). Le champ garde alors sa valeur par défaut.

### Ajouter une source de jeux gratuits

1. Crée `src/mingati/providers/games/ma_boutique.py` :
   - une fonction **pure** `parse_ma_boutique(payload) -> list[FreeGame]`, qui lève `ProviderError` si la réponse n'a pas la forme attendue (elle peut aussi recevoir `now` pour écarter les offres terminées) ;
   - une classe avec `name`, `label`, `__init__(self, country: str)` et `async def fetch(self, http) -> list[FreeGame]`, qui appelle `fetch_json` puis le parseur.
2. Ajoute-la à `default_game_providers(country)` (`src/mingati/providers/games/__init__.py`).
3. Ajoute son style (nom affiché, couleur, nom de l'emoji) dans `PLATFORMS` (`src/mingati/views/free_games.py`), et l'emoji du même nom dans le Developer Portal.
4. Enregistre une **vraie réponse** de l'API, réduite à quelques éléments, dans `tests/data/`, et teste le parseur dessus (modèle : `tests/test_game_providers.py`).

La déduplication, la validation et la publication (avec reprise en cas d'échec d'envoi) sont gérées par `FreeGameService` : rien à refaire.

### Ajouter un jeu à `/server status`

1. Crée `src/mingati/providers/servers/mon_jeu.py` : une classe avec `kind`, `label`, `default_port` et `async def status(self, address) -> ServerStatus`. Un serveur injoignable renvoie `OFFLINE`, il ne lève pas d'erreur.
2. Ajoute-la à `default_server_providers()` (`src/mingati/providers/servers/__init__.py`). Elle apparaît automatiquement dans l'autocomplétion de `/server add`.
3. Teste le cas injoignable (modèle : `test_unreachable_minecraft_server_is_offline` dans `tests/test_servers.py`).

### Ajouter un fournisseur IA

Si le fournisseur parle le format OpenAI *chat completions* :

1. `src/mingati/config.py` : ajoute la valeur au `Literal` de `llm_provider` et un champ `mon_fournisseur_api_key: SecretStr | None = None`.
2. `src/mingati/providers/ai/__init__.py` : ajoute son URL à `BASE_URLS` et sa clé au dictionnaire de `create_ai_provider`.
3. `.env.example` et la doc : la nouvelle variable.
4. Complète `test_ai_provider_follows_llm_provider_setting` (`tests/test_billy.py`).

### Ajouter une option désactivable

Pour une fonction qui demande un intent privilégié (modèle : la présence, `PRESENCE_ENABLED`) :

1. Un booléen `False` par défaut dans `Settings`.
2. L'intent correspondant dans `build_intents(settings)` (`src/mingati/bot.py`), activé seulement si l'option l'est.
3. Le cog n'est ajouté (ou le listener enregistré) que si l'option est active.
4. Un test par état : intents (`tests/test_bot.py`) et commande présente ou absente (`tests/test_presence.py`).
5. La doc : tableau des intents et des options dans [docs/INSTALLATION.md](docs/INSTALLATION.md).

### Retirer une fonctionnalité

1. Supprime ses fichiers (`cogs/`, `services/`, `views/`, `providers/`, `tests/`) et sa ligne dans `EXTENSIONS`.
2. Retire ses services de `MingatiBot.__init__`, ses réglages de `Settings` et de `.env.example`, ses commandes du test `test_bot.py`.
3. `rg -i nom_de_la_feature` ne doit plus rien trouver, docs comprises.
4. Une table devenue inutile se supprime par une **nouvelle** migration (`DROP TABLE`), jamais en effaçant l'ancienne.

## Tests

Les tests n'appellent jamais Discord ni Internet.

| Outil | Où | Usage |
|---|---|---|
| Fixtures `database` et `open_database` | `tests/conftest.py` | Une vraie base SQLite temporaire, migrée, toujours fermée en fin de test |
| Doublures Discord (`FakeGuild`, `FakeMember`, `FakeVoiceChannel`…) | `tests/fakes.py` | Simulent juste ce que les services utilisent, et enregistrent ce qui a été fait (`sent`, salons créés ou supprimés) |
| Un vrai `MingatiBot` sans connexion | `tests/test_voice_cog.py`, `tests/test_gaming_cog.py` | Tester un cog entier : `async with bot:` prépare le bot sans se connecter à Discord, puis le test construit le cog et appelle ses méthodes |
| Réponses d'API figées | `tests/data/` | Vraies réponses Epic, Steam, GOG, réduites |
| Isolation de l'environnement | `tests/conftest.py` | Toute variable de `Settings` présente sur ta machine est effacée pendant les tests |

Principes :

- **Un bug corrigé = un test qui échouait avant la correction.** Vérifie-le en retirant la correction : le test doit échouer.
- Les tirages aléatoires prennent un `random.Random` en paramètre, pour des tests déterministes (`services/fun.py`).
- L'heure courante est passée en paramètre (`now`) plutôt que lue dans le service.
- Un nom de test dit le comportement attendu, en anglais : `test_room_left_empty_is_deleted`.

## Mesurer la qualité

`scripts/quality.sh` mesure trois choses avec les outils de Robert C. Martin (licence 0BSD). Il produit des rapports et ne modifie rien.

| Commande | Mesure | Lecture |
|---|---|---|
| `scripts/quality.sh doublons` | code dupliqué (dryer) | une paire signalée est une piste, pas une preuve |
| `scripts/quality.sh crap` | score CRAP par fonction : complexité² × (1 − couverture)³ + complexité (crapper) | au-dessus de 30 : fonction complexe et peu testée |
| `scripts/quality.sh mutation src/mingati/services/fichier.py` | modifie le code un peu partout et vérifie qu'un test échoue à chaque fois (mutator) | un « survivant » est une modification qu'aucun test ne détecte : ajoute un test ou explique pourquoi elle est sans effet |

Quand : `mutation` sur les fichiers de logique métier que tu viens de changer ; `doublons` et `crap` avant une version.

Installation, une fois, hors du dépôt (le script vérifie que chaque outil est au commit attendu) :

```bash
mkdir -p ~/Developer/tools/unclebob && cd ~/Developer/tools/unclebob
git clone https://github.com/unclebob/dryer.git && git -C dryer checkout 66ff6d21a42c04afcad89c78a80066176d1294b0
git clone https://github.com/unclebob/crapper.git && git -C crapper checkout 6fd92c4c9bcc56efb64a2f8743d5a2993bcfd42d
git clone https://github.com/unclebob/mutator.git && git -C mutator checkout a5a0cb803b66e0cdb8bf471b3b08af701d424a41
```

Chaque outil crée son environnement Python au premier lancement. Ailleurs que dans `~/Developer/tools/unclebob` : `QUALITY_TOOLS=/chemin scripts/quality.sh`. Les rapports (`.coverage`, `target/`, `.metrics/`) sont ignorés par git.

## Du code à la production

| Branche | Rôle |
|---|---|
| `main` | Ce qui tourne en production |
| `dev` | Intégration : tout passe par là avant `main` |
| `feat/…`, `fix/…` | Ton travail, partant de `dev` |

Messages de commit au format [Conventional Commits](https://www.conventionalcommits.org/fr/) : `feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`, `ci:`. Un commit = un changement logique ; plusieurs petits commits valent mieux qu'un gros.

Le chemin complet d'une modification :

```text
1. git switch dev && git pull                 partir de dev à jour
2. git switch -c fix/mon-correctif            une branche par sujet
3. code + test, puis les trois vérifications :
     uv run ruff check . && uv run ruff format --check . && uv run pytest
4. git push -u origin fix/mon-correctif       puis pull request vers dev
5. CI verte → fusion dans dev
6. pull request dev → main, CI verte → fusion dans main
7. sur le Pi : mise à jour (docs/INSTALLATION.md, section 9)
```

Avant d'ouvrir une pull request :

- [ ] Les trois vérifications passent
- [ ] Les nouvelles règles ont des tests
- [ ] La doc est à jour (README, INSTALLATION, ARCHITECTURE, CONTRIBUTING, `.env.example`)
- [ ] Aucun secret dans le code ni dans les commits

**Si la CI échoue** : ouvre l'onglet *Actions* du dépôt, clique sur l'étape en rouge et relance la même commande en local. `uv sync --locked` en échec veut dire que `uv.lock` n'a pas été commité après un changement de dépendance.

**Dependabot** (`.github/dependabot.yml`) ouvre chaque mois des pull requests vers `dev` qui mettent à jour les dépendances Python (`uv.lock`), les actions de la CI et l'image de base `python:3.15-slim` du `Dockerfile`. Cette image est épinglée par empreinte (`@sha256:…`) : chaque construction utilise exactement la même, et Dependabot y apporte les correctifs de sécurité sans changer de version de Python. Si la CI est verte, ces pull requests se fusionnent comme les autres.

**Changer de version de Python** se fait à la main, une fois par an environ (une nouvelle version sort chaque octobre) :

1. Vérifie que chaque dépendance compilée (`aiohttp`, `pydantic-core`, `yarl`…) publie des wheels pour la nouvelle version, sur Linux `x86_64` et `aarch64` (le Pi) : la page « Download files » de chaque paquet sur PyPI.
2. Change la version dans `pyproject.toml` (`requires-python` et `target-version` de ruff) et dans les deux lignes `FROM` du `Dockerfile`, avec l'empreinte de la nouvelle image (`docker buildx imagetools inspect python:3.X-slim`).
3. Lance `uv lock --upgrade`, puis `uv run ruff check --fix .` et les tests.
4. Mets à jour la version citée dans le README et dans ce fichier.

**Version** : `/bot status` affiche la `version` de `pyproject.toml`. Pour une nouvelle version, change-la (`fix` → 2.0.1, `feat` → 2.1.0, changement incompatible → 3.0.0), lance `uv lock`, et commite les deux fichiers avant la pull request vers `main`.
