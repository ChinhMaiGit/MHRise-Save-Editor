"""Structural edits of the three fixed-size boxes: item box, decoration box, equipment box.

Rules (docs/format.md, step 4): each box is a fixed array; an empty entry is a marker value. Item and
decoration boxes keep their used entries together from index 0 (checked on real saves) and are referenced
by id. The equipment box is referenced by index (equip pack, equip mysets, the insect link of a weapon) and
real saves have holes in it, so equipment is only blanked or filled in place: no index ever moves.
"""

import copy

from mhrise_save_bridge import (
    edit,
    names,
    tree,
)
from mhrise_save_bridge.gamedata import cache

SAVE = "snow.data.DataManager.SaveDataParent._Data1"
ITEM_ARRAY = f"{SAVE}._ItemBox._InventoryList"
ITEM_MYSETS = f"{SAVE}._ItemMySet._MySetList"
DECO_ARRAY = f"{SAVE}._PlDecoBoxInventoryDataList"
EQUIP_ARRAY = f"{SAVE}._EquipBox._WeaponArmorInventoryList"
EQUIP_DATA = "snow.data.EquipDataManager.SaveDataParent._Data1"
EQUIP_PACK = f"{EQUIP_DATA}._PlEquipPack._InventoryIndexList"
EQUIP_MYSETS = f"{EQUIP_DATA}._PlEquipMySetList"

ITEM_EMPTY_ID = 67108864  # I_Unclassified_None: what the game writes into an unused item box entry
ITEM_MAX = edit.ITEM_MAX
DECO_MAX = 99
DECO_ID_RANGE = (
    1,
    396,
)  # DecorationsId has 397 values (research step 1); ids seen in a save are accepted too
LINK_NONE = -1

TYPE_WEAPON = 1
TYPE_ARMOR = 2
TYPE_TALISMAN = 3
# what each of the 8 positions of an equip pack / equip myset points at (checked on two real saves)
LINK_TYPES = (
    TYPE_WEAPON,
    TYPE_ARMOR,
    TYPE_ARMOR,
    TYPE_ARMOR,
    TYPE_ARMOR,
    TYPE_ARMOR,
    TYPE_WEAPON,
    TYPE_TALISMAN,
)
ARMOR_PARTS = {
    0xC1: "head",
    0xC2: "chest",
    0xC3: "arm",
    0xC4: "waist",
    0xC5: "leg",
}


class BoxError(edit.EditError):
    """A box edit was refused."""


def _value(elem, path):
    return tree.leaf_value(leaf = tree.leaf_in(
        cls = elem,
        path = path,
    ))


def _put(elem, path, value):
    tree.set_leaf(
        leaf = tree.leaf_in(
            cls = elem,
            path = path,
        ),
        value = value,
    )


def _elements(slot_file, path):
    return tree.find_array(
        entries = slot_file.entries,
        path = path,
    )["vals"]


# ==== item box ====

def item_rows(slot_file):
    """[(index, id, count)] of every box entry (empty ones included)."""
    return [
        (
            index,
            _value(elem = elem, path = "_ItemCount._Id"),
            _value(elem = elem, path = "_ItemCount._Num"),
        )
        for index, elem in enumerate(_elements(slot_file = slot_file, path = ITEM_ARRAY))
    ]


def _used_count(rows, empty):
    """Number of used entries; raises when used entries are not contiguous from 0."""
    used = [index for index, row in enumerate(rows) if not empty(row)]
    if used != list(range(len(used))):
        raise BoxError("this box has gaps between used entries: refusing to guess how the game packs it")
    return len(used)


def _write_item(elem, item_id, count):
    _put(
        elem = elem,
        path = "_ItemCount._Id",
        value = item_id,
    )
    _put(
        elem = elem,
        path = "_ItemCount._Num",
        value = count,
    )


def item_add(slot_file, item_id, count):
    if item_id not in set(edit.item_names().values()) or item_id == ITEM_EMPTY_ID:
        raise BoxError(f"item id {item_id} is not in the item name table")
    if not 1 <= count <= ITEM_MAX:
        raise BoxError(f"count must be 1..{ITEM_MAX}")
    rows = item_rows(slot_file = slot_file)
    used = _used_count(
        rows = rows,
        empty = lambda row: row[2] == 0,
    )
    if any(row[1] == item_id for row in rows[:used]):
        raise BoxError(f"item {item_id} is already in the box: change its count with --set")
    if used >= len(rows):
        raise BoxError("the item box is full")
    _write_item(
        elem = _elements(slot_file = slot_file, path = ITEM_ARRAY)[used],
        item_id = item_id,
        count = count,
    )
    return used


def item_in_mysets(slot_file, item_id):
    """True when an item set (preset) lists this id."""
    sets = tree.find_array(
        entries = slot_file.entries,
        path = ITEM_MYSETS,
    )["vals"]
    for elem in sets:
        for kind in ("_NormalCountList", "_BulletBottleCountList"):
            members = _mapped(
                elem = elem,
                field = kind,
            )
            if any(_value(elem = member, path = "_Id") == item_id and _value(elem = member, path = "_Num") > 0 for member in members):
                return True
    return False


def _mapped(elem, field):
    """Element list of the class-array field `field` inside one class value."""
    for entry in elem[1]:
        label = names.field_name(
            class_hash = elem[0],
            field_hash = entry[0],
        )
        if label == field:
            return entry[2]["vals"]
    raise BoxError(f"no field {field}")


def item_remove(slot_file, item_id):
    rows = item_rows(slot_file = slot_file)
    used = _used_count(
        rows = rows,
        empty = lambda row: row[2] == 0,
    )
    matches = [row[0] for row in rows[:used] if row[1] == item_id]
    if len(matches) != 1:
        raise BoxError(f"item {item_id} is not in the box")
    if item_in_mysets(
        slot_file = slot_file,
        item_id = item_id,
    ):
        raise BoxError(f"item {item_id} is used by an item set: remove it from the set in game first")
    elems = _elements(slot_file = slot_file, path = ITEM_ARRAY)
    for index in range(matches[0], used - 1):
        _write_item(
            elem = elems[index],
            item_id = rows[index + 1][1],
            count = rows[index + 1][2],
        )
    _write_item(
        elem = elems[used - 1],
        item_id = ITEM_EMPTY_ID,
        count = 0,
    )
    return matches[0]


# ==== decoration box ====

def deco_rows(slot_file):
    return [
        (
            index,
            _value(elem = elem, path = "_Id"),
            _value(elem = elem, path = "_Num"),
        )
        for index, elem in enumerate(_elements(slot_file = slot_file, path = DECO_ARRAY))
    ]


def known_deco_ids(slot_file):
    """Ids already present in this save: the box itself and every equipped/stored deco slot."""
    seen = {row[1] for row in deco_rows(slot_file = slot_file) if row[1]}
    for elem in _elements(slot_file = slot_file, path = EQUIP_ARRAY):
        seen.update(_deco_slots(elem = elem))
    seen.discard(0)
    return seen


def _deco_slots(elem):
    return {
        tree.leaf_value(leaf = tree.leaf_in(
            cls = elem,
            path = f"_DecoIdList[{index}]",
        ))
        for index in range(3)
    }


def deco_add(slot_file, deco_id, count):
    low, high = DECO_ID_RANGE
    if not (low <= deco_id <= high or deco_id in known_deco_ids(slot_file = slot_file)):
        raise BoxError(f"decoration id {deco_id} is outside {low}..{high} and not seen in this save")
    if not 1 <= count <= DECO_MAX:
        raise BoxError(f"count must be 1..{DECO_MAX}")
    rows = deco_rows(slot_file = slot_file)
    used = _used_count(
        rows = rows,
        empty = lambda row: row[1] == 0,
    )
    if any(row[1] == deco_id for row in rows[:used]):
        raise BoxError(f"decoration {deco_id} is already in the box: use --set")
    if used >= len(rows):
        raise BoxError("the decoration box is full")
    elem = _elements(slot_file = slot_file, path = DECO_ARRAY)[used]
    _put(elem = elem, path = "_Id", value = deco_id)
    _put(elem = elem, path = "_Num", value = count)
    return used


def deco_set_count(slot_file, deco_id, count):
    if not 1 <= count <= DECO_MAX:
        raise BoxError(f"count must be 1..{DECO_MAX} (remove it to delete)")
    rows = deco_rows(slot_file = slot_file)
    matches = [row[0] for row in rows if row[1] == deco_id]
    if len(matches) != 1:
        raise BoxError(f"decoration {deco_id} is not in the box")
    _put(
        elem = _elements(slot_file = slot_file, path = DECO_ARRAY)[matches[0]],
        path = "_Num",
        value = count,
    )
    return matches[0]


def deco_remove(slot_file, deco_id):
    rows = deco_rows(slot_file = slot_file)
    used = _used_count(
        rows = rows,
        empty = lambda row: row[1] == 0,
    )
    matches = [row[0] for row in rows[:used] if row[1] == deco_id]
    if len(matches) != 1:
        raise BoxError(f"decoration {deco_id} is not in the box")
    elems = _elements(slot_file = slot_file, path = DECO_ARRAY)
    for index in range(matches[0], used - 1):
        _put(elem = elems[index], path = "_Id", value = rows[index + 1][1])
        _put(elem = elems[index], path = "_Num", value = rows[index + 1][2])
    _put(elem = elems[used - 1], path = "_Id", value = 0)
    _put(elem = elems[used - 1], path = "_Num", value = 0)
    return matches[0]


# ==== equipment box ====

def describe(id_type, id_val):
    """Readable kind of an equipment entry: the game's name when the cache has it, else the id bits."""
    names = cache.current()
    if id_type == TYPE_WEAPON:
        name = names.weapon(id_val)
        if name:
            return f"{name}  ({names.weapon_class(id_val)})"
        return f"weapon class 0x{id_val >> 20:02x} no. {id_val & 0xFFFFF}"
    if id_type == TYPE_ARMOR:
        part = ARMOR_PARTS.get(id_val >> 20, "?")
        name = names.armor(id_val)
        if name:
            series = names.armor_series(id_val)
            return f"{name}  ({part}{', ' + series + ' series' if series else ''})"
        return f"armor {part} no. {id_val & 0xFFFFF}"
    if id_type == TYPE_TALISMAN:
        name = names.talisman(id_val)
        return name if name else f"talisman no. {id_val & 0xFFFFF}"
    return "empty" if id_type == 0 else f"type {id_type}"


def equip_rows(slot_file):
    """[(index, id_type, id_val)] for every box entry."""
    return [
        (
            index,
            _value(elem = elem, path = "_IdType"),
            _value(elem = elem, path = "_IdVal"),
        )
        for index, elem in enumerate(_elements(slot_file = slot_file, path = EQUIP_ARRAY))
    ]


def equip_links(slot_file):
    """[(label, Leaf)] of every field that holds an equipment box index."""
    links = []
    for index in range(len(LINK_TYPES)):
        links.append((
            f"equip pack [{index}]",
            tree.find_leaf(
                entries = slot_file.entries,
                path = f"{EQUIP_PACK}[{index}]",
            ),
        ))
    mysets = tree.find_array(
        entries = slot_file.entries,
        path = EQUIP_MYSETS,
    )["vals"]
    for number, elem in enumerate(mysets):
        for index in range(len(LINK_TYPES)):
            links.append((
                f"equip set {number + 1} [{index}]",
                tree.leaf_in(
                    cls = elem,
                    path = f"_InventoryIndexList[{index}]",
                ),
            ))
    for index, elem in enumerate(_elements(slot_file = slot_file, path = EQUIP_ARRAY)):
        if _value(elem = elem, path = "_IdType") == TYPE_WEAPON:
            links.append((
                f"weapon {index} insect",
                tree.leaf_in(
                    cls = elem,
                    path = "_PairInsectInventoryIndex",
                ),
            ))
    return links


def links_to(slot_file, index):
    return [
        label for label, leaf in equip_links(slot_file = slot_file)
        if tree.leaf_value(leaf = leaf) == index
    ]


def _is_empty(row):
    return row[1] == 0 and row[2] == 0


def equip_clone(slot_file, source):
    """Copy a plain weapon/armor entry into the first empty entry (no talismans: their skills are free-form)."""
    rows = equip_rows(slot_file = slot_file)
    if not 0 <= source < len(rows) or _is_empty(row = rows[source]):
        raise BoxError(f"entry {source} is not a used equipment entry")
    if rows[source][1] not in (TYPE_WEAPON, TYPE_ARMOR):
        raise BoxError("only weapons and armor can be copied (talisman skills are free-form: read-only)")
    free = [row[0] for row in rows if _is_empty(row = row)]
    if not free:
        raise BoxError("the equipment box is full")
    elems = _elements(slot_file = slot_file, path = EQUIP_ARRAY)
    src = elems[source]
    if _value(elem = src, path = "_CustomEnable") or _value(elem = src, path = "_BuildupPoint"):
        raise BoxError("that entry has a custom upgrade: pick a plain one")
    new = copy.deepcopy(src)
    for index in range(3):
        _put(elem = new, path = f"_DecoIdList[{index}]", value = 0)
    _put(elem = new, path = "_HyakuryuDecoId", value = 0)
    _put(elem = new, path = "_IsSetGuildCard", value = False)
    _put(elem = new, path = "_IsLock", value = False)
    _put(elem = new, path = "_PairInsectInventoryIndex", value = LINK_NONE)
    elems[free[0]] = new
    return free[0]


def equip_remove(slot_file, index):
    """Blank an entry nothing points at. Entries keep their index (the game itself leaves such holes)."""
    rows = equip_rows(slot_file = slot_file)
    if not 0 <= index < len(rows) or _is_empty(row = rows[index]):
        raise BoxError(f"entry {index} is not a used equipment entry")
    users = links_to(
        slot_file = slot_file,
        index = index,
    )
    if users:
        raise BoxError(f"entry {index} is used by: {', '.join(users)}; change that in game first")
    blanks = [row[0] for row in rows if _is_empty(row = row)]
    if not blanks:
        raise BoxError("no empty entry to use as the blank template")
    elems = _elements(slot_file = slot_file, path = EQUIP_ARRAY)
    elems[index] = copy.deepcopy(elems[blanks[0]])
    return index


# ==== checks used by validate ====

def check(slot_file):
    """[(level, message)] for the box rules; empty list when the boxes are consistent."""
    problems = []
    try:
        rows = item_rows(slot_file = slot_file)
        used = _used_count(rows = rows, empty = lambda row: row[2] == 0)
        ids = [row[1] for row in rows[:used]]
        if len(set(ids)) != len(ids):
            problems.append(("error", "item box: an id appears twice"))
        if any(row[1] != ITEM_EMPTY_ID for row in rows[used:]):
            problems.append(("error", "item box: an empty entry carries an id (the game writes I_Unclassified_None)"))
    except BoxError as error:
        problems.append(("error", f"item box: {error}"))
    try:
        rows = deco_rows(slot_file = slot_file)
        used = _used_count(rows = rows, empty = lambda row: row[1] == 0)
        ids = [row[1] for row in rows[:used]]
        if len(set(ids)) != len(ids):
            problems.append(("error", "decoration box: an id appears twice"))
        if any(row[2] != 0 for row in rows[used:]):
            problems.append(("error", "decoration box: an empty entry has a count"))
    except BoxError as error:
        problems.append(("error", f"decoration box: {error}"))
    try:
        problems += _check_links(
            slot_file = slot_file,
            rows = equip_rows(slot_file = slot_file),
        )
    except BoxError as error:
        problems.append(("error", f"equipment box: {error}"))
    return problems


def _check_links(slot_file, rows):
    problems = []
    for label, leaf in equip_links(slot_file = slot_file):
        value = tree.leaf_value(leaf = leaf)
        if value == LINK_NONE:
            continue
        if not 0 <= value < len(rows) or _is_empty(row = rows[value]):
            problems.append(("error", f"{label} = {value}: not a used equipment entry"))
            continue
        expected = _expected_type(label = label)
        if expected is not None and rows[value][1] != expected:
            problems.append(("error", f"{label} -> entry {value} has type {rows[value][1]}, expected {expected}"))
    return problems


def _expected_type(label):
    if label.startswith("weapon "):
        return TYPE_WEAPON
    return LINK_TYPES[int(label.rsplit("[", 1)[1].rstrip("]"))]
