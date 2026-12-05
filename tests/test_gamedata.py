"""Game-data readers and the names cache, on synthetic files (made-up names, never real game content)."""

import json
import os
import stat

import pytest

from mhrise_save_bridge import (
    boxes,
    cli,
    talismans,
)
from mhrise_save_bridge.gamedata import (
    build,
    cache,
    derive,
    msg,
    rsz,
    rules,
    tex,
)
from tests import gamefiles


def test_msg_roundtrip_english_and_other_language():
    raw = gamefiles.make_msg({"I_0000_Name": ["ja-text", "Test Potion", "fr-text"], "I_0001_Name": ["", "", ""]})
    english = msg.read_msg(raw)
    assert english == {"I_0000_Name": "Test Potion", "I_0001_Name": ""}
    assert msg.read_msg(raw, lang = 2)["I_0000_Name"] == "fr-text"
    with pytest.raises(msg.MsgError):
        msg.read_msg(b"not a message file at all, long enough to pass the size check " * 3)


def test_user_file_roundtrip():
    rows = [
        {"_Id": 0x4100001, "_IconChara": 5, "_IconColor": 8, "_MaterialCategory": [1, 2]},
        {"_Id": 0x4100002, "_IconChara": 201, "_IconColor": 3},
    ]
    raw = gamefiles.make_user("snow.data.ItemUserData", "snow.data.ItemUserData.Param", rows)
    result = rsz.read_user(raw)
    params = [fields for instance in result["instances"] if instance for name, fields in [instance] if name.endswith(".Param")]
    assert [p["_Id"] for p in params] == [0x4100001, 0x4100002]
    assert params[0]["_IconChara"] == 5 and params[0]["_MaterialCategory"] == [1, 2]
    assert result["end"] == result["size"]


def test_id_rules():
    assert rules.item_key(0x4100000 + 19) == "I_0019_Name"
    assert rules.item_key(0x4000000) is None
    assert rules.rampage_deco_key(0x100001) == "HyakuryuDeco_000_Name"
    assert rules.rampage_deco_key(5) is None
    assert rules.armor_key(0xC2 << 20 | 7) == "A_Chest_007_Name"
    assert rules.weapon_keys(0x85 << 20 | 20)[0] == "W_LongSword_020_Name"
    assert rules.talisman_key(0x10100000 + 3) == "Talisman_003_Name"


def synthetic_cache(tmp_path, with_icon = False):
    data = {
        "format": build.CACHE_FORMAT,
        "language": "en",
        "built": "2000-01-01T00:00:00",
        "items": {str(0x4100006): "Test Potion"},
        "item_icons": {str(0x4100006): [5, 8]},
        "decorations": {"4": "Test Jewel 2"},
        "weapons": {str(0x85 << 20 | 20): "Test Blade"},
        "armors": {str(0xC2 << 20 | 7): "Test Mail"},
        "armor_series": {str(0xC2 << 20 | 7): "Test"},
        "talismans": {str(0x10100000 + 6): "Test Talisman"},
        "skills": {"1": "Test Boost"},
        "coverage": {"items": [1, 2], "decorations": [1, 1], "weapons": [1, 1], "armors": [1, 1],
                     "talismans": [1, 1], "skills": [1, 1]},
    }
    folder = tmp_path / "cache"
    (folder / "icons").mkdir(parents = True)
    (folder / "names.json").write_text(json.dumps(data), encoding = "utf-8")
    if with_icon:
        pytest.importorskip("PIL")
        from PIL import Image
        Image.new("RGBA", (48, 48), (255, 255, 255, 255)).save(folder / "icons" / "5.png")
    return folder


def test_describe_and_skill_names_use_the_cache_and_fall_back(tmp_path):
    id_val = 0x85 << 20 | 20
    assert boxes.describe(id_type = boxes.TYPE_WEAPON, id_val = id_val) == "weapon class 0x85 no. 20"
    assert talismans.skill_name(skill_id = 1) == "skill #1"
    cache.use(cache.load(synthetic_cache(tmp_path)))
    assert boxes.describe(id_type = boxes.TYPE_WEAPON, id_val = id_val) == "Test Blade  (Long Sword)"
    assert boxes.describe(id_type = boxes.TYPE_ARMOR, id_val = 0xC2 << 20 | 7) == "Test Mail  (chest, Test series)"
    assert boxes.describe(id_type = boxes.TYPE_ARMOR, id_val = 0xC2 << 20 | 8) == "armor chest no. 8"
    assert boxes.describe(id_type = boxes.TYPE_TALISMAN, id_val = 0x10100006) == "Test Talisman"
    assert talismans.skill_name(skill_id = 1) == "Test Boost"
    assert talismans.skill_name(skill_id = 2) == "skill #2"  # not in the cache: the id


def test_cache_missing_or_wrong_format_is_empty(tmp_path):
    assert not cache.load(tmp_path / "nothing").available
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "names.json").write_text(json.dumps({"format": 999, "items": {"1": "x"}}), encoding = "utf-8")
    assert not cache.load(folder).available
    (folder / "names.json").write_text("not json", encoding = "utf-8")
    assert not cache.load(folder).available


def fake_game_tree(root):
    """The unpacked layout of two paks: base + patch, with a patch that overrides one item name."""
    item_dir = "natives/stm/data/system/contentsidsystem/item/normal/"
    base = root / "re_chunk_000"
    patch = root / "re_chunk_000.pak.patch_001"
    (base / item_dir).mkdir(parents = True)
    (patch / item_dir).mkdir(parents = True)
    rows = [
        {"_Id": 0x4100000 + 6, "_IconChara": 5, "_IconColor": 8},
        {"_Id": 0x4100000 + 7, "_IconChara": 201, "_IconColor": 2},
        {"_Id": 0x4100000 + 8, "_IconChara": 9999, "_IconColor": 2},
        {"_Id": 0x4100000 + 9, "_IconChara": 5, "_IconColor": 1},
    ]
    (base / item_dir / "itemdata.user.2").write_bytes(gamefiles.make_user("snow.data.ItemUserData", "snow.data.ItemUserData.Param", rows))
    names = {
        "I_0006_Name": ["", "Old Potion", ""],
        "I_0007_Name": ["", "Test Essence", ""],
        "I_0008_Name": ["", "Test Cortex", ""],
        "I_0009_Name": ["", "<COLOR FF0000>#Rejected#</COLOR> I_0009_Name", ""],
    }
    (base / item_dir / "itemname.msg.539100710").write_bytes(gamefiles.make_msg(names))
    names["I_0006_Name"] = ["", "Test Potion", ""]
    (patch / item_dir / "itemname.msg.539100710").write_bytes(gamefiles.make_msg(names))
    tex_dir = "natives/stm/gui/80_texture/"
    (base / tex_dir).mkdir(parents = True)

    def paint(x, y):
        return (200, 200, 200, 255) if x < 480 else (0, 0, 0, 0)

    (base / tex_dir / "cmn_icon_iam.tex.28").write_bytes(gamefiles.make_tex_rgba(512, 96, paint))
    (base / tex_dir / "cmn_icon_mr_iam.tex.28").write_bytes(gamefiles.make_tex_rgba(512, 96, paint))


def test_item_names_patch_overrides_base_rejected_dropped(tmp_path, monkeypatch):
    out = tmp_path / "unpacked"
    fake_game_tree(out)
    monkeypatch.setattr(build, "D", "natives/stm/nowhere/")  # areas without files must fail loudly, not silently
    with pytest.raises(build.BuildError):
        build.build_names(out)
    # items alone, through the same helpers
    item_dir = build.ITEM_DIR
    texts = build._msg(out, item_dir + "itemname.msg.539100710")
    assert texts["I_0006_Name"] == "Test Potion"  # the patch copy wins
    assert "I_0009_Name" not in texts  # rejected placeholder dropped
    rows = build._params(out, item_dir + "itemdata.user.2")
    assert [row["_Id"] for row in rows] == [0x4100006, 0x4100007, 0x4100008, 0x4100009]


def test_build_icons_crops_cells_and_skips_missing(tmp_path):
    pytest.importorskip("PIL")
    out = tmp_path / "unpacked"
    fake_game_tree(out)
    names = {"item_icons": {"1": [5, 8], "2": [201, 2], "3": [9999, 2], "4": [0, 1]}}
    written, wanted = build.build_icons(out, names, tmp_path / "icons")
    assert wanted == 4
    assert (tmp_path / "icons" / "5.png").exists()  # base atlas cell 5
    assert (tmp_path / "icons" / "201.png").exists()  # Sunbreak atlas cell 1
    assert not (tmp_path / "icons" / "9999.png").exists()  # outside the atlas
    assert written == 3


def test_tex_converter_reports_clean_errors():
    with pytest.raises(tex.TexError):
        tex.tex_to_image(b"nope" * 20)


def test_build_cache_needs_the_unpacker(tmp_path):
    game = tmp_path / "game"
    game.mkdir()
    (game / "re_chunk_000.pak").write_bytes(b"")
    with pytest.raises(build.BuildError, match = "ree-pak-cli"):
        build.build_cache(game, "definitely-not-installed-ree-pak-cli", tmp_path / "cache")
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(build.BuildError, match = "re_chunk_000.pak"):
        build.game_paks(empty)


@pytest.mark.skipif(os.name == "nt", reason = "the fake unpacker is a POSIX shell script")
def test_build_cache_end_to_end_with_a_fake_unpacker(tmp_path, monkeypatch):
    """The CLI flow: find paks, call the unpacker with only the listed paths, write names.json; the game folder is only read."""
    pytest.importorskip("PIL")
    game = tmp_path / "game"
    game.mkdir()
    (game / "re_chunk_000.pak").write_bytes(b"base")
    (game / "re_chunk_000.pak.patch_001.pak").write_bytes(b"patch")
    prepared = tmp_path / "prepared"
    fake_game_tree(prepared)
    log = tmp_path / "calls.txt"
    script = tmp_path / "fake-ree-pak-cli"
    script.write_text(
        "#!/bin/sh\n"
        f"echo \"$@\" >> {log}\n"
        "while [ $# -gt 0 ]; do if [ \"$1\" = \"-o\" ]; then out=\"$2\"; fi; shift; done\n"
        f"cp -r {prepared}/. \"$out\"/\n",
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(build, "build_names", lambda out_dir: _items_only(out_dir))
    result = build.build_cache(game, script, tmp_path / "cache", progress = lambda *_: None)
    assert "-p" in log.read_text() and "--input-list" in log.read_text()
    written = json.loads((tmp_path / "cache" / "names.json").read_text(encoding = "utf-8"))
    assert written["items"][str(0x4100006)] == "Test Potion"
    assert written["format"] == build.CACHE_FORMAT
    assert result["coverage"]["items"] == [3, 4]
    assert (tmp_path / "cache" / "icons" / "5.png").exists()
    assert sorted(path.name for path in game.iterdir()) == ["re_chunk_000.pak", "re_chunk_000.pak.patch_001.pak"]
    names = cache.load(tmp_path / "cache")
    assert names.item(0x4100006) == "Test Potion"
    path, color = names.item_icon(0x4100006)
    assert path is not None and color == 8


def _items_only(out_dir):
    """build_names limited to items (the fake tree has no other areas)."""
    texts = build._msg(out_dir, build.ITEM_DIR + "itemname.msg.539100710")
    rows = list({row["_Id"]: row for row in build._params(out_dir, build.ITEM_DIR + "itemdata.user.2")}.values())
    names = {"items": {}, "item_icons": {}}
    for row in rows:
        names["item_icons"][str(row["_Id"])] = [row["_IconChara"], row["_IconColor"]]
        text = texts.get(rules.item_key(row["_Id"]))
        if text:
            names["items"][str(row["_Id"])] = text
    return names, {"items": [len(names["items"]), len(rows)]}


def test_cli_cache_info_without_and_with_cache(tmp_path, capsys, monkeypatch):
    assert cli.main(["cache-info"]) == 0
    assert "no names cache" in capsys.readouterr().out
    cache.use(cache.load(synthetic_cache(tmp_path)))
    assert cli.main(["cache-info"]) == 0
    assert "items: 1 of 2" in capsys.readouterr().out
    assert cli.main(["build-cache", "--game", str(tmp_path / "nowhere"), "--ree-pak-cli", "x"]) == 1


def _deco_tables():
    """Made-up decoration tables: ids 1..6 (id 3 missing), base keys 000-004 (key 002 unused), second series 0200-0202."""
    rows = [
        {"_Id": 1, "_DecorationLv": 1, "_SkillIdList": [7, 0]},
        {"_Id": 2, "_DecorationLv": 2, "_SkillIdList": [7, 0]},
        {"_Id": 4, "_DecorationLv": 3, "_SkillIdList": [7, 0]},
        {"_Id": 5, "_DecorationLv": 1, "_SkillIdList": [9, 0]},
        {"_Id": 6, "_DecorationLv": 2, "_SkillIdList": [9, 0]},
        {"_Id": 7, "_DecorationLv": 4, "_SkillIdList": [9, 0]},
    ]
    texts = {
        "Decorations_000_Name": "Attack Jewel 1",
        "Decorations_001_Name": "Attack Jewel 2",
        "Decorations_002_Name": "Unused Jewel 1",
        "Decorations_003_Name": "Attack Jewel 3",
        "Decorations_0200_Name": "Guard Jewel 1",
        "Decorations_0201_Name": "Guard Jewel 2",
        "Decorations_0202_Name": "Guard Jewel+ 4",
    }
    return rows, texts


def test_derive_decoration_keys_from_levels_not_typed_boundaries():
    rows, texts = _deco_tables()
    mapping = derive.deco_keys(rows, texts)
    assert mapping[1] == "Decorations_000_Name"
    assert mapping[4] == "Decorations_003_Name"
    assert mapping[5] == "Decorations_0200_Name"
    assert mapping[7] == "Decorations_0202_Name"
    assert derive.family_conflicts(rows, mapping, texts) == 0
    texts["Decorations_0201_Name"] = "Attack Jewel 2"
    assert derive.family_conflicts(rows, mapping, texts) == 1  # same stem as ids 1-4 but another skill


def test_derive_skill_keys_by_rank():
    rows = [{"_Id": n} for n in (1, 2, 3, 4)]
    texts = {"PlayerSkill_000_Name": "A", "PlayerSkill_001_Name": "B", "PlayerSkill_200_Name": "C", "PlayerSkill_201_Name": "D"}
    assert derive.skill_keys(rows, texts) == {1: "PlayerSkill_000_Name", 2: "PlayerSkill_001_Name", 3: "PlayerSkill_200_Name", 4: "PlayerSkill_201_Name"}
    assert derive.skill_keys(rows[:3], texts) == {}
