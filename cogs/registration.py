import discord
from discord import app_commands
from discord.ext import commands
from typing import Optional


class RegistrationCog(commands.Cog):
    """Handles user registration, unique Higharch ID generation, and GitHub linking."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="register", description="Register for Higharch and get your unique ID")
    @app_commands.describe(github_username="Optional GitHub username to link right away")
    async def register(self, interaction: discord.Interaction, github_username: Optional[str] = None) -> None:
        await interaction.response.defer(ephemeral=True)
        if github_username:
            profile = await self.bot.github.fetch_user_profile(github_username)
            if not profile:
                await interaction.followup.send(
                    f"Could not find GitHub user `{github_username}`. Please check the spelling and try again.",
                    ephemeral=True,
                )
                return

        user, created = await self.bot.db.register_user(
            discord_id=interaction.user.id,
            discord_name=str(interaction.user),
            github_username=github_username,
        )
        if not created:
            await interaction.followup.send(
                f"You are already registered! Your Higharch ID is **{user['higharch_id']}**.",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title="Welcome to Higharch!",
            description=f"Your account has been registered.",
            color=discord.Color.green(),
        )
        embed.add_field(name="Higharch ID", value=f"`{user['higharch_id']}`", inline=True)
        embed.add_field(
            name="GitHub",
            value=f"`{github_username}`" if github_username else "Not linked yet (use `/link_github`)",
            inline=True,
        )
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="link_github", description="Link your GitHub username to your Higharch account")
    @app_commands.describe(github_username="Your GitHub username")
    async def link_github(self, interaction: discord.Interaction, github_username: str) -> None:
        await interaction.response.defer(ephemeral=True)
        user = await self.bot.db.get_user(interaction.user.id)
        if not user:
            await interaction.followup.send("Please `/register` first to get your Higharch ID.", ephemeral=True)
            return

        profile = await self.bot.github.fetch_user_profile(github_username)
        if not profile:
            await interaction.followup.send(
                f"GitHub user `{github_username}` was not found.", ephemeral=True
            )
            return

        await self.bot.db.link_github(interaction.user.id, github_username)
        await interaction.followup.send(
            f"Linked GitHub account **{github_username}** to Higharch ID **{user['higharch_id']}**!",
            ephemeral=True,
        )

    @app_commands.command(name="profile", description="View your or another member's Higharch profile")
    @app_commands.describe(member="Member to inspect (defaults to yourself)")
    async def profile(self, interaction: discord.Interaction, member: Optional[discord.Member] = None) -> None:
        target = member or interaction.user
        user = await self.bot.db.get_user(target.id)
        if not user:
            await interaction.response.send_message(
                f"{target.display_name} is not registered yet. Use `/register`!", ephemeral=True
            )
            return

        projects = await self.bot.db.get_user_projects(target.id, limit=3)
        embed = discord.Embed(
            title=f"{target.display_name} — {user['higharch_id']}",
            color=discord.Color.blurple(),
        )
        embed.set_thumbnail(url=target.display_avatar.url)
        embed.add_field(
            name="GitHub",
            value=f"[{user['github_username']}](https://github.com/{user['github_username']})"
            if user["github_username"]
            else "Not linked",
            inline=True,
        )
        embed.add_field(name="Total Tracked Commits", value=str(user["total_commits"]), inline=True)
        if projects:
            proj_lines = "\n".join(f"• **{p['title']}**" for p in projects)
            embed.add_field(name="Recent Projects", value=proj_lines, inline=False)

        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(RegistrationCog(bot))
