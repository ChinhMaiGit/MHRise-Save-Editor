"""High-level operations used by the CLI (and tests): locate files, verify, apply edits, write."""

import copy
import os
import struct

from pathlib import Path

from mhrise_save_bridge import (
    container,
    edit,
    names,
    safety,
    steam,
    stream,
    tree,
    validate,
)
from mhrise_save_bridge.savefile import SaveFile

SYSTEM_FILE = "data00-1.bin"


class OpsError(Exception):
    """Bad arguments or an unreadable save folder."""


def resolve_steam_id(directory, explicit):
    """Explicit flag/env first, else the userdata/<id>/ folder name above the save folder."""
    text = explicit or os.environ.get("MHRISE_STEAM_ID")
    if text:
        return steam.parse_steam_id(text = text)
    found = steam.steam_id64_from_dir(save_dir = directory)
    if found is None:
        raise OpsError("SteamID64 unknown: pass --steam-id (or set MHRISE_STEAM_ID); not read from a copy's path")
    return found


def load_pair(directory, slot, steam_id64):
    directory = Path(directory)
    slot_path = directory / edit.slot_file_name(slot = slot)
    if not slot_path.is_file():
        raise OpsError(f"no {slot_path.name} in {directory}")
    system_path = directory / SYSTEM_FILE
    system = SaveFile.load(
        path = system_path,
        steam_id64 = steam_id64,
    ) if system_path.is_file() else None
    return (
        SaveFile.load(
            path = slot_path,
            steam_id64 = steam_id64,
        ),
        system,
    )


def verify_file(save):
    """decrypt -> parse -> encode -> pack -> decrypt: returns a list of (check, ok, detail)."""
    results = []
    results.append((
        "outer hash + SHA3 blocks of the original",
        save.opened.hashes_ok,
        "",
    ))
    payload = save.encode()
    reparsed = stream.parse(
        data = payload,
        origin = save.opened.origin,
    )
    results.append((
        "parse(encode(x)) has the same shape and values",
        edit.shape(entries = reparsed) == edit.shape(entries = save.entries) and edit.flat(entries = reparsed) == edit.flat(entries = save.entries),
        "",
    ))
    original = save.opened.payload
    differing = [index for index, (a, b) in enumerate(zip(original, payload)) if a != b]
    results.append((
        "re-encoded payload equals the original, padding aside",
        len(original) == len(payload) and all(payload[index] == 0 for index in differing),
        f"{len(differing)} padding bytes differ: the game leaves them uninitialised, we write zero",
    ))
    packed = save.pack()
    again = container.open_save(
        data = packed,
        steam_id64 = save.steam_id64,
    )
    results.append((
        "pack: outer hash ok",
        container.citrus.outer_hash_ok(data = packed),
        "",
    ))
    results.append((
        "pack: every SHA3 block ok",
        again.hashes_ok,
        "",
    ))
    results.append((
        "decrypt(pack(x)) == x",
        again.payload == payload,
        "",
    ))
    return results


def write_pair(directory, slot_file, system_file, changed, label, force_live):
    """Pack + backup + atomically write the changed files; re-reads them afterwards."""
    directory = Path(directory)
    safety.check_writable(
        directory = directory,
        force_live = force_live,
    )
    files = [save for save in (slot_file, system_file) if save is not None and save.path.name in changed]
    packed = {save.path: save.pack() for save in files}
    backup = safety.make_file_backup(
        files = [save.path for save in files],
        label = label,
    )
    for path, data in packed.items():
        safety.write_atomic(
            path = path,
            data = data,
        )
    for save in files:
        SaveFile.load(
            path = save.path,
            steam_id64 = save.steam_id64,
        )
    return backup


LABEL_PATH = "via.storage.saveService.SaveFileDetail.bc922b61"  # slot label, zero-based ("character slot N-1")
NUMBER_PATH = "via.storage.saveService.SaveFileDetail.27945a5a"  # slot number inside the file, one-based
LABEL_TEXT = "キャラスロット{index}"
HUNTER_ARRAY = "snow.LoadInfoData._HunterArray"


def _hunter_array(system):
    class_hash = names.resolve_class(text = "snow.LoadInfoData")
    found = [cls for _, cls in system.entries if cls[0] == class_hash]
    if len(found) != 1:
        raise OpsError("data00-1.bin has no LoadInfoData summary")
    fields = [
        field for field in found[0][1]
        if names.field_name(
            class_hash = class_hash,
            field_hash = field[0],
        ) == "_HunterArray"
    ]
    if len(fields) != 1:
        raise OpsError("LoadInfoData has no _HunterArray")
    return fields[0][2]["vals"]


def _leaf_count(cls):
    """An unused slot's summary entry holds far fewer values than a used one (65 vs ~278 on real saves)."""
    return sum(1 for _ in tree.walk_class(
        cls = cls,
        class_hash_hint = None,
        prefix = "x",
    ))


def copy_slot(directory, source, target, steam_id64, force_live, dry_run = False):
    """Make character slot `target` (a free slot) from slot `source`, incl. the data00-1 summary entry.

    Returns the backup folder (None on a dry run). The new file has no earlier version to back up:
    undo = delete data00<target>Slot.bin and restore data00-1.bin from the backup.
    """
    directory = Path(directory)
    if source == target:
        raise OpsError("source and target slot must differ")
    target_path = directory / edit.slot_file_name(slot = target)
    if target_path.exists():
        raise OpsError(f"{target_path.name} already exists: refusing to overwrite a character")
    slot_file, system = load_pair(
        directory = directory,
        slot = source,
        steam_id64 = steam_id64,
    )
    if system is None:
        raise OpsError("data00-1.bin is missing")
    hunters = _hunter_array(system = system)
    if not 1 <= target <= len(hunters):
        raise OpsError(f"data00-1 has only {len(hunters)} slot summaries")
    if _leaf_count(cls = hunters[target - 1]) >= _leaf_count(cls = hunters[source - 1]):
        raise OpsError(f"summary entry {target} of data00-1 does not look empty: slot {target} may be in use")
    new = SaveFile(
        path = target_path,
        steam_id64 = steam_id64,
        opened = slot_file.opened,
        entries = copy.deepcopy(slot_file.entries),
    )
    tree.set_leaf(
        leaf = tree.find_leaf(
            entries = new.entries,
            path = LABEL_PATH,
        ),
        value = LABEL_TEXT.format(index = target - 1),
    )
    tree.find_leaf(
        entries = new.entries,
        path = NUMBER_PATH,
    ).set_raw(data = struct.pack("<I", target))
    hunters[target - 1] = copy.deepcopy(hunters[source - 1])
    tree.set_leaf(
        leaf = tree.find_leaf(
            entries = system.entries,
            path = f"{HUNTER_ARRAY}[{target - 1}]._UseIndex",
        ),
        value = target - 1,
    )
    if dry_run:
        return None
    safety.check_writable(
        directory = directory,
        force_live = force_live,
    )
    packed = {
        new.path: new.pack(),
        system.path: system.pack(),
    }
    backup = safety.make_file_backup(
        files = [system.path],
        label = f"copy-slot-{source}-to-{target}",
    )
    for path, data in packed.items():
        safety.write_atomic(
            path = path,
            data = data,
        )
    for save in (new, system):
        SaveFile.load(
            path = save.path,
            steam_id64 = steam_id64,
        )
    return backup
