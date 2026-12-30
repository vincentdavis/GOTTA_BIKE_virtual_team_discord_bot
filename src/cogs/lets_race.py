"""Lets race cog: `/lets_race` posts a race's start, course and voice channel where it is run."""

import os

import discord
import httpx
import logfire
from discord.ext import commands

from src.cogs.audio_channel import companion_voice_channel


class LetsRace(commands.Cog):
    """Cog for calling a race's riders together in its thread, or in a race-series squad's channel."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.api_url = os.getenv("DBOT_API_URL", "http://localhost:8000/api/dbot")
        self.api_key = os.getenv("DBOT_AUTH_KEY", "")
        # Fallback to env var, but prefer server_config at runtime
        self._env_team_member_role_id = os.getenv("TEAM_MEMBER_ROLE_ID", "")

    @property
    def team_member_role_id(self) -> str:
        """The Team Member role ID, from server config or the env fallback."""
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

    async def _fetch_message(self, ctx: discord.ApplicationContext) -> tuple[bool, str]:
        """Ask the platform for the message about the race this thread or channel is for.

        Args:
            ctx: The command's context.

        Returns:
            Whether the message is for everybody, and the message. When it is not, it says
            what went wrong, for the person who ran the command.

        """
        headers = {
            "X-API-Key": self.api_key,
            "X-Guild-Id": str(ctx.guild.id),
            "X-Discord-User-Id": str(ctx.author.id),
        }
        params = {"channel_id": str(ctx.channel_id)}
        # A race-series squad is found by its channel, from any thread there.
        if isinstance(ctx.channel, discord.Thread) and ctx.channel.parent_id:
            params["parent_channel_id"] = str(ctx.channel.parent_id)
        # Used when the squad has no voice channel set on the site.
        voice = companion_voice_channel(ctx.guild, ctx.channel)
        if voice:
            params["voice_channel_id"] = str(voice.id)
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{self.api_url}/lets_race", headers=headers, params=params, timeout=10.0)
        except httpx.RequestError as e:
            logfire.error("Lets race request failed", channel_id=str(ctx.channel_id), error_type=type(e).__name__)
            return False, "The site didn't answer. Try again shortly."
        if response.status_code != 200:
            logfire.error("Lets race request refused", channel_id=str(ctx.channel_id), status_code=response.status_code)
            return False, f"Something went wrong on the site (status {response.status_code}). Try again shortly."
        answer = response.json()
        return answer["status"] == "ready", answer["message"]

    @discord.slash_command(name="lets_race", description="Post your race's start time, course and voice channel here")
    async def lets_race(self, ctx: discord.ApplicationContext):
        """Post the race's details where the command was run, for everybody there."""
        if not ctx.guild or not isinstance(ctx.author, discord.Member):
            await ctx.respond("This command can only be used in a server.", ephemeral=True)
            return
        if not self._has_team_member_role(ctx.author):
            await ctx.respond("You need the Team Member role to use this command.", ephemeral=True)
            return

        await ctx.defer()
        public, message = await self._fetch_message(ctx)
        if not public:
            # A reply to a public "thinking..." is public too, so that goes first.
            await ctx.delete()
            await ctx.respond(message, ephemeral=True)
            return
        await ctx.respond(message, allowed_mentions=discord.AllowedMentions.none())

    async def cog_command_error(self, ctx: discord.ApplicationContext, error: Exception):
        """Handle errors for commands in this cog."""
        if isinstance(error, commands.CheckFailure):
            await ctx.respond("You don't have permission to use this command.", ephemeral=True)
        else:
            logfire.error(
                "Command error in LetsRace cog",
                error=str(error),
                command=ctx.command.name if ctx.command else "unknown",
            )
            raise error


def setup(bot: commands.Bot):
    """Set up the LetsRace cog."""
    bot.add_cog(LetsRace(bot))
