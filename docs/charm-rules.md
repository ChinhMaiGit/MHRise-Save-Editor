# Talisman (charm) fields and valid-combination rules

Sources are named, disagreements are listed, unproven points are marked.

## 1. Save layout (EquipmentInventoryData with `_IdType` 3, in `_EquipBox._WeaponArmorInventoryList`)

| field | type | meaning |
|---|---|---|
| `_IdVal` | u32 | `0x10100000 + rarity code` |
| `_TalismanSkillIdList[2]` | u8 | skill ids (0 = none); the ids match the game's PlayerSkill ids |
| `_TalismanSkillLvList[2]` | u32 | levels (0 when the skill is 0) |
| `_TalismanDecoSlotNumList[5]` | u32 | how many slots of size k at index k (1..4); index 0 unused. `[0,2,0,0,1]` = sizes 4-1-1 |
| `_IsLock` | bool | lock flag |

Rarity codes: 0-6 = Rarity 1-7, 7 Novice (R4), 8 Kinship (R3), 9 Veteran (R2), 10 Legacy (R2), 11-13 = R8-R10 (labels from the
Charm Editor mod's enum, 2023). Newer codes 14-17 appear in saves of the current game version; they have no label here.
The game's "cheat" flag of a charm (`CheatBitFlag`, set by `EquipmentInventoryData.updateCheatBitFlag`) is NOT stored in the file:
the game recomputes it at run time. So "valid" means "passes the game's own check", which we cannot read; the rules below are a reconstruction.

## 2. Sources

(a) Charm Editor mod (Nexus 17, Fexty12573/mhr-charm-item-editor). The installed file is a compiled DLL; the public source has no
licence file, so nothing was copied. What it shows (facts only): it writes the fields above; it limits the UI to level <= the game's
`getMaxLv(skill)`, slot 1 <= 4 and slots descending; it has no combination, grade or slot-cap rules of its own; "Make Legal" clears the
runtime cheat flag; "Bypass Sanity Check" hooks `updateCheatBitFlag`. So the mod does NOT enforce legality.

(b) Community sheet "Sunbreak Armor & Decoration Translation", tab "Max Level Charms" (Dltnor's datamine of the demo; sheet by Cookbook,
Diammentrodon, Mopop & Mathalos Discord Server; no licence stated, credit kept in NOTICE). Gives per skill: grade S/A/B/C and the maximum
level as FIRST skill and as SECOND skill (e.g. Attack Boost A, 3/2), and a slot cap by grade pair: S/A with anything = 3-1-1, B/C with B/C
or none = 3-2-1; second column "4" (probably the single-slot-4 option).

(c) Real saves as a cross-check (read locally by the author, not included): one slot holds 200+ talismans rolled by the game.

## 3. Rules implemented (rarity code 6 = Rarity 7 only)

1. First skill required, second optional, never the same skill twice; second level 0 iff no second skill.
2. Skill must be in the sheet's old-skill table (ids <= 108); level 1..max for its position (first/second).
3. At most 3 slots, sizes 1-3 (no size 4 on R7); the descending layout must fit under the cap of the grade pair (3-1-1 or 3-2-1).
Other rarities: reading is fine; `set`/`add` refuse them without `--allow-invalid` (no verified table).

## 4. Cross-check against the game's own charms (120 Rarity-7 charms from two real slots)

- Slot layouts: all 120 fit under the sheet's caps (max seen 3-2-1 for B/C grades, 3-1-1 / 2-1-1 for S/A); no size-4 slot on R7.
- Levels: 119 of 120 agree with the sheet; one R7 charm has Guard Up Lv2 as second skill (sheet cap Lv1): either the sheet is older than a
  title update or that charm was not rolled legally.
- Rarity 0x0F-0x11 charms (newer, Sunbreak MR) use skill ids 100-139 that the sheet does not list, levels up to 6 and size-4 slots with
  4-1-1: the sheet's slot cap (3-1-1, "4") is therefore too low for them. Not covered by our rules.

## 5. Disagreements and gaps

- Mod: any level up to the game max and any descending slots; sheet: stricter (position-dependent caps, slot caps by grade). We follow the sheet for R7.
- Sheet is a demo-era datamine: skills 116-131 partly "Unknown", MR rarities missing, slot-cap column "4" unclear.
- Unproven: that the game's runtime check equals this table. The in-game test (slot 3) is the proof: a valid charm and a charm at the level/slot limit.

## 7. Update: rules read from the game's own Melding tables

With the local game-data cache (`build-cache`) the editor no longer uses the community sheet for charms: it reads the
Melding tables of the user's game (never shipped) and accepts exactly the charms that can come out of a melding.
Layouts, derived rules and their backing: docs/melding-tables.md. The sheet and the tables agree for Rarity 7 (first-skill
levels, skill set, slot layouts for all grade pairs); one difference: as second skill Guard Up, Load Shells and Special Ammo
Boost allow Lv2 in the tables, the sheet says Lv1. Without the cache the R7-only sheet rules above stay in force.
