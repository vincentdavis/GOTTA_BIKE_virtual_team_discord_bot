"""`/lets_race`: what is sent to the platform, and who sees the answer."""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import httpx

from src.cogs.audio_channel import AudioChannel
from src.cogs.lets_race import LetsRace

GUILD, CHANNEL, THREAD, RIDER, VOICE = 1, 555, 1234, 42, 888
READY = {"status": "ready", "message": "Let's race!"}
REFUSED = {"status": "refused", "message": "Not a race thread"}


def _channel(kind: type, name: str, **extra) -> MagicMock:
    """Build a Discord channel.

    Args:
        kind: Its discord.py class.
        name: Its name.
        extra: Other attributes.

    Returns:
        The channel.

    """
    channel = MagicMock(spec=kind)
    # Set afterwards: `name` and `parent` mean something else to MagicMock itself.
    for key, value in {"name": name, **extra}.items():
        setattr(channel, key, value)
    return channel


class LetsRaceTest(unittest.IsolatedAsyncioTestCase):
    """Runs the cog against a fake platform that records each request."""

    def setUp(self):
        """Build the cog and the fake platform."""
        self.requests: list[httpx.Request] = []
        self.answers: list[httpx.Response | Exception] = []
        self.cog = LetsRace(SimpleNamespace())
        self.cog.api_url, self.cog.api_key, self.cog._env_team_member_role_id = "https://site.test/api/dbot", "key", ""
        client = httpx.AsyncClient
        transport = httpx.MockTransport(self.handle)
        patcher = patch("src.cogs.lets_race.httpx.AsyncClient", lambda: client(transport=transport))
        patcher.start()
        self.addCleanup(patcher.stop)

    def handle(self, request: httpx.Request) -> httpx.Response:
        """Record a request and give the next answer.

        Args:
            request: The bot's request.

        Returns:
            The next prepared answer; an exception is raised instead.

        """
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def context(self, *, voices=("Squad-A1 Voice",), roles=(), in_thread=True) -> MagicMock:
        """Build the context of a command run in a thread of #squad-a1, or in the channel itself.

        Args:
            voices: The server's voice channels, by name.
            roles: The rider's role ids.
            in_thread: False for the channel itself.

        Returns:
            The context. `ctx.calls` lists what was sent to Discord, in order.

        """
        author = MagicMock(spec=discord.Member, id=RIDER, roles=[SimpleNamespace(id=role) for role in roles])
        channels = [_channel(discord.VoiceChannel, name, id=VOICE, mention=f"<#{VOICE}>") for name in voices]
        ctx = MagicMock(author=author, guild=SimpleNamespace(id=GUILD, voice_channels=channels))
        ctx.channel = _channel(discord.TextChannel, "squad-a1", id=CHANNEL)
        if in_thread:
            ctx.channel = _channel(discord.Thread, "Race 1 Dec 30", id=THREAD, parent=ctx.channel, parent_id=CHANNEL)
        ctx.channel_id = ctx.channel.id
        ctx.calls = MagicMock()
        for name in ("defer", "delete", "respond"):
            mock = AsyncMock()
            setattr(ctx, name, mock)
            ctx.calls.attach_mock(mock, name)
        return ctx

    async def run_command(self, ctx: MagicMock) -> list[str]:
        """Run the slash command.

        Args:
            ctx: Its context.

        Returns:
            What was sent to Discord, by name, in order.

        """
        await self.cog.lets_race.callback(self.cog, ctx)
        return [call[0] for call in ctx.calls.mock_calls]

    async def test_the_race_is_posted_for_everybody_in_the_thread(self):
        """The thread is sent with its channel, and nobody is mentioned."""
        self.answers = [httpx.Response(200, json=READY)]
        ctx = self.context()
        self.assertEqual(await self.run_command(ctx), ["defer", "respond"])

        request = self.requests[0]
        self.assertEqual(request.url.path, "/api/dbot/lets_race")
        self.assertEqual(
            dict(request.url.params),
            {"channel_id": str(THREAD), "parent_channel_id": str(CHANNEL), "voice_channel_id": str(VOICE)},
        )
        self.assertEqual(request.headers["X-Discord-User-Id"], str(RIDER))
        ctx.defer.assert_awaited_once_with()
        self.assertEqual(ctx.respond.await_args.args, ("Let's race!",))
        self.assertNotIn("ephemeral", ctx.respond.await_args.kwargs)
        self.assertFalse(ctx.respond.await_args.kwargs["allowed_mentions"].everyone)

    async def test_a_channel_has_no_parent_to_send(self):
        """The platform tells a thread from a channel by the parent."""
        self.answers = [httpx.Response(200, json=READY)]
        await self.run_command(self.context(in_thread=False))
        self.assertEqual(
            dict(self.requests[0].url.params), {"channel_id": str(CHANNEL), "voice_channel_id": str(VOICE)}
        )

    async def test_no_voice_channel_is_sent_when_none_matches(self):
        """The platform then says it is not set, unless the squad has its own."""
        self.answers = [httpx.Response(200, json=READY)]
        await self.run_command(self.context(voices=("Lobby",)))
        self.assertNotIn("voice_channel_id", self.requests[0].url.params)

    async def test_what_went_wrong_is_private(self):
        """The public "thinking..." is removed first, or the reply would be public like it."""
        self.answers = [
            httpx.Response(200, json=REFUSED),
            httpx.Response(500, text="secret"),
            httpx.ReadTimeout("slow"),
        ]
        for expected in ("Not a race thread", "status 500", "didn't answer"):
            ctx = self.context()
            self.assertEqual(await self.run_command(ctx), ["defer", "delete", "respond"])
            self.assertIn(expected, ctx.respond.await_args.args[0])
            self.assertTrue(ctx.respond.await_args.kwargs["ephemeral"])

    async def test_only_team_members_may_run_it(self):
        """Without the Team Member role nothing is sent to the platform."""
        self.cog._env_team_member_role_id = "31"
        ctx = self.context(roles=(30,))
        self.assertEqual(await self.run_command(ctx), ["respond"])
        self.assertEqual(self.requests, [])
        self.assertTrue(ctx.respond.await_args.kwargs["ephemeral"])

    async def test_audio_channel_still_finds_the_same_voice_channel(self):
        """`/audio_channel` shares the match by name."""
        cog = AudioChannel(SimpleNamespace())
        ctx = self.context()
        await cog.audio_channel.callback(cog, ctx, False)
        ctx.respond.assert_awaited_once_with(f"<#{VOICE}>", ephemeral=False)
        ctx = self.context(voices=("Lobby",))
        await cog.audio_channel.callback(cog, ctx, False)
        self.assertIn("No matching", ctx.respond.await_args.args[0])


if __name__ == "__main__":
    unittest.main()
