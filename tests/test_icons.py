"""Weapon / armor / charm / decoration icons: colour tables, cell crops, cache lookups and fallbacks."""

import json
import struct

import pytest

from mhrise_save_bridge.gamedata import build
from mhrise_save_bridge.gamedata import cache
from mhrise_save_bridge.gamedata import rules
from mhrise_save_bridge.gamedata import tints
from tests import gamefiles


def gui_blob(colors, stride = 712):
    """A fake GUI file: one ColorScale block per colour at a fixed stride, doubles at the real offsets."""
    raw = bytearray(300 + stride * (len(colors) + 2))
    for number, rgb in enumerate(colors):
        position = 300 + stride * number + 100
        raw[position:position + len(tints.MARKER)] = tints.MARKER
        for offset, value in zip(tints.RGB_OFFSETS, rgb):
            struct.pack_into("<d", raw, position - offset, value)
    return bytes(raw)


def test_read_blocks_returns_0_255_values_in_order():
    colors = [(0.0, 0.5, 1.0), (1.0, 1.0, 0.262)] + [(0.1, 0.2, 0.3)] * 16
    assert tints.read_blocks(gui_blob(colors), 18)[:2] == [(0, 128, 255), (255, 255, 67)]
    assert len(tints.item_tints(gui_blob(colors))) == 18


def test_read_blocks_refuses_a_file_it_does_not_know():
    colors = [(0.5, 0.5, 0.5)] * 5
    with pytest.raises(tints.TintError):
        tints.read_blocks(gui_blob(colors), 18)  # too few blocks
    uneven = bytearray(gui_blob(colors))
    uneven[300 + 712 * 2 + 100:300 + 712 * 2 + 100 + 10] = bytes(10)  # block 2 loses its marker
    with pytest.raises(tints.TintError):
        tints.read_blocks(bytes(uneven), 4)
    with pytest.raises(tints.TintError):
        tints.read_blocks(gui_blob([(2.0, 0.5, 0.5)] * 3), 3)  # value outside 0..1


def test_rarity_tints_are_blocks_1_to_10_of_28():
    colors = [(i / 40, 0.0, 0.0) for i in range(28)]
    rare, common = tints.rarity_and_common_tints(gui_blob(colors))
    assert len(rare) == 10 and len(common) == 17
    assert rare[0][0] == round(1 / 40 * 255) and common[0][0] == round(11 / 40 * 255)


def test_equip_icon_cells_are_cropped_by_the_5_column_grid(tmp_path):
    pytest.importorskip("PIL")
    out = tmp_path / "unpacked"
    folder = out / "re_chunk_000" / "natives/stm/gui/80_texture"
    folder.mkdir(parents = True)

    def paint(x, y):
        column, row = x // 48, y // 48
        return (row * 5 + column + 1, 0, 0, 255) if column < 5 else (0, 0, 0, 0)

    (folder / "cmn_equipicon_iam.tex.28").write_bytes(gamefiles.make_tex_rgba(256, 384, paint))
    written, wanted = build.build_equip_icons(out, tmp_path / "icons")
    assert (written, wanted) == (len(rules.EQUIP_CELLS_USED), len(rules.EQUIP_CELLS_USED))
    from PIL import Image
    assert Image.open(tmp_path / "icons" / "equip_16.png").getpixel((3, 3))[0] == 17  # row 3, column 1 -> cell 16


def test_cell_rules_cover_every_weapon_class_but_the_kinsect():
    assert set(rules.WEAPON_CELLS) == set(rules.WEAPON_CLASSES) - {0x8F}
    assert len(set(rules.WEAPON_CELLS.values())) == 14
    assert sorted(rules.ARMOR_CELLS.values()) == [0, 1, 2, 3, 4]


def icon_cache(tmp_path, with_tints = True):
    pytest.importorskip("PIL")
    from PIL import Image
    data = {
        "format": build.CACHE_FORMAT,
        "gear_icons": {str(0x85 << 20 | 20): [17, 6], str(0x10100006): [5, 6], "99": [18, 6]},
        "deco_icons": {"4": [65, 3]},
        "item_icons": {},
    }
    if with_tints:
        data["tints"] = {"item": [[1, 2, 3]] * 4, "rare": [[0, 0, i] for i in range(10)]}
    folder = tmp_path / "icons-cache"
    (folder / "icons").mkdir(parents = True)
    (folder / "names.json").write_text(json.dumps(data), encoding = "utf-8")
    for name in ("equip_17.png", "equip_5.png", "65.png"):
        Image.new("RGBA", (48, 48), (255, 255, 255, 255)).save(folder / "icons" / name)
    return folder


def test_gear_and_deco_icons_resolve_with_game_tints(tmp_path):
    names = cache.load(icon_cache(tmp_path))
    path, rgb = names.gear_icon(0x85 << 20 | 20)
    assert path.name == "equip_17.png" and rgb == (0, 0, 6)
    assert names.gear_icon(0x10100006)[0].name == "equip_5.png"
    assert names.deco_icon(4)[0].name == "65.png" and names.deco_icon(4)[1] == (1, 2, 3)
    assert names.item_tint(2) == (1, 2, 3) and names.item_tint(50) is None


def test_missing_glyph_or_table_falls_back_quietly(tmp_path):
    names = cache.load(icon_cache(tmp_path, with_tints = False))
    assert names.gear_icon(0x85 << 20 | 20)[1] is None  # glyph without a colour table: shown grey
    assert names.gear_icon(99) == (None, None)  # cell file missing
    assert names.gear_icon(12345) == (None, None)  # unknown id
    assert names.deco_icon(4)[1] is None
    empty = cache.GameNames()
    assert empty.gear_icon(1) == (None, None) and empty.deco_icon(1) == (None, None)

