"""Augmentation (Qurious Crafting) + Rampage: rule checks and edits on a synthetic rule set (never real game values)."""

import shutil

import pytest

from mhrise_save_bridge import (
    augment,
    ops,
)
from mhrise_save_bridge.cli import main
from mhrise_save_bridge.gamedata import (
    augment as rules_module,
    cache,
)
from tests import editor_fixtures as fixtures
from tests.augment_tables import (
    ARMOR,
    WEAPON,
    tables,
)

@pytest.fixture(autouse = True)
def synthetic_rules():
    names = cache.GameNames(augment_data = rules_module.extract(tables()))
    cache.use(names)
    yield names
    cache.use(None)


@pytest.fixture(scope = "module")
def master(tmp_path_factory):
    return fixtures.make_folder(tmp_path_factory.mktemp("master"))


@pytest.fixture
def folder(master, tmp_path, monkeypatch):
    monkeypatch.setenv("MHRISE_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setenv("MHRISE_STEAM_ID", str(fixtures.FAKE_STEAM_ID64))
    target = tmp_path / "save"
    shutil.copytree(src = master, dst = target)
    return target


def load(folder):
    slot, _ = ops.load_pair(directory = folder, slot = 2, steam_id64 = fixtures.FAKE_STEAM_ID64)
    return slot


def rules():
    return cache.current().augment


def test_armor_filled_to_capacity_is_legal():
    verdict = rules().check_armor(armor_id = ARMOR, rows = [(76, 1, 0)])
    assert verdict.ok and not verdict.warnings


def test_armor_capacity_is_enforced_and_negative_rows_give_capacity():
    assert not rules().check_armor(armor_id = ARMOR, rows = [(76, 0, 0), (69, 0, 0)]).ok
    assert rules().check_armor(armor_id = ARMOR, rows = [(59, 0, 0), (76, 0, 0), (73, 0, 0)]).ok


def test_armor_under_capacity_is_legal():
    verdict = rules().check_armor(armor_id = ARMOR, rows = [(69, 0, 0)])
    assert verdict.ok and not verdict.warnings  # a game-made piece sits at -2 of 10


def test_armor_value_index_needs_a_chance():
    verdict = rules().check_armor(armor_id = ARMOR, rows = [(73, 3, 0)])
    assert any("value index" in error for error in verdict.errors)


def test_armor_skill_rows():
    assert rules().check_armor(armor_id = ARMOR, rows = [(144, 0, 5)]).ok
    assert not rules().check_armor(armor_id = ARMOR, rows = [(144, 0, 6)]).ok  # skill 6 is a tier-6 skill
    assert not rules().check_armor(armor_id = ARMOR, rows = [(144, 0, 0)]).ok
    assert not rules().check_armor(armor_id = ARMOR, rows = [(69, 0, 5)]).ok


def test_skill_lowering_row_frees_capacity_on_an_own_skill():
    # the piece (capacity 10) has own skill 5: full of 76 (cost 10), then +145@6 (cost 6) needs the lowering row (-10)
    full = [(76, 0, 0), (145, 0, 6)]
    refused = rules().check_armor(armor_id = ARMOR, rows = full)
    assert not refused.ok and any("NEGATIVE cost" in error and "149" in error for error in refused.errors)  # message names the way out
    verdict = rules().check_armor(armor_id = ARMOR, rows = full + [(149, 0, 5)])
    assert verdict.ok
    assert not rules().check_armor(armor_id = ARMOR, rows = full + [(149, 0, 6)]).ok  # 6 is not an own skill
    assert not rules().check_armor(armor_id = ARMOR, rows = full + [(149, 0, 0)]).ok  # must name a skill
    assert rules().freeing_rows(ARMOR) == {59: -3, 149: -10}


def test_remove_augmented_skill_row_is_plain_removal(folder):
    slot = load(folder)
    augment.set_rows(slot_file = slot, index = 1, rows = [(76, 1, 0), (145, 0, 6)], allow_invalid = True)
    augment.set_rows(slot_file = slot, index = 1, rows = [(76, 1, 0)])
    assert augment.read(slot_file = slot, index = 1)["rows"] == [(76, 1, 0)]


def test_set_lowering_row_writes_the_skill(folder):
    slot = load(folder)
    augment.set_rows(slot_file = slot, index = 1, rows = [(76, 1, 0), (145, 0, 6), (149, 0, 5)])
    assert sorted(augment.read(slot_file = slot, index = 1)["rows"]) == [(76, 1, 0), (145, 0, 6), (149, 0, 5)]


def test_armor_unverified_category_and_weight_zero():
    assert rules().check_armor(armor_id = ARMOR, rows = [(91, 0, 0)]).ok  # slot swap: seen on a game-made piece
    assert not rules().check_armor(armor_id = ARMOR, rows = [(95, 0, 0)]).ok  # category 19: never seen
    verdict = rules().check_armor(armor_id = ARMOR, rows = [(70, 0, 0)])
    assert verdict.ok and any("weight 0" in warning for warning in verdict.warnings)


def test_armor_without_table_and_foreign_row_refused():
    assert not rules().check_armor(armor_id = 0x0C100003, rows = [(69, 0, 0)]).ok
    assert not rules().check_armor(armor_id = ARMOR, rows = [(11, 0, 0)]).ok


def test_weapon_capacity_unlock_and_table():
    open_ids = [11, 12, 21, 49]
    assert rules().weapon_capacity(WEAPON, open_ids) == 4  # base 3 + one Anomaly slot
    assert rules().check_weapon(weapon_id = WEAPON, rows = [(11, 0, 0), (21, 0, 0)], open_ids = open_ids).ok
    assert not rules().check_weapon(weapon_id = WEAPON, rows = [(12, 0, 0)], open_ids = open_ids).ok  # cost 6 > 4
    assert not rules().check_weapon(weapon_id = WEAPON, rows = [(22, 0, 0)], open_ids = open_ids).ok  # not unlocked
    assert not rules().check_weapon(weapon_id = WEAPON, rows = [(69, 0, 0)], open_ids = open_ids).ok  # not offered


def test_rampage_rules():
    assert rules().check_rampage(weapon_id = WEAPON, skill_id = 10).ok
    assert not rules().check_rampage(weapon_id = WEAPON, skill_id = 2).ok
    assert rules().check_rampage(weapon_id = WEAPON, deco_id = 1048578).ok  # level 3 slot
    assert not rules().check_rampage(weapon_id = WEAPON, deco_id = 1048579).ok  # type-limited: not written
    assert rules().check_rampage(weapon_id = WEAPON, deco_id = 0x100000).ok  # none


def test_parse_row():
    assert augment.parse_row(text = "73:1@5") == (73, 1, 5)
    assert augment.parse_row(text = "69") == (69, 0, 0)
    with pytest.raises(augment.AugmentError):
        augment.parse_row(text = "x")


def test_set_rows_writes_and_reads_back(folder):
    slot = load(folder)
    augment.set_rows(slot_file = slot, index = 1, rows = [(144, 0, 5), (76, 1, 0), (59, 0, 0)])
    state = augment.read(slot_file = slot, index = 1)
    assert state["rows"] == [(76, 1, 0), (59, 0, 0), (144, 0, 5)]  # by category, equal categories keep their order
    assert state["enabled"] is True


def test_set_rows_refuses_and_allow_invalid_overrides(folder):
    slot = load(folder)
    with pytest.raises(augment.AugmentError):
        augment.set_rows(slot_file = slot, index = 1, rows = [(76, 0, 0), (69, 0, 0)])
    _, overridden = augment.set_rows(slot_file = slot, index = 1, rows = [(76, 0, 0), (69, 0, 0)], allow_invalid = True)
    assert overridden


def test_weapon_rows_need_unlock(folder):
    slot = load(folder)
    augment.set_rows(slot_file = slot, index = 0, rows = [(11, 0, 0), (21, 0, 0)])
    assert [row[0] for row in augment.read(slot_file = slot, index = 0)["rows"]] == [11, 21]
    with pytest.raises(augment.AugmentError):
        augment.set_rows(slot_file = slot, index = 0, rows = [(22, 0, 0)])


def test_rampage_set(folder):
    slot = load(folder)
    augment.set_rampage(slot_file = slot, index = 0, skill = 10, deco = 1048577)
    state = augment.read(slot_file = slot, index = 0)
    assert (state["rampage_skill"], state["rampage_deco"]) == (10, 1048577)
    augment.set_rampage(slot_file = slot, index = 0, deco = 0)
    assert augment.read(slot_file = slot, index = 0)["rampage_deco"] == 0x100000
    with pytest.raises(augment.AugmentError):
        augment.set_rampage(slot_file = slot, index = 1, skill = 10)  # armor


def test_cli_set_and_list(folder, capsys):
    main(["augment", str(folder), "set", "--slot", "2", "--index", "1", "--row", "76:1"])
    capsys.readouterr()
    main(["augment", str(folder), "list", "--slot", "2"])
    out = capsys.readouterr().out
    assert "row 76" in out and "verdict: legal" in out


def test_cli_options(folder, capsys):
    main(["augment", str(folder), "options", "--slot", "2", "--index", "0"])
    out = capsys.readouterr().out
    assert "capacity 4" in out and "unlocked" in out


def test_cli_refuses_without_rules(folder, capsys):
    cache.use(cache.GameNames())
    assert main(["augment", str(folder), "set", "--slot", "2", "--index", "1", "--row", "76"]) != 0
    assert "build-cache" in capsys.readouterr().err
