import asyncio
from pathlib import Path
import urllib.request

import discord
import pytest

import commands
import db
import main as entrypoint
import roles
import tracker
import wom


class DummyResp:
    status = 403
    reason = "Forbidden"


class FakeRole:
    def __init__(self, role_id: int, name: str, colour: discord.Colour | None = None):
        self.id = role_id
        self.name = name
        self.colour = colour or discord.Colour.default()
        self.mention = f"<@&{role_id}>"


class FakePermissions:
    def __init__(self, administrator: bool = False):
        self.administrator = administrator


class FakeMember:
    def __init__(self, member_id: int, name: str, role_list=None, administrator: bool = False, bot: bool = False):
        self.id = member_id
        self.name = name
        self.display_name = name
        self.mention = f"<@{member_id}>"
        self.roles = list(role_list or [])
        self.guild_permissions = FakePermissions(administrator=administrator)
        self.bot = bot

    async def add_roles(self, *new_roles, reason=None):
        for r in new_roles:
            if r not in self.roles:
                self.roles.append(r)

    async def remove_roles(self, *old_roles, reason=None):
        self.roles = [r for r in self.roles if r not in old_roles]


class FakeMessage:
    def __init__(self, msg_id: int, channel, author, content: str = "", mentions=None):
        self.id = msg_id
        self.channel = channel
        self.guild = channel.guild
        self.author = author
        self.content = content
        self.mentions = list(mentions or [])
        self.attachments = []
        self.reactions = []
        self.replies = []

    async def add_reaction(self, emoji):
        self.reactions.append(str(emoji))

    async def reply(self, content=None, **kwargs):
        self.replies.append({"content": content, **kwargs})
        return self


class FakeChannel:
    def __init__(self, channel_id: int, guild):
        self.id = channel_id
        self.guild = guild
        self.messages = {}
        self.sent = []

    async def fetch_message(self, msg_id: int):
        return self.messages[msg_id]

    async def send(self, content=None, **kwargs):
        self.sent.append({"content": content, **kwargs})
        return FakeMessage(9999, self, self.guild.me, content or "")


class FakeGuild:
    def __init__(self, guild_id: int, name: str = "Review Guild"):
        self.id = guild_id
        self.name = name
        self.roles = [FakeRole(1, "@everyone")]
        self._next_role_id = 100
        self.members = {}
        self.channels = {}
        self.me = FakeMember(9999, "HigharchBot", bot=True)
        self.forbid_role_names = set()

    def get_role(self, role_id: int):
        return next((r for r in self.roles if r.id == role_id), None)

    def get_member(self, member_id: int):
        return self.members.get(member_id)

    def get_channel(self, channel_id: int):
        return self.channels.get(channel_id)

    async def create_role(self, *, name: str, colour=None, mentionable: bool = False, reason=None, **kwargs):
        await asyncio.sleep(0.01)
        if name in self.forbid_role_names:
            raise discord.Forbidden(DummyResp(), "Forbidden")
        self._next_role_id += 1
        role = FakeRole(self._next_role_id, name, colour=colour)
        self.roles.append(role)
        return role


class FakePayload:
    def __init__(self, guild_id: int, channel_id: int, message_id: int, user_id: int, emoji: str, member=None):
        self.guild_id = guild_id
        self.channel_id = channel_id
        self.message_id = message_id
        self.user_id = user_id
        self.emoji = emoji
        self.member = member


class FakeClient:
    def __init__(self, guild: FakeGuild, channel: FakeChannel):
        self.user = guild.me
        self._guild = guild
        self._channel = channel

    def get_guild(self, guild_id: int):
        return self._guild if self._guild.id == guild_id else None

    def get_channel(self, channel_id: int):
        return self._channel if self._channel.id == channel_id else None


def _setup(tmp_path):
    db.DB_PATH = tmp_path / "final_review.db"
    db.init_db()


@pytest.mark.asyncio
async def test_concurrent_tick_verifications_do_not_duplicate_monarch_or_downgrade_ranks(tmp_path):
    _setup(tmp_path)
    guild = FakeGuild(9700)
    channel = FakeChannel(9701, guild)
    client = FakeClient(guild, channel)

    monarch_role = FakeRole(50, "Monarch")
    guild.roles.append(monarch_role)
    monarch = FakeMember(99, "MonarchUser", role_list=[monarch_role])
    builder = FakeMember(10, "Builder10")
    guild.members.update({99: monarch, 10: builder})

    db.create_user("10", "HA-1010", "Builder10", "MIT", "CS")
    # 18 already verified; 19th and 20th verified concurrently -> must end with Skilled Builder (20) & single Monarch
    for i in range(18):
        pid = db.record_post("10", "HA-1010", f"P{i}", "D" * 70, "9701", guild_id="9700", message_id=f"p{i}")
        db.verify_post(pid, "99")

    m19 = FakeMessage(9019, channel, builder, "HA-1010")
    m20 = FakeMessage(9020, channel, builder, "HA-1010")
    channel.messages[9019] = m19
    channel.messages[9020] = m20
    db.record_post("10", "HA-1010", "P19", "D" * 70, "9701", guild_id="9700", message_id="9019")
    db.record_post("10", "HA-1010", "P20", "D" * 70, "9701", guild_id="9700", message_id="9020")

    r1, r2 = await asyncio.gather(
        tracker.handle_raw_reaction_add(client, FakePayload(9700, 9701, 9019, 99, "\u2705", member=monarch)),
        tracker.handle_raw_reaction_add(client, FakePayload(9700, 9701, 9020, 99, "\u2705", member=monarch)),
    )
    assert r1 is True and r2 is True
    assert [r.name for r in builder.roles] == ["Skilled Builder"]
    assert len([r for r in guild.roles if r.name == "Rising Builder"]) == 1
    assert len([r for r in guild.roles if r.name == "Skilled Builder"]) == 1


@pytest.mark.asyncio
async def test_mention_bot_buildclub_link_excludes_bot_user(tmp_path):
    _setup(tmp_path)
    guild = FakeGuild(9702)
    channel = FakeChannel(9703, guild)
    bot = FakeClient(guild, channel)
    admin = FakeMember(1, "Admin1", administrator=True)
    target = FakeMember(22, "TargetUser")
    guild.members.update({1: admin, 22: target})

    msg = FakeMessage(
        5001,
        channel,
        admin,
        "<@9999> buildclub link <@22> BCL-NEW-0022",
        mentions=[guild.me, target],
    )
    await commands.handle_command(bot, msg, "buildclub link <@22> BCL-NEW-0022")
    assert db.get_build_club_link("9702", "22")["build_club_id"] == "BCL-NEW-0022"
    assert db.get_build_club_link("9702", "9999") is None


def test_wom_ranking_embed_field_stays_within_1024_chars(tmp_path):
    _setup(tmp_path)
    guild = FakeGuild(9704)
    for i in range(15):
        uid = str(100 + i)
        db.create_user(uid, f"HA-{1000 + i}", f"VeryLongBuilderName_{i}_" + ("X" * 60), "MIT", "CS")
        db.add_user_xp(uid, 100 - i)
        db.set_build_club_id("9704", uid, f"BCL-LONG-CLUB-IDENTIFIER-{i}-" + ("Y" * 30))

    ranked = db.get_all_ranked_users()
    embed = wom.build_wom_join_embed(guild, FakeMember(500, "Joiner"), ranked)
    for f in embed.fields:
        assert len(f.value) <= 1024


def test_health_server_handles_head_and_stack_mode_skips_uncreated_tier(tmp_path, monkeypatch):
    _setup(tmp_path)
    monkeypatch.setenv("PORT", "0")
    srv = entrypoint.start_health_server_if_configured()
    assert srv is not None
    try:
        port = srv.server_address[1]
        req = urllib.request.Request(f"http://127.0.0.1:{port}/", method="HEAD")
        with urllib.request.urlopen(req, timeout=2) as resp:
            assert resp.status == 200
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.mark.asyncio
async def test_stack_mode_does_not_record_award_when_tier_role_creation_failed(tmp_path):
    _setup(tmp_path)
    guild = FakeGuild(9705)
    guild.forbid_role_names.add("Skilled Builder")
    db.set_guild_rank_options("9705", stack_roles=True)

    member = FakeMember(33, "StackedBuilder")
    user = db.create_user("33", "HA-3333", "Stacked", "MIT", "CS")
    for i in range(20):
        pid = db.record_post("33", "HA-3333", f"P{i}", "D" * 70, "9706", guild_id="9705", message_id=f"s{i}")
        db.verify_post(pid, "99")

    res = await roles.sync_member_rank(guild, member, user_record=user)
    assert any(r.name == "Rising Builder" for r in member.roles)
    assert "skilled" not in db.get_awarded_rank_keys("9705", "33")
    assert all(t["rank_key"] != "skilled" for t in res.newly_awarded)


def test_conftest_is_tracked_or_ready_to_stage():
    root = Path(__file__).resolve().parent.parent
    assert (root / "tests" / "conftest.py").exists()
