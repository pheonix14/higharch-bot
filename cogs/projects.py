import discord
from discord import app_commands
from discord.ext import commands
from typing import Optional


class ProjectsCog(commands.Cog):
    """Real-time project post management system."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="post_project", description="Post a project update in real time")
    @app_commands.describe(
        title="Project title",
        description="What did you build or update?",
        repo_url="Optional GitHub repository URL",
    )
    async def post_project(
        self,
        interaction: discord.Interaction,
        title: str,
        description: str,
        repo_url: Optional[str] = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        user = await self.bot.db.get_user(interaction.user.id)
        if not user:
            await interaction.followup.send("Please `/register` first before posting projects.", ephemeral=True)
            return

        repo_info = None
        if repo_url:
            repo_info = await self.bot.github.fetch_repo_info(repo_url)

        project = await self.bot.db.create_project(
            discord_id=interaction.user.id,
            higharch_id=user["higharch_id"],
            title=title,
            description=description,
            repo_url=repo_url,
        )

        embed = discord.Embed(
            title=f"🚀 {project['title']}",
            description=project["description"],
            color=discord.Color.gold(),
        )
        embed.set_author(
            name=f"{interaction.user.display_name} ({user['higharch_id']})",
            icon_url=interaction.user.display_avatar.url,
        )
        if repo_url:
            embed.add_field(name="Repository", value=repo_url, inline=False)
        if repo_info:
            stars = repo_info.get("stargazers_count", 0)
            lang = repo_info.get("language") or "N/A"
            embed.add_field(name="Language", value=lang, inline=True)
            embed.add_field(name="Stars", value=f"⭐ {stars}", inline=True)

        target_channel = interaction.channel
        if interaction.guild:
            settings = await self.bot.db.get_guild_settings(interaction.guild.id)
            if settings and settings.get("projects_channel_id"):
                ch = interaction.guild.get_channel(settings["projects_channel_id"])
                if ch:
                    target_channel = ch

        await target_channel.send(embed=embed)
        await interaction.followup.send(f"Project **{title}** posted!", ephemeral=True)

    @app_commands.command(name="my_projects", description="List your recent posted projects")
    async def my_projects(self, interaction: discord.Interaction) -> None:
        projects = await self.bot.db.get_user_projects(interaction.user.id, limit=10)
        if not projects:
            await interaction.response.send_message("You haven't posted any projects yet.", ephemeral=True)
            return

        embed = discord.Embed(title="Your Recent Projects", color=discord.Color.teal())
        for p in projects:
            val = p["description"][:150] + ("..." if len(p["description"]) > 150 else "")
            if p["repo_url"]:
                val += f"\n{p['repo_url']}"
            embed.add_field(name=p["title"], value=val, inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ProjectsCog(bot))
