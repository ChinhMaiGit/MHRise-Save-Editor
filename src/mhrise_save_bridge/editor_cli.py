"""Editor commands of the command line: dump, get, set, items, decos, equip, augment, talismans, diff, verify, validate, build-cache."""

import argparse
import json
import re
import sys

from pathlib import Path

from mhrise_save_bridge import (
    augment,
    boxes,
    talismans,
    container,
    edit,
    ops,
    safety,
    steam,
    tree,
    validate,
)
from mhrise_save_bridge.gamedata import (
    build,
    cache,
)
from mhrise_save_bridge.savefile import SaveFile
from mhrise_save_bridge.targets import TARGETS


class CliError(Exception):
    """A user-facing error (printed without a traceback)."""


def add_commands(sub):
    """Register the editor commands on the main parser's subcommand list."""

    def common(p, slot = True):
        p.add_argument(
            "directory",
            help = "folder holding data00-1.bin and data00<N>Slot.bin",
        )
        p.add_argument(
            "--steam-id",
            "--steamid64",
            dest = "steam_id",
            default = argparse.SUPPRESS,
            help = "SteamID64 or account id (also accepted before the command)",
        )
        if slot:
            p.add_argument(
                "--slot",
                type = int,
                default = 1,
                choices = (1, 2, 3),
                help = "character slot (default 1)",
            )

    dump = sub.add_parser("dump", help = "named dump of a slot file (path = value lines)")
    common(dump)
    dump.add_argument(
        "--system",
        action = "store_true",
        help = "dump data00-1.bin instead of the slot file",
    )
    dump.add_argument(
        "--grep",
        help = "only paths matching this regex",
    )
    dump.add_argument(
        "--json",
        action = "store_true",
        help = "flat JSON object instead of text",
    )

    get = sub.add_parser("get", help = "read a target (zenny, hr, ...) or a path")
    common(get)
    get.add_argument("what")

    set_ = sub.add_parser("set", help = "set a target in ALL its copies (or one raw path)")
    common(set_)
    set_.add_argument("what")
    set_.add_argument("value")
    set_.add_argument(
        "--file",
        choices = ("slot", "system"),
        default = "slot",
        help = "for a raw path: which file it lives in",
    )
    set_.add_argument(
        "--dry-run",
        action = "store_true",
    )
    set_.add_argument(
        "--force-live",
        action = "store_true",
    )

    items = sub.add_parser("items", help = "list item box counts, or set the count of an EXISTING item")
    common(items)
    items.add_argument(
        "--set",
        nargs = 2,
        metavar = ("ITEM", "COUNT"),
        help = "ITEM = numeric id or I_... name",
    )
    items.add_argument(
        "--add",
        nargs = 2,
        metavar = ("ITEM", "COUNT"),
        help = "put a NEW item id into the first empty box entry",
    )
    items.add_argument(
        "--remove",
        metavar = "ITEM",
        help = "take an item out of the box (later entries move up)",
    )
    _write_flags(items)

    decos = sub.add_parser("decos", help = "decoration box: list, add, set count, remove")
    common(decos)
    decos.add_argument(
        "--add",
        nargs = 2,
        metavar = ("ID", "COUNT"),
    )
    decos.add_argument(
        "--set",
        nargs = 2,
        metavar = ("ID", "COUNT"),
    )
    decos.add_argument(
        "--remove",
        metavar = "ID",
    )
    _write_flags(decos)

    equip = sub.add_parser("equip", help = "equipment box: readable list, copy a plain weapon/armor, blank an unused entry")
    common(equip)
    equip.add_argument(
        "--clone",
        type = int,
        metavar = "INDEX",
        help = "copy this weapon/armor entry into the first empty entry (decos, lock and insect link reset)",
    )
    equip.add_argument(
        "--remove",
        type = int,
        metavar = "INDEX",
        help = "blank an entry that no pack / equip set points at",
    )
    _write_flags(equip)

    aug = sub.add_parser(
        "augment",
        help = "gear augmentation (Qurious Crafting) and Rampage skill/decoration, validated by your game's rules (needs build-cache)",
    )
    common(aug)
    aug.add_argument(
        "action",
        choices = ("list", "options", "set"),
        help = "list = augmented/Rampage gear with a legality verdict; options = the legal rows for --index; set = replace rows / Rampage data",
    )
    aug.add_argument("--index", type = int, help = "equipment box entry (see 'equip' or 'augment list')")
    aug.add_argument(
        "--row",
        action = "append",
        default = [],
        metavar = "ID[:VALUE_INDEX][@SKILL]",
        help = "set: one augmentation row (repeat; the given rows REPLACE all current ones; see 'augment options')",
    )
    aug.add_argument("--clear", action = "store_true", help = "set: remove all augmentation rows of the entry")
    aug.add_argument("--rampage-skill", type = int, metavar = "ID", help = "set: Rampage skill of a weapon (one of its choices)")
    aug.add_argument("--rampage-deco", type = int, metavar = "ID", help = "set: Rampage decoration id of a weapon (0 = none)")
    aug.add_argument(
        "--allow-invalid",
        action = "store_true",
        help = "write even when the rules refuse (the game may reject the save)",
    )
    _write_flags(aug)

    tal = sub.add_parser("talismans", help = "talismans (charms): list, set, add, remove, with validation against the charm rules")
    common(tal)
    tal.add_argument(
        "action",
        choices = ("list", "set", "add", "remove", "skills", "options"),
        help = (
            "skills = the legal skills and levels (with --rarity: for that rarity, from your game's rules); "
            "options = the legal slot layouts for --rarity --skills --levels"
        ),
    )
    tal.add_argument(
        "--index",
        type = int,
        help = "equipment box entry (see 'talismans list'); for set and remove",
    )
    tal.add_argument(
        "--skills",
        metavar = "ID[,ID]",
        help = "one or two skill ids (set/add); with --levels",
    )
    tal.add_argument(
        "--levels",
        metavar = "N[,N]",
    )
    tal.add_argument(
        "--slots",
        metavar = "3-1-1",
        help = "slot sizes, e.g. 3-1-1, 2, 0 for none",
    )
    tal.add_argument(
        "--rarity",
        type = int,
        metavar = "CODE",
        help = (
            "rarity code: 0-6 = R1-R7, 15/16/17 = Sunbreak Boon/Discipline/Wisdom (needs build-cache; "
            "without it only 6 has rules); default 6 for add"
        ),
    )
    tal.add_argument(
        "--allow-invalid",
        action = "store_true",
        help = "LOUD OVERRIDE: write a charm that breaks the valid-combination rules (the game may flag or drop it)",
    )
    _write_flags(tal)

    copy_ = sub.add_parser("copy-slot", help = "UNRELIABLE: make a spare character slot from an existing one (the game may refuse it; edit an accepted slot in place instead)")
    common(copy_, slot = False)
    copy_.add_argument(
        "--from",
        dest = "source",
        type = int,
        required = True,
        choices = (1, 2, 3),
    )
    copy_.add_argument(
        "--to",
        dest = "target",
        type = int,
        required = True,
        choices = (1, 2, 3),
    )
    _write_flags(copy_)

    diff = sub.add_parser("diff", help = "value differences between two save files")
    diff.add_argument("a")
    diff.add_argument("b")
    diff.add_argument(
        "--limit",
        type = int,
        default = 200,
    )

    verify = sub.add_parser("verify", help = "round trip: decrypt, parse, encode, pack, decrypt")
    common(verify)

    check = sub.add_parser("validate", help = "array lengths, ids, duplicate-copy agreement")
    common(check)
    check.add_argument(
        "--against",
        help = "reference folder with the same slot: field lists and array lengths must match",
    )

    cache_cmd = sub.add_parser(
        "build-cache",
        help = "read item/decoration/equipment names and item icons from your own game folder into a local cache",
    )
    cache_cmd.add_argument(
        "--game",
        help = "Monster Hunter Rise folder (default: the Steam folder is searched)",
    )
    cache_cmd.add_argument(
        "--ree-pak-cli",
        default = "ree-pak-cli",
        help = "path of the ree-pak-cli program (github.com/eigeen/ree-pak-rs), default: found on PATH",
    )
    cache_cmd.add_argument(
        "--cache-dir",
        help = "where to write names.json + icons/ (default: ~/.cache/mhrise-save-bridge)",
    )
    sub.add_parser("cache-info", help = "show whether the names cache exists and how many game entries have a name")


def _write_flags(parser):
    parser.add_argument(
        "--dry-run",
        action = "store_true",
    )
    parser.add_argument(
        "--force-live",
        action = "store_true",
    )


def _pair(args):
    directory = Path(args.directory)
    steam_id64 = ops.resolve_steam_id(
        directory = directory,
        explicit = args.steam_id,
    )
    return directory, ops.load_pair(
        directory = directory,
        slot = args.slot,
        steam_id64 = steam_id64,
    )


def cmd_dump(args):
    directory, (slot_file, system_file) = _pair(args)
    save = system_file if args.system else slot_file
    if save is None:
        raise CliError("no data00-1.bin in that folder")
    pattern = re.compile(args.grep) if args.grep else None
    flat = {
        path: value
        for path, value in edit.flat(entries = save.entries).items()
        if pattern is None or pattern.search(path)
    }
    if args.json:
        json.dump(
            obj = flat,
            fp = sys.stdout,
            ensure_ascii = False,
            indent = 1,
        )
        print()
    else:
        for path, value in flat.items():
            print(f"{path} = {value!r}")


def cmd_get(args):
    directory, (slot_file, system_file) = _pair(args)
    if args.what in TARGETS:
        target = TARGETS[args.what]
        print(f"{target.name}: {edit.current_value(slot_file = slot_file, target = target, system_file = system_file)}")
        copies = [(slot_file, path) for path in target.slot]
        for paths, _ in target.derived:
            copies += [(slot_file, path) for path in paths]
        if system_file is not None:
            copies += [(system_file, path.format(i = args.slot - 1)) for path in target.system]
        for save, path in copies:
            value = edit.leaf_at(
                entries = save.entries,
                path = path,
            )[1]
            print(f"  {save.path.name:16} {path} = {value!r}")
        return
    save = slot_file
    value = edit.leaf_at(
        entries = save.entries,
        path = args.what,
    )[1]
    print(f"{args.what} = {value!r}")


def _show(changes):
    """One line per field pattern ([n] collapsed), with the number of copies."""
    groups = {}
    for change in changes:
        key = (change.file, re.sub(r"\[\d+\]", "[]", change.path))
        groups.setdefault(key, []).append(change)
    for (file, path), members in groups.items():
        first = members[0]
        extra = f"  (x{len(members)})" if len(members) > 1 else ""
        print(f"  {file:16} {path}: {first.old!r} -> {first.new!r}{extra}")


def cmd_set(args):
    directory, (slot_file, system_file) = _pair(args)
    before = [edit.shape(entries = save.entries) for save in (slot_file, system_file) if save]
    if args.what in TARGETS:
        target = TARGETS[args.what]
        value = edit.parse_value(
            target = target,
            text = args.value,
        )
        changes = edit.set_target(
            slot_file = slot_file,
            system_file = system_file,
            slot = args.slot,
            target = target,
            value = value,
        )
    else:
        save = system_file if args.file == "system" else slot_file
        leaf, old = edit.leaf_at(
            entries = save.entries,
            path = args.what,
        )
        text = args.value
        value = text if leaf.is_string() else (float(text) if leaf.type_name in ("F32", "F64") else int(text))
        tree.set_leaf(
            leaf = leaf,
            value = value,
        )
        changes = [edit.Change(
            file = save.path.name,
            path = args.what,
            old = old,
            new = value,
        )]
        print("note: raw path = ONE field; duplicate copies are NOT updated (use a target name)")
    after = [edit.shape(entries = save.entries) for save in (slot_file, system_file) if save]
    if before != after:
        raise CliError("internal check failed: the edit changed the structure; nothing written")
    _show(changes)
    if args.dry_run:
        print("dry run: nothing written")
        return
    backup = ops.write_pair(
        directory = directory,
        slot_file = slot_file,
        system_file = system_file,
        changed = {change.file for change in changes},
        label = "set-" + args.what.split(".")[-1],
        force_live = args.force_live,
    )
    print(f"written; backup of the old files: {backup}")


def _save_slot(args, directory, slot_file, label):
    if args.dry_run:
        print("dry run: nothing written")
        return
    backup = ops.write_pair(
        directory = directory,
        slot_file = slot_file,
        system_file = None,
        changed = {slot_file.path.name},
        label = label,
        force_live = args.force_live,
    )
    print(f"written; backup of the old file: {backup}")


def _checked(slot_file, before):
    """Structure must be unchanged and the box rules must still hold."""
    if edit.shape(entries = slot_file.entries) != before:
        raise CliError("internal check failed: the edit changed the structure; nothing written")
    errors = [message for level, message in boxes.check(slot_file = slot_file) if level == "error"]
    if errors:
        raise CliError("box rules broken after the edit, nothing written: " + "; ".join(errors))


def cmd_items(args):
    directory, (slot_file, _) = _pair(args)
    if not (args.set or args.add or args.remove):
        names = {value: key for key, value in edit.item_names().items()}
        game = cache.current()
        for item_id, count in sorted(edit.read_items(slot_file = slot_file).items()):
            print(f"{item_id}\t{names.get(item_id, '?')}\t{count}" + (f"\t{game.item(item_id) or ''}" if game.available else ""))
        return
    before = edit.shape(entries = slot_file.entries)
    if args.set:
        change = edit.set_item_count(
            slot_file = slot_file,
            item_id = edit.resolve_item(text = args.set[0]),
            count = int(args.set[1]),
        )
        _show([change])
        label = "items"
    elif args.add:
        item_id = edit.resolve_item(text = args.add[0])
        index = boxes.item_add(
            slot_file = slot_file,
            item_id = item_id,
            count = int(args.add[1]),
        )
        print(f"  item {item_id} added at box entry {index}, count {args.add[1]}")
        label = "items-add"
    else:
        item_id = edit.resolve_item(text = args.remove)
        index = boxes.item_remove(
            slot_file = slot_file,
            item_id = item_id,
        )
        print(f"  item {item_id} removed from box entry {index}; later entries moved up")
        label = "items-remove"
    _checked(
        slot_file = slot_file,
        before = before,
    )
    _save_slot(
        args = args,
        directory = directory,
        slot_file = slot_file,
        label = label,
    )


def cmd_decos(args):
    directory, (slot_file, _) = _pair(args)
    if not (args.set or args.add or args.remove):
        for index, deco_id, count in boxes.deco_rows(slot_file = slot_file):
            if deco_id:
                print(f"{index}\t{deco_id}\t{count}")
        return
    before = edit.shape(entries = slot_file.entries)
    if args.add:
        index = boxes.deco_add(
            slot_file = slot_file,
            deco_id = int(args.add[0]),
            count = int(args.add[1]),
        )
        print(f"  decoration {args.add[0]} added at box entry {index}, count {args.add[1]}")
    elif args.set:
        index = boxes.deco_set_count(
            slot_file = slot_file,
            deco_id = int(args.set[0]),
            count = int(args.set[1]),
        )
        print(f"  decoration {args.set[0]} (entry {index}) count -> {args.set[1]}")
    else:
        index = boxes.deco_remove(
            slot_file = slot_file,
            deco_id = int(args.remove),
        )
        print(f"  decoration {args.remove} removed from box entry {index}; later entries moved up")
    _checked(
        slot_file = slot_file,
        before = before,
    )
    _save_slot(
        args = args,
        directory = directory,
        slot_file = slot_file,
        label = "decos",
    )


def cmd_equip(args):
    directory, (slot_file, _) = _pair(args)
    if args.clone is None and args.remove is None:
        for index, id_type, id_val in boxes.equip_rows(slot_file = slot_file):
            if id_type or id_val:
                users = ", ".join(boxes.links_to(slot_file = slot_file, index = index))
                print(f"{index}\ttype {id_type}\t0x{id_val:08x}\t{boxes.describe(id_type = id_type, id_val = id_val)}\t{users}")
        return
    before = edit.shape(entries = slot_file.entries)
    if args.clone is not None:
        index = boxes.equip_clone(
            slot_file = slot_file,
            source = args.clone,
        )
        print(f"  entry {args.clone} copied into box entry {index}")
    else:
        index = boxes.equip_remove(
            slot_file = slot_file,
            index = args.remove,
        )
        print(f"  entry {index} blanked (indexes of other entries unchanged)")
    _checked(
        slot_file = slot_file,
        before = before,
    )
    _save_slot(
        args = args,
        directory = directory,
        slot_file = slot_file,
        label = "equip",
    )


def _ints(text):
    try:
        return [int(part) for part in text.split(",")]
    except ValueError:
        raise CliError(f"expected comma separated numbers, got {text!r}") from None


def cmd_augment(args):
    directory, (slot_file, _) = _pair(args)
    names = cache.current()
    if args.action == "list":
        for state in augment.entries(slot_file = slot_file):
            if args.index not in (None, state["index"]):
                continue
            id_type = boxes.TYPE_ARMOR if state["armor"] else boxes.TYPE_WEAPON
            print(f"{state['index']}\t{boxes.describe(id_type = id_type, id_val = state['id_val'])}\tenabled {state['enabled']}\tcrafts {state['count']}")
            for row in state["rows"]:
                print(f"    {augment.describe_row(state = state, row = row)}")
            if state["rows"] and names.augment is not None:
                verdict = augment.check(state = state)
                print(f"    verdict: {'legal' if verdict.ok else 'NOT LEGAL: ' + '; '.join(verdict.errors)}")
                for warning in verdict.warnings:
                    print(f"    note: {warning}")
            if not state["armor"] and (state["rampage_skill"] or state["rampage_deco"] not in (0, 0x100000)):
                print(f"    Rampage skill {state['rampage_skill'] or '-'}, decoration {state['rampage_deco'] if state['rampage_deco'] not in (0, 0x100000) else '-'}")
        return
    if args.index is None:
        raise CliError(f"{args.action} needs --index")
    a = augment.rules()
    state = augment.read(slot_file = slot_file, index = args.index)
    if args.action == "options":
        id_val = state["id_val"]
        if state["armor"]:
            info = a.armor_info(id_val)
            if info is None:
                raise CliError("this armor piece cannot be augmented")
            print(f"# armor table {info[0]}, capacity {info[1]}: entries (up to {augment.MAX_ROWS}) must cost at most the capacity; real pieces are filled exactly")
            print("# row\tcategory\tlevel\tcost\tvalues (value index = position)\tchance per value\tlottery weight\twritable")
            for option in a.armor_options(id_val):
                label = a.category_name(option["category"], True)
                if option["category"] == 14:
                    label += f" ({augment.element_name(option['id'])})"
                print(f"{option['id']}\t{label}\t{option['level']}\t{option['cost']}\t{option['values']}\t{option['lots']}\t{option['weight']}\t{'yes' if option['editable'] else 'no (unverified)'}")
            own = ", ".join(f"{sid} {names.skill(sid) or '?'}" for sid in a.armor_info(id_val)[2])
            print(f"# a category-20 row with a NEGATIVE cost LOWERS one of this piece's own skills (frees capacity): ROW@SKILLID with one of: {own}")
            print("# other skill rows (category 20): write ROW@SKILLID with the row whose level equals the skill's tier; skills (id name tier):")
            for skill_id, cost in sorted(a.skills().items()):
                print(f"#   {skill_id}\t{names.skill(skill_id) or '?'}\ttier {cost}")
        else:
            info = a.weapon_info(id_val)
            if info is None or not info[0]:
                raise CliError("this weapon cannot be augmented")
            unlocked = state["open_ids"]
            print(f"# weapon table {info[0]}; capacity {a.weapon_capacity(id_val, unlocked)} (base {info[1]} + unlocked Anomaly slots); only UNLOCKED rows can be written")
            print("# row\tcategory\tlevel\tcost\tvalues\tchance per value\twritable\tunlocked")
            for option in a.weapon_options(id_val):
                print(f"{option['id']}\t{a.category_name(option['category'], False)}\t{option['level']}\t{option['cost']}\t{option['values']}\t{option['lots']}\t{'yes' if option['editable'] else 'no (unverified)'}\t{'yes' if option['id'] in unlocked else 'no'}")
            choices = a.rampage_skill_choices(id_val)
            print(f"# Rampage skill choices: {[(s, names.data.get('rampage', {}).get(str(s), '')) for s in choices]}; Rampage slot level {a.rampage_slot_level(id_val)}")
            print(f"# Rampage decorations that fit (universal ones): {sorted(a.rampage_decos(id_val))}")
        return
    before = edit.shape(entries = slot_file.entries)
    overridden = []
    if args.row or args.clear:
        if args.row and args.clear:
            raise CliError("use --row or --clear, not both")
        rows = [augment.parse_row(text = text) for text in args.row]
        old, problems = augment.set_rows(slot_file = slot_file, index = args.index, rows = rows, allow_invalid = args.allow_invalid)
        overridden += problems
        print(f"  entry {args.index}: {len(old['rows'])} rows  ->  {len(rows)} rows")
        new_state = augment.read(slot_file = slot_file, index = args.index)
        for row in new_state["rows"]:
            print(f"    {augment.describe_row(state = new_state, row = row)}")
        verdict = augment.check(state = new_state)
        for warning in verdict.warnings:
            print(f"    note: {warning}")
    if args.rampage_skill is not None or args.rampage_deco is not None:
        old, problems = augment.set_rampage(
            slot_file = slot_file,
            index = args.index,
            skill = args.rampage_skill,
            deco = args.rampage_deco,
            allow_invalid = args.allow_invalid,
        )
        overridden += problems
        print(f"  entry {args.index}: Rampage skill {old['rampage_skill']} -> {args.rampage_skill if args.rampage_skill is not None else old['rampage_skill']}, decoration {old['rampage_deco']} -> {args.rampage_deco if args.rampage_deco is not None else old['rampage_deco']}")
    if not (args.row or args.clear or args.rampage_skill is not None or args.rampage_deco is not None):
        raise CliError("set needs --row, --clear, --rampage-skill or --rampage-deco")
    for message in overridden:
        print(f"  !!! INVALID AUGMENTATION WRITTEN (--allow-invalid): {message}")
    _checked(
        slot_file = slot_file,
        before = before,
    )
    _save_slot(
        args = args,
        directory = directory,
        slot_file = slot_file,
        label = "augment",
    )


def cmd_talismans(args):
    if args.action == "skills":
        print(f"# {talismans.rules_note()}")
        code = 6 if args.rarity is None else args.rarity
        if code not in talismans.creatable_codes():
            raise CliError(f"no rules for rarity code {code}; known: {talismans.creatable_codes()}")
        first = dict(talismans.skill_choices(code = code, position = 0))
        second = dict(talismans.skill_choices(code = code, position = 1))
        print(f"# rarity code {code} ({talismans.rarity_label(code = code)}): id, name, grade, first-skill levels, second-skill levels")
        for skill_id in sorted(set(first) | set(second)):
            firsts = talismans.level_choices(code = code, skill_id = skill_id, position = 0) if skill_id in first else []
            seconds = talismans.level_choices(code = code, skill_id = skill_id, position = 1) if skill_id in second else []
            grade = first.get(skill_id) or second.get(skill_id)
            print(f"{skill_id}\t{talismans.skill_name(skill_id = skill_id)}\t{grade}\t{','.join(map(str, firsts)) or '-'}\t{','.join(map(str, seconds)) or '-'}")
        return
    if args.action == "options":
        if args.skills is None or args.levels is None:
            raise CliError("options needs --skills and --levels (and --rarity, default 6)")
        code = 6 if args.rarity is None else args.rarity
        skills = _ints(args.skills) + [0] * (2 - len(_ints(args.skills)))
        levels = _ints(args.levels) + [0] * (2 - len(_ints(args.levels)))
        layouts = talismans.slot_choices(code = code, skills = skills, levels = levels)
        print(f"# {talismans.rules_note()}")
        print(f"# legal slot layouts for {talismans.rarity_label(code = code)}, skills {skills}, levels {levels}:")
        for layout in layouts:
            print(talismans.format_slots(sizes = layout))
        return
    directory, (slot_file, _) = _pair(args)
    if args.action == "list":
        for index, charm in talismans.rows(slot_file = slot_file):
            if charm["skills"][0] or args.index == index:
                flags = [message for _, message in talismans.problems(charm = charm)]
                users = ", ".join(boxes.links_to(slot_file = slot_file, index = index))
                print(f"{index}\t{talismans.describe(charm = charm)}\t{users}\t{'; '.join(flags)}")
        return
    before = edit.shape(entries = slot_file.entries)
    changes = {}
    if args.skills is not None:
        changes["skills"] = _ints(args.skills)
    if args.levels is not None:
        changes["levels"] = _ints(args.levels)
    if args.slots is not None:
        changes["sizes"] = talismans.parse_slots(text = args.slots)
    if args.rarity is not None:
        changes["rarity"] = args.rarity
    if args.action == "add":
        if "skills" not in changes or "levels" not in changes:
            raise CliError("add needs --skills and --levels")
        charm = talismans.make(
            rarity = changes.get("rarity", 6),
            skills = changes["skills"],
            levels = changes["levels"],
            sizes = changes.get("sizes", []),
        )
        index, overridden = talismans.add_charm(
            slot_file = slot_file,
            charm = charm,
            allow_invalid = args.allow_invalid,
        )
        print(f"  new talisman in box entry {index}: {talismans.describe(charm = charm)}")
    elif args.action == "set":
        if args.index is None or not changes:
            raise CliError("set needs --index and at least one of --skills/--levels/--slots/--rarity")
        old, new, overridden = talismans.set_charm(
            slot_file = slot_file,
            index = args.index,
            changes = changes,
            allow_invalid = args.allow_invalid,
        )
        print(f"  entry {args.index}: {talismans.describe(charm = old)}  ->  {talismans.describe(charm = new)}")
    else:
        if args.index is None:
            raise CliError("remove needs --index")
        talismans.remove_charm(
            slot_file = slot_file,
            index = args.index,
        )
        overridden = []
        print(f"  talisman {args.index} blanked (indexes of other entries unchanged)")
    for message in overridden:
        print(f"  !!! INVALID TALISMAN WRITTEN (--allow-invalid): {message}")
    _checked(
        slot_file = slot_file,
        before = before,
    )
    _save_slot(
        args = args,
        directory = directory,
        slot_file = slot_file,
        label = "talisman",
    )


COPY_SLOT_WARNING = (
    "warning: copy-slot is unreliable. The game has refused freshly built slots (\"problem with the save data\") "
    "even when the files verify; cause unknown. Safer: edit a slot the game already accepted, in place."
)


def cmd_copy_slot(args):
    print(COPY_SLOT_WARNING, file = sys.stderr)
    directory = Path(args.directory)
    steam_id64 = ops.resolve_steam_id(
        directory = directory,
        explicit = args.steam_id,
    )
    backup = ops.copy_slot(
        directory = directory,
        source = args.source,
        target = args.target,
        steam_id64 = steam_id64,
        force_live = args.force_live,
        dry_run = args.dry_run,
    )
    if backup is None:
        print("dry run: nothing written")
        return
    new_name = edit.slot_file_name(slot = args.target)
    print(f"slot {args.source} copied to slot {args.target}; backup of data00-1.bin: {backup}")
    print(f"undo: delete {new_name} and copy data00-1.bin back from the backup (the new file has no earlier version)")


def cmd_diff(args):
    path_a = Path(args.a)
    path_b = Path(args.b)
    steam_id64 = ops.resolve_steam_id(
        directory = path_a.parent,
        explicit = args.steam_id,
    )
    a = SaveFile.load(
        path = path_a,
        steam_id64 = steam_id64,
    )
    b = SaveFile.load(
        path = path_b,
        steam_id64 = steam_id64,
    )
    rows = edit.diff(
        entries_a = a.entries,
        entries_b = b.entries,
    )
    for path, left, right in rows[:args.limit]:
        print(f"{path}: {left!r} -> {right!r}")
    print(f"{len(rows)} differing values" + (f" (showing {args.limit})" if len(rows) > args.limit else ""))


def cmd_verify(args):
    directory, (slot_file, system_file) = _pair(args)
    failed = False
    for save in (slot_file, system_file):
        if save is None:
            continue
        print(save.path.name)
        for name, ok, detail in ops.verify_file(save = save):
            failed |= not ok
            print(f"  [{'ok' if ok else 'FAIL'}] {name}" + (f" ({detail})" if detail else ""))
    if failed:
        raise CliError("verify failed")


def cmd_validate(args):
    directory, (slot_file, system_file) = _pair(args)
    reference_slot = reference_system = None
    if args.against:
        reference_slot, reference_system = ops.load_pair(
            directory = args.against,
            slot = args.slot,
            steam_id64 = slot_file.steam_id64,
        )
    findings = validate.validate(
        slot_file = slot_file,
        system_file = system_file,
        slot = args.slot,
        reference_slot = reference_slot,
        reference_system = reference_system,
    )
    for finding in findings:
        print(f"{finding.level}: {finding.message}")
    if not findings:
        print("no findings")
    if any(finding.level == "error" for finding in findings):
        raise CliError("validation errors")


def cmd_build_cache(args):
    game = Path(args.game) if args.game else build.find_game_dir()
    if game is None:
        raise CliError("Monster Hunter Rise folder not found: pass --game <folder with re_chunk_000.pak>")
    try:
        names = build.build_cache(
            game_dir = game,
            ree_pak_cli = args.ree_pak_cli,
            cache_dir = args.cache_dir,
        )
    except build.BuildError as error:
        raise CliError(str(error)) from error
    cache.reload()
    print("cache written to", Path(args.cache_dir) if args.cache_dir else build.default_cache_dir())
    _print_coverage(names.get("coverage", {}))


def _print_coverage(coverage):
    for area, (named, total) in coverage.items():
        print(f"  {area}: {named} of {total} ")


def cmd_cache_info(args):
    names = cache.current()
    if not names.available:
        print("no names cache: ids are shown as numbers (build it with: build-cache)")
        return
    print("names cache from", names.data.get("built"), "language", names.data.get("language"))
    _print_coverage(names.coverage())


COMMANDS = {
    "augment": cmd_augment,
    "build-cache": cmd_build_cache,
    "cache-info": cmd_cache_info,
    "talismans": cmd_talismans,
    "dump": cmd_dump,
    "get": cmd_get,
    "set": cmd_set,
    "items": cmd_items,
    "decos": cmd_decos,
    "equip": cmd_equip,
    "copy-slot": cmd_copy_slot,
    "diff": cmd_diff,
    "verify": cmd_verify,
    "validate": cmd_validate,
}
