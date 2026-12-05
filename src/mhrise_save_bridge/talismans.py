"""Talismans (charms) in the equipment box: readable list, validated set / add / remove.

Save layout (EquipmentInventoryData with _IdType 3): _IdVal = 0x10100000 + rarity code, _TalismanSkillIdList[2],
_TalismanSkillLvList[2], _TalismanDecoSlotNumList[5] = how many slots of size k (index k, 1..4; index 0 unused).
The game computes its own "cheat" flag at run time (not stored in the file), so the rules below are
our best reconstruction, see docs/charm-rules.md. Only rarity code 6 (the game's "Rarity 7") is checked strictly.
"""

import copy
import itertools
import json

from importlib import resources

from mhrise_save_bridge import boxes
from mhrise_save_bridge.gamedata import cache

RARITY_BASE = 0x10100000
RARITY_LABELS = {
    0: "R1",
    1: "R2",
    2: "R3",
    3: "R4",
    4: "R5",
    5: "R6",
    6: "R7",
    7: "R4 (Novice)",
    8: "R3 (Kinship)",
    9: "R2 (Veteran)",
    10: "R2 (Legacy)",
    11: "R8",
    12: "R9",
    13: "R10",
}
SUNBREAK_LABELS = {
    15: "R8 Boon",
    16: "R9 Discipline",
    17: "R10 Wisdom",
}
SLOT_SIZES = (1, 2, 3, 4)
MAX_SLOTS = 3


class TalismanError(boxes.BoxError):
    """A talisman edit was refused."""


def load_rules():
    text = resources.files("mhrise_save_bridge").joinpath("data/charm_rules.json").read_text(encoding = "utf-8")
    return json.loads(text)


RULES = load_rules()


def rarity_label(code):
    if code in SUNBREAK_LABELS:
        return SUNBREAK_LABELS[code]
    return RARITY_LABELS.get(code, f"rarity code {code}")


def game_rules():
    """The Melding rules read from the user's own game (build-cache), or None."""
    return cache.current().melding


def creatable_codes():
    """Rarity codes new charms can be made with: every melding rarity with a cache, else R7 only."""
    game = game_rules()
    return list(game.codes) if game is not None else list(RULES["strict_rarity_codes"])


def rules_note():
    if game_rules() is not None:
        return "Charm rules: read from your game's Melding tables (R1-R7 and Sunbreak Boon/Discipline/Wisdom)."
    return "Charm rules: community sheet, Rarity 7 only. Run build-cache to read every rarity's rules from your game."


def skill_choices(code, position):
    """[(skill id, grade label)] a charm of this rarity can have as first (0) / second (1) skill."""
    game = game_rules()
    if game is not None and game.knows(code = code):
        return [(skill, "CBAS"[game.grade(skill_id = skill)]) for skill in game.skills(code = code, position = position)]
    return [(int(key), entry["grade"]) for key, entry in RULES["skills"].items()]


def level_choices(code, skill_id, position):
    game = game_rules()
    if game is not None and game.knows(code = code):
        return game.skill_levels(code = code, skill_id = skill_id, position = position)
    entry = RULES["skills"].get(str(skill_id))
    cap = entry["max_first" if position == 0 else "max_second"] if entry else 0
    return list(range(1, cap + 1))


def slot_choices(code, skills, levels):
    """Every legal slot layout (descending sizes) for the chosen skills and levels."""
    game = game_rules()
    if game is not None and game.knows(code = code):
        return game.slot_layouts(code = code, skills = skills, levels = levels)
    found = []
    top = RULES["slot_size_max"]
    for count in range(0, MAX_SLOTS + 1):
        for combo in itertools.combinations_with_replacement(range(top, 0, -1), count):
            sizes = list(combo)
            if not problems(charm = make(rarity = code, skills = skills, levels = levels, sizes = sizes)):
                found.append(sizes)
    return found


def skill_name(skill_id):
    if skill_id == 0:
        return "-"
    game = cache.current().skill(skill_id)
    if game:
        return game
    return f"skill #{skill_id}"


def slots_to_sizes(counts):
    """[0, n1, n2, n3, n4] -> descending list of slot sizes, e.g. [3, 1, 1]."""
    sizes = []
    for size in reversed(SLOT_SIZES):
        sizes += [size] * counts[size]
    return sizes


def sizes_to_slots(sizes):
    counts = [0] * 5
    for size in sizes:
        counts[size] += 1
    return counts


def parse_slots(text):
    """'3-1-1' / '2-1' / '0' / '' -> descending sizes."""
    text = text.strip()
    if text in ("", "0", "-", "none"):
        return []
    try:
        sizes = [int(part) for part in text.split("-")]
    except ValueError:
        raise TalismanError(f"slots must look like 3-1-1, got {text!r}") from None
    return sorted(sizes, reverse = True)


def format_slots(sizes):
    return "-".join(str(size) for size in sizes) or "none"


def read(elem):
    id_val = boxes._value(elem = elem, path = "_IdVal")
    return {
        "rarity": id_val & 0xFF,
        "id_val": id_val,
        "skills": [boxes._value(elem = elem, path = f"_TalismanSkillIdList[{k}]") for k in range(2)],
        "levels": [boxes._value(elem = elem, path = f"_TalismanSkillLvList[{k}]") for k in range(2)],
        "slot_counts": [boxes._value(elem = elem, path = f"_TalismanDecoSlotNumList[{k}]") for k in range(5)],
        "locked": boxes._value(elem = elem, path = "_IsLock"),
    }


def rows(slot_file):
    """[(index, charm dict)] for every talisman entry in the equipment box."""
    return [
        (index, read(elem = elem))
        for index, elem in enumerate(boxes._elements(slot_file = slot_file, path = boxes.EQUIP_ARRAY))
        if boxes._value(elem = elem, path = "_IdType") == boxes.TYPE_TALISMAN
    ]


def describe(charm):
    skills = [
        f"{skill_name(skill_id = skill)} Lv{level}"
        for skill, level in zip(charm["skills"], charm["levels"])
        if skill
    ]
    game = cache.current().talisman(0x10100000 + charm["rarity"])
    return "{rarity}  {skills}  slots {slots}".format(
        rarity = rarity_label(code = charm["rarity"]) + (f" [{game}]" if game else ""),
        skills = " + ".join(skills) or "(blank)",
        slots = format_slots(sizes = slots_to_sizes(counts = charm["slot_counts"])),
    )


def _grade(skill_id):
    entry = RULES["skills"].get(str(skill_id))
    return entry["grade"] if entry else None


def problems(charm):
    """[(level, message)]: 'error' = impossible in the file format, 'rule' = breaks the valid-combination rules."""
    out = []
    skills, levels, counts = charm["skills"], charm["levels"], charm["slot_counts"]
    if charm["id_val"] >> 8 != RARITY_BASE >> 8:
        out.append(("error", f"id 0x{charm['id_val']:08x} is not a talisman id"))
    if not skills[0]:
        out.append(("error", "the first skill is empty"))
    if not skills[1] and levels[1]:
        out.append(("error", "second skill empty but its level is not 0"))
    if skills[1] and skills[0] == skills[1]:
        out.append(("error", "both skills are the same"))
    for k in range(2):
        if skills[k] and not 1 <= levels[k] <= 7:
            out.append(("error", f"skill {k + 1} level {levels[k]} is outside 1..7"))
    if counts[0] != 0 or any(not 0 <= count <= MAX_SLOTS for count in counts[1:]) or sum(counts) > MAX_SLOTS:
        out.append(("error", f"slot counts {counts} are impossible (at most {MAX_SLOTS} slots, sizes 1-4)"))
    game = game_rules()
    if game is not None and game.knows(code = charm["rarity"]):
        if not skills[0] or (skills[1] and skills[0] == skills[1]):
            return out
        for reason in game.check(code = charm["rarity"], skills = skills, levels = levels, sizes = slots_to_sizes(counts = counts)):
            out.append(("rule", f"{rarity_label(code = charm['rarity'])}: {reason}"))
        return out
    if charm["rarity"] not in RULES["strict_rarity_codes"]:
        hint = "" if game is not None else " (run build-cache to read the rules for every rarity from your game)"
        out.append(("rule", f"{rarity_label(code = charm['rarity'])} has no verified rule table{hint}"))
        return out
    sizes = slots_to_sizes(counts = counts)
    for k in range(2):
        if not skills[k]:
            continue
        entry = RULES["skills"].get(str(skills[k]))
        if entry is None:
            out.append(("rule", f"skill #{skills[k]} is not a charm skill in the rule table"))
            continue
        cap = entry["max_first" if k == 0 else "max_second"]
        if levels[k] > cap:
            where = "first" if k == 0 else "second"
            out.append(("rule", f"{skill_name(skill_id = skills[k])} as the {where} skill has a maximum of Lv{cap}, not Lv{levels[k]}"))
    grades = (_grade(skill_id = skills[0]) or "") + (_grade(skill_id = skills[1]) or "")
    cap_text = RULES["slot_caps"].get(grades)
    if cap_text is None:
        return out
    cap_sizes = [int(part) for part in cap_text.split("-")]
    if any(size > RULES["slot_size_max"] for size in sizes):
        out.append(("rule", f"R7 charms have no slot above size {RULES['slot_size_max']}"))
    padded = sizes + [0] * (MAX_SLOTS - len(sizes))
    if any(have > cap for have, cap in zip(padded, cap_sizes)):
        out.append(("rule", f"slots {format_slots(sizes = sizes)} exceed the cap {cap_text} for grades {'/'.join(grades)}"))
    return out


def make(rarity, skills, levels, sizes):
    skills = list(skills) + [0] * (2 - len(skills))
    levels = list(levels) + [0] * (2 - len(levels))
    return {
        "rarity": rarity,
        "id_val": RARITY_BASE + rarity,
        "skills": skills,
        "levels": levels,
        "slot_counts": sizes_to_slots(sizes = sizes),
        "locked": False,
    }


def check_or_raise(charm, allow_invalid):
    found = problems(charm = charm)
    hard = [message for level, message in found if level == "error"]
    if hard:
        raise TalismanError("impossible talisman: " + "; ".join(hard))
    soft = [message for level, message in found if level == "rule"]
    if soft and not allow_invalid:
        raise TalismanError("not a valid talisman: " + "; ".join(soft) + " (--allow-invalid overrides, the game may flag it)")
    return soft


def _write(elem, charm):
    boxes._put(elem = elem, path = "_IdType", value = boxes.TYPE_TALISMAN)
    boxes._put(elem = elem, path = "_IdVal", value = charm["id_val"])
    for k in range(2):
        boxes._put(elem = elem, path = f"_TalismanSkillIdList[{k}]", value = charm["skills"][k])
        boxes._put(elem = elem, path = f"_TalismanSkillLvList[{k}]", value = charm["levels"][k])
    for k in range(5):
        boxes._put(elem = elem, path = f"_TalismanDecoSlotNumList[{k}]", value = charm["slot_counts"][k])


def _entry(slot_file, index):
    elems = boxes._elements(slot_file = slot_file, path = boxes.EQUIP_ARRAY)
    if not 0 <= index < len(elems) or boxes._value(elem = elems[index], path = "_IdType") != boxes.TYPE_TALISMAN:
        raise TalismanError(f"entry {index} is not a talisman")
    return elems, elems[index]


def set_charm(slot_file, index, changes, allow_invalid = False):
    """changes: any of rarity, skills, levels, sizes (missing = keep). Returns (old, new, overridden problems)."""
    _, elem = _entry(slot_file = slot_file, index = index)
    old = read(elem = elem)
    new = dict(old)
    if "rarity" in changes:
        new["rarity"] = changes["rarity"]
        new["id_val"] = RARITY_BASE + changes["rarity"]
    if "skills" in changes:
        new["skills"] = list(changes["skills"]) + [0] * (2 - len(changes["skills"]))
        if "levels" not in changes:
            raise TalismanError("changing skills needs --levels too")
    if "levels" in changes:
        new["levels"] = list(changes["levels"]) + [0] * (2 - len(changes["levels"]))
    if "sizes" in changes:
        new["slot_counts"] = sizes_to_slots(sizes = changes["sizes"])
    overridden = check_or_raise(charm = new, allow_invalid = allow_invalid)
    _write(elem = elem, charm = new)
    return old, new, overridden


def add_charm(slot_file, charm, allow_invalid = False):
    """Put a new talisman into the first EMPTY equipment entry. Returns (index, overridden problems)."""
    overridden = check_or_raise(charm = charm, allow_invalid = allow_invalid)
    rows_ = boxes.equip_rows(slot_file = slot_file)
    free = [row[0] for row in rows_ if boxes._is_empty(row = row)]
    if not free:
        raise TalismanError("the equipment box is full")
    elems = boxes._elements(slot_file = slot_file, path = boxes.EQUIP_ARRAY)
    new = copy.deepcopy(elems[free[0]])
    for path, value in (("_IsLock", False), ("_IsSetGuildCard", False), ("_PairInsectInventoryIndex", boxes.LINK_NONE)):
        boxes._put(elem = new, path = path, value = value)
    _write(elem = new, charm = charm)
    elems[free[0]] = new
    return free[0], overridden


def remove_charm(slot_file, index):
    _entry(slot_file = slot_file, index = index)
    return boxes.equip_remove(slot_file = slot_file, index = index)
