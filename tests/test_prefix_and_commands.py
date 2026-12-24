import discord
import pytest

import commands
import db
import dc
import slash


class FakePermissions:
    def __init__(self, administrator: bool = False, manage_guild: bool = False):
        self.administrator = administrator
        self.manage_guild = manage_guild


class FakeRole:
    def __init__(self, role_id: int, name: str, colour: discord.Colour | None = None):
        self.id = role_id
        self.name = name
        self.colour = colour or discord.Colour.default()
        self.mention = f"<@&{role_id}>"

    async def edit(self, **kwargs):
        if "colour" in kwargs:
            self.colour = kwargs["colour"]


class FakeMember:
    def __init__(self, member_id: int, name: str, administrator: bool = False):
        self.id = member_id
        self.name = name
        self.display_name = name
        self.mention = f"<@{member_id}>"
        self.roles = []
        self.guild_permissions = FakePermissions(administrator=administrator)
        self.bot = False

    async def add_roles(self, *roles_to_add, reason=None):
        self.roles.extend(roles_to_add)

    async def remove_roles(self, *roles_to_remove, reason=None):
        self.roles = [r for r in self.roles if r not in roles_to_remove]


class FakeGuild:
    def __init__(self, guild_id: int, name: str = "GuildX"):
        self.id = guild_id
        self.name = name
        self.roles = [FakeRole(1, "@everyone")]
        self._next_id = 100
        self.members = {}

    def get_role(self, role_id: int):
        return next((r for r in self.roles if r.id == role_id), None)

    def get_member(self, member_id: int):
        return self.members.get(member_id)

    async def create_role(self, *, name: str, colour=None, mentionable: bool = False, reason=None, **kwargs):
        self._next_id += 1
        role = FakeRole(self._next_id, name, colour=colour)
        self.roles.append(role)
        return role


class FakeChannel:
    def __init__(self, channel_id: int):
        self.id = channel_id


class FakeMessage:
    def __init__(self, author, guild, content: str, mentions=None):
        self.id = 12345
        self.author = author
        self.guild = guild
        self.channel = FakeChannel(555)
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
    db.DB_PATH = tmp_path / "cmd_test.db"
    db.init_db()


def test_extract_prefix_command_and_invite_permissions():
    assert commands.extract_prefix_command("!portfolio", "!") == "portfolio"
    assert commands.extract_prefix_command("!mute", "!") == "mute"
    assert commands.extract_prefix_command("!nickname Ace", "!") == "nickname Ace"
    assert commands.extract_prefix_command("!roles", "!") == "roles"
    assert commands.extract_prefix_command("!setuproles", "!") == "setuproles"
    assert commands.extract_prefix_command("?>portfolio md", "?>") == "portfolio md"
    assert commands.extract_prefix_command("!wow cool!", "!") is None
    assert commands.extract_prefix_command("!", "!") is None
    assert commands.extract_prefix_command("! mute", "!") is None

    invite = commands.build_invite_url()
    assert "permissions=275146460224" in invite


@pytest.mark.asyncio
async def test_dc_dispatch_routes_prefix_mute_nickname_and_portfolio(tmp_path):
    _setup(tmp_path)
    bot = FakeBot()
    guild = FakeGuild(6001)
    member = FakeMember(71, "User71")
    guild.members[71] = member

    db.create_user("71", "HA-7100", "Real71", "IIT", "CS")
    db.record_post("71", "HA-7100", "App One", "A long project description over sixty characters for portfolio testing.", "555", guild_id="6001")

    # Prefix nickname
    msg_nick = FakeMessage(member, guild, "!nickname Ace71")
    await dc._dispatch_message(bot, msg_nick)
    assert db.get_user("71")["nickname"] == "Ace71"
    assert "Ace71" in msg_nick.replies[0]["content"]

    # Prefix mute
    msg_mute = FakeMessage(member, guild, "!mute")
    await dc._dispatch_message(bot, msg_mute)
    assert db.get_user("71")["updates_muted"] == 1

    # Prefix portfolio returns PDF with nickname
    msg_port = FakeMessage(member, guild, "!portfolio")
    await dc._dispatch_message(bot, msg_port)
    assert msg_port.replies[0]["file"].filename == "portfolio_HA-7100.pdf"
    assert "Ace71" in msg_port.replies[0]["content"]


@pytest.mark.asyncio
async def test_admin_role_and_prefix_commands(tmp_path):
    _setup(tmp_path)
    bot = FakeBot()
    guild = FakeGuild(6002)
    admin = FakeMember(80, "Admin80", administrator=True)
    regular = FakeMember(81, "Reg81", administrator=False)

    # Regular user blocked from admin setup
    deny_msg = FakeMessage(regular, guild, "!setuproles")
    await commands.handle_command(bot, deny_msg, "setuproles")
    assert "administrator" in deny_msg.replies[0]["content"].lower()

    # Admin runs setuproles -> creates Monarch + 3 rank roles
    setup_msg = FakeMessage(admin, guild, "!setuproles")
    await commands.handle_command(bot, setup_msg, "setuproles")
    role_names = {r.name for r in guild.roles}
    assert {"Monarch", "Rising Builder", "Skilled Builder", "Elite Builder"}.issubset(role_names)

    # Admin customizes rank threshold & prefix
    set_rank_msg = FakeMessage(admin, guild, "!setrankrole rising #10B981 5")
    await commands.handle_command(bot, set_rank_msg, "setrankrole rising #10B981 5")
    tiers = {t["rank_key"]: t for t in db.get_rank_tiers("6002")}
    assert tiers["rising"]["color_hex"] == "#10B981"
    assert tiers["rising"]["threshold"] == 5

    prefix_msg = FakeMessage(admin, guild, "!setprefix ?")
    await commands.handle_command(bot, prefix_msg, "setprefix ?")
    assert db.get_guild_settings("6002")["prefix"] == "?"

    # Public roles command works for regular member
    roles_msg = FakeMessage(regular, guild, "?roles")
    await dc._dispatch_message(bot, roles_msg)
    embed = roles_msg.replies[0]["embed"]
    assert embed is not None
    assert "Monarch" in embed.fields[0].name
    assert embed.fields[0].value.startswith("<@&")


def test_slash_commands_include_new_commands():
    intents = discord.Intents.default()
    client = discord.Client(intents=intents)
    tree = slash.setup_slash_commands(client)
    registered = {cmd.name for cmd in tree.get_commands()}
    expected = {"portfolio", "roles", "setup_roles", "role_options", "set_rank_role", "set_prefix"}
    assert expected.issubset(registered)


def test_help_pages_cover_all_slash_and_prefix_commands():
    intents = discord.Intents.default()
    client = discord.Client(intents=intents)
    tree = slash.setup_slash_commands(client)
    registered_slash = {cmd.name for cmd in tree.get_commands()}

    pages = commands.build_help_pages(tag="@Higharch", prefix="?")
    assert len(pages) == 5
    combined = "\n".join(page.description or "" for page in pages)

    missing_slash = sorted(name for name in registered_slash if f"/{name}" not in combined)
    assert not missing_slash, f"Missing slash commands in help pages: {missing_slash}"

    expected_prefix = (
        "?register",
        "?profile",
        "?p",
        "?status",
        "?progress",
        "?pr",
        "?profile card",
        "?pc",
        "?pcc",
        "?posts",
        "?projects",
        "?portfolio",
        "?buildclubid",
        "?bcid",
        "?roles",
        "?rank",
        "?leaderboard",
        "?nickname",
        "?set nickname",
        "?mute",
        "?unmute",
        "?dm on",
        "?dm off",
        "?settings",
        "?ping",
        "?invite",
        "?help",
        "?setuproles",
        "?roleoptions",
        "?setrankrole",
        "?wom",
        "?buildclub",
        "?setprefix",
        "?setchannel",
        "?clearchannel",
        "?setrole",
        "?setemoji",
        "?serversettings",
    )
    missing_prefix = [item for item in expected_prefix if item not in combined]
    assert not missing_prefix, f"Missing prefix commands in help pages: {missing_prefix}"
    for idx, page in enumerate(pages, start=1):
        assert len(page.description or "") <= 2000
        assert page.footer.text == f"Page {idx} / {len(pages)}"
