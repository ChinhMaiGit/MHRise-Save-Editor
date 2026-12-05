"""Step 4: item / decoration / equipment box edits and copy-slot, on synthetic saves."""

import shutil

import pytest

from mhrise_save_bridge import (
    boxes,
    edit,
    ops,
    tree,
    validate,
)
from mhrise_save_bridge.cli import main
from tests import editor_fixtures as fixtures

NEW_ITEM = 68157440 + 500  # not in the fixture box
USED_ITEM = 68157440 + 3


@pytest.fixture(scope = "module")
def master(tmp_path_factory):
    return fixtures.make_folder(tmp_path_factory.mktemp("master"))


@pytest.fixture
def folder(master, tmp_path, monkeypatch):
    monkeypatch.setenv("MHRISE_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setenv("MHRISE_STEAM_ID", str(fixtures.FAKE_STEAM_ID64))
    target = tmp_path / "save"
    shutil.copytree(
        src = master,
        dst = target,
    )
    return target


def load(folder, slot = 2):
    return ops.load_pair(
        directory = folder,
        slot = slot,
        steam_id64 = fixtures.FAKE_STEAM_ID64,
    )


def errors(slot, system, number = 2):
    return [f for f in validate.validate(slot_file = slot, system_file = system, slot = number) if f.level == "error"]


def test_fixture_passes_box_rules(folder):
    slot, system = load(folder)
    assert errors(slot, system) == []


def test_item_add_remove_round_trip_is_byte_identical(folder):
    slot, _ = load(folder)
    original = slot.encode()
    shape = edit.shape(entries = slot.entries)
    index = boxes.item_add(slot_file = slot, item_id = NEW_ITEM, count = 7)
    assert index == fixtures.USED_ITEMS
    assert edit.read_items(slot_file = slot)[NEW_ITEM] == 7
    assert edit.shape(entries = slot.entries) == shape
    boxes.item_remove(slot_file = slot, item_id = NEW_ITEM)
    assert slot.encode() == original


def test_item_remove_in_the_middle_shifts_up(folder):
    slot, _ = load(folder)
    boxes.item_remove(slot_file = slot, item_id = USED_ITEM)
    rows = boxes.item_rows(slot_file = slot)
    assert [row[1] for row in rows[:fixtures.USED_ITEMS - 1]] == [68157440 + i for i in range(fixtures.USED_ITEMS) if 68157440 + i != USED_ITEM]
    assert rows[fixtures.USED_ITEMS - 1][1:] == (boxes.ITEM_EMPTY_ID, 0)
    assert boxes.check(slot_file = slot) == []


def test_item_refusals(folder):
    slot, _ = load(folder)
    with pytest.raises(boxes.BoxError):
        boxes.item_add(slot_file = slot, item_id = USED_ITEM, count = 1)  # already in the box
    with pytest.raises(boxes.BoxError):
        boxes.item_add(slot_file = slot, item_id = 123, count = 1)  # unknown id
    with pytest.raises(boxes.BoxError):
        boxes.item_add(slot_file = slot, item_id = NEW_ITEM, count = 0)
    with pytest.raises(boxes.BoxError):
        boxes.item_remove(slot_file = slot, item_id = NEW_ITEM)  # not in the box
    with pytest.raises(boxes.BoxError):
        boxes.item_remove(slot_file = slot, item_id = 68157440 + 1)  # used by an item set
    with pytest.raises(edit.EditError):
        edit.set_item_count(slot_file = slot, item_id = USED_ITEM, count = 0)


def test_deco_add_set_remove(folder):
    slot, _ = load(folder)
    original = slot.encode()
    index = boxes.deco_add(slot_file = slot, deco_id = 200, count = 3)
    assert index == fixtures.USED_DECOS
    boxes.deco_set_count(slot_file = slot, deco_id = 200, count = 9)
    assert boxes.deco_rows(slot_file = slot)[index][1:] == (200, 9)
    with pytest.raises(boxes.BoxError):
        boxes.deco_add(slot_file = slot, deco_id = 200, count = 1)
    with pytest.raises(boxes.BoxError):
        boxes.deco_add(slot_file = slot, deco_id = 5000, count = 1)
    with pytest.raises(boxes.BoxError):
        boxes.deco_add(slot_file = slot, deco_id = 201, count = 100)
    boxes.deco_remove(slot_file = slot, deco_id = 200)
    assert slot.encode() == original
    boxes.deco_remove(slot_file = slot, deco_id = 11)
    assert [row[1] for row in boxes.deco_rows(slot_file = slot)[:5]] == [10, 12, 13, 14, 0]
    assert boxes.check(slot_file = slot) == []


def test_equipment_listing_and_links(folder):
    slot, _ = load(folder)
    rows = boxes.equip_rows(slot_file = slot)
    assert rows[0][1] == boxes.TYPE_WEAPON and rows[1][1] == boxes.TYPE_ARMOR
    assert rows[fixtures.EQUIP_HOLE][1:] == (0, 0)
    assert "armor chest" in boxes.describe(id_type = 2, id_val = 0x0C200005)
    assert boxes.links_to(slot_file = slot, index = 0) == ["equip pack [0]", "equip set 1 [0]"]
    assert boxes.links_to(slot_file = slot, index = 6) == []


def test_equipment_clone_fills_the_first_hole_and_resets_gear_state(folder):
    slot, system = load(folder)
    shape = edit.shape(entries = slot.entries)
    index = boxes.equip_clone(slot_file = slot, source = 3)  # entry 3 carries a deco
    assert index == fixtures.EQUIP_HOLE
    copy = boxes._elements(slot_file = slot, path = boxes.EQUIP_ARRAY)[index]
    assert boxes._value(elem = copy, path = "_IdVal") == boxes.equip_rows(slot_file = slot)[3][2]
    assert boxes._value(elem = copy, path = "_DecoIdList[0]") == 0
    assert boxes._value(elem = boxes._elements(slot_file = slot, path = boxes.EQUIP_ARRAY)[3], path = "_DecoIdList[0]") == 7
    assert edit.shape(entries = slot.entries) == shape
    assert errors(slot, system) == []
    with pytest.raises(boxes.BoxError):
        boxes.equip_clone(slot_file = slot, source = fixtures.USED_EQUIP - 1)  # talisman
    with pytest.raises(boxes.BoxError):
        boxes.equip_clone(slot_file = slot, source = 300)  # empty entry


def test_equipment_remove_refuses_linked_and_keeps_indexes(folder):
    slot, system = load(folder)
    with pytest.raises(boxes.BoxError):
        boxes.equip_remove(slot_file = slot, index = 0)
    before = {
        label: tree.leaf_value(leaf = leaf)
        for label, leaf in boxes.equip_links(slot_file = slot)
    }
    rows = boxes.equip_rows(slot_file = slot)
    boxes.equip_remove(slot_file = slot, index = 6)
    after_rows = boxes.equip_rows(slot_file = slot)
    assert after_rows[6][1:] == (0, 0)
    assert [r for i, r in enumerate(rows) if i != 6] == [r for i, r in enumerate(after_rows) if i != 6]
    after = {
        label: tree.leaf_value(leaf = leaf)
        for label, leaf in boxes.equip_links(slot_file = slot)
    }
    assert after == {label: value for label, value in before.items() if label != "weapon 6 insect"}
    assert errors(slot, system) == []


def test_validate_catches_broken_boxes(folder):
    slot, system = load(folder)
    tree.set_leaf(
        leaf = tree.find_leaf(entries = slot.entries, path = f"{boxes.EQUIP_PACK}[1]"),
        value = 6,  # entry 6 is a weapon, position 1 expects armor
    )
    assert any("expected 2" in f.message for f in errors(slot, system))
    boxes.item_remove(slot_file = slot, item_id = USED_ITEM)
    tree.set_leaf(
        leaf = tree.find_leaf(entries = slot.entries, path = f"{boxes.ITEM_ARRAY}[1]._ItemCount._Num"),
        value = 0,
    )
    assert any("item box" in f.message for f in errors(slot, system))


def test_cli_items_decos_equip_write_and_verify(folder, capsys):
    base = ["--slot", "2"]
    assert main(["items", str(folder), "--add", "I_Normal_0500", "4", *base]) == 0
    assert main(["decos", str(folder), "--add", "300", "2", *base]) == 0
    assert main(["equip", str(folder), "--clone", "2", *base]) == 0
    for command in ("verify", "validate"):
        assert main([command, str(folder), *base]) == 0, capsys.readouterr()
    slot, _ = load(folder)
    assert edit.read_items(slot_file = slot)[68157440 + 500] == 4
    assert main(["items", str(folder), "--remove", "I_Normal_0500", *base]) == 0
    assert main(["items", str(folder), "--add", "I_Normal_0001", "4", *base]) == 1  # already in the box
    out = capsys.readouterr()
    assert "already in the box" in out.err


def test_cli_dry_run_writes_nothing(folder):
    before = (folder / "data002Slot.bin").read_bytes()
    assert main(["decos", str(folder), "--add", "300", "2", "--slot", "2", "--dry-run"]) == 0
    assert (folder / "data002Slot.bin").read_bytes() == before


# ---- copy-slot ----

def test_copy_slot_makes_a_valid_third_slot(folder):
    assert main(["copy-slot", str(folder), "--from", "2", "--to", "3"]) == 0
    new, system = load(folder, slot = 3)
    source, _ = load(folder, slot = 2)
    assert tree.leaf_value(leaf = tree.find_leaf(entries = new.entries, path = ops.LABEL_PATH)) == "キャラスロット2"
    assert tree.find_leaf(entries = new.entries, path = ops.NUMBER_PATH).raw() == (3).to_bytes(4, "little")
    assert tree.leaf_value(leaf = tree.find_leaf(entries = system.entries, path = "snow.LoadInfoData._HunterArray[2]._HunterName")) == fixtures.FAKE_NAME
    assert tree.leaf_value(leaf = tree.find_leaf(entries = system.entries, path = "snow.LoadInfoData._HunterArray[2]._UseIndex")) == 2
    changed = [path for path, a, b in edit.diff(entries_a = source.entries, entries_b = new.entries)]
    assert sorted(changed) == [
        "via.storage.saveService.SaveFileDetail.27945a5a",
        "via.storage.saveService.SaveFileDetail.bc922b61",
    ]
    assert all(ok for _, ok, _ in ops.verify_file(save = new))
    assert all(ok for _, ok, _ in ops.verify_file(save = system))


def test_copy_slot_refusals_and_backup(folder, tmp_path):
    assert main(["copy-slot", str(folder), "--from", "2", "--to", "2"]) == 1
    assert main(["copy-slot", str(folder), "--from", "2", "--to", "1"]) == 1  # not a free slot: file missing but summary used
    before = (folder / "data00-1.bin").read_bytes()
    assert main(["copy-slot", str(folder), "--from", "2", "--to", "3", "--dry-run"]) == 0
    assert not (folder / "data003Slot.bin").exists()
    assert (folder / "data00-1.bin").read_bytes() == before
    assert main(["copy-slot", str(folder), "--from", "2", "--to", "3"]) == 0
    backups = list((tmp_path / "backups").glob("*copy-slot*"))
    assert len(backups) == 1 and (backups[0] / "data00-1.bin").read_bytes() == before
    assert main(["copy-slot", str(folder), "--from", "2", "--to", "3"]) == 1  # exists now
