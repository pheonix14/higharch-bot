"""ArchGems shop for profile card frames, titles, and stickers."""

import discord

from _utils import optional_import

db = optional_import("db")
card = optional_import("card")

SHOP_ITEMS = (
    {
        "id": "copperline",
        "name": "Copperline",
        "category": "frame",
        "value": "copper",
        "price": 300,
        "description": "A warm copper double-line card frame.",
    },
    {
        "id": "jadework",
        "name": "Jadework",
        "category": "frame",
        "value": "jade",
        "price": 450,
        "description": "A quiet green frame with a fine inner rule.",
    },
    {
        "id": "amethyst",
        "name": "Amethyst",
        "category": "frame",
        "value": "amethyst",
        "price": 600,
        "description": "A muted violet double-line card frame.",
    },
    {
        "id": "trailblazer",
        "name": "Trailblazer",
        "category": "title",
        "value": "Trailblazer",
        "price": 250,
        "description": "A short title shown under your name on the card.",
    },
    {
        "id": "architect",
        "name": "Community Architect",
        "category": "title",
        "value": "Community Architect",
        "price": 350,
        "description": "A project-focused profile title.",
    },
    {
        "id": "mentor",
        "name": "Peer Mentor",
        "category": "title",
        "value": "Peer Mentor",
        "price": 450,
        "description": "A community-minded profile title.",
    },
    {
        "id": "starburst",
        "name": "Starburst",
        "category": "sticker",
        "value": "starburst",
        "price": 180,
        "description": "A bright gold star badge for your profile card.",
    },
    {
        "id": "sprout",
        "name": "Fresh Start",
        "category": "sticker",
        "value": "sprout",
        "price": 180,
        "description": "A green leaf badge celebrating steady progress.",
    },
    {
        "id": "comet",
        "name": "Comet Trail",
        "category": "sticker",
        "value": "comet",
        "price": 220,
        "description": "A cool blue comet badge for builders on the move.",
    },
)

ITEM_BY_ID = {item["id"]: item for item in SHOP_ITEMS}
SHOP_CHOICES = [
    discord.app_commands.Choice(name=f"{item['name']} ({item['price']} AG)", value=item["id"])
    for item in SHOP_ITEMS
]
EQUIP_CHOICES = [*SHOP_CHOICES, discord.app_commands.Choice(name="Reset to standard", value="standard")]

_CATEGORY_COLUMNS = {"frame": "card_frame", "title": "card_title", "sticker": "card_sticker"}


def _archgems_label(value: int) -> str:
    return f"{int(value):,} ArchGems (AG)"


def _item_for(raw: str) -> dict | None:
    key = "_".join((raw or "").strip().lower().replace("-", " ").split())
    return next(
        (item for item in SHOP_ITEMS if key in (item["id"], "_".join(item["name"].lower().split()))),
        None,
    )


def _equipped_name(category: str, value: str, fallback: str) -> str:
    return next(
        (item["name"] for item in SHOP_ITEMS if item["category"] == category and item["value"] == value),
        fallback,
    )


def _item_is_equipped(user: dict, item: dict) -> bool:
    return str(user.get(_CATEGORY_COLUMNS[item["category"]]) or "") == str(item["value"])


def _item_state(user: dict, inventory: set[str], item: dict) -> str:
    if _item_is_equipped(user, item):
        return "Equipped"
    if item["id"] in inventory:
        return "Owned"
    return "Available"


def build_shop_embed(discord_id: str | int, selected_item_id: str | None = None) -> discord.Embed:
    user = db.get_user(str(discord_id)) if db is not None else None
    if user is None:
        return discord.Embed(
            title="Higharch Workshop",
            description="Register first to collect ArchGems (AG) and customize your profile card.",
            color=discord.Color.from_rgb(49, 63, 69),
        )

    inventory = db.get_shop_inventory(str(discord_id))
    selected = ITEM_BY_ID.get(selected_item_id or "", SHOP_ITEMS[0])
    state = _item_state(user, inventory, selected)
    wallet = int(user.get("shop_tokens", 0))
    current_frame = user.get("card_frame") or "none"
    current_title = user.get("card_title") or ""
    current_sticker = user.get("card_sticker") or ""
    embed = discord.Embed(
        title="HIGHARCH WORKSHOP · CARD STYLE GALLERY",
        description=(
            f"**Wallet:** {_archgems_label(wallet)}\n"
            f"**Frame:** {_equipped_name('frame', current_frame, 'Standard')}  ·  "
            f"**Title:** {_equipped_name('title', current_title, 'Community builder')}  ·  "
            f"**Sticker:** {_equipped_name('sticker', current_sticker, 'None')}\n"
            "Choose an item to see its details. Preview it on your full-size card before you buy."
        ),
        color=discord.Color.from_rgb(49, 63, 69),
    )

    if state == "Available":
        balance_note = (
            f"After purchase: **{wallet - selected['price']:,} AG left**"
            if wallet >= selected["price"]
            else f"Still needed: **{selected['price'] - wallet:,} AG**"
        )
    else:
        balance_note = "Already in your collection."
    embed.add_field(
        name=f"FEATURED ITEM · {selected['name']}",
        value=(
            f"**{selected['price']:,} AG** · {selected['category'].title()}\n"
            f"{selected['description']}\n"
            f"**Status:** {state} · {balance_note}"
        ),
        inline=False,
    )

    for category, heading in (("frame", "Frames"), ("title", "Profile titles"), ("sticker", "Profile stickers")):
        items = [item for item in SHOP_ITEMS if item["category"] == category]
        lines = []
        for item in items:
            item_state = _item_state(user, inventory, item)
            marker = {"Equipped": "✦", "Owned": "✓", "Available": "◦"}[item_state]
            lines.append(f"{marker} **{item['name']}** · {item['price']:,} AG · {item_state}")
        embed.add_field(name=f"{heading} · {len(items)} styles", value="\n".join(lines), inline=True)

    embed.set_footer(text="Select an item for details · Preview selection shows the full-size card mockup")
    return embed


async def make_shop_display(
    discord_user,
    discord_id: str | int,
    selected_item_id: str | None = None,
) -> tuple[discord.Embed, discord.File | None]:
    """Build the shop gallery with a full-size preview of its selected item."""
    embed = build_shop_embed(discord_id, selected_item_id)
    if db is None or card is None:
        return embed, None

    user = db.get_user(str(discord_id))
    if user is None:
        return embed, None

    selected = ITEM_BY_ID.get(selected_item_id or "", SHOP_ITEMS[0])
    preview_user = dict(user)
    preview_user[_CATEGORY_COLUMNS[selected["category"]]] = selected["value"]
    try:
        image = await card.render_profile_card(discord_user, preview_user)
    except Exception:
        return embed, None

    embed.set_image(url="attachment://shop_preview.png")
    return embed, discord.File(image, filename="shop_preview.png")


def _purchase(discord_id: str | int, item_id: str) -> tuple[str, int, dict | None]:
    item = ITEM_BY_ID[item_id]
    if db is None:
        return "unavailable", 0, item
    status, wallet = db.purchase_shop_item(
        discord_id,
        item["id"],
        item["price"],
        item["category"],
        item["value"],
    )
    return status, wallet, item


def _equip(discord_id: str | int, item_id: str) -> tuple[str, int, dict | None]:
    if db is None:
        return "unavailable", 0, None
    if item_id == "standard":
        status, wallet = db.reset_card_style(discord_id)
        return status, wallet, None
    item = ITEM_BY_ID[item_id]
    status, wallet = db.equip_shop_item(
        discord_id,
        item["id"],
        item["category"],
        item["value"],
    )
    return status, wallet, item


def _result_text(action: str, status: str, wallet: int, item: dict | None) -> str:
    if status == "unavailable":
        return "The profile shop is temporarily unavailable."
    if status == "unregistered":
        return "Register before using the profile shop."
    if action == "buy":
        if status == "owned":
            return f"You already own **{item['name']}**. Use `equip {item['id']}` to switch to it."
        if status == "insufficient":
            return f"**{item['name']}** costs {item['price']:,} AG; your wallet has {wallet:,} AG."
        return f"Unlocked and equipped **{item['name']}**. Wallet: {_archgems_label(wallet)}."
    if status == "not_owned":
        return f"You do not own **{item['name']}** yet. Use `buy {item['id']}` to unlock it."
    if status == "equipped":
        name = item["name"] if item else "the standard card style"
        return f"Equipped **{name}**. Wallet: {_archgems_label(wallet)}."
    return "That profile style could not be updated."


def purchase_item(discord_id: str | int, item_id: str) -> str:
    if item_id not in ITEM_BY_ID:
        return "Choose an item from the shop catalog."
    status, wallet, item = _purchase(discord_id, item_id)
    return _result_text("buy", status, wallet, item)


def equip_item(discord_id: str | int, item_id: str) -> str:
    if item_id != "standard" and item_id not in ITEM_BY_ID:
        return "Choose an item from the shop catalog."
    status, wallet, item = _equip(discord_id, item_id)
    return _result_text("equip", status, wallet, item)


class ShopView(discord.ui.View):
    def __init__(self, target_user_id: int | str, selected_item_id: str | None = None) -> None:
        super().__init__(timeout=180)
        self.target_user_id = str(target_user_id)
        user = db.get_user(self.target_user_id) if db is not None else None
        equipped = next(
            (item["id"] for item in SHOP_ITEMS if user and _item_is_equipped(user, item)),
            SHOP_ITEMS[0]["id"],
        )
        self.selected_item_id = selected_item_id if selected_item_id in ITEM_BY_ID else equipped
        self._sync_select_default()

    def _sync_select_default(self) -> None:
        for child in self.children:
            if isinstance(child, discord.ui.Select):
                for option in child.options:
                    option.default = option.value == self.selected_item_id

    async def _refresh_shop_message(self, interaction: discord.Interaction) -> None:
        if interaction.message is None:
            return
        embed, image_file = await make_shop_display(
            interaction.user,
            self.target_user_id,
            self.selected_item_id,
        )
        await interaction.message.edit(
            embed=embed,
            attachments=[image_file] if image_file is not None else [],
            view=self,
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if str(interaction.user.id) != self.target_user_id:
            await interaction.response.send_message("Open your own shop with `/shop`.", ephemeral=True)
            return False
        return True

    @discord.ui.select(
        placeholder="Browse frames, titles, and profile stickers",
        options=[
            discord.SelectOption(
                label=item["name"],
                description=f"{item['price']} AG · {item['category'].title()}",
                value=item["id"],
                default=index == 0,
            )
            for index, item in enumerate(SHOP_ITEMS)
        ],
    )
    async def select_item(self, interaction: discord.Interaction, select: discord.ui.Select) -> None:
        self.selected_item_id = select.values[0]
        self._sync_select_default()
        await interaction.response.defer()
        embed, image_file = await make_shop_display(
            interaction.user,
            self.target_user_id,
            self.selected_item_id,
        )
        if interaction.message is not None:
            await interaction.message.edit(
                embed=embed,
                attachments=[image_file] if image_file is not None else [],
                view=self,
            )

    @discord.ui.button(label="Unlock & equip", style=discord.ButtonStyle.primary)
    async def buy_selected(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        status, wallet, item = _purchase(self.target_user_id, self.selected_item_id)
        await interaction.response.send_message(_result_text("buy", status, wallet, item), ephemeral=True)
        await self._refresh_shop_message(interaction)

    @discord.ui.button(label="Equip selected", style=discord.ButtonStyle.secondary)
    async def equip_selected(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        status, wallet, item = _equip(self.target_user_id, self.selected_item_id)
        await interaction.response.send_message(_result_text("equip", status, wallet, item), ephemeral=True)
        await self._refresh_shop_message(interaction)

    @discord.ui.button(label="Reset style", style=discord.ButtonStyle.secondary)
    async def reset_style(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        status, wallet, item = _equip(self.target_user_id, "standard")
        await interaction.response.send_message(_result_text("equip", status, wallet, item), ephemeral=True)
        await self._refresh_shop_message(interaction)

    @discord.ui.button(label="Preview selection", style=discord.ButtonStyle.success)
    async def preview_card(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if db is None or card is None:
            await interaction.response.send_message("Card preview is currently unavailable.", ephemeral=True)
            return
        user = db.get_user(self.target_user_id)
        if user is None:
            await interaction.response.send_message("Register first to preview a profile card.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        embed, image_file = await make_shop_display(
            interaction.user,
            self.target_user_id,
            self.selected_item_id,
        )
        if image_file is None:
            await interaction.followup.send("Card preview is currently unavailable.", ephemeral=True)
            return
        item = ITEM_BY_ID[self.selected_item_id]
        await interaction.followup.send(
            content=f"Previewing **{item['name']}** · {item['price']:,} AG",
            file=image_file,
            ephemeral=True,
        )


async def handle_shop(message) -> None:
    if db is None:
        await message.reply("The profile shop is currently unavailable.")
        return
    if db.get_user(str(message.author.id)) is None:
        await message.reply("Register first to collect ArchGems (AG) and customize your profile card.")
        return
    view = ShopView(message.author.id)
    embed, image_file = await make_shop_display(message.author, message.author.id, view.selected_item_id)
    kwargs = {"embed": embed, "view": view}
    if image_file is not None:
        kwargs["file"] = image_file
    await message.reply(**kwargs)


async def handle_buy(message, raw_item: str) -> None:
    item = _item_for(raw_item)
    if item is None:
        await message.reply("Choose an item ID from `shop`, such as `!buy copperline`.")
        return
    embed, image_file = await make_shop_display(message.author, message.author.id, item["id"])
    kwargs = {"embed": embed, "view": ShopView(message.author.id, item["id"])}
    if image_file is not None:
        kwargs["file"] = image_file
    await message.reply(purchase_item(message.author.id, item["id"]), **kwargs)


async def handle_equip(message, raw_item: str) -> None:
    item_id = "standard" if raw_item.strip().lower() in ("standard", "default", "reset") else None
    item = _item_for(raw_item)
    if item is not None:
        item_id = item["id"]
    if item_id is None:
        await message.reply("Choose an owned item from `shop`, or use `!equip standard` to reset your card style.")
        return
    selected = item_id if item_id != "standard" else None
    embed, image_file = await make_shop_display(message.author, message.author.id, selected)
    kwargs = {"embed": embed, "view": ShopView(message.author.id, selected)}
    if image_file is not None:
        kwargs["file"] = image_file
    await message.reply(equip_item(message.author.id, item_id), **kwargs)


def run(logger=None) -> None:
    log = logger.working if logger and hasattr(logger, "working") else print
    log("shop: ArchGems card style gallery ready")
