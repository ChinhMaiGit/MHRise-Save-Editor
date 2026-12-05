# Melding tables: file layouts and what the editor derives from them

Files: `natives/stm/data/define/lobby/facility/alchemy/*.user.2` in the user's own game. **The patch pak
(`re_chunk_000.pak.patch_001`) overrides the base pak**: only the patch copies are current (base copies are an older, smaller
format: 111 skills, 7 patterns, 7 slot tables). Mistake made and fixed during this step: a `sorted(paths)[-1]` picked the
base file ("re_chunk_000/" sorts after "re_chunk_000.pak..."); `build-cache` itself already used patch-over-base.

Container: `USR` header, `RSZ` block, instance table (type id + crc), then packed data (4-byte fields and counted arrays,
`u32 count` then elements, 4-byte aligned; a `u8` pair is padded to 4). **The patch files decode exactly (`end == size`) with the
2023 RE_RSZ dump layouts (alphazolam, MIT)**: the brief's "layouts do not match" was a base-file artefact (base files lack
a field in the pattern rows and have 3 level arrays instead of 5 lists, 7 slot tables instead of 8, 7 patterns instead of 11).
Layouts used are copied into `data/rsz_layouts.json` (field names/types only, no game data).

## alchemyplskilltable (1360 rows = 136 skills x 10 patterns)
`_SortId s32, _SkillId u8, _Grade s32 (0 = C .. 3 = S), _Patturn s32, _PickRate u32, _GradePickRate u32[2],
_Skill1RateList u32[7], _MissRateList u32[7], _Skill2RateList u32[7], _Skill1MysteryWorth u32[7], _Skill2MysteryWorth u32[7]`.
- `_SkillRateList[i] > 0` = the skill can roll level i+1 as first (`Skill1`) / second (`Skill2`) skill under that pattern.
  (`_MissRateList` is all zeros, `_PickRate` only marks the item-meld pick weights: not needed for legality.)
- Mystery worth (patterns 10/11 = Sunbreak): a skill/level worth that feeds the Sunbreak rarity.

## alchemypatturndata (11 patterns: 0-4, 7-11)
`_Patturn s32, _Color s32, _CostVillagePoint u32, _UsableItemList u32[], _CostMaterialPoint u32, _RequireTalismanNum u32,
_RequireTalismanMinRare u8, _RequireTalismanMaxRare u8, _OutputMinNum u32, _OutputMaxNum u32, _CheatCheckPriority s32`.
0-3 item meld (R1-R7), 4 = 20 charms of R1-R7 -> 3, 7/8/9 = older Sunbreak, 10 = Sunbreak item meld (mystery), 11 = 10 charms
of R8-R10 -> 1-3 (min/max rare 7..9).

## slotnumtable (60 SkillParam in 3 groups of 20; SlotParam = group; root = the 3 groups)
`SkillParam: _Skill1Grade s32, _Skill2Grade s32 (4 = no second skill), _Table0..7ProbabilityList u32[4 or 5]`.
- **Group k (0,1,2) = slot 1, 2, 3.** List index = slot size 0..4 (size 0 = no slot), values = percent.
- **Table n = pattern n** (n 0..4 verified: with Table n = pattern n all 130 real R1-R7 charms fit; Table 5/7 are the Sunbreak item
  patterns and are not used by the editor).
- Sizes in the save are sorted descending; slot 1 is the largest.

## mysteryslotnumtable (15 rows)
`_PickRate u32, _SlotLv u32[3], _MysteryWorth u32`: the only slot layouts of rarity codes 15-17: 4-1-1, 3-3-1, 2-2-2, 4-1, 3-2-1, 3-3,
4, 3-1-1, 3-2, 2-2-1, 3-1, 2-2, 3, 2-1, 1-1-1; worth 4..0.

## gradeworthtable / slotworthtable / raretypetable
`gradeworth: {_GradePoint, _AddPoint}` x4 (grade 0..3: 1/3, 3/3, 7/10, 13/10). `slotworth: _WorthPoint` x5 = 0,4,8,12,16 (4 x size).
`raretype: _WorthPoint 0..26 -> _RareTypeList u8[8]`: columns 0-4 = R1-R7 (types 0..6), columns 5-7 = Sunbreak (7/8/9 = codes 15/16/17).
`secondskilllotratetable`, `skillgradelotratetable`: chances only (which grade pair is rolled), no legality content.

## Rules the editor derives (and how well each is backed)
| rule | source | backing |
|---|---|---|
| codes 0-6: skill levels per position = union over patterns 0-4 of `Skill1/2RateList > 0` | tables | 130/130 real charms |
| codes 0-6: slots = slot1/2/3 sizes all have probability > 0 in Table n of the same pattern n as the skills | tables | 130/130 |
| codes 0-6 rarity floor: type(raretype[ sum GradePoint(skill grades) + sum 4*size ]) <= code | tables + guess at the sum | 0 violations in 130 (formula with `_AddPoint` per level had 3 violations: not used) |
| codes 15-17: skills from patterns 10/11, second skill required, slots in the 15 mystery layouts | tables; "second skill required" from the real charms (70/70) | 70/70 |
| codes 15-17: code = 15 if skill+slot mystery worth sum <= 5, 16 if <= 7, else 17 | **fitted** to 70 real charms (clean separation 2-5 / 6-7 / 8-12), not a table value | 70/70 |
| other codes (7-14) | none | read-only: 4 charms (codes 7, 9, 10) have no rule |

R7 check against the community sheet: first-skill levels identical for all 101 skills, skill set identical, slot layouts
identical for all 16 grade pairs and 4 single-skill cases (so the sheet's 3-1-1 / 3-2-1 caps = the tables). **One difference:**
as SECOND skill, Guard Up (36), Load Shells (46) and Special Ammo Boost (47) allow Lv2 in the tables, the sheet says Lv1.
Real charms: none of these three appears at Lv2 as second skill in the real saves (so no evidence either way); the editor follows the tables.

Check against a real save pair: every charm of a real save pair with a known rarity code (196 of 204 entries; 4 blank, 4 with special codes 7/9/10 that have no rule) was accepted.

## In-game status (2026-12-01)
Verified in game for R1, R3, R6 and Boon / Discipline / Wisdom (one charm each, see README). Method: slot 3 that the game had accepted before
(the 11-29 pair), charms added in place, one set per launch; all showed, equipped and were unchanged after the game's own save.
Open: on 2026-11-30 the game refused every NEWLY BUILT slot 3 (plain copy-slot, renamed, other money). Offline diffs found no content or
container difference to the file the game accepted on 11-29 (verify passes); the game-written 11-29 pair loaded again the same evening. So
`copy-slot` is unreliable for reasons outside the file content (cause unknown). R2, R4, R5 and codes 7-14 are untested.
