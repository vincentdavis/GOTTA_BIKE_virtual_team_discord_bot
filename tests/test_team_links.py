"""`/team_links` answers with a plain link: nothing in it signs anybody in."""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord

from src.cogs.team_links import DEFAULT_TEAM_LINKS_URL, TeamLinks

TEAM_ROLE = 11


class TeamLinksTest(unittest.IsolatedAsyncioTestCase):
    """Runs the command and reads what it answers."""

    def setUp(self):
        """Build the cog with a team member role set."""
        self.cog = TeamLinks(SimpleNamespace())
        self.cog._env_team_member_role_id = str(TEAM_ROLE)

    async def answer(self, *, roles=(TEAM_ROLE,), guild=True) -> tuple[str, bool]:
        """Run the command.

        Args:
            roles: The caller's role ids.
            guild: Whether it was run in a server rather than a DM.

        Returns:
            The answer's text, and whether only the caller sees it.

        """
        author = MagicMock(spec=discord.Member, id=42, roles=[SimpleNamespace(id=role) for role in roles])
        ctx = MagicMock(author=author, guild=SimpleNamespace(id=1) if guild else None, respond=AsyncMock())
        await self.cog.team_links.callback(self.cog, ctx)
        ctx.respond.assert_awaited_once()
        call = ctx.respond.await_args
        text = call.kwargs["embed"].description if "embed" in call.kwargs else call.args[0]
        return text, call.kwargs["ephemeral"]

    async def test_a_team_member_gets_the_pages_own_address(self):
        """The same address for everybody, with nothing personal in it."""
        self.assertEqual(await self.answer(), (f"[Open the Team Links page]({DEFAULT_TEAM_LINKS_URL})", True))

    async def test_someone_without_the_role_is_told_so(self):
        """The page would refuse them too; this says why."""
        text, private = await self.answer(roles=())
        self.assertIn("Team Member role", text)
        self.assertTrue(private)

    async def test_it_only_works_in_a_server(self):
        """A DM has no roles to check."""
        text, _ = await self.answer(guild=False)
        self.assertIn("only be used in a server", text)


if __name__ == "__main__":
    unittest.main()
