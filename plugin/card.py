"""Multi-font profile card renderer and interactive customization views."""

import io
import math
import re
from pathlib import Path

import aiohttp
import discord
from PIL import Image, ImageDraw, ImageFont, ImageOps

from _utils import is_set as _is_set
from _utils import optional_import

db = optional_import("db")
taskq = optional_import("taskq")

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets" / "cards"
CARD_WIDTH = 1000
CARD_HEIGHT = 560

CARD_BACKGROUNDS = {
    "halftone": ("Halftone Dots", "bg_halftone.jpg"),
    "ink": ("Ink Wash", "bg_ink.jpg"),
    "aurora": ("Aurora Drift", "bg_aurora.jpg"),
    "ember": ("Ember Horizon", "bg_ember.jpg"),
    "verdant": ("Verdant Canopy", "bg_verdant.jpg"),
    "starlight": ("Starlight Map", "bg_starlight.jpg"),
}

BACKGROUND_PALETTES = {
    "aurora": ("#071719", "#68B7A8"),
    "ember": ("#24100D", "#E08A50"),
    "verdant": ("#071B16", "#90B68C"),
    "starlight": ("#11172C", "#93A3DC"),
}

BACKGROUND_FALLBACKS = {
    "aurora": "bg_ink.jpg",
    "ember": "bg_halftone.jpg",
    "verdant": "bg_ink.jpg",
    "starlight": "bg_halftone.jpg",
}

COLOR_PRESETS = {
    "purple": "#360087",
    "blue": "#0F3D91",
    "crimson": "#7A0C2E",
    "emerald": "#065F46",
    "dark": "#1E1E2E",
}

CARD_FRAMES = {
    "copper": ("Copperline", "#B8734A"),
    "jade": ("Jadework", "#4F9A78"),
    "amethyst": ("Amethyst", "#8A72B8"),
}

CARD_STICKERS = {
    "starburst": ("Starburst", "#FFD166", "star"),
    "sprout": ("Fresh Start", "#6BCB8B", "leaf"),
    "comet": ("Comet Trail", "#8BD3FF", "comet"),
}

HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")
FONTS_DIR = Path(r"C:\Windows\Fonts")

FONT_SETS = {
    "display": [
        FONTS_DIR / "GOTHICB.TTF",
        FONTS_DIR / "AGENCYB.TTF",
        FONTS_DIR / "segoeuib.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ],
    "code": [
        FONTS_DIR / "consolab.ttf",
        FONTS_DIR / "OCRAEXT.TTF",
        FONTS_DIR / "LTYPEB.TTF",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"),
    ],
    "italic": [
        FONTS_DIR / "georgiai.ttf",
        FONTS_DIR / "segoeuii.ttf",
        FONTS_DIR / "GOTHICI.TTF",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf"),
    ],
    "label": [
        FONTS_DIR / "bahnschrift.ttf",
        FONTS_DIR / "GOTHIC.TTF",
        FONTS_DIR / "seguisb.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ],
    "value": [
        FONTS_DIR / "segoeuib.ttf",
        FONTS_DIR / "trebucbd.ttf",
        FONTS_DIR / "arialbd.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ],
}


def _load_font(role: str, size: int) -> ImageFont.ImageFont:
    for path in FONT_SETS.get(role, FONT_SETS["value"]):
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size=size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def _hex_to_rgb(hex_color: str, fallback: tuple[int, int, int] = (54, 0, 135)) -> tuple[int, int, int]:
    match = HEX_RE.match((hex_color or "").strip())
    if not match:
        return fallback
    val = match.group(1)
    return int(val[0:2], 16), int(val[2:4], 16), int(val[4:6], 16)


def resolve_bg(raw: str | None) -> str | None:
    token = (raw or "").strip().lower()
    aliases = {
        "1": "halftone",
        "bg1": "halftone",
        "dots": "halftone",
        "2": "ink",
        "bg2": "ink",
        "wash": "ink",
        "brush": "ink",
        "3": "aurora",
        "4": "ember",
        "5": "verdant",
        "6": "starlight",
    }
    token = aliases.get(token, token)
    if token in CARD_BACKGROUNDS:
        return token
    return None


def resolve_color(raw: str | None) -> str | None:
    token = (raw or "").strip().lower()
    if not token:
        return None
    if token in COLOR_PRESETS:
        return COLOR_PRESETS[token]
    match = HEX_RE.match(token)
    return f"#{match.group(1).upper()}" if match else None


def _load_background(bg_key: str) -> Image.Image:
    _, filename = CARD_BACKGROUNDS.get(bg_key, CARD_BACKGROUNDS["ink"])
    bg_path = ASSETS_DIR / filename
    use_theme_palette = False
    if not bg_path.exists() and bg_key in BACKGROUND_PALETTES:
        bg_path = ASSETS_DIR / BACKGROUND_FALLBACKS[bg_key]
        use_theme_palette = True
    if bg_path.exists():
        with Image.open(bg_path) as img:
            palette = BACKGROUND_PALETTES.get(bg_key)
            source = (
                ImageOps.colorize(img.convert("L"), black=palette[0], white=palette[1])
                if palette and use_theme_palette
                else img.convert("RGBA")
            )
            rotated = source.convert("RGBA").rotate(90, expand=True)
            return ImageOps.fit(rotated, (CARD_WIDTH, CARD_HEIGHT), method=Image.Resampling.LANCZOS)
    return Image.new("RGBA", (CARD_WIDTH, CARD_HEIGHT), (20, 28, 37, 255))


async def _fetch_avatar_bytes(discord_user) -> bytes | None:
    avatar = getattr(discord_user, "display_avatar", None)
    if avatar is None:
        return None
    url = str(avatar.with_size(256).url) if hasattr(avatar, "with_size") else str(getattr(avatar, "url", ""))
    if not url.startswith("http"):
        return None
    try:
        timeout = aiohttp.ClientTimeout(total=5)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status == 200:
                    return await resp.read()
    except (aiohttp.ClientError, TimeoutError):
        return None
    return None


def _make_circular_avatar(
    avatar_bytes: bytes | None,
    size: int,
    initial: str,
    accent_rgb: tuple[int, int, int],
) -> Image.Image:
    scale = 4
    hi_size = size * scale
    circle_src = None
    if avatar_bytes:
        try:
            with Image.open(io.BytesIO(avatar_bytes)) as raw:
                circle_src = ImageOps.fit(raw.convert("RGBA"), (hi_size, hi_size), method=Image.Resampling.LANCZOS)
        except OSError:
            circle_src = None

    if circle_src is None:
        circle_src = Image.new("RGBA", (hi_size, hi_size), (*accent_rgb, 255))
        draw = ImageDraw.Draw(circle_src)
        font = _load_font("display", int(hi_size * 0.45))
        draw.text((hi_size // 2, hi_size // 2), initial.upper(), fill=(255, 255, 255, 255), font=font, anchor="mm")

    mask = Image.new("L", (hi_size, hi_size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, hi_size - 1, hi_size - 1), fill=255)
    circle_src.putalpha(mask)

    ring_pad = 4 * scale
    out_hi = Image.new("RGBA", (hi_size + ring_pad * 2, hi_size + ring_pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(out_hi).ellipse(
        (0, 0, hi_size + ring_pad * 2 - 1, hi_size + ring_pad * 2 - 1),
        fill=(255, 255, 255, 240),
    )
    out_hi.paste(circle_src, (ring_pad, ring_pad), circle_src)
    return out_hi.resize((size + 8, size + 8), Image.Resampling.LANCZOS)


def _draw_gradient_pill(canvas: Image.Image, box: tuple[int, int, int, int], color_rgb: tuple[int, int, int]) -> None:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    left_rgb = (
        max(10, int(color_rgb[0] * 0.42)),
        max(5, int(color_rgb[1] * 0.32)),
        max(15, int(color_rgb[2] * 0.42)),
    )

    # Build a 1-row gradient strip and stretch vertically for fast rendering.
    strip = Image.new("RGBA", (w, 1))
    strip.putdata([
        (
            int(left_rgb[0] + (color_rgb[0] - left_rgb[0]) * (x / max(1, w - 1))),
            int(left_rgb[1] + (color_rgb[1] - left_rgb[1]) * (x / max(1, w - 1))),
            int(left_rgb[2] + (color_rgb[2] - left_rgb[2]) * (x / max(1, w - 1))),
            245,
        )
        for x in range(w)
    ])
    grad = strip.resize((w, h), Image.Resampling.NEAREST)

    scale = 4
    mask_hi = Image.new("L", (w * scale, h * scale), 0)
    ImageDraw.Draw(mask_hi).rounded_rectangle(
        (0, 0, w * scale - 1, h * scale - 1),
        radius=(h // 2) * scale,
        fill=255,
    )
    grad.putalpha(mask_hi.resize((w, h), Image.Resampling.LANCZOS))

    canvas.paste(grad, (x0, y0), grad)
    ImageDraw.Draw(canvas).rounded_rectangle(
        (x0, y0, x1 - 1, y1 - 1),
        radius=h // 2,
        outline=(230, 224, 248, 240),
        width=3,
    )


def _draw_glass_panel(
    canvas: Image.Image,
    box: tuple[int, int, int, int],
    radius: int,
    tint_rgb: tuple[int, int, int],
    alpha: int = 215,
) -> None:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    panel_rgb = (
        max(14, int(tint_rgb[0] * 0.25)),
        max(10, int(tint_rgb[1] * 0.2)),
        max(20, int(tint_rgb[2] * 0.3)),
    )

    overlay = Image.new("RGBA", (w, h), (*panel_rgb, alpha))
    scale = 4
    mask_hi = Image.new("L", (w * scale, h * scale), 0)
    ImageDraw.Draw(mask_hi).rounded_rectangle((0, 0, w * scale - 1, h * scale - 1), radius=radius * scale, fill=255)
    overlay.putalpha(mask_hi.resize((w, h), Image.Resampling.LANCZOS))

    canvas.alpha_composite(overlay, (x0, y0))
    border_col = (
        min(255, int(tint_rgb[0] * 0.65) + 90),
        min(255, int(tint_rgb[1] * 0.65) + 85),
        min(255, int(tint_rgb[2] * 0.65) + 110),
        195,
    )
    ImageDraw.Draw(canvas).rounded_rectangle((x0, y0, x1 - 1, y1 - 1), radius=radius, outline=border_col, width=2)


def _fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    role: str,
    max_size: int,
    min_size: int,
    max_width: int,
) -> ImageFont.ImageFont:
    size = max_size
    font = _load_font(role, size)
    while size > min_size:
        bbox = draw.textbbox((0, 0), text, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            break
        size -= 2
        font = _load_font(role, size)
    return font


def _truncate_to_width(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int) -> str:
    if draw.textbbox((0, 0), text, font=font)[2] <= max_width:
        return text
    trimmed = text
    while len(trimmed) > 3 and draw.textbbox((0, 0), trimmed + "...", font=font)[2] > max_width:
        trimmed = trimmed[:-1]
    return trimmed + "..."


def _draw_header(
    canvas: Image.Image,
    avatar_bytes: bytes | None,
    user_record: dict,
    pill_rgb: tuple[int, int, int],
    accent_light: tuple[int, int, int, int],
) -> None:
    display_name = db.get_display_name(user_record) if db and hasattr(db, "get_display_name") else user_record["name"]
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((42, 34, 958, 158), radius=18, fill=(17, 24, 32, 228), outline=(255, 255, 255, 50), width=1)
    draw.rounded_rectangle((42, 34, 49, 158), radius=3, fill=(*pill_rgb, 255))
    pfp_img = _make_circular_avatar(avatar_bytes, size=104, initial=display_name[:1] or "U", accent_rgb=pill_rgb)
    canvas.paste(pfp_img, (60, 44), pfp_img)
    draw = ImageDraw.Draw(canvas)
    eyebrow_font = _load_font("label", 14)
    name_font = _fit_text(draw, display_name, "display", max_size=38, min_size=22, max_width=570)
    level = (int(user_record.get("xp", 0)) // 50) + 1
    draw.text((185, 62), "HIGHARCH BUILDER PORTFOLIO", fill=(175, 190, 204, 255), font=eyebrow_font)
    draw.text((184, 101), display_name, fill=(247, 249, 251, 255), font=name_font, anchor="lm")
    title = str(user_record.get("card_title") or "Community builder").strip()
    subtitle_font = _load_font("label", 16)
    subtitle = _truncate_to_width(draw, f"{title}  /  Level {level}", subtitle_font, 570)
    draw.text((185, 135), subtitle, fill=(199, 209, 218, 255), font=subtitle_font, anchor="lm")
    draw.rounded_rectangle((805, 67, 925, 105), radius=10, fill=(27, 39, 48, 255), outline=(110, 143, 129, 180), width=1)
    draw.ellipse((820, 81, 830, 91), fill=(121, 190, 147, 255))
    draw.text((840, 86), "ACTIVE", fill=(225, 236, 229, 255), font=_load_font("label", 13), anchor="lm")


def _draw_unique_id(canvas: Image.Image, unique_id: str, code_rgb: tuple[int, int, int]) -> None:
    accent_rgb = tuple(max(76, channel) for channel in code_rgb)
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((48, 180, 952, 265), radius=14, fill=(17, 24, 32, 235), outline=(255, 255, 255, 52), width=1)
    draw.rounded_rectangle((48, 180, 952, 184), radius=2, fill=(*accent_rgb, 255))
    label_font = _load_font("label", 13)
    code_font = _fit_text(draw, unique_id, "code", max_size=31, min_size=19, max_width=850)
    draw.text((74, 207), "POGO BUILD CLUB ID", fill=(165, 182, 194, 255), font=label_font)
    draw.text((74, 239), unique_id, fill=(248, 249, 250, 255), font=code_font, anchor="lm")


def _draw_metrics_row(
    canvas: Image.Image,
    user_record: dict,
    pill_rgb: tuple[int, int, int],
    accent_light: tuple[int, int, int, int],
) -> None:
    rank, total = db.get_rank(user_record["discord_id"]) if db else (1, 1)
    metrics = [
        ("GLOBAL RANK", f"#{rank} / {total}"),
        ("EXPERIENCE", f"{user_record.get('xp', 0)} XP"),
        ("ARCHGEMS", f"{int(user_record.get('shop_tokens', 0)):,} AG"),
        ("BUILDS TRACKED", str(user_record.get("posts_count", 0))),
    ]
    label_font = _load_font("label", 14)
    gap = 16
    box_w = (904 - gap * 3) // 4
    y_top, y_bot = 286, 390
    for idx, (label, value) in enumerate(metrics):
        bx0 = 48 + idx * (box_w + gap)
        bx1 = bx0 + box_w
        draw = ImageDraw.Draw(canvas)
        draw.rounded_rectangle((bx0, y_top, bx1, y_bot), radius=13, fill=(20, 28, 37, 231), outline=(255, 255, 255, 44), width=1)
        cx = (bx0 + bx1) // 2
        draw.text((cx, y_top + 29), label, fill=(171, 186, 196, 255), font=label_font, anchor="mm")
        value_font = _fit_text(draw, value, "display", max_size=27, min_size=19, max_width=box_w - 30)
        draw.text((cx, y_top + 72), value, fill=(247, 249, 251, 255), font=value_font, anchor="mm")


def _draw_info_bar(
    canvas: Image.Image,
    user_record: dict,
    pill_rgb: tuple[int, int, int],
    accent_light: tuple[int, int, int, int],
) -> None:
    info_box = (48, 408, 952, 526)
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle(info_box, radius=13, fill=(17, 24, 32, 235), outline=(255, 255, 255, 45), width=1)
    created_at = str(user_record.get("created_at") or "")[:10] or "Active member"
    details = [
        ("COLLEGE", user_record.get("college") or "Not added"),
        ("COURSE", user_record.get("course") or "Not added"),
        ("MEMBER SINCE", created_at),
    ]
    col_w = (info_box[2] - info_box[0]) // 4
    label_font = _load_font("label", 13)
    value_font = _load_font("value", 17)
    for idx, (label, value) in enumerate(details):
        col_x0 = info_box[0] + idx * col_w
        center_x = col_x0 + col_w // 2
        if idx:
            draw.line([(col_x0, info_box[1] + 18), (col_x0, info_box[3] - 18)], fill=(255, 255, 255, 45), width=1)
        draw.text((center_x, info_box[1] + 31), label, fill=(174, 192, 202, 255), font=label_font, anchor="mm")
        fitted = _truncate_to_width(draw, str(value), value_font, col_w - 20)
        draw.text((center_x, info_box[1] + 75), fitted, fill=(247, 249, 251, 255), font=value_font, anchor="mm")

    sticker_col_x0 = info_box[0] + 3 * col_w
    sticker_center_x = sticker_col_x0 + col_w // 2
    draw.line(
        [(sticker_col_x0, info_box[1] + 18), (sticker_col_x0, info_box[3] - 18)],
        fill=(255, 255, 255, 45),
        width=1,
    )
    draw.text((sticker_center_x, info_box[1] + 27), "PROFILE STICKER", fill=(174, 192, 202, 255), font=label_font, anchor="mm")
    sticker_key = str(user_record.get("card_sticker") or "")
    sticker = CARD_STICKERS.get(sticker_key)
    if sticker:
        _draw_card_sticker(canvas, sticker_key, sticker_center_x, info_box[1] + 67, size=38)
        draw.text((sticker_center_x, info_box[1] + 101), sticker[0], fill=(247, 249, 251, 255), font=_load_font("label", 11), anchor="mm")
    else:
        draw.text((sticker_center_x, info_box[1] + 75), "None equipped", fill=(199, 209, 218, 255), font=_load_font("label", 14), anchor="mm")


def _draw_card_sticker(canvas: Image.Image, sticker_key: str, center_x: int, center_y: int, size: int = 40) -> None:
    sticker = CARD_STICKERS.get(sticker_key)
    if sticker is None:
        return
    _, color_hex, shape = sticker
    accent = _hex_to_rgb(color_hex)
    radius = size // 2
    draw = ImageDraw.Draw(canvas)
    draw.ellipse(
        (center_x - radius - 2, center_y - radius - 2, center_x + radius + 2, center_y + radius + 2),
        fill=(246, 249, 250, 255),
        outline=(*accent, 255),
        width=2,
    )
    draw.ellipse(
        (center_x - radius + 3, center_y - radius + 3, center_x + radius - 3, center_y + radius - 3),
        fill=(20, 28, 37, 255),
    )
    if shape == "star":
        points = []
        for index in range(10):
            angle = -math.pi / 2 + index * math.pi / 5
            point_radius = radius - 8 if index % 2 == 0 else radius * 0.35
            points.append((center_x + math.cos(angle) * point_radius, center_y + math.sin(angle) * point_radius))
        draw.polygon(points, fill=(*accent, 255))
    elif shape == "leaf":
        draw.line((center_x - 8, center_y + 9, center_x + 7, center_y - 9), fill=(*accent, 255), width=3)
        draw.ellipse((center_x - 12, center_y - 8, center_x + 1, center_y + 2), fill=(*accent, 255))
        draw.ellipse((center_x, center_y - 4, center_x + 12, center_y + 8), fill=(*accent, 255))
    elif shape == "comet":
        draw.line((center_x - 12, center_y + 9, center_x + 2, center_y - 5), fill=(*accent, 255), width=4)
        draw.ellipse((center_x - 1, center_y - 12, center_x + 10, center_y - 1), fill=(246, 249, 250, 255))
        draw.ellipse((center_x + 5, center_y - 12, center_x + 8, center_y - 9), fill=(*accent, 255))


def _draw_card_frame(canvas: Image.Image, frame_key: str) -> None:
    frame = CARD_FRAMES.get(frame_key)
    if frame is None:
        return
    frame_rgb = _hex_to_rgb(frame[1])
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle(
        (12, 12, CARD_WIDTH - 13, CARD_HEIGHT - 13),
        radius=21,
        outline=(*frame_rgb, 220),
        width=5,
    )
    draw.rounded_rectangle(
        (23, 23, CARD_WIDTH - 24, CARD_HEIGHT - 24),
        radius=17,
        outline=(*frame_rgb, 95),
        width=1,
    )


def _compose_profile_card_sync(avatar_bytes: bytes | None, user_record: dict) -> io.BytesIO:
    pill_rgb = _hex_to_rgb(user_record.get("card_color") or "#360087", (54, 0, 135))
    code_rgb = _hex_to_rgb(user_record.get("card_code_color") or "#111111", (17, 17, 17))
    accent_light = (
        min(255, int(pill_rgb[0] * 0.55) + 125),
        min(255, int(pill_rgb[1] * 0.55) + 115),
        min(255, int(pill_rgb[2] * 0.55) + 140),
        255,
    )
    canvas = _load_background(user_record.get("card_bg") or "ink")
    canvas.alpha_composite(Image.new("RGBA", canvas.size, (9, 14, 21, 142)))
    _draw_header(canvas, avatar_bytes, user_record, pill_rgb, accent_light)
    _draw_unique_id(canvas, user_record["unique_id"], code_rgb)
    _draw_metrics_row(canvas, user_record, pill_rgb, accent_light)
    _draw_info_bar(canvas, user_record, pill_rgb, accent_light)
    _draw_card_frame(canvas, user_record.get("card_frame", "none"))
    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG")
    out.seek(0)
    return out


async def render_profile_card(discord_user, user_record: dict) -> io.BytesIO:
    """Render the multi-font profile card PNG with all details printed inside."""
    avatar_bytes = await _fetch_avatar_bytes(discord_user)
    if taskq is not None and hasattr(taskq, "run_cpu"):
        return await taskq.run_cpu(_compose_profile_card_sync, avatar_bytes, user_record)
    return _compose_profile_card_sync(avatar_bytes, user_record)


def _compose_progress_card_sync(
    user_record: dict,
    project_count: int,
    tiers: list[dict],
    guild_name: str,
    verified_only: bool,
) -> io.BytesIO:
    width, height = 1200, 680
    canvas = _load_background(user_record.get("card_bg") or "ink").resize(
        (width, height), Image.Resampling.LANCZOS
    )
    canvas.alpha_composite(Image.new("RGBA", canvas.size, (8, 14, 21, 166)))
    draw = ImageDraw.Draw(canvas)
    accent = _hex_to_rgb(user_record.get("card_color") or "#360087")
    draw.rounded_rectangle((28, 26, width - 28, 154), radius=20, fill=(16, 24, 32, 235), outline=(255, 255, 255, 45), width=1)
    draw.rounded_rectangle((28, 26, 36, 154), radius=4, fill=(*accent, 255))
    display_name = db.get_display_name(user_record) if db is not None else user_record.get("name", "Builder")
    draw.text((62, 57), "BUILDER GOALS", fill=(174, 192, 202, 255), font=_load_font("label", 14))
    name_font = _fit_text(draw, display_name, "display", 36, 22, 620)
    draw.text((60, 105), display_name, fill=(247, 249, 251, 255), font=name_font, anchor="lm")
    level = int(user_record.get("xp", 0)) // 50 + 1
    scope = f"{guild_name} · " if guild_name else "All tracked projects · "
    scope += "verified only" if verified_only else "all tracked"
    draw.text((width - 62, 61), f"Level {level}  |  {project_count} projects", fill=(230, 236, 240, 255), font=_load_font("value", 18), anchor="ra")
    scope_font = _fit_text(draw, scope, "label", 15, 12, 570)
    draw.text((width - 62, 101), scope, fill=(174, 192, 202, 255), font=scope_font, anchor="ra")

    ordered_tiers = sorted(tiers, key=lambda tier: int(tier.get("threshold", 0)))[:3]
    first_pending = next(
        (index for index, tier in enumerate(ordered_tiers) if project_count < int(tier["threshold"])),
        None,
    )
    box_width, gap = 350, 25
    start_x, top, bottom = 47, 184, 505
    for index, tier in enumerate(ordered_tiers):
        x0 = start_x + index * (box_width + gap)
        x1 = x0 + box_width
        threshold = max(1, int(tier.get("threshold", 1)))
        tier_color = _hex_to_rgb(tier.get("color_hex") or "#6D8290", (109, 130, 144))
        achieved = project_count >= threshold
        status = "ACHIEVED" if achieved else ("NEXT GOAL" if index == first_pending else "UPCOMING")
        progress = min(1.0, max(0.0, project_count / threshold))
        draw.rounded_rectangle(
            (x0, top, x1, bottom),
            radius=17,
            fill=(16, 24, 32, 238),
            outline=(*tier_color, 190 if achieved or index == first_pending else 75),
            width=2,
        )
        draw.ellipse((x0 + 22, top + 24, x0 + 62, top + 64), fill=(*tier_color, 255))
        draw.text((x0 + 42, top + 44), str(index + 1), fill=(14, 20, 27, 255), font=_load_font("value", 17), anchor="mm")
        status_color = (122, 196, 151, 255) if achieved else ((*tier_color, 255) if index == first_pending else (174, 192, 202, 255))
        draw.text((x1 - 20, top + 44), status, fill=status_color, font=_load_font("label", 12), anchor="rm")
        role_name = str(tier.get("role_name") or "Builder Goal")
        role_font = _fit_text(draw, role_name, "display", 25, 16, box_width - 40)
        draw.text((x0 + 22, top + 107), role_name, fill=(247, 249, 251, 255), font=role_font, anchor="lm")
        draw.text((x0 + 22, top + 151), f"Goal: {threshold} projects", fill=(174, 192, 202, 255), font=_load_font("label", 15))
        bar_left, bar_right, bar_top, bar_bottom = x0 + 22, x1 - 22, top + 193, top + 207
        draw.rounded_rectangle((bar_left, bar_top, bar_right, bar_bottom), radius=7, fill=(43, 55, 64, 255))
        fill_right = bar_left + int((bar_right - bar_left) * progress)
        if fill_right > bar_left:
            draw.rounded_rectangle((bar_left, bar_top, fill_right, bar_bottom), radius=7, fill=(*tier_color, 255))
        draw.text(
            (x0 + 22, top + 245),
            f"{min(project_count, threshold)} / {threshold} projects",
            fill=(230, 236, 240, 255),
            font=_load_font("value", 17),
        )
        if achieved:
            detail = "Milestone complete"
        else:
            remaining = threshold - project_count
            detail = f"{remaining} more project{'s' if remaining != 1 else ''} to reach this goal"
        detail_font = _fit_text(draw, detail, "label", 15, 12, box_width - 44)
        draw.text((x0 + 22, top + 282), detail, fill=(174, 192, 202, 255), font=detail_font)

    if first_pending is None:
        next_goal = "All 3 goals achieved"
    else:
        next_tier = ordered_tiers[first_pending]
        remaining = max(0, int(next_tier["threshold"]) - project_count)
        project_label = "project" if remaining == 1 else "projects"
        next_goal = f"Next: {next_tier['role_name']} · {remaining} {project_label} to go"
    draw.rounded_rectangle((47, 529, width - 47, 646), radius=16, fill=(16, 24, 32, 235), outline=(255, 255, 255, 45), width=1)
    draw.text((72, 565), next_goal, fill=(247, 249, 251, 255), font=_load_font("value", 18), anchor="lm")
    wallet = int(user_record.get("shop_tokens", 0))
    draw.text((72, 608), f"{int(user_record.get('xp', 0)):,} XP  |  {wallet:,} AG", fill=(174, 192, 202, 255), font=_load_font("label", 15), anchor="lm")
    frame = CARD_FRAMES.get(user_record.get("card_frame", "none"))
    if frame:
        draw.rounded_rectangle((12, 12, width - 13, height - 13), radius=22, outline=(*_hex_to_rgb(frame[1]), 220), width=5)

    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG")
    out.seek(0)
    return out


async def render_progress_card(
    user_record: dict,
    project_count: int,
    tiers: list[dict],
    guild_name: str = "",
    verified_only: bool = False,
) -> io.BytesIO:
    if taskq is not None and hasattr(taskq, "run_cpu"):
        return await taskq.run_cpu(
            _compose_progress_card_sync,
            user_record,
            project_count,
            tiers,
            guild_name,
            verified_only,
        )
    return _compose_progress_card_sync(user_record, project_count, tiers, guild_name, verified_only)


class PCCColorModal(discord.ui.Modal, title="Customize Card Colors"):
    pill_color_input = discord.ui.TextInput(
        label="Name Pill Color (preset or #HEX)",
        placeholder="purple, blue, crimson, emerald, dark, or #360087",
        max_length=20,
        required=True,
    )
    code_color_input = discord.ui.TextInput(
        label="ID Text Color (optional #HEX)",
        placeholder="#111111 or #FFFFFF",
        max_length=20,
        required=False,
    )

    def __init__(self, target_user_id: int) -> None:
        super().__init__()
        self.target_user_id = str(target_user_id)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if db is None:
            await interaction.response.send_message("Storage plugin (`db.py`) is unavailable.", ephemeral=True)
            return
        if str(interaction.user.id) != self.target_user_id:
            await interaction.response.send_message("Run `pcc` yourself to customize your card.", ephemeral=True)
            return

        pill_hex = resolve_color(self.pill_color_input.value)
        if not pill_hex:
            await interaction.response.send_message(
                "Invalid pill color. Use purple, blue, crimson, emerald, dark, or a 6-digit hex like `#360087`.",
                ephemeral=True,
            )
            return

        code_hex = None
        if self.code_color_input.value.strip():
            code_hex = resolve_color(self.code_color_input.value)
            if not code_hex:
                await interaction.response.send_message(
                    "Invalid ID text color. Use a preset name or a 6-digit hex like `#111111`.",
                    ephemeral=True,
                )
                return

        db.set_card_prefs(self.target_user_id, color=pill_hex, code_color=code_hex)
        msg = f"Updated card pill color to `{pill_hex}`."
        if code_hex:
            msg += f" ID text color set to `{code_hex}`."
        updated = db.get_user(self.target_user_id)
        await interaction.response.defer(ephemeral=True, thinking=True)
        image = await render_profile_card(interaction.user, updated)
        await interaction.followup.send(msg, file=discord.File(image, filename="profile_card.png"), ephemeral=True)


class PCCView(discord.ui.View):
    def __init__(self, target_user_id: int) -> None:
        super().__init__(timeout=180)
        self.target_user_id = target_user_id

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.target_user_id:
            await interaction.response.send_message("Run `pcc` yourself to customize your card.", ephemeral=True)
            return False
        if db is None:
            await interaction.response.send_message("Storage plugin (`db.py`) is unavailable.", ephemeral=True)
            return False
        return True

    @discord.ui.select(
        placeholder="Choose a profile card background...",
        options=[discord.SelectOption(label=name, value=key) for key, (name, _filename) in CARD_BACKGROUNDS.items()],
        row=0,
    )
    async def select_background(self, interaction: discord.Interaction, select: discord.ui.Select) -> None:
        if not await self._guard(interaction):
            return
        bg_key = select.values[0]
        db.set_card_prefs(str(self.target_user_id), bg=bg_key)
        user = db.get_user(str(self.target_user_id))
        await interaction.response.defer(ephemeral=True, thinking=True)
        buf = await render_profile_card(interaction.user, user)
        await interaction.followup.send(
            content=f"Background set to **{CARD_BACKGROUNDS[bg_key][0]}**. Here’s the updated card.",
            file=discord.File(buf, filename="profile_card.png"),
            ephemeral=True,
        )

    @discord.ui.button(label="Custom Colors", style=discord.ButtonStyle.primary)
    async def custom_colors(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self._guard(interaction):
            return
        await interaction.response.send_modal(PCCColorModal(self.target_user_id))

    @discord.ui.button(label="Preview Card", style=discord.ButtonStyle.success)
    async def preview_card(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self._guard(interaction):
            return
        user = db.get_user(str(self.target_user_id))
        if not user:
            await interaction.response.send_message("Please register first.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        buf = await render_profile_card(interaction.user, user)
        bg_name = CARD_BACKGROUNDS.get(user.get("card_bg", "ink"), ("Ink Wash", ""))[0]
        sticker_name = CARD_STICKERS.get(user.get("card_sticker", ""), ("None", "", ""))[0]
        await interaction.followup.send(
            content=f"Preview (`{bg_name}` | `{user.get('card_color', '#360087')}` | sticker: `{sticker_name}`)",
            file=discord.File(buf, filename="profile_card.png"),
            ephemeral=True,
        )

    @discord.ui.select(
        placeholder="Pick a Name Pill Color preset...",
        options=[
            discord.SelectOption(label="Deep Purple (Default)", value="purple"),
            discord.SelectOption(label="Midnight Blue", value="blue"),
            discord.SelectOption(label="Crimson Red", value="crimson"),
            discord.SelectOption(label="Emerald Green", value="emerald"),
            discord.SelectOption(label="Charcoal Dark", value="dark"),
        ],
        row=1,
    )
    async def select_color(self, interaction: discord.Interaction, select: discord.ui.Select) -> None:
        if not await self._guard(interaction):
            return
        hex_val = COLOR_PRESETS[select.values[0]]
        db.set_card_prefs(str(self.target_user_id), color=hex_val)
        user = db.get_user(str(self.target_user_id))
        await interaction.response.defer(ephemeral=True, thinking=True)
        image = await render_profile_card(interaction.user, user)
        await interaction.followup.send(
            f"Profile card pill color set to **{select.values[0]}** (`{hex_val}`).",
            file=discord.File(image, filename="profile_card.png"),
            ephemeral=True,
        )


def apply_pcc_args(discord_id: str | int, args_text: str) -> tuple[str | None, str]:
    """Parse pcc arguments (e.g. '1', 'halftone', '2', 'ink', 'blue', '#360087', or '1 blue')."""
    new_bg = None
    new_color = None
    for tok in args_text.strip().split():
        if tok.lower() in ("bg", "background", "color"):
            continue
        maybe_bg = resolve_bg(tok)
        if maybe_bg:
            new_bg = maybe_bg
            continue
        maybe_color = resolve_color(tok)
        if maybe_color:
            new_color = maybe_color
            continue
        valid_backgrounds = ", ".join(
            f"`{index}` {key}" for index, key in enumerate(CARD_BACKGROUNDS, start=1)
        )
        return (
            f"Unknown option `{tok}`. Valid backgrounds: {valid_backgrounds}. "
            f"Valid colors: `purple`, `blue`, `crimson`, `emerald`, `dark`, or `#RRGGBB`."
        ), ""

    db.set_card_prefs(str(discord_id), bg=new_bg, color=new_color)
    parts = []
    if new_bg:
        parts.append(f"background set to **{CARD_BACKGROUNDS[new_bg][0]}**")
    if new_color:
        parts.append(f"pill color set to `{new_color}`")
    return None, "Profile card updated: " + ", ".join(parts) + "."


async def handle_pcc(message, args_text: str = "", bot_mention: str = "@bot") -> None:
    if db is None:
        await message.reply("Storage plugin (`db.py`) is unavailable.")
        return

    user = db.get_user(str(message.author.id))
    if not user:
        await message.reply(f"You are not registered yet. Use {bot_mention} `register` or `/register` first.")
        return

    if args_text.strip():
        err, ok_msg = apply_pcc_args(message.author.id, args_text)
        if err:
            await message.reply(err)
            return
        updated_user = db.get_user(str(message.author.id))
        buf = await render_profile_card(message.author, updated_user)
        await message.reply(ok_msg, file=discord.File(buf, filename="profile_card.png"))
        return

    bg_label = CARD_BACKGROUNDS.get(user.get("card_bg", "ink"), ("Ink Wash", ""))[0]
    bg_options = ", ".join(
        f"{index} {name}" for index, (name, _filename) in enumerate(CARD_BACKGROUNDS.values(), start=1)
    )
    sticker_name = CARD_STICKERS.get(user.get("card_sticker", ""), ("None", "", ""))[0]
    await message.reply(
        f"**Profile Card Customizer (`pcc`)**\n"
        f"- **Current Background:** {bg_label}\n"
        f"- **Current Pill Color:** `{user.get('card_color', '#360087')}`\n"
        f"- **ID Text Color:** `{user.get('card_code_color', '#111111')}`\n"
        f"- **Frame:** {CARD_FRAMES.get(user.get('card_frame', 'none'), ('None', ''))[0]}\n"
        f"- **Profile Title:** {user.get('card_title') or 'Community builder'}\n"
        f"- **Sticker:** {sticker_name}\n\n"
        f"Shop for frames, titles, and stickers with `{bot_mention} shop`.\n\n"
        f"Backgrounds: {bg_options}. Stickers, frames, and profile titles are in `{bot_mention} shop`. "
        f"Use the menus below or run `{bot_mention} pcc <background> [color]`:",
        view=PCCView(message.author.id),
    )


def run(logger=None) -> None:
    """Entry point for profile card customization & renderer plugin."""
    log = logger.working if logger and hasattr(logger, "working") else print
    log("card: profile card renderer & pcc customizer ready")
