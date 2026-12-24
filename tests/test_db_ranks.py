import db


def _setup_db(tmp_path):
    db.DB_PATH = tmp_path / "test_higharch.db"
    db.init_db()


def test_guild_settings_defaults_and_updates(tmp_path):
    _setup_db(tmp_path)

    cfg = db.get_guild_settings("1001")
    assert cfg["guild_id"] == "1001"
    assert cfg["prefix"] == "!"
    assert cfg["rank_roles_enabled"] == 1
    assert cfg["rank_count_mode"] == "verified"
    assert cfg["rank_stack_roles"] == 0

    db.set_guild_prefix("1001", "?")
    db.set_guild_rank_options("1001", enabled=False, count_mode="all", stack_roles=True)
    updated = db.get_guild_settings("1001")
    assert updated["prefix"] == "?"
    assert updated["rank_roles_enabled"] == 0
    assert updated["rank_count_mode"] == "all"
    assert updated["rank_stack_roles"] == 1


def test_rank_tiers_seed_defaults_and_upsert(tmp_path):
    _setup_db(tmp_path)

    tiers = db.get_rank_tiers("1001")
    assert [(t["rank_key"], t["role_name"], t["color_hex"], t["threshold"]) for t in tiers] == [
        ("rising", "Rising Builder", "#22C55E", 10),
        ("skilled", "Skilled Builder", "#3B82F6", 20),
        ("elite", "Elite Builder", "#A855F7", 30),
    ]

    updated = db.upsert_rank_tier(
        "1001",
        "rising",
        role_id="555123",
        color_hex="#10B981",
        threshold=12,
    )
    assert updated["role_id"] == "555123"
    assert updated["color_hex"] == "#10B981"
    assert updated["threshold"] == 12
    assert updated["role_name"] == "Rising Builder"


def test_project_counts_and_uncapped_all_posts(tmp_path):
    _setup_db(tmp_path)
    db.create_user("u1", "HA-1111", "Alice", "MIT", "CS")

    post_ids = []
    for idx in range(12):
        pid = db.record_post(
            discord_id="u1",
            unique_id="HA-1111",
            title=f"Project {idx + 1}",
            content=f"Detailed project description number {idx + 1} with plenty of characters to pass validation.",
            channel_id="ch1",
            guild_id="g1",
            message_id=f"m{idx + 1}",
        )
        post_ids.append(pid)

    for pid in post_ids[:7]:
        assert db.verify_post(pid, "monarch_1") is True

    assert db.get_user_project_count("u1", guild_id="g1", verified_only=True) == 7
    assert db.get_user_project_count("u1", guild_id="g1", verified_only=False) == 12

    all_posts = db.get_all_user_posts("u1")
    assert len(all_posts) == 12
    assert all_posts[0]["title"] == "Project 1"
    assert all_posts[-1]["title"] == "Project 12"


def test_awarded_ranks_are_idempotent(tmp_path):
    _setup_db(tmp_path)

    assert db.get_awarded_rank_keys("g1", "u1") == set()
    assert db.record_awarded_rank("g1", "u1", "rising", 10) is True
    assert db.record_awarded_rank("g1", "u1", "rising", 11) is False
    assert db.get_awarded_rank_keys("g1", "u1") == {"rising"}
