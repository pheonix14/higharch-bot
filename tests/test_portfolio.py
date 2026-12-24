import pymupdf
import pytest

import db
import portfolio


class FakeMember:
    def __init__(self, member_id: int, name: str):
        self.id = member_id
        self.name = name
        self.display_name = name


class FakeMessage:
    def __init__(self, author, guild_id: int = 5001):
        self.author = author
        self.guild = type("G", (), {"id": guild_id, "name": "Test Guild"})()
        self.replies = []

    async def reply(self, content=None, **kwargs):
        self.replies.append({"content": content, **kwargs})
        return self


def _setup(tmp_path):
    db.DB_PATH = tmp_path / "portfolio_test.db"
    db.init_db()


def test_portfolio_unregistered_and_empty_states(tmp_path):
    _setup(tmp_path)

    err, _, buf, _ = portfolio.build_portfolio_payload("999", bot_mention="@Higharch")
    assert err is not None
    assert "not registered" in err.lower()
    assert buf is None

    db.create_user("101", "HA-1001", "Alice", "MIT", "CS")
    err_empty, _, buf_empty, _ = portfolio.build_portfolio_payload("101", bot_mention="@Higharch")
    assert err_empty is not None
    assert "no tracked projects" in err_empty.lower()
    assert buf_empty is None


def test_portfolio_builds_pdf_md_txt_with_all_projects_and_nickname(tmp_path):
    _setup(tmp_path)
    db.create_user("102", "HA-2020", "OriginalName", "IIT", "BTech CS")
    db.set_nickname("102", "SuperNick")

    for idx in range(12):
        pid = db.record_post(
            discord_id="102",
            unique_id="HA-2020",
            title=f"Builder Project #{idx + 1}",
            content=(
                f"Full architectural writeup for project {idx + 1} 🚀 — includes async pipeline "
                f"and verification milestone notes exceeding sixty chars."
            ),
            attachments_count=1 if idx % 2 == 0 else 0,
            channel_id="ch1",
            guild_id="5001",
            message_id=f"m_{idx + 1}",
        )
        if idx < 10:
            db.verify_post(pid, "monarch_1")

    err, summary, pdf_buf, filename = portfolio.build_portfolio_payload(
        "102", guild_id="5001", fmt="pdf"
    )
    assert err is None
    assert filename == "portfolio_HA-2020.pdf"
    assert "12 project" in summary.lower()
    raw_pdf = pdf_buf.getvalue()
    assert raw_pdf.startswith(b"%PDF-")

    doc = pymupdf.open(stream=raw_pdf, filetype="pdf")
    full_text = "\n".join(page.get_text() for page in doc)
    assert "SuperNick" in full_text
    assert "HA-2020" in full_text
    assert "Rising Builder" in full_text
    for idx in range(12):
        assert f"Builder Project #{idx + 1}" in full_text
        assert f"Full architectural writeup for project {idx + 1}" in full_text

    # Markdown and plain text export
    _, _, md_buf, md_name = portfolio.build_portfolio_payload("102", guild_id="5001", fmt="md")
    assert md_name == "portfolio_HA-2020.md"
    md_text = md_buf.getvalue().decode("utf-8")
    assert "# Portfolio - SuperNick" in md_text
    assert "Builder Project #12" in md_text

    _, _, txt_buf, txt_name = portfolio.build_portfolio_payload("102", guild_id="5001", fmt="txt")
    assert txt_name == "portfolio_HA-2020.txt"
    txt_text = txt_buf.getvalue().decode("utf-8")
    assert "SuperNick" in txt_text
    assert "Builder Project #12" in txt_text


@pytest.mark.asyncio
async def test_handle_portfolio_replies_with_document_file(tmp_path):
    _setup(tmp_path)
    db.create_user("103", "HA-3030", "Bob", "NIT", "IT")
    db.set_nickname("103", "BobNick")
    db.record_post(
        discord_id="103",
        unique_id="HA-3030",
        title="Mesh Tool",
        content="A detailed description of the mesh diagnostic tool built for cluster routing.",
        channel_id="ch1",
        guild_id="5001",
    )

    msg = FakeMessage(FakeMember(103, "Bob"))
    await portfolio.handle_portfolio(msg)
    assert len(msg.replies) == 1
    reply = msg.replies[0]
    assert reply["file"] is not None
    assert reply["file"].filename == "portfolio_HA-3030.pdf"
    assert "BobNick" in reply["content"]
