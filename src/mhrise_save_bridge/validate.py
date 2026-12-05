"""Validity checks: fixed array lengths, shape vs a reference, duplicate-copy agreement."""

import re

from dataclasses import dataclass

from mhrise_save_bridge import (
    boxes,
    edit,
    tree,
)
from mhrise_save_bridge.targets import TARGETS

# Fixed array lengths (REPORT sec. 4); keys are path prefixes without the trailing [index].
FIXED_LENGTHS = {
    "snow.data.DataManager.SaveDataParent._Data1._ItemBox._InventoryList": 1800,
    "snow.data.DataManager.SaveDataParent._Data1._EquipBox._WeaponArmorInventoryList": 5000,
    "snow.data.DataManager.SaveDataParent._Data1._PlDecoBoxInventoryDataList": 300,
}


@dataclass
class Finding:
    level: str  # "error" | "warn"
    message: str


def array_lengths(entries):
    lengths = {}
    for path, _ in tree.walk(entries = entries):
        match = re.match(r"^(.*)\[(\d+)\](?:\..*)?$", path)
        if match:
            prefix = match.group(1)
            lengths[prefix] = max(lengths.get(prefix, 0), int(match.group(2)) + 1)
    return lengths


def check_lengths(slot_file):
    findings = []
    lengths = array_lengths(entries = slot_file.entries)
    for prefix, expected in FIXED_LENGTHS.items():
        got = lengths.get(prefix)
        if got is not None and got != expected:
            findings.append(Finding(
                level = "error",
                message = f"{prefix}: length {got}, expected {expected}",
            ))
        if got is None:
            findings.append(Finding(
                level = "warn",
                message = f"{prefix}: not found",
            ))
    return findings


def check_shape(entries, reference_entries, label):
    if edit.shape(entries = entries) == edit.shape(entries = reference_entries):
        return []
    return [Finding(
        level = "error",
        message = f"{label}: field lists / array lengths differ from the reference",
    )]


def check_copies(slot_file, system_file, slot):
    """Every copy of each logical value must agree (stale copies are warnings: the game re-syncs them)."""
    findings = []
    for target in TARGETS.values():
        values = {}
        for path in target.slot:
            values[path] = edit.leaf_at(
                entries = slot_file.entries,
                path = path,
            )[1]
        if system_file is not None:
            for path in target.system:
                real = path.format(i = slot - 1)
                values[real] = edit.leaf_at(
                    entries = system_file.entries,
                    path = real,
                )[1]
        if len(set(values.values())) > 1:
            findings.append(Finding(
                level = "warn",
                message = f"{target.name}: {len(set(values.values()))} different values across {len(values)} copies",
            ))
    return findings


def check_ids(slot_file, system_file, slot):
    """Slot GUID link: summary entry in data00-1 vs the slot's system class."""
    findings = []
    if system_file is None:
        return findings
    hunter = edit.leaf_at(
        entries = slot_file.entries,
        path = "snow.HunterRecordManager.HunterReocrdSaveData.HunterUniqueID",
    )[0].raw()
    card = edit.leaf_at(
        entries = slot_file.entries,
        path = "snow.GuildCardManager.GuildCardSaveData.MyData.GuildCardID",
    )[0].raw()
    if hunter != card:
        findings.append(Finding(
            level = "error",
            message = "HunterUniqueID != GuildCardID",
        ))
    summary = edit.leaf_at(
        entries = system_file.entries,
        path = f"snow.LoadInfoData._HunterArray[{slot - 1}]._CharaConsistencyId",
    )[0].raw()
    own = None
    for path, leaf in tree.walk(entries = slot_file.entries):
        if path.endswith("SystemSaveData._CharaConsistencyId"):
            own = leaf.raw()
    if own is not None and own != summary:
        findings.append(Finding(
            level = "error",
            message = "CharaConsistencyId differs between the slot file and data00-1",
        ))
    return findings


def validate(slot_file, system_file, slot, reference_slot = None, reference_system = None):
    findings = check_lengths(slot_file = slot_file)
    findings += check_copies(
        slot_file = slot_file,
        system_file = system_file,
        slot = slot,
    )
    findings += check_ids(
        slot_file = slot_file,
        system_file = system_file,
        slot = slot,
    )
    findings += [
        Finding(
            level = level,
            message = message,
        )
        for level, message in boxes.check(slot_file = slot_file)
    ]
    if reference_slot is not None:
        findings += check_shape(entries = slot_file.entries, reference_entries = reference_slot.entries, label = slot_file.path.name)
    if reference_system is not None and system_file is not None:
        findings += check_shape(entries = system_file.entries, reference_entries = reference_system.entries, label = system_file.path.name)
    return findings
