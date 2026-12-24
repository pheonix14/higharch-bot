"""Portfolio document generator (.pdf, .md, .txt) for all user-built projects."""

from datetime import datetime, timezone
import io

import discord

from _utils import is_set as _is_set
from _utils import optional_import

try:
    from fpdf import FPDF
except ImportError:
    FPDF = None

db = optional_import("db")
roles_mgr = optional_import("roles")
taskq = optional_import("taskq")

_PDF_CHAR_REPLACEMENTS = str.maketrans({
    "\u2014": "--",
    "\u2013": "-",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2022": "*",
    "\u2026": "...",
    "\u00a0": " ",
})


def _pdf_safe(text: str) -> str:
    normalized = (text or "").translate(_PDF_CHAR_REPLACEMENTS)
    return normalized.encode("latin-1", errors="ignore").decode("latin-1").strip()


def _resolve_display_name(user_record: dict) -> str:
    if db is not None and hasattr(db, "get_display_name"):
        return db.get_display_name(user_record)
    nick = (user_record.get("nickname") or "").strip()
    return nick if nick else user_record["name"]


def _resolve_rank_label(user_record: dict, posts: list[dict], guild_id: str | int | None) -> str:
    if roles_mgr is not None and guild_id is not None:
        _, current_tier, _, _ = roles_mgr.get_user_rank_progress(user_record["discord_id"], guild_id)
        return current_tier["role_name"] if current_tier is not None else "Builder"
    verified_count = sum(1 for p in posts if p.get("verified"))
    if verified_count >= 30:
        return "Elite Builder"
    if verified_count >= 20:
        return "Skilled Builder"
    if verified_count >= 10:
        return "Rising Builder"
    return "Builder"


def _resolve_build_club_id(user_record: dict, guild_id: str | int | None) -> str | None:
    if db is None or guild_id is None or not hasattr(db, "get_build_club_link"):
        return None
    link = db.get_build_club_link(str(guild_id), str(user_record["discord_id"]))
    return link["build_club_id"] if link else None


def _build_counts(posts: list[dict]) -> tuple[int, int]:
    self_built = sum(1 for post in posts if post.get("build_type") == "self-built")
    guided = sum(1 for post in posts if post.get("build_type") == "guided")
    return self_built, guided


def _project_kind(post: dict) -> str:
    return {
        "self-built": "Unique Self-Built",
        "guided": "Completed Guided",
    }.get(post.get("build_type"), "Uncategorized")


def build_portfolio_markdown(
    user_record: dict,
    posts: list[dict],
    rank_label: str = "Builder",
    build_club_id: str | None = None,
) -> str:
    """Render a Markdown document listing a user's profile and all built projects."""
    display_name = _resolve_display_name(user_record)
    verified_count = sum(1 for p in posts if p.get("verified"))
    self_built_count, guided_count = _build_counts(posts)
    lines = [
        f"# Portfolio - {display_name}",
        "",
        f"- **Unique ID:** `{user_record['unique_id']}`",
        f"- **Rank:** {rank_label}",
        f"- **Total Projects:** {len(posts)} ({verified_count} Monarch-Verified)",
        f"- **Build Types:** {self_built_count} unique self-built | {guided_count} completed guided",
        f"- **XP:** {user_record.get('xp', 0)}",
    ]
    if build_club_id:
        lines.append(f"- **Build Club ID:** `{build_club_id}`")
    if _is_set(user_record.get("college")):
        lines.append(f"- **College:** {user_record['college']}")
    if _is_set(user_record.get("course")):
        lines.append(f"- **Course:** {user_record['course']}")
    lines.extend(["", "## Built Projects", ""])

    for idx, post in enumerate(posts, start=1):
        title = (post.get("title") or "(Untitled)").strip()
        status = "Monarch-Verified" if post.get("verified") else "Pending Verification"
        kind = _project_kind(post)
        date_str = (post.get("created_at") or "")[:10] or "Unknown date"
        att = int(post.get("attachments_count") or 0)
        att_part = f" | Attachments: {att}" if att else ""
        desc = (post.get("content") or "").strip() or "(No description)"
        lines.extend([
            f"### {idx}. {title}",
            f"- **Build Type:** {kind} | **Status:** {status} | **Date:** {date_str}{att_part}",
            "",
            desc,
            "",
        ])
        if (post.get("tech_stack") or "").strip():
            lines.extend([f"**Tech Stack:** {post['tech_stack'].strip()}", ""])
    return "\n".join(lines).rstrip() + "\n"


def build_portfolio_text(
    user_record: dict,
    posts: list[dict],
    rank_label: str = "Builder",
    build_club_id: str | None = None,
) -> str:
    """Render a plain-text document listing a user's profile and all built projects."""
    display_name = _resolve_display_name(user_record)
    verified_count = sum(1 for p in posts if p.get("verified"))
    self_built_count, guided_count = _build_counts(posts)
    lines = [
        f"PORTFOLIO - {display_name} ({user_record['unique_id']})",
        "=" * 60,
        f"Rank: {rank_label}",
        f"Projects: {len(posts)} total ({verified_count} Monarch-Verified) | XP: {user_record.get('xp', 0)}",
        f"Build types: {self_built_count} unique self-built | {guided_count} completed guided",
    ]
    if build_club_id:
        lines.append(f"Build Club ID: {build_club_id}")
    if _is_set(user_record.get("college")):
        lines.append(f"College: {user_record['college']}")
    if _is_set(user_record.get("course")):
        lines.append(f"Course: {user_record['course']}")
    lines.extend(["", "BUILT PROJECTS", "-" * 60])

    for idx, post in enumerate(posts, start=1):
        title = (post.get("title") or "(Untitled)").strip()
        status = "Monarch-Verified" if post.get("verified") else "Pending"
        kind = _project_kind(post)
        date_str = (post.get("created_at") or "")[:10] or "Unknown date"
        att = int(post.get("attachments_count") or 0)
        att_part = f" | Attachments: {att}" if att else ""
        desc = (post.get("content") or "").strip() or "(No description)"
        lines.extend([
            f"{idx}. {title} [{kind} | {status}] ({date_str}{att_part})",
            f"   {desc}",
            "",
        ])
        if (post.get("tech_stack") or "").strip():
            lines.extend([f"   Tech Stack: {post['tech_stack'].strip()}", ""])
    return "\n".join(lines).rstrip() + "\n"


def build_portfolio_pdf(
    user_record: dict,
    posts: list[dict],
    rank_label: str = "Builder",
    build_club_id: str | None = None,
) -> io.BytesIO:
    """Render a formatted PDF document listing all projects built by the user."""
    if FPDF is None:
        raise RuntimeError("fpdf2 is not installed")

    display_name = _pdf_safe(_resolve_display_name(user_record)) or user_record["unique_id"]
    uid = _pdf_safe(user_record["unique_id"])
    verified_count = sum(1 for p in posts if p.get("verified"))
    self_built_count, guided_count = _build_counts(posts)

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Header banner
    pdf.set_fill_color(19, 27, 46)
    pdf.rect(0, 0, 210, 38, style="F")
    pdf.set_xy(14, 9)
    pdf.set_text_color(245, 158, 11)
    pdf.set_font("Helvetica", style="B", size=18)
    pdf.cell(0, 8, f"Portfolio - {display_name}", new_x="LMARGIN", new_y="NEXT")

    pdf.set_x(14)
    pdf.set_text_color(226, 232, 240)
    pdf.set_font("Helvetica", size=10)
    pdf.cell(
        0,
        6,
        f"ID: {uid}   |   Rank: {_pdf_safe(rank_label)}   |   Projects: {len(posts)} ({verified_count} verified)   |   XP: {user_record.get('xp', 0)}",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.set_x(14)
    pdf.set_font("Helvetica", size=9)
    pdf.cell(0, 5, f"Build types: {self_built_count} unique self-built | {guided_count} completed guided", new_x="LMARGIN", new_y="NEXT")

    meta_parts = []
    if build_club_id:
        meta_parts.append(f"Build Club ID: {_pdf_safe(build_club_id)}")
    if _is_set(user_record.get("college")):
        meta_parts.append(f"College: {_pdf_safe(str(user_record['college']))}")
    if _is_set(user_record.get("course")):
        meta_parts.append(f"Course: {_pdf_safe(str(user_record['course']))}")
    if meta_parts:
        pdf.set_x(14)
        pdf.cell(0, 5, "   |   ".join(meta_parts), new_x="LMARGIN", new_y="NEXT")

    pdf.set_y(45)
    pdf.set_text_color(15, 23, 42)
    pdf.set_font("Helvetica", style="B", size=13)
    pdf.cell(0, 8, "Built Projects", new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(203, 213, 225)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(4)

    for idx, post in enumerate(posts, start=1):
        title = _pdf_safe(post.get("title") or "(Untitled)") or "(Untitled)"
        status = "Monarch-Verified" if post.get("verified") else "Pending Verification"
        kind = _project_kind(post)
        date_str = _pdf_safe((post.get("created_at") or "")[:10] or "Unknown date")
        att = int(post.get("attachments_count") or 0)
        att_part = f" | Attachments: {att}" if att else ""
        desc = _pdf_safe(post.get("content") or "") or "(No description)"

        pdf.set_font("Helvetica", style="B", size=11)
        pdf.set_text_color(30, 41, 59)
        pdf.multi_cell(0, 6, f"{idx}. {title}", new_x="LMARGIN", new_y="NEXT")

        pdf.set_font("Helvetica", style="I", size=9)
        pdf.set_text_color(100, 116, 139)
        pdf.cell(0, 5, f"{kind} | {status} | Date: {date_str}{att_part}", new_x="LMARGIN", new_y="NEXT")

        pdf.set_font("Helvetica", size=10)
        pdf.set_text_color(51, 65, 85)
        pdf.multi_cell(0, 5, desc, new_x="LMARGIN", new_y="NEXT")
        tech_stack = _pdf_safe(post.get("tech_stack") or "")
        if tech_stack:
            pdf.set_font("Helvetica", style="I", size=9)
            pdf.multi_cell(0, 5, f"Tech Stack: {tech_stack}", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)

    pdf.set_font("Helvetica", style="I", size=8)
    pdf.set_text_color(148, 163, 184)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    pdf.cell(0, 5, f"Generated by Higharch Bot on {generated_at}", new_x="LMARGIN", new_y="NEXT")

    buf = io.BytesIO(bytes(pdf.output()))
    buf.seek(0)
    return buf


def build_portfolio_payload(
    target_id: str | int,
    guild_id: str | int | None = None,
    fmt: str = "pdf",
    bot_mention: str = "@bot",
    is_self: bool = True,
) -> tuple[str | None, str | None, io.BytesIO | None, str | None]:
    """Build (error, summary_text, file_buffer, filename) for a user's portfolio."""
    if db is None:
        return "Storage plugin (`db.py`) is unavailable.", None, None, None

    user = db.get_user(str(target_id))
    if not user:
        if is_self:
            return f"You are not registered yet. Use {bot_mention} `register` or `/register` first.", None, None, None
        return "That user is not registered yet.", None, None, None

    posts = db.get_all_user_posts(str(target_id))
    if not posts:
        if is_self:
            return "You have no tracked projects yet.", None, None, None
        return f"{_resolve_display_name(user)} has no tracked projects yet.", None, None, None

    chosen_fmt = (fmt or "pdf").strip().lower()
    if chosen_fmt not in ("pdf", "md", "txt"):
        return "Unsupported portfolio format. Use `pdf`, `md`, or `txt`.", None, None, None

    rank_label = _resolve_rank_label(user, posts, guild_id)
    build_club_id = _resolve_build_club_id(user, guild_id)
    uid = user["unique_id"]
    display_name = _resolve_display_name(user)
    verified_count = sum(1 for p in posts if p.get("verified"))
    self_built_count, guided_count = _build_counts(posts)

    if chosen_fmt == "pdf" and FPDF is not None:
        buf = build_portfolio_pdf(user, posts, rank_label=rank_label, build_club_id=build_club_id)
        filename = f"portfolio_{uid}.pdf"
    elif chosen_fmt == "txt":
        buf = io.BytesIO(
            build_portfolio_text(user, posts, rank_label=rank_label, build_club_id=build_club_id).encode("utf-8")
        )
        filename = f"portfolio_{uid}.txt"
    else:
        buf = io.BytesIO(
            build_portfolio_markdown(user, posts, rank_label=rank_label, build_club_id=build_club_id).encode("utf-8")
        )
        filename = f"portfolio_{uid}.md"

    buf.seek(0)
    summary = (
        f"**Portfolio for {display_name}** (`{uid}`)\n"
        f"- **Rank:** {rank_label} | **Projects:** {len(posts)} project(s) ({verified_count} verified)\n"
        f"- **Builds:** {self_built_count} unique self-built | {guided_count} completed guided"
    )
    return None, summary, buf, filename


async def handle_portfolio(
    message,
    target_member=None,
    fmt: str = "pdf",
    bot_mention: str = "@bot",
) -> None:
    """Reply with a user's project portfolio document."""
    target = target_member or message.author
    guild = getattr(message, "guild", None)
    gid = guild.id if guild is not None else None
    is_self = target.id == message.author.id
    if taskq is not None and hasattr(taskq, "run_cpu"):
        err, summary, buf, filename = await taskq.run_cpu(
            build_portfolio_payload,
            target.id,
            guild_id=gid,
            fmt=fmt,
            bot_mention=bot_mention,
            is_self=is_self,
        )
    else:
        err, summary, buf, filename = build_portfolio_payload(
            target.id,
            guild_id=gid,
            fmt=fmt,
            bot_mention=bot_mention,
            is_self=is_self,
        )
    if err:
        await message.reply(err)
        return
    await message.reply(summary, file=discord.File(buf, filename=filename))


def run(logger=None) -> None:
    """Entry point for portfolio document plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("portfolio: project portfolio document generator ready")
