"""Step 5: talismans (charms): list, validation against the rule table, set / add / remove, on synthetic saves."""

import shutil

import pytest

from mhrise_save_bridge import (
    boxes,
    ops,
    talismans,
)
from mhrise_save_bridge.cli import main
from tests import editor_fixtures as fixtures

TAL = fixtures.USED_EQUIP - 1  # the fixture's talisman entry
ATTACK, AGITATOR, DEFENSE = 1, 2, 56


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


def load(folder):
    slot, _ = ops.load_pair(
        directory = folder,
        slot = 2,
        steam_id64 = fixtures.FAKE_STEAM_ID64,
    )
    return slot


def valid(**changes):
    charm = talismans.make(
        rarity = 6,
        skills = [ATTACK, AGITATOR],
        levels = [3, 2],
        sizes = [3, 1, 1],
    )
    charm.update(changes)
    return charm


def rule_messages(charm):
    return [message for level, message in talismans.problems(charm = charm) if level == "rule"]


def test_list_reads_the_fixture_talisman(folder):
    rows = talismans.rows(slot_file = load(folder))
    assert [index for index, _ in rows] == [TAL]
    assert rows[0][1]["skills"] == [1, 2]
    assert "skill #1 Lv1 + skill #2 Lv1" in talismans.describe(charm = rows[0][1])


def test_valid_charm_has_no_problems():
    assert talismans.problems(charm = valid()) == []


@pytest.mark.parametrize(
    "charm",
    [
        valid(levels = [4, 2]),  # skill 1 max 3
        valid(levels = [3, 3]),  # Agitator as 2nd skill max 2
        valid(slot_counts = [0, 0, 0, 0, 1]),  # no size-4 slot on R7
        valid(slot_counts = [0, 0, 2, 1, 0]),  # 3-2-2 shape beyond the S/A cap (3-1-1)
        valid(rarity = 15, id_val = talismans.RARITY_BASE + 15),  # no rule table for that rarity
    ],
)
def test_rule_breaks_are_reported(charm):
    assert rule_messages(charm = charm)


def test_weaker_grades_allow_3_2_1():
    charm = talismans.make(
        rarity = 6,
        skills = [DEFENSE, 58],  # B + C
        levels = [3, 3],
        sizes = [3, 2, 1],
    )
    assert talismans.problems(charm = charm) == []


def test_impossible_combinations_are_always_refused(folder):
    slot = load(folder)
    for bad in (
        valid(skills = [ATTACK, ATTACK]),
        valid(skills = [0, AGITATOR]),
        valid(levels = [0, 2]),
        valid(slot_counts = [1, 1, 0, 0, 0]),
        valid(slot_counts = [0, 2, 2, 0, 0]),
    ):
        with pytest.raises(talismans.TalismanError, match = "impossible"):
            talismans.add_charm(slot_file = slot, charm = bad, allow_invalid = True)


def test_add_goes_into_the_first_empty_entry_and_is_valid(folder):
    slot = load(folder)
    index, overridden = talismans.add_charm(slot_file = slot, charm = valid())
    assert overridden == []
    assert index == fixtures.EQUIP_HOLE
    charm = dict(talismans.rows(slot_file = slot))[index]
    assert charm["skills"] == [ATTACK, AGITATOR] and charm["levels"] == [3, 2]
    assert talismans.slots_to_sizes(counts = charm["slot_counts"]) == [3, 1, 1]
    assert boxes.check(slot_file = slot) == []


def test_add_refuses_a_rule_break_unless_overridden(folder):
    slot = load(folder)
    with pytest.raises(talismans.TalismanError, match = "not a valid talisman"):
        talismans.add_charm(slot_file = slot, charm = valid(levels = [3, 3]))
    index, overridden = talismans.add_charm(slot_file = slot, charm = valid(levels = [3, 3]), allow_invalid = True)
    assert overridden and index == fixtures.EQUIP_HOLE


def test_set_changes_only_that_entry_and_remove_blanks_it(folder):
    slot = load(folder)
    before = dict(talismans.rows(slot_file = slot))
    old, new, _ = talismans.set_charm(
        slot_file = slot,
        index = TAL,
        changes = {"rarity": 6, "skills": [DEFENSE, 58], "levels": [3, 3], "sizes": [3, 2, 1]},
    )
    assert old == before[TAL] and new["skills"] == [DEFENSE, 58]
    assert dict(talismans.rows(slot_file = slot))[TAL]["levels"] == [3, 3]
    with pytest.raises(boxes.BoxError):  # the fixture's pack points at it
        talismans.remove_charm(slot_file = slot, index = TAL)
    with pytest.raises(talismans.TalismanError, match = "not a talisman"):
        talismans.set_charm(slot_file = slot, index = 0, changes = {"levels": [1]})


def test_set_skills_without_levels_is_refused(folder):
    with pytest.raises(talismans.TalismanError, match = "needs --levels"):
        talismans.set_charm(slot_file = load(folder), index = TAL, changes = {"skills": [ATTACK]})


def test_cli_add_list_and_override(folder, capsys):
    base = ["talismans", str(folder), "--slot", "2"]
    assert main(base + ["add", "--skills", "1,2", "--levels", "3,2", "--slots", "3-1-1"]) == 0
    assert "skill #1 Lv3 + skill #2 Lv2" in capsys.readouterr().out
    assert main(base + ["list"]) == 0
    assert capsys.readouterr().out.count("skill #1 Lv3") == 1
    assert main(base + ["add", "--skills", "1,2", "--levels", "3,3", "--slots", "3-1-1"]) == 1
    assert "not a valid talisman" in capsys.readouterr().err
    assert main(base + ["add", "--skills", "1,2", "--levels", "3,3", "--slots", "3-1-1", "--allow-invalid"]) == 0
    assert "INVALID TALISMAN WRITTEN" in capsys.readouterr().out
    assert main(["talismans", str(folder), "skills"]) == 0
