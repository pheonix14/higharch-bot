import pytest

import commands
import db
import portfolio
import tracker


class FakeRole:
    def __init__(self, role_id: int, name: str):
        self.id = role_id
        self.name = name
        self.mention = f"<@&{role_id}>"


class FakeChannel:
    def __init__(self, channel_id: int):
        self.id = channel_id
        self.sent = []

    async def send(self, content=None, **kwargs):
        msg = FakeMessage(5555, self, None, content=content or "")
        self.last_msg = msg
        self.sent.append((content, kwargs))
        return msg


class FakeGuild:
    def __init__(self, guild_id: int):
        self.id = guild_id
        self.name = "Slash Guild"
        self.roles = [FakeRole(1, "@everyone")]
        self._next_id = 100

    def get_role(self, role_id: int):
        return next((r for r in self.roles if r.id == role_id), None)

    async def create_role(self, *, name: str, colour=None, mentionable: bool = False, reason=None, **kwargs):
        self._next_id += 1
        r = FakeRole(self._next_id, name)
        self.roles.append(r)
        return r


class FakeUser:
    def __init__(self, user_id: int, name: str):
        self.id = user_id
        self.name = name
        self.display_name = name
        self.mention = f"<@{user_id}>"
        self.roles = []
        self.display_avatar = None

    async def add_roles(self, *r, reason=None):
        self.roles.extend(r)

    async def remove_roles(self, *r, reason=None):
        self.roles = [x for x in self.roles if x not in r]


class FakeMessage:
    def __init__(self, msg_id: int, channel, author, content: str = ""):
        self.id = msg_id
        self.channel = channel
        self.guild = None
        self.author = author
        self.content = content
        self.reactions = []
        self.replies = []

    async def add_reaction(self, emoji):
        self.reactions.append(str(emoji))

    async def reply(self, content=None, **kwargs):
        msg = FakeMessage(self.id + 1, self.channel, self.author, content or "")
        self.replies.append({"content": content, "kwargs": kwargs})
        return msg


class FakeResponse:
    def __init__(self, owner):
        self._owner = owner
        self._done = False

    def is_done(self):
        return self._done

    async def defer(self, ephemeral: bool = False):
        self._done = True

    async def send_message(self, content=None, **kwargs):
        self._done = True
        self._owner.responses.append({"content": content, "kwargs": kwargs})


class FakeFollowup:
    def __init__(self, owner):
        self._owner = owner

    async def send(self, content=None, wait: bool = False, **kwargs):
        self._owner.followups.append({"content": content, "kwargs": kwargs})
        return FakeMessage(7777, self._owner.channel, self._owner.user, content or "")


class FakeInteraction:
    def __init__(self, user: FakeUser, guild: FakeGuild, channel: FakeChannel):
        self.user = user
        self.guild = guild
        self.guild_id = guild.id
        self.channel = channel
        self.channel_id = channel.id
        self.response = FakeResponse(self)
        self.followup = FakeFollowup(self)
        self.responses = []
        self.followups = []
        self._orig = FakeMessage(6666, channel, user, "")

    async def original_response(self):
        return self._orig


def _setup(tmp_path):
    db.DB_PATH = tmp_path / "slash_fixes.db"
    db.init_db()


@pytest.mark.asyncio
async def test_track_slash_post_works_with_msg_kwargs_and_rank_all_mode(tmp_path):
    _setup(tmp_path)
    guild = FakeGuild(8001)
    channel = FakeChannel(9001)
    user_obj = FakeUser(40, "SlashUser")
    db.create_user("40", "HA-4000", "SlashUser", "MIT", "CS")

    # 9 existing posts, 10th via /post in 'all' mode triggers both tracking reply + rank climb embed
    db.set_guild_rank_options("8001", count_mode="all")
    for i in range(9):
        db.record_post("40", "HA-4000", f"P{i}", "D" * 70, "9001", guild_id="8001", message_id=f"m{i}")

    interaction = FakeInteraction(user_obj, guild, channel)
    ok = await tracker.track_slash_post(
        interaction,
        title="Slash Milestone 10",
        description="Detailed slash submission description exceeding sixty characters cleanly.",
    )
    assert ok is True
    assert len(channel.sent) == 1
    assert len(interaction.followups) == 2
    assert interaction.followups[0]["kwargs"]["embed"] is not None
    assert "Your build is posted in" in interaction.followups[1]["content"]
    # Public channel embed message is bound for verification with pending reaction
    posts = db.get_all_user_posts("40")
    assert posts[-1]["message_id"] == "5555"
    assert "\u2611\ufe0f" in channel.last_msg.reactions


@pytest.mark.asyncio
async def test_notify_verifiers_does_not_reply_ping_muted_user(tmp_path):
    _setup(tmp_path)
    guild = FakeGuild(8002)
    channel = FakeChannel(9002)
    author = FakeUser(41, "MutedAuthor")
    db.create_user("41", "HA-4100", "MutedAuthor", "MIT", "CS")
    db.set_updates_muted("41", True)
    user_rec = db.get_user("41")

    msg = FakeMessage(3333, channel, author, "HA-4100")
    await tracker._notify_verifiers(channel, guild, author, "HA-4100", reply_target=msg, user_record=user_rec)
    assert len(msg.replies) == 1
    allowed = msg.replies[0]["kwargs"]["allowed_mentions"]
    assert allowed.replied_user is False
    assert allowed.users is False


def test_portfolio_rejects_unknown_format_and_respects_guild_thresholds(tmp_path):
    _setup(tmp_path)
    db.create_user("42", "HA-4200", "Builder42", "NIT", "CS")
    db.upsert_rank_tier("8003", "rising", threshold=15)
    for i in range(10):
        pid = db.record_post("42", "HA-4200", f"P{i}", "D" * 70, "9003", guild_id="8003", message_id=f"p{i}")
        db.verify_post(pid, "monarch_1")

    # 10 verified posts < custom threshold 15 -> should be "Builder", not hardcoded "Rising Builder"
    err, summary, _, _ = portfolio.build_portfolio_payload("42", guild_id="8003", fmt="md")
    assert err is None
    assert "Rank:** Builder" in summary

    # Unknown format parsed cleanly by commands._parse_portfolio_args -> rejected by build_portfolio_payload
    class BotDummy:
        user = type("U", (), {"id": 9999})()

    class MsgDummy:
        mentions = []

    _, parsed_fmt = commands._parse_portfolio_args(BotDummy(), MsgDummy(), "docx")
    assert parsed_fmt == "docx"
    err_fmt, _, _, _ = portfolio.build_portfolio_payload("42", guild_id="8003", fmt=parsed_fmt)
    assert err_fmt is not None and "Unsupported portfolio format" in err_fmt
