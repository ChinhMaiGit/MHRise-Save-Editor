# Icons from the game's own files

Nothing here is redistributed: `build-cache` cuts the PNGs from the user's installed game into their cache folder.
Atlas files: `natives/stm/gui/80_texture/` in `re_chunk_000.pak` (+ patch). Textures are TEX v28 (BC-compressed) -> DDS -> Pillow.

| What | Source | Rule |
|---|---|---|
| Item glyph | `cmn_icon_iam` (Sunbreak: `cmn_icon_mr_iam`), 10 columns x 48 px | ItemData `_IconChara`; >= 200 is the Sunbreak atlas at index - 200; tint = item colour table, `_IconColor` |
| Decoration jewel | same atlases | `_DecorationLv` 1/2/3/4 -> index 64/65/66/200 (one, two, three, four gems); tint = item colour table, decoration `_IconColor`. Rampage decorations: `_SlotType` 1-3 -> 64-66 (assumed: no data confirms it) |
| Armor part | `cmn_equipicon_iam`, 5 columns x 48 px, grey | cells 0-4 = head, chest, arms, waist, legs; tint = rarity colour of `_Rare` |
| Talisman | same atlas, cell 5 | tint = rarity colour of `PlTalismanBaseData._Rare` (code 0-6 -> 0-6, 7-17 listed in the table) |
| Weapon type | same atlas | cells 15..28, see `gamedata/rules.py` `WEAPON_CELLS` (read by eye; the Kinsect has no cell); tint = rarity colour of `_RareType` |

Colour tables are the `ColorScale` x/y/z doubles of the colour clips in two GUI files (`gamedata/tints.py`, evenly spaced blocks, count checked):
- `gui/01_common/itemicon.gui`: 18 blocks = `ITEM_ICON_COLOR_00..17`; item colour n = block n. Checked on item groups (colour 8 = Potion/Herb green, 9 = poison purple, 7 = red).
- `gui/01_common/equipicon.gui`: 28 blocks = default, `rare_col1..10`, `comn_col1..17`; `_Rare` n (0..9) = block n + 1.
  The result matches the game's rarity colours (R1 white, R2 yellow, R3 pink, R4 green, R5 sky blue, R6 blue, R7 red, R8 cyan, R9 purple, R10 orange).
- Item colours 50/51 (Afflicted materials) have no block in the table read: shown with the plain glyph.

Not available as small icons: per-series or per-piece armor art, weapon trees, Kinsect glyph.
