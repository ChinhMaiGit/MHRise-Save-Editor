"""Charm rules from the Melding tables, on a tiny made-up rule set (never real game values)."""

import pytest

from mhrise_save_bridge import (
    cli,
    talismans,
)
from mhrise_save_bridge.gamedata import (
    cache,
    melding,
)


def skill_row(skill, grade, pattern, first = (), second = (), mystery = ((), ())):
    pad = lambda values: list(values) + [0] * (7 - len(values))
    return {
        "_SkillId": skill,
        "_Grade": grade,
        "_Patturn": pattern,
        "_Skill1RateList": pad(first),
        "_Skill2RateList": pad(second),
        "_Skill1MysteryWorth": pad(mystery[0]),
        "_Skill2MysteryWorth": pad(mystery[1]),
    }


def slot_param(grade1, grade2, rich):
    """rich: slot 1 may be size 0-3 (slot 2: 0-1) in pattern 3; else no slots at all."""
    lists = {f"_Table{n}ProbabilityList": [100, 0, 0, 0] for n in range(8)}
    if rich:
        lists["_Table3ProbabilityList"] = rich
    return {"_Skill1Grade": grade1, "_Skill2Grade": grade2, **lists}


def tables():
    skills = []
    for pattern in (0, 3):
        skills += [
            skill_row(skill = 1, grade = 1, pattern = pattern, first = (50, 50), second = (100,)),
            skill_row(skill = 2, grade = 0, pattern = pattern, first = (100,), second = (100,)),
            skill_row(skill = 3, grade = 3, pattern = pattern, first = (50, 50, 50), second = (100,)),
        ]
    for pattern in (10, 11):
        skills += [
            skill_row(skill = 1, grade = 1, pattern = pattern, first = (0, 50, 50), second = (50, 50), mystery = ((0, 1, 2), (1, 1))),
            skill_row(skill = 2, grade = 0, pattern = pattern, first = (50, 50), second = (50,), mystery = ((1, 2), (1,))),
        ]
    group = [slot_param(g1, g2, rich = [10, 30, 30, 30]) for g1 in range(4) for g2 in range(5)]
    return {
        "skill": skills,
        "slot": (group, [group, [slot_param(g1, g2, rich = [50, 50, 0, 0]) for g1 in range(4) for g2 in range(5)], [slot_param(g1, g2, rich = False) for g1 in range(4) for g2 in range(5)]]),
        "mystery": [{"_SlotLv": [4, 1, 1], "_MysteryWorth": 4}, {"_SlotLv": [3, 0, 0], "_MysteryWorth": 0}, {"_SlotLv": [2, 1, 0], "_MysteryWorth": 0}],
        "gradeworth": [{"_GradePoint": point} for point in (1, 3, 7, 13)],
        "slotworth": [{"_WorthPoint": point} for point in (0, 4, 8, 12, 16)],
        "raretype": [{"_WorthPoint": worth, "_RareTypeList": [min(worth // 4, 6)] * 8} for worth in range(27)],
    }


@pytest.fixture
def rules():
    data = melding.extract(tables())
    cache.use(cache.GameNames(melding_data = data))
    return cache.current().melding


def test_extract_keeps_only_charm_patterns_and_level_lists(rules):
    assert rules.skill_levels(code = 2, skill_id = 1, position = 0) == [1, 2]
    assert rules.skill_levels(code = 2, skill_id = 1, position = 1) == [1]
    assert rules.skill_levels(code = 16, skill_id = 1, position = 0) == [2, 3]
    assert rules.skill_levels(code = 2, skill_id = 99, position = 0) == []


def test_low_rarity_needs_levels_slots_and_worth_floor(rules):
    assert rules.check(code = 6, skills = [1, 0], levels = [2, 0], sizes = []) == []
    assert rules.check(code = 6, skills = [1, 0], levels = [3, 0], sizes = [])  # level 3 does not exist
    # slots only come out of the slot table of the pattern that also gives the skills (pattern 3 here)
    assert rules.check(code = 6, skills = [1, 2], levels = [1, 1], sizes = [3, 1]) == []
    assert rules.check(code = 6, skills = [1, 2], levels = [1, 1], sizes = [1, 1, 1])
    # skill 3 is grade 3 (13 points): worth rarity 4+ (code 3) at least
    assert rules.check(code = 0, skills = [3, 0], levels = [1, 0], sizes = [])
    assert rules.check(code = 3, skills = [3, 0], levels = [1, 0], sizes = []) == []


def test_sunbreak_charms_need_two_skills_and_a_mystery_layout(rules):
    assert rules.check(code = 16, skills = [1, 2], levels = [2, 1], sizes = [4, 1, 1]) == []
    reasons = rules.check(code = 16, skills = [1, 0], levels = [2, 0], sizes = [3])
    assert any("two skills" in reason for reason in reasons)
    assert any("not a Sunbreak slot layout" in reason for reason in rules.check(code = 16, skills = [1, 2], levels = [2, 1], sizes = [3, 3]))
    # worth 4 (layout) + 1 (skill 1 Lv2) + 1 (skill 2 Lv1) = 6 -> code 16; a wrong code is named
    assert rules.mystery_code(skills = [1, 2], levels = [2, 1], sizes = [4, 1, 1]) == 16
    assert any("gives code" in reason for reason in rules.check(code = 17, skills = [1, 2], levels = [2, 1], sizes = [4, 1, 1]))


def test_unknown_rarity_has_no_rule(rules):
    assert "no melding rule" in rules.check(code = 9, skills = [1, 0], levels = [1, 0], sizes = [])[0]


def test_talismans_use_the_game_rules_and_offer_only_legal_choices(rules):
    assert talismans.creatable_codes() == [0, 1, 2, 3, 4, 5, 6, 15, 16, 17]
    charm = talismans.make(rarity = 2, skills = [1, 0], levels = [1, 0], sizes = [])
    assert talismans.problems(charm = charm) == []
    bad = talismans.make(rarity = 2, skills = [1, 0], levels = [3, 0], sizes = [])
    assert any("Lv3" in message for _, message in talismans.problems(charm = bad))
    assert talismans.level_choices(code = 16, skill_id = 1, position = 0) == [2, 3]
    assert [3, 1] in talismans.slot_choices(code = 6, skills = [1, 2], levels = [1, 1])
    assert [1, 1, 1] not in talismans.slot_choices(code = 6, skills = [1, 2], levels = [1, 1])
    assert [4, 1, 1] in talismans.slot_choices(code = 16, skills = [1, 2], levels = [2, 1])
    # skill 3 is too strong for R1: not offered
    assert 3 not in [skill for skill, _ in talismans.skill_choices(code = 0, position = 0)]


def test_without_the_cache_only_r7_has_rules_and_says_so():
    assert talismans.creatable_codes() == [6]
    assert "Rarity 7 only" in talismans.rules_note()
    charm = talismans.make(rarity = 2, skills = [1, 0], levels = [1, 0], sizes = [])
    assert any("build-cache" in message for _, message in talismans.problems(charm = charm))


def test_cli_skills_and_options_with_rules(rules, tmp_path, capsys, monkeypatch):
    from tests import editor_fixtures as fixtures

    folder = fixtures.make_folder(tmp_path)
    monkeypatch.setenv("MHRISE_STEAM_ID", str(fixtures.FAKE_STEAM_ID64))
    assert cli.main(["talismans", str(folder), "skills", "--rarity", "2", "--slot", "2"]) == 0
    assert "1\t" in capsys.readouterr().out
    assert cli.main(["talismans", str(folder), "options", "--rarity", "6", "--skills", "1,2", "--levels", "1,1", "--slot", "2"]) == 0
    assert "3-1" in capsys.readouterr().out
