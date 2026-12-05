"""Round trips on a COPY of real saves. Skipped unless MHRISE_REAL_SAVES (folder with the .bin files)
and MHRISE_STEAM_ID are set. Nothing from those files is printed or committed."""

import os
import shutil

from pathlib import Path

import pytest

from mhrise_save_bridge import (
    edit,
    ops,
    steam,
)
from mhrise_save_bridge.targets import TARGETS

SOURCE = os.environ.get("MHRISE_REAL_SAVES")
STEAM_ID = os.environ.get("MHRISE_STEAM_ID")

pytestmark = pytest.mark.skipif(
    not (SOURCE and STEAM_ID and Path(SOURCE).is_dir()),
    reason = "set MHRISE_REAL_SAVES and MHRISE_STEAM_ID to run against copies of real saves",
)


@pytest.fixture
def work(tmp_path, monkeypatch):
    monkeypatch.setenv("MHRISE_BACKUP_DIR", str(tmp_path / "backups"))
    target = tmp_path / "copy"
    target.mkdir()
    for path in Path(SOURCE).glob("data00*.bin"):
        shutil.copy(
            src = path,
            dst = target / path.name,
        )
    return target


def slots(directory):
    return [slot for slot in (1, 2, 3) if (directory / edit.slot_file_name(slot = slot)).is_file()]


def test_every_file_round_trips(work):
    steam_id64 = steam.parse_steam_id(text = STEAM_ID)
    for slot in slots(work):
        slot_file, system_file = ops.load_pair(
            directory = work,
            slot = slot,
            steam_id64 = steam_id64,
        )
        for save in (slot_file, system_file):
            assert all(ok for _, ok, _ in ops.verify_file(save = save)), save.path.name


def test_edit_changes_every_copy_on_a_copy(work):
    steam_id64 = steam.parse_steam_id(text = STEAM_ID)
    slot = slots(work)[-1]
    slot_file, system_file = ops.load_pair(
        directory = work,
        slot = slot,
        steam_id64 = steam_id64,
    )
    original = edit.flat(entries = slot_file.entries)
    for key, text in (
        ("hr", "777"),
        ("zenny", "123456"),
        ("name", "Tester"),
    ):
        edit.set_target(
            slot_file = slot_file,
            system_file = system_file,
            slot = slot,
            target = TARGETS[key],
            value = edit.parse_value(
                target = TARGETS[key],
                text = text,
            ),
        )
    ops.write_pair(
        directory = work,
        slot_file = slot_file,
        system_file = system_file,
        changed = {slot_file.path.name, system_file.path.name},
        label = "real-copy",
        force_live = False,
    )
    after, after_system = ops.load_pair(
        directory = work,
        slot = slot,
        steam_id64 = steam_id64,
    )
    changed = {path for path, _, _ in edit.diff(entries_a = slot_file.entries, entries_b = after.entries)}
    assert not changed  # what we wrote is what we re-read
    for key, text in (
        ("hr", 777),
        ("zenny", 123456),
    ):
        target = TARGETS[key]
        assert [edit.leaf_at(
            entries = after.entries,
            path = path,
        )[1] for path in target.slot] == [text] * len(target.slot)
        assert [edit.leaf_at(
            entries = after_system.entries,
            path = path.format(i = slot - 1),
        )[1] for path in target.system] == [text] * len(target.system)
    after_flat = edit.flat(entries = after.entries)
    moved = {path for path, value in after_flat.items() if value != original.get(path)}
    assert moved  # something changed vs the original


def test_box_rules_hold_on_every_real_slot_and_edits_stay_valid(work):
    from mhrise_save_bridge import (
        boxes,
        validate,
    )
    from mhrise_save_bridge.cli import main

    steam_id64 = steam.parse_steam_id(text = STEAM_ID)
    for slot in slots(work):
        slot_file, system_file = ops.load_pair(
            directory = work,
            slot = slot,
            steam_id64 = steam_id64,
        )
        assert boxes.check(slot_file = slot_file) == [], slot
    slot = slots(work)[0]
    free_deco = next(deco for deco in range(*boxes.DECO_ID_RANGE) if deco not in boxes.known_deco_ids(slot_file = slot_file))
    assert main(["decos", str(work), "--slot", str(slot), "--add", str(free_deco), "1"]) == 0
    assert main(["verify", str(work), "--slot", str(slot)]) == 0
    assert main(["validate", str(work), "--slot", str(slot)]) == 0


def test_talismans_list_add_on_a_copy(work):
    from mhrise_save_bridge import talismans

    steam_id64 = steam.parse_steam_id(text = STEAM_ID)
    slot = slots(work)[-1]
    slot_file, _ = ops.load_pair(
        directory = work,
        slot = slot,
        steam_id64 = steam_id64,
    )
    rows = talismans.rows(slot_file = slot_file)
    assert rows
    for _, charm in rows:
        talismans.describe(charm = charm)
    index, _ = talismans.add_charm(
        slot_file = slot_file,
        charm = talismans.make(rarity = 6, skills = [1, 2], levels = [3, 2], sizes = [3, 1, 1]),
    )
    assert dict(talismans.rows(slot_file = slot_file))[index]["skills"] == [1, 2]
