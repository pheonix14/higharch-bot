import io

import discord
from PIL import Image
import pytest

import certificate
import db
import msg as msg_mgr
import roles
import tracker


class DummyResp:
    status = 403
    reason = "Forbidden"


class FakeRole:
    def __init__(self, role_id: int, name: str, colour: discord.Colour | None = None):
        self.id = role_id
        self.name = name
        self.colour = colour or discord.Colour.default()
        self.mention = f"<@&{role_id}>"


class FakeMember:
    def __init__(self, member_id: int, name: str, role_list=None):
        self.id = member_id
        self.name = name
        self.display_name = name
        self.mention = f"<@{member_id}>"
        self.roles = list(role_list or [])
        self.display_avatar = None
        self.sent_dms = []
        self.forbid_dm = False

    async def send(self, content=None, embed=None, file=None):
        if self.forbid_dm:
            raise discord.Forbidden(DummyResp(), "Cannot DM")
        self.sent_dms.append({"content": content, "embed": embed, "file": file})

    async def add_roles(self, *new_roles, reason=None):
        for r in new_roles:
            if r not in self.roles:
                self.roles.append(r)

    async def remove_roles(self, *old_roles, reason=None):
        self.roles = [r for r in self.roles if r not in old_roles]


class FakeMessage:
    def __init__(self, msg_id: int, channel, author, content: str = ""):
        self.id = msg_id
        self.channel = channel
        self.guild = channel.guild
        self.author = author
        self.content = content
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
        return FakeMessage(8888, self, self.guild.me, content or "")


class FakeGuild:
    def __init__(self, guild_id: int, name: str = "Higharch Academy"):
        self.id = guild_id
        self.name = name
        self.roles = [FakeRole(1, "@everyone")]
        self._next_role_id = 200
        self.members = {}
        self.me = FakeMember(9999, "HigharchBot")

    def get_role(self, role_id: int):
        return next((r for r in self.roles if r.id == role_id), None)

    def get_member(self, member_id: int):
        return self.members.get(member_id)

    async def create_role(self, *, name: str, colour=None, mentionable: bool = False, reason=None, **kwargs):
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
    db.DB_PATH = tmp_path / "cert_test.db"
    db.init_db()


def test_render_wall_of_monarch_certificate_and_embed():
    user = {
        "discord_id": "101",
        "unique_id": "HA-1010",
        "name": "Alice Original",
        "nickname": "Ace",
        "college": "MIT",
        "course": "CS",
        "xp": 100,
        "posts_count": 10,
    }
    tier = {
        "rank_key": "rising",
        "role_name": "Rising Builder",
        "color_hex": "#22C55E",
        "threshold": 10,
    }
    next_tier = {
        "rank_key": "skilled",
        "role_name": "Skilled Builder",
        "color_hex": "#3B82F6",
        "threshold": 20,
    }
    buf = certificate.render_wall_of_monarch_certificate(
        FakeMember(101, "Alice"),
        user,
        tier,
        project_count=10,
        guild_name="Higharch Academy",
    )
    img = Image.open(buf)
    assert img.size == (1000, 600)
    assert img.format == "PNG"

    role = FakeRole(201, "Rising Builder")
    embed = certificate.build_rank_climb_embed(
        user,
        tier,
        role=role,
        project_count=10,
        next_tier=next_tier,
    )
    assert isinstance(embed, discord.Embed)
    assert embed.colour.value == 0x22C55E
    assert "Wall of Monarch" in embed.title
    assert "Ace" in embed.description
    assert "Rising Builder" in embed.description
    assert embed.image.url == "attachment://wall_of_monarch.png"


@pytest.mark.asyncio
async def test_send_update_supports_embed_file_fallback_and_mute():
    author = FakeMember(55, "User55")
    replies = []

    async def reply_fn(content=None, **kwargs):
        replies.append({"content": content, **kwargs})

    embed = discord.Embed(title="Wall of Monarch")

    def factory():
        return discord.File(io.BytesIO(b"png-bytes"), filename="wall_of_monarch.png")

    # Muted user receives nothing
    muted_user = {"unique_id": "HA-5555", "updates_muted": 1, "dm_mode": 1}
    status_muted = await msg_mgr.send_update(
        muted_user, None, "Congrats", embed=embed, file_factory=factory, author=author, reply_fn=reply_fn
    )
    assert status_muted == "muted"
    assert author.sent_dms == []
    assert replies == []

    # DM mode delivers embed + file
    dm_user = {"unique_id": "HA-5555", "updates_muted": 0, "dm_mode": 1}
    status_dm = await msg_mgr.send_update(
        dm_user, None, None, embed=embed, file_factory=factory, author=author, reply_fn=reply_fn
    )
    assert status_dm == "dm"
    assert len(author.sent_dms) == 1
    assert author.sent_dms[0]["embed"].title == "Wall of Monarch"
    assert author.sent_dms[0]["file"].filename == "wall_of_monarch.png"

    # DM forbidden -> falls back to channel reply with fresh file
    author.forbid_dm = True
    status_fb = await msg_mgr.send_update(
        dm_user, None, "Fallback text", embed=embed, file_factory=factory, author=author, reply_fn=reply_fn
    )
    assert status_fb == "server_fallback"
    assert len(replies) == 1
    assert replies[0]["embed"].title == "Wall of Monarch"
    assert replies[0]["file"].filename == "wall_of_monarch.png"


@pytest.mark.asyncio
async def test_monarch_verify_sends_rank_climb_embed_and_respects_mute(tmp_path):
    _setup(tmp_path)
    guild = FakeGuild(3001)
    channel = FakeChannel(4001, guild)
    client = FakeClient(guild, channel)

    monarch_role, _ = await roles.ensure_monarch_role(guild)
    monarch_member = FakeMember(99, "TheMonarch", role_list=[monarch_role])
    builder = FakeMember(10, "BuilderOne")
    muted_builder = FakeMember(11, "MutedBuilder")
    guild.members.update({99: monarch_member, 10: builder, 11: muted_builder})

    db.create_user("10", "HA-1000", "RealName", "MIT", "CS")
    db.set_nickname("10", "NickAce")

    for i in range(9):
        pid = db.record_post("10", "HA-1000", f"P{i}", "D" * 70, "4001", guild_id="3001", message_id=f"u10_{i}")
        db.verify_post(pid, "99")

    msg10 = FakeMessage(7010, channel, builder, "HA-1000")
    channel.messages[7010] = msg10
    db.record_post("10", "HA-1000", "Proj 10", "D" * 70, "4001", guild_id="3001", message_id="7010")

    ok = await tracker.handle_raw_reaction_add(
        client, FakePayload(3001, 4001, 7010, 99, "\u2705", member=monarch_member)
    )
    assert ok is True
    assert any(
        r.get("embed") is not None
        and "Wall of Monarch" in (r["embed"].title or "")
        and "NickAce" in (r["embed"].description or "")
        and r.get("file") is not None
        and r["file"].filename == "wall_of_monarch.png"
        for r in msg10.replies
    )

    # Now test muted user hitting 10 verified projects -> silent notifications, role still granted
    db.create_user("11", "HA-1100", "QuietUser", "IIT", "ECE")
    db.set_updates_muted("11", True)
    for i in range(9):
        pid = db.record_post("11", "HA-1100", f"Q{i}", "D" * 70, "4001", guild_id="3001", message_id=f"u11_{i}")
        db.verify_post(pid, "99")

    msg11 = FakeMessage(7011, channel, muted_builder, "HA-1100")
    channel.messages[7011] = msg11
    db.record_post("11", "HA-1100", "Proj 10 Muted", "D" * 70, "4001", guild_id="3001", message_id="7011")

    ok_muted = await tracker.handle_raw_reaction_add(
        client, FakePayload(3001, 4001, 7011, 99, "\u2705", member=monarch_member)
    )
    assert ok_muted is True
    assert any(r.name == "Rising Builder" for r in muted_builder.roles)
    assert msg11.replies == []
    assert muted_builder.sent_dms == []
    assert channel.sent == []
