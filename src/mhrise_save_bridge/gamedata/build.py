"""build-cache: read names and icons from the user's own game folder into a local cache.

Nothing here is shipped: the cache lives in the user's cache folder (names.json + icons/) and is built on
their machine from their own installed game. Unpacking uses the external ree-pak-cli (the user supplies it).
"""

import json
import os
import re
import shutil
import subprocess
import tempfile

from datetime import datetime
from importlib import resources
from pathlib import Path

from mhrise_save_bridge.gamedata import (
    augment,
    derive,
    melding,
    research,
    rules,
    tex,
    tints,
)
from mhrise_save_bridge.gamedata.msg import read_msg
from mhrise_save_bridge.gamedata.rsz import read_user

CACHE_FORMAT = 1
ICON_CELL = 48
ICON_COLUMNS = 10
MR_ICON_BASE = 200  # icon index >= 200 lives in the Sunbreak atlas at index - 200
REJECTED = "#Rejected#"
PAK_NAME = re.compile(r"^re_chunk_000\.pak(\.patch_(\d+)\.pak)?$")
ROOT = "natives/stm/"
D = ROOT + "data/define/player/"
ITEM_DIR = ROOT + "data/system/contentsidsystem/item/normal/"
TEX_DIR = ROOT + "gui/80_texture/"
ALCHEMY_DIR = ROOT + "data/define/lobby/facility/alchemy/"


class BuildError(Exception):
    """The cache could not be built (message tells the user what to fix)."""


def default_cache_dir():
    base = os.environ.get("MHRISE_CACHE_DIR")
    if base:
        return Path(base)
    xdg = os.environ.get("XDG_CACHE_HOME")
    return (Path(xdg) if xdg else Path.home() / ".cache") / "mhrise-save-bridge"


def find_game_dir():
    candidates = [
        Path.home() / ".local/share/Steam/steamapps/common/MonsterHunterRise",
        Path.home() / ".steam/steam/steamapps/common/MonsterHunterRise",
        Path("C:/Program Files (x86)/Steam/steamapps/common/MonsterHunterRise"),
    ]
    for path in candidates:
        if (path / "re_chunk_000.pak").exists():
            return path
    return None


def game_paks(game_dir):
    """The base pak and its patches, oldest first (later ones override earlier ones)."""
    found = []
    for path in Path(game_dir).iterdir():
        match = PAK_NAME.match(path.name)
        if match:
            found.append((int(match.group(2) or 0), path))
    if not found or found[0][0] != 0:
        raise BuildError(f"no re_chunk_000.pak in {game_dir}: point --game at the Monster Hunter Rise folder")
    return [path for _, path in sorted(found)]


def pak_paths_file():
    return resources.files("mhrise_save_bridge").joinpath("data/pak_paths.list")


def unpack(game_dir, ree_pak_cli, out_dir):
    """Unpack only the files listed in data/pak_paths.list (read-only on the game folder)."""
    paks = game_paks(game_dir)
    with tempfile.TemporaryDirectory() as tmp:
        list_file = Path(tmp) / "paths.list"
        list_file.write_text(pak_paths_file().read_text(encoding = "utf-8"), encoding = "utf-8")
        pak_list = Path(tmp) / "paks.txt"
        pak_list.write_text("\n".join(str(path) for path in paks) + "\n", encoding = "utf-8")
        result = subprocess.run(
            [
                str(ree_pak_cli), "unpack", "-p", str(list_file), "--input-list", str(pak_list),
                "-o", str(out_dir), "--skip-unknown", "--override",
            ],
            capture_output = True,
            text = True,
        )
    if result.returncode != 0:
        raise BuildError(f"ree-pak-cli failed: {result.stderr.strip()[-400:]}")
    return paks


def _find(out_dir, relative):
    """Newest copy of a file: the unpacker writes one folder per pak, patches override the base."""
    folders = sorted(
        (path for path in Path(out_dir).iterdir() if path.is_dir()),
        key = lambda path: (PAK_NAME.match(path.name) is None, path.name.count("patch"), path.name),
        reverse = True,
    )
    for folder in folders:
        candidate = folder / relative
        if candidate.exists():
            return candidate
    return None


def _read(out_dir, relative):
    path = _find(out_dir, relative)
    if path is None:
        raise BuildError(f"missing {relative} in the unpacked game files (game update?)")
    return path.read_bytes()


def _msg(out_dir, base):
    """Merge a .msg with its Sunbreak twin (<name>_mr.msg); rejected placeholders are dropped."""
    merged = {}
    for suffix in ("", "_mr"):
        relative = base.replace(".msg.", f"{suffix}.msg.")
        path = _find(out_dir, relative)
        if path is not None:
            merged.update(read_msg(path.read_bytes()))
    return {key: text.strip() for key, text in merged.items() if text.strip() and REJECTED not in text}


def _params(out_dir, relative):
    result = read_user(_read(out_dir, relative))
    return [fields for instance in result["instances"] if instance for name, fields in [instance] if name.endswith(".Param")]


def _typed(out_dir, relative, suffix):
    result = read_user(_read(out_dir, relative))
    return result, [fields for instance in result["instances"] if instance for name, fields in [instance] if name.endswith(suffix)]


def build_melding(out_dir):
    """The charm rules from the Melding tables (patch files override the base files, see _find)."""
    def rows(name, suffix = ".Param"):
        return _typed(out_dir, ALCHEMY_DIR + name + ".user.2", suffix)[1]

    result, skill_params = _typed(out_dir, ALCHEMY_DIR + "slotnumtable.user.2", "SkillParam")
    groups = []
    for instance in result["instances"]:
        if instance and instance[0].endswith("SlotParam"):
            groups.append([result["instances"][ref[1]][1] for ref in instance[1]["_SlotParam"]])
    tables = {
        "skill": rows("alchemyplskilltable"),
        "slot": (skill_params, groups),
        "mystery": rows("mysteryslotnumtable", "MysterySkillParam"),
        "gradeworth": rows("gradeworthtable"),
        "slotworth": rows("slotworthtable"),
        "raretype": rows("raretypetable"),
    }
    if len(groups) != 3 or not tables["skill"] or not tables["mystery"]:
        raise BuildError("the Melding tables look different from the known layout (game update?)")
    return melding.extract(tables)


RESEARCH_TABLE = "natives/stm/quest/randommystery/mysteryresearchpointtable.user.2"


def build_augment(out_dir):
    """The augmentation (Qurious Crafting) + Rampage rules: custombuildup tables, armor/weapon table numbers, Rampage decorations."""
    folder = D + "equip/custombuildup/"
    weapons = []
    for code, (_, prefix) in rules.WEAPON_CLASSES.items():
        if prefix == "IG_Insect":
            continue
        name = {"W_GreatSword": "greatsword", "W_ShortSword": "shortsword", "W_Hammer": "hammer", "W_Lance": "lance",
                "W_LongSword": "longsword", "W_SlashAxe": "slashaxe", "W_GunLance": "gunlance",
                "W_DualBlades": "dualblades", "W_Horn": "horn", "W_InsectGlaive": "insectglaive",
                "W_ChargeAxe": "chargeaxe", "W_LightBowgun": "lightbowgun", "W_HeavyBowgun": "heavybowgun",
                "W_Bow": "bow"}[prefix]
        weapons += _params(out_dir, D + f"weapon/{name}/{name}basedata.user.2")
    categories = _msg(out_dir, folder + "custombuildupcategory_name_mr.msg.539100710")
    tables = {
        "base": _params(out_dir, folder + "custombuildupbaseuserdata.user.2"),
        "armor_lot": _params(out_dir, folder + "custombuilduparmorlotuserdata.user.2"),
        "weptable": _params(out_dir, folder + "custombuildupweptableuserdata.user.2"),
        "skill_detail": _params(out_dir, folder + "custombuildupequipskilldetailuserdata.user.2"),
        "armor": _params(out_dir, D + "armor/armorbasedata.user.2"),
        "weapon": weapons,
        "ramp_deco": _params(out_dir, D + "equip/hyakuryudeco/hyakuryudecobasedata.user.2"),
        "category_names": {
            str(int(key.split("_")[1])): text
            for key, text in categories.items() if key.startswith("CustomBuildupCategory_0") and key.endswith("_Name")
        },
    }
    return augment.extract(tables)


def build_research(out_dir):
    """The Anomaly Research point ranges (level range -> points per level)."""
    return research.extract(_params(out_dir, RESEARCH_TABLE))


def _lookup(texts, keys):
    for key in keys:
        if key in texts:
            return texts[key]
    return None


def _coverage(named, total):
    return [len(named), total]


def build_names(out_dir):
    """Names for every area plus the coverage numbers (named, total) of the game tables."""
    names = {"items": {}, "item_icons": {}, "decorations": {}, "weapons": {}, "armors": {}, "armor_series": {},
             "talismans": {}, "skills": {}, "gear_icons": {}, "deco_icons": {}}
    coverage = {}
    unnamed = {}

    items = _msg(out_dir, ITEM_DIR + "itemname.msg.539100710")
    rows = list({row["_Id"]: row for row in _params(out_dir, ITEM_DIR + "itemdata.user.2")
                 if row["_Id"] >> 20 == rules.ITEM_NORMAL}.values())
    for row in rows:
        text = items.get(rules.item_key(row["_Id"]))
        names["item_icons"][str(row["_Id"])] = [row["_IconChara"], row["_IconColor"]]
        if text:
            names["items"][str(row["_Id"])] = text
    coverage["items"] = _coverage(names["items"], len(rows))

    texts = _msg(out_dir, D + "equip/decorations/decorations_name.msg.539100710")
    texts.update(_msg(out_dir, D + "equip/hyakuryudeco/hyakuryudeco_name_mr.msg.539100710"))
    rows = _params(out_dir, D + "equip/decorations/decorationsbasedata.user.2")
    rows += _params(out_dir, D + "equip/hyakuryudeco/hyakuryudecobasedata.user.2")
    rows_deco = rows
    deco_map = derive.deco_keys(rows, texts)
    names["checks"] = {"decoration_name_families_disagreeing": derive.family_conflicts(rows, deco_map, texts)}
    for row in rows:
        text = texts.get(deco_map.get(row["_Id"]) or rules.rampage_deco_key(row["_Id"]) or "")
        if text:
            names["decorations"][str(row["_Id"])] = text
        glyph = rules.DECO_GLYPHS.get(row.get("_DecorationLv", row.get("_SlotType")))
        if glyph is not None:
            names["deco_icons"][str(row["_Id"])] = [glyph, row["_IconColor"]]
    coverage["decorations"] = _coverage(names["decorations"], len(rows))

    skills = _msg(out_dir, D + "skill/plequipskill/playerskill_name.msg.539100710")
    rows = _params(out_dir, D + "skill/plequipskill/plequipskillbasedata.user.2")
    skill_map = derive.skill_keys(rows, skills)
    for row in rows:
        text = skills.get(skill_map.get(row["_Id"]) or "")
        if text:
            names["skills"][str(row["_Id"])] = text
    coverage["skills"] = _coverage(names["skills"], len(rows))

    series = _msg(out_dir, D + "armor/armorseries_hunter_name.msg.539100710")
    rows = [row for row in _params(out_dir, D + "armor/armorbasedata.user.2") if row["_IsValid"]]
    rows_armor = rows
    parts = {}
    for code, (_, prefix) in rules.ARMOR_PARTS.items():
        folder = prefix.split("_")[1].lower()
        parts[code] = _msg(out_dir, D + f"armor/{folder}/a_{folder}_name.msg.539100710")
    for row in rows:
        text = parts.get(row["_Id"] >> 20, {}).get(rules.armor_key(row["_Id"]) or "")
        if text:
            names["armors"][str(row["_Id"])] = text
        cell = rules.ARMOR_CELLS.get(row["_Id"] >> 20)
        if cell is not None:
            names["gear_icons"][str(row["_Id"])] = [cell, row["_Rare"]]
        label = series.get(rules.series_key(row["_Series"]))
        if label:
            names["armor_series"][str(row["_Id"])] = label
    coverage["armors"] = _coverage(names["armors"], len(rows))

    total = 0
    weapon_icon_total = 0
    folders = {"W_GreatSword": "greatsword", "W_ShortSword": "shortsword", "W_Hammer": "hammer", "W_Lance": "lance",
               "W_LongSword": "longsword", "W_SlashAxe": "slashaxe", "W_GunLance": "gunlance",
               "W_DualBlades": "dualblades", "W_Horn": "horn", "W_InsectGlaive": "insectglaive",
               "W_ChargeAxe": "chargeaxe", "W_LightBowgun": "lightbowgun", "W_HeavyBowgun": "heavybowgun",
               "W_Bow": "bow", "IG_Insect": "insect"}
    for code, (_, prefix) in rules.WEAPON_CLASSES.items():
        folder = folders[prefix]
        if prefix == "IG_Insect":
            weapon_texts = _msg(out_dir, D + "weapon/insect/ig_insect_name.msg.539100710")
        else:
            weapon_texts = _msg(out_dir, D + f"weapon/{folder}/{folder}_name.msg.539100710")
        rows = _params(out_dir, D + f"weapon/{folder}/{folder}basedata.user.2")
        total += len(rows)
        if code in rules.WEAPON_CELLS:
            weapon_icon_total += len(rows)
        for row in rows:
            if code in rules.WEAPON_CELLS and "_RareType" in row:
                names["gear_icons"][str(row["_Id"])] = [rules.WEAPON_CELLS[code], row["_RareType"]]
            text = _lookup(weapon_texts, rules.weapon_keys(row["_Id"]))
            if text:
                names["weapons"][str(row["_Id"])] = text
    coverage["weapons"] = _coverage(names["weapons"], total)
    weapon_icons = sum(1 for key in names["gear_icons"] if int(key) >> 20 in rules.WEAPON_CELLS)
    coverage["weapon icons"] = [weapon_icons, weapon_icon_total]
    coverage["armor icons"] = [sum(1 for key in names["gear_icons"] if int(key) >> 20 in rules.ARMOR_CELLS), len(rows_armor)]
    coverage["decoration icons"] = [len(names["deco_icons"]), len(rows_deco)]

    talismans = _msg(out_dir, D + "equip/talisman/talisman_name.msg.539100710")
    numbers = sorted(int(key.split("_")[1]) for key in talismans if key.split("_")[1].isdigit())
    for number in numbers:
        names["talismans"][str(0x10100000 + number)] = talismans[f"Talisman_{number:03d}_Name"]
    coverage["talismans"] = _coverage(names["talismans"], len(numbers))
    talisman_rows = _params(out_dir, D + "equip/talisman/pltalismanbasedata.user.2")
    for row in talisman_rows:
        names["gear_icons"][str(row["_Id"])] = [rules.TALISMAN_CELL, row["_Rare"]]
    coverage["talisman icons"] = [sum(1 for key in names["gear_icons"] if int(key) >> 20 == rules.TALISMAN_CLASS), len(talisman_rows)]
    return names, coverage


def build_icons(out_dir, names, icon_dir):
    """Crop the item glyphs used by ItemData from the game's icon atlases into PNG files."""
    atlases = {}
    for key, relative in (("base", "cmn_icon_iam.tex.28"), ("mr", "cmn_icon_mr_iam.tex.28")):
        atlases[key] = tex.tex_to_image(_read(out_dir, TEX_DIR + relative))
    icon_dir.mkdir(parents = True, exist_ok = True)
    wanted = sorted({chara for chara, _ in names["item_icons"].values()} | {glyph for glyph, _ in names.get("deco_icons", {}).values()})
    written = 0
    for chara in wanted:
        atlas = atlases["mr"] if chara >= MR_ICON_BASE else atlases["base"]
        index = chara - MR_ICON_BASE if chara >= MR_ICON_BASE else chara
        column = index % ICON_COLUMNS
        row = index // ICON_COLUMNS
        box = (column * ICON_CELL, row * ICON_CELL, (column + 1) * ICON_CELL, (row + 1) * ICON_CELL)
        if box[3] > atlas.size[1] or box[2] > atlas.size[0]:
            continue
        crop = atlas.crop(box)
        if crop.getchannel("A").getbbox() is None:
            continue  # empty cell
        crop.save(icon_dir / f"{chara}.png")
        written += 1
    return written, len(wanted)


def build_equip_icons(out_dir, icon_dir):
    """Crop the grey weapon/armor/talisman cells of cmn_equipicon_iam into icons/equip_<cell>.png."""
    atlas = tex.tex_to_image(_read(out_dir, TEX_DIR + "cmn_equipicon_iam.tex.28"))
    icon_dir.mkdir(parents = True, exist_ok = True)
    written = 0
    for cell in rules.EQUIP_CELLS_USED:
        column = cell % rules.EQUIP_ICON_COLUMNS
        row = cell // rules.EQUIP_ICON_COLUMNS
        size = rules.EQUIP_ICON_CELL
        crop = atlas.crop((column * size, row * size, (column + 1) * size, (row + 1) * size))
        if crop.getchannel("A").getbbox() is None:
            continue
        crop.save(icon_dir / f"equip_{cell}.png")
        written += 1
    return written, len(rules.EQUIP_CELLS_USED)


def build_tints(out_dir):
    """The game's own colour tables: item/decoration colours (0..17) and rarity colours (_Rare 0..9)."""
    item = tints.item_tints(_read(out_dir, ROOT + "gui/01_common/itemicon.gui.430033"))
    rare, _ = tints.rarity_and_common_tints(_read(out_dir, ROOT + "gui/01_common/equipicon.gui.430033"))
    return {"item": [list(rgb) for rgb in item], "rare": [list(rgb) for rgb in rare]}


def build_cache(game_dir, ree_pak_cli, cache_dir = None, progress = print):
    """Build names.json (+ icons/ when Pillow is available). Returns the summary dict written to names.json."""
    cache_dir = Path(cache_dir) if cache_dir else default_cache_dir()
    ree_pak_cli = shutil.which(str(ree_pak_cli)) if ree_pak_cli else None
    if ree_pak_cli is None:
        raise BuildError("ree-pak-cli not found: pass --ree-pak-cli PATH (see README, 'Names and icons')")
    with tempfile.TemporaryDirectory(prefix = "mhrise-pak-") as tmp:
        progress("unpacking the needed game files (read-only)")
        paks = unpack(game_dir, ree_pak_cli, tmp)
        progress("reading names")
        names, coverage = build_names(tmp)
        cache_dir.mkdir(parents = True, exist_ok = True)
        icon_dir = cache_dir / "icons"
        if icon_dir.exists():
            shutil.rmtree(icon_dir)
        try:
            progress("converting item icons")
            written, wanted = build_icons(tmp, names, icon_dir)
            coverage["item icons"] = [written, wanted]
            progress("converting weapon / armor / charm icons")
            coverage["equipment glyphs"] = list(build_equip_icons(tmp, icon_dir))
            names["tints"] = build_tints(tmp)
        except (tex.TexError, tints.TintError, BuildError) as error:
            progress(f"icons skipped (or only partly built): {error}")
        try:
            progress("reading the Melding tables (charm rules)")
            rules_data = build_melding(tmp)
        except (BuildError, KeyError, ValueError, IndexError) as error:
            rules_data = None
            progress(f"charm rules skipped: {error}")
        try:
            progress("reading the augmentation tables (Qurious Crafting, Rampage)")
            augment_data = build_augment(tmp)
        except (BuildError, KeyError, ValueError, IndexError) as error:
            augment_data = None
            progress(f"augmentation rules skipped: {error}")
        try:
            research_data = build_research(tmp)
        except (BuildError, KeyError, ValueError, IndexError) as error:
            research_data = None
            progress(f"AR table skipped: {error}")
    names["coverage"] = coverage
    names["format"] = CACHE_FORMAT
    names["language"] = "en"
    names["built"] = datetime.now().isoformat(timespec = "seconds")
    names["source"] = [f"{path.name} ({path.stat().st_size} bytes)" for path in paks]
    melding_path = cache_dir / "melding.json"
    if rules_data is not None:
        melding_path.write_text(json.dumps(rules_data), encoding = "utf-8")
    elif melding_path.exists():
        melding_path.unlink()
    augment_path = cache_dir / "augment.json"
    if augment_data is not None:
        augment_path.write_text(json.dumps(augment_data), encoding = "utf-8")
    elif augment_path.exists():
        augment_path.unlink()
    research_path = cache_dir / "research.json"
    if research_data is not None:
        research_path.write_text(json.dumps(research_data), encoding = "utf-8")
    elif research_path.exists():
        research_path.unlink()
    (cache_dir / "names.json").write_text(json.dumps(names, ensure_ascii = False, indent = 0), encoding = "utf-8")
    return names
