"""How ids in the save map to message keys of the game's text files.

Every rule was checked against the unpacked game tables (counts and cross-checks are in tests/ and the
README); a rule that finds no text simply leaves that id unnamed.
"""

ITEM_NORMAL = 0x41  # id >> 20 of ordinary items (ItemData ids 0x4100000 + n)

ARMOR_PARTS = {
    0xC1: ("head", "A_Head"),
    0xC2: ("chest", "A_Chest"),
    0xC3: ("arm", "A_Arm"),
    0xC4: ("waist", "A_Waist"),
    0xC5: ("leg", "A_Leg"),
}
# weapon class (id >> 20) -> (label, message key prefix)
WEAPON_CLASSES = {
    0x81: ("Great Sword", "W_GreatSword"),
    0x82: ("Sword & Shield", "W_ShortSword"),
    0x83: ("Hammer", "W_Hammer"),
    0x84: ("Lance", "W_Lance"),
    0x85: ("Long Sword", "W_LongSword"),
    0x86: ("Switch Axe", "W_SlashAxe"),
    0x87: ("Gunlance", "W_GunLance"),
    0x88: ("Dual Blades", "W_DualBlades"),
    0x89: ("Hunting Horn", "W_Horn"),
    0x8A: ("Insect Glaive", "W_InsectGlaive"),
    0x8B: ("Charge Blade", "W_ChargeAxe"),
    0x8C: ("Light Bowgun", "W_LightBowgun"),
    0x8D: ("Heavy Bowgun", "W_HeavyBowgun"),
    0x8E: ("Bow", "W_Bow"),
    0x8F: ("Kinsect", "IG_Insect"),
}
TALISMAN_CLASS = 0x101
HYAKURYU_DECO_BASE = 0x100001  # first Rampage decoration id (-> HyakuryuDeco_000)


def item_key(item_id):
    if item_id >> 20 != ITEM_NORMAL:
        return None
    return f"I_{item_id & 0xFFFFF:04d}_Name"


def rampage_deco_key(deco_id):
    """Rampage decorations 0x100001.. -> HyakuryuDeco_000 (the other decoration and the skill keys come from `derive`)."""
    if deco_id >= HYAKURYU_DECO_BASE:
        return f"HyakuryuDeco_{deco_id - HYAKURYU_DECO_BASE:03d}_Name"
    return None


def armor_key(armor_id):
    part = ARMOR_PARTS.get(armor_id >> 20)
    if part is None:
        return None
    return f"{part[1]}_{armor_id & 0xFFFFF:03d}_Name"


def weapon_keys(weapon_id):
    entry = WEAPON_CLASSES.get(weapon_id >> 20)
    if entry is None:
        return []
    number = weapon_id & 0xFFFFF
    return [f"{entry[1]}_{number:03d}_Name", f"{entry[1]}_{number:03d}_Name_MR"]


def talisman_key(talisman_id):
    if talisman_id >> 20 != 0x101:
        return None
    return f"Talisman_{talisman_id & 0xFFFFF:03d}_Name"


def series_key(series):
    return f"ArmorSeries_Hunter_{series:03d}"


# ---- icon cells (cmn_equipicon_iam atlas: 5 columns of 48 px, grey glyphs tinted by the rarity colour) ----
EQUIP_ICON_CELL = 48
EQUIP_ICON_COLUMNS = 5
ARMOR_CELLS = {0xC1: 0, 0xC2: 1, 0xC3: 2, 0xC4: 3, 0xC5: 4}  # head, chest, arms, waist, legs
TALISMAN_CELL = 5
# weapon class (id >> 20) -> cell; read by eye from the atlas, the 3 bowgun/bow cells (26-28) follow the class order
WEAPON_CELLS = {
    0x81: 16, 0x82: 15, 0x83: 21, 0x84: 19, 0x85: 17, 0x86: 23, 0x87: 20,
    0x88: 18, 0x89: 22, 0x8A: 25, 0x8B: 24, 0x8C: 26, 0x8D: 27, 0x8E: 28,
}
# decoration level -> glyph index in the item atlases (cmn_icon_iam 64-66; Sunbreak atlas cell 0 = index 200)
DECO_GLYPHS = {1: 64, 2: 65, 3: 66, 4: 200}
EQUIP_CELLS_USED = sorted({*ARMOR_CELLS.values(), TALISMAN_CELL, *WEAPON_CELLS.values()})
