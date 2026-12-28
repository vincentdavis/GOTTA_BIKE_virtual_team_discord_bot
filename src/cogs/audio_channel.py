"""Audio channel cog for finding companion voice channels."""

import discord
import logfire
from discord.ext import commands


def companion_voice_channel(guild: discord.Guild, channel) -> discord.VoiceChannel | None:
    """Find the voice channel that goes with a text channel: the first whose name contains its name.

    Args:
        guild: The Discord server.
        channel: The text channel, or a thread, which counts as its parent channel. None, or
            a channel without a name, matches nothing.

    Returns:
        The voice channel, or None.

    """
    if isinstance(channel, discord.Thread) and channel.parent:
        channel = channel.parent
    text_name = (getattr(channel, "name", None) or "").lower()
    if not text_name:
        return None
    return next((voice for voice in guild.voice_channels if text_name in voice.name.lower()), None)


class AudioChannel(commands.Cog):
    """Cog for finding the audio companion channel for the current text channel."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @discord.slash_command(name="audio_channel", description="Get a link to this channel's audio channel")
    @discord.option("private", description="Only show the response to you", type=bool, default=False)
    async def audio_channel(self, ctx: discord.ApplicationContext, private: bool):
        """Find and link the audio companion channel for the current channel."""
        voice = companion_voice_channel(ctx.guild, ctx.channel) if ctx.guild else None
        if voice:
            await ctx.respond(voice.mention, ephemeral=private)
            return

        await ctx.respond("No matching audio channel was found.", ephemeral=True)

    async def cog_command_error(self, ctx: discord.ApplicationContext, error: Exception):
        """Handle errors for commands in this cog."""
        if isinstance(error, commands.CheckFailure):
            await ctx.respond("You don't have permission to use this command.", ephemeral=True)
        else:
            logfire.error(
                "Command error in AudioChannel cog",
                error=str(error),
                command=ctx.command.name if ctx.command else "unknown",
            )
            raise error


def setup(bot: commands.Bot):
    bot.add_cog(AudioChannel(bot))
