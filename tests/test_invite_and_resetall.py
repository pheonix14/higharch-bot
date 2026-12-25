from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import discord
import pytest

import commands
import db
import dc
import main as entrypoint
import slash


class FakeResponse:
    def __init__(self, owner):
        self._owner = owner
        self._done = False

    def is_done(self):
        return self._done

    async def send_message(self, content=None, **kwargs):
        self._done = True
        self._owner.responses.append({"content": content, **kwargs})

    async def edit_message(self, content=None, **kwargs):
        self._done = True
        self._owner.edits.append({"content": content, **kwargs})


class FakeInteraction:
    def __init__(self, user, guild=None, channel_id: int = 101, command=None):
        self.user = user
        self.guild = guild
        self.guild_id = guild.id if guild is not None else None
        self.channel_id = channel_id
        self.command = command
        self.extras = {}
        self.response = FakeResponse(self)
        self.responses = []
        self.edits = []


class FakeMessage:
    def __init__(self, author, content: str, guild=None, channel_id: int = 101):
        self.id = 4001
        self.author = author
        self.guild = guild
        self.channel = SimpleNamespace(id=channel_id)
        self.content = content
        self.mentions = []
        self.attachments = []
        self.replies = []

    async def reply(self, content=None, **kwargs):
        self.replies.append({"content": content, **kwargs})
        return self


class FakeBot:
    def __init__(self, owner_id: int):
        self.user = SimpleNamespace(id=9999, mention="<@9999>")
        self._owner_id = owner_id

    async def application_info(self):
        return SimpleNamespace(owner=SimpleNamespace(id=self._owner_id), team=None)


def _setup(tmp_path):
    db.DB_PATH = tmp_path / "resetall_test.db"
    db.init_db()


def _seed_sample_data():
    db.create_user("101", "HA-1010", "Alice", "MIT", "CS")
    db.set_guild_bot_channel("5001", "6001")
    db.set_guild_build_channel("5001", "ub", "6002")
    db.upsert_rank_tier("5001", "rising", threshold=5)
    db.set_college_drive_link("5001", "MIT", "https://drive.google.com/drive/folders/abc")
    db.set_sticky_format_message("5001", "6002", "7001")
    db.set_build_club_id("5001", "101", "BCL-MIT-0101")
    pid = db.record_post("101", "HA-1010", "A clean test build.", "6002", title="Build One", guild_id="5001", message_id="8001")
    db.verify_post(pid, "999")
    db.record_awarded_rank("5001", "101", "rising", 1)
    db.claim_first_rank_achievement("5001", "rising", "101", 1)
    status, _ = db.purchase_shop_item("101", "frame_ember", 100, "frame", "ember")
    assert status == "purchased"
    db.mark_rank_period_posted("5001", "daily", "2026-12-25")


def test_invite_urls_use_valid_oauth2_query_separator(monkeypatch):
    monkeypatch.setenv("DISCORD_CLIENT_ID", "1585565222419038343")
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)

    for url in (commands.build_invite_url(), commands.build_invite_url("1585565222419038343"), entrypoint.log_invite_url()):
        parsed = urlparse(url)
        assert parsed.scheme == "https"
        assert parsed.netloc == "discord.com"
        assert parsed.path == "/oauth2/authorize"
        assert "|" not in parsed.path
        qs = parse_qs(parsed.query)
        assert qs["client_id"] == ["1585565222419038343"]
        assert qs["permissions"] == ["275146460224"]
        assert qs["scope"] == ["bot applications.commands"]


def test_db_reset_user_records_clears_activity_and_preserves_guild_config(tmp_path):
    _setup(tmp_path)
    _seed_sample_data()

    deleted = db.reset_user_records()
    assert deleted["users"] == 1
    assert deleted["posts"] == 1
    assert deleted["build_club_links"] == 1
    assert deleted["user_awarded_ranks"] == 1
    assert deleted["first_rank_achievements"] == 1
    assert deleted["user_shop_items"] == 1
    assert deleted["rank_period_posts"] == 1

    assert db.get_user("101") is None
    assert db.get_all_user_posts("101") == []
    assert db.get_build_club_link("5001", "101") is None
    assert db.get_awarded_rank_keys("5001", "101") == set()
    assert db.get_shop_inventory("101") == set()
    assert db.rank_period_was_posted("5001", "daily", "2026-12-25") is False
    assert db.claim_first_rank_achievement("5001", "rising", "202", 1) is True

    # Auto-increment sequence for posts was reset so new post ID starts at 1 again.
    new_pid = db.record_post("202", "HA-2020", "After reset", "6002", title="Fresh Post", guild_id="5001") if db.create_user("202", "HA-2020", "Bob", "MIT", "CS") else None
    assert new_pid == 1

    # Server channel, rank tier, college folder, and sticky config remain intact.
    cfg = db.get_guild_settings("5001")
    assert cfg["bot_channel_id"] == "6001"
    assert cfg["build_self_channel_id"] == "6002"
    assert db.get_rank_tiers("5001")[0]["threshold"] == 5
    assert db.get_college_drive_link("5001", "MIT") is not None
    assert db.get_sticky_format_message("5001", "6002") == "7001"


@pytest.mark.asyncio
async def test_resetall_rejects_non_owner_even_guild_admin(tmp_path):
    _setup(tmp_path)
    _seed_sample_data()
    bot = FakeBot(owner_id=1)
    guild = SimpleNamespace(id=5001, name="Test Guild")
    admin_not_owner = SimpleNamespace(
        id=2,
        mention="<@2>",
        guild_permissions=SimpleNamespace(administrator=True, manage_guild=True),
    )

    msg = FakeMessage(admin_not_owner, "!resetall", guild=guild, channel_id=6001)
    assert commands.extract_prefix_command("!resetall", "!") == "resetall"
    await commands.handle_command(bot, msg, "resetall")
    assert len(msg.replies) == 1
    assert "only the bot owner" in msg.replies[0]["content"].lower()
    assert db.get_user("101") is not None


@pytest.mark.asyncio
async def test_resetall_owner_confirmation_cancel_and_confirm_flow(tmp_path):
    _setup(tmp_path)
    _seed_sample_data()
    bot = FakeBot(owner_id=1)
    owner = SimpleNamespace(id=1, mention="<@1>")
    other = SimpleNamespace(id=2, mention="<@2>")

    # Prefix command prompts with "Are you sure?" view and does not delete yet.
    msg = FakeMessage(owner, "!resetall")
    await commands.handle_command(bot, msg, "resetall")
    assert len(msg.replies) == 1
    assert "are you sure" in msg.replies[0]["content"].lower()
    assert "all servers" in msg.replies[0]["content"].lower()
    assert "first rank achievements" in msg.replies[0]["content"].lower()
    view = msg.replies[0]["view"]
    assert db.get_user("101") is not None

    # Another user clicking confirm is rejected and deletes nothing.
    intr_other = FakeInteraction(other)
    await view.confirm_reset.callback(intr_other)
    assert intr_other.responses and "only the bot owner" in intr_other.responses[0]["content"].lower()
    assert db.get_user("101") is not None

    # Owner clicking cancel keeps all records and stops the view so timeout does not re-attach buttons.
    intr_cancel = FakeInteraction(owner)
    await view.cancel_reset.callback(intr_cancel)
    assert intr_cancel.edits and "cancel" in intr_cancel.edits[0]["content"].lower()
    assert view.is_finished() is True
    assert db.get_user("101") is not None

    # Slash command /resetall rejects non-owner (even guild admin) and allows owner confirm.
    real_client = discord.Client(intents=discord.Intents.default())
    real_client.application_info = bot.application_info
    tree = slash.setup_slash_commands(real_client)
    reset_cmd = tree.get_command("resetall")
    assert reset_cmd is not None

    guild_admin = SimpleNamespace(
        id=2,
        mention="<@2>",
        guild_permissions=SimpleNamespace(administrator=True, manage_guild=True),
    )
    intr_non_owner_slash = FakeInteraction(
        guild_admin,
        guild=SimpleNamespace(id=5001, name="Test Guild"),
        channel_id=6001,
        command=reset_cmd,
    )
    assert await tree.interaction_check(intr_non_owner_slash) is True
    await reset_cmd.callback(intr_non_owner_slash)
    assert "only the bot owner" in intr_non_owner_slash.responses[0]["content"].lower()

    intr_slash = FakeInteraction(owner, guild=SimpleNamespace(id=5001, name="Test Guild"), channel_id=9999, command=reset_cmd)
    intr_slash.original_response = lambda: _async_val(FakeMessage(owner, "orig"))
    assert await tree.interaction_check(intr_slash) is True
    assert intr_slash.extras.get("higharch_owner_verified") is True
    await reset_cmd.callback(intr_slash)
    assert len(intr_slash.responses) == 1
    assert "are you sure" in intr_slash.responses[0]["content"].lower()
    slash_view = intr_slash.responses[0]["view"]
    assert slash_view.message is not None

    intr_confirm = FakeInteraction(owner)
    await slash_view.confirm_reset.callback(intr_confirm)
    assert intr_confirm.edits
    assert "deleted" in intr_confirm.edits[0]["content"].lower()
    assert slash_view.is_finished() is True
    assert db.get_user("101") is None
    assert db.get_guild_settings("5001")["bot_channel_id"] == "6001"

    # Re-entering confirm after completion must not execute a second wipe.
    db.create_user("303", "HA-3030", "ReCreated", "MIT", "CS")
    intr_double = FakeInteraction(owner)
    await slash_view.confirm_reset.callback(intr_double)
    assert db.get_user("303") is not None


async def _async_val(val):
    return val


@pytest.mark.asyncio
async def test_resetall_team_owner_only_and_mention_dispatch_and_error_handling(tmp_path):
    _setup(tmp_path)
    _seed_sample_data()

    team_owner = SimpleNamespace(id=10, mention="<@10>")
    read_only_member = SimpleNamespace(
        id=11,
        mention="<@11>",
        role=discord.TeamMemberRole.read_only,
        membership_state=discord.TeamMembershipState.accepted,
    )
    developer_member = SimpleNamespace(
        id=12,
        mention="<@12>",
        role=discord.TeamMemberRole.developer,
        membership_state=discord.TeamMembershipState.accepted,
    )
    team = SimpleNamespace(owner_id=10, members=[read_only_member, developer_member])

    bot_user = SimpleNamespace(id=9999, mention="<@9999>")
    client = SimpleNamespace(
        user=bot_user,
        application_info=lambda: _async_val(SimpleNamespace(owner=None, team=team)),
    )

    # Read-only and developer team members are NOT the team/bot owner.
    for non_owner in (read_only_member, developer_member):
        m = FakeMessage(non_owner, "<@9999> resetall")
        m.mentions = [bot_user]
        await dc._dispatch_message(client, m)
        assert "only the bot owner" in m.replies[0]["content"].lower()

    # Team owner dispatching via @bot mention succeeds cleanly.
    m_owner = FakeMessage(team_owner, "<@9999> resetall")
    m_owner.mentions = [bot_user]
    await dc._dispatch_message(client, m_owner)
    assert "are you sure" in m_owner.replies[0]["content"].lower()

    # application_info() failure fails closed with explicit verification error (not fake "not owner").
    failing_client = SimpleNamespace(user=bot_user, application_info=lambda: _raise_runtime())
    m_err = FakeMessage(team_owner, "<@9999> resetall")
    m_err.mentions = [bot_user]
    await dc._dispatch_message(failing_client, m_err)
    assert "could not verify" in m_err.replies[0]["content"].lower()


async def _raise_runtime():
    raise RuntimeError("discord unavailable")


@pytest.mark.asyncio
async def test_resetall_timeout_db_error_and_channel_lock_symmetry(tmp_path, monkeypatch):
    _setup(tmp_path)
    _seed_sample_data()
    bot = FakeBot(owner_id=1)
    owner = SimpleNamespace(id=1, mention="<@1>")
    non_owner = SimpleNamespace(id=2, mention="<@2>")
    guild = SimpleNamespace(id=5001, name="Test Guild")

    # 1. Timeout after cancel/confirm must not edit message to re-attach buttons.
    msg = FakeMessage(owner, "!resetall", guild=guild, channel_id=9999)
    await commands.handle_command(bot, msg, "resetall")
    view = msg.replies[0]["view"]
    edited_views = []
    view.message = SimpleNamespace(edit=lambda **kw: _async_val(edited_views.append(kw)))
    await view.cancel_reset.callback(FakeInteraction(owner))
    await view.on_timeout()
    assert edited_views == []

    # 2. Timeout before interaction disables buttons and updates message.
    msg2 = FakeMessage(owner, "!resetall", guild=guild, channel_id=9999)
    await commands.handle_command(bot, msg2, "resetall")
    view2 = msg2.replies[0]["view"]
    edited_views2 = []
    view2.message = SimpleNamespace(edit=lambda **kw: _async_val(edited_views2.append(kw)))
    await view2.on_timeout()
    assert len(edited_views2) == 1
    assert all(child.disabled for child in view2.children)

    # 3. DB error during confirm surfaces cleanly instead of crashing.
    msg3 = FakeMessage(owner, "!resetall", guild=guild, channel_id=9999)
    await commands.handle_command(bot, msg3, "resetall")
    view3 = msg3.replies[0]["view"]
    monkeypatch.setattr(db, "reset_user_records", lambda: (_ for _ in ()).throw(RuntimeError("db locked")))
    intr_err = FakeInteraction(owner)
    await view3.confirm_reset.callback(intr_err)
    assert intr_err.edits and "failed to reset" in intr_err.edits[0]["content"].lower()

    # 4. Non-owner in locked channel gets the same channel restriction on !resetall and /resetall.
    real_client = discord.Client(intents=discord.Intents.default())
    real_client.application_info = bot.application_info
    tree = slash.setup_slash_commands(real_client)
    reset_cmd = tree.get_command("resetall")

    m_locked = FakeMessage(non_owner, "!resetall", guild=guild, channel_id=9999)
    await commands.handle_command(bot, m_locked, "resetall")
    assert "restricted to <#6001>" in m_locked.replies[0]["content"]

    intr_locked = FakeInteraction(non_owner, guild=guild, channel_id=9999, command=reset_cmd)
    assert await tree.interaction_check(intr_locked) is False
    assert "restricted to <#6001>" in intr_locked.responses[0]["content"]


@pytest.mark.asyncio
async def test_resetall_concurrent_clicks_execute_reset_only_once(tmp_path, monkeypatch):
    import asyncio

    _setup(tmp_path)
    _seed_sample_data()
    owner = SimpleNamespace(id=1, mention="<@1>")

    async def slow_app_info():
        await asyncio.sleep(0.02)
        return SimpleNamespace(owner=SimpleNamespace(id=1), team=None)

    bot = SimpleNamespace(user=SimpleNamespace(id=9999, mention="<@9999>"), application_info=slow_app_info)
    msg = FakeMessage(owner, "!resetall")
    await commands.handle_command(bot, msg, "resetall")
    view = msg.replies[0]["view"]

    reset_calls = 0
    orig_reset = db.reset_user_records

    def counted_reset():
        nonlocal reset_calls
        reset_calls += 1
        return orig_reset()

    monkeypatch.setattr(db, "reset_user_records", counted_reset)

    intr_a = FakeInteraction(owner)
    intr_b = FakeInteraction(owner)
    await asyncio.gather(
        view.confirm_reset.callback(intr_a),
        view.confirm_reset.callback(intr_b),
    )
    assert reset_calls == 1
    assert len(intr_a.edits) + len(intr_b.edits) == 1
    assert len(intr_a.responses) + len(intr_b.responses) == 1
