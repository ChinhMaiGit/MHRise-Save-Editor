"""GUI controller layer (no Qt): staging, preview, save with backup + verify, undo, live read-only guard."""

import shutil

import pytest

from mhrise_save_bridge import (
    boxes,
    ops,
    safety,
    session,
    talismans,
)
from tests import editor_fixtures as fixtures

ATTACK, AGITATOR = 1, 2


@pytest.fixture(scope = "module")
def master(tmp_path_factory):
    return fixtures.make_folder(tmp_path_factory.mktemp("master"))


@pytest.fixture
def folder(master, tmp_path, monkeypatch):
    monkeypatch.setenv("MHRISE_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setattr(
        session.steam,
        "running_blockers",
        lambda: [],
    )
    target = tmp_path / "save"
    shutil.copytree(
        src = master,
        dst = target,
    )
    return target


def open_session(folder, **kwargs):
    return session.EditSession.open(
        directory = folder,
        slot = 2,
        steam_id64 = fixtures.FAKE_STEAM_ID64,
        **kwargs,
    )


def test_list_slots(folder):
    slots = session.list_slots(
        directory = folder,
        steam_id64 = fixtures.FAKE_STEAM_ID64,
    )
    assert [(info.slot, info.name) for info in slots] == [(2, fixtures.FAKE_NAME)]


def test_hunter_edit_stages_previews_and_saves(folder):
    s = open_session(folder = folder)
    assert not s.dirty
    s.set_hunter(
        name = "zenny",
        text = "123456",
    )
    s.set_hunter(
        name = "name",
        text = "Neo",
    )
    assert s.dirty
    readable, raw, files = s.preview()
    assert len(readable) == 2
    assert files == ["data00-1.bin", "data002Slot.bin"]
    assert any("HandMoney" in row[1] for row in raw)
    result = s.save()
    assert (result.backup / "data002Slot.bin").is_file()
    assert not s.dirty
    again = open_session(folder = folder)
    assert again.hunter_value(name = "zenny") == 123456
    assert again.hunter_value(name = "name") == "Neo"
    assert again.hunter_value(name = "hr") == 100


def test_invalid_values_are_refused_with_reason_and_stage_nothing(folder):
    s = open_session(folder = folder)
    with pytest.raises(session.SessionError, match = "outside"):
        s.set_hunter(
            name = "hr",
            text = "5000",
        )
    with pytest.raises(session.SessionError, match = "1..31"):
        s.set_hunter(
            name = "name",
            text = "x" * 40,
        )
    assert not s.dirty


def test_failed_edit_keeps_earlier_ones(folder):
    s = open_session(folder = folder)
    s.set_hunter(
        name = "zenny",
        text = "42",
    )
    with pytest.raises(session.SessionError):
        s.remove_item(item_id = 1)
    assert s.hunter_value(name = "zenny") == 42
    assert len(s.staged) == 1


def test_item_add_set_remove(folder):
    s = open_session(folder = folder)
    first = s.items()[0]
    s.set_item_count(
        item_id = first[1],
        count = 77,
    )
    new_id = s.addable_items()[0][0]
    s.add_item(
        item_id = new_id,
        count = 5,
    )
    last = s.items()[-2]
    s.remove_item(item_id = last[1])
    s.save()
    after = {row[1]: row[3] for row in open_session(folder = folder).items()}
    assert after[first[1]] == 77
    assert after[new_id] == 5
    assert last[1] not in after


def test_deco_edit(folder):
    s = open_session(folder = folder)
    deco = s.decorations()[0]
    s.set_deco_count(
        deco_id = deco[1],
        count = 9,
    )
    s.add_deco(
        deco_id = 300,
        count = 2,
    )
    s.save()
    after = {row[1]: row[2] for row in open_session(folder = folder).decorations()}
    assert after[deco[1]] == 9
    assert after[300] == 2


def test_charm_add_blocked_when_invalid_and_saved_when_valid(folder):
    s = open_session(folder = folder)
    bad = talismans.make(
        rarity = 6,
        skills = [ATTACK],
        levels = [7],
        sizes = [3, 3, 3],
    )
    with pytest.raises(session.SessionError, match = "not a valid talisman"):
        s.add_charm(charm = bad)
    good = talismans.make(
        rarity = 6,
        skills = [ATTACK, AGITATOR],
        levels = [3, 2],
        sizes = [3, 1, 1],
    )
    before = len(s.charms())
    s.add_charm(charm = good)
    s.save()
    charms = open_session(folder = folder).charms()
    assert len(charms) == before + 1
    assert any(charm["levels"] == [3, 2] for _, charm, _ in charms)


def test_discard_and_undo_last_edit(folder):
    s = open_session(folder = folder)
    s.set_hunter(
        name = "zenny",
        text = "1",
    )
    s.set_hunter(
        name = "mr",
        text = "5",
    )
    s.undo_last_edit()
    assert s.hunter_value(name = "mr") == 10
    assert s.hunter_value(name = "zenny") == 1
    s.discard()
    assert not s.dirty
    assert s.hunter_value(name = "zenny") == 5000


def test_undo_last_save_restores_files(folder):
    s = open_session(folder = folder)
    original = {name: (folder / name).read_bytes() for name in ("data00-1.bin", "data002Slot.bin")}
    s.set_hunter(
        name = "zenny",
        text = "999",
    )
    s.save()
    assert s.can_undo()
    s.undo_last_save()
    for name, data in original.items():
        assert (folder / name).read_bytes() == data
    assert s.hunter_value(name = "zenny") == 5000
    assert not s.can_undo()


def test_undo_refused_when_files_changed_meanwhile(folder):
    s = open_session(folder = folder)
    s.set_hunter(
        name = "zenny",
        text = "999",
    )
    s.save()
    other = open_session(folder = folder)
    other.set_hunter(
        name = "zenny",
        text = "1",
    )
    other.save()
    with pytest.raises(session.SessionError, match = "changed by something else"):
        s.undo_last_save()


def test_write_refused_while_game_runs(folder, monkeypatch):
    s = open_session(folder = folder)
    s.set_hunter(
        name = "zenny",
        text = "3",
    )
    monkeypatch.setattr(
        session.steam,
        "running_blockers",
        lambda: ["steam", "monsterhunterrise"],
    )
    with pytest.raises(session.SessionError, match = "Monster Hunter Rise is running"):
        s.save()
    monkeypatch.setattr(
        session.steam,
        "running_blockers",
        lambda: ["steam"],
    )
    assert s.write_block_reason() is None
    assert s.warnings()


def test_live_folder_is_read_only_until_enabled(tmp_path, master, monkeypatch):
    live = tmp_path / "userdata" / "123" / "1446780" / "remote" / "win64_save"
    shutil.copytree(
        src = master,
        dst = live,
    )
    monkeypatch.setenv("MHRISE_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setattr(
        session.steam,
        "running_blockers",
        lambda: [],
    )
    s = session.EditSession.open(
        directory = live,
        slot = 2,
        steam_id64 = fixtures.FAKE_STEAM_ID64,
    )
    assert s.read_only
    assert s.banner()[1] == "live"
    with pytest.raises(session.SessionError, match = "read-only"):
        s.set_hunter(
            name = "zenny",
            text = "1",
        )
    s.edit_live = True
    s.set_hunter(
        name = "zenny",
        text = "1",
    )
    monkeypatch.setattr(
        session.steam,
        "running_blockers",
        lambda: ["steam"],
    )
    with pytest.raises(session.SessionError, match = "close Steam"):
        s.save()
    assert safety.is_live(directory = live)


def test_wrong_steam_id_gives_readable_error(folder):
    with pytest.raises(session.SessionError):
        session.EditSession.open(
            directory = folder,
            slot = 2,
            steam_id64 = fixtures.FAKE_STEAM_ID64 + 1,
        )


def test_make_copy(folder, tmp_path):
    destination = session.make_copy(
        directory = folder,
        destination = tmp_path / "copy",
    )
    assert (destination / "data00-1.bin").is_file()
    with pytest.raises(session.SessionError):
        session.make_copy(
            directory = folder,
            destination = destination,
        )
    assert ops.SYSTEM_FILE


def test_names_from_the_cache_show_in_items_decorations_and_equipment(folder, tmp_path):
    from mhrise_save_bridge.gamedata import cache
    from tests.test_gamedata import synthetic_cache

    s = open_session(folder = folder)
    plain = {row[1]: row[2] for row in s.items()}
    assert all(name.startswith("I_") or name.startswith("item #") for name in plain.values())
    assert s.decoration_name(deco_id = 4) == "Decoration #4"
    assert s.addable_decorations() == []
    cache.use(cache.load(synthetic_cache(tmp_path)))
    named = {row[1]: row[2] for row in s.items()}
    assert s.decoration_name(deco_id = 4) == "Test Jewel 2"
    assert s.decoration_name(deco_id = 5) == "Decoration #5"
    have = {row[1] for row in s.decorations()}
    assert ((4, "Test Jewel 2") in s.addable_decorations()) == (4 not in have)
    s.set_item_count(item_id = next(iter(plain)), count = 7)
    assert s.staged[-1].label.startswith("item ")
    assert s.item_icon(item_id = 0x4100006)[1] == 8
    assert s.item_icon(item_id = 123)[0] is None


def test_equipment_icons_follow_box_entries_and_fall_back_without_a_cache(folder, tmp_path):
    pytest.importorskip("PIL")
    import json
    from PIL import Image
    from mhrise_save_bridge.gamedata import build, cache

    s = open_session(folder = folder)
    used = [(index, id_val) for index, id_type, id_val in boxes.equip_rows(slot_file = s.slot_file) if id_type or id_val]
    assert used, "the fixture box holds equipment"
    assert all(found == (None, None) for found in s.equipment_icons().values())  # no cache: no icons
    cache_dir = tmp_path / "gear-cache"
    (cache_dir / "icons").mkdir(parents = True)
    data = {"format": build.CACHE_FORMAT, "gear_icons": {str(used[0][1]): [4, 2]}, "tints": {"rare": [[0, 0, 0], [1, 1, 1], [9, 8, 7]]}}
    (cache_dir / "names.json").write_text(json.dumps(data), encoding = "utf-8")
    Image.new("RGBA", (48, 48), (255, 255, 255, 255)).save(cache_dir / "icons" / "equip_4.png")
    cache.use(cache.load(cache_dir))
    icons = s.equipment_icons()
    assert icons[used[0][0]][0].name == "equip_4.png" and icons[used[0][0]][1] == (9, 8, 7)
    assert set(icons) == {index for index, _ in used}


def test_save_refuses_when_the_files_changed_on_disk_after_opening(folder):
    s = open_session(folder = folder)
    s.set_hunter(
        name = "hr",
        text = "300",
    )
    system_path = folder / "data00-1.bin"
    original = system_path.read_bytes()
    system_path.write_bytes(original + b"\x00")  # e.g. a transfer or the game wrote the file meanwhile
    with pytest.raises(session.SessionError, match = "changed on disk"):
        s.save()
    assert system_path.read_bytes() == original + b"\x00"
