"""Gear augmentation (Qurious Crafting) and Rampage edits on equipment-box entries, validated by the game's own rules.

The rules come from the local cache (build-cache reads them from the user's game, see gamedata/augment.py): without
the cache nothing here can write. Fields touched: `_CustomEnable`, `_CustomBuildup[7]` (id, value index, skill id),
`_HyakuryuSkillIdList[0]`, `_HyakuryuDecoId`. Never touched: `_CustomCount`, `_CustomBuildupType`, `_BuildupPoint`,
`_PrevHyakuryuSkillId` and the guild-card copies (the game recomputes those).
"""

from mhrise_save_bridge import (
    boxes,
    edit,
    names,
)
from mhrise_save_bridge.gamedata import cache
from mhrise_save_bridge.gamedata.augment import (
    MAX_ROWS,
    RAMPAGE_FREE,
)

ROW_PATH = "_CustomBuildup[{k}]"


class AugmentError(edit.EditError):
    """The augmentation edit was refused."""


def rules():
    found = cache.current().augment
    if found is None:
        raise AugmentError("no augmentation rules: run build-cache with your game folder first (it reads them from your own game)")
    return found


def _entry(slot_file, index):
    elems = boxes._elements(slot_file = slot_file, path = boxes.EQUIP_ARRAY)
    if not 0 <= index < len(elems):
        raise AugmentError(f"equipment entry {index} does not exist")
    elem = elems[index]
    id_type = boxes._value(elem = elem, path = "_IdType")
    id_val = boxes._value(elem = elem, path = "_IdVal")
    if id_type not in (boxes.TYPE_WEAPON, boxes.TYPE_ARMOR):
        raise AugmentError(f"entry {index} is not a weapon or armor piece")
    return elem, id_type, id_val


def _open_array(elem):
    """The `_CustomOpenIdArray` value dict (unlocked row ids of a weapon) of an entry."""
    for field in elem[1]:
        if names.field_name(class_hash = elem[0], field_hash = field[0]) == "_CustomOpenIdArray":
            return field[2]
    return None


def open_ids(elem):
    array = _open_array(elem = elem)
    return [int.from_bytes(raw, "little") for raw in array["vals"]] if array else []


def read(slot_file, index):
    """Current augmentation state of one entry."""
    elem, id_type, id_val = _entry(slot_file = slot_file, index = index)
    rows = []
    for k in range(MAX_ROWS):
        base = ROW_PATH.format(k = k)
        row = (
            boxes._value(elem = elem, path = f"{base}._Id"),
            boxes._value(elem = elem, path = f"{base}._ValueIndex"),
            boxes._value(elem = elem, path = f"{base}._SkillId"),
        )
        if row[0]:
            rows.append(row)
    return {
        "index": index,
        "id_type": id_type,
        "id_val": id_val,
        "armor": id_type == boxes.TYPE_ARMOR,
        "enabled": bool(boxes._value(elem = elem, path = "_CustomEnable")),
        "count": boxes._value(elem = elem, path = "_CustomCount"),
        "rows": rows,
        "open_ids": open_ids(elem = elem),
        "rampage_skill": boxes._value(elem = elem, path = "_HyakuryuSkillIdList[0]"),
        "rampage_deco": boxes._value(elem = elem, path = "_HyakuryuDecoId"),
    }


def check(state, rows = None):
    """Verdict for the entry's augmentation rows (or for `rows` instead of its current ones)."""
    rows = state["rows"] if rows is None else rows
    if state["armor"]:
        return rules().check_armor(armor_id = state["id_val"], rows = rows)
    return rules().check_weapon(weapon_id = state["id_val"], rows = rows, open_ids = state["open_ids"] if state["enabled"] else None)


def entries(slot_file):
    """[state] of every weapon/armor entry that carries augmentation or Rampage data."""
    result = []
    for index, id_type, id_val in boxes.equip_rows(slot_file = slot_file):
        if id_type in (boxes.TYPE_WEAPON, boxes.TYPE_ARMOR) and id_val:
            state = read(slot_file = slot_file, index = index)
            if state["rows"] or state["enabled"] or state["rampage_skill"] or state["rampage_deco"] not in (0, RAMPAGE_FREE):
                result.append(state)
    return result


def set_rows(slot_file, index, rows, allow_invalid = False):
    """Replace the augmentation rows of an entry. rows: [(id, value_index, skill_id)]. Returns (old state, overridden problems).

    Weapons must already have augmentation enabled and the rows must already be unlocked (_CustomOpenIdArray): growing that
    list would change the save structure, so unlocking stays a smithy job.
    """
    elem, id_type, id_val = _entry(slot_file = slot_file, index = index)
    state = read(slot_file = slot_file, index = index)
    a = rules()
    if id_type == boxes.TYPE_WEAPON:
        if rows and not state["enabled"]:
            raise AugmentError("this weapon has no augmentation enabled (do 'Enable Augmentation' in the smithy first)")
        verdict = a.check_weapon(weapon_id = id_val, rows = rows, open_ids = state["open_ids"] if state["enabled"] else None)
    else:
        verdict = a.check_armor(armor_id = id_val, rows = rows)
    overridden = list(verdict.errors)
    if verdict.errors and not allow_invalid:
        raise AugmentError("; ".join(verdict.errors))
    if len(rows) > MAX_ROWS:
        raise AugmentError(f"at most {MAX_ROWS} entries")
    table = (a.armor_info(id_val) if id_type == boxes.TYPE_ARMOR else a.weapon_info(id_val))
    category = {}
    if table:
        for row_id, _, _ in rows:
            found = a.row(table[0], row_id)
            category[row_id] = found["category"] if found else 0
    ordered = sorted(rows, key = lambda row: category.get(row[0], 0))  # stable: equal categories keep the given order
    padded = list(ordered) + [(0, 0, 0)] * (MAX_ROWS - len(ordered))
    for k, (row_id, value_index, skill_id) in enumerate(padded):
        base = ROW_PATH.format(k = k)
        boxes._put(elem = elem, path = f"{base}._Id", value = row_id)
        boxes._put(elem = elem, path = f"{base}._ValueIndex", value = value_index)
        boxes._put(elem = elem, path = f"{base}._SkillId", value = skill_id)
    if rows:
        boxes._put(elem = elem, path = "_CustomEnable", value = True)
    return state, overridden


def set_rampage(slot_file, index, skill = None, deco = None, allow_invalid = False):
    """Set the Rampage skill (slot 0) and/or Rampage decoration of a weapon. deco 0 = none. Returns (old state, overridden problems)."""
    elem, id_type, id_val = _entry(slot_file = slot_file, index = index)
    if id_type != boxes.TYPE_WEAPON:
        raise AugmentError("Rampage data belongs to weapons")
    state = read(slot_file = slot_file, index = index)
    verdict = rules().check_rampage(
        weapon_id = id_val,
        skill_id = skill,
        deco_id = (RAMPAGE_FREE if deco == 0 else deco),
    )
    overridden = list(verdict.errors)
    if verdict.errors and not allow_invalid:
        raise AugmentError("; ".join(verdict.errors))
    if skill is not None:
        boxes._put(elem = elem, path = "_HyakuryuSkillIdList[0]", value = skill)
    if deco is not None:
        boxes._put(elem = elem, path = "_HyakuryuDecoId", value = RAMPAGE_FREE if deco == 0 else deco)
    return state, overridden


def parse_row(text):
    """'ID', 'ID:VALUE_INDEX', 'ID@SKILL' or 'ID:VALUE_INDEX@SKILL' -> (id, value_index, skill_id)."""
    skill = 0
    value_index = 0
    body = text
    try:
        if "@" in body:
            body, skill_text = body.split("@", 1)
            skill = int(skill_text)
        if ":" in body:
            body, index_text = body.split(":", 1)
            value_index = int(index_text)
        return int(body), value_index, skill
    except ValueError:
        raise AugmentError(f"bad row {text!r}: use ID, ID:VALUE_INDEX, ID@SKILL or ID:VALUE_INDEX@SKILL") from None


def describe_row(state, row):
    """One readable line for an entry row."""
    a = cache.current().augment
    row_id, value_index, skill_id = row
    if a is None:
        return f"row {row_id} value index {value_index} skill {skill_id}"
    info = (a.armor_info if state["armor"] else a.weapon_info)(state["id_val"])
    if not info:
        return f"row {row_id} value index {value_index} skill {skill_id}"
    found = a.row(info[0], row_id)
    if not found:
        return f"row {row_id}: not in this piece's table"
    value = found["values"][value_index] if 0 <= value_index < len(found["values"]) else "?"
    label = a.category_name(found["category"], state["armor"])
    if found["category"] == 14 and state["armor"]:
        label = f"{label} ({element_name(row_id)})"
    skill = f", skill {cache.current().skill(skill_id) or skill_id}" if skill_id else ""
    return f"row {row_id}: {label} level {found['level']}, value {value}, cost {found['cost']}{skill}"


def element_name(row_id):
    from mhrise_save_bridge.gamedata.augment import ELEMENTS
    block = (row_id - 89) // 10
    return ELEMENTS[block] if 0 <= block < len(ELEMENTS) else "?"
