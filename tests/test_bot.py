import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import discord
import pytest
from discord import app_commands
from discord.ext import commands

from mingati.bot import EXTENSIONS, MingatiBot, build_intents
from mingati.config import Settings
from mingati.database import Database
from mingati.errors import UserFacingError
from mingati.interactions import describe_error
from mingati.utils.logging import LastErrorHandler
from mingati.utils.permissions import has_any_role

from fakes import http_error


def test_intents_are_least_privilege_by_default() -> None:
    intents = build_intents(Settings(discord_token="t", discord_guild_id=1))

    assert intents.guilds and intents.voice_states
    assert not intents.guild_messages
    assert not intents.message_content
    assert not intents.members
    assert not intents.presences


def test_optional_features_opt_in_to_their_intent_only() -> None:
    settings = Settings(
        discord_token="t", discord_guild_id=1, billy_mentions_enabled=True, welcome_enabled=True
    )

    intents = build_intents(settings)

    assert intents.guild_messages and intents.members
    assert not intents.message_content
    assert not intents.presences


def test_user_facing_error_message_is_forwarded() -> None:
    command = SimpleNamespace(name="vocal")
    error = app_commands.CommandInvokeError(
        command, UserFacingError("Ce salon ne t'appartient pas.")
    )

    assert describe_error(error) == "Ce salon ne t'appartient pas."


def test_missing_role_is_explained() -> None:
    assert (
        describe_error(app_commands.MissingAnyRole([1])) == "Cette commande est réservée au staff."
    )


def test_unexpected_error_has_no_user_message() -> None:
    assert describe_error(app_commands.AppCommandError("bug")) is None


@pytest.mark.parametrize(
    ("roles", "allowed", "expected"),
    [({1, 2}, frozenset({2}), True), ({1}, frozenset({2}), False), ({1}, frozenset(), False)],
)
def test_has_any_role(roles: set[int], allowed: frozenset[int], expected: bool) -> None:
    assert has_any_role(roles, allowed) is expected


async def test_cogs_register_expected_commands_and_persistent_views(tmp_path: Path) -> None:
    settings = Settings(discord_token="t", discord_guild_id=1)
    bot = MingatiBot(settings, Database(tmp_path / "db.sqlite"), LastErrorHandler())

    async with bot:
        for extension in EXTENSIONS:
            await bot.load_extension(extension)

        commands = {
            command.name: sorted(sub.name for sub in getattr(command, "commands", []))
            for command in bot.tree.get_commands()
        }
        assert commands == {
            "bot": ["status"],
            "vocal": ["close", "invite", "limit", "lock", "rename", "transfer", "unlock"],
            "jouer": [],
            "freegames": ["refresh", "status"],
            "billy": [],
            "blague": [],
            "mingati": [],
            "dé": [],
            "coinflip": [],
            "8ball": [],
            "roulette": [],
            "random-game": [],
            "game-night": [],
            "server": ["add", "remove", "status"],
            "watch": [],
        }
        assert len(bot.persistent_views) == 3
        assert all(view.is_persistent() for view in bot.persistent_views)


@pytest.mark.parametrize(
    ("cog_name", "loop_name", "failing_job"),
    [
        ("FreeGames", "refresh_loop", lambda cog: (cog, "_refresh")),
        ("Voice", "sweep_unused_rooms", lambda cog: (cog.service, "sweep_unused")),
        ("Gaming", "expire_sessions", lambda cog: (cog.sessions, "expire")),
    ],
)
async def test_background_loops_survive_a_failing_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    cog_name: str,
    loop_name: str,
    failing_job: Callable[[commands.Cog], tuple[object, str]],
) -> None:
    async def disk_full(*args: object) -> None:
        raise sqlite3.OperationalError("database or disk is full")

    settings = Settings(discord_token="t", discord_guild_id=1)
    bot = MingatiBot(settings, Database(tmp_path / "db.sqlite"), LastErrorHandler())
    async with bot:
        for extension in EXTENSIONS:
            await bot.load_extension(extension)
        cog = bot.get_cog(cog_name)
        monkeypatch.setattr(*failing_job(cog), disk_full)
        monkeypatch.setattr(bot, "get_guild", lambda guild_id: SimpleNamespace(id=guild_id))

        await getattr(cog, loop_name)()

    assert any(record.levelno == logging.ERROR for record in caplog.records)


async def test_bot_emojis_are_loaded_by_name_once(tmp_path: Path) -> None:
    bot = MingatiBot(
        Settings(discord_token="t", discord_guild_id=1),
        Database(tmp_path / "db.sqlite"),
        LastErrorHandler(),
    )
    steam = SimpleNamespace(name="steam")

    async def application_emojis() -> list[SimpleNamespace]:
        return [steam]

    bot.fetch_application_emojis = application_emojis
    await bot.load_app_emojis()

    assert bot.app_emojis == {"steam": steam}


async def test_unreachable_bot_emojis_fall_back_to_unicode(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    bot = MingatiBot(
        Settings(discord_token="t", discord_guild_id=1),
        Database(tmp_path / "db.sqlite"),
        LastErrorHandler(),
    )

    async def discord_down() -> None:
        raise http_error(discord.DiscordServerError, 503)

    bot.fetch_application_emojis = discord_down
    await bot.load_app_emojis()

    assert bot.app_emojis == {}
    assert any(record.exc_info for record in caplog.records)


async def test_mentions_are_never_parsed_as_text_commands(tmp_path: Path) -> None:
    bot = MingatiBot(
        Settings(discord_token="t", discord_guild_id=1, billy_mentions_enabled=True),
        Database(tmp_path / "db.sqlite"),
        LastErrorHandler(),
    )
    processed: list[object] = []

    async def record(message: object) -> None:
        processed.append(message)

    bot.process_commands = record
    await bot.on_message(SimpleNamespace(content="<@1> salut ça va"))

    assert processed == []


async def test_billy_mention_listener_still_receives_messages(tmp_path: Path) -> None:
    settings = Settings(discord_token="t", discord_guild_id=1, billy_mentions_enabled=True)
    bot = MingatiBot(settings, Database(tmp_path / "db.sqlite"), LastErrorHandler())
    async with bot:
        for extension in EXTENSIONS:
            await bot.load_extension(extension)

        listeners = [listener.__name__ for listener in bot.extra_events.get("on_message", [])]
        assert "on_mention" in listeners
