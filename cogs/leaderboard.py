import discord
from discord import app_commands
from discord.ext import commands, tasks
from datetime import datetime, timezone
from typing import Optional


class LeaderboardCog(commands.Cog):
    """GitHub commit syncing, rankings, and scheduled daily/weekly/monthly/yearly posts."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._last_posted_day: Optional[str] = None
        self._last_posted_week: Optional[str] = None
        self._last_posted_month: Optional[str] = None
        self._last_posted_year: Optional[str] = None
        self.sync_github_loop.start()
        self.scheduled_leaderboard_loop.start()

    def cog_unload(self) -> None:
        self.sync_github_loop.cancel()
        self.scheduled_leaderboard_loop.cancel()

    async def build_leaderboard_embed(self, period: str) -> discord.Embed:
        rows = await self.bot.db.get_leaderboard(period=period, limit=10)
        embed = discord.Embed(
            title=f"🏆 Higharch {period.capitalize()} Leaderboard",
            color=discord.Color.purple(),
            timestamp=datetime.now(timezone.utc),
        )
        if not rows:
            embed.description = "No registered users yet."
            return embed

        medals = ["🥇", "🥈", "🥉"]
        lines = []
        for idx, row in enumerate(rows, start=1):
            prefix = medals[idx - 1] if idx <= 3 else f"**#{idx}**"
            gh = f" (`{row['github_username']}`)" if row["github_username"] else ""
            lines.append(
                f"{prefix} **{row['discord_name']}** [{row['higharch_id']}]{gh} — **{row['commits']}** commits"
            )
        embed.description = "\n".join(lines)
        return embed

    @app_commands.command(name="leaderboard", description="View the Higharch rankings")
    @app_commands.describe(period="Ranking timeframe")
    @app_commands.choices(
        period=[
            app_commands.Choice(name="Daily", value="daily"),
            app_commands.Choice(name="Weekly", value="weekly"),
            app_commands.Choice(name="Monthly", value="monthly"),
            app_commands.Choice(name="Yearly", value="yearly"),
            app_commands.Choice(name="All Time", value="all"),
        ]
    )
    async def leaderboard(self, interaction: discord.Interaction, period: str = "weekly") -> None:
        await interaction.response.defer()
        embed = await self.build_leaderboard_embed(period)
        await interaction.followup.send(embed=embed)

    @app_commands.command(name="sync", description="Manually sync your GitHub commits now")
    async def sync(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        user = await self.bot.db.get_user(interaction.user.id)
        if not user or not user["github_username"]:
            await interaction.followup.send(
                "Please `/register` and `/link_github` first.", ephemeral=True
            )
            return

        new_commits = await self.bot.github.fetch_new_commits(
            user["github_username"], user["last_synced_at"]
        )
        if new_commits > 0:
            await self.bot.db.record_commits(user["discord_id"], new_commits)
            await interaction.followup.send(
                f"Synced **{new_commits}** new commits for `{user['github_username']}`!",
                ephemeral=True,
            )
        else:
            await self.bot.db.update_last_synced(user["discord_id"])
            await interaction.followup.send("No new commits found since last sync.", ephemeral=True)

    @app_commands.command(name="setup_channels", description="Configure channels for leaderboards and project posts")
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.describe(
        leaderboard_channel="Channel for daily/weekly/monthly/yearly leaderboards",
        projects_channel="Channel for real-time project posts",
    )
    async def setup_channels(
        self,
        interaction: discord.Interaction,
        leaderboard_channel: Optional[discord.TextChannel] = None,
        projects_channel: Optional[discord.TextChannel] = None,
    ) -> None:
        if not interaction.guild:
            await interaction.response.send_message("This command must be used in a server.", ephemeral=True)
            return

        if leaderboard_channel:
            await self.bot.db.set_channel(interaction.guild.id, "leaderboard", leaderboard_channel.id)
        if projects_channel:
            await self.bot.db.set_channel(interaction.guild.id, "projects", projects_channel.id)

        await interaction.response.send_message("Channel settings updated!", ephemeral=True)

    @tasks.loop(minutes=15)
    async def sync_github_loop(self) -> None:
        users = await self.bot.db.get_linked_users()
        for user in users:
            try:
                new_commits = await self.bot.github.fetch_new_commits(
                    user["github_username"], user["last_synced_at"]
                )
                if new_commits > 0:
                    await self.bot.db.record_commits(user["discord_id"], new_commits)
                else:
                    await self.bot.db.update_last_synced(user["discord_id"])
            except Exception as exc:
                print(f"[Sync Error] {user['github_username']}: {exc}")

    @sync_github_loop.before_loop
    async def before_sync(self) -> None:
        await self.bot.wait_until_ready()

    @tasks.loop(hours=1)
    async def scheduled_leaderboard_loop(self) -> None:
        now = datetime.now(timezone.utc)
        day_key = now.strftime("%Y-%m-%d")
        week_key = now.strftime("%Y-W%W")
        month_key = now.strftime("%Y-%m")
        year_key = now.strftime("%Y")

        periods_to_post = []
        if now.hour == 0 and self._last_posted_day != day_key:
            self._last_posted_day = day_key
            periods_to_post.append("daily")
        if now.weekday() == 0 and now.hour == 0 and self._last_posted_week != week_key:
            self._last_posted_week = week_key
            periods_to_post.append("weekly")
        if now.day == 1 and now.hour == 0 and self._last_posted_month != month_key:
            self._last_posted_month = month_key
            periods_to_post.append("monthly")
        if now.month == 1 and now.day == 1 and now.hour == 0 and self._last_posted_year != year_key:
            self._last_posted_year = year_key
            periods_to_post.append("yearly")

        if not periods_to_post:
            return

        settings_list = await self.bot.db.get_all_guild_settings()
        for period in periods_to_post:
            embed = await self.build_leaderboard_embed(period)
            for s in settings_list:
                ch_id = s.get("leaderboard_channel_id")
                if ch_id:
                    channel = self.bot.get_channel(ch_id)
                    if channel:
                        await channel.send(embed=embed)

    @scheduled_leaderboard_loop.before_loop
    async def before_scheduled(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(LeaderboardCog(bot))
