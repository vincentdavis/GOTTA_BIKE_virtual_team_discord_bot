"""Team links cog: links to the app's Team Links page."""

import os

import discord
import logfire
from discord.ext import commands

DEFAULT_TEAM_LINKS_URL = "https://app.coalitionracing.com/team/links/"


class TeamLinks(commands.Cog):
    """Cog for pointing team members at the app's Team Links page."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        # A plain link, so no API round-trip: the page is behind the app's own login. The bot
        # must never hand out a link that signs somebody in -- see connect_zwift.py for the
        # same approach.
        self.team_links_url = os.getenv("APP_TEAM_LINKS_URL", DEFAULT_TEAM_LINKS_URL)
        # Fallback to env var, but prefer server_config at runtime
        self._env_team_member_role_id = os.getenv("TEAM_MEMBER_ROLE_ID", "")

    @property
    def team_member_role_id(self) -> str:
        """Get team member role ID from server config or env fallback."""
        if hasattr(self.bot, "server_config") and self.bot.server_config.team_member_role_id:
            return self.bot.server_config.team_member_role_id
        return self._env_team_member_role_id

    def _has_team_member_role(self, member: discord.Member) -> bool:
        """Check if member has the team_member role.

        Args:
            member: The Discord member to check.

        Returns:
            True if member has the role or no role is configured.

        """
        if not self.team_member_role_id:
            return True
        return any(str(role.id) == self.team_member_role_id for role in member.roles)

    @discord.slash_command(name="team_links", description="Get a link to the team links page")
    async def team_links(self, ctx: discord.ApplicationContext):
        """Reply with a link to the app's Team Links page."""
        member = ctx.author

        if not ctx.guild or not isinstance(member, discord.Member):
            await ctx.respond("This command can only be used in a server.", ephemeral=True)
            return

        if not self._has_team_member_role(member):
            await ctx.respond("You need the Team Member role to use this command.", ephemeral=True)
            return

        embed = discord.Embed(
            title="Team Links",
            description=f"[Open the Team Links page]({self.team_links_url})",
            color=discord.Color.blue(),
        )
        embed.set_footer(text="You may be asked to sign in to the team app first.")

        logfire.info("Team links requested", discord_user_id=str(member.id), guild_id=str(ctx.guild.id))
        await ctx.respond(embed=embed, ephemeral=True)

    async def cog_command_error(self, ctx: discord.ApplicationContext, error: Exception):
        """Handle errors for commands in this cog."""
        if isinstance(error, commands.CheckFailure):
            await ctx.respond("You don't have permission to use this command.", ephemeral=True)
        else:
            logfire.error(
                "Command error in TeamLinks cog",
                error=str(error),
                command=ctx.command.name if ctx.command else "unknown",
            )
            raise error


def setup(bot: commands.Bot):
    """Load the TeamLinks cog."""
    bot.add_cog(TeamLinks(bot))
