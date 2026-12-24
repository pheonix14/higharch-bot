import discord
import pytest

import db
import dc
import tracker
import wom


class FakeChannel:
    def __init__(self, channel_id: int, guild):
        self.id = channel_id
        self.guild = guild
        self.sent = []

    async def send(self, content=None, **kwargs):
        self.sent.append({"content": content, **kwargs})
        return type("M", (), {"id": 999, "channel": self, "guild": self.guild})()


class FakeMember:
    def __init__(self, member_id: int, name: str, bot: bool = False):
        self.id = member_id
        self.name = name
        self.display_name = name
        self.mention = f"<@{member_id}>"
        self.bot = bot
        self.roles = []
        self.guild = None


class FakeGuild:
    def __init__(self, guild_id: int, name: str = "Monarch Guild"):
        self.id = guild_id
        self.name = name
        self.channels = {}
        self.roles = []
        self.members = {}

    def get_channel(self, channel_id: int):
        return self.channels.get(channel_id)

    def get_member(self, member_id: int):
        return self.members.get(member_id)


def _setup(tmp_path):
    db.DB_PATH = tmp_path / "wom_test.db"
    db.init_db()


@pytest.mark.asyncio
async def test_wom_surpass_awards_points_and_posts_embedded_leaderboard(tmp_path):
    _setup(tmp_path)
    guild = FakeGuild(9100)
    wom_ch = FakeChannel(9199, guild)
    guild.channels[9199] = wom_ch
    db.set_guild_wom_channel("9100", "9199")

    db.create_user("1", "HA-0001", "Alice", "MIT", "CS")
    db.create_user("2", "HA-0002", "Robert", "IIT", "ECE")
    db.set_nickname("2", "RobStar")
    db.add_user_xp("1", 20)
    db.add_user_xp("2", 10)

    before_ranks = wom.capture_rank_snapshot()
    assert before_ranks == {"1": 1, "2": 2}

    # Bob overtakes Alice
    db.add_user_xp("2", 20)  # now 30 vs 20
    result = await wom.evaluate_and_post_surpass(guild, "2", before_ranks)
    assert result is not None
    assert result["bonus_xp"] == wom.SURPASS_BONUS_PER_USER
    assert result["surpassed"] == ["1"]
    assert db.get_user("2")["xp"] == 30 + wom.SURPASS_BONUS_PER_USER

    assert len(wom_ch.sent) == 1
    embed = wom_ch.sent[0]["embed"]
    assert isinstance(embed, discord.Embed)
    assert "Wall of Monarch" in embed.title
    assert "RobStar" in embed.description
    assert f"+{wom.SURPASS_BONUS_PER_USER}" in embed.description
    assert any("Alice" in f.value and "RobStar" in f.value for f in embed.fields)

    # No overtake when already rank #1 -> no extra bonus or spam
    before2 = wom.capture_rank_snapshot()
    db.add_user_xp("2", 10)
    res2 = await wom.evaluate_and_post_surpass(guild, "2", before2)
    assert res2 is None
    assert len(wom_ch.sent) == 1


@pytest.mark.asyncio
async def test_wom_new_user_join_posts_embedded_roster_and_ignores_bots(tmp_path):
    _setup(tmp_path)
    guild = FakeGuild(9101)
    wom_ch = FakeChannel(9200, guild)
    guild.channels[9200] = wom_ch
    db.set_guild_wom_channel("9101", "9200")
    db.create_user("10", "HA-1010", "Founder", "MIT", "CS")
    db.add_user_xp("10", 50)

    human = FakeMember(25, "Newcomer")
    human.guild = guild
    bot_member = FakeMember(26, "SomeBot", bot=True)
    bot_member.guild = guild

    sent_bot = await wom.post_wom_join_list(guild, bot_member)
    assert sent_bot is False
    assert wom_ch.sent == []

    sent_human = await wom.post_wom_join_list(guild, human, event_label="New Member Joined")
    assert sent_human is True
    assert len(wom_ch.sent) == 1
    embed = wom_ch.sent[0]["embed"]
    assert isinstance(embed, discord.Embed)
    assert "Newcomer" in embed.description
    assert any("Founder" in f.value for f in embed.fields)


@pytest.mark.asyncio
async def test_tracker_submission_triggers_wom_surpass_and_points(tmp_path):
    _setup(tmp_path)
    guild = FakeGuild(9102)
    wom_ch = FakeChannel(9201, guild)
    post_ch = FakeChannel(9202, guild)
    guild.channels[9201] = wom_ch
    guild.channels[9202] = post_ch
    db.set_guild_wom_channel("9102", "9201")

    db.create_user("100", "HA-1100", "Leader", "MIT", "CS")
    db.add_user_xp("100", 5)
    db.create_user("101", "HA-1101", "Challenger", "NIT", "CS")

    challenger = FakeMember(101, "Challenger")
    replies = []

    async def reply_fn(content=None, **kwargs):
        replies.append((content, kwargs))

    ok, _ = await tracker.process_submission(
        author=challenger,
        channel_id=9202,
        uid="HA-1101",
        title="First Build",
        description="A complete project description with well over sixty characters to track.",
        attachments_count=0,
        reply_fn=reply_fn,
        guild=guild,
    )
    assert ok is True
    # Challenger got +10 XP for post + 5 surpass XP for overtaking Leader (5 XP)
    assert db.get_user("101")["xp"] == 10 + wom.SURPASS_BONUS_PER_USER
    assert len(wom_ch.sent) == 1
    assert "Challenger" in wom_ch.sent[0]["embed"].description


def test_dc_intent_priority_order_preserves_message_content_when_members_denied():
    combos = dc._intent_fallback_sequence()
    assert combos[0] == (True, True)
    assert (True, False) in combos
    assert combos.index((True, False)) < combos.index((False, False))
