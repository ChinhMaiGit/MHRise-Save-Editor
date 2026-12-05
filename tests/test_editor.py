import pytest

from mhrise_save_bridge import (
    edit,
    names,
    ops,
    safety,
    tree,
    validate,
)
from mhrise_save_bridge.cli import main
from mhrise_save_bridge.savefile import SaveFile
from mhrise_save_bridge.targets import TARGETS
from tests import editor_fixtures as fixtures


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MHRISE_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setenv("MHRISE_STEAM_ID", str(fixtures.FAKE_STEAM_ID64))
    return fixtures.make_folder(tmp_path / "save")


def pair(folder):
    return ops.load_pair(
        directory = folder,
        slot = 2,
        steam_id64 = fixtures.FAKE_STEAM_ID64,
    )


def test_hash_matches_dictionary():
    assert names.hash_name(name = "snow.data.HandMoney") == 0x079713AC
    assert names.resolve_class(text = "snow.data.HandMoney") == 0x079713AC
    assert names.resolve_class(text = "HandMoney") == 0x079713AC


def test_verify_round_trip(folder):
    for save in pair(folder):
        results = ops.verify_file(save = save)
        assert all(ok for _, ok, _ in results), results


def test_path_and_scalar_edit_in_place(folder):
    slot, _ = pair(folder)
    leaf = tree.find_leaf(
        entries = slot.entries,
        path = "snow.data.DataManager.SaveDataParent._Data1._HandMoney._Value",
    )
    tree.set_leaf(
        leaf = leaf,
        value = 42,
    )
    assert tree.leaf_value(leaf = leaf) == 42
    with pytest.raises(tree.TreeError):
        tree.set_leaf(
            leaf = leaf,
            value = 2**31,
        )


def test_set_every_target_updates_all_copies(folder):
    slot, system = pair(folder)
    new_values = {
        "zenny": "777",
        "hr": "321",
        "mr": "55",
        "name": "Renamed",
        "playtime": "123.25",
        "village-points": "9",
    }
    shapes = (edit.shape(entries = slot.entries), edit.shape(entries = system.entries))
    for key, text in new_values.items():
        target = TARGETS[key]
        edit.set_target(
            slot_file = slot,
            system_file = system,
            slot = 2,
            target = target,
            value = edit.parse_value(
                target = target,
                text = text,
            ),
        )
    assert shapes == (edit.shape(entries = slot.entries), edit.shape(entries = system.entries))
    for key, target in TARGETS.items():
        if key not in new_values:
            continue
        expected = edit.parse_value(
            target = target,
            text = new_values[key],
        )
        copies = [edit.leaf_at(
            entries = slot.entries,
            path = path,
        )[1] for path in target.slot]
        copies += [edit.leaf_at(
            entries = system.entries,
            path = path.format(i = 1),
        )[1] for path in target.system]
        assert copies and all(value == expected for value in copies), (key, copies)
    flat = edit.flat(entries = slot.entries)
    assert [value for path, value in flat.items() if "hunterName1" in path] == ["Renamed", "Other", "Renamed", "Renamed", "", ""]
    assert edit.flat(entries = system.entries)["snow.LoadInfoData._HunterArray[0]._HunterName"] == "Slot one"


def test_write_pair_backs_up_and_stays_valid(folder, tmp_path):
    slot, system = pair(folder)
    target = TARGETS["zenny"]
    edit.set_target(
        slot_file = slot,
        system_file = system,
        slot = 2,
        target = target,
        value = 4242,
    )
    before = (folder / "data002Slot.bin").read_bytes()
    backup = ops.write_pair(
        directory = folder,
        slot_file = slot,
        system_file = system,
        changed = {slot.path.name, system.path.name},
        label = "test",
        force_live = False,
    )
    assert (backup / "data002Slot.bin").read_bytes() == before
    assert backup.parent == tmp_path / "backups"
    slot2, system2 = pair(folder)
    assert edit.current_value(
        slot_file = slot2,
        target = target,
    ) == 4242
    assert all(ok for _, ok, _ in ops.verify_file(save = slot2))
    assert [f for f in validate.validate(slot_file = slot2, system_file = system2, slot = 2) if f.level == "error"] == []


def test_item_count_only_existing(folder):
    slot, _ = pair(folder)
    item = 68157440 + 6
    change = edit.set_item_count(
        slot_file = slot,
        item_id = item,
        count = 99,
    )
    assert change.new == 99
    assert edit.read_items(slot_file = slot)[item] == 99
    with pytest.raises(edit.EditError):
        edit.set_item_count(
            slot_file = slot,
            item_id = 1,
            count = 5,
        )
    with pytest.raises(edit.EditError):
        edit.set_item_count(
            slot_file = slot,
            item_id = item,
            count = 10000,
        )
    assert edit.resolve_item(text = "I_Normal_0006") == 68157446
    empty = 67108864  # the empty-entry marker: not an existing item
    with pytest.raises(edit.EditError):
        edit.set_item_count(
            slot_file = slot,
            item_id = empty,
            count = 5,
        )


def test_validate_flags_stale_copies_and_shape(folder, tmp_path):
    slot, system = pair(folder)
    assert not [f for f in validate.validate(slot_file = slot, system_file = system, slot = 2) if f.level == "error"]
    target = TARGETS["hr"]
    leaf = tree.find_leaf(
        entries = slot.entries,
        path = target.slot[1],
    )
    tree.set_leaf(
        leaf = leaf,
        value = 5,
    )
    messages = [f.message for f in validate.validate(slot_file = slot, system_file = system, slot = 2)]
    assert any(message.startswith("hr:") for message in messages)
    other = fixtures.make_folder(tmp_path / "other")
    reference, _ = ops.load_pair(
        directory = other,
        slot = 2,
        steam_id64 = fixtures.FAKE_STEAM_ID64,
    )
    assert validate.check_shape(entries = slot.entries, reference_entries = reference.entries, label = "x") == []
    slot.entries[0][1][1].pop()
    assert validate.check_shape(entries = slot.entries, reference_entries = reference.entries, label = "x")


def test_diff_lists_every_changed_copy(folder, tmp_path):
    other = fixtures.make_folder(
        tmp_path / "other",
        zenny = 1,
    )
    slot_a, _ = pair(folder)
    slot_b, _ = pair(other)
    rows = edit.diff(
        entries_a = slot_a.entries,
        entries_b = slot_b.entries,
    )
    assert {path for path, _, _ in rows} == set(TARGETS["zenny"].slot)


def test_live_folder_refused(tmp_path):
    live = tmp_path / "userdata" / "1" / "1446780" / "remote" / "win64_save"
    live.mkdir(parents = True)
    assert safety.is_live(directory = live)
    with pytest.raises(safety.SafetyError):
        safety.check_writable(
            directory = live,
            force_live = False,
        )


def test_cli_end_to_end(folder, capsys):
    assert main(["verify", str(folder), "--slot", "2"]) == 0
    assert main(["set", str(folder), "--slot", "2", "hr", "250"]) == 0
    assert main(["get", str(folder), "--slot", "2", "hr"]) == 0
    assert "hr: 250" in capsys.readouterr().out
    assert main(["set", str(folder), "--slot", "2", "hr", "5000"]) == 1  # out of range
    assert main(["items", str(folder), "--slot", "2", "--set", "I_Normal_0006", "50"]) == 0
    assert main(["dump", str(folder), "--slot", "2", "--grep", "HandMoney"]) == 0


AR_TABLE = {"format": 1, "ranges": [[1, 10, 100], [11, 30, 150], [31, 40, 200]]}


def use_research(monkeypatch):
    from mhrise_save_bridge.gamedata import cache

    monkeypatch.setattr(cache, "_current", cache.GameNames(research_data = AR_TABLE))


def test_ar_points_cumulative():
    from mhrise_save_bridge.gamedata import research

    table = research.Research(data = AR_TABLE)
    assert [table.points_at(level = level) for level in (1, 2, 10, 11, 12, 31, 40)] == [0, 100, 900, 1000, 1150, 4000, 5800]
    assert table.max_level == 40
    with pytest.raises(ValueError):
        table.points_at(level = 41)


def set_named(slot, system, name, text):
    target = TARGETS[name]
    return edit.set_target(
        slot_file = slot,
        system_file = system,
        slot = 2,
        target = target,
        value = edit.parse_value(
            target = target,
            text = text,
        ),
    )


def test_set_ar_writes_level_and_points_in_every_copy(folder, monkeypatch):
    use_research(monkeypatch)
    slot, system = pair(folder)
    changes = set_named(slot, system, "ar", "12")
    assert sorted(change.path.rsplit(".", 1)[1] for change in changes) == [
        "MysteryResearchLevel", "MysteryResearchPoint", "_MysteryResearchLevel", "_MysteryResearchPoint",
    ]
    for change in changes:
        assert change.new == (12 if change.path.endswith("Level") else 1150)
    assert validate.check_copies(slot_file = slot, system_file = system, slot = 2) == []
    assert edit.current_value(slot_file = slot, target = TARGETS["ar"]) == 12


def test_ar_refused_without_table_above_max_or_when_locked(folder, monkeypatch):
    from mhrise_save_bridge.gamedata import cache

    slot, system = pair(folder)
    monkeypatch.setattr(cache, "_current", cache.GameNames())
    with pytest.raises(edit.EditError, match = "build-cache"):
        set_named(slot, system, "ar", "5")
    use_research(monkeypatch)
    with pytest.raises(edit.EditError, match = "outside"):
        set_named(slot, system, "ar", "41")
    leaf = tree.find_leaf(
        entries = slot.entries,
        path = "snow.GuildCardManager.GuildCardSaveData.MyData.isMysteryQuestUnlocked",
    )
    tree.set_leaf(
        leaf = leaf,
        value = False,
    )
    with pytest.raises(edit.EditError, match = "not unlocked"):
        set_named(slot, system, "ar", "5")
    assert edit.current_value(slot_file = slot, target = TARGETS["ar"]) == 17


def test_charaedit_used_is_system_only(folder):
    slot, system = pair(folder)
    assert edit.current_value(slot_file = slot, target = TARGETS["charaedit-used"], system_file = system) == 0
    changes = set_named(slot, system, "charaedit-used", "-3")
    assert [(change.file, change.new) for change in changes] == [("data00-1.bin", -3)]
    assert edit.current_value(slot_file = slot, target = TARGETS["charaedit-used"], system_file = system) == -3
    with pytest.raises(edit.EditError):
        set_named(slot, system, "charaedit-used", "-100")
