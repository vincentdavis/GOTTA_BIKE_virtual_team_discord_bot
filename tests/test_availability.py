"""`/availability` and its button: what is sent to the platform, and who sees the answer."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import httpx

from src.cogs.availability import CONFIRM_BUTTON_ID, Availability, ConfirmView, SquadPicker

GUILD, CHANNEL, RIDER, BOT, MESSAGE = 1, 555, 42, 99, 777
POSTED = {"status": "posted", "message": "Posted: link", "squads": []}
CHOOSE = {"status": "choose", "message": "Which squad?", "squads": [{"id": 7, "label": "A1"}, {"id": 8, "label": "B1"}]}


class AvailabilityTest(unittest.IsolatedAsyncioTestCase):
    """Runs the cog against a fake platform that records each request."""

    def setUp(self):
        """Build the cog and the fake platform."""
        self.requests: list[httpx.Request] = []
        self.answers: list[httpx.Response | Exception] = []
        self.cog = Availability(SimpleNamespace(user=SimpleNamespace(id=BOT)))
        self.cog.api_url, self.cog.api_key, self.cog._env_team_member_role_id = "https://site.test/api/dbot", "key", ""
        client = httpx.AsyncClient
        transport = httpx.MockTransport(self.handle)
        patcher = patch("src.cogs.availability.httpx.AsyncClient", lambda: client(transport=transport))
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

    def context(self, channel=None, roles=()) -> MagicMock:
        """Build a slash command's context.

        Args:
            channel: Where it was run; the squad's channel by default.
            roles: The rider's role ids.

        Returns:
            The context.

        """
        author = MagicMock(spec=discord.Member, id=RIDER, roles=[SimpleNamespace(id=role) for role in roles])
        ctx = MagicMock(author=author, channel_id=CHANNEL, guild=SimpleNamespace(id=GUILD))
        ctx.channel = channel or MagicMock(spec=discord.TextChannel, id=CHANNEL)
        ctx.defer, ctx.respond = AsyncMock(), AsyncMock()
        return ctx

    async def run_command(self, ctx: MagicMock) -> None:
        """Run the slash command.

        Args:
            ctx: Its context.

        """
        await self.cog.availability.callback(self.cog, ctx)

    async def test_the_command_passes_on_who_and_where_and_answers_privately(self):
        """Discord ids go as strings, and only the person who ran it sees the reply."""
        self.answers = [httpx.Response(200, json=POSTED)]
        ctx = self.context()
        await self.run_command(ctx)

        request = self.requests[0]
        self.assertEqual(str(request.url), "https://site.test/api/dbot/availability")
        self.assertEqual(
            json.loads(request.content), {"channel_id": str(CHANNEL), "bot_user_id": str(BOT), "squad_id": None}
        )
        self.assertEqual(request.headers["X-Discord-User-Id"], str(RIDER))
        self.assertEqual(request.headers["X-Guild-Id"], str(GUILD))
        ctx.defer.assert_awaited_once_with(ephemeral=True)
        ctx.respond.assert_awaited_once_with("Posted: link", ephemeral=True)

    async def test_a_thread_counts_as_its_channel(self):
        """The squad is found by its channel, which a thread only sits in."""
        self.answers = [httpx.Response(200, json=POSTED)]
        await self.run_command(self.context(channel=MagicMock(spec=discord.Thread, id=1234, parent_id=CHANNEL)))
        self.assertEqual(json.loads(self.requests[0].content)["channel_id"], str(CHANNEL))

    async def test_only_team_members_may_run_it(self):
        """Without the Team Member role nothing is sent to the platform."""
        self.cog._env_team_member_role_id = "31"
        ctx = self.context(roles=(30,))
        await self.run_command(ctx)
        self.assertEqual(self.requests, [])
        self.assertIn("Team Member role", ctx.respond.await_args.args[0])

    async def test_picking_a_squad_asks_the_platform_again(self):
        """With several squads to choose from, the pick is sent with the same channel."""
        self.answers = [httpx.Response(200, json=CHOOSE), httpx.Response(200, json=POSTED)]
        ctx = self.context()
        await self.run_command(ctx)
        picker = ctx.respond.await_args.kwargs["view"]
        self.assertIsInstance(picker, SquadPicker)
        self.assertEqual([option.label for option in picker.select.options], ["A1", "B1"])

        interaction = MagicMock(guild_id=GUILD, user=SimpleNamespace(id=RIDER))
        interaction.response.edit_message, interaction.edit_original_response = AsyncMock(), AsyncMock()
        with patch.object(discord.ui.Select, "values", ["8"]):
            await picker.picked(interaction)
        self.assertEqual(
            json.loads(self.requests[1].content), {"channel_id": str(CHANNEL), "bot_user_id": str(BOT), "squad_id": 8}
        )
        interaction.edit_original_response.assert_awaited_once_with(content="Posted: link")

    async def test_the_button_confirms_for_the_rider_who_pressed_it(self):
        """The press names the message, and the thanks are private."""
        self.answers = [httpx.Response(200, json={"status": "confirmed", "message": "Thanks", "squads": []})]
        view = ConfirmView(self.cog)
        interaction = MagicMock(guild_id=GUILD, user=SimpleNamespace(id=RIDER), message=SimpleNamespace(id=MESSAGE))
        interaction.response.defer, interaction.followup.send = AsyncMock(), AsyncMock()
        await view.children[0].callback(interaction)

        self.assertEqual(str(self.requests[0].url), "https://site.test/api/dbot/availability/confirm")
        self.assertEqual(json.loads(self.requests[0].content), {"message_id": str(MESSAGE)})
        self.assertEqual(self.requests[0].headers["X-Discord-User-Id"], str(RIDER))
        interaction.followup.send.assert_awaited_once_with("Thanks", ephemeral=True)

    async def test_the_button_outlives_a_restart(self):
        """A press is matched by the button's id alone, so the view must be persistent."""
        view = ConfirmView(self.cog)
        self.assertTrue(view.is_persistent())
        self.assertEqual(view.children[0].custom_id, CONFIRM_BUTTON_ID)

    async def test_the_view_is_registered_once(self):
        """Discord sends ready again after a reconnect."""
        self.cog.bot.add_view = MagicMock()
        await self.cog.on_ready()
        await self.cog.on_ready()
        self.assertEqual(self.cog.bot.add_view.call_count, 1)

    async def test_a_site_failure_is_explained(self):
        """Neither an error status nor a timeout leaves the rider without an answer."""
        self.answers = [httpx.Response(500, text="secret"), httpx.ReadTimeout("slow")]
        for expected in ("status 500", "didn't answer"):
            ctx = self.context()
            await self.run_command(ctx)
            self.assertIn(expected, ctx.respond.await_args.args[0])


if __name__ == "__main__":
    unittest.main()
