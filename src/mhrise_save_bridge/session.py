"""Editing session for the GUI: no Qt here, so it can be tested headless.

A session holds one character slot (plus data00-1.bin) of one save folder. Every edit is applied to an
in-memory working copy through the same library functions the CLI uses (edit, boxes, talismans); nothing
reaches the disk until save(). The staged edits are kept as a replayable list, so a refused or failed edit
can never leave a half-changed working copy: the session reloads from disk and replays the good ones.
"""

import hashlib
import re
import shutil

from dataclasses import dataclass, field
from pathlib import Path

from mhrise_save_bridge import (
    augment,
    boxes,
    edit,
    ops,
    safety,
    steam,
    talismans,
    validate,
)
from mhrise_save_bridge.gamedata import cache
from mhrise_save_bridge.savefile import SaveFile
from mhrise_save_bridge.targets import TARGETS

HUNTER_FIELDS = (
    "name",
    "zenny",
    "village-points",
    "hr",
    "hr-points",
    "mr",
    "mr-points",
    "playtime",
    "ar",
    "charaedit-used",
)
LOAD_INFO = "snow.LoadInfoData._HunterArray[{i}]"


class SessionError(Exception):
    """An action was refused; the message says why (shown to the user as is)."""


@dataclass
class SlotInfo:
    slot: int
    name: str
    hr: int
    mr: int


@dataclass
class SaveResult:
    backup: Path
    changed: list
    problems: list


@dataclass
class _Staged:
    label: str
    run: object


@dataclass
class EditSession:
    directory: Path
    slot: int
    steam_id64: int
    edit_live: bool = False
    slot_file: SaveFile = None
    system_file: SaveFile = None
    staged: list = field(default_factory = list)
    last_backup: Path = None
    last_written: dict = field(default_factory = dict)
    _baseline: dict = field(default_factory = dict)
    _on_disk: dict = field(default_factory = dict)
    _shapes: dict = field(default_factory = dict)
    _counter: int = 0
    _base_errors: set = field(default_factory = set)

    # ---- opening ----

    @classmethod
    def open(cls, directory, slot, steam_id64, edit_live = False):
        session = cls(
            directory = Path(directory),
            slot = slot,
            steam_id64 = steam_id64,
            edit_live = edit_live,
        )
        session.reload()
        return session

    def reload(self):
        """Drop every staged edit and read the files again from disk."""
        try:
            self.slot_file, self.system_file = ops.load_pair(
                directory = self.directory,
                slot = self.slot,
                steam_id64 = self.steam_id64,
            )
        except (ops.OpsError, OSError, ValueError) as error:
            raise SessionError(str(error)) from error
        except Exception as error:  # container/stream errors: wrong SteamID shows up as a bad checksum
            raise SessionError(f"cannot read the save: {error}") from error
        self.staged = []
        self._on_disk = {save.path.name: hashlib.sha256(save.path.read_bytes()).hexdigest() for save in self._files()}
        self._baseline = {save.path.name: edit.flat(entries = save.entries) for save in self._files()}
        self._shapes = {save.path.name: edit.shape(entries = save.entries) for save in self._files()}
        self._base_errors = self._error_messages(
            slot_file = self.slot_file,
            system_file = self.system_file,
        )

    def _error_messages(self, slot_file, system_file):
        """Error-level findings of the validator + box rules (a save that already had some must still be savable)."""
        found = {
            finding.message for finding in validate.validate(
                slot_file = slot_file,
                system_file = system_file,
                slot = self.slot,
            ) if finding.level == "error"
        }
        return found

    def _files(self):
        return [save for save in (self.slot_file, self.system_file) if save is not None]

    # ---- state shown in the banner ----

    @property
    def is_live(self):
        return safety.is_live(directory = self.directory)

    @property
    def read_only(self):
        return self.is_live and not self.edit_live

    @property
    def dirty(self):
        return bool(self.staged)

    def banner(self):
        """(text, level) with level in 'live' (red), 'live-edit', 'copy'."""
        where = f"{self.slot_file.path.name} (slot {self.slot}) in {self.directory}"
        if self.read_only:
            return f"LIVE Steam save, READ-ONLY: {where}", "live"
        if self.is_live:
            return f"LIVE Steam save, EDITING ENABLED: {where}", "live-edit"
        return f"Copy (safe to edit): {where}", "copy"

    def blockers(self):
        """Running Steam / game processes (strings)."""
        return steam.running_blockers()

    def write_block_reason(self):
        """Why a write is refused right now, or None."""
        if self.read_only:
            return "this is the live Steam save and 'edit live' is off"
        blockers = self.blockers()
        if self.is_live and blockers:
            return f"close Steam and the game first (still running: {', '.join(blockers)})"
        if "monsterhunterrise" in blockers:
            return "Monster Hunter Rise is running: close the game first"
        return None

    def warnings(self):
        """Non-blocking notes (a copy is safe while Steam runs, but Steam Cloud may sync a live folder only)."""
        blockers = self.blockers()
        if blockers and not self.is_live:
            return [f"running now: {', '.join(blockers)}"]
        return []

    # ---- staging ----

    def _stage(self, label, run):
        if self.read_only:
            raise SessionError("read-only: tick 'edit live' to change the live Steam save")
        try:
            run(self)
        except (edit.EditError, boxes.BoxError, talismans.TalismanError, augment.AugmentError, SessionError) as error:
            self._replay()
            raise SessionError(str(error)) from error
        except Exception:
            self._replay()
            raise
        self.staged.append(_Staged(
            label = label,
            run = run,
        ))

    def _replay(self):
        """Rebuild the working copy: reload + run the staged edits again."""
        staged = self.staged
        self.reload()
        for item in staged:
            item.run(self)
        self.staged = staged

    def discard(self):
        self.reload()

    def undo_last_edit(self):
        """Remove the newest staged edit (before saving)."""
        if self.staged:
            self.staged.pop()
            self._replay()

    # ---- hunter ----

    def hunter_value(self, name):
        return edit.current_value(
            slot_file = self.slot_file,
            target = TARGETS[name],
            system_file = self.system_file,
        )

    def hunter_values(self):
        return {name: self.hunter_value(name = name) for name in HUNTER_FIELDS}

    def set_hunter(self, name, text):
        target = TARGETS[name]
        try:
            value = edit.parse_value(
                target = target,
                text = text,
            )
        except edit.EditError as error:
            raise SessionError(str(error)) from error
        if value == self.hunter_value(name = name):
            return

        def run(session):
            if session.system_file is None:
                raise SessionError("data00-1.bin is missing: the duplicate copies cannot all be updated")
            edit.set_target(
                slot_file = session.slot_file,
                system_file = session.system_file,
                slot = session.slot,
                target = target,
                value = value,
            )

        self._stage(
            label = f"{name}: {self.hunter_value(name = name)} -> {value} (every copy)",
            run = run,
        )

    # ---- item box ----

    def item_table(self):
        """{id: name}: the game's own names when the cache has them, else the enum name (first wins on a shared id)."""
        table = {}
        for name, value in edit.item_names().items():
            table.setdefault(value, name)
        names = cache.current()
        for item_id in list(table):
            game = names.item(item_id)
            if game:
                table[item_id] = game
        return table

    def item_icon(self, item_id):
        """(PNG path or None, colour index or None) of the item's glyph from the cache."""
        return cache.current().item_icon(item_id)

    def deco_icon(self, deco_id):
        """(PNG path or None, RGB or None) of a decoration glyph from the cache."""
        return cache.current().deco_icon(deco_id)

    def gear_icon(self, gear_id):
        """(PNG path or None, RGB or None) of a weapon / armor piece / talisman id (grey glyph + rarity colour)."""
        return cache.current().gear_icon(gear_id)

    def equipment_icons(self):
        """{box index: (PNG path or None, RGB or None)} for every used equipment entry."""
        return {
            index: cache.current().gear_icon(id_val)
            for index, id_type, id_val in boxes.equip_rows(slot_file = self.slot_file)
            if id_type != 0 or id_val != 0
        }

    def addable_decorations(self):
        """[(id, name)] of decorations the game names (empty without a cache), sorted by name; box rules still apply."""
        low, high = boxes.DECO_ID_RANGE
        known = boxes.known_deco_ids(slot_file = self.slot_file)
        have = {row[1] for row in self.decorations()}
        names = cache.current().data.get("decorations", {})
        return sorted(
            ((int(key), name) for key, name in names.items()
             if int(key) not in have and (low <= int(key) <= high or int(key) in known)),
            key = lambda pair: pair[1],
        )

    def decoration_name(self, deco_id):
        return cache.current().decoration(deco_id) or f"Decoration #{deco_id}"

    def items(self):
        """[(box index, id, name, count)] of the used entries."""
        table = self.item_table()
        return [
            (index, item_id, table.get(item_id, f"item #{item_id}"), count)
            for index, item_id, count in boxes.item_rows(slot_file = self.slot_file)
            if count > 0
        ]

    def addable_items(self):
        """[(id, name)] of table items not yet in the box, sorted by name."""
        have = {row[1] for row in self.items()}
        return sorted(
            (
                (item_id, name)
                for item_id, name in self.item_table().items()
                if item_id not in have and item_id != boxes.ITEM_EMPTY_ID
            ),
            key = lambda pair: pair[1],
        )

    def set_item_count(self, item_id, count):
        name = self.item_table().get(item_id, f"item #{item_id}")
        self._stage(
            label = f"item {name}: count -> {count}",
            run = lambda session: edit.set_item_count(
                slot_file = session.slot_file,
                item_id = item_id,
                count = count,
            ),
        )

    def add_item(self, item_id, count):
        name = self.item_table().get(item_id, f"item #{item_id}")
        self._stage(
            label = f"item {name}: add x{count}",
            run = lambda session: boxes.item_add(
                slot_file = session.slot_file,
                item_id = item_id,
                count = count,
            ),
        )

    def remove_item(self, item_id):
        name = self.item_table().get(item_id, f"item #{item_id}")
        self._stage(
            label = f"item {name}: remove from the box",
            run = lambda session: boxes.item_remove(
                slot_file = session.slot_file,
                item_id = item_id,
            ),
        )

    # ---- decorations ----

    def decorations(self):
        """[(box index, id, count)] of the used entries."""
        return [row for row in boxes.deco_rows(slot_file = self.slot_file) if row[1]]

    def set_deco_count(self, deco_id, count):
        self._stage(
            label = f"{self.decoration_name(deco_id = deco_id)}: count -> {count}",
            run = lambda session: boxes.deco_set_count(
                slot_file = session.slot_file,
                deco_id = deco_id,
                count = count,
            ),
        )

    def add_deco(self, deco_id, count):
        self._stage(
            label = f"{self.decoration_name(deco_id = deco_id)}: add x{count}",
            run = lambda session: boxes.deco_add(
                slot_file = session.slot_file,
                deco_id = deco_id,
                count = count,
            ),
        )

    def remove_deco(self, deco_id):
        self._stage(
            label = f"{self.decoration_name(deco_id = deco_id)}: remove from the box",
            run = lambda session: boxes.deco_remove(
                slot_file = session.slot_file,
                deco_id = deco_id,
            ),
        )

    # ---- equipment (read-only) ----

    def equipment(self):
        """[(index, kind text)] of every used equipment entry (charms are described in full)."""
        rows = []
        for index, id_type, id_val in boxes.equip_rows(slot_file = self.slot_file):
            if id_type == 0 and id_val == 0:
                continue
            rows.append((
                index,
                boxes.describe(
                    id_type = id_type,
                    id_val = id_val,
                ),
                self.augment_summary(index = index) if id_type in (boxes.TYPE_WEAPON, boxes.TYPE_ARMOR) else "",
            ))
        return rows

    # ---- augmentation (Qurious Crafting) + Rampage ----

    def augment_state(self, index):
        return augment.read(slot_file = self.slot_file, index = index)

    def augment_summary(self, index):
        """Short text for the equipment table: '' for plain gear."""
        try:
            state = augment.read(slot_file = self.slot_file, index = index)
        except augment.AugmentError:
            return ""
        parts = []
        if state["rows"]:
            parts.append(f"{len(state['rows'])} augment rows")
        if not state["armor"] and state["rampage_skill"]:
            parts.append(f"Rampage skill {state['rampage_skill']}")
        if not state["armor"] and state["rampage_deco"] not in (0, 0x100000):
            parts.append("Rampage deco")
        return ", ".join(parts)

    def set_augment(self, index, rows, rampage_skill = None, rampage_deco = None):
        def run(session):
            augment.set_rows(
                slot_file = session.slot_file,
                index = index,
                rows = rows,
            )
            if rampage_skill is not None or rampage_deco is not None:
                augment.set_rampage(
                    slot_file = session.slot_file,
                    index = index,
                    skill = rampage_skill,
                    deco = rampage_deco,
                )
        self._stage(
            label = f"augmentation {index}: edit",
            run = run,
        )

    # ---- charms ----

    def charms(self):
        """[(entry index, charm dict, problems)]"""
        return [
            (
                index,
                charm,
                talismans.problems(charm = charm),
            )
            for index, charm in talismans.rows(slot_file = self.slot_file)
        ]

    def add_charm(self, charm):
        self._stage(
            label = f"charm add: {talismans.describe(charm = charm)}",
            run = lambda session: talismans.add_charm(
                slot_file = session.slot_file,
                charm = charm,
            ),
        )

    def set_charm(self, index, changes):
        self._stage(
            label = f"charm {index}: edit",
            run = lambda session: talismans.set_charm(
                slot_file = session.slot_file,
                index = index,
                changes = changes,
            ),
        )

    def remove_charm(self, index):
        self._stage(
            label = f"charm {index}: remove",
            run = lambda session: talismans.remove_charm(
                slot_file = session.slot_file,
                index = index,
            ),
        )

    # ---- preview ----

    def changed_files(self):
        """Names of the files whose values differ from what was read from disk."""
        return sorted(
            save.path.name for save in self._files()
            if edit.flat(entries = save.entries) != self._baseline[save.path.name]
        )

    def raw_changes(self):
        """[(file, path pattern, old, new, copies)] grouped by field ([n] collapsed)."""
        groups = {}
        for save in self._files():
            before = self._baseline[save.path.name]
            now = edit.flat(entries = save.entries)
            for path, value in now.items():
                if before.get(path) != value:
                    key = (
                        save.path.name,
                        re.sub(r"\[\d+\]", "[]", path),
                    )
                    groups.setdefault(key, []).append((before.get(path), value))
        return [
            (file, pattern, members[0][0], members[0][1], len(members))
            for (file, pattern), members in groups.items()
        ]

    def preview(self):
        """(readable edits, raw grouped changes, files that would be written)"""
        return [item.label for item in self.staged], self.raw_changes(), self.changed_files()

    # ---- saving ----

    def check_before_write(self):
        """Structure unchanged + box rules hold; raises SessionError (nothing written)."""
        for save in self._files():
            if edit.shape(entries = save.entries) != self._shapes[save.path.name]:
                raise SessionError(f"internal check failed: {save.path.name} changed structure; nothing written")
        errors = [
            message for level, message in boxes.check(slot_file = self.slot_file)
            if level == "error" and message not in self._base_errors
        ]
        if errors:
            raise SessionError("box rules broken, nothing written: " + "; ".join(errors))

    def save(self):
        """Write the staged edits: backup, atomic write, re-read, verify + validate. Auto-restores on failure."""
        if not self.staged:
            raise SessionError("nothing to save")
        reason = self.write_block_reason()
        if reason:
            raise SessionError(reason)
        changed = self.changed_files()
        if not changed:
            raise SessionError("the staged edits cancel each other out: nothing to write")
        self.check_before_write()
        stale = [name for name in changed if hashlib.sha256((self.directory / name).read_bytes()).hexdigest() != self._on_disk.get(name)]
        if stale:
            raise SessionError(
                f"{', '.join(stale)} changed on disk since it was opened (for example by a transfer or the game): "
                "open the save again before editing, nothing was written",
            )
        self._counter += 1
        try:
            backup = ops.write_pair(
                directory = self.directory,
                slot_file = self.slot_file,
                system_file = self.system_file,
                changed = set(changed),
                label = f"gui-{self._counter}",
                force_live = self.edit_live,
            )
        except safety.SafetyError as error:
            raise SessionError(str(error)) from error
        written = {name: (self.directory / name).read_bytes() for name in changed}
        problems = self._verify_written(changed = changed)
        if problems:
            self._restore(
                backup = backup,
                names = changed,
            )
            self.reload()
            raise SessionError("verification after the write FAILED, the backup was put back: " + "; ".join(problems))
        self.last_backup = backup
        self.last_written = written
        self.reload()
        return SaveResult(
            backup = backup,
            changed = changed,
            problems = [],
        )

    def _verify_written(self, changed):
        """Re-read the written files from disk: pack round trip + validator errors. Returns failure texts."""
        problems = []
        slot_file, system_file = ops.load_pair(
            directory = self.directory,
            slot = self.slot,
            steam_id64 = self.steam_id64,
        )
        for save in (slot_file, system_file):
            if save is None or save.path.name not in changed:
                continue
            for name, ok, _ in ops.verify_file(save = save):
                if not ok:
                    problems.append(f"{save.path.name}: {name}")
        problems += sorted(self._error_messages(
            slot_file = slot_file,
            system_file = system_file,
        ) - self._base_errors)
        return problems

    def _restore(self, backup, names):
        for name in names:
            safety.write_atomic(
                path = self.directory / name,
                data = (backup / name).read_bytes(),
            )

    # ---- undo of the last save ----

    def can_undo(self):
        return self.last_backup is not None and self.last_backup.is_dir()

    def undo_last_save(self):
        """Put the files of the last save back from its backup (refused when something else changed them since)."""
        if not self.can_undo():
            raise SessionError("nothing to undo in this session")
        if self.staged:
            raise SessionError("discard or save the staged edits first")
        reason = self.write_block_reason()
        if reason:
            raise SessionError(reason)
        names = sorted(self.last_written)
        for name in names:
            if (self.directory / name).read_bytes() != self.last_written[name]:
                raise SessionError(f"{name} was changed by something else since the save: not overwriting it")
        self._counter += 1
        pre = safety.make_file_backup(
            files = [self.directory / name for name in names],
            label = f"pre-undo-{self._counter}",
        )
        self._restore(
            backup = self.last_backup,
            names = names,
        )
        undone = self.last_backup
        self.last_backup = None
        self.last_written = {}
        self.reload()
        return undone, pre


# ---- finding the folder / slots / SteamID ----

def steam_save_dirs():
    """Every Steam account's Rise save folder on this PC (symlinked Steam roots counted once)."""
    found = []
    for root in steam.steam_roots():
        for path in steam.save_dirs(root = root):
            if path.resolve() not in [other.resolve() for other in found]:
                found.append(path)
    return found


def default_save_dir():
    """The live Steam folder when exactly one account has Rise saves, else None."""
    found = steam_save_dirs()
    return found[0] if len(found) == 1 else None


def guess_steam_id(directory, explicit = None):
    """SteamID64 from the path (userdata/<id>/...), an explicit value, else the one local Steam account."""
    try:
        return ops.resolve_steam_id(
            directory = directory,
            explicit = explicit,
        )
    except ops.OpsError:
        pass
    live = default_save_dir()
    if live is not None:
        return steam.steam_id64_from_dir(save_dir = live)
    raise SessionError("SteamID unknown: type it in the SteamID box (the number of the account folder under Steam's userdata/, e.g. 123456789)")


def list_slots(directory, steam_id64):
    """[SlotInfo] for each data00<N>Slot.bin, named from the data00-1.bin summary."""
    directory = Path(directory)
    system_path = directory / ops.SYSTEM_FILE
    if not system_path.is_file():
        raise SessionError(f"no {ops.SYSTEM_FILE} in {directory}")
    try:
        system = SaveFile.load(
            path = system_path,
            steam_id64 = steam_id64,
        )
    except Exception as error:
        raise SessionError(f"cannot read {ops.SYSTEM_FILE} (wrong SteamID?): {error}") from error
    slots = []
    for path in sorted(directory.glob("data00[0-9]Slot.bin")):
        number = int(path.name[6])
        base = LOAD_INFO.format(i = number - 1)
        try:
            slots.append(SlotInfo(
                slot = number,
                name = edit.leaf_at(
                    entries = system.entries,
                    path = f"{base}._HunterName",
                )[1],
                hr = edit.leaf_at(
                    entries = system.entries,
                    path = f"{base}._HunterRank",
                )[1],
                mr = edit.leaf_at(
                    entries = system.entries,
                    path = f"{base}._MasterRank",
                )[1],
            ))
        except Exception:
            slots.append(SlotInfo(
                slot = number,
                name = "?",
                hr = 0,
                mr = 0,
            ))
    return slots


def make_copy(directory, destination):
    """Copy the save folder's data*.bin files to a new folder (never overwrites)."""
    destination = Path(destination)
    if destination.exists() and any(destination.iterdir()):
        raise SessionError(f"{destination} is not empty")
    destination.mkdir(
        parents = True,
        exist_ok = True,
    )
    for path in Path(directory).glob("data*.bin"):
        shutil.copy2(
            src = path,
            dst = destination / path.name,
        )
    return destination
