from types import SimpleNamespace

import discord
import pytest

from mingati.bot import MingatiBot
from mingati.cogs import gaming
from mingati.cogs.gaming import Gaming
from mingati.cogs.voice import Voice
from mingati.config import Settings
from mingati.database import Database
from mingati.services.session_voice import SessionVoice
from mingati.services.voice_rooms import VoiceRoom
from mingati.utils.logging import LastErrorHandler


class MemberDouble:
    id = 1

    @property
    def __class__(self) -> type:
        return discord.Member


async def ignore(*args: object, **kwargs: object) -> None:
    return None


@pytest.mark.parametrize(("already_open", "dispatched"), [(False, True), (True, False)])
async def test_new_session_room_is_handed_to_the_voice_cog_for_its_panel(
    database: Database, monkeypatch: pytest.MonkeyPatch, already_open: bool, dispatched: bool
) -> None:
    bot = MingatiBot(Settings(discord_token="t", discord_guild_id=1), database, LastErrorHandler())
    session = SimpleNamespace(id=1, channel_id=2, message_id=None)
    room = VoiceRoom(10, 1, 1, 3)
    result = SessionVoice(session, room.channel_id, already_open, None if already_open else room)

    async def open_session_voice(*args: object) -> SessionVoice:
        return result

    async def session_of(interaction: object) -> SimpleNamespace:
        return session

    monkeypatch.setattr(gaming, "open_session_voice", open_session_voice)
    events: list[tuple[object, ...]] = []
    async with bot:
        monkeypatch.setattr(bot, "dispatch", lambda *event: events.append(event))
        cog = Gaming(bot)
        monkeypatch.setattr(cog, "_session_of", session_of)
        interaction = SimpleNamespace(
            user=MemberDouble(),
            response=SimpleNamespace(defer=ignore),
            followup=SimpleNamespace(send=ignore),
        )
        await cog.open_voice(interaction)
        listeners = {name for name, _ in Voice(bot).get_listeners()}

    assert (("voice_room_created", room) in events) is dispatched
    assert "on_voice_room_created" in listeners
