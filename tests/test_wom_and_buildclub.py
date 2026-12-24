import discord
import pytest

import buildclub
import db
import dc
import portfolio
import profile
import slash


class FakePermissions:
    def __init__(self, administrator: bool = False):
        self.administrator = administrator


class FakeChannel:
    def __init__(self, channel_id: int, name: str = "general"):
        self.id = channel_id
        self.name = name


class FakeMember:
    def __init__(self, member_id: int, name: str, administrator: bool = False):
        self.id = member_id
        self.name = name
        self.display_name = name
        self.mention = f"<@{member_id}>"
        self.guild_permissions = FakePermissions(administrator=administrator)
        self.roles = []
        self.bot = False
        self.display_avatar = None


class FakeGuild:
    def __init__(self, guild_id: int, name: str = "BuildClub Server"):
        self.id = guild_id
        self.name = name
        self.members = {}
        self.channels = {}
        self.roles = []

    def get_member(self, member_id: int):
        return self.members.get(member_id)

    def get_channel(self, channel_id: int):
        return self.channels.get(channel_id)


class FakeMessage:
    def __init__(self, author, guild, channel, content: str, mentions=None):
        self.id = 4444
        self.author = author
        self.guild = guild
        self.channel = channel
        self.content = content
        self.mentions = list(mentions or [])
        self.attachments = []
        self.replies = []

    async def reply(self, content=None, **kwargs):
        self.replies.append({"content": content, **kwargs})
        return self


class FakeBot:
    def __init__(self):
        self.user = type("U", (), {"id": 9999, "mention": "<@9999>"})()


def _setup(tmp_path):
    db.DB_PATH = tmp_path / "wom_bc_cmd.db"
    db.init_db()


@pytest.mark.asyncio
async def test_prefix_wom_channel_command_and_admin_guard(tmp_path):
    _setup(tmp_path)
    bot = FakeBot()
    guild = FakeGuild(9500)
    ch_main = FakeChannel(9501)
    ch_wom = FakeChannel(9502, "wall-of-monarch")
    guild.channels[9501] = ch_main
    guild.channels[9502] = ch_wom
    admin = FakeMember(1, "Admin", administrator=True)
    member = FakeMember(2, "Member", administrator=False)

    # Non-admin blocked from changing WOM channel
    deny_msg = FakeMessage(member, guild, ch_main, "!wom 9502")
    await dc._dispatch_message(bot, deny_msg)
    assert "administrator" in deny_msg.replies[0]["content"].lower()
    assert db.get_guild_settings("9500")["wom_channel_id"] == ""

    # Admin sets numeric channel ID via prefix wom
    ok_msg = FakeMessage(admin, guild, ch_main, "!wom 9502")
    await dc._dispatch_message(bot, ok_msg)
    assert db.get_guild_settings("9500")["wom_channel_id"] == "9502"
    assert "<#9502>" in ok_msg.replies[0]["content"]

    # Admin sets via #mention and clears
    mention_msg = FakeMessage(admin, guild, ch_main, "!wom <#9501>")
    await dc._dispatch_message(bot, mention_msg)
    assert db.get_guild_settings("9500")["wom_channel_id"] == "9501"

    clear_msg = FakeMessage(admin, guild, ch_main, "!wom clear")
    await dc._dispatch_message(bot, clear_msg)
    assert db.get_guild_settings("9500")["wom_channel_id"] == ""


@pytest.mark.asyncio
async def test_prefix_buildclubid_and_admin_controls(tmp_path):
    _setup(tmp_path)
    bot = FakeBot()
    guild = FakeGuild(9600)
    ch = FakeChannel(9601)
    admin = FakeMember(10, "Admin10", administrator=True)
    user1 = FakeMember(11, "User11")
    user2 = FakeMember(12, "User12")
    guild.members.update({10: admin, 11: user1, 12: user2})

    db.create_user("11", "HA-1111", "UserEleven", "MIT", "CS")
    db.record_post("11", "HA-1111", "Club App", "Detailed project description over sixty characters for portfolio check.", "9601", guild_id="9600")

    # Link via prefix buildclubid
    m_link = FakeMessage(user1, guild, ch, "!buildclubid bcl-aot-0154")
    await dc._dispatch_message(bot, m_link)
    embed = m_link.replies[0]["embed"]
    assert isinstance(embed, discord.Embed)
    assert "BCL-AOT-0154" in embed.description
    assert db.get_build_club_link("9600", "11")["build_club_id"] == "BCL-AOT-0154"

    # Build Club ID shows up in profile and portfolio
    prof_text = profile.build_profile_text("11", guild_id="9600")
    assert "BCL-AOT-0154" in prof_text
    _, summary, md_buf, _ = portfolio.build_portfolio_payload("11", guild_id="9600", fmt="md")
    assert "BCL-AOT-0154" in md_buf.getvalue().decode("utf-8")
    assert summary is not None

    # Duplicate ID rejected cleanly for user2
    m_dup = FakeMessage(user2, guild, ch, "!buildclubid BCL-AOT-0154")
    await dc._dispatch_message(bot, m_dup)
    assert "already linked" in m_dup.replies[0]["embed"].description.lower()

    # Admin links user2 and inspects links
    m_admin_link = FakeMessage(admin, guild, ch, "!buildclub link <@12> BCL-AOT-0200", mentions=[user2])
    await dc._dispatch_message(bot, m_admin_link)
    assert db.get_build_club_link("9600", "12")["build_club_id"] == "BCL-AOT-0200"

    m_links = FakeMessage(admin, guild, ch, "!buildclub links")
    await dc._dispatch_message(bot, m_links)
    assert "BCL-AOT-0154" in m_links.replies[0]["embed"].description
    assert "BCL-AOT-0200" in m_links.replies[0]["embed"].description

    # User1 clears their link
    m_clear = FakeMessage(user1, guild, ch, "!buildclubid clear")
    await dc._dispatch_message(bot, m_clear)
    assert db.get_build_club_link("9600", "11") is None


def test_slash_commands_include_wom_and_buildclub(tmp_path):
    _setup(tmp_path)
    assert hasattr(buildclub, "handle_buildclubid")
    client = discord.Client(intents=discord.Intents.default())
    tree = slash.setup_slash_commands(client)
    names = {c.name for c in tree.get_commands()}
    assert {"wom", "buildclubid", "buildclub"}.issubset(names)
