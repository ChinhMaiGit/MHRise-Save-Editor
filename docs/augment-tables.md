# Augmentation (Qurious Crafting) + Rampage: tables, save fields, rules, backing

Source: the user's own game, `natives/stm/data/define/player/equip/custombuildup/*.user.2`, `.../skill/plhyakuryuskill`,
`.../equip/hyakuryudeco`, armor/weapon base data. Patch pak overrides base pak PER FILE; a file the patch lacks
(`custombuilduparmorcategorylotuserdata`) is read from the base pak. Every file decodes exactly (`end == size`) with the 2023
RE_RSZ dump layouts (alphazolam, MIT); layouts for the 8 new classes copied into `data/rsz_layouts.json`.
Rules are generated at `build-cache` time into `~/.cache/mhrise-save-editor/augment.json` (255 KB, never shipped, not in git).

Backing legend: **T** = straight from a table; **R** = fits all real gear (n given); **U** = unverified, writing refused.

## Save fields (equipment box entry `_WeaponArmorInventoryList[i]`, weapon AND armor share the layout)
| field | meaning | backing |
|---|---|---|
| `_CustomEnable` | augmentation unlocked ("Enable Augmentation" done) | R |
| `_CustomBuildup[7]` {`_Id`, `_ValueIndex`, `_SkillId`} | the applied augmentations, zero-filled; `_Id` = row id in base table `(_CustomTableNo of the item, _Id)`; `_ValueIndex` = which value of the row's value list was rolled; `_SkillId` only for armor skill rows (category 20) | R (5 armor, 1 weapon) |
| `_CustomOpenIdArray` (U16 list, weapons) | ids unlocked on the weapon: Anomaly slots 49-55 + unlocked levels (a real weapon: all 7 slot rows plus the levels it unlocked). The editor never grows it (save structure unchanged), it only requires rows to be in it | R |
| `_CustomCount` | number of crafts done (NOT the row count: 9 crafts, 6 rows). Left alone | R |
| `_CustomBuildupType` | 0 on all real pieces (armor mode Stability/Skills+/Slots+ is NOT stored here). Left alone | R |
| `_BuildupPoint` | armor upgrade points (31600 = fully upgraded), not augmentation. Left alone | R |
| `_HyakuryuSkillIdList[6]` | Rampage skill ids (slot 0 used on real weapons) | R |
| `_HyakuryuDecoId` | Rampage decoration id (0x100000 = none; 0 on old entries) | R |
| `_PrevHyakuryuSkillId[6]`, `_HyakuryuModelId`, colour | left alone | |
Derived copies: the guild card stores `WeaponDataParam` / `ArmorDataParam*` with `CustomAddAtk/Def/Reg/Slot/Sharpness/CriticalRate/
FireLv/MainElementVal/SubElementVal`, `CustomBuildupResultNum/Capacity`, `CustomSkillIdList/LvList`, `IsCustom*Effect`, plus
`Is*CustomBuildup`, `*CustomCount`, hunter-record `CustomWeaponBuildupCount/CustomArmorBuildupCount` = a COPY of the currently
equipped gear and counters; all 0/False on slot 2 (nothing augmented equipped). They are recomputed by the game; the editor does
not write them (diff after the in-game test shows if the game rewrites them).

## Tables
**custombuildupbaseuserdata** (1815 rows, key `(_TableNo 1..58, _Id)`): `_CategoryId, _Lv, _IconColor, _Cost (capacity cost, negative = gives capacity), _ValueTable[20]` (value per roll), `_LotTable[20]` (chance per value; `_ValueIndex` is legal only where lot > 0). T
**custombuildupweptableuserdata** (312): `(_TableNo, _CategoryId) -> _IdTable[8]` = the ids (levels I..VIII) a category offers a weapon. T
**custombuilduparmorlotuserdata** (508): `(_TableNo 1..13, _CategoryId, _Id) -> _LotNum` chance weight in the armor lottery. T
**custombuildupequipskilldetailuserdata** (123): `_SkillId -> _Cost` = the tier of an armor skill augmentation; the base row used is the one of category 20 whose `_Lv` equals it (one skill row per tier; one extra row (category 20, negative cost) lowers a skill and gives capacity). R (6/6 skill rows)
**armorbasedata `_CustomTableNo` (1..13, 0 = not augmentable) + `_CustomCost` = capacity**. 715 armor pieces. T
**weapon base data `_CustomTableNo` (1..58) + `_CustomCost`** (3 on every augmentable weapon). T
custombuilduparmorcategorylotuserdata (13 rows `_LotNum[4]`, base pak only) = the 4 weights between lottery groups; not needed. custombuildupslotbonus (318) = Anomaly-slot unlock bonus per table/id; custombuilduparmor/weaponmaterial/open = material and money costs. None needed for legality.

## Categories
Weapon (named by the game, `custombuildupcategory_name_mr`): 1 Attack Boost, 2 Affinity Boost, 3 Elemental Boost, 4 Status Effect Boost, 5 Sharpness Boost, 6 Rampage Slot Upgrade, 7 Add Anomaly Slot, 8 Element/Status Boost, 9 Shelling Level Boost.
Armor (the game has no names in the files read; meaning from the data + the smithy texts "Stability / Skills+ / Slots+"):
13 = defense (value = defense change, negative rows give capacity), 14 = element resistance (the rows come in 5 blocks of 10 ids, one block per element in fire, water, ice, thunder, dragon order: INFERRED), 20 = skill (value 1 = +1 level of `_SkillId`), 15 = a 0-cost "-7" row per element block (slot swap, meaning unverified), 19 = cost 6/12/18 values 1-3 (slots, unverified).

## Rules and backing
| rule | backing |
|---|---|
| armor: `(armor `_CustomTableNo`, _Id)` must exist; categories 13/14/20 writable | T; 13, 14, 20 all on real gear |
| armor: sum of `_Cost` of the entries <= the piece's `_CustomCost` | R: 5 of 6 real pieces are filled exactly (10), but a later game-made piece sits at -2 of 10, so a smaller sum is legal (no warning) |
| armor: `_ValueIndex` where `_LotTable > 0` | T; real rows use indices 0/1 where lot 30/50/20 |
| armor: skill row: `_SkillId` in equipskilldetail and its cost == the row `_Lv` | R 6/6 |
| armor: non-skill rows carry `_SkillId` 0 | R |
| armor: at most 7 entries; duplicates allowed (id 69 three times on a real piece) | R |
| armor: row with lottery weight 0 | **mismatch with the lottery table**: real piece carries id 70 (weight 0 in every table, also in the base pak). Treated as legal with a warning when cost > 0 (a "filler"); weight 0 and cost <= 0 refused |
| armor category 15 (slot swap, a 0-cost row per element block) | R: a game-made Risen Kaiser waist piece carries row 121 (2026-12-05); writable. Category 19 is still U: refused (unless `--allow-invalid`) |
| skill-lowering row (category 20, NEGATIVE cost, one row per table: id 149, level 10, cost -10, value -1) | R (2026-12-05): a game-made Risen Kaiser waist piece carries row 149 with `_SkillId` = the lowered own skill (Ballistics) next to a skill row and the piece sits at -2 of 10 capacity, so under capacity is legal and the game does not fill it. It has no tier (no skill's tier is 10, so the old "row level == skill tier" check could never pass: the dead end). Rule used: `_SkillId` = one of the piece's own base skills (`_SkillList`); gives 10 capacity. No real piece carries it (115 distinct slot files scanned), so the game's exact rule (levels left, which skills) is not proven |
| weapon: id must be in `weptable[(weapon _CustomTableNo, category)]`; one row per category expected (warning) | T; R (1 weapon, categories 2, 3, 5) |
| weapon: categories 1-6 writable; 7-9 refused | R for 6 (game-made lance with row 46, cost 4, value 1; the Rampage slot itself is stored elsewhere and not changed by the editor); U for 7-9 |
| weapon capacity = `_CustomCost` (3) + the value (1) of every unlocked Anomaly slot row (category 7, ids 49-55); unlocked ids = the entry `_CustomOpenIdArray` | R: the one real weapon has all 7 unlocked (3+7 = 10), entries cost exactly 10 |
| Rampage skill (slot 0) is one of the weapon's base `_HyakuryuSkillIdList` | R 8/8 real saved skills |
| Rampage decoration: exists, weapon has a Rampage slot of level >= the deco `_SlotType` | R 5/5 universal decos |
| Rampage decoration limited to some weapon types (`_WeaponEquipFlag` not all true: 11 of 34) | U: flag index order not decoded (anchors: Wyrmstake=Gunlance 6, Guardbash on a Lance = 7, Defense Edge on a Charge Blade = 11, Supercharge 12, Arc/Bow 13, but 0x8b..0x8e do not map by `class - 0x81`); refused |

## Validation against real saves (the author's: 45 distinct slot files, 21 distinct augmented/Rampage entries)
Real augmented gear in the research saves: 5 armor pieces (one Qurious set) + 1 weapon. Armor 5/5 judged legal (1 warning, id 70); weapon judged legal incl. capacity 3 + 7 unlocked Anomaly slots = 10 = its entry cost.
Rampage: 8 saved skills, 8 decorations on universal/fitting slots judged legal; 3 entries (two charge blades, one lance) carry
type-restricted decos and are reported "unverified" (the editor does not write those, it does not call them illegal).
No augmented gear in slot 1. Sample is thin (6 pieces): the table-backed rules are the weight, the real data only confirms.
Community check: Game8 / Fextralife describe the system qualitatively (categories Defense/Resistance/Slots/Skills, "fully upgraded
gear only", chance of lowering skills); no public numeric table found, so no disagreement could be tested.
