import logging
from types import SimpleNamespace

import pytest

from mingati.bot import MingatiBot
from mingati.cogs.voice import Voice
from mingati.config import Settings
from mingati.database import Database
from mingati.utils.logging import LastErrorHandler

from fakes import FakeGuild, FakeVoiceChannel


def state(channel: FakeVoiceChannel | None) -> SimpleNamespace:
    return SimpleNamespace(channel=channel)


@pytest.fixture
def guild() -> FakeGuild:
    return FakeGuild()


@pytest.fixture
def trigger(guild: FakeGuild) -> FakeVoiceChannel:
    return guild.add_voice_channel("CRÉER UN VOCAL")


@pytest.fixture
async def cog(database: Database, guild: FakeGuild, trigger: FakeVoiceChannel):
    settings = Settings(
        discord_token="t", discord_guild_id=guild.id, channel_create_voice_general_id=trigger.id
    )
    bot = MingatiBot(settings, database, LastErrorHandler())
    bot.get_channel = guild.get_channel
    async with bot:
        yield Voice(bot)


async def join_trigger(cog: Voice, guild: FakeGuild, trigger: FakeVoiceChannel):
    member = guild.add_member("Alice")
    member.connect_to(trigger)
    await cog.on_voice_state_update(member, state(None), state(trigger))
    return member


async def test_joining_the_trigger_moves_the_member_into_a_room_with_its_panel(
    cog, guild, trigger
) -> None:
    member = await join_trigger(cog, guild, trigger)

    room_channel = guild.created[0]
    room = await cog.service.store.get(room_channel.id)
    assert member.voice.channel is room_channel
    assert room_channel.sent[0]["content"] == member.mention
    assert room.panel_message_id is not None


async def test_room_left_empty_is_deleted(cog, guild, trigger) -> None:
    member = await join_trigger(cog, guild, trigger)
    room_channel = guild.created[0]

    member.connect_to(None)
    await cog.on_voice_state_update(member, state(room_channel), state(None))

    assert room_channel.deleted
    assert await cog.service.store.get(room_channel.id) is None


async def test_voice_events_from_another_server_are_ignored(cog, guild, trigger) -> None:
    stranger = FakeGuild().add_member("Eve")
    stranger.connect_to(trigger)

    await cog.on_voice_state_update(stranger, state(None), state(trigger))

    assert guild.created == []


async def test_mute_or_deafen_in_the_trigger_creates_nothing(cog, guild, trigger) -> None:
    member = guild.add_member("Alice")
    member.connect_to(trigger)

    await cog.on_voice_state_update(member, state(trigger), state(trigger))

    assert guild.created == []


async def test_room_still_works_when_discord_refuses_its_panel(
    cog, guild, trigger, caplog: pytest.LogCaptureFixture
) -> None:
    create_voice_channel = guild.create_voice_channel

    async def create_without_send(*args, **kwargs) -> FakeVoiceChannel:
        channel = await create_voice_channel(*args, **kwargs)
        channel.fail_send = True
        return channel

    guild.create_voice_channel = create_without_send
    member = await join_trigger(cog, guild, trigger)

    room_channel = guild.created[0]
    room = await cog.service.store.get(room_channel.id)
    assert member.voice.channel is room_channel
    assert room.panel_message_id is None
    assert any(record.levelno == logging.WARNING for record in caplog.records)
