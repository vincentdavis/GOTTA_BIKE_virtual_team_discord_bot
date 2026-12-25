"""Availability cog: `/availability` and the "Mine is right" button on the post it makes."""

import os

import discord
import httpx
import logfire
from discord.ext import commands

# The platform puts this id on the button (apps/events/availability_post.py there).
CONFIRM_BUTTON_ID = "availability:confirm"

NO_ANSWER = "The site didn't answer. Check the channel before you try again, in case it worked."


class ConfirmView(discord.ui.View):
    """Answers the "Mine is right" button on every availability post, also after a restart.

    The platform posts the message itself, so this view is never sent: it is registered with
    `bot.add_view`, and Discord's button presses find it by the button's id.
    """

    def __init__(self, cog: Availability):
        """Initialize the view.

        Args:
            cog: The cog that talks to the platform.

        """
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Mine is right", style=discord.ButtonStyle.success, custom_id=CONFIRM_BUTTON_ID)
    async def confirm(self, button: discord.ui.Button, interaction: discord.Interaction):
        """Confirm the rider's stored answer and tell them, privately, what came of it.

        Args:
            button: The button that was pressed.
            interaction: The press.

        """
        await interaction.response.defer(ephemeral=True, invisible=False)
        answer = await self.cog.call_platform(
            "availability/confirm",
            {"message_id": str(interaction.message.id)},
            guild_id=interaction.guild_id,
            user_id=interaction.user.id,
        )
        await interaction.followup.send(answer["message"], ephemeral=True)


class SquadPicker(discord.ui.View):
    """Asks which squad to post for, when the channel or the rider has more than one."""

    def __init__(self, cog: Availability, channel_id: int, squads: list[dict]):
        """Initialize the picker.

        Args:
            cog: The cog that talks to the platform.
            channel_id: The channel the command was run in.
            squads: The platform's choices: `{"id", "label"}` each, at most 25.

        """
        super().__init__(timeout=180, disable_on_timeout=True)
        self.cog = cog
        self.channel_id = channel_id
        self.select = discord.ui.Select(
            placeholder="Pick a squad",
            options=[discord.SelectOption(label=squad["label"], value=str(squad["id"])) for squad in squads],
        )
        self.select.callback = self.picked
        self.add_item(self.select)

    async def picked(self, interaction: discord.Interaction):
        """Post for the squad that was picked, and show the result in place of the picker.

        Args:
            interaction: The choice.

        """
        self.stop()
        await interaction.response.edit_message(content="Posting…", view=None)
        answer = await self.cog.request_post(
            self.channel_id,
            guild_id=interaction.guild_id,
            user_id=interaction.user.id,
            squad_id=int(self.select.values[0]),
        )
        await interaction.edit_original_response(content=answer["message"])


class Availability(commands.Cog):
    """Cog for asking a squad to check their availability for the next race."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.api_url = os.getenv("DBOT_API_URL", "http://localhost:8000/api/dbot")
        self.api_key = os.getenv("DBOT_AUTH_KEY", "")
        # Fallback to env var, but prefer server_config at runtime
        self._env_team_member_role_id = os.getenv("TEAM_MEMBER_ROLE_ID", "")
        self._view_registered = False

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

    async def call_platform(self, path: str, payload: dict, *, guild_id: int | None, user_id: int) -> dict:
        """Send a request to the platform, which decides everything and words the answer.

        Args:
            path: The endpoint, under the bot API.
            payload: The JSON body.
            guild_id: The Discord server.
            user_id: The Discord user who ran the command or pressed the button.

        Returns:
            The platform's `{"status", "message", "squads"}`. When it could not be reached or
            failed, status is `error` and message says so.

        """
        headers = {"X-API-Key": self.api_key, "X-Guild-Id": str(guild_id), "X-Discord-User-Id": str(user_id)}
        try:
            async with httpx.AsyncClient() as client:
                # Longer than other commands: the platform calls Discord before it answers.
                response = await client.post(f"{self.api_url}/{path}", headers=headers, json=payload, timeout=30.0)
        except httpx.RequestError as e:
            logfire.error("Availability request failed", path=path, user_id=str(user_id), error_type=type(e).__name__)
            return {"status": "error", "message": NO_ANSWER, "squads": []}
        if response.status_code != 200:
            logfire.error(
                "Availability request refused", path=path, user_id=str(user_id), status_code=response.status_code
            )
            return {
                "status": "error",
                "message": f"Something went wrong on the site (status {response.status_code}). Try again shortly.",
                "squads": [],
            }
        return response.json()

    async def request_post(
        self, channel_id: int, *, guild_id: int | None, user_id: int, squad_id: int | None = None
    ) -> dict:
        """Ask the platform to post a squad's next race in its channel.

        Args:
            channel_id: The channel the command was run in, or a thread's parent.
            guild_id: The Discord server.
            user_id: The Discord user who ran the command.
            squad_id: The squad they picked, once asked.

        Returns:
            The platform's answer.

        """
        # The platform refuses when it posts as a different bot: this bot would never hear
        # of a press on that message's button.
        payload = {"channel_id": str(channel_id), "bot_user_id": str(self.bot.user.id), "squad_id": squad_id}
        return await self.call_platform("availability", payload, guild_id=guild_id, user_id=user_id)

    @commands.Cog.listener()
    async def on_ready(self):
        """Register the button's view when the bot is ready."""
        if not self._view_registered:
            self.bot.add_view(ConfirmView(self))
            self._view_registered = True
            logfire.info("Registered persistent view for availability posts")

    @discord.slash_command(
        name="availability", description="Ask your squad to check their availability for the next race"
    )
    async def availability(self, ctx: discord.ApplicationContext):
        """Post the squad's next race in its channel, with buttons to confirm or change an answer."""
        await ctx.defer(ephemeral=True)

        if not ctx.guild or not isinstance(ctx.author, discord.Member):
            await ctx.respond("This command can only be used in a server.", ephemeral=True)
            return
        if not self._has_team_member_role(ctx.author):
            await ctx.respond("You need the Team Member role to use this command.", ephemeral=True)
            return

        # If used in a thread, resolve to the parent channel
        channel_id = ctx.channel.parent_id if isinstance(ctx.channel, discord.Thread) else ctx.channel_id
        answer = await self.request_post(channel_id, guild_id=ctx.guild.id, user_id=ctx.author.id)
        if answer["status"] == "choose":
            picker = SquadPicker(self, channel_id, answer["squads"])
            await ctx.respond(answer["message"], view=picker, ephemeral=True)
            return
        await ctx.respond(answer["message"], ephemeral=True)

    async def cog_command_error(self, ctx: discord.ApplicationContext, error: Exception):
        """Handle errors for commands in this cog."""
        if isinstance(error, commands.CheckFailure):
            await ctx.respond("You don't have permission to use this command.", ephemeral=True)
        else:
            logfire.error(
                "Command error in Availability cog",
                error=str(error),
                command=ctx.command.name if ctx.command else "unknown",
            )
            raise error


def setup(bot: commands.Bot):
    """Set up the Availability cog."""
    bot.add_cog(Availability(bot))
