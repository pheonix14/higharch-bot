"""Wall of Monarch certificate renderer and rank-climb embed builder."""

from datetime import datetime, timezone
import io

import discord
from PIL import Image, ImageDraw

from _utils import optional_import

card = optional_import("card")
db = optional_import("db")

CERT_WIDTH = 1000
CERT_HEIGHT = 600
GOLD_HEX = "#F59E0B"


def _load_font(role: str, size: int):
    if card is not None and hasattr(card, "_load_font"):
        return card._load_font(role, size)
    from PIL import ImageFont
    return ImageFont.load_default(size=size)


def _hex_to_rgb(hex_color: str, fallback: tuple[int, int, int] = (245, 158, 11)) -> tuple[int, int, int]:
    if card is not None and hasattr(card, "_hex_to_rgb"):
        return card._hex_to_rgb(hex_color, fallback)
    cleaned = (hex_color or "").strip().lstrip("#")
    if len(cleaned) != 6:
        return fallback
    return int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16)


def _fit_text(draw: ImageDraw.ImageDraw, text: str, role: str, max_size: int, min_size: int, max_width: int):
    if card is not None and hasattr(card, "_fit_text"):
        return card._fit_text(draw, text, role, max_size, min_size, max_width)
    return _load_font(role, min_size)


def _display_name(discord_user, user_record: dict) -> str:
    if db is not None and hasattr(db, "get_display_name"):
        return db.get_display_name(user_record)
    nick = (user_record.get("nickname") or "").strip()
    if nick:
        return nick
    return user_record.get("name") or getattr(discord_user, "display_name", "Builder")


def _draw_corner_accents(draw: ImageDraw.ImageDraw, accent_rgb: tuple[int, int, int], gold_rgb: tuple[int, int, int]) -> None:
    corners = [
        (36, 36, 1, 1),
        (CERT_WIDTH - 36, 36, -1, 1),
        (36, CERT_HEIGHT - 36, 1, -1),
        (CERT_WIDTH - 36, CERT_HEIGHT - 36, -1, -1),
    ]
    for cx, cy, dx, dy in corners:
        draw.line([(cx, cy), (cx + 42 * dx, cy)], fill=(*gold_rgb, 255), width=4)
        draw.line([(cx, cy), (cx, cy + 42 * dy)], fill=(*gold_rgb, 255), width=4)
        draw.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=(*accent_rgb, 255))


def render_wall_of_monarch_certificate(
    discord_user,
    user_record: dict,
    tier: dict,
    project_count: int,
    guild_name: str = "",
    verified_only: bool = True,
) -> io.BytesIO:
    """Render a PNG 'Wall of Monarch' certificate for a user reaching a rank."""
    gold_rgb = _hex_to_rgb(GOLD_HEX, (245, 158, 11))
    accent_rgb = _hex_to_rgb(tier.get("color_hex") or "#22C55E", (34, 197, 94))
    display_name = _display_name(discord_user, user_record)
    unique_id = user_record.get("unique_id") or "HA-0000"
    rank_name = (tier.get("role_name") or "Builder").upper()

    canvas = Image.new("RGBA", (CERT_WIDTH, CERT_HEIGHT), (13, 18, 32, 255))
    draw = ImageDraw.Draw(canvas)

    # Outer & inner certificate frame
    draw.rounded_rectangle((20, 20, CERT_WIDTH - 21, CERT_HEIGHT - 21), radius=24, fill=(19, 27, 46, 255), outline=(*gold_rgb, 235), width=4)
    draw.rounded_rectangle((36, 36, CERT_WIDTH - 37, CERT_HEIGHT - 37), radius=16, outline=(*accent_rgb, 190), width=2)
    _draw_corner_accents(draw, accent_rgb, gold_rgb)

    # Header
    title_font = _load_font("display", 40)
    sub_font = _load_font("label", 17)
    draw.text((CERT_WIDTH // 2, 86), "THE WALL OF MONARCH", fill=(*gold_rgb, 255), font=title_font, anchor="mm")
    draw.text((CERT_WIDTH // 2, 124), "CERTIFICATE OF ACHIEVEMENT", fill=(203, 213, 225, 255), font=sub_font, anchor="mm")
    draw.line([(230, 148), (CERT_WIDTH - 230, 148)], fill=(*gold_rgb, 175), width=2)

    # Recipient
    presented_font = _load_font("italic", 20)
    draw.text((CERT_WIDTH // 2, 186), "This honour is proudly presented to", fill=(186, 199, 218, 255), font=presented_font, anchor="mm")

    name_font = _fit_text(draw, display_name, "display", max_size=54, min_size=26, max_width=820)
    draw.text((CERT_WIDTH // 2, 244), display_name, fill=(255, 255, 255, 255), font=name_font, anchor="mm")

    uid_font = _load_font("code", 22)
    draw.text((CERT_WIDTH // 2, 290), f"ID: {unique_id}", fill=(226, 232, 240, 220), font=uid_font, anchor="mm")

    # Rank pill
    pill_box = (230, 326, CERT_WIDTH - 230, 396)
    draw.rounded_rectangle(pill_box, radius=35, fill=(accent_rgb[0] // 4, accent_rgb[1] // 4, accent_rgb[2] // 4, 245), outline=(*accent_rgb, 255), width=3)
    rank_font = _fit_text(draw, rank_name, "display", max_size=34, min_size=20, max_width=480)
    draw.text((CERT_WIDTH // 2, 361), rank_name, fill=(255, 255, 255, 255), font=rank_font, anchor="mm")

    # Milestone statement
    milestone_font = _load_font("value", 22)
    plural = "project" if project_count == 1 else "projects"
    kind = "verified" if verified_only else "tracked"
    draw.text(
        (CERT_WIDTH // 2, 436),
        f"Recognized for building {project_count} {kind} {plural}",
        fill=(226, 232, 240, 255),
        font=milestone_font,
        anchor="mm",
    )

    # Footer & Monarch Seal
    draw.line([(96, 484), (CERT_WIDTH - 96, 484)], fill=(255, 255, 255, 45), width=1)
    footer_lbl = _load_font("label", 15)
    footer_val = _load_font("italic", 19)
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    guild_label = (guild_name or "Higharch Guild")[:36]

    draw.text((190, 514), "SERVER", fill=(148, 163, 184, 255), font=footer_lbl, anchor="mm")
    draw.text((190, 542), guild_label, fill=(241, 245, 249, 255), font=footer_val, anchor="mm")

    # Center Monarch Seal medallion
    seal_cx, seal_cy = CERT_WIDTH // 2, 528
    draw.ellipse((seal_cx - 34, seal_cy - 34, seal_cx + 34, seal_cy + 34), fill=(52, 35, 8, 255), outline=(*gold_rgb, 255), width=3)
    draw.text((seal_cx, seal_cy - 6), "MONARCH", fill=(*gold_rgb, 255), font=_load_font("label", 11), anchor="mm")
    draw.text((seal_cx, seal_cy + 10), "VERIFIED", fill=(255, 255, 255, 255), font=_load_font("label", 10), anchor="mm")

    draw.text((CERT_WIDTH - 190, 514), "ISSUED ON", fill=(148, 163, 184, 255), font=footer_lbl, anchor="mm")
    draw.text((CERT_WIDTH - 190, 542), date_str, fill=(241, 245, 249, 255), font=footer_val, anchor="mm")

    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG")
    out.seek(0)
    return out


def build_rank_climb_embed(
    user_record: dict,
    tier: dict,
    role=None,
    project_count: int = 0,
    next_tier: dict | None = None,
    archgems_awarded: int = 0,
) -> discord.Embed:
    """Build the embedded congratulations message for climbing to a rank."""
    display_name = (
        db.get_display_name(user_record)
        if db is not None and hasattr(db, "get_display_name")
        else (user_record.get("nickname") or user_record.get("name") or "Builder")
    )
    rank_name = tier.get("role_name") or "Builder"
    color_rgb = _hex_to_rgb(tier.get("color_hex") or GOLD_HEX)
    color = discord.Colour.from_rgb(*color_rgb)
    role_mention = getattr(role, "mention", None) or f"**{rank_name}**"

    embed = discord.Embed(
        title=f"The Wall of Monarch — Rank Up: {rank_name}!",
        description=(
            f"Congratulations, **{display_name}**! You climbed to **{rank_name}** "
            f"({role_mention}) with **{project_count}** projects!"
        ),
        color=color,
    )
    embed.add_field(name="Rank Achieved", value=rank_name, inline=True)
    embed.add_field(name="Projects Built", value=str(project_count), inline=True)
    embed.add_field(name="Unique ID", value=f"`{user_record.get('unique_id', 'HA-0000')}`", inline=True)
    if archgems_awarded:
        embed.add_field(name="ArchGems Earned", value=f"+{archgems_awarded:,} AG", inline=True)
        embed.add_field(name="ArchGems Balance", value=f"{int(user_record.get('shop_tokens', 0)):,} AG", inline=True)

    if next_tier is not None:
        remaining = max(0, int(next_tier["threshold"]) - project_count)
        next_val = f"**{next_tier['role_name']}** ({remaining} more project(s))"
    else:
        next_val = "Highest Rank Achieved!"
    embed.add_field(name="Next Milestone", value=next_val, inline=False)
    embed.set_image(url="attachment://wall_of_monarch.png")
    embed.set_footer(text="The Wall of Monarch • Higharch Verification")
    return embed


def run(logger=None) -> None:
    """Entry point for certificate renderer plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("certificate: Wall of Monarch certificate renderer ready")
