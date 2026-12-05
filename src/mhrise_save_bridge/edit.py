"""Edit, inspect and compare saves: scalar targets, existing item counts, shape/consistency checks."""

import json
import re

from dataclasses import dataclass
from importlib import resources

from mhrise_save_bridge import tree
from mhrise_save_bridge.targets import (
    TARGETS,
    Target,
)

ITEM_LIST = "snow.data.DataManager.SaveDataParent._Data1._ItemBox._InventoryList"
ITEM_MAX = 9999


class EditError(Exception):
    """The requested edit is not valid."""


@dataclass
class Change:
    file: str
    path: str
    old: object
    new: object


def slot_file_name(slot):
    return f"data00{slot}Slot.bin"


def leaf_at(
    entries,
    path,
):
    leaf = tree.find_leaf(
        entries = entries,
        path = path,
    )
    return leaf, tree.leaf_value(leaf = leaf)


def current_value(slot_file, target, system_file = None):
    if target.source_system:
        if system_file is None:
            raise EditError(f"{target.name} lives in data00-1.bin, which is missing")
        return leaf_at(
            entries = system_file.entries,
            path = target.source_system,
        )[1]
    return leaf_at(
        entries = slot_file.entries,
        path = target.source,
    )[1]


def derive(rule, value):
    """Values that follow from the new value (rules need the game-data cache)."""
    if rule == "ar-points":
        from mhrise_save_bridge.gamedata import cache

        table = cache.current().research
        if table is None:
            raise EditError("the AR point table is not in the game-data cache: run build-cache first (it needs your own game files)")
        try:
            return table.points_at(value)
        except ValueError as error:
            raise EditError(str(error)) from error
    raise EditError(f"unknown rule {rule}")


def parse_value(target, text):
    if target.kind == "string":
        if not 1 <= len(text) <= 31:
            raise EditError("name must be 1..31 characters")
        return text
    try:
        value = int(text) if target.kind == "int" else float(text)
    except ValueError as error:
        raise EditError(f"{target.name}: {text!r} is not a number") from error
    if target.low is not None and not target.low <= value <= target.high:
        raise EditError(f"{target.name}: {value} outside {target.low}..{target.high}")
    return value


def set_target(slot_file, system_file, slot, target, value):
    """Write `value` into every copy; returns the list of Change. Nothing is saved to disk."""
    old = current_value(
        slot_file = slot_file,
        target = target,
        system_file = system_file,
    )
    for path in target.requires:
        if not leaf_at(
            entries = slot_file.entries,
            path = path,
        )[1]:
            raise EditError(f"{target.name}: this character has not unlocked it ({path.rsplit('.', 1)[1]} is False); the game would not show the value")
    if target.system and system_file is None:
        raise EditError("data00-1.bin is missing: the duplicate copies cannot all be updated")
    derived = [(paths, derive(rule = rule, value = value)) for paths, rule in target.derived]
    changes = []
    index = slot - 1
    jobs = [(slot_file, path) for path in target.slot]
    jobs += [(system_file, path.format(i = index)) for path in target.system]
    for paths, derived_value in derived:
        jobs += [(slot_file, path, derived_value) for path in paths]
    jobs = [job if len(job) == 3 else (*job, value) for job in jobs]
    for save, path, new in jobs:
        leaf, before = leaf_at(
            entries = save.entries,
            path = path,
        )
        tree.set_leaf(
            leaf = leaf,
            value = new,
        )
        changes.append(Change(
            file = save.path.name,
            path = path,
            old = before,
            new = new,
        ))
    for pattern in target.slot_match_old:
        regex = re.compile(pattern)
        for path, leaf in list(tree.walk(entries = slot_file.entries)):
            if regex.match(path) and tree.leaf_value(leaf = leaf) == old:
                tree.set_leaf(
                    leaf = leaf,
                    value = value,
                )
                changes.append(Change(
                    file = slot_file.path.name,
                    path = path,
                    old = old,
                    new = value,
                ))
    return changes


def item_names():
    text = resources.files("mhrise_save_bridge").joinpath("data/item_names.json").read_text(encoding = "utf-8")
    return {name: value for name, value in json.loads(text).items()}


def resolve_item(text):
    """Item id from a number or an enum name like I_Normal_0006."""
    if text.isdigit():
        return int(text)
    table = item_names()
    if text in table:
        return table[text]
    raise EditError(f"unknown item {text!r} (use the numeric id or an I_... enum name)")


def _current_count(slot_file, path):
    return leaf_at(
        entries = slot_file.entries,
        path = path,
    )[1]


def set_item_count(slot_file, item_id, count):
    """Set the count of an item that is ALREADY in the item box (never adds slots)."""
    if not 1 <= count <= ITEM_MAX:
        raise EditError(f"count must be 1..{ITEM_MAX} (the game never leaves an id with count 0: use --remove)")
    matches = []
    for path, leaf in tree.walk(entries = slot_file.entries):
        if path.startswith(ITEM_LIST) and path.endswith("._ItemCount._Id"):
            if tree.leaf_value(leaf = leaf) == item_id:
                matches.append(path.rsplit(".", 1)[0] + "._Num")
    # an empty box slot keeps a valid id with count 0: editing it would ADD an item (not allowed)
    matches = [path for path in matches if _current_count(slot_file = slot_file, path = path) > 0]
    if len(matches) != 1:
        raise EditError(f"item {item_id}: found in {len(matches)} non-empty item box slots (need exactly 1; only items already in the box can be edited)")
    leaf, before = leaf_at(
        entries = slot_file.entries,
        path = matches[0],
    )
    tree.set_leaf(
        leaf = leaf,
        value = count,
    )
    return Change(
        file = slot_file.path.name,
        path = matches[0],
        old = before,
        new = count,
    )


def read_items(slot_file):
    """{item_id: count} for the item box slots with a non-zero count."""
    ids = {}
    counts = {}
    for path, leaf in tree.walk(entries = slot_file.entries):
        if not path.startswith(ITEM_LIST):
            continue
        if path.endswith("._ItemCount._Id"):
            ids[path.rsplit(".", 2)[0]] = tree.leaf_value(leaf = leaf)
        elif path.endswith("._ItemCount._Num"):
            counts[path.rsplit(".", 2)[0]] = tree.leaf_value(leaf = leaf)
    return {ids[key]: counts[key] for key in ids if counts.get(key)}


def flat(entries):
    """{path: value} of the whole stream (dict order = stream order)."""
    return {path: tree.leaf_value(leaf = leaf) for path, leaf in tree.walk(entries = entries)}


def diff(entries_a, entries_b):
    """[(path, a, b)] for every path whose value differs or that exists on one side only."""
    a = flat(entries = entries_a)
    b = flat(entries = entries_b)
    result = []
    for path in a:
        if path not in b:
            result.append((path, a[path], None))
        elif a[path] != b[path]:
            result.append((path, a[path], b[path]))
    result.extend((path, None, b[path]) for path in b if path not in a)
    return result


def shape(entries):
    """Structure signature: field hashes + types + array lengths, no values."""
    def of_class(cls):
        return (cls[0], tuple(of_field(field = field) for field in cls[1]))

    def of_field(field):
        value = field[2]
        if field[1] == 0x11:
            return (field[0], field[1], of_class(cls = value))
        if field[1] == -1:
            return (field[0], field[1], of_array(array = value))
        return (field[0], field[1], value[0] if isinstance(value, tuple) else None)

    def of_array(array):
        if array["at"] == 1:
            members = tuple(of_class(cls = item) for item in array["vals"])
        elif array["mt"] == -1:
            members = tuple(of_array(array = item) for item in array["vals"])
        else:
            members = len(array["vals"])
        return (array["mt"], array["ms"], array["at"], members)

    return [(native, of_class(cls = cls)) for native, cls in entries]
