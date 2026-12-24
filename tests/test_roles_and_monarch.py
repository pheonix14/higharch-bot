import discord
import pytest

import db
import roles
import tracker


class FakeRole:
    def __init__(self, role_id: int, name: str, colour: discord.Colour | None = None, managed: bool = False):
        self.id = role_id
        self.name = name
        self.colour = colour or discord.Colour.default()
        self.color = self.colour
        self.mention = f"<@&{role_id}>"
        self.managed = managed

    async def edit(self, **kwargs):
        if "colour" in kwargs:
            self.colour = kwargs["colour"]
            self.color = kwargs["colour"]
        if "color" in kwargs:
            self.colour = kwargs["color"]
            self.color = kwargs["color"]
        if "name" in kwargs:
            self.name = kwargs["name"]


class FakePermissions:
    def __init__(self, administrator: bool = False, manage_roles: bool = True):
        self.administrator = administrator
        self.manage_roles = manage_roles


class FakeMember:
    def __init__(self, member_id: int, name: str, role_list=None, administrator: bool = False, bot: bool = False):
        self.id = member_id
        self.name = name
        self.display_name = name
        self.mention = f"<@{member_id}>"
        self.roles = list(role_list or [])
        self.guild_permissions = FakePermissions(administrator=administrator)
        self.bot = bot
        self.forbidden_on_add = False

    async def add_roles(self, *new_roles, reason=None):
        if self.forbidden_on_add:
            raise discord.Forbidden(_DummyResp(), "Missing Permissions")
        for r in new_roles:
            if r not in self.roles:
                self.roles.append(r)

    async def remove_roles(self, *old_roles, reason=None):
        self.roles = [r for r in self.roles if r not in old_roles]


class _DummyResp:
    status = 403
    reason = "Forbidden"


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
        msg = FakeMessage(self.id + 1000, self.channel, self.guild.me, content or "")
        self.replies.append((content, kwargs))
        return msg


class FakeChannel:
    def __init__(self, channel_id: int, guild):
        self.id = channel_id
        self.guild = guild
        self.messages = {}

    async def fetch_message(self, msg_id: int):
        return self.messages[msg_id]


class FakeGuild:
    def __init__(self, guild_id: int, name: str = "Test Guild", manage_roles: bool = True):
        self.id = guild_id
        self.name = name
        self.roles = [FakeRole(1, "@everyone")]
        self._next_role_id = 100
        self.members = {}
        self.me = FakeMember(9999, "HigharchBot", bot=True)
        self.me.guild_permissions = FakePermissions(administrator=False, manage_roles=manage_roles)
        self.forbid_create_role = False

    def get_role(self, role_id: int):
        return next((r for r in self.roles if r.id == role_id), None)

    def get_member(self, member_id: int):
        return self.members.get(member_id)

    async def create_role(self, *, name: str, colour=None, color=None, mentionable: bool = False, reason=None, **kwargs):
        if self.forbid_create_role:
            raise discord.Forbidden(_DummyResp(), "Missing Permissions")
        self._next_role_id += 1
        role = FakeRole(self._next_role_id, name, colour=colour or color)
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
    db.DB_PATH = tmp_path / "roles_test.db"
    db.init_db()


@pytest.mark.asyncio
async def test_ensure_monarch_role_creates_and_reuses(tmp_path):
    _setup(tmp_path)
    guild = FakeGuild(2001)

    role, warn = await roles.ensure_monarch_role(guild)
    assert warn is None
    assert role is not None
    assert role.name == "Monarch"
    assert role.colour.value == 0xF59E0B
    assert db.get_guild_settings("2001")["verify_role_id"] == str(role.id)

    role2, warn2 = await roles.ensure_monarch_role(guild)
    assert warn2 is None
    assert role2.id == role.id
    assert len([r for r in guild.roles if r.name.lower() == "monarch"]) == 1


def test_is_authorized_verifier_rejects_non_monarch_admin(tmp_path):
    _setup(tmp_path)
    monarch_role = FakeRole(101, "Monarch")
    admin_without_monarch = FakeMember(10, "AdminGuy", role_list=[], administrator=True)
    monarch_member = FakeMember(11, "MonarchGuy", role_list=[monarch_role], administrator=False)
    cfg = {"verify_role_id": "101"}

    assert tracker.is_authorized_verifier(admin_without_monarch, cfg) is False
    assert tracker.is_authorized_verifier(monarch_member, cfg) is True


@pytest.mark.asyncio
async def test_sync_member_rank_progression_and_no_duplicates(tmp_path):
    _setup(tmp_path)
    guild = FakeGuild(2002)
    member = FakeMember(42, "Builder")
    guild.members[42] = member
    user = db.create_user("42", "HA-4200", "Builder", "IIT", "CS")

    def _add_verified_posts(count: int):
        for i in range(count):
            pid = db.record_post(
                "42", "HA-4200", f"Proj {i}", "A sufficiently long description over sixty characters for project tracking.",
                "ch1", guild_id="2002", message_id=f"msg_{len(guild.roles)}_{i}_{db.get_user_project_count('42', '2002', False)}"
            )
            db.verify_post(pid, "monarch_1")

    _add_verified_posts(10)
    res10 = await roles.sync_member_rank(guild, member, user)
    assert [t["rank_key"] for t in res10.newly_awarded] == ["rising"]
    assert res10.current_tier["rank_key"] == "rising"
    assert [r.name for r in member.roles] == ["Rising Builder"]

    # 11th post should NOT re-unlock Rising Builder
    _add_verified_posts(1)
    res11 = await roles.sync_member_rank(guild, member, user)
    assert res11.newly_awarded == []
    assert [r.name for r in member.roles] == ["Rising Builder"]

    # Climb to 20 -> replaces Rising Builder with Skilled Builder
    _add_verified_posts(9)
    res20 = await roles.sync_member_rank(guild, member, user)
    assert [t["rank_key"] for t in res20.newly_awarded] == ["skilled"]
    assert [r.name for r in member.roles] == ["Skilled Builder"]

    # Climb to 30 -> replaces Skilled Builder with Elite Builder
    _add_verified_posts(10)
    res30 = await roles.sync_member_rank(guild, member, user)
    assert [t["rank_key"] for t in res30.newly_awarded] == ["elite"]
    assert [r.name for r in member.roles] == ["Elite Builder"]

    # Check stacking mode keeps all earned roles
    db.set_guild_rank_options("2002", stack_roles=True)
    res_stack = await roles.sync_member_rank(guild, member, user)
    assert sorted(r.name for r in member.roles) == ["Elite Builder", "Rising Builder", "Skilled Builder"]
    assert res_stack.newly_awarded == []


@pytest.mark.asyncio
async def test_forbidden_role_operations_do_not_crash(tmp_path):
    _setup(tmp_path)
    guild = FakeGuild(2003)
    guild.forbid_create_role = True
    role, warn = await roles.ensure_monarch_role(guild)
    assert role is None
    assert warn is not None

    member = FakeMember(77, "BlockedUser")
    user = db.create_user("77", "HA-7777", "Blocked", "NIT", "ECE")
    for i in range(10):
        pid = db.record_post("77", "HA-7777", f"P{i}", "X" * 70, "ch1", guild_id="2003", message_id=f"m{i}")
        db.verify_post(pid, "monarch_1")

    res = await roles.sync_member_rank(guild, member, user)
    assert res.warning is not None
    assert res.newly_awarded == []


@pytest.mark.asyncio
async def test_handle_raw_reaction_add_requires_monarch_and_syncs_rank(tmp_path):
    _setup(tmp_path)
    guild = FakeGuild(2004)
    channel = FakeChannel(3001, guild)
    client = FakeClient(guild, channel)

    monarch_role, _ = await roles.ensure_monarch_role(guild)
    author = FakeMember(51, "Author")
    admin_only = FakeMember(52, "PlainAdmin", role_list=[], administrator=True)
    monarch_user = FakeMember(53, "TrueMonarch", role_list=[monarch_role], administrator=False)
    guild.members.update({51: author, 52: admin_only, 53: monarch_user})

    user = db.create_user("51", "HA-5151", "Author", "IIT", "AI")
    for i in range(9):
        pid = db.record_post("51", "HA-5151", f"Old {i}", "D" * 70, "3001", guild_id="2004", message_id=f"old{i}")
        db.verify_post(pid, "53")

    target_msg = FakeMessage(9001, channel, author, "HA-5151")
    channel.messages[9001] = target_msg
    db.record_post("51", "HA-5151", "Milestone 10", "D" * 70, "3001", guild_id="2004", message_id="9001")

    # Plain admin without Monarch role cannot verify
    rejected = await tracker.handle_raw_reaction_add(
        client, FakePayload(2004, 3001, 9001, 52, "\u2705", member=admin_only)
    )
    assert rejected is False
    assert db.get_post_by_message_id("9001")["verified"] == 0

    # Monarch approves -> post verified + Rising Builder assigned
    approved = await tracker.handle_raw_reaction_add(
        client, FakePayload(2004, 3001, 9001, 53, "\u2705", member=monarch_user)
    )
    assert approved is True
    assert db.get_post_by_message_id("9001")["verified"] == 1
    assert any(r.name == "Rising Builder" for r in author.roles)
    assert user["unique_id"] == "HA-5151"
