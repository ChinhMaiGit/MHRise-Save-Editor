# mhrise-save-bridge

Two tools for **Monster Hunter Rise** saves in one program:

- **Transfer:** bring a character from the **Nintendo Switch** version to the **Steam (PC)** version.
- **Editor:** edit PC saves safely: hunter values, item box, decorations, equipment, charms, gear augmentation,
  Anomaly Research level. Every change is written into *all* the places the game stores it, then verified.

The two versions store saves differently (the PC one is encrypted with your Steam account). This program reads
the save, shows every field by name, and writes it back with the correct container.

> Unofficial, no warranty. The transfer and every editor feature listed as "tested in game" below were tried on the
> author's own saves in the real game; other saves may behave differently. **Every write makes a backup first, the
> transfer is a dry run unless you say so, and the editor refuses your live Steam folder unless you force it.**
> Not affiliated with Capcom, Nintendo or Valve.

![Transfer window](docs/img/transfer.png)

## Which program do I start?

| you want to | use |
|---|---|
| move a Switch character to PC, no technical knowledge | `mhrise-save-bridge.exe` (double-click), see the Windows walkthrough |
| move a Switch character to PC with a window | `mhrise-save-bridge gui --transfer` (needs the `gui` extra, see below) |
| move a Switch character to PC from a terminal | `mhrise-save-bridge convert --switch-dir <folder>` (same as `transfer --switch-dir <folder>`) |
| edit a PC save | `mhrise-save-bridge gui` (window) or the editor commands (`dump`, `set`, `items`, ...) |

This repository is called MHRise-Save-Editor (it was `mhrise-save-bridge`; old links redirect). The program, package and exe keep the name `mhrise-save-bridge` from version 0.1.0, which only transferred. `mhrise-save-editor`
is an alias of the same program. Everything the 0.1.0 command line did still works the same way.

## Windows walkthrough: Switch -> PC (no technical knowledge needed)

### What you need

- The game installed on Steam and started **at least once**, with **one character created and saved**
  (the tool uses it as the template for the PC format). Quit the game afterwards.
- Your **Switch save files** as a folder on the PC (next section).
- `mhrise-save-bridge.exe` from the [Releases](../../releases) page.

### 1. Get the Switch save onto the PC

The Switch must be able to run homebrew; a save manager such as **Checkpoint** or **JKSV** is used for this.

1. On the Switch, open Checkpoint (or JKSV), pick **Monster Hunter Rise** (title id `0100E21013908000`) and back up
   your user's save. Wait for it to finish.
2. Copy that backup from the SD card to the PC (card reader or USB cable). Checkpoint normally keeps
   it on the SD card under `switch/Checkpoint/saves/`, in a folder named after the game, then a folder per backup
   (JKSV and other managers use their own folders: look for the one that holds `data00-1.bin`).
3. Check that the folder contains `data00-1.bin` and `data001Slot.bin`. Keep this folder; its path is asked below.

### 2. Prepare Steam

1. Turn **Steam Cloud off** for the game: Steam > Library > right-click *Monster Hunter Rise* > Properties >
   General > untick *Keep games saves in the Steam Cloud*. (Otherwise Steam can bring back the old save.)
2. **Quit Steam completely** (tray icon next to the clock > right-click > Exit) and make sure the game is closed.

### 3. Run the tool

1. Double-click `mhrise-save-bridge.exe`. Windows may warn that the file is from an unknown publisher: *More info >
   Run anyway*. The exe is not code-signed; if you prefer, you can build it from the source here.
2. Drag your Switch folder into the window (or type its path) and press Enter.
3. The tool shows your Switch characters, finds your Steam save folder
   (`C:\Program Files (x86)\Steam\userdata\<number>\1446780\remote\win64_save`) and shows your PC slots.
4. It names the slot it will fill (the first free one; it never replaces a used slot) and asks `Install it now?`.
   Type `yes`. It asks once more that Steam Cloud is off, makes a backup, and installs.
5. The backup is in `C:\Users\<you>\mhrise-save-bridge-backups\<date-time>`. To undo, quit Steam and copy those
   files back into the `win64_save` folder.

### 4. Check it

Start Steam, start the game, open the character select screen: the Switch character should be in the new slot.
Play a little, quit to the title and re-open to be sure it saved. Only then turn Steam Cloud back on (if Steam asks
which save to keep, keep the one on this PC, i.e. *Upload*).

### Problems

| message | what to do |
|---|---|
| `Close Steam completely ...` | exit Steam from the tray icon and close the game, then run again |
| `no character yet` | start the game, create any character, let it save, quit, run again |
| `all three PC slots are in use` | free a slot in-game, or use the command line with `--slot N --force` |
| `could not find your Steam save folder` | use the command line with `--steam-dir "<path to win64_save>"` |
| `no curve fits: wrong SteamID64` | the Steam account differs from the one that owns the save; pass `--steam-id` |

## Command line: transfer

```
mhrise-save-bridge inspect <folder>                      # slots, names, HR/MR (read only)
mhrise-save-bridge convert --switch-dir <folder>         # dry run: shows what would happen
mhrise-save-bridge convert --switch-dir <folder> --apply # backup, then install
mhrise-save-bridge transfer --switch-dir <folder> --apply   # the same, spelled as transfer
mhrise-save-bridge transfer --from-slot 1 --to-slot 2 --what item-box --apply   # PC slot -> PC slot
mhrise-save-bridge guide                                 # the question-and-answer mode
```

`transfer` has two forms: with `--switch-dir` it brings a Switch character to PC (exactly `convert`); with
`--from-slot` and `--to-slot` it copies parts of one PC character to another (`--what` takes any of `item-box`,
`equip-box`, `equipment`, `item-sets`, `zenny`, `village-points`). Giving both is refused.

Options: `--steam-dir` (the `win64_save` folder or a parent), `--steam-id` / `--steamid64` (full id, or the number from
the `userdata` folder name; derived from the folder when omitted), `--slot N` (PC slot, default first free),
`--switch-slot N`, `--force` (allow replacing a used slot), `--output-dir DIR` (write the files there instead of
Steam), `--yes`, `--skip-process-check`.

Safety built in: dry run by default; refuses while Steam or the game runs; reminds you about Steam Cloud; backs up
the whole save folder before writing; never overwrites a used slot without `--force`; writes files atomically.
Backups go to `~/mhrise-save-bridge-backups/<date-time>` (set `MHRISE_BACKUP_DIR` to use another folder).

## Editor

### Install / run

```
uv sync --extra gui         # or: pip install ".[gui]"   (the window needs PySide6; Pillow gives icons)
uv run mhrise-save-bridge --help
uv run mhrise-save-bridge gui [<folder> --slot N --steam-id ID]
```

Without the `gui` extra the command line works with one dependency (`pycryptodome`). Your SteamID64 (or the short
account id) comes from `--steam-id`, the `MHRISE_STEAM_ID` variable, or the `userdata/<id>/` folder name when you
point at the real Steam folder. **Edit a copy first**, test in the game, then trust it.

### Commands

All editor commands take the folder holding `data00-1.bin` and `data00<N>Slot.bin` and `--slot N`.

| command | what it does |
|---|---|
| `dump DIR --slot 2 [--system] [--grep RE] [--json]` | every field as `path = value`, names from the dictionary (unknown fields keep their 8-digit hash) |
| `get DIR --slot 2 zenny` | a target (`zenny`, `village-points`, `hr`, `hr-points`, `mr`, `mr-points`, `name`, `playtime`, `ar`, `charaedit-used`) with all of its copies, or any raw path |
| `set DIR --slot 2 hr 400 [--dry-run]` | writes the value into every copy (slot file, guild card, equip status, `data00-1` summary, telemetry) |
| `items DIR --slot 2 [--set ITEM N] [--add ITEM N] [--remove ITEM]` | item box: list, change the count of an item already in it (1..9999), add a NEW id into the first empty entry, remove one (refused while an item set uses it) |
| `decos DIR --slot 2 [--add ID N] [--set ID N] [--remove ID]` | decoration box (300 entries): list, add a new id (count 1..99), change a count, remove |
| `equip DIR --slot 2 [--clone INDEX] [--remove INDEX]` | equipment box, readable; `--clone` copies a plain weapon/armor into the first empty entry; `--remove` blanks an entry nothing points at |
| `talismans DIR list|skills|options|add|set|remove --slot 2 [--index N] [--skills 1,2 --levels 3,2 --slots 3-1-1 --rarity 6] [--allow-invalid]` | charms checked against the rules; invalid = refused with the reason, `--allow-invalid` = loud override. With the game-data cache every melding rarity is creatable (R1-R7 and the three Sunbreak charms); without it only R7 |
| `augment DIR list|options|set --slot 2 --index N [--row ID[:VALUE_INDEX][@SKILL]]... [--rampage-skill ID] [--rampage-deco ID]` | gear augmentation (Qurious Crafting) and a weapon's Rampage skill/decoration, checked against your game's own tables (needs `build-cache`). Remove an augmented skill: leave its row out of the `--row` list; remove one of the armor's own skills: add the skill-lowering row (negative cost, see `augment options`) as `ROW@SKILLID` |
| `copy-slot DIR --from 1 --to 3` | **unreliable: the game may refuse the new slot; edit an accepted slot in place instead** |
| `diff A.bin B.bin` | value differences between two save files |
| `verify DIR --slot 2` | decrypt, parse, encode, pack, decrypt again; checks hashes and equality |
| `validate DIR --slot 2 [--against REF_DIR]` | fixed array lengths, id links, duplicate copies agree, same field lists as a reference |
| `build-cache`, `cache-info` | names and icons from your own game, see below |

Every editor write makes a timestamped backup of the touched files (in `~/mhrise-save-bridge-backups/`), writes only into
the folder you named, refuses a live Steam folder (`.../userdata/<id>/1446780/remote/...`) unless `--force-live` and
Steam and the game are closed, and checks that the structure (field lists, array lengths) did not change. Turn Steam Cloud
off for the game while you edit, or Steam may restore the old file.

### Window

`mhrise-save-bridge gui` opens a Qt window over the same library. Tabs: Hunter (all duplicate copies synced), Item box,
Decorations, Equipment (list + "Edit augmentation..."), Charms (dropdowns offer only what the rules allow). The button
**Switch -> PC transfer...** opens the transfer window (also: `gui --transfer`): pick the Switch folder and character,
your Steam save folder and the PC slot, press **Preview** (nothing is written), tick that Steam is closed and Cloud is off,
then **Back up and install**. A *test folder* writes the new files somewhere else instead of Steam.

- Opens your Steam save READ-ONLY by default (red banner); tick "Edit live save" only with Steam and the game closed. A copy
  (green banner) is always editable; "Make a copy..." copies the data files to an empty folder.
- Edits stay in memory until "Review and save...": a preview lists your edits, the files and the raw field changes; Write
  makes a backup first, writes atomically, re-reads and verifies (checksums, round trip, validator) and puts the backup back on any failure.
- "Undo last save" restores the files from that backup (refused if something else changed them since).

![Editor window](docs/img/editor-hunter.png)

### Names and icons from your own game (`build-cache`)

The program ships no game data. If you own the game, it can read the English names (items, decorations, weapons,
armor + series, charm skills, talismans), the item/equipment icons, and the rule tables for charms, augmentation and
Anomaly Research from your installed copy into a local cache:

```
mhrise-save-bridge build-cache [--game <MonsterHunterRise folder>] [--ree-pak-cli <path>] [--cache-dir <dir>]
mhrise-save-bridge cache-info
```

- Needs `ree-pak-cli` (build it from github.com/eigeen/ree-pak-rs: `cargo build --release -p ree-pak-cli`) and, for the
  icons, Pillow. Without Pillow the names still work, icons are skipped.
- It unpacks only the ~75 files listed in `data/pak_paths.list` (path strings, no content) from `re_chunk_000.pak` and its
  patch paks into a temporary folder, reads them with its own readers (`gamedata/`) and deletes the temporary files.
  The game folder is only read.
- Result: `~/.cache/mhrise-save-bridge/` (override with `--cache-dir` or `MHRISE_CACHE_DIR`). The cache is derived from
  Capcom's game files: it stays on your machine and is **never part of this repository or a release**. Delete the folder
  to go back to ids. After a game update run `build-cache` again.
- How ids map to texts: decoration and skill numbering is derived from the game's own tables at build time
  (`gamedata/derive.py`), the rest is documented in `gamedata/rules.py` and `docs/`.

### What is editable, and how far it was tested in game

"Tested in game" = done by the author on a spare slot or a copy of a real save, Steam Cloud off, and the game loaded
it and kept the edit after its own save.

| area | status |
|---|---|
| zenny, village points, HR/MR + points, name, play time (all copies) | tested in game; no clamping seen up to zenny 999,999,999, village/HR points 99,999,999, a 31-character name |
| item count of an item already in the box; `items --add` / `--remove` | tested in game. Only real item ids work: the game drops made-up ids on save (and a made-up id in the item pouch crashed the load) |
| decoration box add / remove, equipment clone | tested in game. The game re-sorts the equipment box by type, so entry numbers move. Equipment blanking (`--remove`) is untested |
| talismans: R1-R7 and the Sunbreak Boon / Discipline / Wisdom charms, `add` and `set` | tested in game with rules read from the Melding tables; codes 7-14 (no rules) and `--allow-invalid` untested |
| `set ar N` (Anomaly Research level 1..300, with the cumulative points) | tested in game; refused on a character that has not unlocked AR and without the cache |
| `set charaedit-used N` (Character Edit Vouchers used; negative = extra vouchers) | tested in game |
| `augment set` (armor rows, weapon rows, Rampage skill / decoration) | tested in game; rules decoded from the game's tables (`docs/augment-tables.md`) |
| Switch -> PC transfer | tested in game: the converted character loaded and played; album photos and Switch-only unlocks are not carried over |
| `copy-slot` | unreliable: some freshly built slots were refused by the game with no content difference found |
| flags, quests, monster records, Palico/Palamute equipment, equipment names without the cache | not edited / read-only |

## From source

```
uv sync
uv run pytest
uv run mhrise-save-bridge --help
```

Python 3.10+. Tests use synthetic saves only; to also run them against copies of your own saves:
`MHRISE_REAL_SAVES=/path/to/copy MHRISE_STEAM_ID=... uv run pytest`. The window tests need PySide6 (`uv sync --extra gui`)
and skip themselves without it. Windows exe: `uv run pyinstaller --onefile --name mhrise-save-bridge packaging/entry.py --paths src --collect-data mhrise_save_bridge`
(a GitHub Actions workflow builds and attaches it to tagged releases).

Layout: `container` / `citrus` / `stream` (file format), `operations` / `slots` (Switch -> PC), `names` + `tree` (named view),
`targets` (all copies of a value), `edit`, `validate`, `safety`, `cli` + `editor_cli`, `session` + `gui` + `transfer_gui`
(window), `gamedata/` (cache from your own game). Format notes: [docs/format.md](docs/format.md).

## Credits

Built on the work of ChevalGrand ([mhrise-save-editor](https://github.com/ChevalGrand/mhrise-save-editor), MIT: the
Citrus cipher, the curve table and the item names) and alphazolam ([RE_RSZ](https://github.com/alphazolam/RE_RSZ), MIT:
the class and field names). See `NOTICE`. Licence: MIT.
