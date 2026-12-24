import sqlite3
import pytest

import db


def _setup(tmp_path):
    db.DB_PATH = tmp_path / "wom_bc_test.db"
    db.init_db()


def test_wal_mode_and_wom_channel_setting(tmp_path):
    _setup(tmp_path)

    with sqlite3.connect(db.DB_PATH) as conn:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert str(mode).lower() == "wal"

    cfg = db.get_guild_settings("7001")
    assert cfg["wom_channel_id"] == ""

    db.set_guild_wom_channel("7001", "888999")
    assert db.get_guild_settings("7001")["wom_channel_id"] == "888999"


def test_add_user_xp_and_ranked_users_ordering(tmp_path):
    _setup(tmp_path)
    db.create_user("u1", "HA-1001", "Alice", "MIT", "CS")
    db.create_user("u2", "HA-1002", "Bob", "IIT", "ECE")
    db.add_user_xp("u1", 20)
    db.add_user_xp("u2", 35)

    ranked = db.get_all_ranked_users()
    assert [r["discord_id"] for r in ranked] == ["u2", "u1"]
    assert ranked[0]["xp"] == 35
    assert ranked[1]["xp"] == 20


def test_build_club_id_linking_uniqueness_and_unlink(tmp_path):
    _setup(tmp_path)

    with pytest.raises(db.BuildClubError):
        db.normalize_build_club_id("bad id with space")

    link = db.set_build_club_id("7001", "u1", "bcl-aot-0154", club_name="Alpha")
    assert link["build_club_id"] == "BCL-AOT-0154"
    assert link["club_name"] == "Alpha"

    # Uniqueness enforced per guild
    with pytest.raises(db.BuildClubError):
        db.set_build_club_id("7001", "u2", "BCL-AOT-0154")

    # Different guild allowed
    link_other = db.set_build_club_id("7002", "u2", "BCL-AOT-0154")
    assert link_other["build_club_id"] == "BCL-AOT-0154"

    assert db.get_build_club_link("7001", "u1")["build_club_id"] == "BCL-AOT-0154"
    assert db.get_link_by_build_club_id("7001", "bcl-aot-0154")["discord_id"] == "u1"
    assert len(db.list_build_club_links("7001")) == 1

    assert db.clear_build_club_id("7001", "u1") is True
    assert db.get_build_club_link("7001", "u1") is None

    db.set_build_club_id("7001", "u2", "BCL-XYZ-0001")
    assert db.admin_unlink_build_club("7001", build_club_id="bcl-xyz-0001") == 1
    assert db.list_build_club_links("7001") == []
